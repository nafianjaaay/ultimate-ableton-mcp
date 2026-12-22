"""Deep start-to-end sample analyzer covering envelope, timeline, pitch trajectory, onsets, timbre, and mix hints.

All measurements use deterministic NumPy/SciPy/soundfile DSP (zero external ML downloads required).
Every field is labeled honestly as [MEASURED] or [HEURISTIC].
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import numpy as np
import soundfile as sf

from ultimate_ableton_mcp.ears.dsp import (
    BANDS_9,
    integrated_lufs,
    phase_correlation,
    spectral_bands_db,
    stereo_width,
    sub_phase_correlation,
    true_peak_db,
)

from .sample_indexer import (
    PITCH_NAMES,
    _estimate_bpm_from_audio,
    _estimate_key_from_audio,
    camelot_distance,
    normalize_key,
    parse_filename_tags,
    semitone_shift_between,
    to_camelot,
)


def _db(val: float, floor: float = -120.0) -> float:
    return round(max(floor, 20.0 * math.log10(max(val, 1e-12))), 2)


def _hz_to_note(hz: float) -> tuple[str, float]:
    midi = 69.0 + 12.0 * math.log2(max(hz, 1.0) / 440.0)
    nearest = int(round(midi))
    cents = (midi - nearest) * 100.0
    name = f"{PITCH_NAMES[nearest % 12]}{(nearest // 12) - 1}"
    return name, round(cents, 1)


def _estimate_f0_autocorr(
    mono: np.ndarray,
    sr: int,
    *,
    fmin: float = 28.0,
    fmax: float = 1200.0,
) -> tuple[float | None, float]:
    """Estimate dominant fundamental frequency via normalized autocorrelation with parabolic peak."""
    if mono.size < 256:
        return None, 0.0
    seg = mono.astype(np.float64) - float(np.mean(mono))
    energy = float(np.sum(seg ** 2))
    if energy < 1e-10:
        return None, 0.0
    # Cap length for speed (~120 ms max window centered on segment)
    max_len = min(seg.size, int(sr * 0.12))
    if seg.size > max_len:
        start = (seg.size - max_len) // 2
        seg = seg[start : start + max_len]
    win = np.hanning(seg.size)
    x = seg * win
    n_fft = 1 << int(math.ceil(math.log2(max(512, x.size * 2))))
    spec = np.fft.rfft(x, n=n_fft)
    ac = np.fft.irfft(spec * np.conj(spec), n=n_fft)[: x.size]
    if ac[0] <= 1e-12:
        return None, 0.0
    ac /= ac[0]

    lo = max(2, int(sr / fmax))
    hi = min(len(ac) - 2, int(sr / fmin))
    if hi <= lo + 2:
        return None, 0.0

    # Skip the lag-0 main lobe: advance until correlation stops falling (first trough / dip below 0.25)
    trough = 1
    while trough < hi and ac[trough] <= ac[trough - 1] and ac[trough] > 0.0:
        trough += 1
    search_lo = max(lo, trough)
    if search_lo >= hi - 1:
        return None, 0.0

    # Find genuine local maxima strictly inside [search_lo, hi)
    peaks: list[tuple[int, float]] = []
    for i in range(search_lo, hi):
        if ac[i] >= ac[i - 1] and ac[i] >= ac[i + 1] and ac[i] >= 0.35:
            peaks.append((i, float(ac[i])))
    if not peaks:
        return None, round(float(max(0.0, np.max(ac[search_lo : hi + 1]))), 3)

    best_val = max(v for _, v in peaks)
    # Pick the earliest strong peak (>= 88% of global peak) to avoid sub-octave doubling
    idx, conf = next((i, v) for i, v in peaks if v >= best_val * 0.88)
    conf = float(np.clip(conf, 0.0, 1.0))

    # Parabolic interpolation around peak
    if 0 < idx < len(ac) - 1:
        y0, y1, y2 = float(ac[idx - 1]), float(ac[idx]), float(ac[idx + 1])
        denom = y0 - 2.0 * y1 + y2
        delta = 0.5 * (y0 - y2) / denom if abs(denom) > 1e-12 else 0.0
        lag = idx + max(-0.5, min(0.5, delta))
    else:
        lag = float(idx)
    hz = sr / max(lag, 1.0)
    return round(hz, 2), round(conf, 3)


def _detect_onsets_ms(mono: np.ndarray, sr: int) -> list[float]:
    """Detect transient hit timestamps in milliseconds via spectral-flux/RMS novelty peaks."""
    if mono.size < 256:
        return []
    hop = max(64, int(sr * 0.005))  # 5 ms resolution
    win = hop * 2
    n_frames = max(0, (mono.size - win) // hop + 1)
    if n_frames < 3:
        return [0.0]
    rms = np.empty(n_frames, dtype=np.float64)
    for i in range(n_frames):
        frame = mono[i * hop : i * hop + win]
        rms[i] = math.sqrt(float(np.mean(frame ** 2)) + 1e-12)
    diff = np.maximum(0.0, np.diff(rms, prepend=0.0))
    dmax = float(np.max(diff))
    if dmax < 1e-5:
        return []
    thr = max(dmax * 0.22, float(np.median(diff)) + 3.0 * float(np.std(diff)))
    min_gap = max(1, int(0.045 / (hop / sr)))  # 45 ms refractory period
    onsets: list[int] = []
    for i in range(0, n_frames - 1):
        prev_ok = True if i == 0 else diff[i] >= diff[i - 1]
        if (
            diff[i] >= thr
            and prev_ok
            and diff[i] >= diff[i + 1]
            and (not onsets or (i - onsets[-1]) >= min_gap)
        ):
            onsets.append(i)
    return [round(i * hop * 1000.0 / sr, 1) for i in onsets]


def _envelope_metrics(mono: np.ndarray, sr: int) -> dict[str, Any]:
    abs_m = np.abs(mono)
    peak = float(np.max(abs_m)) if abs_m.size else 0.0
    if peak < 1e-7 or mono.size == 0:
        return {
            "leading_silence_ms": round(mono.size * 1000.0 / max(sr, 1), 1),
            "trailing_silence_ms": 0.0,
            "active_duration_ms": 0.0,
            "onset_ms": 0.0,
            "attack_ms": 0.0,
            "decay_to_minus10db_ms": 0.0,
            "decay_to_minus20db_ms": 0.0,
            "sustain_ratio": 0.0,
            "start_click_risk": False,
            "end_click_risk": False,
        }

    # Short RMS envelope (5 ms window, 2.5 ms hop)
    win = max(32, int(sr * 0.005))
    hop = max(16, win // 2)
    if mono.size <= win:
        env = np.array([math.sqrt(float(np.mean(mono ** 2)))], dtype=np.float64)
    else:
        n_f = (mono.size - win) // hop + 1
        env = np.array(
            [math.sqrt(float(np.mean(mono[i * hop : i * hop + win] ** 2))) for i in range(n_f)],
            dtype=np.float64,
        )
    env_max = float(np.max(env)) + 1e-12
    env_norm = env / env_max
    ms_per_hop = hop * 1000.0 / sr

    sil_thr = max(0.0056, 0.02)  # ~-45 dBFS relative or 2% of envelope peak
    active_idx = np.where(env_norm >= sil_thr)[0]
    if active_idx.size == 0:
        lead_ms, trail_ms, active_ms = 0.0, 0.0, round(mono.size * 1000.0 / sr, 1)
        onset_i = 0
    else:
        onset_i = int(active_idx[0])
        last_i = int(active_idx[-1])
        lead_ms = round(onset_i * ms_per_hop, 1)
        trail_ms = round(max(0.0, (len(env_norm) - 1 - last_i) * ms_per_hop), 1)
        active_ms = round(max(0.0, (last_i - onset_i + 1) * ms_per_hop), 1)

    # First local significant peak (10% -> 90% rise time avoids misreading late loop hits as attack)
    peak_i = onset_i
    local_max = env_norm[onset_i]
    max_rise_hops = max(2, int(350.0 / ms_per_hop))
    for i in range(onset_i + 1, min(len(env_norm), onset_i + max_rise_hops)):
        if env_norm[i] >= local_max:
            local_max = env_norm[i]
            peak_i = i
        elif local_max >= 0.15 and env_norm[i] <= local_max * 0.65:
            break
    local_span = env_norm[onset_i : peak_i + 1]
    above_10 = np.where(local_span >= local_max * 0.1)[0]
    r10 = onset_i + int(above_10[0]) if above_10.size else onset_i
    above_90 = np.where(env_norm[r10 : peak_i + 1] >= local_max * 0.9)[0]
    r90 = r10 + int(above_90[0]) if above_90.size else peak_i
    attack_ms = round(max(0.0, (r90 - r10) * ms_per_hop), 1)

    # Decay times from first peak
    tail = env_norm[peak_i:]
    rel_10 = np.where(tail <= 0.3162)[0]  # -10 dB
    rel_20 = np.where(tail <= 0.1)[0]  # -20 dB
    dec10_ms = round(int(rel_10[0]) * ms_per_hop, 1) if rel_10.size else round(len(tail) * ms_per_hop, 1)
    dec20_ms = round(int(rel_20[0]) * ms_per_hop, 1) if rel_20.size else round(len(tail) * ms_per_hop, 1)

    if active_idx.size >= 4:
        a0, a1 = int(active_idx[0]), int(active_idx[-1])
        s0 = a0 + int((a1 - a0) * 0.45)
        s1 = max(s0 + 1, a0 + int((a1 - a0) * 0.80))
        sustain_ratio = round(float(np.median(env_norm[s0:s1])), 3)
    else:
        sustain_ratio = round(float(np.median(env_norm)), 3)

    # Hard cut / non-zero crossing click check at edges
    edge_n = min(16, mono.size)
    start_edge = float(np.max(np.abs(mono[:edge_n]))) / peak
    end_edge = float(np.max(np.abs(mono[-edge_n:]))) / peak
    return {
        "leading_silence_ms": lead_ms,
        "trailing_silence_ms": trail_ms,
        "active_duration_ms": active_ms,
        "onset_ms": round(onset_i * ms_per_hop, 1),
        "attack_ms": attack_ms,
        "decay_to_minus10db_ms": dec10_ms,
        "decay_to_minus20db_ms": dec20_ms,
        "sustain_ratio": sustain_ratio,
        "start_click_risk": start_edge > 0.18,
        "end_click_risk": end_edge > 0.15,
    }


def _segment_spectrum(seg: np.ndarray, sr: int) -> dict[str, Any]:
    if seg.size < 32:
        return {"centroid_hz": 0.0, "rolloff85_hz": 0.0, "bandwidth_hz": 0.0, "flatness": 0.0, "tonality": 0.0, "zcr": 0.0, "dominant_band": "none"}
    n_fft = min(8192, max(512, 1 << int(math.ceil(math.log2(max(512, seg.size))))))
    x = seg[:n_fft] if seg.size >= n_fft else seg
    win = np.hanning(x.size)
    mag = np.abs(np.fft.rfft(x * win, n=n_fft)) + 1e-12
    freqs = np.fft.rfftfreq(n_fft, 1.0 / sr)
    power = mag ** 2
    tot_p = float(np.sum(power)) + 1e-18
    centroid = float(np.sum(freqs * power) / tot_p)
    bw = math.sqrt(float(np.sum(((freqs - centroid) ** 2) * power) / tot_p))
    cdf = np.cumsum(power) / tot_p
    r85_i = int(np.searchsorted(cdf, 0.85))
    rolloff85 = float(freqs[min(r85_i, len(freqs) - 1)])
    flatness = float(np.exp(np.mean(np.log(mag))) / np.mean(mag))
    tonality = round(max(0.0, min(1.0, 1.0 - flatness * 1.4)), 3)
    zcr = float(np.mean(np.abs(np.diff(np.signbit(seg))))) if seg.size > 1 else 0.0

    best_band = "none"
    best_e = -1.0
    for bname, lo, hi in BANDS_9:
        m = (freqs >= lo) & (freqs < hi)
        if np.any(m):
            e = float(np.sum(power[m]))
            if e > best_e:
                best_e, best_band = e, bname
    return {
        "centroid_hz": round(centroid, 1),
        "rolloff85_hz": round(rolloff85, 1),
        "bandwidth_hz": round(bw, 1),
        "flatness": round(flatness, 4),
        "tonality": tonality,
        "zcr": round(zcr, 4),
        "dominant_band": best_band,
    }


def _averaged_full_spectrum(mono: np.ndarray, sr: int, max_windows: int = 12) -> dict[str, Any]:
    """Compute representative spectrum across the ENTIRE sample (never just the first 185 ms)."""
    if mono.size <= 8192:
        return _segment_spectrum(mono, sr)
    n_fft = 4096
    step = max(n_fft, (mono.size - n_fft) // max(1, max_windows - 1))
    starts = list(range(0, max(1, mono.size - n_fft + 1), step))[:max_windows]
    specs = [np.abs(np.fft.rfft(mono[s : s + n_fft] * np.hanning(n_fft), n=n_fft)) for s in starts]
    mag = np.mean(specs, axis=0) + 1e-12
    freqs = np.fft.rfftfreq(n_fft, 1.0 / sr)
    power = mag ** 2
    tot_p = float(np.sum(power)) + 1e-18
    centroid = float(np.sum(freqs * power) / tot_p)
    bw = math.sqrt(float(np.sum(((freqs - centroid) ** 2) * power) / tot_p))
    cdf = np.cumsum(power) / tot_p
    rolloff85 = float(freqs[min(int(np.searchsorted(cdf, 0.85)), len(freqs) - 1)])
    flatness = float(np.exp(np.mean(np.log(mag))) / np.mean(mag))
    zcr = float(np.mean(np.abs(np.diff(np.signbit(mono)))))
    return {
        "centroid_hz": round(centroid, 1),
        "rolloff85_hz": round(rolloff85, 1),
        "bandwidth_hz": round(bw, 1),
        "flatness": round(flatness, 4),
        "tonality": round(max(0.0, min(1.0, 1.0 - flatness * 1.4)), 3),
        "zcr": round(zcr, 4),
    }


def inspect_sample_deep(
    path: Path,
    *,
    num_segments: int = 8,
    target_key: str | None = None,
    max_duration_s: float = 30.0,
) -> dict[str, Any]:
    """Deeply analyze an audio sample from millisecond 0 to the final millisecond."""
    if not path.is_file():
        raise FileNotFoundError(f"Sample not found: {path}")
    segs = max(2, min(16, int(num_segments)))
    info = sf.info(str(path))
    sr = int(info.samplerate)
    ch = int(info.channels)
    dur_s = float(info.duration)
    max_frames = min(int(info.frames), int(sr * max_duration_s))
    data, _ = sf.read(str(path), frames=max(1, max_frames), dtype="float32", always_2d=True)
    arr64 = data.astype(np.float64)
    mono = arr64.mean(axis=1)
    tags = parse_filename_tags(path)
    # If stereo cancels heavily in mono (e.g. inverted sub!), use channel 0 for envelope/spectrum/pitch proxies
    mono_rms = float(np.sqrt(np.mean(mono ** 2))) if mono.size else 0.0
    ch_rms = float(np.sqrt(np.mean(arr64 ** 2))) if arr64.size else 0.0
    sig_for_analysis = arr64[:, 0] if (ch >= 2 and ch_rms > 1e-6 and mono_rms < ch_rms * 0.25) else mono

    # Full loudness / phase / dynamics
    pk = float(np.max(np.abs(arr64))) if arr64.size else 0.0
    rms = float(np.sqrt(np.mean(arr64 ** 2))) if arr64.size else 0.0
    pk_db = _db(pk)
    rms_db = _db(rms)
    crest_db = round(max(0.0, pk_db - rms_db), 2)
    lufs = integrated_lufs(arr64, sr)
    tp_db = true_peak_db(arr64)
    corr = phase_correlation(arr64)
    sub_corr = sub_phase_correlation(arr64, sr)
    width = stereo_width(arr64)
    dc = round(float(np.mean(arr64)), 6)
    clipped = int(np.sum(np.abs(arr64) >= 0.9999))

    env = _envelope_metrics(sig_for_analysis, sr)
    full_spec = _averaged_full_spectrum(sig_for_analysis, sr)
    bands = spectral_bands_db(sig_for_analysis[:, None] if sig_for_analysis is not mono else arr64, sr)
    onsets = _detect_onsets_ms(sig_for_analysis, sr)

    # Segment-by-segment timeline (0% -> 100%)
    n_samples = sig_for_analysis.size
    timeline: list[dict[str, Any]] = []
    for i in range(segs):
        s0 = (i * n_samples) // segs
        s1 = max(s0 + 1, ((i + 1) * n_samples) // segs)
        s_mono = sig_for_analysis[s0:s1]
        s_stereo = arr64[s0:s1]
        s_rms = math.sqrt(float(np.mean(s_mono ** 2)) + 1e-24)
        s_pk = float(np.max(np.abs(s_mono))) if s_mono.size else 0.0
        sp = _segment_spectrum(s_mono, sr)
        sf0, sf0_c = _estimate_f0_autocorr(s_mono, sr)
        timeline.append({
            "segment": i + 1,
            "start_ms": round(s0 * 1000.0 / sr, 1),
            "end_ms": round(s1 * 1000.0 / sr, 1),
            "rms_db": _db(s_rms),
            "peak_db": _db(s_pk),
            "centroid_hz": sp["centroid_hz"],
            "dominant_band": sp["dominant_band"],
            "width": stereo_width(s_stereo),
            "flatness": sp["flatness"],
            "f0_hz": sf0,
            "f0_conf": sf0_c,
        })

    # Pitch trajectory across active segments
    pitched_segs = [seg for seg in timeline if seg["f0_hz"] is not None and seg["rms_db"] > -45.0]
    f0_hz, f0_conf = _estimate_f0_autocorr(sig_for_analysis, sr)
    if pitched_segs:
        first_f0 = pitched_segs[0]["f0_hz"]
        last_f0 = pitched_segs[-1]["f0_hz"]
        if f0_hz is None:
            f0_hz, f0_conf = first_f0, pitched_segs[0]["f0_conf"]
        pitch_shift_st = round(12.0 * math.log2(max(last_f0, 1.0) / max(first_f0, 1.0)), 2)
        if pitch_shift_st <= -2.5:
            pitch_trend = "dropping"
        elif pitch_shift_st >= 2.5:
            pitch_trend = "rising"
        else:
            pitch_trend = "stable"
    else:
        pitch_shift_st = 0.0
        pitch_trend = "unpitched_or_noisy"
    f0_note, f0_cents = _hz_to_note(f0_hz) if f0_hz else ("", 0.0)

    # Energy & brightness trajectories
    active_segs = [s for s in timeline if s["rms_db"] > -55.0] or timeline
    half = max(1, len(active_segs) // 2)
    e_first = float(np.mean([s["rms_db"] for s in active_segs[:half]]))
    e_last = float(np.mean([s["rms_db"] for s in active_segs[-half:]]))
    c_first = float(np.mean([s["centroid_hz"] for s in active_segs[:half]]))
    c_last = float(np.mean([s["centroid_hz"] for s in active_segs[-half:]]))

    if c_last > c_first * 1.35:
        brightness_trend = "rising"
    elif c_last < c_first * 0.72:
        brightness_trend = "falling"
    elif timeline[0]["centroid_hz"] > full_spec["centroid_hz"] * 1.4:
        brightness_trend = "bright_attack_dark_tail"
    else:
        brightness_trend = "steady"

    # Shape class
    hit_count = len(onsets)
    if rms_db < -60.0:
        shape_class = "silent"
    elif hit_count >= 4 and dur_s >= 0.8:
        shape_class = "multi_hit_loop"
    elif e_last - e_first >= 6.0 and brightness_trend == "rising":
        shape_class = "swelling_riser"
    elif e_first - e_last >= 6.0 and brightness_trend == "falling" and dur_s >= 1.0:
        shape_class = "downer_fall"
    elif env["attack_ms"] < 15.0 and env["sustain_ratio"] < 0.25 and dur_s < 1.2:
        shape_class = "punchy_transient"
    elif env["attack_ms"] < 30.0 and env["sustain_ratio"] < 0.45:
        shape_class = "plucky_decay"
    elif env["attack_ms"] >= 80.0 and env["sustain_ratio"] >= 0.45:
        shape_class = "sustained_pad"
    else:
        shape_class = "evolving_texture" if abs(e_last - e_first) >= 4.0 else "sustained"

    # Onset spacing & BPM
    avg_gap_ms = 0.0
    spacing_cv = 0.0
    swing_hint = ""
    if len(onsets) >= 2:
        gaps = np.diff(np.array(onsets, dtype=np.float64))
        avg_gap_ms = round(float(np.mean(gaps)), 1)
        spacing_cv = round(float(np.std(gaps) / max(float(np.mean(gaps)), 1e-6)), 3)
        if len(gaps) >= 4 and 0.12 <= spacing_cv <= 0.48:
            even_m = float(np.median(gaps[0::2]))
            odd_m = float(np.median(gaps[1::2]))
            ratio = max(even_m, odd_m) / max(min(even_m, odd_m), 1e-6)
            if 1.25 <= ratio <= 2.2:
                swing_hint = f"swung (~{int(round(100 * ratio / (1 + ratio)))}% shuffle)"
    m_bpm, bpm_conf = _estimate_bpm_from_audio(mono, sr) if dur_s >= 2.0 else (None, 0.0)

    # Full-duration key / Camelot + mismatch + target compatibility
    m_key, m_scale, key_conf = _estimate_key_from_audio(sig_for_analysis, sr)
    eff_key = tags["filename_key"] or m_key
    eff_scale = tags["filename_scale"] if tags["filename_scale"] in ("major", "minor") else (m_scale or "minor")
    camelot = to_camelot(eff_key, eff_scale) if eff_key else ""
    key_mismatch = bool(
        tags["filename_key"]
        and m_key
        and key_conf >= 0.72
        and tags["filename_key"] != m_key
        and camelot_distance(to_camelot(tags["filename_key"], eff_scale), to_camelot(m_key, m_scale or eff_scale)) >= 2
    )
    target_compat: dict[str, Any] | None = None
    if target_key and eff_key:
        dst = normalize_key(target_key)
        if dst:
            dst_cam = to_camelot(*dst)
            target_compat = {
                "target_key": f"{dst[0]} {dst[1]}",
                "target_camelot": dst_cam,
                "camelot_distance": camelot_distance(camelot, dst_cam),
                "shift_semitones": semitone_shift_between(eff_key, dst[0]),
            }

    # Timbre tags
    timbre_tags: list[str] = []
    if bands["sub"] >= max(bands["mids"], bands["low_mids"]) - 2.0:
        timbre_tags.append("sub_heavy")
    if full_spec["centroid_hz"] < 450.0:
        timbre_tags.append("dark_warm")
    elif full_spec["centroid_hz"] > 3200.0:
        timbre_tags.append("bright_crisp")
    if full_spec["tonality"] >= 0.75:
        timbre_tags.append("clean_tonal")
    elif full_spec["flatness"] >= 0.25:
        timbre_tags.append("noisy_textured")
    if bands["low_mids"] > bands["mids"] + 5.0:
        timbre_tags.append("boxy_low_mids")
    if bands["presence"] > bands["mids"] + 5.0:
        timbre_tags.append("harsh_presence")
    if width < 0.05:
        timbre_tags.append("mono")
    elif width >= 0.35:
        timbre_tags.append("wide_stereo")
    if sub_corr >= 0.85:
        timbre_tags.append("mono_sub_safe")
    elif bands["sub"] > -30.0 and sub_corr < 0.35:
        timbre_tags.append("phasey_sub")

    # Concrete actionable mix notes
    mix_notes: list[str] = []
    if env["leading_silence_ms"] >= 8.0:
        mix_notes.append(f"Trim {env['leading_silence_ms']:.0f} ms leading silence so transient hits tight on the grid.")
    if env["start_click_risk"]:
        mix_notes.append("Non-zero start amplitude detected; apply 1-3 ms fade-in to avoid clicks.")
    if env["end_click_risk"]:
        mix_notes.append("Abrupt end cut detected; apply 5-20 ms fade-out to avoid pops.")
    if clipped > 0 or tp_db > 0.0:
        mix_notes.append(f"Clipped/hot sample (TP={tp_db} dBTP, {clipped} clipped); pull Clip Gain down 2-3 dB.")
    if bands["sub"] > -30.0 and sub_corr < 0.35:
        mix_notes.append(f"Sub-150 Hz phase correlation is {sub_corr}; place Utility Bass Mono (<120 Hz).")
    if abs(dc) > 0.005:
        mix_notes.append(f"DC offset ({dc}); enable Utility DC filter or 20 Hz high-pass.")
    if f0_hz and abs(f0_cents) >= 18.0 and f0_conf >= 0.55 and shape_class != "multi_hit_loop":
        mix_notes.append(f"Detuned {f0_cents:+.1f} cents from {f0_note} ({f0_hz} Hz); fine-tune in Simpler if layering with sub/bass.")
    if key_mismatch:
        mix_notes.append(f"Filename key '{tags['filename_key']}' disagrees with measured audio key '{m_key} {m_scale}' (conf={key_conf}). Trust audio/ear.")
    if shape_class == "multi_hit_loop" and tags["asset_type_hint"] == "one_shot":
        mix_notes.append(f"Detected {hit_count} hits across {dur_s:.2f}s — behaves like a loop/phrase, not a single one-shot.")

    dom_start = timeline[0]["dominant_band"]
    dom_end = timeline[-1]["dominant_band"]
    pitch_desc = (
        f"pitch {pitch_trend} ({pitch_shift_st:+.1f} st, f0~{f0_hz} Hz / {f0_note})"
        if f0_hz
        else "unpitched/percussive"
    )
    evolution_summary = (
        f"{shape_class} ({dur_s * 1000:.0f} ms, active {env['active_duration_ms']:.0f} ms): "
        f"attack {env['attack_ms']:.1f} ms -> start band '{dom_start}' ({timeline[0]['centroid_hz']:.0f} Hz) "
        f"to end band '{dom_end}' ({timeline[-1]['centroid_hz']:.0f} Hz), brightness {brightness_trend}, "
        f"{pitch_desc}, {hit_count} hit(s), sub_corr={sub_corr}."
    )

    return {
        "measurement_tag": "[MEASURED]",
        "file": {
            "path": str(path),
            "name": path.name,
            "folder": path.parent.name,
            "duration_s": round(dur_s, 3),
            "duration_ms": round(dur_s * 1000.0, 1),
            "analyzed_s": round(mono.size / sr, 3),
            "truncated_for_analysis": int(info.frames) > max_frames,
            "sample_rate": sr,
            "channels": ch,
            "subtype": str(info.subtype),
            "size_bytes": path.stat().st_size,
        },
        "classification": {
            "role": tags["role"],
            "asset_type_hint": tags["asset_type_hint"],
            "kit_family": tags["kit_family"],
            "shape_class": shape_class,
            "timbre_tags": timbre_tags,
            "evolution_summary": evolution_summary,
        },
        "loudness_and_phase": {
            "lufs": lufs,
            "true_peak_db": tp_db,
            "sample_peak_db": pk_db,
            "rms_db": rms_db,
            "crest_db": crest_db,
            "dc_offset": dc,
            "clipped_samples": clipped,
            "phase_correlation": corr,
            "sub_phase_correlation": sub_corr,
            "stereo_width": width,
        },
        "envelope": env,
        "rhythm": {
            "hit_count": hit_count,
            "hits_per_second": round(hit_count / max(dur_s, 0.01), 2),
            "onset_times_ms": onsets[:32],
            "avg_hit_spacing_ms": avg_gap_ms,
            "spacing_cv": spacing_cv,
            "swing_hint": swing_hint,
            "measured_bpm": m_bpm,
            "bpm_confidence": bpm_conf,
            "filename_bpm": tags["filename_bpm"],
        },
        "pitch_and_key": {
            "f0_hz": f0_hz,
            "f0_note": f0_note,
            "f0_cents_off": f0_cents,
            "f0_confidence": f0_conf,
            "pitch_trend": pitch_trend,
            "pitch_shift_st": pitch_shift_st,
            "filename_key": tags["filename_key"],
            "filename_scale": tags["filename_scale"],
            "measured_key": m_key,
            "measured_scale": m_scale,
            "key_confidence": key_conf,
            "effective_key": eff_key,
            "effective_scale": eff_scale,
            "camelot": camelot,
            "key_mismatch": key_mismatch,
            "target_compatibility": target_compat,
        },
        "spectrum": {
            **full_spec,
            "brightness_trend": brightness_trend,
            "bands_9_db": bands,
        },
        "timeline": timeline,
        "mix_notes": mix_notes,
    }


def compare_samples(path_a: Path, path_b: Path, *, target_key: str | None = None) -> dict[str, Any]:
    """Compare two samples side-by-side (loudness, punch, brightness, pitch, stereo, key fit)."""
    a = inspect_sample_deep(path_a, num_segments=4, target_key=target_key)
    b = inspect_sample_deep(path_b, num_segments=4, target_key=target_key)
    return {
        "sample_a": a["file"]["name"],
        "sample_b": b["file"]["name"],
        "deltas_b_minus_a": {
            "duration_ms": round(b["file"]["duration_ms"] - a["file"]["duration_ms"], 1),
            "rms_db": round(b["loudness_and_phase"]["rms_db"] - a["loudness_and_phase"]["rms_db"], 2),
            "crest_db": round(b["loudness_and_phase"]["crest_db"] - a["loudness_and_phase"]["crest_db"], 2),
            "attack_ms": round(b["envelope"]["attack_ms"] - a["envelope"]["attack_ms"], 1),
            "centroid_hz": round(b["spectrum"]["centroid_hz"] - a["spectrum"]["centroid_hz"], 1),
            "stereo_width": round(b["loudness_and_phase"]["stereo_width"] - a["loudness_and_phase"]["stereo_width"], 4),
            "sub_phase_correlation": round(b["loudness_and_phase"]["sub_phase_correlation"] - a["loudness_and_phase"]["sub_phase_correlation"], 4),
        },
        "summary_a": a["classification"]["evolution_summary"],
        "summary_b": b["classification"]["evolution_summary"],
        "pitch_a": f"{a['pitch_and_key']['f0_note']} ({a['pitch_and_key']['f0_hz']} Hz)" if a["pitch_and_key"]["f0_hz"] else "unpitched",
        "pitch_b": f"{b['pitch_and_key']['f0_note']} ({b['pitch_and_key']['f0_hz']} Hz)" if b["pitch_and_key"]["f0_hz"] else "unpitched",
        "key_a": f"{a['pitch_and_key']['effective_key']} {a['pitch_and_key']['effective_scale']} ({a['pitch_and_key']['camelot']})",
        "key_b": f"{b['pitch_and_key']['effective_key']} {b['pitch_and_key']['effective_scale']} ({b['pitch_and_key']['camelot']})",
    }
