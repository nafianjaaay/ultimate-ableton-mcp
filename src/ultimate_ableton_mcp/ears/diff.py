"""Loudness-matched before/after audio diff with explicit regression detection."""

from __future__ import annotations

from typing import Any

import numpy as np

from .dsp import analyze_audio, ensure_2d, integrated_lufs, to_mono
from .musical_qa import artifact_smearing_proxy, sensory_dissonance_proxy


def match_loudness(target: np.ndarray, reference_lufs: float, sample_rate: int) -> np.ndarray:
    arr = ensure_2d(target)
    current = integrated_lufs(arr, sample_rate)
    if current <= -70.0 or reference_lufs <= -70.0:
        return arr
    gain_db = max(-24.0, min(24.0, reference_lufs - current))
    return arr * (10.0 ** (gain_db / 20.0))


def hear_diff(
    before: np.ndarray,
    after: np.ndarray,
    sample_rate: int,
    *,
    loudness_match: bool = True,
    target_lufs: float | None = None,
) -> dict[str, Any]:
    """Compare two takes of the same passage and flag regressions automatically."""
    b_stats = analyze_audio(before, sample_rate)
    a_raw_stats = analyze_audio(after, sample_rate)

    if loudness_match:
        matched_after = match_loudness(after, b_stats["lufs"], sample_rate)
        a_stats = analyze_audio(matched_after, sample_rate)
    else:
        a_stats = a_raw_stats

    band_deltas = {
        band: round(a_stats["bands_9_db"][band] - b_stats["bands_9_db"][band], 2)
        for band in b_stats["bands_9_db"]
    }

    regressions: list[dict[str, str]] = []
    improvements: list[dict[str, str]] = []

    if a_raw_stats["clipped_samples"] > b_stats["clipped_samples"]:
        regressions.append({
            "code": "NEW_CLIPPING",
            "detail": f"Clipped samples increased from {b_stats['clipped_samples']} to {a_raw_stats['clipped_samples']}.",
        })
    elif a_raw_stats["clipped_samples"] < b_stats["clipped_samples"]:
        improvements.append({
            "code": "LESS_CLIPPING",
            "detail": f"Clipped samples reduced from {b_stats['clipped_samples']} to {a_raw_stats['clipped_samples']}.",
        })

    if a_raw_stats["true_peak_db"] > 0.0 and a_raw_stats["true_peak_db"] > b_stats["true_peak_db"] + 0.2:
        regressions.append({
            "code": "TRUE_PEAK_WORSE",
            "detail": f"True peak rose from {b_stats['true_peak_db']} to {a_raw_stats['true_peak_db']} dBTP.",
        })

    if a_stats["sub_phase_correlation"] < b_stats["sub_phase_correlation"] - 0.15 and a_stats["sub_phase_correlation"] < 0.3:
        regressions.append({
            "code": "SUB_PHASE_WORSE",
            "detail": f"Sub-150 Hz phase correlation dropped from {b_stats['sub_phase_correlation']} to {a_stats['sub_phase_correlation']}.",
        })

    if band_deltas["low_mids"] > 2.0 and a_stats["bands_9_db"]["low_mids"] > a_stats["bands_9_db"]["mids"] + 4.0:
        regressions.append({
            "code": "MORE_MUD",
            "detail": f"Low-mids (250-500 Hz) rose by +{band_deltas['low_mids']} dB.",
        })
    elif band_deltas["low_mids"] < -1.5 and b_stats["bands_9_db"]["low_mids"] > b_stats["bands_9_db"]["mids"] + 4.0:
        improvements.append({
            "code": "LESS_MUD",
            "detail": f"Low-mids (250-500 Hz) decreased by {band_deltas['low_mids']} dB.",
        })

    if target_lufs is not None:
        err_before = abs(b_stats["lufs"] - target_lufs)
        err_after = abs(a_raw_stats["lufs"] - target_lufs)
        if err_after < err_before - 0.3:
            improvements.append({
                "code": "CLOSER_TO_TARGET_LUFS",
                "detail": f"Distance to {target_lufs} LUFS shrank from {err_before:.2f} to {err_after:.2f} LU.",
            })
        elif err_after > err_before + 0.5:
            regressions.append({
                "code": "FARTHER_FROM_TARGET_LUFS",
                "detail": f"Distance to {target_lufs} LUFS grew from {err_before:.2f} to {err_after:.2f} LU.",
            })

    # Perceptual/musical regression guards: never report 'improved' if roughness or smearing spikes!
    b_rough = sensory_dissonance_proxy(to_mono(before), sample_rate)
    a_rough = sensory_dissonance_proxy(to_mono(after), sample_rate)
    if a_rough > b_rough + 0.12 and a_rough >= 0.45:
        regressions.append({
            "code": "ROUGHNESS_WORSE",
            "detail": f"Sensory dissonance/roughness rose from {b_rough:.3f} to {a_rough:.3f}.",
        })
    b_smear = artifact_smearing_proxy(to_mono(before), sample_rate)["smear_risk"]
    a_smear = artifact_smearing_proxy(to_mono(after), sample_rate)["smear_risk"]
    if a_smear > b_smear + 0.12 and a_smear >= 0.50:
        regressions.append({
            "code": "ARTIFACT_SMEAR_WORSE",
            "detail": f"Artifact/smearing risk rose from {b_smear:.3f} to {a_smear:.3f}.",
        })

    return {
        "evidence": "[MEASURED]",
        "loudness_matched": loudness_match,
        "lufs_delta_raw": round(a_raw_stats["lufs"] - b_stats["lufs"], 2),
        "true_peak_delta_db": round(a_raw_stats["true_peak_db"] - b_stats["true_peak_db"], 2),
        "crest_delta_db": round(a_stats["crest_db"] - b_stats["crest_db"], 2),
        "width_delta": round(a_stats["stereo_width"] - b_stats["stereo_width"], 4),
        "centroid_delta_hz": round(a_stats["spectral_centroid_hz"] - b_stats["spectral_centroid_hz"], 1),
        "roughness_delta": round(a_rough - b_rough, 4),
        "smear_delta": round(a_smear - b_smear, 4),
        "band_deltas_db": band_deltas,
        "improvements": improvements,
        "regressions": regressions,
        "verdict": "revert" if regressions and not improvements else ("improved" if improvements and not regressions else "mixed"),
        "before_summary": {"lufs": b_stats["lufs"], "true_peak_db": b_stats["true_peak_db"], "crest_db": b_stats["crest_db"]},
        "after_summary": {"lufs": a_raw_stats["lufs"], "true_peak_db": a_raw_stats["true_peak_db"], "crest_db": a_raw_stats["crest_db"]},
    }
