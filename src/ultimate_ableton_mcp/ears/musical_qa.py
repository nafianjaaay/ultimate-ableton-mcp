"""Perceptual & musical coherence QA catching key clashes, roughness, artifacts, and weak contrast."""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from .dsp import integrated_lufs, to_mono
from .reference import estimate_key_and_bpm

PITCH_NAMES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
_SCALE_INTERVALS = {
    "minor": (0, 2, 3, 5, 7, 8, 10),
    "major": (0, 2, 4, 5, 7, 9, 11),
}


def _parse_target_scale(target_key: str) -> tuple[int | None, set[int]]:
    s = target_key.strip()
    if not s:
        return None, set()
    parts = s.split()
    root_s = parts[0].upper().replace("MIN", "").replace("MAJ", "")
    enh = {"DB": "C#", "EB": "D#", "GB": "F#", "AB": "G#", "BB": "A#"}
    root_s = enh.get(root_s, root_s)
    if root_s not in PITCH_NAMES:
        return None, set()
    root_i = PITCH_NAMES.index(root_s)
    qual = "minor" if "min" in s.lower() or (len(parts) > 1 and parts[1].lower().startswith("m") and not parts[1].lower().startswith("maj")) else "major"
    pcs = {(root_i + iv) % 12 for iv in _SCALE_INTERVALS[qual]}
    if qual == "minor":
        pcs.add((root_i + 11) % 12)  # Harmonic minor leading tone
    return root_i, pcs


