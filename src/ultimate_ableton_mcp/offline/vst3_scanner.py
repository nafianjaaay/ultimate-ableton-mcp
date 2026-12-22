"""Universal VST3 bundle scanner covering Windows/macOS vendor folders and moduleinfo.json layouts."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

from .plugin_racks import vst3_uid_to_int32_tuple

SERUM2_MAP_PATH = Path(__file__).resolve().parents[1] / "plugin_maps" / "serum2_vst3.json"
SERUM2FX_MAP_PATH = Path(__file__).resolve().parents[1] / "plugin_maps" / "serum2fx_vst3.json"

_TRAILING_COMMA_RE = re.compile(r'("(?:\\.|[^"\\])*")|,\s*([}\]])')


def _parse_lenient_json(raw: str) -> dict[str, Any]:
    """Parse Steinberg moduleinfo.json files, including older builds with trailing commas."""
    cleaned = _TRAILING_COMMA_RE.sub(lambda m: m.group(1) if m.group(1) else m.group(2), raw)
    data = json.loads(cleaned)
    if not isinstance(data, dict):
        raise ValueError("moduleinfo.json root must be an object")
    return data


def default_vst3_dirs() -> list[Path]:
    dirs: list[Path] = []
    override = os.environ.get("ULTIMATE_ABLETON_VST3_PATH")
    if override:
        dirs.extend(Path(p) for p in override.split(os.pathsep) if p.strip())
    common = os.environ.get("COMMONPROGRAMFILES")
    if common:
        dirs.append(Path(common) / "VST3")
    local_app = os.environ.get("LOCALAPPDATA")
    if local_app:
        dirs.append(Path(local_app) / "Programs" / "Common" / "VST3")
    # macOS standard locations
    dirs.append(Path("/Library/Audio/Plug-Ins/VST3"))
    dirs.append(Path.home() / "Library" / "Audio" / "Plug-Ins" / "VST3")
    return [d for d in dirs if d.exists()]


def _read_moduleinfo_entries(bundle: Path) -> list[dict[str, Any]]:
    """Return all Audio Module Class entries from Contents/Resources/ or Contents/ moduleinfo.json."""
    for rel in ("Contents/Resources/moduleinfo.json", "Contents/moduleinfo.json"):
        cand = bundle / rel
        if not cand.exists():
            continue
        try:
            data = _parse_lenient_json(cand.read_text(encoding="utf-8-sig", errors="ignore"))
        except (OSError, ValueError):
            continue
        factory_vendor = ""
        factory_info = data.get("Factory Info")
        if isinstance(factory_info, dict):
            factory_vendor = str(factory_info.get("Vendor", ""))
        top_vendor = str(data.get("Vendor", "")) or factory_vendor
        entries: list[dict[str, Any]] = []
        for cls in data.get("Classes", []):
            if not isinstance(cls, dict) or cls.get("Category") != "Audio Module Class" or not cls.get("CID"):
                continue
            raw_subs = cls.get("Sub Categories")
            if isinstance(raw_subs, list):
                subs = [str(s) for s in raw_subs]
            elif isinstance(raw_subs, str) and raw_subs.strip():
                subs = [s.strip() for s in raw_subs.split("|") if s.strip()]
            else:
                subs = []
            entries.append({
                "name": str(cls.get("Name", bundle.stem)),
                "vendor": str(cls.get("Vendor", "")) or top_vendor,
                "version": str(cls.get("Version", "") or data.get("Version", "")),
                "cid_hex": str(cls["CID"]),
                "uid_int32": list(vst3_uid_to_int32_tuple(str(cls["CID"]))),
                "subcategories": subs,
            })
        if entries:
            return entries
    return []


def _is_nested_inside_bundle(path: Path, root: Path) -> bool:
    """Skip inner binaries like Foo.vst3/Contents/x86_64-win/Foo.vst3."""
    for parent in path.parents:
        if parent == root:
            break
        if parent.suffix.lower() == ".vst3":
            return True
    return False


def scan_installed_vst3s(roots: list[Path] | None = None, *, query: str = "") -> list[dict[str, Any]]:
    """Discover installed .vst3 bundles without loading binaries."""
    search_roots = roots if roots is not None else default_vst3_dirs()
    q = query.strip().lower()
    seen: set[tuple[str, str]] = set()
    found: list[dict[str, Any]] = []

    for root in search_roots:
        if not root.exists():
            continue
        for path in sorted(root.rglob("*.vst3")):
            if _is_nested_inside_bundle(path, root):
                continue
            resolved = str(path.resolve()).lower()
            entries = _read_moduleinfo_entries(path)
            if not entries:
                key = (resolved, "")
                if key in seen:
                    continue
                seen.add(key)
                name = path.stem
                if q and q not in name.lower() and q not in str(path).lower():
                    continue
                found.append({
                    "name": name,
                    "path": str(path),
                    "has_moduleinfo": False,
                    "vendor": path.parent.name,
                    "version": "",
                    "cid_hex": None,
                    "uid_int32": None,
                    "subcategories": [],
                })
                continue
            for meta in entries:
                key = (resolved, str(meta["cid_hex"]).lower())
                if key in seen:
                    continue
                seen.add(key)
                name = meta["name"]
                if q and q not in name.lower() and q not in str(path).lower():
                    continue
                found.append({
                    "name": name,
                    "path": str(path),
                    "has_moduleinfo": True,
                    "vendor": meta["vendor"] or path.parent.name,
                    "version": meta["version"],
                    "cid_hex": meta["cid_hex"],
                    "uid_int32": meta["uid_int32"],
                    "subcategories": meta["subcategories"],
                })
    return found


def load_shipped_plugin_map(plugin: str) -> dict[str, Any] | None:
    """Load bundled MIT-licensed parameter maps (Serum 2, Serum 2 FX)."""
    key = plugin.lower().replace(" ", "").replace("-", "").replace("_", "")
    path = None
    if key in ("serum2", "xferrecordsserum2"):
        path = SERUM2_MAP_PATH
    elif key in ("serum2fx", "xferrecordsserum2fx"):
        path = SERUM2FX_MAP_PATH
    if path is None or not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))
