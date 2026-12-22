"""Steinberg .vstpreset container codec and safe native preset helpers (Vital, FabFilter, Valhalla)."""

from __future__ import annotations

import json
import struct
from pathlib import Path
from typing import Any

VST3_MAGIC = b"VST3"
LIST_MAGIC = b"List"
HEADER_SIZE = 48


def read_vstpreset(data: bytes) -> dict[str, Any]:
    """Parse a Steinberg .vstpreset binary container with strict chunk bounds checks."""
    if len(data) < HEADER_SIZE or data[:4] != VST3_MAGIC:
        raise ValueError("Not a valid .vstpreset file (missing VST3 header)")
    version = struct.unpack_from("<i", data, 4)[0]
    try:
        class_id = data[8:40].decode("ascii")
    except UnicodeDecodeError as exc:
        raise ValueError("VST3 class ID is not ASCII text") from exc
    if not all(c in "0123456789abcdefABCDEF" for c in class_id):
        raise ValueError("VST3 class ID must be 32 hex characters")
    list_offset = struct.unpack_from("<q", data, 40)[0]
    if list_offset < HEADER_SIZE or data[list_offset : list_offset + 4] != LIST_MAGIC:
        raise ValueError("Missing or invalid chunk list offset")
    if list_offset + 8 > len(data):
        raise ValueError("Truncated chunk list header")
    count = struct.unpack_from("<i", data, list_offset + 4)[0]
    if count < 0 or count > 128 or list_offset + 8 + count * 20 > len(data):
        raise ValueError(f"Invalid chunk count: {count}")

    chunks: dict[str, bytes] = {}
    ranges: list[tuple[int, int]] = []
    for i in range(count):
        base = list_offset + 8 + i * 20
        cid = data[base : base + 4].decode("ascii", errors="strict")
        if cid in chunks:
            raise ValueError(f"Duplicate chunk ID '{cid}'")
        offset = struct.unpack_from("<q", data, base + 4)[0]
        size = struct.unpack_from("<q", data, base + 12)[0]
        if offset < HEADER_SIZE or size < 0 or offset + size > list_offset:
            raise ValueError(f"Chunk '{cid}' bounds exceed data area")
        end = offset + size
        for prev_s, prev_e in ranges:
            if size > 0 and prev_e > prev_s and offset < prev_e and prev_s < end:
                raise ValueError(f"Chunk '{cid}' overlaps another chunk")
        ranges.append((offset, end))
        chunks[cid] = data[offset:end]

    return {"version": version, "class_id": class_id, "chunks": chunks}


def write_vstpreset(class_id: str, chunks: list[tuple[str, bytes]], *, version: int = 1) -> bytes:
    """Serialize a Steinberg .vstpreset binary container."""
    clean_cid = class_id.strip().replace("-", "")
    if len(clean_cid) != 32 or not all(c in "0123456789abcdefABCDEF" for c in clean_cid):
        raise ValueError("class_id must be 32 hexadecimal characters")

    body = bytearray()
    entries: list[tuple[bytes, int, int]] = []
    offset = HEADER_SIZE
    for raw_id, payload in chunks:
        if len(raw_id) != 4:
            raise ValueError(f"Chunk ID must be 4 ASCII chars, got '{raw_id}'")
        cid_bytes = raw_id.encode("ascii")
        entries.append((cid_bytes, offset, len(payload)))
        body.extend(payload)
        offset += len(payload)

    list_offset = offset
    out = bytearray()
    out.extend(VST3_MAGIC)
    out.extend(struct.pack("<i", version))
    out.extend(clean_cid.encode("ascii"))
    out.extend(struct.pack("<q", list_offset))
    out.extend(body)
    out.extend(LIST_MAGIC)
    out.extend(struct.pack("<i", len(entries)))
    for cid_bytes, ch_off, ch_sz in entries:
        out.extend(cid_bytes)
        out.extend(struct.pack("<qq", ch_off, ch_sz))
    return bytes(out)


def build_vstpreset_info_xml(name: str, vendor: str = "", category: str = "Instrument|Synth") -> bytes:
    esc = lambda s: s.replace("&", "&amp;").replace("<", "&lt;").replace('"', "&quot;")  # noqa: E731
    xml = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<MetaInfo>'
        f'<Attribute id="MediaType" value="VstPreset" type="string" flags="writeProtected"/>'
        f'<Attribute id="PlugInCategory" value="{esc(category)}" type="string" flags="writeProtected"/>'
        f'<Attribute id="PlugInName" value="{esc(name)}" type="string" flags="writeProtected"/>'
        f'<Attribute id="PlugInVendor" value="{esc(vendor)}" type="string" flags="writeProtected"/>'
        '</MetaInfo>'
    )
    return xml.encode("utf-8")


def read_vital_preset(path: Path) -> dict[str, Any]:
    """Read a .vital JSON preset cleanly."""
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or "settings" not in data:
        raise ValueError("Not a valid Vital preset (missing 'settings' object)")
    return data


def edit_vital_preset(source_path: Path, output_path: Path, updates: dict[str, Any], *, preset_name: str | None = None) -> dict[str, Any]:
    """Edit Vital settings safely without overwriting unknown keys."""
    data = read_vital_preset(source_path)
    settings = data["settings"]
    changed: dict[str, Any] = {}
    for k, v in updates.items():
        if k not in settings:
            raise ValueError(f"Unknown Vital setting '{k}'")
        settings[k] = v
        changed[k] = v
    if preset_name:
        data["preset_name"] = preset_name
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(data), encoding="utf-8")
    return {"output": str(output_path), "changed": changed, "preset_name": data.get("preset_name", "")}


def inspect_preset_file(path: Path) -> dict[str, Any]:
    """Inspect .vstpreset, .vital, .ffp (read-only header), or XML-based presets."""
    raw = path.read_bytes()
    ext = path.suffix.lower()
    if ext == ".vstpreset" or raw[:4] == VST3_MAGIC:
        parsed = read_vstpreset(raw)
        return {
            "format": "vstpreset",
            "version": parsed["version"],
            "class_id": parsed["class_id"],
            "chunks": {k: len(v) for k, v in parsed["chunks"].items()},
        }
    if ext == ".vital":
        data = read_vital_preset(path)
        return {
            "format": "vital",
            "preset_name": data.get("preset_name", ""),
            "synth_version": data.get("synth_version", ""),
            "setting_count": len(data["settings"]),
        }
    if ext == ".ffp":
        sig = raw[:4].decode("latin-1", errors="replace")
        return {
            "format": "fabfilter_ffp",
            "signature": sig,
            "size_bytes": len(raw),
            "mode": "read_only_header",
            "note": "Use .adg VST3 rack exposure for live FabFilter parameter control; binary .ffp edits stay read-only unless plugin version is verified.",
        }
    return {"format": ext.lstrip(".") or "unknown", "size_bytes": len(raw), "mode": "read_only"}
