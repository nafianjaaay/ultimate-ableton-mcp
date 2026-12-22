"""Bridge client, installer, and doctor diagnostics."""

from .client import AbletonBridgeClient, BridgeError
from .doctor import run_doctor
from .installer import discover_remote_script_targets, install_remote_script
from .verify_live import run_bridge_verification, verify_live_or_simulator
from .win_ui import ACTIONS as UI_ACTIONS
from .win_ui import is_ui_bridge_enabled, send_ableton_hotkey

__all__ = [
    "AbletonBridgeClient",
    "BridgeError",
    "UI_ACTIONS",
    "discover_remote_script_targets",
    "install_remote_script",
    "is_ui_bridge_enabled",
    "run_bridge_verification",
    "run_doctor",
    "send_ableton_hotkey",
    "verify_live_or_simulator",
]
