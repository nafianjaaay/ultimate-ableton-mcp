"""Display-unit parameter parser and solver for Ableton Live devices (stdlib only)."""

from __future__ import annotations

import math
import re
from typing import Any

# Live 12.3 -> 12.4 renamed parameter aliases.
PARAM_ALIASES = {
    "output gain": ("output gain", "output"),
    "output": ("output", "output gain"),
    "dry/wet": ("dry/wet", "dry / wet", "mix"),
    "filter freq": ("filter freq", "frequency", "cutoff"),
}

_UNIT_RE = re.compile(
    r"^\s*([+-]?(?:\d+(?:,\d{3})*(?:\.\d+)?|\.\d+)(?:e[+-]?\d+)?)\s*(k?hz|ms|s|db|%|st|ct|:\s*1)?\s*$",
    re.I,
)
_INF_RE = re.compile(r"^\s*([+-])?(?:inf|∞)\s*(db|:\s*1)?\s*$", re.I)


def parse_target_number(text: str) -> tuple[float, str] | None:
    """Parse strings like '800 Hz', '2.5 kHz', '-6 dB', '-inf dB', '3.00 : 1', 'inf : 1', 'Off', '120 ms', '70 %'."""
    low = text.strip().lower()
    if low == "off":
        return -math.inf, ""
    inf_m = _INF_RE.match(text)
    if inf_m:
        sign = -math.inf if inf_m.group(1) == "-" else math.inf
        raw_u = (inf_m.group(2) or "").lower().replace(" ", "")
        return sign, "db" if raw_u == "db" else ""
    m = _UNIT_RE.match(text)
    if not m:
        return None
    val = float(m.group(1).replace(",", ""))
    if not math.isfinite(val):
        return None
    unit = (m.group(2) or "").lower().replace(" ", "")
    if unit == ":1":
        unit = ""
    if unit == "khz":
        return val * 1000.0, "hz"
    if unit == "s":
        return val * 1000.0, "ms"
    return val, unit


def find_parameter(device: Any, name: str) -> Any:
    """Resolve parameter by exact name, case-insensitive name, or known Live 12 alias."""
    low = name.strip().lower()
    if not low:
        raise ValueError("Parameter name must not be empty")
    params = list(getattr(device, "parameters", []))
    by_low: dict[str, Any] = {}
    for p in params:
        by_low.setdefault(str(p.name).lower(), p)
    if low in by_low:
        return by_low[low]
    for alt in PARAM_ALIASES.get(low, ()):
        if alt in by_low:
            return by_low[alt]
    if len(low) >= 3:
        for key, p in by_low.items():
            if low in key:
                return p
    raise ValueError(f"Parameter '{name}' not found on device '{getattr(device, 'name', '')}'")


def _display_str(param: Any, value: float) -> str:
    if hasattr(param, "str_for_value"):
        try:
            return str(param.str_for_value(value))
        except Exception:
            return f"{value:.4f}"
    return f"{value:.4f}"


