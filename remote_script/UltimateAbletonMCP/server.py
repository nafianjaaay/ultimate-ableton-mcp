"""Thread-safe localhost TCP NDJSON server running inside Ableton Live 12."""

from __future__ import annotations

import contextlib
import hmac
import queue
import socket
import sys
import threading
import traceback
from collections.abc import Callable
from typing import Any

from .concurrency import ConcurrencyError
from .handlers import LiveCommandDispatcher
from .protocol import (
    DEFAULT_HOST,
    DEFAULT_PORT,
    MAX_FRAME_BYTES,
    decode_message,
    encode_message,
    error_response,
    ok_response,
)

MAX_CLIENTS = 16
MAX_TASKS_PER_TICK = 16


class UltimateAbletonServer:
    """Binds strictly to loopback; marshals all LOM calls safely onto Ableton's main thread."""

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
        self._clients_lock = threading.Lock()
        self._clients: set[socket.socket] = set()
        self._client_threads: set[threading.Thread] = set()
        self._sched_lock = threading.Lock()
        self._drain_scheduled = False
        self._tasks: queue.Queue[tuple[str, dict[str, Any], queue.Queue[dict[str, Any]], threading.Event]] = queue.Queue()

    def start(self) -> int:
        family = socket.AF_INET6 if ":" in self.host else socket.AF_INET
        sock = socket.socket(family, socket.SOCK_STREAM)
        if sys.platform == "win32" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((self.host, self.port))
        sock.listen(8)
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
        with self._clients_lock:
            active_socks = list(self._clients)
            active_threads = list(self._client_threads)
            self._clients.clear()
        for cs in active_socks:
            with contextlib.suppress(OSError):
                cs.close()
        if self._accept_thread is not None:
            self._accept_thread.join(timeout=2.0)
        for ct in active_threads:
            ct.join(timeout=1.0)
        with self._clients_lock:
            self._client_threads.clear()

    def _accept_loop(self) -> None:
        while self._running and self._sock is not None:
            try:
                conn, _addr = self._sock.accept()
            except TimeoutError:
                continue
            except OSError:
                break
            with self._clients_lock:
                if len(self._clients) >= MAX_CLIENTS:
                    with contextlib.suppress(OSError):
                        conn.sendall(encode_message(error_response(None, "BUSY", "Too many concurrent clients")))
                        conn.close()
                    continue
                self._clients.add(conn)
                t = threading.Thread(target=self._handle_client, args=(conn,), daemon=True)
                self._client_threads.add(t)
            t.start()

    def _schedule_drain(self) -> None:
        if self._schedule_fn is None or not self._running:
            return
        with self._sched_lock:
            if self._drain_scheduled:
                return
            self._drain_scheduled = True
        try:
            self._schedule_fn(1, self.drain_main_thread)
        except Exception:
            with self._sched_lock:
                self._drain_scheduled = False
            raise

    def _execute_on_main_thread(self, method: str, params: dict[str, Any], req_id: Any) -> dict[str, Any]:
        if self._schedule_fn is None:
            return self._run_command(method, params, req_id)
        reply_q: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=1)
        cancelled = threading.Event()
        self._tasks.put((method, params, reply_q, cancelled))
        try:
            self._schedule_drain()
        except Exception as exc:
            cancelled.set()
            return error_response(req_id, "SCHEDULER_ERROR", f"Failed to schedule main-thread task: {exc}")
        try:
            resp = reply_q.get(timeout=10.0)
            resp["id"] = req_id
            return resp
        except queue.Empty:
            # Mark cancelled so main thread skips stale mutation if it wakes up later.
            cancelled.set()
            return error_response(
                req_id,
                "MAIN_THREAD_TIMEOUT",
                "Live main thread did not respond within 10s",
                applied="unknown",
                recovery="inspect_outcome",
            )

    def drain_main_thread(self) -> None:
        with self._sched_lock:
            self._drain_scheduled = False
        if not self._running:
            return
        processed = 0
        while processed < MAX_TASKS_PER_TICK and self._running:
            try:
                method, params, reply_q, cancelled = self._tasks.get_nowait()
            except queue.Empty:
                break
            if cancelled.is_set():
                continue
            reply_q.put(self._run_command(method, params, None))
            processed += 1
        if not self._tasks.empty() and self._running:
            with contextlib.suppress(Exception):
                self._schedule_drain()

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
        try:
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
                    if len(buf) > MAX_FRAME_BYTES and b"\n" not in buf:
                        with contextlib.suppress(OSError):
                            conn.sendall(encode_message(error_response(None, "FRAME_TOO_LARGE", f"Frame exceeds {MAX_FRAME_BYTES} bytes")))
                        return
                    while b"\n" in buf:
                        line, buf = buf.split(b"\n", 1)
                        if len(line) > MAX_FRAME_BYTES:
                            with contextlib.suppress(OSError):
                                conn.sendall(encode_message(error_response(None, "FRAME_TOO_LARGE", f"Frame exceeds {MAX_FRAME_BYTES} bytes")))
                            return
                        if not line.strip():
                            continue
                        req_id = None
                        try:
                            frame = decode_message(line)
                            req_id = frame.get("id")
                            if self.auth_token is not None:
                                supplied_raw = frame.get("token", "")
                                supplied_b = supplied_raw.encode("utf-8") if isinstance(supplied_raw, str) else b""
                                if not hmac.compare_digest(supplied_b, self.auth_token.encode("utf-8")):
                                    conn.sendall(encode_message(error_response(req_id, "UNAUTHORIZED", "Invalid bearer token")))
                                    continue
                            method = frame.get("method")
                            params = frame.get("params")
                            if not isinstance(method, str) or not method:
                                raise ValueError("frame 'method' must be a non-empty string")
                            if params is None:
                                params = {}
                            if not isinstance(params, dict):
                                raise ValueError("frame 'params' must be an object")
                            resp = self._execute_on_main_thread(method, params, req_id)
                        except Exception as exc:
                            resp = error_response(req_id, "BAD_FRAME", str(exc))
                        try:
                            conn.sendall(encode_message(resp))
                        except OSError:
                            return
        finally:
            with self._clients_lock:
                self._clients.discard(conn)
                self._client_threads.discard(threading.current_thread())
