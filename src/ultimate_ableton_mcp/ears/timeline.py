"""Bar-aligned perceptual timeline mapping energy, transients, brightness, and drop contrast."""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from .dsp import ensure_2d, spectral_bands_db, spectral_centroid_hz, stereo_width, to_mono


def _rms_db(arr: np.ndarray) -> float:
    rms = float(np.sqrt(np.mean(arr ** 2)))
    return round(max(-120.0, 20.0 * math.log10(rms)), 2) if rms > 1e-12 else -120.0


def _transient_density(mono: np.ndarray, sample_rate: int) -> float:
    hop = max(128, int(sample_rate * 0.02))
    n = mono.size // hop
    if n < 3:
        return 0.0
    env = np.sqrt(np.mean(mono[: n * hop].reshape(n, hop) ** 2, axis=1))
    diff = np.maximum(0.0, np.diff(env))
    thresh = float(np.mean(diff) + 1.5 * np.std(diff))
    if thresh <= 1e-6:
        return 0.0
    onsets = int(np.sum((diff[1:] > thresh) & (diff[1:] >= diff[:-1])))
    dur = mono.size / sample_rate
    return round(onsets / max(dur, 1e-6), 2)


def build_bar_timeline(
    audio: np.ndarray,
    sample_rate: int,
    *,
    bpm: float = 120.0,
    beats_per_bar: int = 4,
) -> dict[str, Any]:
    """Slice captured PCM into musical bars and summarize energy/dynamics/timbre per bar."""
    if bpm <= 0:
        raise ValueError("bpm must be positive")
    arr = ensure_2d(audio)
    bar_seconds = (60.0 / bpm) * beats_per_bar
    samples_per_bar = max(256, int(round(bar_seconds * sample_rate)))
    bar_count = arr.shape[0] // samples_per_bar
    if bar_count == 0:
        bar_count = 1
        samples_per_bar = arr.shape[0]

    bars: list[dict[str, Any]] = []
    for i in range(bar_count):
        seg = arr[i * samples_per_bar : (i + 1) * samples_per_bar]
        mono = to_mono(seg)
        bands = spectral_bands_db(seg, sample_rate)
        bars.append({
            "bar": i + 1,
            "start_s": round(i * bar_seconds, 3),
            "rms_db": _rms_db(seg),
            "centroid_hz": spectral_centroid_hz(seg, sample_rate),
            "transient_rate_hz": _transient_density(mono, sample_rate),
            "stereo_width": stereo_width(seg),
            "sub_db": bands["sub"],
            "low_bass_db": bands["low_bass"],
        })

    # Detect largest energy jump between adjacent bars (useful for drop-impact checks).
    max_jump: dict[str, Any] = {"from_bar": None, "to_bar": None, "delta_db": 0.0}
    max_abs_delta = 0.0
    for i in range(1, len(bars)):
        d = round(bars[i]["rms_db"] - bars[i - 1]["rms_db"], 2)
        if abs(d) > max_abs_delta:
            max_abs_delta = abs(d)
            max_jump = {"from_bar": bars[i - 1]["bar"], "to_bar": bars[i]["bar"], "delta_db": d}

    warnings: list[str] = []
    if len(bars) >= 8:
        rms_vals = [b["rms_db"] for b in bars]
        if max(rms_vals) - min(rms_vals) < 1.5 and max(rms_vals) > -40.0:
            warnings.append("Energy range across 8+ bars is under 1.5 dB; arrangement may sound flat or static.")

    return {
        "evidence": "[MEASURED]",
        "bpm": bpm,
        "beats_per_bar": beats_per_bar,
        "bar_count": len(bars),
        "bars": bars,
        "largest_energy_jump": max_jump,
        "warnings": warnings,
    }
