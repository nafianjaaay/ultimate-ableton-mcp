"""Shared protocol constants and framing helpers for UltimateAbletonMCP (stdlib only)."""

from __future__ import annotations

import json
import math
from typing import Any

PROTOCOL_VERSION = 2
SCRIPT_VERSION = "0.1.0"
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
    "monitoring_state",
    "selected_track",
    "selected_scene",
    "view",
})


def volume_to_db(linear: float) -> float:
    """Convert Live's 0.0-1.0 mixer gain slider to approximate dBFS (0.85 ~= 0 dB)."""
    if linear <= 1e-6:
        return -120.0
    if linear <= 0.85:
        ratio = linear / 0.85
        return round(40.0 * math.log10(ratio), 2)
    return round(6.0 * (linear - 0.85) / 0.15, 2)


def db_to_volume(db: float) -> float:
    """Convert dBFS target to Live's 0.0-1.0 mixer gain slider (clamped to +6 dB)."""
    if db <= -70.0:
        return 0.0
    if db >= 6.0:
        return 1.0
    if db >= 0.0:
        return round(0.85 + (db / 6.0) * 0.15, 6)
    return round(0.85 * (10.0 ** (db / 40.0)), 6)


def encode_message(payload: dict[str, Any]) -> bytes:
    return (json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")


def decode_message(line: bytes) -> dict[str, Any]:
    if len(line) > MAX_FRAME_BYTES:
        raise ValueError(f"Frame exceeds {MAX_FRAME_BYTES} bytes")
    obj = json.loads(line.decode("utf-8"))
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
