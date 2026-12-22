"""MCPServer definition for Ultimate Ableton MCP with focused default and full tool profiles."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from mcp.server import MCPServer
from mcp.types import ImageContent, TextContent, ToolAnnotations

from ultimate_ableton_mcp.bridge import AbletonBridgeClient, run_doctor, send_ableton_hotkey
from ultimate_ableton_mcp.config import Settings, get_settings
from ultimate_ableton_mcp.ears import (
    analyze_audio,
    build_bar_timeline,
    capture_ableton_resampling,
    capture_ableton_wasapi,
    check_cloud_audio_allowed,
    check_track_sanity,
    compare_to_reference,
    critique_mix,
    detect_stem_masking,
    estimate_key_and_bpm,
    evaluate_musical_quality,
    hear_diff,
    list_capture_backends,
    load_audio_file,
    probe_ml_capabilities,
    psychoacoustic_profile,
    render_spectrogram_b64,
    simulate_translation,
)
from ultimate_ableton_mcp.ecosystem import (
    CONTROL_SURFACE_PROFILES,
    PRODUCER_ROLES,
    check_optional_modality,
    probe_extensions_sdk,
    search_producer_kb,
)
from ultimate_ableton_mcp.graph import query_graph
from ultimate_ableton_mcp.memory import TasteStore
from ultimate_ableton_mcp.music import (
    DEVICE_CHAINS,
    build_automation_sweep,
    build_research_brief,
    build_section_plan,
    build_section_timeline,
    build_snare_roll,
    check_arrangement_against_bible,
    check_midi_harmony,
    decode_clip_notation,
    detect_key_from_notes,
    encode_clip_notation,
    euclidean_pattern,
    export_makam_ascl,
    generate_bassline,
    generate_chord_progression,
    generate_drum_pattern,
    get_genre_blueprint,
    humanize_notes,
    invert_notes,
    list_device_chains,
    list_live12_synth_presets,
    ornament_notes,
    quantize_notes,
    read_midi_file,
    retrograde_notes,
    strum_notes,
    transpose_notes,
    validate_research_brief,
    velocity_curve,
    verify_arrangement_meters,
    write_midi_file,
)
from ultimate_ableton_mcp.offline import (
    SERUM2_ARCHETYPES,
    analyze_serum2_preset,
    build_coherent_kit,
    build_plugin_rack_from_map,
    build_serum2_rack_with_preset,
    compare_samples,
    create_serum2_preset,
    diff_als,
    diff_serum2_presets,
    edit_vital_preset,
    index_sample_pack,
    inspect_extra_preset,
    inspect_preset_file,
    inspect_sample_deep,
    inspect_serum2_preset,
    lint_als,
    list_shipped_plugin_maps,
    load_midi_cc_map,
    load_shipped_plugin_map,
    match_presets_to_samples,
    patch_als_safe,
    query_indexed_samples,
    recipe_from_audio,
    scan_installed_vst3s,
    search_local_samples,
    search_serum2_presets,
    summarize_als,
    write_m4l_telemetry_patch,
    write_plugin_rack_adg,
)

RO = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True)
RW = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=False)
DESTR = ToolAnnotations(read_only_hint=False, destructive_hint=True, idempotent_hint=False)

SERVER_INSTRUCTIONS = (
    "Ultimate Ableton MCP connects to Ableton Live 12 Suite with 5-layer AI Ears and musical QA. "
    "MANDATORY WORKFLOW: (1) Before producing a track, research reference artists, flagship tracks, and tutorials "
    "and store a verified GenreBible via create_research_brief (check_research_readiness must pass). "
    "(2) Analyze sample packs with index_sample_pack and select key-locked, kit-coherent palettes via build_coherent_kit. "
    "(3) Use inspect_serum2_preset / build_serum2_preset_rack (serum2-preset-loader) for .SerumPreset files — never inject raw bytes. "
    "(4) Validate concurrent MIDI via check_midi_harmony before writing clips (expected_rev guard). "
    "(5) After building, run verify_arrangement_sections to catch silent clips (prefer warp_mode=0 Beats for exact-BPM stems). "
    "(6) Run audit_musical_quality (harmonic clash, roughness, artifacts, optional Audiobox Aesthetics) and hear_diff; revert on regression. "
    "Always read clips via get_clip_notes before writing and get_session_overview before structural edits (expected_project_rev). "
    "Never ignore evidence tags ([MEASURED], [MODEL], [HEURISTIC], [TASTE]). "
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
    def capture_audio(
        duration_seconds: float = 4.0,
        filename: str = "latest.wav",
        process_name: str = "Ableton Live 12 Suite.exe",
        backend: str = "auto",
        start_time_beats: float | None = None,
    ) -> dict[str, Any]:
        """Capture Ableton Live output via WASAPI loopback ('wasapi'), ASIO-proof temp Resampling track ('resampling'), or 'auto' (tries WASAPI then falls back to Resampling)."""
        out_path = cfg.captures_dir / filename
        mode = backend.strip().lower()
        if mode == "resampling":
            return capture_ableton_resampling(bridge, duration_seconds, out_path, start_time_beats=start_time_beats)
        res = capture_ableton_wasapi(duration_seconds, out_path, process_name=process_name, settings=cfg)
        if res.get("ok") or mode == "wasapi":
            return res
        fallback = capture_ableton_resampling(bridge, duration_seconds, out_path, start_time_beats=start_time_beats)
        fallback["wasapi_fallback_reason"] = res.get("reason")
        return fallback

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

        # Browser, native mixing/mastering chains, racks, routing & sidechain
        @mcp.tool(annotations=RO)
        def browser_search(query: str = "", category: str = "", max_results: int = 30) -> dict[str, Any]:
            """Search Ableton Live's browser for native devices, presets, samples, or VST3/VST2 plugins."""
            return bridge.call("browser_search", {"query": query, "category": category, "max_results": max_results})

        @mcp.tool(annotations=RW)
        def browser_load(track_id: str, uri: str | None = None, name: str | None = None) -> dict[str, Any]:
            """Load a browser item (instrument, effect, VST3 plugin, or .adg rack) onto a track."""
            return bridge.call("browser_load", {"track_id": track_id, "uri": uri, "name": name})

        @mcp.tool(annotations=RW)
        def manage_device(
            track_id: str,
            action: str,
            device_index: int = 0,
            to_index: int = 0,
            enabled: bool = True,
            visible: bool = True,
        ) -> dict[str, Any]:
            """Manage a track device: delete, move, enable/disable, or toggle plugin window."""
            if action == "delete":
                return bridge.call("delete_device", {"track_id": track_id, "device_index": device_index})
            if action == "move":
                return bridge.call("move_device", {"track_id": track_id, "from_index": device_index, "to_index": to_index})
            if action == "enable":
                return bridge.call("set_device_enabled", {"track_id": track_id, "device_index": device_index, "enabled": enabled})
            if action == "window":
                return bridge.call("show_plugin_window", {"track_id": track_id, "device_index": device_index, "visible": visible})
            raise ValueError("action must be delete, move, enable, or window")

        @mcp.tool(annotations=RW)
        def set_device_parameter_by_display(track_id: str, values: dict[str, str | float], device_index: int = 0) -> dict[str, Any]:
            """Set device parameters using human units (e.g. '800 Hz', '-6 dB', '120 ms', 'On', 'True Peak')."""
            return bridge.call("set_device_parameter_by_display", {"track_id": track_id, "device_index": device_index, "values": values})

        @mcp.tool(annotations=RW)
        def apply_device_chain(track_id: str, chain_name: str) -> dict[str, Any]:
            """Apply a ready-made native Live 12 chain (vocal, drum_bus, bass, pad, lead, master, master_club, sidechain_duck)."""
            if chain_name not in DEVICE_CHAINS:
                raise ValueError(f"Unknown chain '{chain_name}'. Available: {list_device_chains()}")
            steps = [{"name": name, "params": params} for name, params in DEVICE_CHAINS[chain_name]["devices"]]
            return bridge.call("apply_device_chain", {"track_id": track_id, "devices": steps})

        @mcp.tool(annotations=RO)
        def get_device_chains() -> dict[str, str]:
            """List all built-in mixing, sound-design, and mastering chains."""
            return list_device_chains()

        @mcp.tool(annotations=RW)
        def rack_control(track_id: str, action: str = "list_chains", device_index: int = 0, chain_index: int = 0, macro_index: int = 0, value: float = 0.0, note: int = 36, mute: bool | None = None, solo: bool | None = None) -> dict[str, Any]:
            """Inspect or control Rack chains, Drum Rack pads, and macro knobs."""
            if action == "list_chains":
                return bridge.call("get_rack_chains", {"track_id": track_id, "device_index": device_index})
            if action == "set_chain":
                payload: dict[str, Any] = {"track_id": track_id, "device_index": device_index, "chain_index": chain_index}
                if mute is not None:
                    payload["mute"] = mute
                if solo is not None:
                    payload["solo"] = solo
                return bridge.call("set_chain_mixer", payload)
            if action == "list_pads":
                return bridge.call("get_drum_pads", {"track_id": track_id, "device_index": device_index})
            if action == "set_pad":
                payload = {"track_id": track_id, "device_index": device_index, "note": note}
                if mute is not None:
                    payload["mute"] = mute
                if solo is not None:
                    payload["solo"] = solo
                return bridge.call("set_drum_pad_mixer", payload)
            if action == "set_macro":
                return bridge.call("set_rack_macro", {"track_id": track_id, "device_index": device_index, "macro_index": macro_index, "value": value})
            raise ValueError("action must be list_chains, set_chain, list_pads, set_pad, or set_macro")

        @mcp.tool(annotations=RW)
        def track_routing(track_id: str, action: str = "get", input_type: str | None = None, output_type: str | None = None, monitoring_state: int | None = None) -> dict[str, Any]:
            """Read or set track input/output routing and monitoring state."""
            if action == "get":
                return bridge.call("get_track_routing", {"track_id": track_id})
            payload: dict[str, Any] = {"track_id": track_id}
            if input_type is not None:
                payload["input_type"] = input_type
            if output_type is not None:
                payload["output_type"] = output_type
            if monitoring_state is not None:
                payload["monitoring_state"] = monitoring_state
            return bridge.call("set_track_routing", payload)

        @mcp.tool(annotations=RW)
        def set_sidechain_source(track_id: str, source_track_name: str, device_index: int = 0) -> dict[str, Any]:
            """Route a Compressor or Glue Compressor sidechain input to another track (e.g. 'Drums')."""
            return bridge.call("set_sidechain_source", {"track_id": track_id, "device_index": device_index, "source_track_name": source_track_name})

        @mcp.tool(annotations=RW)
        def manage_scene(action: str = "list", index: int = -1, name: str | None = None) -> dict[str, Any]:
            """List, create, delete, rename, or fire Session scenes."""
            payload: dict[str, Any] = {"action": action, "index": index}
            if name is not None:
                payload["name"] = name
            return bridge.call("manage_scene", payload)

        @mcp.tool(annotations=RW)
        def build_arrangement(sections: list[dict[str, Any]], beats_per_bar: int = 4) -> dict[str, Any]:
            """Lay out full song sections ([{name, bars, scene_index, muted_tracks}]) onto Arrangement View with locators."""
            plan = build_section_plan(sections, beats_per_bar=beats_per_bar)
            live_res = bridge.call("build_arrangement", {"sections": plan["sections"]})
            return {"plan": plan, "live": live_res}

        @mcp.tool(annotations=RO)
        def generate_transition(kind: str, start_beat: float = 0.0, beats: float = 4.0, start_value: float = 0.1, end_value: float = 1.0, steps: int = 16, curve: str = "exp") -> dict[str, Any]:
            """Generate accelerating snare rolls or non-zero-duration filter/automation sweeps."""
            if kind == "snare_roll":
                notes = build_snare_roll(start_beat, beats=beats)
                return {"kind": kind, "notation": encode_clip_notation(notes), "notes": notes}
            if kind == "sweep":
                pts = build_automation_sweep(start_beat, start_beat + beats, start_value, end_value, steps=steps, curve=curve)
                return {"kind": kind, "points": pts}
            raise ValueError("kind must be 'snare_roll' or 'sweep'")

        @mcp.tool(annotations=RO)
        def scan_vst3_plugins(query: str = "") -> dict[str, Any]:
            """Scan installed Windows/macOS VST3 bundles (moduleinfo.json + class IDs) without executing binaries."""
            plugins = scan_installed_vst3s(query=query)
            return {"count": len(plugins), "plugins": plugins}

        @mcp.tool(annotations=RO)
        def lookup_plugin_param_map(plugin: str, group: str = "") -> dict[str, Any]:
            """Query shipped MIT parameter maps (e.g. Serum 2: 541 params, Serum 2 FX) before generating an .adg rack."""
            data = load_shipped_plugin_map(plugin)
            if data is None:
                return {"found": False, "plugin": plugin, "note": "No shipped map yet; run scan_vst3_plugins and expose via generate_vst3_rack."}
            groups = data.get("groups", {})
            if group:
                return {"found": True, "plugin": data.get("plugin"), "class_id": data.get("class_id"), "group": group, "params": groups.get(group, [])}
            return {"found": True, "plugin": data.get("plugin"), "class_id": data.get("class_id"), "count": data.get("count"), "groups": {k: len(v) for k, v in groups.items()}}

        @mcp.tool(annotations=RO)
        def inspect_plugin_preset(path: str) -> dict[str, Any]:
            """Inspect .vstpreset, .vital, or .ffp preset metadata without mutating files."""
            return inspect_preset_file(Path(path))

        @mcp.tool(annotations=RW)
        def edit_vital_patch(source_path: str, output_path: str, updates: dict[str, Any], preset_name: str | None = None) -> dict[str, Any]:
            """Edit a .vital JSON synth preset safely and write to a new output file."""
            return edit_vital_preset(Path(source_path), Path(output_path), updates, preset_name=preset_name)

        @mcp.tool(annotations=RW)
        def ableton_ui_hotkey(action: str, dry_run: bool = False) -> dict[str, Any]:
            """Opt-in Windows hotkey bridge (requires ULTIMATE_ABLETON_ENABLE_UI_BRIDGE=1) for group_tracks, save_set, export_audio_dialog, toggle_browser, toggle_view."""
            return send_ableton_hotkey(action, dry_run=dry_run)

        # --- v0.3.0 P0/P1/P2 Consolidated Tools (full profile) ---
        @mcp.tool(annotations=RO)
        def list_plugin_maps() -> dict[str, Any]:
            """List all 44 bundled MIT VST3 parameter maps and 100 MIDI CC synth maps."""
            return list_shipped_plugin_maps()

        @mcp.tool(annotations=RW)
        def expose_plugin_rack(plugin: str, output_path: str, param_query: str = "", rack_type: str = "auto", max_params: int = 128) -> dict[str, Any]:
            """Build an .adg rack exposing up to 128 parameters from any bundled VST3 map (Pro-Q 4, Serum 2, ShaperBox 3, Ozone 12, ...)."""
            return build_plugin_rack_from_map(plugin, Path(output_path), param_query=param_query, rack_type=rack_type, max_params=max_params)

        @mcp.tool(annotations=RO)
        def lookup_midi_cc_map(plugin: str) -> dict[str, Any]:
            """Query bundled MIT MIDI CC maps for 100 synths/samplers (Kontakt 8, Arturia V, Massive X, ...)."""
            res = load_midi_cc_map(plugin)
            return {"found": res is not None, "plugin": plugin, "map": res}

        @mcp.tool(annotations=RW)
        def audio_clip_control(track_id: str, scene_index: int = 0, action: str = "get", updates: dict[str, Any] | None = None) -> dict[str, Any]:
            """Get/set audio clip warping, warp_mode, gain_db, pitch_coarse/fine, ram_mode, markers, and warp markers."""
            payload: dict[str, Any] = {"track_id": track_id, "scene_index": scene_index, "action": action}
            if updates:
                payload.update(updates)
            return bridge.call("audio_clip_props", payload)

        @mcp.tool(annotations=RW)
        def duplicate_object(kind: str, track_id: str | None = None, scene_index: int = 0, target_scene_index: int = 1) -> dict[str, Any]:
            """Duplicate a track, scene, or session clip."""
            payload: dict[str, Any] = {"kind": kind, "scene_index": scene_index, "target_scene_index": target_scene_index}
            if track_id:
                payload["track_id"] = track_id
            return bridge.call("duplicate_object", payload)

        @mcp.tool(annotations=RW)
        def set_color(target: str, color_index: int, track_id: str | None = None, scene_index: int = 0) -> dict[str, Any]:
            """Set Ableton color_index (0..69) on a track, clip, or scene (reports undo_excluded)."""
            payload: dict[str, Any] = {"target": target, "color_index": color_index, "scene_index": scene_index}
            if track_id:
                payload["track_id"] = track_id
            return bridge.call("set_color", payload)

        @mcp.tool(annotations=RW)
        def clip_follow_actions(track_id: str, scene_index: int = 0, action: str = "get", updates: dict[str, Any] | None = None) -> dict[str, Any]:
            """Read or configure clip launch_mode, legato, launch_quantization, and follow actions."""
            payload: dict[str, Any] = {"track_id": track_id, "scene_index": scene_index, "action": action}
            if updates:
                payload.update(updates)
            return bridge.call("follow_actions", payload)

        @mcp.tool(annotations=RW)
        def session_control(action: str = "status", updates: dict[str, Any] | None = None) -> dict[str, Any]:
            """Native Live undo/redo, metronome, tap_tempo, nudge, session_record, arrangement_overdub, punch, re_enable_automation."""
            payload: dict[str, Any] = {"action": action}
            if updates:
                payload.update(updates)
            return bridge.call("session_control", payload)

        @mcp.tool(annotations=RW)
        def scene_properties(scene_index: int, action: str = "get", updates: dict[str, Any] | None = None) -> dict[str, Any]:
            """Read/set Live 11-12 scene tempo, time signature, name, and color."""
            payload: dict[str, Any] = {"scene_index": scene_index, "action": action}
            if updates:
                payload.update(updates)
            return bridge.call("scene_props", payload)

        @mcp.tool(annotations=RW)
        def quantization_control(action: str = "get", track_id: str | None = None, scene_index: int = 0, quantization_grid: int = 5, strength: float = 1.0, clip_trigger_quantization: int | None = None, midi_recording_quantization: int | None = None, swing_amount: float | None = None) -> dict[str, Any]:
            """Read/set global trigger/record quantization, swing_amount, or quantize a clip."""
            payload: dict[str, Any] = {"action": action, "scene_index": scene_index, "quantization_grid": quantization_grid, "strength": strength}
            if track_id:
                payload["track_id"] = track_id
            if clip_trigger_quantization is not None:
                payload["clip_trigger_quantization"] = clip_trigger_quantization
            if midi_recording_quantization is not None:
                payload["midi_recording_quantization"] = midi_recording_quantization
            if swing_amount is not None:
                payload["swing_amount"] = swing_amount
            return bridge.call("quantization", payload)

        @mcp.tool(annotations=RW)
        def device_snapshot(action: str, name: str = "", track_id: str = "", device_index: int = 0, alpha: float = 0.5) -> dict[str, Any]:
            """Save, list, diff, restore, delete, or morph (alpha 0..1) device parameter snapshots inside the Live Set."""
            return bridge.call("device_snapshot", {"action": action, "name": name, "track_id": track_id, "device_index": device_index, "alpha": alpha})

        @mcp.tool(annotations=RW)
        def return_tracks_control(action: str = "list", return_index: int = 0, name: str = "", track_id: str = "", send_index: int = 0, send_db: float = -12.0) -> dict[str, Any]:
            """List/create/delete/rename Return tracks and set track sends in dB."""
            return bridge.call("return_tracks", {"action": action, "return_index": return_index, "name": name, "track_id": track_id, "send_index": send_index, "send_db": send_db})

        @mcp.tool(annotations=RW)
        def track_sub_routing(track_id: str, action: str = "get", updates: dict[str, Any] | None = None) -> dict[str, Any]:
            """Read/set sub-routing channels, track_delay_ms, crossfade_assign (A/none/B), fold_state, and live peak meters."""
            payload: dict[str, Any] = {"track_id": track_id, "action": action}
            if updates:
                payload.update(updates)
            return bridge.call("track_sub_routing", payload)

        @mcp.tool(annotations=RW)
        def groove_and_scale(domain: str, action: str = "get", updates: dict[str, Any] | None = None) -> dict[str, Any]:
            """Control Groove Pool ('groove'), Live 12 Song Scale ('scale'), Cue Points ('cues'), Simpler ('simpler'), Macro Variations ('macros'), Chain Selector ('chain'), or Browser Preview ('preview')."""
            cmd_map = {
                "groove": "groove_pool",
                "scale": "song_scale",
                "cues": "cue_points",
                "simpler": "simpler_control",
                "macros": "macro_variations",
                "chain": "chain_selector",
                "preview": "browser_preview",
            }
            if domain not in cmd_map:
                raise ValueError(f"Unknown domain '{domain}'. Use one of {sorted(cmd_map)}")
            payload: dict[str, Any] = {"action": action}
            if updates:
                payload.update(updates)
            return bridge.call(cmd_map[domain], payload)

        @mcp.tool(annotations=RW)
        def clip_edit_and_import(op: str, track_id: str, scene_index: int = 0, file_path: str = "", semitones: int = 0) -> dict[str, Any]:
            """Perform crop, duplicate_loop, clear_all_envelopes, transpose, or import_audio into a session clip slot."""
            if op == "import_audio":
                return bridge.call("import_audio_clip", {"track_id": track_id, "scene_index": scene_index, "file_path": file_path})
            return bridge.call("clip_edit_ops", {"track_id": track_id, "scene_index": scene_index, "op": op, "semitones": semitones})

        @mcp.tool(annotations=RW)
        def lom_write_safe(kind: str, path: str, target: str, value: Any = None, args: list[Any] | None = None) -> dict[str, Any]:
            """Allowlisted LOM property write ('set') or method call ('call') with read-back. Zero arbitrary exec()."""
            if kind == "set":
                return bridge.call("lom_set", {"path": path, "property": target, "value": value})
            if kind == "call":
                return bridge.call("lom_call", {"path": path, "method": target, "args": args or []})
            raise ValueError("kind must be 'set' or 'call'")

        @mcp.tool(annotations=RO)
        def transform_midi_notation(notation: str, transform: str, amount: float = 0.0) -> dict[str, Any]:
            """Apply strum, invert, retrograde, ornament, quantize, transpose, or velocity_curve to bar|beat MIDI notation."""
            notes = decode_clip_notation(notation)
            if transform == "strum":
                out = strum_notes(notes, spread_beats=amount or 0.06)
            elif transform == "invert":
                out = invert_notes(notes, axis_pitch=int(amount) if amount else None)
            elif transform == "retrograde":
                out = retrograde_notes(notes, total_beats=amount or None)
            elif transform == "ornament":
                out = ornament_notes(notes)
            elif transform == "quantize":
                out = quantize_notes(notes, grid_beats=amount or 0.25)
            elif transform == "transpose":
                out = transpose_notes(notes, int(amount))
            elif transform == "velocity_curve":
                out = velocity_curve(notes, start_vel=55.0, end_vel=amount or 115.0)
            else:
                raise ValueError("Unknown transform")
            return {"transform": transform, "note_count": len(out), "notation": encode_clip_notation(out), "notes": out}

        @mcp.tool(annotations=RW)
        def midi_file_codec(action: str, path: str, notation: str = "", bpm: float = 120.0) -> dict[str, Any]:
            """Read or write Standard MIDI Files (.mid) using stdlib only."""
            if action == "read":
                data = read_midi_file(Path(path))
                data["notation"] = encode_clip_notation(data["notes"])
                return data
            if action == "write":
                notes = decode_clip_notation(notation)
                out = write_midi_file(Path(path), notes, bpm=bpm)
                return {"written": str(out), "note_count": len(notes), "bpm": bpm}
            raise ValueError("action must be 'read' or 'write'")

        @mcp.tool(annotations=RO)
        def search_samples(query: str = "", category: str = "", max_results: int = 30) -> dict[str, Any]:
            """Search local audio sample libraries (.wav/.aif/.flac/.mp3/.ogg)."""
            items = search_local_samples(query=query, category=category, max_results=max_results)
            return {"count": len(items), "samples": items}

        @mcp.tool(annotations=RO)
        def compare_reference_audio(mix_path: str, reference_path: str) -> dict[str, Any]:
            """Compare mix WAV/FLAC against a reference track (LUFS, crest, width, sub-phase, and EQ Eight correction moves)."""
            mix_a, mix_sr = load_audio_file(Path(mix_path))
            ref_a, ref_sr = load_audio_file(Path(reference_path))
            return compare_to_reference(mix_a, mix_sr, ref_a, ref_sr)

        @mcp.tool(annotations=RO)
        def detect_audio_key_bpm(path: str) -> dict[str, Any]:
            """Estimate musical key and BPM from an audio file using pure numpy/scipy chroma & onset autocorrelation."""
            arr, sr = load_audio_file(Path(path))
            return estimate_key_and_bpm(arr, sr)

        @mcp.tool(annotations=RO)
        def genre_and_kb(action: str = "search", query: str = "", genre: str = "house") -> dict[str, Any]:
            """Query genre blueprints (8 styles), Live 12 synth presets, hardware profiles, producer roles, or local BM25 KB."""
            if action == "genre":
                return get_genre_blueprint(genre)
            if action == "synths":
                return list_live12_synth_presets()
            if action == "hardware":
                return CONTROL_SURFACE_PROFILES
            if action == "roles":
                return PRODUCER_ROLES
            if action == "sdk":
                return probe_extensions_sdk()
            if action == "modality":
                return check_optional_modality(query or "voice")
            return {"results": search_producer_kb(query)}

        @mcp.tool(annotations=RW)
        def offline_ecosystem(action: str, path: str, output_path: str = "", tempo: float | None = None) -> dict[str, Any]:
            """Inspect .adv/.alc/.fxp/.fxb/.nksf/.h2p presets, patch .als safely to a new file, or generate an M4L .maxpat telemetry tap."""
            if action == "inspect_extra":
                return inspect_extra_preset(Path(path))
            if action == "patch_als":
                if not output_path:
                    raise ValueError("output_path required for patch_als")
                return patch_als_safe(Path(path), Path(output_path), tempo=tempo)
            if action == "m4l_tap":
                out = write_m4l_telemetry_patch(Path(path))
                return {"written": str(out)}
            raise ValueError("action must be inspect_extra, patch_als, or m4l_tap")

    # v0.6.0 Research-First, Sample/Preset Intelligence & Musical QA tools
    @mcp.tool(annotations=RW)
    def create_research_brief(
        genre: str,
        bpm_min: float,
        bpm_max: float,
        target_key: str,
        reference_artists: list[str],
        reference_tracks: list[str],
        tutorial_sources: list[str],
        do_rules: list[str],
        dont_rules: list[str],
        subgenre: str = "",
        chosen_pack_family: str = "",
        chosen_serum_presets: list[str] | None = None,
        prefer_oneshots: bool = True,
        max_loops: int = 4,
    ) -> dict[str, Any]:
        """Store and validate a GenreBible research brief before building any track."""
        bible = build_research_brief(
            genre=genre,
            subgenre=subgenre,
            bpm_range=[bpm_min, bpm_max],
            target_key=target_key,
            reference_artists=reference_artists,
            reference_tracks=reference_tracks,
            tutorial_sources=tutorial_sources,
            do_rules=do_rules,
            dont_rules=dont_rules,
            chosen_pack_family=chosen_pack_family or None,
            chosen_serum_presets=chosen_serum_presets,
            prefer_oneshots=prefer_oneshots,
            max_loops=max_loops,
        )
        return bible

    @mcp.tool(annotations=RO)
    def check_research_readiness(brief: dict[str, Any] | None = None, plan: dict[str, Any] | None = None) -> dict[str, Any]:
        """Verify GenreBible completeness and optionally audit a track plan against DO/DON'T rules."""
        val = validate_research_brief(brief)
        if plan and brief and val["ready_to_produce"]:
            val["plan_check"] = check_arrangement_against_bible(plan, brief)
        return val

    @mcp.tool(annotations=RW)
    def index_pack(root_dir: str, pack_name: str = "", db_path: str = "") -> dict[str, Any]:
        """Incrementally analyze audio samples (key/Camelot/BPM/role/kit family/dynamics) and Serum 2 presets into SQLite."""
        return index_sample_pack(
            Path(root_dir),
            db_path=Path(db_path) if db_path else None,
            pack_name=pack_name or None,
        )

    @mcp.tool(annotations=RO)
    def inspect_sample(
        sample_path: str,
        num_segments: int = 8,
        target_key: str = "",
    ) -> dict[str, Any]:
        """Deeply analyze any audio sample from start to end: loudness/true-peak/phase, silence & click risks, true attack/decay, onsets/swing/BPM, f0 pitch drop/note/cents, full-duration spectrum, 8-segment evolution timeline, and actionable mix notes."""
        return inspect_sample_deep(
            Path(sample_path),
            num_segments=num_segments,
            target_key=target_key or None,
        )

    @mcp.tool(annotations=RO)
    def compare_two_samples(
        sample_a_path: str,
        sample_b_path: str,
        target_key: str = "",
    ) -> dict[str, Any]:
        """Compare two audio samples side-by-side across punch, loudness, brightness, pitch, stereo width, sub phase, and key fit."""
        return compare_samples(
            Path(sample_a_path),
            Path(sample_b_path),
            target_key=target_key or None,
        )

    @mcp.tool(annotations=RO)
    def search_sample_index(
        pack: str = "",
        role: str = "",
        asset_type: str = "",
        kit_family: str = "",
        target_key: str = "",
        max_camelot_distance: int = 2,
        text: str = "",
        limit: int = 30,
        db_path: str = "",
    ) -> list[dict[str, Any]]:
        """Query the MIR sample index by role, kit family, asset type, and Camelot harmonic compatibility."""
        return query_indexed_samples(
            db_path=Path(db_path) if db_path else None,
            pack=pack or None,
            role=role or None,
            asset_type=asset_type or None,
            kit_family=kit_family or None,
            target_key=target_key or None,
            max_camelot_distance=max_camelot_distance,
            text=text or None,
            limit=limit,
        )

    @mcp.tool(annotations=RO)
    def select_coherent_kit(
        target_key: str,
        target_bpm: float,
        pack: str = "",
        preferred_family: str = "",
        prefer_oneshots: bool = True,
        max_loops: int = 4,
        db_path: str = "",
    ) -> dict[str, Any]:
        """Build a key-locked, stretch-safe, kit-coherent sample palette and matching Serum 2 preset list."""
        return build_coherent_kit(
            db_path=Path(db_path) if db_path else None,
            pack=pack or None,
            target_key=target_key,
            target_bpm=target_bpm,
            preferred_family=preferred_family or None,
            prefer_oneshots=prefer_oneshots,
            max_loops=max_loops,
        )

    @mcp.tool(annotations=RO)
    def inspect_serum2_patch(preset_path: str, sample_dir: str = "") -> dict[str, Any]:
        """Inspect a .SerumPreset (XferJson header, tags, converter status) and optionally match pack audio renders."""
        pp = Path(preset_path)
        info = inspect_serum2_preset(pp)
        if sample_dir and Path(sample_dir).is_dir():
            wavs = [p for p in Path(sample_dir).rglob("*.wav") if not p.name.startswith(".")][:400]
            info["matched_samples"] = match_presets_to_samples([pp], wavs)
        return info

    @mcp.tool(annotations=RW)
    def build_serum2_preset_rack(
        preset_path: str,
        output_adg_path: str,
        vst3_cid_hex: str,
        parameter_ids: list[int],
        rack_name: str = "",
    ) -> dict[str, Any]:
        """Build a Live 12 .adg Instrument Rack with a real Serum 2 .SerumPreset embedded (fails closed if converter missing)."""
        return build_serum2_rack_with_preset(
            Path(preset_path),
            Path(output_adg_path),
            vst3_cid_hex,
            parameter_ids,
            rack_name=rack_name or None,
        )

    @mcp.tool(annotations=RO)
    def analyze_serum2_patch(preset_path: str) -> dict[str, Any]:
        """Deeply decode a .SerumPreset: oscillators, wavetables, filters, envelopes, LFOs, macros, mod matrix, FX chain, and sonic profile."""
        return analyze_serum2_preset(Path(preset_path))

    @mcp.tool(annotations=RO)
    def diff_serum2_patches(preset_a_path: str, preset_b_path: str) -> dict[str, Any]:
        """Structurally diff two .SerumPreset files across oscillators, filters, envs, macros, mod matrix, and FX rack."""
        return diff_serum2_presets(Path(preset_a_path), Path(preset_b_path))

    @mcp.tool(annotations=RO)
    def search_serum2_library(
        preset_dir: str,
        category: str = "",
        filter_type: str = "",
        min_unison: int = 0,
        require_sub: bool = False,
        fx_required: str = "",
        trait: str = "",
        text: str = "",
        limit: int = 25,
    ) -> dict[str, Any]:
        """Analyze and search a .SerumPreset library by synthesis attributes (category, filter, unison, sub, FX, sonic traits)."""
        return search_serum2_presets(
            Path(preset_dir),
            category=category or None,
            filter_type=filter_type or None,
            min_unison=min_unison,
            require_sub=require_sub,
            fx_required=fx_required or None,
            trait=trait or None,
            text=text or None,
            limit=limit,
        )

    @mcp.tool(annotations=RO)
    def serum2_recipe_from_audio(audio_path: str, hint_name: str = "") -> dict[str, Any]:
        """Extract a [HEURISTIC] Serum 2 synthesis recipe (osc/unison/sub/filter/ADSR/FX) from a reference WAV."""
        arr, sr = load_audio_file(Path(audio_path))
        return recipe_from_audio(arr, sr, hint_name=hint_name or Path(audio_path).stem)

    @mcp.tool(annotations=RW)
    def create_serum2_patch(
        output_path: str,
        name: str,
        archetype: str = "",
        recipe: dict[str, Any] | None = None,
        author: str = "Ultimate Ableton MCP",
        description: str = "",
        tags: list[str] | None = None,
        base_preset_path: str = "",
        output_adg_path: str = "",
        vst3_cid_hex: str = "",
        parameter_ids: list[int] | None = None,
    ) -> dict[str, Any]:
        """Create a validated .SerumPreset (and optional Live 12 .adg rack) from an archetype or custom recipe.

        Available archetypes: speed_garage_bass, dancehall_wobble_bass, reese_bass, acid_303_bass,
        ukg_organ_chord, donk_pluck, warm_pad, bright_lead, clean_sub.
        """
        if archetype and archetype not in SERUM2_ARCHETYPES:
            raise ValueError(f"Unknown archetype {archetype!r}. Valid: {sorted(SERUM2_ARCHETYPES)}")
        return create_serum2_preset(
            Path(output_path),
            name=name,
            archetype=archetype or None,
            recipe=recipe,
            author=author,
            description=description,
            tags=tags,
            base_preset_path=Path(base_preset_path) if base_preset_path else None,
            output_adg_path=Path(output_adg_path) if output_adg_path else None,
            vst3_cid_hex=vst3_cid_hex or None,
            parameter_ids=parameter_ids,
        )

    @mcp.tool(annotations=RO)
    def check_midi_harmony_tool(
        tracks_notes: dict[str, list[dict[str, Any]]],
        target_key: str,
        allow_tensions: bool = False,
    ) -> dict[str, Any]:
        """Check concurrent MIDI tracks for minor-2nd clashes, low-register mud, and out-of-scale notes before writing."""
        return check_midi_harmony(tracks_notes, target_key=target_key, allow_tensions=allow_tensions)

    @mcp.tool(annotations=RO)
    def audit_musical_quality(
        audio_path: str,
        target_key: str = "",
        kit_families_used: list[str] | None = None,
        stretch_warnings: list[str] | None = None,
    ) -> dict[str, Any]:
        """Audit audio for key clash, Plomp-Levelt roughness, phase-vocoder smearing, and kit coherence."""
        arr, sr = load_audio_file(Path(audio_path))
        return evaluate_musical_quality(
            arr,
            sr,
            target_key=target_key or None,
            kit_families_used=kit_families_used,
            stretch_warnings=stretch_warnings,
        )

    @mcp.tool(annotations=RW)
    def verify_arrangement_sections(
        sections: list[dict[str, Any]],
        active_track_indices: list[int] | None = None,
    ) -> dict[str, Any]:
        """Sweep playhead across every arrangement section in Live 12 to catch silent clips (e.g. Complex warp bug)."""
        timeline = build_section_timeline(sections) if sections and "start_beat" not in sections[0] else sections
        return verify_arrangement_meters(bridge, timeline, active_track_indices)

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
