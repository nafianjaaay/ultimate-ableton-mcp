"""Music theory, key/chord detection, voice leading, and Turkish makam (.ascl) tuning."""

from __future__ import annotations

from typing import Any

NOTE_NAMES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
FLAT_NAMES = ("C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B")

SCALES: dict[str, tuple[int, ...]] = {
    "major": (0, 2, 4, 5, 7, 9, 11),
    "minor": (0, 2, 3, 5, 7, 8, 10),
    "dorian": (0, 2, 3, 5, 7, 9, 10),
    "phrygian": (0, 1, 3, 5, 7, 8, 10),
    "lydian": (0, 2, 4, 6, 7, 9, 11),
    "mixolydian": (0, 2, 4, 5, 7, 9, 10),
    "locrian": (0, 1, 3, 5, 6, 8, 10),
    "harmonic_minor": (0, 2, 3, 5, 7, 8, 11),
    "melodic_minor": (0, 2, 3, 5, 7, 9, 11),
    "pentatonic_major": (0, 2, 4, 7, 9),
    "pentatonic_minor": (0, 3, 5, 7, 10),
    "blues": (0, 3, 5, 6, 7, 10),
    "whole_tone": (0, 2, 4, 6, 8, 10),
}

# Comma steps in Arel-Ezgi-Uzdilek 53-TET system (sum = 53 commas / octave).
MAKAM_COMMAS: dict[str, tuple[int, ...]] = {
    "hicaz": (5, 12, 5, 9, 4, 9, 9),
    "rast": (9, 8, 5, 9, 9, 8, 5),
    "ussak": (8, 5, 9, 9, 4, 9, 9),
    "nihavend": (9, 4, 9, 9, 4, 9, 9),
    "kurdi": (4, 9, 9, 9, 4, 9, 9),
    "segah": (5, 9, 9, 8, 5, 9, 8),
    "saba": (8, 5, 5, 13, 4, 9, 9),
}

CHORD_INTERVALS: dict[str, tuple[int, ...]] = {
    "": (0, 4, 7),
    "maj": (0, 4, 7),
    "m": (0, 3, 7),
    "min": (0, 3, 7),
    "dim": (0, 3, 6),
    "aug": (0, 4, 8),
    "sus2": (0, 2, 7),
    "sus4": (0, 5, 7),
    "maj7": (0, 4, 7, 11),
    "7": (0, 4, 7, 10),
    "m7": (0, 3, 7, 10),
    "m7b5": (0, 3, 6, 10),
    "dim7": (0, 3, 6, 9),
    "add9": (0, 4, 7, 14),
    "m9": (0, 3, 7, 10, 14),
    "maj9": (0, 4, 7, 11, 14),
}


def note_name_to_pitch_class(name: str) -> int:
    clean = name.strip().capitalize()
    for idx, n in enumerate(NOTE_NAMES):
        if clean == n:
            return idx
    for idx, n in enumerate(FLAT_NAMES):
        if clean == n:
            return idx
    raise ValueError(f"Unknown note name '{name}'")


def scale_pitches(root: str | int, scale_name: str, octave: int = 3) -> list[int]:
    pc = note_name_to_pitch_class(root) if isinstance(root, str) else int(root) % 12
    key = scale_name.lower().replace(" ", "_")
    if key not in SCALES:
        raise ValueError(f"Unknown scale '{scale_name}'")
    base = (octave + 1) * 12 + pc
    return [base + step for step in SCALES[key]]


def chord_pitches(symbol: str, octave: int = 3) -> list[int]:
    s = symbol.strip()
    if len(s) >= 2 and s[1] in ("#", "b"):
        root_s, qual = s[:2], s[2:]
    else:
        root_s, qual = s[:1], s[1:]
    pc = note_name_to_pitch_class(root_s)
    if qual not in CHORD_INTERVALS:
        raise ValueError(f"Unknown chord quality '{qual}' in '{symbol}'")
    base = (octave + 1) * 12 + pc
    return [base + iv for iv in CHORD_INTERVALS[qual]]


def voice_lead_chord(prev_voicing: list[int], next_chord_pcs: list[int], *, low: int = 48, high: int = 79) -> list[int]:
    """Shift next chord's inversions/octaves to minimize total semitone motion from prev_voicing."""
    if not prev_voicing:
        return sorted(p for p in next_chord_pcs)
    center = sum(prev_voicing) / len(prev_voicing)
    pcs = [p % 12 for p in next_chord_pcs]
    chosen: list[int] = []
    for pc in pcs:
        candidates = [p for p in range(low, high + 1) if p % 12 == pc]
        if not candidates:
            chosen.append(int(round(center / 12) * 12 + pc))
            continue
        best = min(candidates, key=lambda c: min(abs(c - pv) for pv in prev_voicing) + 0.1 * abs(c - center))
        chosen.append(best)
    return sorted(chosen)


def snap_pitch_to_scale(pitch: int, root: str | int, scale_name: str) -> int:
    pc_root = note_name_to_pitch_class(root) if isinstance(root, str) else int(root) % 12
    key = scale_name.lower().replace(" ", "_")
    allowed = {(pc_root + s) % 12 for s in SCALES[key]}
    if pitch % 12 in allowed:
        return pitch
    for delta in (1, -1, 2, -2):
        cand = pitch + delta
        if 0 <= cand <= 127 and cand % 12 in allowed:
            return cand
    return pitch


def detect_key_from_notes(notes: list[dict[str, Any]]) -> dict[str, Any]:
    """Match note pitch-class histogram against major/minor/modal profiles; break ties by first note."""
    if not notes:
        return {"root": "C", "scale": "major", "confidence": 0.0}
    hist = [0.0] * 12
    for n in notes:
        p = int(n.get("pitch", n.get("p", 60))) % 12
        dur = float(n.get("duration", n.get("d", 0.25)))
        hist[p] += max(0.05, dur)
    first_pc = int(notes[0].get("pitch", notes[0].get("p", 60))) % 12
    total = sum(hist) or 1.0
    best = ("C", "major", -1.0)
    for root in range(12):
        for sname in ("major", "minor", "dorian", "phrygian"):
            allowed = {(root + s) % 12 for s in SCALES[sname]}
            in_key = sum(hist[i] for i in allowed) / total
            tonic_bonus = 0.08 * (hist[root] / total)
            first_bonus = 0.02 if root == first_pc else 0.0
            score = in_key + tonic_bonus + first_bonus
            if score > best[2]:
                best = (NOTE_NAMES[root], sname, score)
    return {"root": best[0], "scale": best[1], "confidence": round(min(1.0, best[2]), 3)}


def export_makam_ascl(makam_name: str, reference_hz: float = 440.0) -> str:
    """Export an Ableton Live 12 .ascl tuning file using 53-TET comma steps."""
    key = makam_name.lower().strip()
    if key not in MAKAM_COMMAS:
        raise ValueError(f"Unknown makam '{makam_name}'. Available: {sorted(MAKAM_COMMAS)}")
    steps = MAKAM_COMMAS[key]
    comma_cents = 1200.0 / 53.0
    acc = 0
    lines = [
        f"! {key}.ascl",
        f"! Generated by Ultimate Ableton MCP ({key}, 53-TET Arel-Ezgi-Uzdilek)",
        f"Makam {key.capitalize()}",
        f" {len(steps)}",
        "!",
    ]
    for step in steps:
        acc += step
        lines.append(f" {acc * comma_cents:.4f}")
    lines.append(f"!@ABL REFERENCE_PITCH 4 9 {reference_hz:.2f}")
    return "\n".join(lines) + "\n"
