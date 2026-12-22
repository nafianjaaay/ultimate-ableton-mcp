"""Studio-clean grouped arrangement blueprint and post-build live section meter sweep."""

from __future__ import annotations

import time
from typing import Any

GROUP_COLOR_MAP: dict[str, int] = {
    "VOCAL": 22,
    "DRUMS": 14,
    "BASS": 41,
    "SYNTHS": 55,
    "FX": 11,
}

SECTION_COLOR_MAP: dict[str, int] = {
    "INTRO": 11,
    "BUILD": 10,
    "BUILD 1": 10,
    "BUILD 2": 10,
    "DROP": 14,
    "DROP 1": 14,
    "DROP 2": 15,
    "BREAK": 41,
    "BREAKDOWN": 41,
    "OUTRO": 55,
}


def build_section_timeline(sections: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Compute exact beat boundaries, scene indices, and color indices for section-split clips."""
    cur = 0.0
    out: list[dict[str, Any]] = []
    for idx, sec in enumerate(sections):
        name = str(sec["name"]).strip().upper()
        bars = max(1, int(sec["bars"]))
        beats = bars * 4.0
        out.append({
            "scene_index": idx,
            "name": name,
            "bars": bars,
            "start_beat": cur,
            "end_beat": cur + beats,
            "length_beats": beats,
            "color_index": SECTION_COLOR_MAP.get(name, 11),
            "layers": list(sec.get("layers") or []),
        })
        cur += beats
    return out


def verify_arrangement_meters(
    bridge: Any,
    sections: list[dict[str, Any]],
    active_track_indices: list[int] | None = None,
    *,
    settle_seconds: float = 0.65,
    silence_threshold: float = 0.005,
) -> dict[str, Any]:
    """Sweep playhead across every section midpoint in Live to catch silent clips (e.g. Complex warp bug)."""
    silent_sections: list[dict[str, Any]] = []
    readings: list[dict[str, Any]] = []
    try:
        bridge.call("transport", {"action": "play"})
        for sec in sections:
            start_b = float(sec.get("start_beat", sec.get("time", 0.0)))
            length_b = float(sec.get("length_beats", 8.0))
            probe_b = start_b + min(4.0, length_b * 0.25)
            bridge.call("transport", {"action": "jump_to_time", "time": probe_b})
            time.sleep(settle_seconds)
            ov = bridge.call("get_session_overview")
            m_l = float(ov.get("master", {}).get("meter_left", 0.0))
            m_r = float(ov.get("master", {}).get("meter_right", 0.0))
            master_pk = max(m_l, m_r)
            tr_peaks: dict[str, float] = {}
            if active_track_indices:
                tracks = ov.get("tracks", [])
                for ti in active_track_indices:
                    if 0 <= ti < len(tracks):
                        t = tracks[ti]
                        tr_peaks[t["name"]] = round(max(float(t.get("meter_left", 0.0)), float(t.get("meter_right", 0.0))), 3)
            rec = {
                "section": sec.get("name", f"@{start_b}"),
                "probe_beat": round(probe_b, 2),
                "master_peak": round(master_pk, 3),
                "tracks": tr_peaks,
            }
            readings.append(rec)
            if master_pk <= silence_threshold:
                silent_sections.append(rec)
    finally:
        bridge.call("transport", {"action": "stop"})
        bridge.call("transport", {"action": "jump_to_time", "time": 0.0})

    return {
        "evidence": "[MEASURED]",
        "ok": len(silent_sections) == 0,
        "section_count": len(readings),
        "silent_section_count": len(silent_sections),
        "silent_sections": silent_sections,
        "readings": readings,
    }
