"""TCP NDJSON client communicating with the UltimateAbletonMCP Remote Script."""

from __future__ import annotations

import contextlib
import itertools
import json
import socket
import threading
import time
from typing import Any

from ultimate_ableton_mcp.config import Settings, get_settings


class BridgeError(RuntimeError):
    def __init__(self, code: str, message: str, *, recovery: str | None = None, applied: bool | str = False):
        super().__init__(f"[{code}] {message}")
        self.code = code
        self.message = message
        self.recovery = recovery
        self.applied = applied


class AbletonBridgeClient:
    """Thread-safe persistent loopback client with protocol v2 handshake."""

    def __init__(self, settings: Settings | None = None):
        self.settings = settings or get_settings()
        self._sock: socket.socket | None = None
        self._buf = b""
        self._seq = itertools.count(1)
        self._lock = threading.Lock()
        self.handshake_info: dict[str, Any] | None = None

    def connect(self) -> dict[str, Any]:
        with self._lock:
            self._close_unlocked()
            sock = socket.create_connection(
                (self.settings.host, self.settings.port),
                timeout=self.settings.timeout_seconds,
            )
            sock.settimeout(self.settings.timeout_seconds)
            self._sock = sock
            self._buf = b""
        info = self.call("handshake")
        if info.get("protocol_version") != 2:
            self.close()
            raise BridgeError("PROTOCOL_MISMATCH", f"Expected protocol v2, got {info.get('protocol_version')}")
        self.handshake_info = info
        return info

    def close(self) -> None:
        with self._lock:
            self._close_unlocked()

    def _close_unlocked(self) -> None:
        if self._sock is not None:
            with contextlib.suppress(OSError):
                self._sock.close()
            self._sock = None
        self._buf = b""

    def call(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        for attempt in range(2):
            try:
                return self._call_once(method, params)
            except BridgeError as exc:
                # Ableton Live updates playhead asynchronously across ticks; retry once for cue toggles.
                if (
                    attempt == 0
                    and method in ("set_cue_point", "cue_points")
                    and "did not reach" in exc.message
                ):
                    time.sleep(0.08)
                    continue
                raise
        raise BridgeError("RETRY_EXHAUSTED", f"Failed to execute '{method}'")

    def _call_once(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        req_id = next(self._seq)
        frame: dict[str, Any] = {"id": req_id, "method": method, "params": params or {}}
        if self.settings.auth_token:
            frame["token"] = self.settings.auth_token
        payload = (json.dumps(frame, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")

        with self._lock:
            if self._sock is None:
                sock = socket.create_connection(
                    (self.settings.host, self.settings.port),
                    timeout=self.settings.timeout_seconds,
                )
                sock.settimeout(self.settings.timeout_seconds)
                self._sock = sock
                self._buf = b""
            try:
                self._sock.sendall(payload)
                while b"\n" not in self._buf:
                    chunk = self._sock.recv(65536)
                    if not chunk:
                        self._close_unlocked()
                        raise BridgeError("CONNECTION_CLOSED", "Remote Script closed the socket.", applied="unknown", recovery="inspect_outcome")
                    self._buf += chunk
                line, self._buf = self._buf.split(b"\n", 1)
            except BridgeError:
                raise
            except OSError as exc:
                self._close_unlocked()
                raise BridgeError("SOCKET_ERROR", str(exc), applied="unknown", recovery="inspect_outcome") from exc

        resp = json.loads(line.decode("utf-8"))
        if not resp.get("ok"):
            err = resp.get("error", {})
            raise BridgeError(
                err.get("code", "UNKNOWN_ERROR"),
                err.get("message", "Unknown bridge failure"),
                recovery=err.get("recovery"),
                applied=err.get("applied", False),
            )
        return resp["result"]
