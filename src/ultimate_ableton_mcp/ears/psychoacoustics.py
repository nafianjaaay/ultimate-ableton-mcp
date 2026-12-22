"""Layer 2: Psychoacoustic critical bands (Bark/ERB), simultaneous masking, sharpness, roughness."""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from .dsp import BANDS_9, to_mono

# Classic Zwicker Bark critical-band upper edges (Hz), 24 bands.
BARK_EDGES_HZ = (
    20, 100, 200, 300, 400, 510, 630, 770, 920, 1080, 1270, 1480,
    1720, 2000, 2320, 2700, 3150, 3700, 4400, 5300, 6400, 7700, 9500, 12000, 15500,
)

MASKING_FIX_MAP = {
    "sub": {"action": "sidechain_duck_or_hpf", "detail": "Give sub (<60 Hz) to one track via sidechain compression or HPF at 45-60 Hz."},
    "low_bass": {"action": "sidechain_or_split", "detail": "Sidechain-duck bass from kick or carve 80-110 Hz by 2-3 dB on the supporting part."},
    "upper_bass": {"action": "eq_dip", "detail": "Apply a gentle 2-3 dB bell cut in 120-250 Hz on the secondary track."},
    "low_mids": {"action": "eq_dip_or_voicing", "detail": "Cut 2-4 dB in 250-500 Hz to reduce mud, or move chord voicings up one octave."},
    "mids": {"action": "eq_dip_or_pan", "detail": "Carve 2 dB in 500-1000 Hz or pan competing parts left/right."},
    "upper_mids": {"action": "eq_dip_or_pan", "detail": "Dip the background track 2 dB in 1-2 kHz or narrow its stereo overlap."},
    "presence": {"action": "dynamic_eq_or_pan", "detail": "Duck 2-4 kHz under the lead element so articulation stays clear."},
    "brilliance": {"action": "pan_or_shelf", "detail": "High-shelf -2 dB above 4 kHz on the darker element or pan apart."},
    "air": {"action": "shelf", "detail": "Softly low-pass or shelf above 8 kHz on background textures."},
}


def hz_to_bark(freq_hz: float) -> float:
    """Traunmuller approximation of the Zwicker Bark scale."""
    f = max(0.0, float(freq_hz))
    return 26.81 * f / (1960.0 + f) - 0.53


def hz_to_erb_rate(freq_hz: float) -> float:
    """Glasberg & Moore (1990) ERB-number scale."""
    f = max(0.0, float(freq_hz))
    return 21.4 * math.log10(0.00437 * f + 1.0)


def bark_band_energies(audio: np.ndarray, sample_rate: int, frame_seconds: float = 0.1) -> np.ndarray:
    mono = to_mono(audio)
    size = max(256, int(sample_rate * frame_seconds))
    count = mono.size // size
    if count == 0:
        return np.zeros((0, len(BARK_EDGES_HZ) - 1))
    frames = mono[: count * size].reshape(count, size) * np.hanning(size)
    power = (np.abs(np.fft.rfft(frames, axis=1)) ** 2) / size
    freqs = np.fft.rfftfreq(size, 1.0 / sample_rate)
    out = np.zeros((count, len(BARK_EDGES_HZ) - 1))
    for i in range(len(BARK_EDGES_HZ) - 1):
        mask = (freqs >= BARK_EDGES_HZ[i]) & (freqs < BARK_EDGES_HZ[i + 1])
        if np.any(mask):
            out[:, i] = power[:, mask].sum(axis=1)
    return out


def psychoacoustic_profile(audio: np.ndarray, sample_rate: int) -> dict[str, Any]:
    """Compute Bark excitation sharpness & envelope-modulation roughness proxies."""
    eb = bark_band_energies(audio, sample_rate, frame_seconds=0.05)
    if eb.shape[0] == 0:
        return {"evidence": "[HEURISTIC]", "sharpness_proxy": 0.0, "roughness_proxy": 0.0, "bark_db": []}

    mean_e = eb.mean(axis=0)
    # Approximate specific loudness (Stevens' power law exponent ~0.23)
    loudness = np.power(np.maximum(mean_e, 0.0), 0.23)
    z = np.arange(1, len(mean_e) + 1, dtype=np.float64)
    weight = np.where(z <= 15.8, 1.0, 0.066 * np.exp(0.171 * z))
    denom = float(np.sum(loudness))
    sharpness = round(float(0.11 * np.sum(loudness * weight * z) / denom), 3) if denom > 1e-12 else 0.0

    # Roughness proxy: relative amplitude modulation variance across Bark bands
    if eb.shape[0] >= 4:
        env = np.sqrt(np.maximum(eb, 0.0))
        mod = env.std(axis=0) / (env.mean(axis=0) + 1e-9)
        roughness = round(float(np.clip(np.mean(mod), 0.0, 2.0)), 3)
    else:
        roughness = 0.0

    bark_db = [round(max(-120.0, 10.0 * math.log10(float(e))) if e > 1e-18 else -120.0, 2) for e in mean_e]
    return {
        "evidence": "[HEURISTIC]",
        "sharpness_proxy": sharpness,
        "roughness_proxy": roughness,
        "bark_band_count": len(bark_db),
        "bark_db": bark_db,
        "note": "Uses Stevens power-law Zwicker proxy; install optional 'mosqito' extra for full ISO 532-1 loudness.",
    }


