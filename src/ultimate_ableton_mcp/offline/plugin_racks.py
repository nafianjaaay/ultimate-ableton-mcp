"""VST3 .adg rack generator exposing big plugin parameters (e.g. Serum 2) without manual Configure."""

from __future__ import annotations

import gzip
import json
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any


def vst3_uid_to_int32_tuple(hex_uid: str) -> tuple[int, int, int, int]:
    """Convert a 32-char VST3 class ID hex string into Ableton's 4 signed big-endian int32 fields."""
    clean = hex_uid.strip().replace("-", "")
    if len(clean) != 32:
        raise ValueError(f"Expected 32 hex chars for VST3 class ID, got {len(clean)}")
    raw = bytes.fromhex(clean)
    return tuple(int.from_bytes(raw[i : i + 4], byteorder="big", signed=True) for i in (0, 4, 8, 12))  # type: ignore[return-value]


def read_vst3_moduleinfo(bundle_path: Path) -> dict[str, Any] | None:
    """Read Audio Module Class metadata from a .vst3 bundle's moduleinfo.json if present."""
    info_path = bundle_path / "Contents" / "Resources" / "moduleinfo.json"
    if not info_path.exists():
        return None
    data = json.loads(info_path.read_text(encoding="utf-8", errors="ignore"))
    for cls in data.get("Classes", []):
        if cls.get("Category") == "Audio Module Class" and cls.get("CID"):
            return {
                "name": cls.get("Name", bundle_path.stem),
                "cid_hex": cls["CID"],
                "uid_int32": list(vst3_uid_to_int32_tuple(cls["CID"])),
            }
    return None


def build_plugin_rack_adg_xml(
    plugin_name: str,
    vst3_cid_hex: str,
    parameter_ids: list[int],
    *,
    rack_type: str = "instrument",
    macro_names: list[str] | None = None,
) -> bytes:
    """Build Ableton .adg rack XML listing up to 128 VST3 ParamIDs in <PluginParameterSettings>."""
    if len(parameter_ids) > 128:
        raise ValueError("Ableton rack presets expose at most 128 configured parameters")
    uid = vst3_uid_to_int32_tuple(vst3_cid_hex)
    device_tag = "InstrumentGroupDevice" if rack_type == "instrument" else "AudioEffectGroupDevice"

    root = ET.Element("Ableton", {"MajorVersion": "5", "MinorVersion": "12.0_12120"})
    group = ET.SubElement(root, device_tag)
    ET.SubElement(group, "UserName", {"Value": f"UA {plugin_name}"})
    macros = ET.SubElement(group, "MacroDisplayNames")
    for idx in range(16):
        label = macro_names[idx] if macro_names and idx < len(macro_names) else f"Macro {idx+1}"
        ET.SubElement(macros, f"MacroDisplayNames.{idx}", {"Value": label})

    branches = ET.SubElement(group, "Branches")
    branch = ET.SubElement(branches, "InstrumentBranch" if rack_type == "instrument" else "AudioEffectBranch")
    devices = ET.SubElement(branch, "DeviceChain")
    plugin = ET.SubElement(devices, "PluginDevice")
    desc = ET.SubElement(plugin, "PluginDesc")
    vst3 = ET.SubElement(desc, "Vst3PluginInfo")
    ET.SubElement(vst3, "Name", {"Value": plugin_name})
    ET.SubElement(vst3, "Uid", {f"Fields.{i}": str(v) for i, v in enumerate(uid)})

    param_list = ET.SubElement(plugin, "ParameterList")
    for slot_idx, pid in enumerate(parameter_ids):
        entry = ET.SubElement(param_list, "PluginFloatParameter", {"Id": str(slot_idx)})
        ET.SubElement(entry, "ParameterId", {"Value": str(int(pid))})

    return gzip.compress(ET.tostring(root, encoding="utf-8", xml_declaration=True))


def write_plugin_rack_adg(
    output_path: Path,
    plugin_name: str,
    vst3_cid_hex: str,
    parameter_ids: list[int],
    *,
    rack_type: str = "instrument",
    macro_names: list[str] | None = None,
) -> Path:
    data = build_plugin_rack_adg_xml(
        plugin_name,
        vst3_cid_hex,
        parameter_ids,
        rack_type=rack_type,
        macro_names=macro_names,
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(data)
    return output_path
