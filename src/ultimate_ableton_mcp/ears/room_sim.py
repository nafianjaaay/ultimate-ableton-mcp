"""Virtual acoustic translation checks (phone speaker, car cabin, club mono, quiet listening)."""

from __future__ import annotations

from typing import Any

import numpy as np
from scipy import signal

from .dsp import analyze_audio, ensure_2d, phase_correlation, sub_phase_correlation, to_mono


def _biquad_highpass(audio: np.ndarray, sample_rate: int, cutoff_hz: float, order: int = 4) -> np.ndarray:
    nyq = sample_rate * 0.5
    if cutoff_hz >= nyq:
        return audio.copy()
    sos = signal.butter(order, cutoff_hz / nyq, btype="highpass", output="sos")
    return np.column_stack([signal.sosfiltfilt(sos, audio[:, ch]) for ch in range(audio.shape[1])])


def _biquad_lowshelf_boost(audio: np.ndarray, sample_rate: int, freq_hz: float, gain_db: float) -> np.ndarray:
    nyq = sample_rate * 0.5
    lo, hi = max(20.0, freq_hz * 0.65) / nyq, min(nyq * 0.95, freq_hz * 1.45) / nyq
    if lo >= hi:
        return audio.copy()
    sos = signal.butter(2, [lo, hi], btype="bandpass", output="sos")
    scale = (10.0 ** (gain_db / 20.0)) - 1.0
    boosted = np.column_stack([signal.sosfiltfilt(sos, audio[:, ch]) for ch in range(audio.shape[1])])
    return audio + boosted * scale


def simulate_translation(audio: np.ndarray, sample_rate: int) -> dict[str, Any]:
    """Evaluate how a mix translates across phone, car, club mono PA, and quiet playback."""
    arr = ensure_2d(audio)
    base = analyze_audio(arr, sample_rate)

    # Phone: mono + steep 350 Hz HPF
    phone_mono = _biquad_highpass(to_mono(arr)[:, None], sample_rate, 350.0, order=4)
    phone_stats = analyze_audio(phone_mono, sample_rate)
    phone_drop_db = round(phone_stats["rms_db"] - base["rms_db"], 2)

    # Club mono PA: stereo folded to mono
    mono_sum = to_mono(arr)[:, None]
    mono_stats = analyze_audio(mono_sum, sample_rate)
    mono_loss_db = round(mono_stats["rms_db"] - base["rms_db"], 2)

    # Car cabin: +4.5 dB resonance around 100 Hz
    car = _biquad_lowshelf_boost(arr, sample_rate, 100.0, 4.5)
    car_stats = analyze_audio(car, sample_rate)

    # Quiet listening proxy: mild bass loss relative to 2-4 kHz sensitivity
    quiet = _biquad_highpass(arr, sample_rate, 75.0, order=2)
    quiet_stats = analyze_audio(quiet, sample_rate)

    warnings: list[dict[str, str]] = []
    if mono_loss_db < -3.0:
        warnings.append({
            "target": "club_mono",
            "detail": f"Mono fold-down loses {abs(mono_loss_db):.1f} dB RMS (phase cancellation).",
        })
    if sub_phase_correlation(arr, sample_rate) < 0.3 and base["rms_db"] > -45.0:
        warnings.append({
            "target": "club_mono",
            "detail": "Sub-150 Hz stereo divergence will weaken bass on mono club systems.",
        })
    if phone_drop_db < -10.0 and base["rms_db"] > -45.0:
        warnings.append({
            "target": "phone_speaker",
            "detail": f"Mix loses {abs(phone_drop_db):.1f} dB below 350 Hz; bass may vanish on small speakers without upper harmonics.",
        })
    if car_stats["true_peak_db"] > 0.0:
        warnings.append({
            "target": "car_cabin",
            "detail": f"Low-end cabin resonance pushes effective peak to {car_stats['true_peak_db']} dBTP.",
        })

    return {
        "evidence": "[HEURISTIC]",
        "baseline_rms_db": base["rms_db"],
        "stereo_phase": phase_correlation(arr),
        "targets": {
            "phone_speaker": {"rms_db": phone_stats["rms_db"], "loss_vs_full_db": phone_drop_db},
            "club_mono": {"rms_db": mono_stats["rms_db"], "loss_vs_stereo_db": mono_loss_db},
            "car_cabin": {"rms_db": car_stats["rms_db"], "low_bass_db": car_stats["bands_9_db"]["low_bass"]},
            "quiet_listening": {"rms_db": quiet_stats["rms_db"], "presence_db": quiet_stats["bands_9_db"]["presence"]},
        },
        "warnings": warnings,
    }
