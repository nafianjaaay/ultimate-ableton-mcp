"""Read-only property-graph view over a Live Set overview snapshot (Cypher-style MATCH)."""

from __future__ import annotations

import re
from typing import Any


def build_set_graph(overview: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Convert get_session_overview JSON into nodes and directed relationship edges."""
    nodes: list[dict[str, Any]] = [{"id": "song", "label": "Song", "tempo": overview.get("tempo"), "scale": overview.get("scale_name")}]
    edges: list[dict[str, Any]] = []

    for t in overview.get("tracks", []):
        tid = str(t["track_id"])
        nodes.append({
            "id": tid,
            "label": "MidiTrack" if t.get("type") == "midi" else "AudioTrack",
            "name": t.get("name"),
            "volume_db": t.get("volume_db"),
            "mute": t.get("mute"),
            "solo": t.get("solo"),
        })
        edges.append({"src": "song", "rel": "HAS_TRACK", "dst": tid})
        for d in t.get("devices", []):
            did = str(d["device_id"])
            nodes.append({"id": did, "label": "Device", "name": d.get("name"), "class_name": d.get("class_name")})
            edges.append({"src": tid, "rel": "HAS_DEVICE", "dst": did})
        for c in t.get("clips", []):
            cid = str(c["clip_id"])
            nodes.append({"id": cid, "label": "Clip", "name": c.get("name"), "length": c.get("length"), "scene_index": c.get("scene_index")})
            edges.append({"src": tid, "rel": "HAS_CLIP", "dst": cid})

    return nodes, edges


def query_graph(overview: dict[str, Any], cypher: str) -> list[dict[str, Any]]:
    """Evaluate simple read-only MATCH patterns like:
    MATCH (:MidiTrack)-[:HAS_DEVICE]->(d:Device)
    MATCH (:Track {name:"Bass"})-[:HAS_CLIP]->(c:Clip)
    """
    nodes, edges = build_set_graph(overview)
    by_id = {n["id"]: n for n in nodes}

    m = re.match(
        r'^\s*MATCH\s+\((?P<v1>\w*):(?P<l1>\w+)(?:\s*\{name:\s*"(?P<n1>[^"]+)"\})?\)'
        r'(?:\s*-\[:(?P<rel>\w+)\]->\s*\((?P<v2>\w*):(?P<l2>\w+)(?:\s*\{name:\s*"(?P<n2>[^"]+)"\})?\))?\s*$',
        cypher.strip(),
        re.I,
    )
    if not m:
        raise ValueError("Supported syntax: MATCH (:Label [{name:\"X\"}])-[:REL]->(:Label2) or MATCH (:Label)")

    l1, n1 = m.group("l1").lower(), m.group("n1")
    rel, l2, n2 = m.group("rel"), m.group("l2"), m.group("n2")

    def _matches(node: dict[str, Any], want_label: str, want_name: str | None) -> bool:
        lbl = node["label"].lower()
        ok_lbl = (lbl == want_label) or (want_label == "track" and lbl in ("miditrack", "audiotrack"))
        ok_name = want_name is None or str(node.get("name", "")).lower() == want_name.lower()
        return ok_lbl and ok_name

    if not rel:
        return [n for n in nodes if _matches(n, l1, n1)]

    rel_up = rel.upper()
    l2_low = l2.lower()
    results: list[dict[str, Any]] = []
    for e in edges:
        if e["rel"] != rel_up:
            continue
        src, dst = by_id[e["src"]], by_id[e["dst"]]
        if _matches(src, l1, n1) and _matches(dst, l2_low, n2):
            results.append({"source": src.get("name", src["id"]), "rel": rel_up, "target": dst})
    return results
