"""Ableton Live 11/12 ControlSurface entry point for UltimateAbletonMCP."""

from __future__ import annotations

import os
from typing import Any

from .handlers import LiveCommandDispatcher
from .protocol import DEFAULT_HOST, DEFAULT_PORT
from .server import UltimateAbletonServer

try:
    from _Framework.ControlSurface import ControlSurface  # type: ignore
except ImportError:
    ControlSurface = object  # Allows importing outside Ableton for tests.


class UltimateAbletonMCP(ControlSurface):
    def __init__(self, c_instance: Any):
        super().__init__(c_instance)
        self._bridge: UltimateAbletonServer | None = None
        song = self.song()
        app = self.application()
        browser = app.browser if hasattr(app, "browser") else None
        dispatcher = LiveCommandDispatcher(song, application=app, browser=browser)
        token = os.environ.get("ULTIMATE_ABLETON_TOKEN") or None
        raw_port = os.environ.get("ULTIMATE_ABLETON_PORT", "").strip()
        try:
            port = int(raw_port) if raw_port else DEFAULT_PORT
            if not (1 <= port <= 65535):
                port = DEFAULT_PORT
        except ValueError:
            port = DEFAULT_PORT
        bridge = UltimateAbletonServer(
            dispatcher,
            host=DEFAULT_HOST,
            port=port,
            auth_token=token,
            schedule_fn=getattr(self, "schedule_message", None),
        )
        bridge.start()
        self._bridge = bridge
        if hasattr(self, "log_message"):
            self.log_message(f"UltimateAbletonMCP listening on {DEFAULT_HOST}:{bridge.port}")

    def disconnect(self) -> None:
        if self._bridge is not None:
            self._bridge.stop()
            self._bridge = None
        if ControlSurface is not object:
            super().disconnect()


def create_instance(c_instance: Any) -> UltimateAbletonMCP:
    return UltimateAbletonMCP(c_instance)
