"""Pure arrangement transition builders and clip unrolling helpers."""

from __future__ import annotations

import math
from typing import Any


def clip_segments(clip: dict[str, Any]) -> list[tuple[float, float, float]]:
    """Return (arrangement_start, clip_time, length) stretches, unrolling loops."""
    pos, end = float(clip["start_time"]), float(clip["end_time"])
    marker = float(clip.get("start_marker", 0.0))
    if not clip.get("looping", True):
        return [(pos, marker, end - pos)] if end > pos else []
    ls, le = float(clip["loop_start"]), float(clip["loop_end"])
    loop_len = le - ls
    first = le - marker
    if first <= 0 or loop_len <= 0:
        first, marker = loop_len, ls
    segs: list[tuple[float, float, float]] = []
    while pos < end - 1e-9 and first > 0:
        length = min(first, end - pos)
        segs.append((pos, marker, length))
        pos += length
        first, marker = loop_len, ls
    return segs


def unroll_notes(notes: list[dict[str, Any]], clip: dict[str, Any], start: float, end: float) -> list[dict[str, Any]]:
    """Flatten looped clip notes into absolute arrangement beats inside [start, end)."""
    out: list[dict[str, Any]] = []
    for pos, clip_t, length in clip_segments(clip):
        for n in notes:
            offset = float(n["start_time"]) - clip_t
            if not 0.0 <= offset < length:
                continue
            at = pos + offset
            if not start <= at < end:
                continue
            dur = min(float(n["duration"]), length - offset, end - at)
            copy = {k: v for k, v in n.items() if k != "note_id"}
            copy["start_time"] = round(at, 6)
            copy["duration"] = round(dur, 6)
            out.append(copy)
    out.sort(key=lambda x: (x["start_time"], x["pitch"]))
    return out


def cut_gap(notes: list[dict[str, Any]], start: float, end: float) -> list[dict[str, Any]]:
    """Create a breath of silence between [start, end) by trimming or dropping notes."""
    kept: list[dict[str, Any]] = []
    for n in notes:
        at, dur = float(n["start_time"]), float(n["duration"])
        if start <= at < end:
            continue
        if at < start < at + dur:
            n = dict(n, duration=round(start - at, 6))
        kept.append(n)
    return kept


def build_snare_roll(start_beat: float, beats: float = 4.0, pitch: int = 38) -> list[dict[str, Any]]:
    """Generate an accelerating build-up snare roll (1/4 -> 1/8 -> 1/16) with rising velocity."""
    notes: list[dict[str, Any]] = []
    t = 0.0
    while t < beats - 1e-6:
        frac = t / max(beats, 1e-6)
        step = 1.0 if frac < 0.25 else (0.5 if frac < 0.6 else 0.25)
        vel = 58.0 + 62.0 * frac
        notes.append({
            "pitch": pitch,
            "start_time": round(start_beat + t, 4),
            "duration": round(step * 0.85, 4),
            "velocity": round(min(127.0, vel), 1),
            "probability": 1.0,
            "mute": False,
        })
        t += step
    return notes


def build_automation_sweep(
    start_time: float,
    end_time: float,
    start_value: float,
    end_value: float,
    *,
    steps: int = 16,
    curve: str = "exp",
) -> list[dict[str, float]]:
    """Generate non-zero-duration automation steps for Live's insert_step() API."""
    count = max(2, int(steps))
    total = float(end_time) - float(start_time)
    if total <= 0:
        raise ValueError("end_time must be greater than start_time")
    dur = round(total / count, 6)
    pts: list[dict[str, float]] = []
    for i in range(count):
        x = i / (count - 1)
        y = x * x if curve == "exp" else (math.sqrt(x) if curve == "log" else x)
        val = start_value + (end_value - start_value) * y
        pts.append({"time": round(start_time + i * dur, 6), "duration": dur, "value": round(val, 6)})
    return pts


def build_section_plan(sections: list[dict[str, Any]], *, beats_per_bar: int = 4) -> dict[str, Any]:
    """Convert [{name, bars, scene_index, muted_tracks}] into absolute beat ranges & locators."""
    cursor = 0.0
    planned: list[dict[str, Any]] = []
    locators: list[dict[str, Any]] = []
    for sec in sections:
        bars = max(1, int(sec.get("bars", 8)))
        length = float(bars * beats_per_bar)
        name = str(sec.get("name", "Section"))
        planned.append({
            "name": name,
            "scene_index": int(sec.get("scene_index", 0)),
            "start_beat": cursor,
            "end_beat": cursor + length,
            "length_beats": length,
            "bars": bars,
            "muted_tracks": list(sec.get("muted_tracks", [])),
        })
        locators.append({"time": cursor, "name": name})
        cursor += length
    return {"total_beats": cursor, "total_bars": int(cursor / beats_per_bar), "sections": planned, "locators": locators}
