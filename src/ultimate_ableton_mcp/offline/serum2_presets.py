"""Xfer Serum 2 (.SerumPreset) parser, metadata matcher, and Live 12 dual-state converter."""

from __future__ import annotations

import json
import re
import struct
from pathlib import Path
from typing import Any

XFER_MAGIC = b"XferJson\x00"
MAX_HEADER_BYTES = 16 * 1024 * 1024
MAX_PRESET_BYTES = 64 * 1024 * 1024

_NOISE_TOKENS = frozenset({
    "ds", "sg", "preset", "serumpreset", "wav", "synth", "bass", "chords",
    "chord", "lead", "pad", "pluck", "loops", "loop", "min", "maj", "bmin",
    "emin", "fmin", "amin", "cmin", "dmin", "gmin", "abmin", "bbmin", "ebmin",
})


def parse_serum2_header(path: Path) -> dict[str, Any]:
    """Read XferJson header metadata safely with stdlib only (no zstd/cbor required)."""
    if not path.is_file():
        raise FileNotFoundError(f"Serum 2 preset not found: {path}")
    size = path.stat().st_size
    if size > MAX_PRESET_BYTES:
        raise ValueError(f"Preset exceeds {MAX_PRESET_BYTES} bytes cap: {size}")
    with path.open("rb") as fh:
        prefix = fh.read(17)
        if len(prefix) < 17 or prefix[:9] != XFER_MAGIC:
            raise ValueError(f"Invalid .SerumPreset magic header in {path.name}")
        hdr_len = struct.unpack("<Q", prefix[9:17])[0]
        if hdr_len == 0 or hdr_len > MAX_HEADER_BYTES:
            raise ValueError(f"Invalid XferJson header length: {hdr_len}")
        hdr_raw = fh.read(hdr_len)
        if len(hdr_raw) != hdr_len:
            raise ValueError("Truncated XferJson header")
    data = json.loads(hdr_raw.decode("utf-8", errors="replace"))
    if not isinstance(data, dict):
        raise ValueError("Expected JSON object in XferJson header")
    return data


def _loader_available() -> bool:
    try:
        import serum2_preset_loader  # noqa: F401
        return True
    except ImportError:
        return False


def inspect_serum2_preset(path: Path) -> dict[str, Any]:
    """Inspect .SerumPreset metadata, tags, version, and codec readiness."""
    hdr = parse_serum2_header(path)
    return {
        "format": "serumpreset",
        "path": str(path),
        "name": str(hdr.get("presetName") or path.stem),
        "author": str(hdr.get("presetAuthor") or ""),
        "description": str(hdr.get("presetDescription") or ""),
        "product": str(hdr.get("product") or "Serum2"),
        "product_version": str(hdr.get("productVersion") or ""),
        "tags": list(hdr.get("tags") or []),
        "hash": str(hdr.get("hash") or ""),
        "version": hdr.get("version"),
        "state_converter_available": _loader_available(),
    }


def build_live12_serum2_states(
    preset_path: Path,
    *,
    include_preset_path: bool = False,
    keep_mpe: bool = False,
) -> dict[str, Any]:
    """Convert .SerumPreset into Ableton Live 12 VST3 <ProcessorState> + <ControllerState> bytes.

    Uses MIT-licensed serum2-preset-loader. Fails closed when unavailable or invalid so callers
    never silently inject raw .SerumPreset bytes (which causes Serum 2 to fall back to Init).
    Omits selectedPresetPath by default so exported .adg racks never leak home directory paths.
    """
    if not preset_path.is_file():
        raise FileNotFoundError(f"Serum 2 preset not found: {preset_path}")
    try:
        import serum2_preset_loader as spl
    except ImportError as exc:
        raise RuntimeError(
            "serum2-preset-loader is not installed. Run 'uv pip install serum2-preset-loader' "
            "or load the preset manually in Serum 2's GUI."
        ) from exc

    hdr, tree = spl.decode_preset_file(preset_path)
    proc_bytes = spl.build_processor_state(tree, keep_mpe=keep_mpe)
    ctrl_bytes = spl.build_controller_state(
        tree,
        preset_path=str(preset_path.resolve()) if include_preset_path else None,
        header=hdr,
    )
    return {
        "preset_name": str(hdr.get("presetName") or preset_path.stem),
        "author": str(hdr.get("presetAuthor") or ""),
        "product_version": str(hdr.get("productVersion") or ""),
        "processor_state": proc_bytes,
        "controller_state": ctrl_bytes,
        "processor_bytes": len(proc_bytes),
        "controller_bytes": len(ctrl_bytes),
    }


