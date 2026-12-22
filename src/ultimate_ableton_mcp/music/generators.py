"""Musical MIDI generators: Euclidean rhythms, 7 genre drum kits, chords, basslines, humanize."""

from __future__ import annotations

import random
from typing import Any

from .theory import chord_pitches, note_name_to_pitch_class, voice_lead_chord

# General MIDI / standard Ableton Drum Rack pad pitches.
DRUM_PADS = {"kick": 36, "snare": 38, "clap": 39, "rim": 37, "closed_hat": 42, "open_hat": 46, "perc": 43}

DRUM_PATTERNS_16: dict[str, dict[str, list[int]]] = {
    "house": {
        "kick": [0, 4, 8, 12],
        "clap": [4, 12],
        "closed_hat": [2, 6, 10, 14],
        "open_hat": [14],
    },
    "techno": {
        "kick": [0, 4, 8, 12],
        "closed_hat": [2, 6, 10, 14],
        "clap": [4, 12],
        "rim": [3, 11],
    },
    "trap": {
        "kick": [0, 6, 10],
        "snare": [8],
        "closed_hat": [0, 2, 4, 6, 8, 9, 10, 11, 12, 14],
    },
    "dnb": {
        "kick": [0, 10],
        "snare": [4, 12],
        "closed_hat": [0, 2, 4, 6, 8, 10, 12, 14],
    },
    "lofi": {
        "kick": [0, 7, 10],
        "snare": [4, 12],
        "closed_hat": [0, 2, 4, 6, 8, 10, 12, 14],
    },
    "hiphop": {
        "kick": [0, 3, 10],
        "snare": [4, 12],
        "closed_hat": [0, 2, 4, 6, 8, 10, 12, 14],
    },
    "ukg": {
        "kick": [0, 10],
        "snare": [4, 12],
        "closed_hat": [2, 5, 6, 10, 13, 14],
        "perc": [7, 15],
    },
}


def euclidean_pattern(pulses: int, steps: int, rotation: int = 0) -> list[int]:
    """Generate Bjorklund Euclidean rhythm as a binary list of length `steps`."""
    if steps <= 0:
        raise ValueError("steps must be > 0")
    pulses = max(0, min(pulses, steps))
    if pulses == 0:
        return [0] * steps
    pattern = [1 if ((i * pulses) % steps) < pulses else 0 for i in range(steps)]
    r = rotation % steps
    return pattern[-r:] + pattern[:-r] if r else pattern


def generate_drum_pattern(style: str, *, bars: int = 1, seed: int = 7) -> list[dict[str, Any]]:
    key = style.lower().strip()
    if key not in DRUM_PATTERNS_16:
        raise ValueError(f"Unknown drum style '{style}'. Available: {sorted(DRUM_PATTERNS_16)}")
    rng = random.Random(seed)
    template = DRUM_PATTERNS_16[key]
    notes: list[dict[str, Any]] = []
    for bar in range(max(1, bars)):
        offset = bar * 4.0
        for part, hits in template.items():
            pitch = DRUM_PADS[part]
            for step in hits:
                vel = 112.0 if part == "kick" else (96.0 if part in ("snare", "clap") else rng.uniform(68.0, 96.0))
                if key == "lofi" and step % 2 == 0 and part == "closed_hat":
                    vel += 8.0
                swing = 0.04 if (key in ("lofi", "hiphop", "ukg") and step % 2 == 1) else 0.0
                notes.append({
                    "pitch": pitch,
                    "start_time": round(offset + step * 0.25 + swing, 4),
                    "duration": 0.2,
                    "velocity": round(min(127.0, vel), 1),
                    "probability": 1.0,
                    "mute": False,
                })
    return notes


def generate_chord_progression(
    symbols: list[str],
    *,
    beats_per_chord: float = 4.0,
    octave: int = 3,
    velocity: float = 84.0,
    voice_lead: bool = True,
) -> list[dict[str, Any]]:
    notes: list[dict[str, Any]] = []
    prev: list[int] = []
    for idx, sym in enumerate(symbols):
        raw = chord_pitches(sym, octave=octave)
        voicing = voice_lead_chord(prev, raw) if (voice_lead and prev) else raw
        prev = voicing
        t = idx * beats_per_chord
        for p in voicing:
            notes.append({
                "pitch": p,
                "start_time": round(t, 4),
                "duration": round(beats_per_chord * 0.96, 4),
                "velocity": velocity,
                "probability": 1.0,
                "mute": False,
            })
    return notes


def generate_bassline(symbols: list[str], *, beats_per_chord: float = 4.0, octave: int = 1, style: str = "root_pulse") -> list[dict[str, Any]]:
    notes: list[dict[str, Any]] = []
    for idx, sym in enumerate(symbols):
        root_s = sym[:2] if len(sym) >= 2 and sym[1] in ("#", "b") else sym[:1]
        pitch = (octave + 1) * 12 + note_name_to_pitch_class(root_s)
        t0 = idx * beats_per_chord
        if style == "offbeat":
            step = 0.5
            while step < beats_per_chord:
                notes.append({"pitch": pitch, "start_time": round(t0 + step, 4), "duration": 0.35, "velocity": 102.0, "probability": 1.0, "mute": False})
                step += 1.0
        else:
            notes.append({"pitch": pitch, "start_time": round(t0, 4), "duration": round(beats_per_chord * 0.9, 4), "velocity": 105.0, "probability": 1.0, "mute": False})
    return notes


def humanize_notes(notes: list[dict[str, Any]], *, timing_jitter: float = 0.015, velocity_jitter: float = 8.0, seed: int = 42) -> list[dict[str, Any]]:
    rng = random.Random(seed)
    out = []
    for n in notes:
        c = dict(n)
        t = float(c.get("start_time", 0.0)) + rng.uniform(-timing_jitter, timing_jitter)
        v = float(c.get("velocity", 90.0)) + rng.uniform(-velocity_jitter, velocity_jitter)
        c["start_time"] = round(max(0.0, t), 5)
        c["velocity"] = round(max(1.0, min(127.0, v)), 1)
        out.append(c)
    return out
