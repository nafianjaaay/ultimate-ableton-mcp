"""Mandatory research-first GenreBible protocol blocking ungrounded track generation."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

REQUIRED_LIST_MIN = {
    "reference_artists": 3,
    "reference_tracks": 3,
    "tutorial_sources": 2,
    "do_rules": 2,
    "dont_rules": 2,
}


def build_research_brief(
    *,
    genre: str,
    bpm_range: Sequence[float],
    target_key: str,
    reference_artists: Sequence[str],
    reference_tracks: Sequence[dict[str, Any] | str],
    tutorial_sources: Sequence[dict[str, Any] | str],
    do_rules: Sequence[str],
    dont_rules: Sequence[str],
    subgenre: str = "",
    swing_range: Sequence[float] | None = None,
    target_lufs: float = -9.0,
    target_crest_db: float = 8.0,
    chosen_pack_family: str | None = None,
    chosen_serum_presets: Sequence[str] | None = None,
    prefer_oneshots: bool = True,
    max_loops: int = 4,
) -> dict[str, Any]:
    """Build a structured GenreBible ready for Producer Brief storage and pre-build validation."""
    brief: dict[str, Any] = {
        "genre": genre.strip(),
        "subgenre": subgenre.strip(),
        "bpm_range": [float(bpm_range[0]), float(bpm_range[1])] if len(bpm_range) >= 2 else [],
        "target_key": target_key.strip(),
        "swing_range": [float(swing_range[0]), float(swing_range[1])] if swing_range and len(swing_range) >= 2 else [],
        "target_lufs": float(target_lufs),
        "target_crest_db": float(target_crest_db),
        "reference_artists": [str(a).strip() for a in reference_artists if str(a).strip()],
        "reference_tracks": [t for t in reference_tracks if t],
        "tutorial_sources": [s for s in tutorial_sources if s],
        "do_rules": [str(r).strip() for r in do_rules if str(r).strip()],
        "dont_rules": [str(r).strip() for r in dont_rules if str(r).strip()],
        "chosen_pack_family": chosen_pack_family,
        "chosen_serum_presets": list(chosen_serum_presets or []),
        "prefer_oneshots": bool(prefer_oneshots),
        "max_loops": int(max_loops),
    }
    report = validate_research_brief(brief)
    brief["ready_to_produce"] = report["ready_to_produce"]
    brief["validation"] = report
    return brief


def validate_research_brief(brief: dict[str, Any] | None) -> dict[str, Any]:
    """Check whether a GenreBible meets minimum research grounding before building a track."""
    if not isinstance(brief, dict):
        return {
            "ready_to_produce": False,
            "missing": ["brief"],
            "reason": "No GenreBible research brief exists yet. Research artists, flagship tracks, and tutorials first.",
        }
    missing: list[str] = []
    if not str(brief.get("genre") or "").strip():
        missing.append("genre")
    bpm_r = brief.get("bpm_range") or []
    if not (isinstance(bpm_r, list) and len(bpm_r) == 2 and float(bpm_r[0]) > 0 and float(bpm_r[1]) >= float(bpm_r[0])):
        missing.append("bpm_range (valid [min_bpm, max_bpm])")
    if not str(brief.get("target_key") or "").strip():
        missing.append("target_key")
    for field, min_n in REQUIRED_LIST_MIN.items():
        val = brief.get(field) or []
        if not isinstance(val, list) or len(val) < min_n:
            missing.append(f"{field} (>={min_n}, got {len(val) if isinstance(val, list) else 0})")
    return {
        "ready_to_produce": len(missing) == 0,
        "missing": missing,
        "reason": (
            "Research brief verified; ready to index sample pack and build arrangement."
            if not missing
            else f"Research Gate blocked production; missing: {', '.join(missing)}"
        ),
    }


def check_arrangement_against_bible(
    plan: dict[str, Any],
    bible: dict[str, Any],
) -> dict[str, Any]:
    """Detect genre drift, BPM mismatch, loop overuse, or banned roles against the GenreBible."""
    violations: list[dict[str, str]] = []
    bpm = plan.get("bpm")
    bpm_r = bible.get("bpm_range") or []
    if bpm is not None and len(bpm_r) == 2 and not (float(bpm_r[0]) <= float(bpm) <= float(bpm_r[1])):
        violations.append({
            "code": "BPM_OUT_OF_RANGE",
            "detail": f"Planned BPM {bpm} is outside GenreBible range {bpm_r}.",
        })

    if bible.get("prefer_oneshots", True):
        max_lp = int(bible.get("max_loops", 4))
        lp_cnt = int(plan.get("loop_count", 0))
        if lp_cnt > max_lp:
            violations.append({
                "code": "LOOP_BUDGET_EXCEEDED",
                "detail": f"Plan uses {lp_cnt} loops (GenreBible cap: {max_lp} to keep one-shot control).",
            })

    # Match simple "NO <token>" / "no <token>" bans from dont_rules against active track/layer names
    active_names = [str(x).lower() for x in (plan.get("layers") or []) + (plan.get("track_names") or [])]
    donts = [str(d).lower() for d in (bible.get("dont_rules") or [])]
    banned_keywords = ("rhodes", "jazz", "m1 organ", "ambient pad", "init saw")
    for kw in banned_keywords:
        if any(kw in d for d in donts) and any(kw in nm for nm in active_names):
            violations.append({
                "code": "BANNED_ROLE_PRESENT",
                "detail": f"Layer/track matches banned keyword '{kw}' from GenreBible dont_rules.",
            })

    fams = plan.get("kit_families_used") or []
    if len(fams) > 3:
        violations.append({
            "code": "INCOHERENT_KIT_COUNT",
            "detail": f"Plan mixes {len(fams)} distinct kit families ({fams}); lock to 1-2 cohesive families.",
        })

    return {
        "ok": len(violations) == 0,
        "violation_count": len(violations),
        "violations": violations,
    }
