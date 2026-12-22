"""Contract verification harness for live Ableton Live 12 or the headless simulator."""

from __future__ import annotations

import sys
import time
from pathlib import Path
from typing import Any

from ultimate_ableton_mcp.bridge.client import AbletonBridgeClient, BridgeError
from ultimate_ableton_mcp.config import Settings, get_settings


def run_bridge_verification(client: AbletonBridgeClient, *, safe_readonly: bool = True) -> dict[str, Any]:
    """Run structured contract checks against a running Live bridge (or simulator)."""
    checks: list[dict[str, Any]] = []

    def _check(name: str, fn: Any) -> Any:
        t0 = time.perf_counter()
        try:
            detail = fn()
            checks.append({"name": name, "ok": True, "ms": round((time.perf_counter() - t0) * 1000, 1), "detail": detail})
            return detail
        except Exception as exc:
            checks.append({"name": name, "ok": False, "ms": round((time.perf_counter() - t0) * 1000, 1), "error": str(exc)})
            return None

    hs = _check("handshake", lambda: client.call("handshake"))
    _check("capabilities", lambda: {"count": len(client.call("capabilities").get("capabilities", []))})
    ov = _check("get_session_overview", lambda: client.call("get_session_overview"))
    _check("session_control_status", lambda: client.call("session_control", {"action": "status"}))
    _check("song_scale_get", lambda: client.call("song_scale", {"action": "get"}))
    _check("groove_pool_list", lambda: client.call("groove_pool", {"action": "list"}))
    _check("return_tracks_list", lambda: client.call("return_tracks", {"action": "list"}))
    _check("cue_points_list", lambda: client.call("cue_points", {"action": "list"}))
    _check("browser_search_eq", lambda: {"count": client.call("browser_search", {"query": "EQ Eight", "max_results": 5}).get("count", 0)})
    _check("measure_levels", lambda: client.call("measure_levels"))

    # Security contract: allowlist MUST reject private attribute write.
    def _reject_private() -> str:
        try:
            client.call("lom_set", {"path": "song", "property": "__class__", "value": 1})
        except BridgeError as exc:
            if "allowlist" in str(exc).lower() or "permission" in str(exc).lower():
                return "blocked_as_expected"
            raise
        raise AssertionError("lom_set allowed __class__!")

    _check("security_lom_set_blocks_private", _reject_private)

    if ov and ov.get("tracks"):
        tid = ov["tracks"][0]["track_id"]
        _check("track_routing_get", lambda: client.call("get_track_routing", {"track_id": tid}))
        _check("track_sub_routing_get", lambda: client.call("track_sub_routing", {"track_id": tid, "action": "get"}))

    if not safe_readonly:
        _check("tap_tempo_and_undo", lambda: {
            "tapped": client.call("session_control", {"action": "tap_tempo"}).get("tempo"),
            "after_undo": client.call("session_control", {"action": "undo"}).get("tempo"),
        })

    passed = sum(1 for c in checks if c["ok"])
    return {
        "ok": passed == len(checks),
        "passed": passed,
        "total": len(checks),
        "script_version": hs.get("script_version") if isinstance(hs, dict) else None,
        "live_version": hs.get("live_version") if isinstance(hs, dict) else None,
        "safe_readonly": safe_readonly,
        "checks": checks,
    }


def verify_live_or_simulator(*, use_simulator: bool = False, safe_readonly: bool = True, settings: Settings | None = None) -> dict[str, Any]:
    if use_simulator:
        rs_parent = str(Path(__file__).resolve().parents[3] / "remote_script")
        if rs_parent not in sys.path:
            sys.path.insert(0, rs_parent)
        from UltimateAbletonMCP.handlers import LiveCommandDispatcher
        from UltimateAbletonMCP.server import UltimateAbletonServer

        from ultimate_ableton_mcp.simulator import FakeApplication, FakeBrowser, FakeSong

        song = FakeSong()
        browser = FakeBrowser(song)
        app = FakeApplication(browser=browser)
        srv = UltimateAbletonServer(LiveCommandDispatcher(song, application=app, browser=browser), host="127.0.0.1", port=0)
        port = srv.start()
        client = AbletonBridgeClient(Settings(host="127.0.0.1", port=port))
        try:
            client.connect()
            rep = run_bridge_verification(client, safe_readonly=False)
            rep["target"] = "simulator"
            return rep
        finally:
            client.close()
            srv.stop()

    cfg = settings or get_settings()
    client = AbletonBridgeClient(cfg)
    try:
        client.connect()
        rep = run_bridge_verification(client, safe_readonly=safe_readonly)
        rep["target"] = f"live:{cfg.host}:{cfg.port}"
        return rep
    finally:
        client.close()
