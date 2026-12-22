"""Layer 1: Deterministic audio measurements (BS.1770-4 LUFS, 4x true peak, phase, spectrum)."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pyloudnorm as pyln
from scipy import signal

BANDS_9: tuple[tuple[str, float, float], ...] = (
    ("sub", 20.0, 60.0),
    ("low_bass", 60.0, 120.0),
    ("upper_bass", 120.0, 250.0),
    ("low_mids", 250.0, 500.0),
    ("mids", 500.0, 1000.0),
    ("upper_mids", 1000.0, 2000.0),
    ("presence", 2000.0, 4000.0),
    ("brilliance", 4000.0, 8000.0),
    ("air", 8000.0, 16000.0),
)

THIRD_OCTAVES = (
    25.0, 31.5, 40.0, 50.0, 63.0, 80.0, 100.0, 125.0, 160.0, 200.0,
    250.0, 315.0, 400.0, 500.0, 630.0, 800.0, 1000.0, 1250.0, 1600.0, 2000.0,
    2500.0, 3150.0, 4000.0, 5000.0, 6300.0, 8000.0, 10000.0, 12500.0, 16000.0,
)


def _db(linear: float, floor: float = -120.0) -> float:
    return round(max(floor, 20.0 * math.log10(linear)), 2) if linear > 1e-12 else floor


def _power_db(power: float, floor: float = -120.0) -> float:
    return round(max(floor, 10.0 * math.log10(power)), 2) if power > 1e-18 else floor


def ensure_2d(audio: np.ndarray) -> np.ndarray:
    arr = np.asarray(audio, dtype=np.float64)
    if arr.ndim == 1:
        return arr[:, None]
    if arr.ndim == 2:
        return arr
    raise ValueError(f"Expected 1D or 2D audio array, got shape {arr.shape}")


def to_mono(audio: np.ndarray) -> np.ndarray:
    return ensure_2d(audio).mean(axis=1)


def integrated_lufs(audio: np.ndarray, sample_rate: int) -> float:
    arr = ensure_2d(audio)
    if arr.shape[0] < int(0.4 * sample_rate):
        rms = float(np.sqrt(np.mean(arr ** 2)))
        return _db(rms)
    meter = pyln.Meter(sample_rate)
    val = float(meter.integrated_loudness(arr))
    if not math.isfinite(val):
        return -120.0
    return round(val, 2)


def true_peak_db(audio: np.ndarray, oversample: int = 4) -> float:
    arr = ensure_2d(audio)
    if arr.shape[0] == 0:
        return -120.0
    peak = 0.0
    for ch in range(arr.shape[1]):
        up = signal.resample_poly(arr[:, ch], oversample, 1)
        peak = max(peak, float(np.max(np.abs(up))))
    return _db(peak)


def phase_correlation(audio: np.ndarray) -> float:
    arr = ensure_2d(audio)
    if arr.shape[1] < 2:
        return 1.0
    left, right = arr[:, 0], arr[:, 1]
    denom = float(np.sqrt(np.sum(left ** 2) * np.sum(right ** 2)))
    if denom <= 1e-12:
        return 1.0
    return round(float(np.clip(np.sum(left * right) / denom, -1.0, 1.0)), 4)


def sub_phase_correlation(audio: np.ndarray, sample_rate: int, cutoff_hz: float = 150.0) -> float:
    arr = ensure_2d(audio)
    if arr.shape[1] < 2 or arr.shape[0] < 64:
        return 1.0
    nyq = sample_rate * 0.5
    if cutoff_hz >= nyq:
        return phase_correlation(arr)
    sos = signal.butter(4, cutoff_hz / nyq, btype="lowpass", output="sos")
    low = np.column_stack([signal.sosfiltfilt(sos, arr[:, 0]), signal.sosfiltfilt(sos, arr[:, 1])])
    return phase_correlation(low)


def stereo_width(audio: np.ndarray) -> float:
    arr = ensure_2d(audio)
    if arr.shape[1] < 2:
        return 0.0
    mid = 0.5 * (arr[:, 0] + arr[:, 1])
    side = 0.5 * (arr[:, 0] - arr[:, 1])
    mid_e = float(np.sum(mid ** 2))
    side_e = float(np.sum(side ** 2))
    total = mid_e + side_e
    if total <= 1e-18:
        return 0.0
    return round(side_e / total, 4)


def spectral_bands_db(audio: np.ndarray, sample_rate: int, bands: tuple[tuple[str, float, float], ...] = BANDS_9) -> dict[str, float]:
    mono = to_mono(audio)
    if mono.size == 0:
        return {name: -120.0 for name, _, _ in bands}
    window = np.hanning(mono.size)
    spec = np.fft.rfft(mono * window)
    power = (np.abs(spec) ** 2) / max(1.0, float(np.sum(window ** 2)))
    freqs = np.fft.rfftfreq(mono.size, 1.0 / sample_rate)
    out: dict[str, float] = {}
    for name, lo, hi in bands:
        mask = (freqs >= lo) & (freqs < hi)
        out[name] = _power_db(float(np.sum(power[mask]))) if np.any(mask) else -120.0
    return out


def third_octave_db(audio: np.ndarray, sample_rate: int) -> dict[str, float]:
    factor = 2.0 ** (1.0 / 6.0)
    bands = tuple((f"{fc:g}", fc / factor, fc * factor) for fc in THIRD_OCTAVES)
    return spectral_bands_db(audio, sample_rate, bands=bands)


def spectral_centroid_hz(audio: np.ndarray, sample_rate: int) -> float:
    mono = to_mono(audio)
    if mono.size == 0:
        return 0.0
    mag = np.abs(np.fft.rfft(mono * np.hanning(mono.size)))
    freqs = np.fft.rfftfreq(mono.size, 1.0 / sample_rate)
    total = float(np.sum(mag))
    if total <= 1e-12:
        return 0.0
    return round(float(np.sum(freqs * mag) / total), 1)


def analyze_audio(audio: np.ndarray, sample_rate: int) -> dict[str, Any]:
    """Return full Layer-1 deterministic measurements and basic heuristic alerts."""
    arr = ensure_2d(audio)
    if arr.shape[0] == 0:
        raise ValueError("Cannot analyze empty audio buffer")

    sample_peak = float(np.max(np.abs(arr)))
    rms = float(np.sqrt(np.mean(arr ** 2)))
    dc_offset = float(np.mean(arr))
    clipped_samples = int(np.sum(np.abs(arr) >= 0.9999))
    lufs = integrated_lufs(arr, sample_rate)
    tp = true_peak_db(arr)
    peak_db = _db(sample_peak)
    rms_db = _db(rms)
    crest = round(peak_db - rms_db, 2) if rms > 1e-12 else 0.0
    corr = phase_correlation(arr)
    sub_corr = sub_phase_correlation(arr, sample_rate)
    width = stereo_width(arr)
    bands = spectral_bands_db(arr, sample_rate)
    centroid = spectral_centroid_hz(arr, sample_rate)

    alerts: list[dict[str, str]] = []
    if clipped_samples > 0 or tp > 0.0:
        alerts.append({"evidence": "[MEASURED]", "code": "CLIPPING", "detail": f"True peak {tp} dBTP with {clipped_samples} clipped samples."})
    if abs(dc_offset) > 0.005:
        alerts.append({"evidence": "[MEASURED]", "code": "DC_OFFSET", "detail": f"DC offset {dc_offset:.4f} exceeds 0.005."})
    if sub_corr < 0.2 and rms_db > -45.0:
        alerts.append({"evidence": "[MEASURED]", "code": "SUB_PHASE_CANCEL", "detail": f"Sub-150 Hz phase correlation {sub_corr} risks mono cancellation."})
    if corr < 0.0 and rms_db > -45.0:
        alerts.append({"evidence": "[MEASURED]", "code": "PHASE_NEGATIVE", "detail": f"Overall stereo phase correlation {corr} is negative."})
    if bands["low_mids"] > bands["mids"] + 6.0 and rms_db > -45.0:
        alerts.append({"evidence": "[HEURISTIC]", "code": "LOW_MID_BUILDUP", "detail": "250-500 Hz exceeds 500-1000 Hz by over 6 dB (potential mud)."})

    return {
        "evidence": "[MEASURED]",
        "duration_seconds": round(arr.shape[0] / sample_rate, 3),
        "sample_rate": sample_rate,
        "channels": arr.shape[1],
        "lufs": lufs,
        "true_peak_db": tp,
        "sample_peak_db": peak_db,
        "rms_db": rms_db,
        "crest_db": crest,
        "dc_offset": round(dc_offset, 6),
        "clipped_samples": clipped_samples,
        "phase_correlation": corr,
        "sub_phase_correlation": sub_corr,
        "stereo_width": width,
        "spectral_centroid_hz": centroid,
        "bands_9_db": bands,
        "alerts": alerts,
    }