def build_serum2_rack_with_preset(
    preset_path: Path,
    output_adg_path: Path,
    vst3_cid_hex: str,
    parameter_ids: list[int],
    *,
    macro_names: list[str] | None = None,
    macro_map: dict[int, int] | None = None,
    rack_name: str | None = None,
    include_preset_path: bool = False,
) -> dict[str, Any]:
    """Write a Live 12 .adg Instrument Rack with a real Serum 2 preset embedded in both VST3 blobs."""
    from .plugin_racks import write_plugin_rack_adg

    states = build_live12_serum2_states(preset_path, include_preset_path=include_preset_path)
    effective_name = rack_name or f"Serum2_{states['preset_name']}"
    out = write_plugin_rack_adg(
        output_adg_path,
        "Serum 2",
        vst3_cid_hex,
        parameter_ids,
        rack_type="instrument",
        macro_names=macro_names,
        macro_map=macro_map,
        processor_state=states["processor_state"],
        controller_state=states["controller_state"],
        rack_name=effective_name,
    )
    return {
        "path": str(out),
        "preset_name": states["preset_name"],
        "author": states["author"],
        "product_version": states["product_version"],
        "processor_bytes": states["processor_bytes"],
        "controller_bytes": states["controller_bytes"],
    }


def _semantic_tokens(stem: str) -> set[str]:
    raw = [t for t in re.split(r"[^a-z0-9]+", stem.lower()) if t and not t.isdigit()]
    return {t for t in raw if t not in _NOISE_TOKENS and len(t) >= 3}


def match_presets_to_samples(
    preset_paths: list[Path],
    sample_paths: list[Path],
    *,
    min_shared_tokens: int = 1,
) -> list[dict[str, Any]]:
    """Pair .SerumPreset files with matching pack audio renders (e.g. dancehall, vibrations_angry)."""
    sample_index = [(sp, _semantic_tokens(sp.stem)) for sp in sample_paths]
    results: list[dict[str, Any]] = []
    for pp in preset_paths:
        ptoks = _semantic_tokens(pp.stem)
        if not ptoks:
            continue
        scored: list[tuple[int, float, Path]] = []
        for sp, stoks in sample_index:
            shared = ptoks & stoks
            if len(shared) >= min_shared_tokens:
                jaccard = len(shared) / max(1, len(ptoks | stoks))
                scored.append((len(shared), jaccard, sp))
        scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
        if scored:
            results.append({
                "preset": str(pp),
                "preset_name": pp.stem,
                "tokens": sorted(ptoks),
                "matches": [
                    {"sample": str(sp), "name": sp.name, "shared_tokens": cnt, "score": round(jac, 3)}
                    for cnt, jac, sp in scored[:6]
                ],
            })
    return results


def serum2_load_checklist(
    preset_paths: list[Path],
    *,
    track_role_map: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    """Produce a concise fallback load checklist when headless state injection is unavailable."""
    out: list[dict[str, Any]] = []
    for pp in preset_paths:
        name = pp.stem
        role = (track_role_map or {}).get(name, "synth")
        try:
            meta = inspect_serum2_preset(pp)
            desc = meta.get("description", "")
            author = meta.get("author", "")
            tags = meta.get("tags", [])
        except (OSError, ValueError):
            desc, author, tags = "", "", []
        out.append({
            "preset_name": name,
            "path": str(pp),
            "role": role,
            "author": author,
            "description": desc,
            "tags": tags,
            "ui_steps": f"Open Serum 2 on '{role}' track -> Menu -> {author or 'User'} -> {desc or pp.parent.name} -> {name}",
        })
    return out
