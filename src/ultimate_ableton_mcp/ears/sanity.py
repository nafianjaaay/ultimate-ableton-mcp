"""Symbolic MIDI vs Acoustic audio sanity checker catching silent or misrouted Live tracks."""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from .dsp import spectral_bands_db, to_mono


def check_track_sanity(
    track_name: str,
    midi_notes: list[dict[str, Any]],
    audio: np.ndarray,
    sample_rate: int,
    *,
    is_muted: bool = False,
    expected_role: str | None = None,
    silence_threshold_db: float = -55.0,
) -> dict[str, Any]:
    """Compare written MIDI against captured track PCM to flag silent/choked/wrong-register output."""
    mono = to_mono(audio)
    rms = float(np.sqrt(np.mean(mono ** 2))) if mono.size else 0.0
    rms_db = round(max(-120.0, 20.0 * math.log10(rms)), 2) if rms > 1e-12 else -120.0
    bands = spectral_bands_db(mono, sample_rate) if mono.size else {}
    issues: list[dict[str, str]] = []

    if midi_notes and is_muted:
        issues.append({"code": "TRACK_MUTED", "detail": f"'{track_name}' has {len(midi_notes)} MIDI notes but track is muted."})
    elif midi_notes and rms_db <= silence_threshold_db:
        issues.append({
            "code": "SILENT_WITH_MIDI",
            "detail": (
                f"'{track_name}' has {len(midi_notes)} MIDI notes yet output RMS is {rms_db} dBFS. "
                "Check missing sample, closed filter cutoff, unloaded instrument, muted Drum Rack pad, or choking sidechain."
            ),
        })

    if expected_role == "bass" and rms_db > silence_threshold_db:
        low_e = max(bands.get("sub", -120.0), bands.get("low_bass", -120.0))
        mid_e = max(bands.get("upper_mids", -120.0), bands.get("presence", -120.0))
        if low_e < mid_e - 8.0:
            issues.append({
                "code": "BASS_REGISTER_HIGH",
                "detail": f"'{track_name}' is labeled bass, but 1-4 kHz dominates sub/low-bass by >8 dB (wrong octave or HPF left on).",
            })

    if expected_role == "pad" and rms_db > silence_threshold_db and bands.get("sub", -120.0) > bands.get("mids", -120.0) + 3.0:
        issues.append({
            "code": "PAD_SUB_BLEED",
            "detail": f"'{track_name}' pad carries heavy sub (<60 Hz) energy; consider a 90-120 Hz high-pass filter.",
        })

    return {
        "evidence": "[MEASURED]",
        "track": track_name,
        "midi_note_count": len(midi_notes),
        "rms_db": rms_db,
        "ok": len(issues) == 0,
        "issues": issues,
    }
