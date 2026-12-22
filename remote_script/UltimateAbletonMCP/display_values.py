"""Display-unit parameter parser and solver for Ableton Live devices (stdlib only)."""

from __future__ import annotations

import re
from typing import Any

# Live 12.3 -> 12.4 renamed parameter aliases.
PARAM_ALIASES = {
    "output gain": ("output gain", "output"),
    "output": ("output", "output gain"),
    "dry/wet": ("dry/wet", "dry / wet", "mix"),
    "filter freq": ("filter freq", "frequency", "cutoff"),
}

_UNIT_RE = re.compile(r"^\s*([+-]?\d+(?:\.\d+)?)\s*(k?hz|ms|s|db|%|st|ct)?\s*$", re.I)


def parse_target_number(text: str) -> tuple[float, str] | None:
    """Parse strings like '800 Hz', '2.5 kHz', '-6 dB', '120 ms', '1.5 s', '70 %'."""
    m = _UNIT_RE.match(text)
    if not m:
        return None
    val = float(m.group(1))
    unit = (m.group(2) or "").lower()
    if unit == "khz":
        return val * 1000.0, "hz"
    if unit == "s":
        return val * 1000.0, "ms"
    return val, unit


def find_parameter(device: Any, name: str) -> Any:
    """Resolve parameter by exact name, case-insensitive name, or known Live 12 alias."""
    params = list(getattr(device, "parameters", []))
    by_low = {str(p.name).lower(): p for p in params}
    low = name.strip().lower()
    if low in by_low:
        return by_low[low]
    for alt in PARAM_ALIASES.get(low, ()):
        if alt in by_low:
            return by_low[alt]
    for key, p in by_low.items():
        if low in key:
            return p
    raise ValueError(f"Parameter '{name}' not found on device '{getattr(device, 'name', '')}'")


def _display_str(param: Any, value: float) -> str:
    if hasattr(param, "str_for_value"):
        return str(param.str_for_value(value))
    return f"{value:.4f}"


def _norm_token(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", s.lower())


def solve_display_value(param: Any, target: str | int | float, *, max_steps: int = 28) -> float:
    """Map a display string (e.g. '800 Hz', '-6 dB', 'On', 'High Pass 48dB') or raw float to param.value."""
    lo = float(param.min)
    hi = float(param.max)
    if isinstance(target, (int, float)):
        return max(lo, min(hi, float(target)))

    target_s = str(target).strip()
    target_tok = _norm_token(target_s)

    # 1. Exact quantized/enum check (On/Off, Filter Type, Mode, etc.).
    is_quantized = bool(getattr(param, "is_quantized", False))
    if is_quantized or hi - lo <= 16 and target_s.isalpha():
        items = list(getattr(param, "value_items", []))
        if items:
            for idx, label in enumerate(items):
                if _norm_token(str(label)) == target_tok:
                    return max(lo, min(hi, float(idx)))
        # Probe integer steps across small ranges.
        start_i = int(round(lo))
        end_i = int(round(hi))
        if end_i - start_i <= 64:
            for i in range(start_i, end_i + 1):
                if _norm_token(_display_str(param, float(i))) == target_tok:
                    return float(i)
            for i in range(start_i, end_i + 1):
                if target_tok in _norm_token(_display_str(param, float(i))):
                    return float(i)

    # 2. Numeric unit binary search against Live's monotonic str_for_value readout.
    parsed_target = parse_target_number(target_s)
    if parsed_target is None:
        # Last chance: literal match on a few sample points.
        for frac in (0.0, 1.0, 0.5):
            v = lo + (hi - lo) * frac
            if _norm_token(_display_str(param, v)) == target_tok:
                return v
        raise ValueError(f"Could not parse display value '{target_s}' for parameter '{param.name}'")

    want_num, want_unit = parsed_target
    d_lo = parse_target_number(_display_str(param, lo))
    d_hi = parse_target_number(_display_str(param, hi))
    if d_lo is None or d_hi is None:
        # Fallback if str_for_value is raw or formatted differently.
        return max(lo, min(hi, want_num))

    ascending = d_hi[0] >= d_lo[0]
    a, b = lo, hi
    best_v = lo
    best_err = abs(d_lo[0] - want_num)
    if abs(d_hi[0] - want_num) < best_err:
        best_v = hi
        best_err = abs(d_hi[0] - want_num)

    for _ in range(max_steps):
        mid = 0.5 * (a + b)
        dm = parse_target_number(_display_str(param, mid))
        if dm is None:
            break
        err = abs(dm[0] - want_num)
        if err < best_err:
            best_v = mid
            best_err = err
        if err <= max(1e-3, abs(want_num) * 0.002):
            return round(mid, 6)
        go_right = (dm[0] < want_num) if ascending else (dm[0] > want_num)
        if go_right:
            a = mid
        else:
            b = mid
    return round(best_v, 6)
