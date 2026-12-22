"""Offline Ableton Live (.als / .adg / .adv) gzipped XML inspector, differ, and linter."""

from __future__ import annotations

import gzip
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any


def read_live_xml(path: Path) -> ET.Element:
    raw = path.read_bytes()
    data = gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw
    return ET.fromstring(data)


def summarize_als(path: Path) -> dict[str, Any]:
    """Extract tempo, tracks, devices, plugins, samples, and scenes without opening Ableton."""
    root = read_live_xml(path)
    tempo_el = root.find(".//MasterTrack//Tempo/Manual")
    if tempo_el is None:
        tempo_el = root.find(".//MainTrack//Tempo/Manual")
    tempo = float(tempo_el.attrib.get("Value", "120.0")) if tempo_el is not None else 120.0

    tracks: list[dict[str, Any]] = []
    track_tags = ("MidiTrack", "AudioTrack", "ReturnTrack", "GroupTrack")
    for el in root.findall(".//Tracks/*"):
        if el.tag not in track_tags:
            continue
        name_el = el.find("./Name/EffectiveName")
        if name_el is None:
            name_el = el.find("./Name/UserName")
        name = name_el.attrib.get("Value", el.tag) if name_el is not None else el.tag
        devices = []
        for dev in el.findall(".//DeviceChain/DeviceChain/Devices/*"):
            plugin_name = dev.find(".//PluginName")
            if plugin_name is not None and plugin_name.attrib.get("Value"):
                devices.append(plugin_name.attrib["Value"])
            else:
                devices.append(dev.tag)
        tracks.append({"type": el.tag, "name": name, "devices": devices})

    samples = sorted({
        f.attrib["Value"]
        for f in root.findall(".//SampleRef/FileRef/Path")
        if f.attrib.get("Value")
    })
    missing_samples = [s for s in samples if not Path(s).exists()]
    scenes = len(root.findall(".//Scenes/Scene"))

    return {
        "file": str(path),
        "tempo": tempo,
        "track_count": len(tracks),
        "scene_count": scenes,
        "tracks": tracks,
        "sample_count": len(samples),
        "missing_samples": missing_samples,
    }


def diff_als(path_a: Path, path_b: Path) -> dict[str, Any]:
    """Compare two saved .als snapshots by tempo, track names, and device chains."""
    a = summarize_als(path_a)
    b = summarize_als(path_b)
    names_a = [t["name"] for t in a["tracks"]]
    names_b = [t["name"] for t in b["tracks"]]
    return {
        "tempo_before": a["tempo"],
        "tempo_after": b["tempo"],
        "tempo_delta": round(b["tempo"] - a["tempo"], 2),
        "tracks_added": [n for n in names_b if n not in names_a],
        "tracks_removed": [n for n in names_a if n not in names_b],
        "track_count_delta": b["track_count"] - a["track_count"],
        "missing_samples_added": [s for s in b["missing_samples"] if s not in a["missing_samples"]],
    }


def lint_als(path: Path) -> dict[str, Any]:
    """Check common saved-set issues: missing samples, default unnamed tracks, empty device chains."""
    info = summarize_als(path)
    issues: list[dict[str, str]] = []
    for s in info["missing_samples"]:
        issues.append({"code": "MISSING_SAMPLE", "detail": f"Referenced sample not found: {s}"})
    for t in info["tracks"]:
        if t["name"].startswith(("Audio ", "MIDI ")) and t["name"][-1].isdigit():
            issues.append({"code": "UNNAMED_TRACK", "detail": f"Track '{t['name']}' still uses a default name."})
        if t["type"] in ("MidiTrack", "AudioTrack") and not t["devices"]:
            issues.append({"code": "EMPTY_DEVICE_CHAIN", "detail": f"Track '{t['name']}' has no loaded devices."})
    return {"file": str(path), "issue_count": len(issues), "issues": issues}
