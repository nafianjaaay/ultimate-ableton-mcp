"""Compact bar|beat MIDI notation codec cutting LLM token overhead while staying lossless."""

from __future__ import annotations

import re
from typing import Any

from .theory import NOTE_NAMES, note_name_to_pitch_class

_LINE_RE = re.compile(
    r"^(?P<bar>\d+)\|(?P<beat>\d+(?:\.\d+)?)\s+"
    r"(?P<pitch>[A-Ga-g][#b]?-?\d+)\s+"
    r"(?P<dur>\d+(?:\.\d+)?)\s+"
    r"v(?P<vel>\d+(?:\.\d+)?)"
    r"(?:\s+p(?P<prob>\d+(?:\.\d+)?))?"
    r"(?P<mute>\s+M)?$"
)


def pitch_to_name(pitch: int) -> str:
    p = max(0, min(127, int(pitch)))
    octave = (p // 12) - 1
    return f"{NOTE_NAMES[p % 12]}{octave}"


def name_to_pitch(name: str) -> int:
    m = re.match(r"^([A-Ga-g][#b]?)(-?\d+)$", name.strip())
    if not m:
        raise ValueError(f"Invalid pitch name '{name}'")
    pc = note_name_to_pitch_class(m.group(1))
    octave = int(m.group(2))
    pitch = (octave + 1) * 12 + pc
    if not 0 <= pitch <= 127:
        raise ValueError(f"Pitch '{name}' out of MIDI range 0-127")
    return pitch


def encode_clip_notation(notes: list[dict[str, Any]], *, beats_per_bar: int = 4) -> str:
    """Format MIDI notes into compact lines: '1|0.00 C3 1.00 v100 p1.00'."""
    ordered = sorted(
        notes,
        key=lambda n: (
            float(n.get("start_time", n.get("t", 0.0))),
            int(n.get("pitch", n.get("p", 60))),
        ),
    )
    lines: list[str] = []
    for n in ordered:
        t = float(n.get("start_time", n.get("t", 0.0)))
        bar = int(t // beats_per_bar) + 1
        beat = t - (bar - 1) * beats_per_bar
        p = int(n.get("pitch", n.get("p", 60)))
        d = float(n.get("duration", n.get("d", 0.25)))
        v = float(n.get("velocity", n.get("v", 100.0)))
        pr = float(n.get("probability", n.get("pr", 1.0)))
        muted = bool(n.get("mute", n.get("m", False)))
        line = f"{bar}|{beat:.3f} {pitch_to_name(p)} {d:.3f} v{v:.0f}"
        if abs(pr - 1.0) > 1e-3:
            line += f" p{pr:.2f}"
        if muted:
            line += " M"
        lines.append(line)
    return "\n".join(lines)


def decode_clip_notation(text: str, *, beats_per_bar: int = 4) -> list[dict[str, Any]]:
    """Parse bar|beat lines back into extended MIDI note dictionaries."""
    notes: list[dict[str, Any]] = []
    for lineno, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        m = _LINE_RE.match(line)
        if not m:
            raise ValueError(f"Invalid notation on line {lineno}: '{line}'")
        bar = int(m.group("bar"))
        beat = float(m.group("beat"))
        start_time = round((bar - 1) * beats_per_bar + beat, 6)
        notes.append({
            "pitch": name_to_pitch(m.group("pitch")),
            "start_time": start_time,
            "duration": float(m.group("dur")),
            "velocity": float(m.group("vel")),
            "probability": float(m.group("prob")) if m.group("prob") else 1.0,
            "mute": bool(m.group("mute")),
            "velocity_deviation": 0.0,
            "release_velocity": 64.0,
        })
    return notes
