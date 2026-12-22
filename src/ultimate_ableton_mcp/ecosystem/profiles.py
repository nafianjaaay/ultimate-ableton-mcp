"""P2 ecosystem modules: hardware control surface profiles, multi-agent producer roles, local BM25 knowledge search, event bus, Live 12.4 SDK probe, dashboard HTML, and fail-closed optional adapters."""

from __future__ import annotations

import collections
import html
import math
import os
import re
import time
from typing import Any

from ..music.genres import GENRE_BLUEPRINTS, LIVE12_SYNTH_PRESETS
from ..music.recipes import DEVICE_CHAINS

CONTROL_SURFACE_PROFILES: dict[str, dict[str, Any]] = {
    "push_3": {
        "name": "Ableton Push 3",
        "grid": "8x8 MPE pads",
        "encoders": 8,
        "midi_mode": "MPE + User Mode",
        "recommended_cc": {"macros": list(range(71, 79)), "swing": 14, "tempo": 15, "master": 79},
    },
    "push_2": {
        "name": "Ableton Push 2",
        "grid": "8x8 velocity pads",
        "encoders": 8,
        "midi_mode": "Standard MIDI / User Mode",
        "recommended_cc": {"macros": list(range(71, 79)), "swing": 14, "tempo": 15, "master": 79},
    },
    "launchpad_pro": {
        "name": "Novation Launchpad Pro Mk3",
        "grid": "8x8 RGB pads",
        "encoders": 0,
        "midi_mode": "Programmer Mode",
        "recommended_cc": {"faders": list(range(21, 29)), "session_nav": [91, 92, 93, 94]},
    },
    "apc40_mk2": {
        "name": "Akai APC40 MkII",
        "grid": "5x8 clip launch matrix",
        "encoders": 16,
        "midi_mode": "Ableton Live Mode",
        "recommended_cc": {"track_faders": [7] * 8, "device_knobs": list(range(16, 24)), "crossfader": 15},
    },
}

PRODUCER_ROLES: dict[str, dict[str, Any]] = {
    "researcher": {
        "goal": "Research genre leaders, flagship tracks, and production tutorials into a verified GenreBible before building.",
        "tools": ["create_research_brief", "check_research_readiness", "index_sample_pack", "build_coherent_kit"],
        "guardrail": "Never start arrangement or write MIDI until reference artists, tracks, tutorials, DO/DONT rules, and kit family are verified.",
    },
    "arranger": {
        "goal": "Structure song sections, transitions, contrast, and MIDI density across bars.",
        "tools": ["build_arrangement", "generate_transition", "manage_scene", "duplicate_object", "genre_blueprint"],
        "guardrail": "Never touch master limiter or destructive delete without user request.",
    },
    "sound_designer": {
        "goal": "Load synths, expose VST3 racks, save/morph snapshots, and sculpt timbre.",
        "tools": ["browser_load", "expose_plugin_rack", "device_snapshot", "set_device_parameter_by_display", "edit_vital_patch"],
        "guardrail": "Always save a 'before' snapshot before dramatic parameter edits.",
    },
    "mixer": {
        "goal": "Balance levels in dB, carve masking, configure sidechains and return buses.",
        "tools": ["set_track_mixer", "return_tracks", "track_sub_routing", "check_stem_masking", "set_sidechain_source"],
        "guardrail": "Honor protected_tracks stored in the Producer Brief.",
    },
    "mastering_engineer": {
        "goal": "Hit target LUFS, true peak ceiling, sub mono safety, and reference balance.",
        "tools": ["apply_device_chain", "compare_reference_audio", "listen_audio_file", "hear_audio_diff", "measure_meters"],
        "guardrail": "Keep true peak <= -1.0 dBTP for streaming unless club target requested.",
    },
    "critic": {
        "goal": "Audit changes numerically, catch silent tracks/clipping/masking regressions, and propose rollbacks.",
        "tools": ["critique_mix_session", "check_track_audio_sanity", "hear_audio_diff", "rollback_clip_edit"],
        "guardrail": "Label every claim with [MEASURED], [MODEL], [HEURISTIC], or [TASTE].",
    },
}

