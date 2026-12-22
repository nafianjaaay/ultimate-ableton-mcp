"""P2 extra preset inspectors (.adv, .alc, .fxp, .fxb, .nksf, .h2p) and safe offline .als XML writer."""

from __future__ import annotations

import gzip
import struct
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any


def inspect_extra_preset(path: Path) -> dict[str, Any]:
    """Inspect .adv, .alc, .fxp, .fxb, .nksf, or .h2p preset metadata safely without mutating files."""
    if not path.exists():
        raise FileNotFoundError(f"Preset not found: {path}")
    ext = path.suffix.lower()
    raw = path.read_bytes()

    if ext == ".serumpreset":
        from .serum2_presets import inspect_serum2_preset

        return inspect_serum2_preset(path)

    if ext in (".adv", ".alc"):
        xml_bytes = gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw
        root = ET.fromstring(xml_bytes)
        devices = [el.tag for el in root.iter() if el.tag.endswith("Device")][:24]
        return {
            "format": ext.lstrip("."),
            "path": str(path),
            "root_tag": root.tag,
            "major_version": root.attrib.get("MajorVersion", ""),
            "minor_version": root.attrib.get("MinorVersion", ""),
            "devices": devices,
        }

    if ext in (".fxp", ".fxb"):
        if len(raw) < 28 or raw[:4] != b"CcnK":
            raise ValueError(f"Invalid {ext} header (expected 'CcnK' magic)")
        _magic, byte_size, fx_magic, version, fx_id, fx_version = struct.unpack(">4sI4sIII", raw[:24])
        name_bytes = raw[28:56] if len(raw) >= 56 else b""
        return {
            "format": ext.lstrip("."),
            "path": str(path),
            "byte_size": byte_size,
            "chunk_type": fx_magic.decode("ascii", errors="ignore"),
            "version": version,
            "plugin_id": fx_id.to_bytes(4, "big", signed=False).decode("ascii", errors="ignore"),
            "plugin_version": fx_version,
            "preset_name": name_bytes.split(b"\x00", 1)[0].decode("utf-8", errors="ignore"),
        }

    if ext == ".nksf":
        if len(raw) < 12 or raw[:4] != b"RIFF" or raw[8:12] != b"NIKS":
            raise ValueError("Invalid .nksf header (expected RIFF/NIKS)")
        chunks: list[dict[str, Any]] = []
        pos = 12
        while pos + 8 <= len(raw) and len(chunks) < 16:
            cid = raw[pos : pos + 4].decode("ascii", errors="ignore")
            csz = struct.unpack("<I", raw[pos + 4 : pos + 8])[0]
            chunks.append({"id": cid, "size": csz})
            pos += 8 + csz + (csz & 1)
        return {"format": "nksf", "path": str(path), "riff_size": struct.unpack("<I", raw[4:8])[0], "chunks": chunks}

    if ext == ".h2p":
        text = raw.decode("utf-8", errors="ignore")
        meta: dict[str, str] = {}
        params: dict[str, str] = {}
        in_meta = False
        for line in text.splitlines():
            s = line.strip()
            if not s or s.startswith("//"):
                continue
            if s.startswith("/*@Meta"):
                in_meta = True
                continue
            if s.startswith("*/"):
                in_meta = False
                continue
            if "=" in s:
                k, v = s.split("=", 1)
                if in_meta:
                    meta[k.strip()] = v.strip().strip("'\"")
                elif len(params) < 64:
                    params[k.strip()] = v.strip()
        return {"format": "h2p", "path": str(path), "meta": meta, "sample_params": params}

    raise ValueError(f"Unsupported extra preset extension '{ext}'")


def patch_als_safe(
    source_path: Path,
    output_path: Path,
    *,
    tempo: float | None = None,
    track_renames: dict[str, str] | None = None,
    mute_tracks: list[str] | None = None,
) -> dict[str, Any]:
    """Safely patch an offline .als gzipped XML Set and write to a NEW output path."""
    if source_path.resolve() == output_path.resolve():
        raise ValueError("Refusing to overwrite source .als in place; specify a separate output_path")
    if not source_path.exists():
        raise FileNotFoundError(f".als not found: {source_path}")

    raw = source_path.read_bytes()
    xml_bytes = gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw
    root = ET.fromstring(xml_bytes)
    changes: list[str] = []

    if tempo is not None:
        clamped = max(20.0, min(999.0, float(tempo)))
        for tag in ("Tempo/Manual", "MainTrack/DeviceChain/Mixer/Tempo/Manual"):
            node = root.find(f".//{tag}")
            if node is not None and "Value" in node.attrib:
                node.attrib["Value"] = f"{clamped:.4f}"
                changes.append(f"tempo={clamped:.4f}")
                break

    renames = {k.lower(): v for k, v in (track_renames or {}).items()}
    mute_set = {m.lower() for m in (mute_tracks or [])}

    for tr in root.findall(".//Tracks/*"):
        name_node = tr.find("./Name/EffectiveName")
        if name_node is None:
            name_node = tr.find("./Name/UserName")
        if name_node is None:
            continue
        cur_name = str(name_node.attrib.get("Value", ""))
        low = cur_name.lower()
        if low in renames:
            user_node = tr.find("./Name/UserName")
            if user_node is not None:
                user_node.attrib["Value"] = renames[low]
            eff_node = tr.find("./Name/EffectiveName")
            if eff_node is not None:
                eff_node.attrib["Value"] = renames[low]
            changes.append(f"rename:{cur_name}->{renames[low]}")
        if low in mute_set:
            spk = tr.find("./DeviceChain/Mixer/Speaker/Manual")
            if spk is not None:
                spk.attrib["Value"] = "false"
                changes.append(f"mute:{cur_name}")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(gzip.compress(ET.tostring(root, encoding="utf-8", xml_declaration=True)))
    return {
        "source": str(source_path),
        "output": str(output_path),
        "changes": changes,
        "change_count": len(changes),
    }