def _norm_token(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", s.lower())


def _bisect_finite_boundary(param: Any, inf_side: float, finite_side: float, steps: int = 12) -> tuple[float, tuple[float, str]]:
    """Find the furthest finite point between an infinite endpoint and a known-finite point."""
    best_v = finite_side
    best_p = parse_target_number(_display_str(param, finite_side))
    assert best_p is not None and math.isfinite(best_p[0])
    lo_b, hi_b = inf_side, finite_side
    for _ in range(steps):
        mid = 0.5 * (lo_b + hi_b)
        dm = parse_target_number(_display_str(param, mid))
        if dm is not None and math.isfinite(dm[0]):
            best_v = mid
            best_p = dm
            hi_b = mid
        else:
            lo_b = mid
    return best_v, best_p


def solve_display_value(param: Any, target: str | int | float, *, max_steps: int = 32) -> float:
    """Map a display string (e.g. '800 Hz', '-6 dB', 'On', '3.00 : 1', 'inf : 1') or raw float to param.value."""
    lo = float(param.min)
    hi = float(param.max)
    if isinstance(target, bool):
        raise ValueError(f"Boolean not accepted for parameter '{param.name}'; pass 'On'/'Off' or numeric value")
    if isinstance(target, (int, float)):
        x = float(target)
        if not math.isfinite(x):
            raise ValueError(f"Non-finite value for parameter '{param.name}'")
        return max(lo, min(hi, x))

    target_s = str(target).strip()
    parsed_target = parse_target_number(target_s)
    target_tok = _norm_token(target_s)
    if not target_tok and parsed_target is None:
        raise ValueError(f"Empty display target for parameter '{param.name}'")

    # 1. Quantized/enum check (On/Off, Filter Type, Mode, etc.).
    is_quantized = bool(getattr(param, "is_quantized", False))
    if is_quantized or (parsed_target is None and hi - lo <= 16 and target_s.isalpha()):
        items = list(getattr(param, "value_items", []))
        if items:
            for idx, label in enumerate(items):
                if _norm_token(str(label)) == target_tok:
                    return max(lo, min(hi, lo + float(idx)))
        start_i = int(round(lo))
        end_i = int(round(hi))
        if end_i - start_i <= 64:
            for i in range(start_i, end_i + 1):
                if _norm_token(_display_str(param, float(i))) == target_tok:
                    return float(i)
            if len(target_tok) >= 4:
                for i in range(start_i, end_i + 1):
                    if target_tok in _norm_token(_display_str(param, float(i))):
                        return float(i)
        raise ValueError(f"Display value '{target_s}' not found on quantized parameter '{param.name}'")

    # 2. Numeric unit binary search against Live's monotonic str_for_value readout.
    if parsed_target is None:
        for frac in (0.0, 1.0, 0.5):
            v = lo + (hi - lo) * frac
            if _norm_token(_display_str(param, v)) == target_tok:
                return v
        raise ValueError(f"Could not parse display value '{target_s}' for parameter '{param.name}'")

    want_num, want_unit = parsed_target
    d_lo = parse_target_number(_display_str(param, lo))
    d_hi = parse_target_number(_display_str(param, hi))

    a, b = lo, hi
    if d_lo is None or math.isinf(d_lo[0]):
        probe_lo: float | None = None
        for step in (0.001, 0.005, 0.02, 0.05, 0.1, 0.2, 0.5):
            cand = lo + (hi - lo) * step
            dp = parse_target_number(_display_str(param, cand))
            if dp is not None and math.isfinite(dp[0]):
                probe_lo = cand
                break
        if probe_lo is None:
            if math.isinf(want_num):
                return lo if want_num < 0 else hi
            raise ValueError(f"Parameter '{param.name}' has no finite numeric range")
        a, d_lo = _bisect_finite_boundary(param, lo, probe_lo)

    if d_hi is None or math.isinf(d_hi[0]):
        probe_hi: float | None = None
        for step in (0.999, 0.995, 0.98, 0.95, 0.9, 0.8, 0.5):
            cand = lo + (hi - lo) * step
            dp = parse_target_number(_display_str(param, cand))
            if dp is not None and math.isfinite(dp[0]):
                probe_hi = cand
                break
        if probe_hi is None:
            if math.isinf(want_num):
                return lo if want_num < 0 else hi
            raise ValueError(f"Parameter '{param.name}' readout '{_display_str(param, hi)}' is not numeric")
        b, d_hi = _bisect_finite_boundary(param, hi, probe_hi)

    ref_unit = d_hi[1] or d_lo[1]
    if want_unit and ref_unit and want_unit != ref_unit:
        raise ValueError(f"Unit mismatch for '{param.name}': got '{want_unit}', device displays '{ref_unit}'")

    ascending = d_hi[0] >= d_lo[0]
    if math.isinf(want_num):
        if want_num < 0:
            return lo if ascending else hi
        return hi if ascending else lo

    best_v = a
    best_err = abs(d_lo[0] - want_num)
    if abs(d_hi[0] - want_num) < best_err:
        best_v = b
        best_err = abs(d_hi[0] - want_num)

    for _ in range(max_steps):
        mid = 0.5 * (a + b)
        dm = parse_target_number(_display_str(param, mid))
        if dm is None or not math.isfinite(dm[0]):
            if dm is not None and math.isinf(dm[0]):
                go_high = (dm[0] < 0) == ascending
                if go_high:
                    a = mid
                else:
                    b = mid
            elif mid > best_v:
                b = mid
            else:
                a = mid
            continue
        cur = dm[0]
        err = abs(cur - want_num)
        if err < best_err:
            best_v = mid
            best_err = err
        if err <= max(1e-4, abs(want_num) * 0.002):
            return mid
        if ascending:
            if cur < want_num:
                a = mid
            else:
                b = mid
        else:
            if cur > want_num:
                a = mid
            else:
                b = mid
    return best_v