_LIVE_QUIRKS_KB = [
    ("volume_curve", "Ableton volume slider maps 0.85 normalized to 0.0 dB and 1.0 to +6.0 dB. Always prefer volume_db."),
    ("undo_blindspots", "Track name, color_index, solo, and arm changes are excluded from Live's native Undo stack."),
    ("asio_loopback", "Exclusive ASIO drivers bypass Windows WASAPI loopback; use Live Resampling or M4L tap if capture is silent."),
    ("vst3_configure", "Large VST3 plugins like Serum 2 and Pro-Q 4 expose 0 params until exposed via an .adg rack with ParamIDs."),
    ("clip_gain_anchor", "Audio clip gain slider puts 0.0 dB near 0.4 normalized, not 0.5 or 0.85."),
    ("sub_phase", "Check sub-bass phase correlation below 150 Hz; keep kick and sub mono for club translation."),
    ("collapsed_group_select", "Selecting a child track inside a folded Group Track raises 'The given Track is invisible'; browser_load and apply_device_chain auto-unfold folded groups."),
    ("play_before_jump", "In Live 12.3, play() resets to start_marker and continue_playing() resets to last stopped time; call play() then jump_to_time() to start cleanly at an arbitrary beat."),
    ("set_loop_order", "Setting loop_start before shrinking loop_length can raise 'Cannot set the Loopstart behind the Songlength'; set loop_length first when moving forward."),
    ("limiter_input_gain", "Ableton Live 12's Limiter names its drive parameter 'Input Gain' (not 'Gain'), with True Peak ceiling parameter 'Ceiling'."),
    ("instrument_replace", "Loading an instrument onto a MIDI track that already holds an instrument replaces it in place (device_count_after == device_count_before)."),
    ("complex_warp_silent", "In Live 12.3, >=64-beat audio clips set to warp_mode=4 (Complex) and duplicated to Arrangement before decode can play silent; prefer warp_mode=0 (Beats) for exact-BPM stems and sweep live meters."),
    ("unwarped_loop_end_secs", "Setting warping=False on an audio clip before duplicate_clip_to_arrangement causes Live 12.3 to use duration_seconds as beat length (truncating the clip). Keep warping=True."),
    ("eq8_enum_readback", "EQ Eight '1 Filter Type A' uses integer enum 0..7 (0=HP48, 1=HP12, 6=LP12, 7=LP48). Always assert str_for_value readback."),
    ("delete_group_child", "Live cannot delete the last child track inside a collapsed group; unfold the group or delete the group track itself."),
    ("serum2_preset_cbor", "Raw .SerumPreset bytes injected into SetState silently revert to Init; translate XferJson+zstd CBOR into both processor and controller states via serum2-preset-loader."),
]


def _tokenize(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9]+", text.lower()) if len(t) > 1]


def search_producer_kb(query: str, *, top_k: int = 6) -> list[dict[str, Any]]:
    """Dependency-free BM25-style search over bundled genre blueprints, chains, synth presets, and Live quirks."""
    docs: list[dict[str, str]] = []
    for k, v in DEVICE_CHAINS.items():
        docs.append({"id": f"chain:{k}", "kind": "device_chain", "text": f"{k} {v['description']} " + " ".join(d[0] for d in v["devices"])})
    for k, v in GENRE_BLUEPRINTS.items():
        docs.append({"id": f"genre:{k}", "kind": "genre_blueprint", "text": f"{k} bpm {v['bpm_range']} key {v['key_hint']} lufs {v['target_lufs']} {v['drums']}"})
    for k, v in LIVE12_SYNTH_PRESETS.items():
        docs.append({"id": f"synth:{k}", "kind": "live12_synth", "text": f"{k} {v['device']} {v['role']} {v['params']}"})
    for k, text in _LIVE_QUIRKS_KB:
        docs.append({"id": f"quirk:{k}", "kind": "live_quirk", "text": text})

    q_toks = _tokenize(query)
    if not q_toks:
        return docs[:top_k]

    doc_toks = [_tokenize(d["text"]) for d in docs]
    avgdl = sum(len(t) for t in doc_toks) / max(1, len(doc_toks))
    n_docs = len(docs)
    df: dict[str, int] = collections.Counter()
    for toks in doc_toks:
        for tok in set(toks):
            df[tok] += 1

    scored: list[tuple[float, dict[str, str]]] = []
    for d, toks in zip(docs, doc_toks, strict=True):
        tf = collections.Counter(toks)
        score = 0.0
        for qt in q_toks:
            if tf[qt] == 0:
                continue
            idf = math.log(1.0 + (n_docs - df[qt] + 0.5) / (df[qt] + 0.5))
            denom = tf[qt] + 1.2 * (1.0 - 0.75 + 0.75 * len(toks) / max(1.0, avgdl))
            score += idf * (tf[qt] * 2.2) / denom
        if score > 0:
            scored.append((round(score, 4), d))
    scored.sort(key=lambda x: -x[0])
    return [{"score": s, **d} for s, d in scored[:top_k]]


