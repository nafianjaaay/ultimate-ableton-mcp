"""Environment and bridge diagnostics checking Windows build, GPU VRAM, script hash, and Ableton."""

from __future__ import annotations

import hashlib
import platform
import shutil
import socket
import subprocess
import sys
from pathlib import Path
from typing import Any

from ultimate_ableton_mcp.bridge.installer import (
    SCRIPT_NAME,
    discover_remote_script_targets,
    repo_remote_script_dir,
)
from ultimate_ableton_mcp.config import Settings, get_settings


def _dir_digest(folder: Path) -> str | None:
    if not folder.exists():
        return None
    h = hashlib.sha256()
    for p in sorted(folder.rglob("*.py")):
        h.update(str(p.relative_to(folder)).encode("utf-8"))
        h.update(p.read_bytes())
    return h.hexdigest()[:16]


def _gpu_info() -> dict[str, Any]:
    exe = shutil.which("nvidia-smi")
    if not exe:
        return {"available": False, "reason": "nvidia-smi not found"}
    try:
        out = subprocess.check_output(
            [exe, "--query-gpu=name,memory.total,memory.free,driver_version", "--format=csv,noheader,nounits"],
            text=True,
            timeout=5,
        ).strip()
        if not out:
            return {"available": False, "reason": "empty output"}
        parts = [x.strip() for x in out.splitlines()[0].split(",")]
        return {
            "available": True,
            "name": parts[0],
            "vram_total_mb": int(parts[1]),
            "vram_free_mb": int(parts[2]),
            "driver": parts[3],
            "sequential_ml_mode": int(parts[1]) <= 6144,
        }
    except Exception as exc:
        return {"available": False, "reason": str(exc)}


def _wasapi_sidecar_path() -> Path:
    return Path(__file__).resolve().parents[3] / "sidecar" / "wasapi-tap" / "target" / "release" / "wasapi-tap.exe"


def _port_open(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=0.6):
            return True
    except OSError:
        return False


def run_doctor(settings: Settings | None = None) -> dict[str, Any]:
    cfg = settings or get_settings()
    get_win_ver = getattr(sys, "getwindowsversion", None)
    win_build = int(get_win_ver().build) if (sys.platform == "win32" and get_win_ver is not None) else 0
    src_hash = _dir_digest(repo_remote_script_dir())
    targets = discover_remote_script_targets(cfg.user_library_override)
    installed = []
    for t in targets:
        dest = t / SCRIPT_NAME
        if dest.exists():
            dh = _dir_digest(dest)
            installed.append({"path": str(dest), "hash": dh, "matches_source": dh == src_hash})

    tap_bin = _wasapi_sidecar_path()
    return {
        "os": platform.platform(),
        "windows_build": win_build,
        "wasapi_process_loopback_supported": win_build >= 20438 if sys.platform == "win32" else False,
        "wasapi_tap_binary": {"path": str(tap_bin), "built": tap_bin.exists()},
        "python": sys.version.split()[0],
        "gpu": _gpu_info(),
        "remote_script_source_hash": src_hash,
        "candidate_targets": [str(t) for t in targets],
        "installed_copies": installed,
        "bridge_endpoint": f"{cfg.host}:{cfg.port}",
        "bridge_reachable": _port_open(cfg.host, cfg.port),
        "privacy": {
            "cloud_audio_enabled": cfg.allow_cloud_audio,
            "max_cloud_audio_seconds": cfg.max_cloud_audio_seconds,
        },
        "vram_budget_mb": cfg.max_vram_mb,
    }