def _chroma_energy(mono: np.ndarray, sr: int) -> np.ndarray:
    n_fft = min(16384, max(4096, 1 << int(math.log2(max(mono.size, 4096)))))
    hop = max(512, n_fft // 4)
    win = np.hanning(min(n_fft, mono.size))
    if mono.size < n_fft:
        mag = np.abs(np.fft.rfft(mono * win, n=n_fft))
    else:
        frames = [np.abs(np.fft.rfft(mono[i : i + n_fft] * win, n=n_fft)) for i in range(0, min(mono.size - n_fft + 1, sr * 12), hop)]
        mag = np.mean(frames, axis=0) if frames else np.abs(np.fft.rfft(mono[:n_fft] * win, n=n_fft))
    freqs = np.fft.rfftfreq(n_fft, 1.0 / sr)
    mask = (freqs >= 55.0) & (freqs <= 4200.0)
    f_sel, m_sel = freqs[mask], mag[mask]
    if f_sel.size == 0:
        return np.zeros(12, dtype=np.float64)
    pc = np.round(69.0 + 12.0 * np.log2(f_sel / 440.0)).astype(int) % 12
    ch = np.bincount(pc, weights=m_sel ** 2, minlength=12).astype(np.float64)
    total = float(np.sum(ch))
    return ch / total if total > 1e-12 else ch


def sensory_dissonance_proxy(mono: np.ndarray, sr: int, max_peaks: int = 16) -> float:
    """Compute a bounded Plomp-Levelt beating roughness proxy on dominant spectral peaks (0..1)."""
    n_fft = min(8192, max(2048, 1 << int(math.log2(max(mono.size, 2048)))))
    if mono.size < 256:
        return 0.0
    mag = np.abs(np.fft.rfft(mono[:n_fft] * np.hanning(min(mono.size, n_fft)), n=n_fft))
    freqs = np.fft.rfftfreq(n_fft, 1.0 / sr)
    mask = (freqs >= 80.0) & (freqs <= 5000.0)
    mag_s, f_s = mag[mask], freqs[mask]
    if mag_s.size < 4:
        return 0.0
    # Simple local-max peak picking
    peaks = np.where((mag_s[1:-1] > mag_s[:-2]) & (mag_s[1:-1] > mag_s[2:]))[0] + 1
    if peaks.size < 2:
        return 0.0
    top_idx = peaks[np.argsort(mag_s[peaks])[-max_peaks:]]
    pf = f_s[top_idx]
    pa = mag_s[top_idx]
    pa = pa / (float(np.max(pa)) + 1e-12)

    rough = 0.0
    for i in range(len(pf)):
        for j in range(i + 1, len(pf)):
            f1, f2 = (pf[i], pf[j]) if pf[i] <= pf[j] else (pf[j], pf[i])
            df = f2 - f1
            if df <= 0.0 or df > 200.0:
                continue
            s = 0.24 / (0.0207 * f1 + 18.96)
            x = s * df
            d_ij = math.exp(-3.51 * x) - math.exp(-5.75 * x)
            rough += (pa[i] * pa[j]) * max(0.0, d_ij)
    return round(min(1.0, rough / 2.5), 4)


def artifact_smearing_proxy(mono: np.ndarray, sr: int) -> dict[str, float]:
    """Flag phase-vocoder smearing or noisy buzzing via spectral flatness and transient sharpness."""
    if mono.size < int(sr * 0.25):
        return {"spectral_flatness": 0.0, "transient_ratio": 0.0, "smear_risk": 0.0}
    n_fft = 2048
    hop = 512
    win = np.hanning(n_fft)
    n_frames = min(120, max(1, (mono.size - n_fft) // hop))
    flats = []
    for i in range(n_frames):
        seg = mono[i * hop : i * hop + n_fft] * win
        mag = np.abs(np.fft.rfft(seg)) + 1e-12
        flats.append(float(np.exp(np.mean(np.log(mag))) / np.mean(mag)))
    flat_mean = float(np.mean(flats)) if flats else 0.0
    # Transient sharpness via positive RMS onset derivative
    env = np.sqrt(np.mean(mono[: n_frames * hop].reshape(n_frames, hop) ** 2, axis=1) + 1e-12)
    diff_p = np.maximum(0.0, np.diff(env))
    trans_ratio = float(np.percentile(diff_p, 95) / (float(np.mean(env)) + 1e-9)) if diff_p.size else 0.0
    smear = max(0.0, min(1.0, flat_mean * 1.4 - min(0.5, trans_ratio * 0.15)))
    return {
        "spectral_flatness": round(flat_mean, 4),
        "transient_ratio": round(trans_ratio, 3),
        "smear_risk": round(smear, 4),
    }


def evaluate_musical_quality(
    audio: np.ndarray,
    sample_rate: int,
    *,
    target_key: str | None = None,
    stems: dict[str, tuple[np.ndarray, int]] | None = None,
    kit_families_used: list[str] | None = None,
    stretch_warnings: list[str] | None = None,
    section_lufs: dict[str, float] | None = None,
    audiobox_scores: dict[str, float] | None = None,
    genre_match_margin: float | None = None,
) -> dict[str, Any]:
    """Audit harmonic/key coherence, sensory dissonance, artifacts, kit integrity, and optional ML scores."""
    mono = to_mono(audio)
    issues: list[dict[str, Any]] = []
    chroma = _chroma_energy(mono, sample_rate)
    roughness = sensory_dissonance_proxy(mono, sample_rate)
    artifacts = artifact_smearing_proxy(mono, sample_rate)
    kb = estimate_key_and_bpm(audio, sample_rate)
    lufs = integrated_lufs(audio, sample_rate)

    key_alignment = 1.0
    if target_key:
        _root, pcs = _parse_target_scale(target_key)
        if pcs:
            in_scale = float(sum(chroma[p] for p in pcs))
            key_alignment = round(in_scale, 4)
            if in_scale < 0.68 and lufs > -40.0:
                issues.append({
                    "code": "KEY_CLASH",
                    "severity": "high",
                    "evidence": "[MEASURED]",
                    "detail": f"Only {in_scale*100:.1f}% of harmonic energy sits in {target_key} (estimated {kb['estimated_key']}).",
                })

    if roughness >= 0.48 and lufs > -40.0:
        issues.append({
            "code": "HARMONIC_CLASH",
            "severity": "high",
            "evidence": "[HEURISTIC]",
            "detail": f"Sensory dissonance/roughness proxy is elevated ({roughness:.3f} >= 0.48); check clashing chords or detuned layers.",
        })

    if artifacts["smear_risk"] >= 0.55 and lufs > -40.0:
        issues.append({
            "code": "ARTIFACT_SMEAR_RISK",
            "severity": "medium",
            "evidence": "[HEURISTIC]",
            "detail": f"High spectral flatness ({artifacts['spectral_flatness']}) with soft transients suggests over-stretching or noisy layering.",
        })

    # Per-stem key drift check (catches a rogue Bmin loop layered over Emin bass!)
    stem_keys: dict[str, dict[str, Any]] = {}
    if stems and target_key:
        _r, target_pcs = _parse_target_scale(target_key)
        for sname, (s_audio, s_sr) in stems.items():
            if any(k in sname.lower() for k in ("kick", "clap", "snare", "hat", "perc", "fx", "riser")):
                continue
            s_mono = to_mono(s_audio)
            s_lufs = integrated_lufs(s_audio, s_sr)
            if s_lufs <= -45.0:
                continue
            sc = _chroma_energy(s_mono, s_sr)
            in_k = float(sum(sc[p] for p in target_pcs)) if target_pcs else 1.0
            stem_keys[sname] = {"in_scale_ratio": round(in_k, 3), "lufs": s_lufs}
            if in_k < 0.65:
                issues.append({
                    "code": "STEM_KEY_CLASH",
                    "severity": "high",
                    "evidence": "[MEASURED]",
                    "detail": f"Stem '{sname}' has only {in_k*100:.1f}% energy in {target_key}; pitch-match or replace it.",
                })

    if kit_families_used and len(set(kit_families_used)) > 3:
        issues.append({
            "code": "INCOHERENT_KIT_MIX",
            "severity": "medium",
            "evidence": "[HEURISTIC]",
            "detail": f"Mix combines {len(set(kit_families_used))} kit families ({sorted(set(kit_families_used))}); aim for 1-2 cohesive families.",
        })

    if stretch_warnings:
        issues.append({
            "code": "STRETCH_ARTIFACT_RISK",
            "severity": "medium",
            "evidence": "[MEASURED]",
            "detail": f"{len(stretch_warnings)} sample(s) exceeded safe stretch/pitch-shift budget.",
        })

    if section_lufs:
        drops = [v for k, v in section_lufs.items() if "drop" in k.lower()]
        quiets = [v for k, v in section_lufs.items() if any(q in k.lower() for q in ("intro", "break"))]
        if drops and quiets and (max(drops) - min(quiets)) < 2.0:
            issues.append({
                "code": "WEAK_DROP_IMPACT",
                "severity": "medium",
                "evidence": "[MEASURED]",
                "detail": f"Drop-to-intro/break contrast is only {max(drops)-min(quiets):.1f} LU (< 2.0 LU).",
            })

    # Optional Meta Audiobox Aesthetics neural gates (1-10 scale)
    if audiobox_scores:
        pq = audiobox_scores.get("PQ")
        ce = audiobox_scores.get("CE")
        if pq is not None and pq < 5.5:
            issues.append({
                "code": "LOW_PRODUCTION_QUALITY",
                "severity": "high",
                "evidence": "[MODEL]",
                "detail": f"Audiobox Production Quality (PQ) is {pq:.2f}/10 (< 5.5 threshold).",
            })
        if ce is not None and ce < 5.0:
            issues.append({
                "code": "LOW_CONTENT_ENJOYMENT",
                "severity": "high",
                "evidence": "[MODEL]",
                "detail": f"Audiobox Content Enjoyment (CE) is {ce:.2f}/10 (< 5.0 threshold).",
            })

    if genre_match_margin is not None and genre_match_margin < 0.0:
        issues.append({
            "code": "GENRE_DRIFT",
            "severity": "high",
            "evidence": "[MODEL]",
            "detail": f"CLAP similarity favors anti-genre over target genre (margin={genre_match_margin:+.3f}).",
        })

    high_cnt = sum(1 for i in issues if i["severity"] == "high")
    return {
        "evidence": "[HYBRID]",
        "ok": high_cnt == 0,
        "key_alignment": key_alignment,
        "estimated_key": kb["estimated_key"],
        "estimated_bpm": kb["estimated_bpm"],
        "sensory_roughness": roughness,
        "artifacts": artifacts,
        "stem_keys": stem_keys,
        "audiobox_scores": audiobox_scores,
        "genre_match_margin": genre_match_margin,
        "issue_count": len(issues),
        "high_severity_count": high_cnt,
        "issues": issues,
    }
