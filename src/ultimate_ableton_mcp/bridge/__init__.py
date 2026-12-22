"""Bridge client, installer, and doctor diagnostics."""

from .client import AbletonBridgeClient, BridgeError
from .doctor import run_doctor
from .installer import discover_remote_script_targets, install_remote_script

__all__ = [
    "AbletonBridgeClient",
    "BridgeError",
    "discover_remote_script_targets",
    "install_remote_script",
    "run_doctor",
]
