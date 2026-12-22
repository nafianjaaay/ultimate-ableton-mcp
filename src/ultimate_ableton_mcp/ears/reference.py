"""P1 Reference track comparison (spectral EQ/LUFS/dynamic matching) and pure DSP key/BPM estimation."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
from scipy import signal

from .dsp import analyze_audio, to_mono

NOTE_NAMES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
_MAJOR_PROFILE = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
_MINOR_PROFILE = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])

_BAND_CENTERS_HZ = {
    "sub": 40,
    "bass": 90,
    "upper_bass": 160,
    "low_mids": 350,
    "mids": 1000,
    "upper_mids": 2800,
    "presence": 5500,
    "brilliance": 10000,
    "air": 15000,
}


def compare_to_reference(
    mix_audio: np.ndarray,
    mix_sr: int,
    ref_audio: np.ndarray,
    ref_sr: int,
    *,
    eq_threshold_db: float = 2.0,
) -> dict[str, Any]:
    """Compare mix against a reference track and propose bounded EQ Eight and loudness moves."""
    mix_m = analyze_audio(mix_audio, mix_sr)
    ref_m = analyze_audio(ref_audio, ref_sr)

    lufs_delta = round(float(ref_m["lufs"]) - float(mix_m["lufs"]), 2)
    crest_delta = round(float(mix_m["crest_db"]) - float(ref_m["crest_db"]), 2)
    width_delta = round(float(mix_m["stereo_width"]) - float(ref_m["stereo_width"]), 2)
    sub_corr_delta = round(float(mix_m["sub_phase_correlation"]) - float(ref_m["sub_phase_correlation"]), 2)

    band_deltas: dict[str, float] = {}
    eq_moves: list[dict[str, Any]] = []
    mix_bands = mix_m.get("bands_9_db", {})
    ref_bands = ref_m.get("bands_9_db", {})

    # Loudness-normalize band shapes before measuring tonal balance difference.
    mix_mean = float(np.mean(list(mix_bands.values()))) if mix_bands else 0.0
    ref_mean = float(np.mean(list(ref_bands.values()))) if ref_bands else 0.0
    for bname, center_hz in _BAND_CENTERS_HZ.items():
        if bname not in mix_bands or bname not in ref_bands:
            continue
        diff = round((float(mix_bands[bname]) - mix_mean) - (float(ref_bands[bname]) - ref_mean), 2)
        band_deltas[bname] = diff
        if abs(diff) >= eq_threshold_db:
            corr = max(-6.0, min(6.0, round(-diff * 0.75, 2)))
            eq_moves.append({
                "band": bname,
                "freq_hz": center_hz,
                "mix_vs_ref_db": diff,
                "suggested_gain_db": corr,
                "q": 1.2 if abs(diff) < 4.0 else 0.8,
            })

    return {
        "evidence": "[MEASURED]",
        "mix_lufs": mix_m["lufs"],
        "ref_lufs": ref_m["lufs"],
        "lufs_gain_needed_db": lufs_delta,
        "crest_delta_db": crest_delta,
        "stereo_width_delta": width_delta,
        "sub_phase_delta": sub_corr_delta,
        "band_deltas_db": band_deltas,
        "suggested_eq_moves": eq_moves,
        "dynamics_note": (
            "Mix is noticeably more dynamic than reference; consider gentle bus compression."
            if crest_delta > 3.0
            else (
                "Mix is more squashed than reference; ease limiter/compressor threshold."
                if crest_delta < -3.0
                else "Dynamic range matches reference within 3 dB."
            )
        ),
    }


def estimate_key_and_bpm(audio: np.ndarray, sample_rate: int) -> dict[str, Any]:
    """Lightweight pure-numpy/scipy BPM (onset autocorrelation) and musical key (Krumhansl chroma)."""
    mono = to_mono(audio)
    if mono.size < sample_rate // 2:
        raise ValueError("Audio too short for key/BPM estimation (need >= 0.5s)")

    # 1. Chroma via FFT bins mapped to 12 pitch classes.
    nperseg = min(4096, mono.size)
    freqs, _t, spec = signal.spectrogram(mono, fs=sample_rate, nperseg=nperseg, noverlap=nperseg // 2)
    mag = np.sqrt(np.maximum(spec, 0.0)).mean(axis=1)
    chroma = np.zeros(12, dtype=np.float64)
    valid = (freqs >= 60.0) & (freqs <= 4200.0)
    for f, m in zip(freqs[valid], mag[valid], strict=True):
        midi = 69.0 + 12.0 * math.log2(float(f) / 440.0)
        pc = int(round(midi)) % 12
        chroma[pc] += float(m)
    if chroma.sum() > 0:
        chroma /= chroma.sum()

    best_score = -2.0
    best_key = "C major"
    for shift in range(12):
        maj_r = float(np.corrcoef(chroma, np.roll(_MAJOR_PROFILE, shift))[0, 1])
        min_r = float(np.corrcoef(chroma, np.roll(_MINOR_PROFILE, shift))[0, 1])
        if not math.isnan(maj_r) and maj_r > best_score:
            best_score = maj_r
            best_key = f"{NOTE_NAMES[shift]} major"
        if not math.isnan(min_r) and min_r > best_score:
            best_score = min_r
            best_key = f"{NOTE_NAMES[shift]} minor"

    # 2. BPM via rectified energy novelty autocorrelation over 60..190 BPM.
    hop = max(128, sample_rate // 100)
    n_frames = mono.size // hop
    if n_frames >= 80:
        rms = np.sqrt(np.mean(mono[: n_frames * hop].reshape(n_frames, hop) ** 2, axis=1))
        novelty = np.maximum(0.0, np.diff(rms, prepend=rms[0]))
        novelty -= novelty.mean()
        ac = np.correlate(novelty, novelty, mode="full")[len(novelty) - 1 :]
        fps = sample_rate / hop
        min_lag = max(1, int(fps * 60.0 / 190.0))
        max_lag = min(len(ac) - 1, int(fps * 60.0 / 60.0))
        if max_lag > min_lag:
            lag = min_lag + int(np.argmax(ac[min_lag : max_lag + 1]))
            bpm = round(float(60.0 * fps / lag), 1)
        else:
            bpm = 0.0
    else:
        bpm = 0.0

    return {
        "evidence": "[HEURISTIC]",
        "estimated_key": best_key,
        "key_confidence": round(max(0.0, best_score), 3),
        "estimated_bpm": bpm,
        "chroma": [round(float(x), 4) for x in chroma],
    }