class SessionEventBus:
    """Bounded in-memory pub/sub ring buffer for observer events (no background threads)."""

    def __init__(self, maxlen: int = 256):
        self._events: collections.deque[dict[str, Any]] = collections.deque(maxlen=maxlen)
        self._seq = 0

    def publish(self, event_type: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        self._seq += 1
        evt = {"seq": self._seq, "ts": round(time.time(), 3), "type": event_type, "payload": payload or {}}
        self._events.append(evt)
        return evt

    def poll(self, since_seq: int = 0) -> list[dict[str, Any]]:
        return [e for e in self._events if e["seq"] > since_seq]


def probe_extensions_sdk(live_version: str = "12.3.2") -> dict[str, Any]:
    """Report honestly whether Ableton's official Extensions SDK (.ablx) is available on this Live version."""
    parts = [int(p) for p in re.findall(r"\d+", live_version)[:3]]
    while len(parts) < 3:
        parts.append(0)
    supported = tuple(parts) >= (12, 4, 5)
    return {
        "live_version": live_version,
        "required_version": "12.4.5",
        "sdk_available": supported,
        "active_bridge": "tcp_ndjson_v2",
        "note": (
            "Extensions SDK host may be enabled."
            if supported
            else "Live < 12.4.5 detected; using primary TCP NDJSON Remote Script bridge."
        ),
    }


def check_optional_modality(kind: str) -> dict[str, Any]:
    """Fail-closed status check for optional voice, vision-GUI, and text-to-audio integrations."""
    k = kind.strip().lower()
    if k == "voice":
        enabled = os.environ.get("ULTIMATE_ABLETON_ENABLE_VOICE") == "1"
        return {"modality": "voice", "enabled": enabled, "reason": "Opt-in via ULTIMATE_ABLETON_ENABLE_VOICE=1 (local Whisper/TTS)."}
    if k == "vision_gui":
        enabled = os.environ.get("ULTIMATE_ABLETON_ENABLE_VISION_GUI") == "1"
        return {"modality": "vision_gui", "enabled": enabled, "reason": "Opt-in via ULTIMATE_ABLETON_ENABLE_VISION_GUI=1 for non-automatable VST GUIs."}
    if k == "text_to_audio":
        enabled = os.environ.get("ULTIMATE_ABLETON_ENABLE_GEN_AUDIO") == "1"
        return {"modality": "text_to_audio", "enabled": enabled, "reason": "Opt-in via ULTIMATE_ABLETON_ENABLE_GEN_AUDIO=1 (4 GB VRAM sequential policy or API)."}
    raise ValueError("kind must be voice, vision_gui, or text_to_audio")


def render_studio_dashboard_html(session_title: str = "Ultimate Ableton MCP", metrics: dict[str, Any] | None = None) -> str:
    """Generate a self-contained Dark Obsidian Liquid Glass status dashboard HTML snapshot."""
    m = metrics or {}
    safe_title = html.escape(session_title)
    rows = "".join(
        f'<div class="card"><div class="k">{html.escape(str(k))}</div><div class="v">{html.escape(str(v))}</div></div>'
        for k, v in m.items()
    ) or '<div class="card"><div class="k">Status</div><div class="v">Ready</div></div>'
    return (
        "<!doctype html><html lang='en'><head><meta charset='utf-8'/>"
        f"<title>{safe_title}</title>"
        "<style>body{margin:0;padding:32px;background:#05070b;color:#f5f7fa;font-family:'Segoe UI',sans-serif;}"
        ".glass{border-radius:24px;padding:20px;background:rgba(16,22,32,.62);border:1px solid rgba(255,255,255,.16);"
        "backdrop-filter:blur(18px);max-width:860px;margin:auto;}"
        ".grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:12px;margin-top:16px;}"
        ".card{border-radius:14px;padding:12px;background:rgba(255,255,255,.04);border:1px solid rgba(255,255,255,.08);}"
        ".k{font-size:11px;color:#98a3b3;}.v{font-size:18px;font-weight:700;margin-top:4px;font-family:Consolas,monospace;}"
        f"</style></head><body><div class='glass'><h1>{safe_title}</h1><div class='grid'>{rows}</div></div></body></html>"
    )
