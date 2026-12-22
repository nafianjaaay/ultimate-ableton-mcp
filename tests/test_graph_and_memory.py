"""Tests for Live Set Cypher graph queries and persistent taste/audition ledger."""

from __future__ import annotations

from pathlib import Path

from ultimate_ableton_mcp.graph import query_graph
from ultimate_ableton_mcp.memory import TasteStore


def test_cypher_graph_queries():
    overview = {
        "tempo": 124.0,
        "scale_name": "Minor",
        "tracks": [
            {
                "track_id": "t1",
                "name": "Bass",
                "type": "midi",
                "devices": [{"device_id": "d1", "name": "Operator", "class_name": "Operator"}],
                "clips": [{"clip_id": "c1", "name": "Sub Loop", "length": 4.0, "scene_index": 0}],
            },
            {
                "track_id": "t2",
                "name": "Drums",
                "type": "midi",
                "devices": [{"device_id": "d2", "name": "Drum Rack", "class_name": "DrumGroupDevice"}],
                "clips": [],
            },
        ],
    }
    devs = query_graph(overview, 'MATCH (:MidiTrack)-[:HAS_DEVICE]->(d:Device)')
    assert len(devs) == 2

    bass_clips = query_graph(overview, 'MATCH (:Track {name:"Bass"})-[:HAS_CLIP]->(c:Clip)')
    assert len(bass_clips) == 1
    assert bass_clips[0]["target"]["name"] == "Sub Loop"


def test_taste_store_memory_and_audition(tmp_path: Path):
    store = TasteStore(tmp_path / "memory.json", tmp_path / "taste.json")
    store.add_note("Prefer warm analog saturation", key="sat")
    store.add_note("Prefer subtle tape saturation", key="sat")
    notes = store.list_notes()
    assert len(notes) == 1
    assert "tape" in notes[0]["text"]

    store.record_audition_choice("bass_eq", winner="Take B", losers=["Take A", "Take X"], notes="Cleaner low end")
    ledger = store.get_taste_ledger()
    assert len(ledger) == 1
    assert ledger[0]["evidence"] == "[TASTE]"
    assert ledger[0]["winner"] == "Take B"
