"""Shared protocol constants and framing helpers for UltimateAbletonMCP (stdlib only)."""

from __future__ import annotations

import json
import math
from typing import Any

PROTOCOL_VERSION = 2
SCRIPT_VERSION = "0.5.1"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 9880
MAX_FRAME_BYTES = 8 * 1024 * 1024

CAPABILITIES = (
    "conditional_midi_v2",
    "project_guard_v1",
    "delta_read",
    "idempotency",
    "selective_undo",
    "native_undo_group",
    "vst3_racks",
    "set_memory",
    "arrangement_automation",
    "take_lanes",
)

# Live's Python API does not record these mutations in native Undo history.
UNDO_EXCLUDED_FIELDS = frozenset({
    "track_name",
    "solo",
    "arm",
    "color_index",
    "monitoring_state",
    "selected_track",
    "selected_scene",
    "view",
})


def finite_float(value: Any, name: str = "value", lo: float | None = None, hi: float | None = None) -> float:
    """Validate a finite numeric value (rejecting bool, NaN, and Inf) before clamping."""
    if isinstance(value, bool):
        raise ValueError(f"Expected numeric value for '{name}', got bool")
    x = float(value)
    if not math.isfinite(x):
        raise ValueError(f"Non-finite value for '{name}': {value!r}")
    if lo is not None and x < lo:
        x = lo
    if hi is not None and x > hi:
        x = hi
    return x


def volume_to_db(linear: float) -> float:
    """Convert Live's 0.0-1.0 mixer gain slider to approximate dBFS (0.85 ~= 0 dB)."""
    val = finite_float(linear, "linear", 0.0, 1.0)
    if val <= 1e-6:
        return -120.0
    if val <= 0.85:
        return round(40.0 * math.log10(val / 0.85), 2)
    return round(6.0 * (val - 0.85) / 0.15, 2)


def db_to_volume(db: float) -> float:
    """Convert dBFS target to Live's 0.0-1.0 mixer gain slider (clamped to +6 dB)."""
    val = finite_float(db, "db")
    if val <= -70.0:
        return 0.0
    if val >= 6.0:
        return 1.0
    if val >= 0.0:
        return round(0.85 + (val / 6.0) * 0.15, 6)
    return round(0.85 * (10.0 ** (val / 40.0)), 6)


def _reject_nan_constant(tok: str) -> Any:
    raise ValueError(f"Invalid JSON numeric constant: {tok}")


def encode_message(payload: dict[str, Any]) -> bytes:
    return (json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n").encode("utf-8")


def decode_message(line: bytes) -> dict[str, Any]:
    if len(line) > MAX_FRAME_BYTES:
        raise ValueError(f"Frame exceeds {MAX_FRAME_BYTES} bytes")
    obj = json.loads(line.decode("utf-8"), parse_constant=_reject_nan_constant)
    if not isinstance(obj, dict):
        raise ValueError("JSON-RPC frame must be an object")
    return obj


def error_response(
    req_id: Any,
    code: str,
    message: str,
    *,
    applied: bool | str = False,
    recovery: str | None = None,
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    err: dict[str, Any] = {"code": code, "message": message, "applied": applied}
    if recovery:
        err["recovery"] = recovery
    if details:
        err["details"] = details
    return {"id": req_id, "ok": False, "error": err}


def ok_response(req_id: Any, result: Any) -> dict[str, Any]:
    return {"id": req_id, "ok": True, "result": result}
