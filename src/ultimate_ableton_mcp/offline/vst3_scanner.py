"""Universal VST3 bundle scanner covering Windows/macOS vendor folders and moduleinfo.json layouts."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

from .plugin_racks import vst3_uid_to_int32_tuple, write_plugin_rack_adg

PLUGIN_MAPS_DIR = Path(__file__).resolve().parents[1] / "plugin_maps"
MIDI_CC_MAPS_DIR = PLUGIN_MAPS_DIR / "midi_cc"
SERUM2_MAP_PATH = PLUGIN_MAPS_DIR / "serum2_vst3.json"
SERUM2FX_MAP_PATH = PLUGIN_MAPS_DIR / "serum2fx_vst3.json"

_TRAILING_COMMA_RE = re.compile(r'("(?:\\.|[^"\\])*")|,\s*([}\]])')
_VST3_INDEX_CACHE: dict[str, Path] | None = None
_CC_INDEX_CACHE: list[tuple[list[str], Path]] | None = None


def _norm_key(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", name.lower())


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


def _build_vst3_index() -> dict[str, Path]:
    global _VST3_INDEX_CACHE
    if _VST3_INDEX_CACHE is not None:
        return _VST3_INDEX_CACHE
    idx: dict[str, Path] = {}
    if PLUGIN_MAPS_DIR.exists():
        for fp in sorted(PLUGIN_MAPS_DIR.glob("*.json")):
            stem = fp.stem.replace("_vst3", "")
            idx[_norm_key(stem)] = fp
            try:
                meta = json.loads(fp.read_text(encoding="utf-8"))
                pname = str(meta.get("plugin", ""))
                vendor = str(meta.get("vendor", ""))
                if pname:
                    idx[_norm_key(pname)] = fp
                    if vendor:
                        idx[_norm_key(vendor + pname)] = fp
            except (OSError, ValueError):
                continue
    _VST3_INDEX_CACHE = idx
    return idx


def _build_cc_index() -> list[tuple[list[str], Path]]:
    global _CC_INDEX_CACHE
    if _CC_INDEX_CACHE is not None:
        return _CC_INDEX_CACHE
    entries: list[tuple[list[str], Path]] = []
    if MIDI_CC_MAPS_DIR.exists():
        for fp in sorted(MIDI_CC_MAPS_DIR.glob("*.json")):
            try:
                meta = json.loads(fp.read_text(encoding="utf-8"))
                pats = [_norm_key(fp.stem), _norm_key(str(meta.get("plugin_name", "")))]
                for mp in meta.get("match_patterns", []):
                    pats.append(_norm_key(str(mp)))
                entries.append(([p for p in pats if p], fp))
            except (OSError, ValueError):
                continue
    _CC_INDEX_CACHE = entries
    return entries


def list_shipped_plugin_maps() -> dict[str, Any]:
    """List all bundled MIT-licensed VST3 parameter maps and MIDI CC maps."""
    vst3_list: list[dict[str, Any]] = []
    if PLUGIN_MAPS_DIR.exists():
        for fp in sorted(PLUGIN_MAPS_DIR.glob("*.json")):
            try:
                data = json.loads(fp.read_text(encoding="utf-8"))
                vst3_list.append({
                    "plugin": data.get("plugin", fp.stem),
                    "vendor": data.get("vendor", ""),
                    "class_id": data.get("class_id", ""),
                    "count": data.get("count", len(data.get("parameters", []))),
                    "has_groups": bool(data.get("groups")),
                    "file": fp.name,
                })
            except (OSError, ValueError):
                continue
    cc_list: list[str] = []
    if MIDI_CC_MAPS_DIR.exists():
        cc_list = [fp.stem for fp in sorted(MIDI_CC_MAPS_DIR.glob("*.json"))]
    return {
        "vst3_count": len(vst3_list),
        "midi_cc_count": len(cc_list),
        "vst3_maps": vst3_list,
        "midi_cc_maps": cc_list,
    }


def load_shipped_plugin_map(plugin: str) -> dict[str, Any] | None:
    """Load any bundled MIT VST3 parameter map (45 plugins: Serum 2, Pro-Q 4, Ozone 12, ShaperBox 3, ...)."""
    key = _norm_key(plugin)
    if not key:
        return None
    idx = _build_vst3_index()
    path = idx.get(key)
    if path is None:
        for k, fp in idx.items():
            if key in k or k in key:
                path = fp
                break
    if path is None or not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def load_midi_cc_map(plugin: str) -> dict[str, Any] | None:
    """Load any bundled MIT MIDI CC map (100 synths/samplers: Kontakt 8, Arturia V, Massive X, ...)."""
    key = _norm_key(plugin)
    if not key:
        return None
    for pats, fp in _build_cc_index():
        if any(key == p or key in p or p in key for p in pats):
            return json.loads(fp.read_text(encoding="utf-8"))
    return None


def flatten_plugin_map_params(data: dict[str, Any]) -> list[tuple[str, int]]:
    """Normalize both group-based (Serum 2) and flat-list (Pro-Q 4, ShaperBox 3) maps to [(name, id)]."""
    out: list[tuple[str, int]] = []
    raw_params = data.get("parameters")
    if isinstance(raw_params, list):
        for item in raw_params:
            if isinstance(item, list) and len(item) >= 2:
                out.append((str(item[0]), int(item[1])))
            elif isinstance(item, dict) and "name" in item and "id" in item:
                out.append((str(item["name"]), int(item["id"])))
    groups = data.get("groups")
    if isinstance(groups, dict):
        for items in groups.values():
            if isinstance(items, list):
                for item in items:
                    if isinstance(item, list) and len(item) >= 2:
                        out.append((str(item[0]), int(item[1])))
                    elif isinstance(item, dict) and "name" in item and "id" in item:
                        out.append((str(item["name"]), int(item["id"])))
    return out


def build_plugin_rack_from_map(
    plugin: str,
    output_path: Path,
    *,
    param_query: str = "",
    rack_type: str = "auto",
    max_params: int = 128,
) -> dict[str, Any]:
    """Generate an Ableton .adg rack exposing up to 128 mapped VST3 parameters automatically."""
    data = load_shipped_plugin_map(plugin)
    if data is None:
        raise ValueError(f"No bundled VST3 parameter map for '{plugin}'")
    cid = str(data.get("class_id", ""))
    if not cid:
        raise ValueError(f"Map for '{plugin}' has no class_id")
    all_params = flatten_plugin_map_params(data)
    q = param_query.strip().lower()
    if q:
        tokens = [t.strip() for t in q.split(",") if t.strip()]
        selected = [(n, pid) for n, pid in all_params if any(t in n.lower() for t in tokens)]
    else:
        selected = all_params
    selected = selected[: max(1, min(128, max_params))]
    if not selected:
        raise ValueError(f"No parameters matched query '{param_query}' in '{plugin}'")

    resolved_type = rack_type
    if resolved_type == "auto":
        pname_l = str(data.get("plugin", plugin)).lower()
        is_inst = any(tok in pname_l for tok in ("serum 2", "massive", "surge")) and "fx" not in pname_l
        resolved_type = "instrument" if is_inst else "audio_effect"

    ids = [pid for _n, pid in selected]
    write_plugin_rack_adg(
        output_path,
        str(data.get("plugin", plugin)),
        cid,
        ids,
        rack_type=resolved_type,
        macro_names=[n for n, _pid in selected[:16]],
    )
    return {
        "plugin": data.get("plugin", plugin),
        "vendor": data.get("vendor", ""),
        "class_id": cid,
        "rack_type": resolved_type,
        "output_path": str(output_path),
        "exposed_count": len(selected),
        "exposed_params": [n for n, _pid in selected[:32]],
    }
