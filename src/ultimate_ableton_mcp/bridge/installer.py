"""Remote Script discovery and safe installation (supports Live 12 User Library and ProgramData)."""

from __future__ import annotations

import os
import re
import shutil
import time
from pathlib import Path

SCRIPT_NAME = "UltimateAbletonMCP"


def repo_remote_script_dir() -> Path:
    return Path(__file__).resolve().parents[3] / "remote_script" / SCRIPT_NAME


def discover_remote_script_targets(override: Path | None = None) -> list[Path]:
    """Locate candidate Ableton MIDI Remote Scripts directories on Windows/macOS."""
    if override is not None:
        return [override / "Remote Scripts"]

    targets: list[Path] = []
    home = Path.home()

    # Check Live's Library.cfg for custom User Library path.
    appdata = os.environ.get("APPDATA")
    if appdata:
        ableton_dir = Path(appdata) / "Ableton"
        if ableton_dir.exists():
            for cfg in sorted(ableton_dir.glob("Live */Preferences/Library.cfg"), reverse=True):
                try:
                    txt = cfg.read_text(encoding="utf-8", errors="ignore")
                    m = re.search(r'<UserLibrary>.*?<Path Value="([^"]+)"', txt, re.S)
                    if m:
                        targets.append(Path(m.group(1)) / "Remote Scripts")
                except OSError:
                    pass

    default_win = home / "Documents" / "Ableton" / "User Library" / "Remote Scripts"
    if default_win.parent.exists():
        targets.append(default_win)

    default_mac = home / "Music" / "Ableton" / "User Library" / "Remote Scripts"
    if default_mac.parent.exists():
        targets.append(default_mac)

    # Fallback: system MIDI Remote Scripts under ProgramData on Windows.
    program_data = os.environ.get("PROGRAMDATA", r"C:\ProgramData")
    live_root = Path(program_data) / "Ableton"
    if live_root.exists():
        for live_dir in sorted(live_root.glob("Live *"), reverse=True):
            cand = live_dir / "Resources" / "MIDI Remote Scripts"
            if cand.exists():
                targets.append(cand)

    deduped: list[Path] = []
    for t in targets:
        if t not in deduped:
            deduped.append(t)
    return deduped


def install_remote_script(target_dir: Path | None = None, *, dry_run: bool = False) -> dict[str, str | bool]:
    src = repo_remote_script_dir()
    if not src.exists():
        raise FileNotFoundError(f"Bundled Remote Script not found at {src}")

    if target_dir is None:
        targets = discover_remote_script_targets()
        if not targets:
            raise RuntimeError("No Ableton Remote Scripts folder found; pass --target explicitly.")
        target_dir = targets[0]

    dest = target_dir / SCRIPT_NAME
    if dry_run:
        return {"dry_run": True, "source": str(src), "destination": str(dest)}

    target_dir.mkdir(parents=True, exist_ok=True)
    backup_path = ""
    if dest.exists():
        stamp = time.strftime("%Y%m%d_%H%M%S")
        backup = target_dir / f"{SCRIPT_NAME}.backup-{stamp}"
        shutil.copytree(dest, backup)
        shutil.rmtree(dest)
        backup_path = str(backup)

    shutil.copytree(src, dest)
    return {
        "installed": True,
        "source": str(src),
        "destination": str(dest),
        "backup": backup_path,
    }