def _named_band_frames(audio: np.ndarray, sample_rate: int, frame_seconds: float = 0.1) -> np.ndarray:
    mono = to_mono(audio)
    size = max(256, int(sample_rate * frame_seconds))
    count = mono.size // size
    if count == 0:
        return np.zeros((0, len(BANDS_9)))
    frames = mono[: count * size].reshape(count, size) * np.hanning(size)
    power = (np.abs(np.fft.rfft(frames, axis=1)) ** 2) / size
    freqs = np.fft.rfftfreq(size, 1.0 / sample_rate)
    out = np.zeros((count, len(BANDS_9)))
    for i, (_name, lo, hi) in enumerate(BANDS_9):
        mask = (freqs >= lo) & (freqs < hi)
        if np.any(mask):
            out[:, i] = power[:, mask].sum(axis=1)
    return out


def detect_stem_masking(
    stems: dict[str, tuple[np.ndarray, int]],
    *,
    share_threshold: float = 0.25,
    close_db: float = 6.0,
    top_k: int = 8,
) -> dict[str, Any]:
    """Identify competing stem pairs per critical frequency band with actionable Live fixes."""
    names = list(stems.keys())
    if len(names) < 2:
        return {"evidence": "[HEURISTIC]", "clashes": [], "note": "Need at least 2 stems for masking analysis."}

    matrices = {name: _named_band_frames(arr, sr) for name, (arr, sr) in stems.items()}
    min_frames = min(m.shape[0] for m in matrices.values())
    if min_frames == 0:
        return {"evidence": "[HEURISTIC]", "clashes": [], "note": "Stems too short for frame analysis."}

    trimmed = {k: v[:min_frames] for k, v in matrices.items()}
    total_band = sum(trimmed.values())
    assert isinstance(total_band, np.ndarray)
    grand_total = float(np.sum(total_band)) + 1e-18

    clashes: list[dict[str, Any]] = []
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            a_name, b_name = names[i], names[j]
            ea, eb = trimmed[a_name], trimmed[b_name]
            for b_idx, (band_name, lo, hi) in enumerate(BANDS_9):
                tot = total_band[:, b_idx]
                active = tot > 1e-10
                if not np.any(active):
                    continue
                sa = np.where(active, ea[:, b_idx] / np.maximum(tot, 1e-18), 0.0)
                sb = np.where(active, eb[:, b_idx] / np.maximum(tot, 1e-18), 0.0)
                db_diff = np.abs(10.0 * np.log10((ea[:, b_idx] + 1e-18) / (eb[:, b_idx] + 1e-18)))
                clashing = active & (sa >= share_threshold) & (sb >= share_threshold) & (db_diff <= close_db)
                ratio = float(np.sum(clashing) / np.sum(active))
                band_weight = float(np.sum(tot) / grand_total)
                if ratio >= 0.15 and band_weight >= 0.005:
                    fix = MASKING_FIX_MAP[band_name]
                    clashes.append({
                        "stems": [a_name, b_name],
                        "band": band_name,
                        "range_hz": [int(lo), int(hi)],
                        "center_hz": int(round(math.sqrt(lo * hi))),
                        "collision_ratio": round(ratio, 3),
                        "band_energy_share": round(band_weight, 4),
                        "recommended_action": fix["action"],
                        "advice": fix["detail"],
                    })

    clashes.sort(key=lambda c: (c["collision_ratio"], c["band_energy_share"]), reverse=True)
    return {"evidence": "[HEURISTIC]", "frames_analyzed": min_frames, "clashes": clashes[:top_k]}
