"""Pre-write symbolic MIDI harmonic clash and scale-membership guard."""

from __future__ import annotations

from typing import Any

from .theory import SCALES

PITCH_NAMES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
_ENHARMONIC = {"DB": "C#", "EB": "D#", "GB": "F#", "AB": "G#", "BB": "A#"}


def _root_index(token: str) -> int | None:
    norm = _ENHARMONIC.get(token.strip().upper(), token.strip().upper())
    return PITCH_NAMES.index(norm) if norm in PITCH_NAMES else None


def _parse_key_pcs(key: str) -> set[int]:
    parts = key.strip().split()
    if not parts:
        return set(range(12))
    root_s = parts[0].replace("min", "").replace("maj", "").strip()
    root_i = _root_index(root_s)
    if root_i is None:
        return set(range(12))
    scale_name = parts[1].lower() if len(parts) > 1 else ("minor" if "min" in key.lower() or key.endswith("m") else "major")
    intervals = SCALES.get(scale_name, SCALES["minor"] if "min" in scale_name else SCALES["major"])
    return {(root_i + iv) % 12 for iv in intervals}


def check_midi_harmony(
    tracks_notes: dict[str, list[dict[str, Any]]],
    *,
    target_key: str,
    allow_raised_leading_tone: bool = True,
    allow_tensions: bool = False,
    low_mud_threshold_midi: int = 40,  # E2 (~82 Hz)
    max_reported: int = 24,
) -> dict[str, Any]:
    """Audit concurrent MIDI tracks for minor-2nd clashes, muddy low intervals, and out-of-scale notes."""
    scale_pcs = _parse_key_pcs(target_key)
    allowed_pcs = set(scale_pcs)
    if allow_raised_leading_tone and len(scale_pcs) == 7:
        # Harmonic minor leading tone (e.g. A# in B minor, D# in E minor)
        parts = target_key.strip().split()
        root_i = _root_index(parts[0].replace("min", "").strip()) if parts else None
        if root_i is not None and "min" in target_key.lower():
            allowed_pcs.add((root_i + 11) % 12)

    out_of_scale: list[dict[str, Any]] = []
    clashes: list[dict[str, Any]] = []
    mud_warnings: list[dict[str, Any]] = []

    flat: list[tuple[str, float, float, int]] = []
    for tname, notes in tracks_notes.items():
        if "drum" in tname.lower() or "kick" in tname.lower() or "hat" in tname.lower():
            continue
        for n in notes:
            if n.get("mute"):
                continue
            p = int(n["pitch"])
            s = float(n["start_time"])
            d = float(n.get("duration", 0.25))
            if d <= 0:
                continue
            flat.append((tname, s, s + d, p))
            if (p % 12) not in allowed_pcs and len(out_of_scale) < max_reported:
                out_of_scale.append({
                    "track": tname,
                    "beat": round(s, 3),
                    "pitch": p,
                    "note": PITCH_NAMES[p % 12],
                })

    flat.sort(key=lambda x: x[1])
    active: list[tuple[str, float, float, int]] = []
    for t_cur, s_cur, e_cur, p_cur in flat:
        active = [a for a in active if a[2] > s_cur + 1e-4]
        for t_prev, _sp, _ep, p_prev in active:
            if t_prev == t_cur:
                continue
            diff = abs(p_cur - p_prev)
            pc_diff = min(diff % 12, 12 - (diff % 12))
            if pc_diff == 1 and not allow_tensions and len(clashes) < max_reported:
                clashes.append({
                    "code": "MINOR_2ND_CLASH",
                    "beat": round(s_cur, 3),
                    "tracks": [t_prev, t_cur],
                    "pitches": [p_prev, p_cur],
                    "notes": [PITCH_NAMES[p_prev % 12], PITCH_NAMES[p_cur % 12]],
                })
            elif p_cur < low_mud_threshold_midi and p_prev < low_mud_threshold_midi and 0 < diff < 5 and len(mud_warnings) < max_reported:
                mud_warnings.append({
                    "code": "LOW_REGISTER_MUD",
                    "beat": round(s_cur, 3),
                    "tracks": [t_prev, t_cur],
                    "pitches": [p_prev, p_cur],
                    "interval_st": diff,
                })
        active.append((t_cur, s_cur, e_cur, p_cur))

    ok = len(out_of_scale) == 0 and len(clashes) == 0
    return {
        "evidence": "[MEASURED]",
        "target_key": target_key,
        "ok": ok,
        "out_of_scale_count": len(out_of_scale),
        "clash_count": len(clashes),
        "mud_count": len(mud_warnings),
        "out_of_scale": out_of_scale,
        "clashes": clashes,
        "low_register_mud": mud_warnings,
    }
