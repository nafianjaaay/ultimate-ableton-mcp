"""Bridge, protocol v2, optimistic concurrency, idempotency, and selective undo tests."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

RS_PARENT = str(Path(__file__).resolve().parents[1] / "remote_script")
if RS_PARENT not in sys.path:
    sys.path.insert(0, RS_PARENT)

from UltimateAbletonMCP.handlers import LiveCommandDispatcher
from UltimateAbletonMCP.protocol import db_to_volume, volume_to_db
from UltimateAbletonMCP.server import UltimateAbletonServer

from ultimate_ableton_mcp.bridge import AbletonBridgeClient, BridgeError
from ultimate_ableton_mcp.config import Settings
from ultimate_ableton_mcp.simulator import FakeApplication, FakeSong


@pytest.fixture()
def live_bridge():
    song = FakeSong()
    dispatcher = LiveCommandDispatcher(song, application=FakeApplication())
    server = UltimateAbletonServer(dispatcher, host="127.0.0.1", port=0)
    port = server.start()
    client = AbletonBridgeClient(Settings(host="127.0.0.1", port=port))
    info = client.connect()
    assert info["protocol_version"] == 2
    try:
        yield client, song
    finally:
        client.close()
        server.stop()


def test_refuses_non_loopback_bind():
    dispatcher = LiveCommandDispatcher(FakeSong(), application=FakeApplication())
    with pytest.raises(ValueError, match="loopback"):
        UltimateAbletonServer(dispatcher, host="0.0.0.0", port=0)


def test_auth_token_enforced():
    dispatcher = LiveCommandDispatcher(FakeSong(), application=FakeApplication())
    server = UltimateAbletonServer(dispatcher, host="127.0.0.1", port=0, auth_token="secret-123")
    port = server.start()
    try:
        bad = AbletonBridgeClient(Settings(host="127.0.0.1", port=port, auth_token="wrong"))
        with pytest.raises(BridgeError) as exc:
            bad.connect()
        assert exc.value.code == "UNAUTHORIZED"
        bad.close()

        good = AbletonBridgeClient(Settings(host="127.0.0.1", port=port, auth_token="secret-123"))
        assert good.connect()["protocol_version"] == 2
        good.close()
    finally:
        server.stop()


def test_volume_db_conversion():
    assert abs(volume_to_db(0.85) - 0.0) < 0.05
    assert abs(db_to_volume(0.0) - 0.85) < 1e-4
    assert volume_to_db(1.0) == 6.0
    assert db_to_volume(-80.0) == 0.0


def test_project_rev_guard_and_undo_excluded(live_bridge):
    client, _song = live_bridge
    ov = client.call("get_session_overview")
    rev = ov["project_rev"]

    with pytest.raises(BridgeError) as exc:
        client.call("create_track", {"kind": "midi", "name": "Pad", "expected_project_rev": "stale0000000"})
    assert exc.value.code == "PROJECT_STATE_CONFLICT"

    created = client.call("create_track", {"kind": "midi", "name": "Pad", "expected_project_rev": rev})
    assert created["name"] == "Pad"
    assert "track_name" in created["undo_excluded"]
    assert created["project_rev"] != rev


def test_clip_concurrency_delta_idempotency_and_selective_rollback(live_bridge):
    client, _song = live_bridge
    ov = client.call("get_session_overview")
    track_id = ov["tracks"][0]["track_id"]

    clip = client.call("create_clip", {"track_id": track_id, "scene_index": 0, "length": 4.0, "name": "Beat"})
    cid = clip["clip_id"]
    rev0 = clip["rev"]

    # First add with operation_id.
    res1 = client.call(
        "add_notes_to_clip",
        {
            "clip_id": cid,
            "expected_rev": rev0,
            "operation_id": "op-1",
            "notes": [{"pitch": 36, "start_time": 0.0, "duration": 0.25, "velocity": 110}],
        },
    )
    rev1 = res1["rev"]
    hist1 = res1["history_id"]

    # Exact retry replays outcome without double-adding notes.
    replay = client.call(
        "add_notes_to_clip",
        {
            "clip_id": cid,
            "expected_rev": rev0,
            "operation_id": "op-1",
            "notes": [{"pitch": 36, "start_time": 0.0, "duration": 0.25, "velocity": 110}],
        },
    )
    assert replay["replayed"] is True

    # Stale revision fails closed.
    with pytest.raises(BridgeError) as exc:
        client.call(
            "add_notes_to_clip",
            {"clip_id": cid, "expected_rev": rev0, "notes": [{"pitch": 38, "start_time": 1.0, "duration": 0.25, "velocity": 90}]},
        )
    assert exc.value.code == "MIDI_STATE_CONFLICT"

    # Reusing operation_id with different args fails.
    with pytest.raises(BridgeError) as exc2:
        client.call(
            "add_notes_to_clip",
            {"clip_id": cid, "expected_rev": rev1, "operation_id": "op-1", "notes": [{"pitch": 42, "start_time": 0.5, "duration": 0.2, "velocity": 80}]},
        )
    assert exc2.value.code == "MIDI_OPERATION_ID_REUSED"

    # Second unrelated edit.
    res2 = client.call(
        "add_notes_to_clip",
        {"clip_id": cid, "expected_rev": rev1, "notes": [{"pitch": 42, "start_time": 0.5, "duration": 0.2, "velocity": 80}]},
    )
    rev2 = res2["rev"]

    # Delta read returns only the hi-hat added after rev1.
    delta = client.call("get_clip_notes", {"clip_id": cid, "since_rev": rev1})
    assert delta["mode"] == "delta"
    assert len(delta["added"]) == 1
    assert delta["added"][0]["p"] == 42

    # Selective rollback removes the kick from op-1 while keeping the hi-hat.
    client.call("rollback_by_history_id", {"clip_id": cid, "history_id": hist1, "expected_rev": rev2})
    after = client.call("get_clip_notes", {"clip_id": cid})
    assert [n["p"] for n in after["notes"]] == [42]


def test_set_memory_brief_and_readonly_lom(live_bridge):
    client, _song = live_bridge
    client.call("manage_memory" if False else "memory", {"action": "set_brief", "brief": {"genre": "house", "protected_tracks": ["Drums"]}})
    client.call("memory", {"action": "add", "key": "kick", "text": "Keep kick at -6 dB"})
    ov = client.call("get_session_overview")
    assert ov["brief"]["genre"] == "house"
    assert ov["memory"][0]["text"] == "Keep kick at -6 dB"

    assert client.call("lom_get", {"path": "song.tempo"})["value"] == 120.0
    with pytest.raises(BridgeError):
        client.call("lom_get", {"path": "song._data"})
    with pytest.raises(BridgeError):
        client.call("lom_get", {"path": "os.system"})
