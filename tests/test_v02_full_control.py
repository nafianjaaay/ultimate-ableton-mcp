"""Comprehensive tests for v0.2.0 full control: browser, racks, routing, chains, VST3, presets, UI bridge."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

RS_PARENT = str(Path(__file__).resolve().parents[1] / "remote_script")
if RS_PARENT not in sys.path:
    sys.path.insert(0, RS_PARENT)

from UltimateAbletonMCP.handlers import LiveCommandDispatcher  # noqa: E402
from UltimateAbletonMCP.server import UltimateAbletonServer  # noqa: E402

from ultimate_ableton_mcp.bridge import AbletonBridgeClient, send_ableton_hotkey  # noqa: E402
from ultimate_ableton_mcp.config import Settings  # noqa: E402
from ultimate_ableton_mcp.music import (  # noqa: E402
    DEVICE_CHAINS,
    build_automation_sweep,
    build_section_plan,
    build_snare_roll,
    cut_gap,
    unroll_notes,
)
from ultimate_ableton_mcp.offline import (  # noqa: E402
    build_vstpreset_info_xml,
    edit_vital_preset,
    inspect_preset_file,
    load_shipped_plugin_map,
    read_vstpreset,
    scan_installed_vst3s,
    write_vstpreset,
)
from ultimate_ableton_mcp.simulator import FakeApplication, FakeBrowser, FakeSong  # noqa: E402


@pytest.fixture()
def full_env():
    song = FakeSong()
    browser = FakeBrowser(song)
    app = FakeApplication(browser=browser)
    srv = UltimateAbletonServer(LiveCommandDispatcher(song, application=app, browser=browser), host="127.0.0.1", port=0)
    port = srv.start()
    client = AbletonBridgeClient(Settings(host="127.0.0.1", port=port))
    client.connect()
    try:
        yield client, song
    finally:
        client.close()
        srv.stop()


def test_browser_search_load_move_delete_and_display_units(full_env):
    client, _song = full_env
    found = client.call("browser_search", {"query": "serum"})
    assert found["count"] >= 1
    assert found["items"][0]["name"] == "Serum 2"

    ov = client.call("get_session_overview")
    bass_id = ov["tracks"][1]["track_id"]

    loaded = client.call("browser_load", {"track_id": bass_id, "name": "EQ Eight"})
    assert loaded["loaded"] == "EQ Eight"

    set_res = client.call(
        "set_device_parameter_by_display",
        {
            "track_id": bass_id,
            "device_index": 1,
            "values": {"1 Filter Type A": "High Pass 48dB", "1 Frequency A": "120 Hz", "2 Gain A": "-3 dB"},
        },
    )
    assert set_res["applied"]["1 Filter Type A"]["display"] == "High Pass 48dB"
    assert "120" in set_res["applied"]["1 Frequency A"]["display"] or "119" in set_res["applied"]["1 Frequency A"]["display"]

    moved = client.call("move_device", {"track_id": bass_id, "from_index": 1, "to_index": 0})
    assert moved["to_index"] == 0

    toggled = client.call("set_device_enabled", {"track_id": bass_id, "device_index": 0, "enabled": False})
    assert toggled["enabled"] is False

    deleted = client.call("delete_device", {"track_id": bass_id, "device_index": 0})
    assert deleted["deleted"] == "EQ Eight"


def test_apply_master_chain_and_sidechain_routing(full_env):
    client, _song = full_env
    ov = client.call("get_session_overview")
    bass_id = ov["tracks"][1]["track_id"]

    steps = [{"name": n, "params": p} for n, p in DEVICE_CHAINS["master"]["devices"]]
    applied = client.call("apply_device_chain", {"track_id": "master", "devices": steps})
    assert len(applied["chain"]) == 4
    assert all(item["loaded"] for item in applied["chain"])

    client.call("browser_load", {"track_id": bass_id, "name": "Compressor"})
    sc = client.call("set_sidechain_source", {"track_id": bass_id, "device_index": 1, "source_track_name": "Drums"})
    assert sc["sidechain_source"] == "Drums"

    routing = client.call("set_track_routing", {"track_id": bass_id, "output_type": "Sends Only"})
    assert routing["changed"]["output_routing_type"] == "Sends Only"


def test_racks_drum_pads_macros_and_scenes(full_env):
    client, _song = full_env
    ov = client.call("get_session_overview")
    drums_id = ov["tracks"][0]["track_id"]

    chains = client.call("get_rack_chains", {"track_id": drums_id, "device_index": 0})
    assert chains["chain_count"] == 1
    muted = client.call("set_chain_mixer", {"track_id": drums_id, "device_index": 0, "chain_index": 0, "mute": True})
    assert muted["mute"] is True

    pads = client.call("get_drum_pads", {"track_id": drums_id, "device_index": 0})
    assert len(pads["pads"]) == 2
    pm = client.call("set_drum_pad_mixer", {"track_id": drums_id, "device_index": 0, "note": 36, "solo": True})
    assert pm["solo"] is True

    mac = client.call("set_rack_macro", {"track_id": drums_id, "device_index": 0, "macro_index": 0, "value": 96.0})
    assert mac["value"] == 96.0

    sc = client.call("manage_scene", {"action": "create", "name": "Drop"})
    assert sc["name"] == "Drop"


def test_build_arrangement_and_transitions(full_env):
    client, _song = full_env
    ov = client.call("get_session_overview")
    drums_id = ov["tracks"][0]["track_id"]
    bass_id = ov["tracks"][1]["track_id"]
    client.call("create_clip", {"track_id": drums_id, "scene_index": 0, "length": 4.0, "name": "Beat"})
    client.call("create_clip", {"track_id": bass_id, "scene_index": 0, "length": 4.0, "name": "Bass"})

    plan = build_section_plan([
        {"name": "Intro", "bars": 4, "scene_index": 0, "muted_tracks": ["Bass"]},
        {"name": "Drop", "bars": 8, "scene_index": 0},
    ])
    res = client.call("build_arrangement", {"sections": plan["sections"]})
    assert res["sections_placed"][0]["clips_placed"] == 1
    assert res["sections_placed"][1]["clips_placed"] == 2

    arr_clips = client.call("list_arrangement_clips", {"track_id": drums_id})
    assert len(arr_clips["clips"]) == 2

    removed = client.call("delete_arrangement_clips", {"track_id": drums_id, "start_time": 0.0, "end_time": 8.0})
    assert removed["deleted_count"] == 1

    # Pure transitions
    roll = build_snare_roll(12.0, beats=4.0)
    assert len(roll) >= 8 and roll[-1]["velocity"] > roll[0]["velocity"]
    sweep = build_automation_sweep(0.0, 8.0, 0.1, 0.9, steps=8, curve="exp")
    assert len(sweep) == 8 and all(p["duration"] > 0 for p in sweep)
    gap = cut_gap([{"pitch": 60, "start_time": 0.0, "duration": 2.0}, {"pitch": 62, "start_time": 1.5, "duration": 0.5}], 1.0, 2.0)
    assert len(gap) == 1 and gap[0]["duration"] == 1.0
    unrolled = unroll_notes([{"pitch": 36, "start_time": 0.0, "duration": 0.5}], {"start_time": 0.0, "end_time": 8.0, "start_marker": 0.0, "looping": True, "loop_start": 0.0, "loop_end": 4.0}, 0.0, 8.0)
    assert [n["start_time"] for n in unrolled] == [0.0, 4.0]


def test_vstpreset_roundtrip_and_vital_edit(tmp_path: Path):
    cid = "56534558667350736572756D20320000"
    info = build_vstpreset_info_xml("Serum 2", vendor="Xfer Records")
    blob = write_vstpreset(cid, [("Comp", b"\x01\x02\x03\x04"), ("Info", info)])
    parsed = read_vstpreset(blob)
    assert parsed["class_id"] == cid
    assert parsed["chunks"]["Comp"] == b"\x01\x02\x03\x04"

    pfile = tmp_path / "test.vstpreset"
    pfile.write_bytes(blob)
    assert inspect_preset_file(pfile)["format"] == "vstpreset"

    vsrc = tmp_path / "init.vital"
    vdst = tmp_path / "edited.vital"
    vsrc.write_text(json.dumps({"preset_name": "Init", "synth_version": "1.0.7", "settings": {"filter_1_cutoff": 60.0, "unknown_keep": 1}}), encoding="utf-8")
    res = edit_vital_preset(vsrc, vdst, {"filter_1_cutoff": 82.5}, preset_name="Warm Lead")
    assert res["preset_name"] == "Warm Lead"
    out_json = json.loads(vdst.read_text(encoding="utf-8"))
    assert out_json["settings"]["filter_1_cutoff"] == 82.5
    assert out_json["settings"]["unknown_keep"] == 1

    ffp = tmp_path / "lead.ffp"
    ffp.write_bytes(b"FFBS" + b"\x00" * 32)
    assert inspect_preset_file(ffp)["mode"] == "read_only_header"


def test_shipped_serum2_map_and_vst3_scanner(tmp_path: Path):
    smap = load_shipped_plugin_map("Serum 2")
    assert smap is not None
    assert smap["count"] == 541
    assert "global" in smap["groups"]

    # Synthetic multi-class bundle with trailing commas and nested binary.
    bundle = tmp_path / "Synth.vst3"
    (bundle / "Contents" / "x86_64-win").mkdir(parents=True)
    (bundle / "Contents" / "x86_64-win" / "Synth.vst3").write_bytes(b"")
    (bundle / "Contents" / "moduleinfo.json").write_text(
        '{"Name":"Synth","Version":"1.2.3","Factory Info":{"Vendor":"Acme Audio",},'
        '"Classes":['
        '{"CID":"56534558667350736572756D20320000","Category":"Audio Module Class","Name":"Synth","Sub Categories":["Instrument","Synth",],},'
        '{"CID":"56534558667351736572756D20322066","Category":"Audio Module Class","Name":"Synth FX","Sub Categories":["Fx",],},'
        '],}',
        encoding="utf-8",
    )
    scanned = scan_installed_vst3s(roots=[tmp_path])
    assert [p["name"] for p in scanned] == ["Synth", "Synth FX"]
    assert all(p["vendor"] == "Acme Audio" and p["has_moduleinfo"] for p in scanned)
    assert scanned[0]["subcategories"] == ["Instrument", "Synth"]


def test_windows_ui_bridge_fails_closed(monkeypatch):
    monkeypatch.delenv("ULTIMATE_ABLETON_ENABLE_UI_BRIDGE", raising=False)
    with pytest.raises(PermissionError, match="disabled by default"):
        send_ableton_hotkey("save_set")

    monkeypatch.setenv("ULTIMATE_ABLETON_ENABLE_UI_BRIDGE", "1")
    dry = send_ableton_hotkey("group_tracks", dry_run=True)
    assert dry["shortcut"] == "Ctrl+G"
    assert dry["dry_run"] is True
