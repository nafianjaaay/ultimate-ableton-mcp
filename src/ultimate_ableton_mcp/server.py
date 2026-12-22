"""MCPServer definition for Ultimate Ableton MCP with focused default and full tool profiles."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from mcp.server import MCPServer
from mcp.types import ImageContent, TextContent, ToolAnnotations

from ultimate_ableton_mcp.bridge import AbletonBridgeClient, run_doctor
from ultimate_ableton_mcp.config import Settings, get_settings
from ultimate_ableton_mcp.ears import (
    analyze_audio,
    build_bar_timeline,
    capture_ableton_wasapi,
    check_cloud_audio_allowed,
    check_track_sanity,
    critique_mix,
    detect_stem_masking,
    hear_diff,
    list_capture_backends,
    load_audio_file,
    probe_ml_capabilities,
    psychoacoustic_profile,
    render_spectrogram_b64,
    simulate_translation,
)
from ultimate_ableton_mcp.graph import query_graph
from ultimate_ableton_mcp.memory import TasteStore
from ultimate_ableton_mcp.music import (
    decode_clip_notation,
    detect_key_from_notes,
    encode_clip_notation,
    euclidean_pattern,
    export_makam_ascl,
    generate_bassline,
    generate_chord_progression,
    generate_drum_pattern,
    humanize_notes,
)
from ultimate_ableton_mcp.offline import diff_als, lint_als, summarize_als, write_plugin_rack_adg

RO = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True)
RW = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=False)
DESTR = ToolAnnotations(read_only_hint=False, destructive_hint=True, idempotent_hint=False)

SERVER_INSTRUCTIONS = (
    "Ultimate Ableton MCP connects to Ableton Live 12 Suite with 5-layer AI Ears. "
    "Always read clips via get_clip_notes before writing (expected_rev guard) and call get_session_overview "
    "before structural track edits (expected_project_rev). Use bar|beat notation to save tokens. "
    "Never ignore evidence tags ([MEASURED], [MODEL], [HEURISTIC], [TASTE]). "
    "After mix changes, run hear_diff and revert if verdict is 'revert'. "
    "Cloud audio upload is disabled by default; never send audio externally without user consent."
)


def create_server(settings: Settings | None = None, client: AbletonBridgeClient | None = None) -> MCPServer:
    cfg = settings or get_settings()
    bridge = client or AbletonBridgeClient(cfg)
    taste = TasteStore(cfg.memory_file, cfg.taste_file)
    full_profile = cfg.profile.lower() == "full"

    mcp = MCPServer("Ultimate Ableton MCP", instructions=SERVER_INSTRUCTIONS)

    # Diagnostics & setup
    @mcp.tool(annotations=RO)
    def doctor() -> dict[str, Any]:
        """Check Windows build, WASAPI loopback binary, GPU VRAM, Remote Script hash, and Live bridge."""
        return run_doctor(cfg)

    @mcp.tool(annotations=RO)
    def list_ear_backends() -> dict[str, Any]:
        """List available audio capture backends and 4 GB VRAM-safe neural capabilities."""
        return {"capture": list_capture_backends(cfg), "ml": probe_ml_capabilities()}

    # Session & transport
    @mcp.tool(annotations=RO)
    def get_session_overview() -> dict[str, Any]:
        """Return project_rev, tempo, key/scale, tracks, mixer dB, devices, clips, cues, brief, and memory."""
        return bridge.call("get_session_overview")

    @mcp.tool(annotations=RW)
    def transport(action: str = "status", time: float = 0.0, enabled: bool = True, start: float = 0.0, length: float = 8.0) -> dict[str, Any]:
        """Control transport: status, play, stop, continue, record, undo, redo, capture_midi, back_to_arranger, jump_to_time, set_loop."""
        return bridge.call("transport", {"action": action, "time": time, "enabled": enabled, "start": start, "length": length})

    @mcp.tool(annotations=RW)
    def set_song_properties(
        tempo: float | None = None,
        signature_numerator: int | None = None,
        signature_denominator: int | None = None,
        root_note: int | None = None,
        scale_name: str | None = None,
        groove_amount: float | None = None,
        metronome: bool | None = None,
    ) -> dict[str, Any]:
        """Update global tempo, time signature, Live 12 key/scale, groove amount, or metronome."""
        payload = {k: v for k, v in locals().items() if v is not None}
        return bridge.call("set_song_properties", payload)

    # Tracks, mixer & structure (guarded with expected_project_rev)
    @mcp.tool(annotations=RW)
    def create_track(kind: str, expected_project_rev: str, name: str | None = None, index: int = -1) -> dict[str, Any]:
        """Create a midi, audio, or return track (requires expected_project_rev from get_session_overview)."""
        return bridge.call("create_track", {"kind": kind, "expected_project_rev": expected_project_rev, "name": name, "index": index})

    @mcp.tool(annotations=DESTR)
    def delete_track(track_id: str, expected_project_rev: str) -> dict[str, Any]:
        """Delete a track by live object ID (requires expected_project_rev)."""
        return bridge.call("delete_track", {"track_id": track_id, "expected_project_rev": expected_project_rev})

    @mcp.tool(annotations=RW)
    def set_track_mixer(
        track_id: str,
        name: str | None = None,
        volume_db: float | None = None,
        pan: float | None = None,
        mute: bool | None = None,
        solo: bool | None = None,
        arm: bool | None = None,
        sends: dict[str, float] | None = None,
    ) -> dict[str, Any]:
        """Set track name, volume (dB), pan (-1..1), mute, solo, arm, or sends. Reports undo_excluded fields."""
        payload = {k: v for k, v in locals().items() if v is not None}
        return bridge.call("set_track_mixer", payload)

    # Clips & guarded MIDI (bar|beat compact notation)
    @mcp.tool(annotations=RW)
    def create_clip(track_id: str, scene_index: int = 0, length: float = 4.0, name: str | None = None) -> dict[str, Any]:
        """Create a MIDI clip in an empty Session slot and return clip_id and initial rev."""
        return bridge.call("create_clip", {"track_id": track_id, "scene_index": scene_index, "length": length, "name": name})

    @mcp.tool(annotations=RO)
    def get_clip_notes(clip_id: str, since_rev: str | None = None, as_notation: bool = True) -> dict[str, Any]:
        """Read clip notes with revision token (rev). Supports incremental delta reads and compact bar|beat format."""
        res = bridge.call("get_clip_notes", {"clip_id": clip_id, "since_rev": since_rev})
        if as_notation and res.get("mode") == "full":
            res["notation"] = encode_clip_notation(res.get("notes", []))
            res["detected_key"] = detect_key_from_notes(res.get("notes", []))
        return res

    @mcp.tool(annotations=RW)
    def write_clip_notation(
        clip_id: str,
        notation: str,
        expected_rev: str,
        beats_per_bar: int = 4,
        operation_id: str | None = None,
    ) -> dict[str, Any]:
        """Replace all clip notes using compact bar|beat lines (e.g. '1|0.00 C3 1.00 v100'). Guarded by expected_rev."""
        notes = decode_clip_notation(notation, beats_per_bar=beats_per_bar)
        return bridge.call(
            "replace_clip_notes",
            {"clip_id": clip_id, "expected_rev": expected_rev, "notes": notes, "operation_id": operation_id},
        )

    @mcp.tool(annotations=RW)
    def rollback_clip_edit(clip_id: str, history_id: str, expected_rev: str) -> dict[str, Any]:
        """Selectively undo one prior MIDI operation while preserving unrelated edits."""
        return bridge.call("rollback_by_history_id", {"clip_id": clip_id, "history_id": history_id, "expected_rev": expected_rev})

    # Devices, automation & arrangement
    @mcp.tool(annotations=RO)
    def get_device_parameters(track_id: str, device_index: int = 0, device_id: str | None = None) -> dict[str, Any]:
        """Read all parameters and display values for a device on a track."""
        payload: dict[str, Any] = {"track_id": track_id, "device_index": device_index}
        if device_id:
            payload["device_id"] = device_id
        return bridge.call("get_device_parameters", payload)

    @mcp.tool(annotations=RW)
    def set_device_parameters(track_id: str, values: dict[str, float], device_index: int = 0, device_id: str | None = None) -> dict[str, Any]:
        """Set device parameters by name (clamped to native min/max bounds)."""
        payload: dict[str, Any] = {"track_id": track_id, "values": values, "device_index": device_index}
        if device_id:
            payload["device_id"] = device_id
        return bridge.call("set_device_parameters", payload)

    @mcp.tool(annotations=RW)
    def write_clip_automation(clip_id: str, parameter_name: str, points: list[dict[str, float]], device_index: int = 0) -> dict[str, Any]:
        """Write automation steps [{time, value, duration}] onto a clip envelope."""
        return bridge.call("write_clip_automation", {"clip_id": clip_id, "device_index": device_index, "parameter_name": parameter_name, "points": points})

    @mcp.tool(annotations=RW)
    def duplicate_clip_to_arrangement(clip_id: str, destination_time: float) -> dict[str, Any]:
        """Place a Session clip onto Arrangement View at destination_time (beats)."""
        return bridge.call("duplicate_clip_to_arrangement", {"clip_id": clip_id, "destination_time": destination_time})

    # 5-Layer AI Ears tools
    @mcp.tool(annotations=RW)
    def capture_audio(duration_seconds: float = 4.0, filename: str = "latest.wav", process_name: str = "Ableton Live 12 Suite.exe") -> dict[str, Any]:
        """Capture Ableton Live output via Windows WASAPI per-process loopback (zero cables)."""
        out_path = cfg.captures_dir / filename
        return capture_ableton_wasapi(duration_seconds, out_path, process_name=process_name, settings=cfg)

    @mcp.tool(annotations=RO)
    def listen_audio_file(
        path: str,
        bpm: float = 120.0,
        beats_per_bar: int = 4,
        start_seconds: float = 0.0,
        max_seconds: float = 30.0,
        include_spectrogram: bool = True,
    ) -> list[TextContent | ImageContent]:
        """Run Layers 1-2 DSP, psychoacoustics, bar timeline, and translation sim on a WAV/FLAC/OGG file."""
        audio, sr = load_audio_file(Path(path), start_seconds=start_seconds, max_seconds=max_seconds)
        report = {
            "dsp": analyze_audio(audio, sr),
            "psychoacoustics": psychoacoustic_profile(audio, sr),
            "timeline": build_bar_timeline(audio, sr, bpm=bpm, beats_per_bar=beats_per_bar),
            "translation": simulate_translation(audio, sr),
        }
        items: list[TextContent | ImageContent] = [TextContent(type="text", text=json.dumps(report, indent=2))]
        if include_spectrogram:
            b64 = render_spectrogram_b64(audio, sr, title=Path(path).name)
            items.append(ImageContent(type="image", data=b64, mime_type="image/png"))
        return items

    @mcp.tool(annotations=RO)
    def hear_audio_diff(before_path: str, after_path: str, target_lufs: float | None = None) -> dict[str, Any]:
        """Loudness-matched before/after diff flagging improvements and regressions."""
        b_audio, b_sr = load_audio_file(Path(before_path))
        a_audio, a_sr = load_audio_file(Path(after_path))
        if b_sr != a_sr:
            raise ValueError(f"Sample rate mismatch: {b_sr} vs {a_sr}")
        return hear_diff(b_audio, a_audio, b_sr, loudness_match=True, target_lufs=target_lufs)

    @mcp.tool(annotations=RO)
    def check_stem_masking(stem_paths: dict[str, str]) -> dict[str, Any]:
        """Detect competing stem pairs per frequency band with actionable Ableton EQ/sidechain/voicing fixes."""
        stems = {name: load_audio_file(Path(p)) for name, p in stem_paths.items()}
        return detect_stem_masking(stems)

    @mcp.tool(annotations=RO)
    def critique_mix_session(
        master_path: str,
        stem_paths: dict[str, str] | None = None,
        target_lufs: float = -14.0,
        protected_tracks: list[str] | None = None,
    ) -> dict[str, Any]:
        """MixAgent-style ranked defect detector honoring protected tracks from Producer Brief."""
        m_audio, m_sr = load_audio_file(Path(master_path))
        stems = {name: load_audio_file(Path(p)) for name, p in stem_paths.items()} if stem_paths else None
        return critique_mix(m_audio, m_sr, stems=stems, target_lufs=target_lufs, protected_tracks=protected_tracks)

    @mcp.tool(annotations=RO)
    def check_track_audio_sanity(track_name: str, audio_path: str, midi_note_count: int = 0, is_muted: bool = False, expected_role: str | None = None) -> dict[str, Any]:
        """Verify symbolic MIDI actually produced expected acoustic output (catches silent/choked tracks)."""
        audio, sr = load_audio_file(Path(audio_path))
        fake_notes = [{"pitch": 60}] * max(0, midi_note_count)
        return check_track_sanity(track_name, fake_notes, audio, sr, is_muted=is_muted, expected_role=expected_role)

    # Graph, memory & Producer Brief
    @mcp.tool(annotations=RO)
    def query_live_graph(cypher: str) -> list[dict[str, Any]]:
        """Run read-only Cypher-like MATCH query over the Live Set topology."""
        overview = bridge.call("get_session_overview")
        return query_graph(overview, cypher)

    @mcp.tool(annotations=RW)
    def manage_memory(action: str = "list", text: str = "", key: str | None = None, brief: dict[str, Any] | None = None, scope: str = "set") -> dict[str, Any]:
        """Store Producer Brief or session notes inside the Live Set (Song.set_data) or global taste store."""
        if scope == "global":
            if action == "list":
                return {"notes": taste.list_notes()}
            if action == "add":
                return taste.add_note(text, key=key)
            raise ValueError("Global scope supports 'list' and 'add'")
        return bridge.call("memory", {"action": action, "text": text, "key": key, "brief": brief})

    @mcp.tool(annotations=RW)
    def record_audition_choice(context: str, winner: str, losers: list[str], notes: str = "") -> dict[str, Any]:
        """Record which A/B/C/X variant the producer preferred in the local taste ledger."""
        return taste.record_audition_choice(context, winner, losers, notes=notes)

    # Offline .als & VST3 rack tools
    @mcp.tool(annotations=RO)
    def inspect_als(path: str, action: str = "summary", compare_path: str | None = None) -> dict[str, Any]:
        """Inspect, diff, or lint saved Ableton .als files with Live closed."""
        p = Path(path)
        if action == "diff":
            if not compare_path:
                raise ValueError("compare_path required for diff")
            return diff_als(p, Path(compare_path))
        if action == "lint":
            return lint_als(p)
        return summarize_als(p)

    # Music generators (token-compact notation output)
    @mcp.tool(annotations=RO)
    def generate_music(
        kind: str,
        style: str = "house",
        chords: list[str] | None = None,
        bars: int = 1,
        pulses: int = 4,
        steps: int = 16,
        humanize: bool = False,
    ) -> dict[str, Any]:
        """Generate drums, chord progression, bassline, or euclidean pattern as compact bar|beat notation."""
        if kind == "drums":
            notes = generate_drum_pattern(style, bars=bars)
        elif kind == "chords":
            notes = generate_chord_progression(chords or ["Am7", "Fmaj7", "Cmaj7", "G7"])
        elif kind == "bass":
            notes = generate_bassline(chords or ["Am7", "Fmaj7", "Cmaj7", "G7"], style=style)
        elif kind == "euclidean":
            pat = euclidean_pattern(pulses, steps)
            return {"kind": "euclidean", "pattern": pat, "notation": encode_clip_notation([{"pitch": 42, "start_time": i * 0.25, "duration": 0.15, "velocity": 92} for i, h in enumerate(pat) if h])}
        else:
            raise ValueError(f"Unknown generator kind '{kind}'")
        if humanize:
            notes = humanize_notes(notes)
        return {"kind": kind, "note_count": len(notes), "notation": encode_clip_notation(notes), "notes": notes}

    if full_profile:
        @mcp.tool(annotations=RO)
        def measure_meters() -> dict[str, Any]:
            """Read live per-track and master output meters from Ableton."""
            return bridge.call("measure_levels")

        @mcp.tool(annotations=RW)
        def set_cue_point(time: float, name: str) -> dict[str, Any]:
            """Create and name an Arrangement View locator at beat time."""
            return bridge.call("set_cue_point", {"time": time, "name": name})

        @mcp.tool(annotations=RO)
        def lom_get(path: str) -> dict[str, Any]:
            """Read-only path inspection on Ableton's Live Object Model (must start with 'song')."""
            return bridge.call("lom_get", {"path": path})

        @mcp.tool(annotations=RW)
        def export_makam_tuning(makam: str, output_path: str, reference_hz: float = 440.0) -> dict[str, Any]:
            """Write an Ableton Live 12 .ascl microtonal tuning file for Turkish makam."""
            text = export_makam_ascl(makam, reference_hz=reference_hz)
            p = Path(output_path)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding="utf-8")
            return {"makam": makam, "path": str(p), "bytes": len(text)}

        @mcp.tool(annotations=RW)
        def generate_vst3_rack(output_path: str, plugin_name: str, vst3_cid_hex: str, parameter_ids: list[int], rack_type: str = "instrument") -> dict[str, Any]:
            """Generate an Ableton .adg rack exposing up to 128 VST3 parameters without manual Configure."""
            p = write_plugin_rack_adg(Path(output_path), plugin_name, vst3_cid_hex, parameter_ids, rack_type=rack_type)
            return {"path": str(p), "plugin": plugin_name, "exposed_params": len(parameter_ids)}

        @mcp.tool(annotations=RO)
        def check_cloud_audio_privacy(duration_seconds: float, user_consent: bool = False) -> dict[str, Any]:
            """Validate privacy gate before any external multimodal audio LLM call."""
            check_cloud_audio_allowed(duration_seconds, user_consent=user_consent, settings=cfg)
            return {"allowed": True, "max_seconds": cfg.max_cloud_audio_seconds}

        @mcp.tool(annotations=RO)
        def get_taste_ledger(limit: int = 20) -> list[dict[str, Any]]:
            """Retrieve recent A/B audition choices and producer preferences."""
            return taste.get_taste_ledger(limit=limit)

    @mcp.prompt()
    def mix_and_verify(target_lufs: float = -14.0) -> str:
        """Guide the agent through MixAgent-style closed-loop mixing with regression safety."""
        return (
            f"1. Call get_session_overview and read the Producer Brief.\n"
            f"2. Capture the chorus/drop via capture_audio.\n"
            f"3. Run listen_audio_file and critique_mix_session (target_lufs={target_lufs}, respecting protected_tracks).\n"
            f"4. Apply ONLY priority 1 edits first, re-capture, and run hear_audio_diff.\n"
            f"5. If verdict is 'revert', undo immediately and explain why."
        )

    @mcp.prompt()
    def produce_track(genre: str = "house", key: str = "A minor", bpm: float = 124.0) -> str:
        """Guide the agent to sketch, sanity-check, and balance a new track."""
        return (
            f"Create a {genre} sketch in {key} at {bpm} BPM. "
            f"Store the Producer Brief in manage_memory first, generate parts in bar|beat notation, "
            f"write clips with expected_rev guards, then capture and run check_track_audio_sanity to confirm sound."
        )

    return mcp
