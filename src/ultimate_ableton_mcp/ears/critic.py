"""MixAgent-style Detector + Ranked Repair Critic honoring protected tracks in the Producer Brief."""

from __future__ import annotations

from typing import Any

import numpy as np

from .dsp import analyze_audio
from .musical_qa import evaluate_musical_quality
from .psychoacoustics import detect_stem_masking
from .room_sim import simulate_translation


def critique_mix(
    master_audio: np.ndarray,
    sample_rate: int,
    *,
    stems: dict[str, tuple[np.ndarray, int]] | None = None,
    target_lufs: float = -14.0,
    target_true_peak_db: float = -1.0,
    target_key: str | None = None,
    kit_families_used: list[str] | None = None,
    audiobox_scores: dict[str, float] | None = None,
    genre_match_margin: float | None = None,
    protected_tracks: list[str] | None = None,
) -> dict[str, Any]:
    """Produce a ranked defect list combining DSP, masking, harmonic/musical QA, and optional ML scores."""
    protected = {t.lower() for t in (protected_tracks or [])}
    master = analyze_audio(master_audio, sample_rate)
    trans = simulate_translation(master_audio, sample_rate)
    masking = detect_stem_masking(stems) if stems else {"clashes": []}
    mqa = evaluate_musical_quality(
        master_audio,
        sample_rate,
        target_key=target_key,
        stems=stems,
        kit_families_used=kit_families_used,
        audiobox_scores=audiobox_scores,
        genre_match_margin=genre_match_margin,
    )

    proposals: list[dict[str, Any]] = []

    for iss in mqa["issues"]:
        proposals.append({
            "priority": 1 if iss["severity"] == "high" else 2,
            "scope": "musical_qa",
            "evidence": iss["evidence"],
            "defect": iss["code"],
            "reason": iss["detail"],
            "action": "fix_musical_coherence",
            "parameters": {"target_key": target_key},
        })

    if master["clipped_samples"] > 0 or master["true_peak_db"] > target_true_peak_db:
        delta = round(target_true_peak_db - master["true_peak_db"], 2)
        proposals.append({
            "priority": 1,
            "scope": "master",
            "evidence": "[MEASURED]",
            "defect": "HEADROOM_OR_CLIPPING",
            "reason": f"Master true peak is {master['true_peak_db']} dBTP (target {target_true_peak_db} dBTP, clipped={master['clipped_samples']}).",
            "action": "adjust_master_ceiling_or_trim",
            "parameters": {"trim_db": min(-0.5, delta), "limiter_ceiling_db": target_true_peak_db},
        })

    if master["sub_phase_correlation"] < 0.25 and master["rms_db"] > -45.0:
        proposals.append({
            "priority": 1,
            "scope": "master",
            "evidence": "[MEASURED]",
            "defect": "SUB_PHASE_CANCEL",
            "reason": f"Sub-150 Hz phase correlation is {master['sub_phase_correlation']}.",
            "action": "insert_utility_bass_mono",
            "parameters": {"bass_mono_hz": 140},
        })

    for clash in masking.get("clashes", [])[:4]:
        a, b = clash["stems"]
        target_track = None
        if a.lower() not in protected and b.lower() not in protected or a.lower() in protected and b.lower() not in protected:
            target_track = b
        elif b.lower() in protected and a.lower() not in protected:
            target_track = a
        if target_track is None:
            continue
        proposals.append({
            "priority": 2,
            "scope": f"track:{target_track}",
            "evidence": "[HEURISTIC]",
            "defect": f"MASKING_{clash['band'].upper()}",
            "reason": f"'{a}' and '{b}' overlap in {clash['band']} ({clash['range_hz'][0]}-{clash['range_hz'][1]} Hz, ratio={clash['collision_ratio']}).",
            "action": clash["recommended_action"],
            "parameters": {"center_hz": clash["center_hz"], "gain_db": -2.5, "q": 1.2, "competing_track": a if target_track == b else b},
        })

    lufs_err = round(target_lufs - master["lufs"], 2)
    if abs(lufs_err) >= 1.5 and master["rms_db"] > -45.0:
        proposals.append({
            "priority": 3,
            "scope": "master",
            "evidence": "[MEASURED]",
            "defect": "LOUDNESS_OFF_TARGET",
            "reason": f"Integrated loudness is {master['lufs']} LUFS vs target {target_lufs} LUFS ({lufs_err:+.2f} LU).",
            "action": "adjust_limiter_gain",
            "parameters": {"parameter_name": "Input Gain", "gain_delta_db": max(-6.0, min(6.0, lufs_err))},
        })

    proposals.sort(key=lambda p: p["priority"])
    return {
        "evidence": "[HEURISTIC]",
        "master_snapshot": {
            "lufs": master["lufs"],
            "true_peak_db": master["true_peak_db"],
            "crest_db": master["crest_db"],
            "sub_phase_correlation": master["sub_phase_correlation"],
        },
        "musical_qa": mqa,
        "translation_warnings": trans["warnings"],
        "protected_tracks": sorted(protected),
        "proposal_count": len(proposals),
        "proposals": proposals,
        "loop_rule": "Apply one priority tier at a time, re-capture, run hear_diff, and revert immediately if verdict == 'revert'.",
    }
