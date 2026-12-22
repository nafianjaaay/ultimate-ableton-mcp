"""Opt-in Windows UI/hotkey bridge for Ableton actions not exposed by the Remote Script API."""

from __future__ import annotations

import os
import sys
from typing import Any

# Virtual key codes for Windows SendInput / keybd_event.
VK_CONTROL = 0x11
VK_SHIFT = 0x10
VK_MENU = 0x12
VK_TAB = 0x09

ACTIONS: dict[str, tuple[list[int], str]] = {
    "group_tracks": ([VK_CONTROL, ord("G")], "Ctrl+G"),
    "ungroup_tracks": ([VK_CONTROL, VK_SHIFT, ord("G")], "Ctrl+Shift+G"),
    "save_set": ([VK_CONTROL, ord("S")], "Ctrl+S"),
    "export_audio_dialog": ([VK_CONTROL, VK_SHIFT, ord("R")], "Ctrl+Shift+R"),
    "toggle_browser": ([VK_CONTROL, VK_MENU, ord("B")], "Ctrl+Alt+B"),
    "toggle_view": ([VK_TAB], "Tab"),
}


def is_ui_bridge_enabled() -> bool:
    return os.environ.get("ULTIMATE_ABLETON_ENABLE_UI_BRIDGE", "0") == "1"


def get_foreground_window_title() -> str:
    if sys.platform != "win32":
        return ""
    import ctypes

    user32 = ctypes.windll.user32
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return ""
    length = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buf, length + 1)
    return buf.value


def send_ableton_hotkey(action: str, *, dry_run: bool = False) -> dict[str, Any]:
    """Send an allowed Ableton shortcut ONLY if explicitly opted in and Live is foreground."""
    if action not in ACTIONS:
        raise ValueError(f"Unknown UI action '{action}'. Available: {sorted(ACTIONS)}")
    if not is_ui_bridge_enabled():
        raise PermissionError(
            "Windows UI bridge is disabled by default. Set ULTIMATE_ABLETON_ENABLE_UI_BRIDGE=1 to opt in."
        )
    keys, label = ACTIONS[action]
    title = get_foreground_window_title()
    if dry_run:
        return {"ok": True, "dry_run": True, "action": action, "shortcut": label, "foreground_window": title}
    if sys.platform != "win32":
        raise RuntimeError("Windows UI bridge requires Windows")
    if "ableton live" not in title.lower():
        raise RuntimeError(f"Refusing to send '{label}': foreground window is '{title}', not Ableton Live.")

    import ctypes
    import time

    user32 = ctypes.windll.user32
    KEYEVENTF_KEYUP = 0x0002
    for vk in keys:
        user32.keybd_event(vk, 0, 0, 0)
        time.sleep(0.02)
    for vk in reversed(keys):
        user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)
        time.sleep(0.02)
    return {"ok": True, "action": action, "shortcut": label, "foreground_window": title}
