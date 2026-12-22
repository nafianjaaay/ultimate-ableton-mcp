"""Thread-safe localhost TCP NDJSON server running inside Ableton Live 12."""

from __future__ import annotations

import contextlib
import hmac
import queue
import socket
import threading
import traceback
from collections.abc import Callable
from typing import Any

from .concurrency import ConcurrencyError
from .handlers import LiveCommandDispatcher
from .protocol import (
    DEFAULT_HOST,
    DEFAULT_PORT,
    decode_message,
    encode_message,
    error_response,
    ok_response,
)


class UltimateAbletonServer:
    """Binds strictly to loopback; marshals all LOM calls onto Ableton's main thread."""

    def __init__(
        self,
        dispatcher: LiveCommandDispatcher,
        host: str = DEFAULT_HOST,
        port: int = DEFAULT_PORT,
        auth_token: str | None = None,
        schedule_fn: Callable[[int, Callable[[], None]], None] | None = None,
    ):
        if host not in ("127.0.0.1", "localhost", "::1"):
            raise ValueError("UltimateAbletonServer refuses to bind outside loopback")
        self.dispatcher = dispatcher
        self.host = host
        self.port = port
        self.auth_token = auth_token
        self._schedule_fn = schedule_fn
        self._sock: socket.socket | None = None
        self._running = False
        self._accept_thread: threading.Thread | None = None
        self._tasks: queue.Queue[tuple[str, dict[str, Any], queue.Queue[dict[str, Any]]]] = queue.Queue()

    def start(self) -> int:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((self.host, self.port))
        sock.listen(4)
        sock.settimeout(0.5)
        self._sock = sock
        self.port = sock.getsockname()[1]
        self._running = True
        self._accept_thread = threading.Thread(target=self._accept_loop, daemon=True)
        self._accept_thread.start()
        return self.port

    def stop(self) -> None:
        self._running = False
        if self._sock is not None:
            with contextlib.suppress(OSError):
                self._sock.close()
            self._sock = None
        if self._accept_thread is not None:
            self._accept_thread.join(timeout=2.0)

    def _accept_loop(self) -> None:
        while self._running and self._sock is not None:
            try:
                conn, _addr = self._sock.accept()
            except TimeoutError:
                continue
            except OSError:
                break
            t = threading.Thread(target=self._handle_client, args=(conn,), daemon=True)
            t.start()

    def _execute_on_main_thread(self, method: str, params: dict[str, Any], req_id: Any) -> dict[str, Any]:
        if self._schedule_fn is None:
            return self._run_command(method, params, req_id)
        reply_q: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=1)
        self._tasks.put((method, params, reply_q))
        self._schedule_fn(0, self.drain_main_thread)
        try:
            resp = reply_q.get(timeout=10.0)
            resp["id"] = req_id
            return resp
        except queue.Empty:
            return error_response(req_id, "MAIN_THREAD_TIMEOUT", "Live main thread did not respond within 10s", applied="unknown", recovery="inspect_outcome")

    def drain_main_thread(self) -> None:
        while True:
            try:
                method, params, reply_q = self._tasks.get_nowait()
            except queue.Empty:
                break
            reply_q.put(self._run_command(method, params, None))

    def _run_command(self, method: str, params: dict[str, Any], req_id: Any) -> dict[str, Any]:
        try:
            result = self.dispatcher.dispatch(method, params)
            return ok_response(req_id, result)
        except ConcurrencyError as exc:
            return error_response(req_id, exc.code, exc.message, applied=exc.applied, recovery=exc.recovery)
        except Exception as exc:
            return error_response(req_id, "COMMAND_ERROR", str(exc), details={"trace": traceback.format_exc()[-500:]})

    def _handle_client(self, conn: socket.socket) -> None:
        buf = b""
        with conn:
            conn.settimeout(2.0)
            while self._running:
                try:
                    chunk = conn.recv(65536)
                except TimeoutError:
                    continue
                except OSError:
                    break
                if not chunk:
                    break
                buf += chunk
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    if not line.strip():
                        continue
                    req_id = None
                    try:
                        frame = decode_message(line)
                        req_id = frame.get("id")
                        if self.auth_token is not None:
                            supplied = str(frame.get("token", ""))
                            if not hmac.compare_digest(supplied, self.auth_token):
                                conn.sendall(encode_message(error_response(req_id, "UNAUTHORIZED", "Invalid bearer token")))
                                continue
                        method = str(frame.get("method", ""))
                        params = frame.get("params") or {}
                        resp = self._execute_on_main_thread(method, params, req_id)
                    except Exception as exc:
                        resp = error_response(req_id, "BAD_FRAME", str(exc))
                    try:
                        conn.sendall(encode_message(resp))
                    except OSError:
                        return
