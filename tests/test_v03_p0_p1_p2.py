"""Comprehensive tests for v0.3.0 P0, P1, and P2 features plus adversarial edge cases."""

from __future__ import annotations

import gzip
import struct
import sys
from pathlib import Path

import numpy as np
import pytest

RS_PARENT = str(Path(__file__).resolve().parents[1] / "remote_script")
if RS_PARENT not in sys.path:
    sys.path.insert(0, RS_PARENT)

from UltimateAbletonMCP.handlers import LiveCommandDispatcher  # noqa: E402
from UltimateAbletonMCP.server import UltimateAbletonServer  # noqa: E402

from ultimate_ableton_mcp.bridge import AbletonBridgeClient  # noqa: E402
from ultimate_ableton_mcp.config import Settings  # noqa: E402
from ultimate_ableton_mcp.ears import compare_to_reference, estimate_key_and_bpm  # noqa: E402
from ultimate_ableton_mcp.ecosystem import (  # noqa: E402
    CONTROL_SURFACE_PROFILES,
    PRODUCER_ROLES,
    SessionEventBus,
    check_optional_modality,
    probe_extensions_sdk,
    render_studio_dashboard_html,
    search_producer_kb,
)
from ultimate_ableton_mcp.music import (  # noqa: E402
    get_genre_blueprint,
    invert_notes,
    list_live12_synth_presets,
    ornament_notes,
    quantize_notes,
    read_midi_file,
    retrograde_notes,
    strum_notes,
    transpose_notes,
    velocity_curve,
    write_midi_file,
)
from ultimate_ableton_mcp.offline import (  # noqa: E402
    build_plugin_rack_from_map,
    inspect_extra_preset,
    list_shipped_plugin_maps,
    load_midi_cc_map,
    load_shipped_plugin_map,
    patch_als_safe,
    search_local_samples,
    write_m4l_telemetry_patch,
)
from ultimate_ableton_mcp.simulator import FakeApplication, FakeBrowser, FakeSong  # noqa: E402


@pytest.fixture()
def v03_env():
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


def test_p0_bundled_vst3_and_midi_cc_maps_and_rack_expose(tmp_path: Path):
    catalog = list_shipped_plugin_maps()
    assert catalog["vst3_count"] >= 44
    assert catalog["midi_cc_count"] >= 100

    proq = load_shipped_plugin_map("Pro-Q 4")
    assert proq is not None and proq["count"] >= 500
    sbox = load_shipped_plugin_map("ShaperBox 3")
    assert sbox is not None and sbox["count"] >= 90
    kontakt = load_midi_cc_map("Kontakt 8")
    assert kontakt is not None and "parameters" in kontakt

    out_adg = tmp_path / "proq4_expose.adg"
    res = build_plugin_rack_from_map("Pro-Q 4", out_adg, param_query="Band 1", max_params=16)
    assert out_adg.exists()
    assert res["exposed_count"] == 16
    assert res["rack_type"] == "audio_effect"
    xml_bytes = gzip.decompress(out_adg.read_bytes())
    assert b"Pro-Q 4" in xml_bytes


def test_p0_audio_clip_dup_color_follow_undo_scene_quant_snapshot_morph(v03_env, tmp_path: Path):
    client, _song = v03_env
    ov = client.call("get_session_overview")
    drums_id = ov["tracks"][0]["track_id"]
    bass_id = ov["tracks"][1]["track_id"]

    wav = tmp_path / "kick.wav"
    wav.write_bytes(b"RIFF\x24\x00\x00\x00WAVEfmt ")
    imp = client.call("import_audio_clip", {"track_id": drums_id, "scene_index": 0, "file_path": str(wav)})
    assert imp["clip_name"] == "kick.wav"

    props = client.call(
        "audio_clip_props",
        {"track_id": drums_id, "scene_index": 0, "action": "set", "warp_mode": "complex_pro", "gain_db": -6.0, "pitch_coarse": 99, "ram_mode": True},
    )
    assert props["warp_mode_name"] == "complex_pro"
    assert props["pitch_coarse"] == 48  # clamped
    assert props["ram_mode"] is True

    wm = client.call("audio_clip_props", {"track_id": drums_id, "scene_index": 0, "action": "add_warp_marker", "beat_time": 1.0, "sample_time": 0.5})
    assert len(wm["warp_markers"]) == 1
    wm2 = client.call("audio_clip_props", {"track_id": drums_id, "scene_index": 0, "action": "remove_warp_marker", "beat_time": 1.0})
    assert len(wm2["warp_markers"]) == 0

    dup_t = client.call("duplicate_object", {"kind": "track", "track_id": drums_id})
    assert dup_t["new_index"] == 1
    dup_s = client.call("duplicate_object", {"kind": "scene", "scene_index": 0})
    assert dup_s["new_scene_count"] == 5
    dup_c = client.call("duplicate_object", {"kind": "clip", "track_id": drums_id, "scene_index": 0, "target_scene_index": 2})
    assert dup_c["has_clip"] is True

    col = client.call("set_color", {"target": "track", "track_id": drums_id, "color_index": 120})
    assert col["color_index"] == 69
    assert "color_index" in col["undo_excluded"]

    fa = client.call("follow_actions", {"track_id": drums_id, "scene_index": 0, "action": "set", "follow_action_enabled": True, "follow_action_time": 8.0, "legato": True})
    assert fa["follow_action_enabled"] is True and fa["legato"] is True

    sp = client.call("scene_props", {"scene_index": 0, "action": "set", "name": "Verse", "tempo": 128.0, "tempo_enabled": True, "time_signature_numerator": 7})
    assert sp["tempo"] == 128.0 and sp["time_signature_numerator"] == 7

    q = client.call("quantization", {"action": "set", "swing_amount": 0.65, "clip_trigger_quantization": 2})
    assert q["swing_amount"] == 0.65

    # Snapshot + morph math check on Operator Filter Freq (starts 0.45)
    snap = client.call("device_snapshot", {"action": "save", "name": "dark", "track_id": bass_id, "device_index": 0})
    assert snap["param_count"] >= 2
    client.call("set_device_parameters", {"track_id": bass_id, "device_index": 0, "values": {"Filter Freq": 0.85}})
    diff = client.call("device_snapshot", {"action": "diff", "name": "dark", "track_id": bass_id, "device_index": 0})
    assert diff["diff_count"] == 1
    morphed = client.call("device_snapshot", {"action": "morph", "name": "dark", "track_id": bass_id, "device_index": 0, "alpha": 0.5})
    assert abs(morphed["applied"]["Filter Freq"] - 0.65) < 1e-4

    # Session undo / redo / tap_tempo
    sc = client.call("session_control", {"action": "tap_tempo"})
    assert sc["tempo"] == 121.0
    sc2 = client.call("session_control", {"action": "set", "metronome": True})
    assert sc2["metronome"] is True
    assert client.call("session_control", {"action": "undo"})["can_redo"] is True
    assert client.call("session_control", {"action": "redo"})["can_undo"] is True


def test_p1_returns_routing_groove_scale_cues_simpler_macros_and_allowlisted_lom(v03_env):
    client, _song = v03_env
    ov = client.call("get_session_overview")
    drums_id = ov["tracks"][0]["track_id"]
    bass_id = ov["tracks"][1]["track_id"]

    rets = client.call("return_tracks", {"action": "create"})
    assert rets["count"] == 1
    client.call("return_tracks", {"action": "rename", "return_index": 0, "name": "Hall"})
    snd = client.call("return_tracks", {"action": "set_send_db", "track_id": drums_id, "send_index": 0, "send_db": -6.0})
    assert 0.1 < snd["value"] < 0.8

    sub = client.call("track_sub_routing", {"track_id": drums_id, "action": "set", "output_channel": "Master", "track_delay_ms": -12.5, "crossfade_assign": "A", "fold_state": True})
    assert sub["track_delay_ms"] == -12.5 and sub["crossfade_assign"] == 0 and sub["fold_state"] is True

    gp = client.call("groove_pool", {"action": "list"})
    assert gp["count"] == 2
    client.call("groove_pool", {"action": "set_amount", "amount": 0.8})

    sc = client.call("song_scale", {"action": "set", "root_note": "D", "scale_name": "Dorian"})
    assert sc["root_note_name"] == "D" and sc["scale_name"] == "Dorian"

    client.call("set_cue_point", {"time": 4.0, "name": "Drop"})
    client.call("set_cue_point", {"time": 16.0, "name": "Break"})
    cues = client.call("cue_points", {"action": "jump_next"})
    assert cues["count"] == 2

    mv = client.call("macro_variations", {"action": "store", "track_id": drums_id, "device_index": 0})
    assert mv["variation_count"] == 1
    client.call("macro_variations", {"action": "randomize", "track_id": drums_id, "device_index": 0})
    client.call("macro_variations", {"action": "recall", "track_id": drums_id, "device_index": 0, "index": 0})

    cs = client.call("chain_selector", {"action": "set", "track_id": drums_id, "device_index": 0, "chain_index": 0, "in_note_min": 36, "in_note_max": 48})
    assert cs["in_note_min"] == 36 and cs["in_note_max"] == 48

    bp = client.call("browser_preview", {"action": "preview", "name": "EQ Eight"})
    assert bp["name"] == "EQ Eight"
    client.call("browser_preview", {"action": "stop"})

    # Safe clip ops (honoring optimistic concurrency expected_rev guard)
    created = client.call("create_clip", {"track_id": bass_id, "scene_index": 0, "length": 4.0})
    clip_state = client.call("get_clip_notes", {"clip_id": created["clip_id"]})
    client.call(
        "add_notes_to_clip",
        {
            "clip_id": created["clip_id"],
            "expected_rev": clip_state["rev"],
            "notes": [{"pitch": 48, "start_time": 0.0, "duration": 0.5, "velocity": 100}],
        },
    )
    dup_l = client.call("clip_edit_ops", {"track_id": bass_id, "scene_index": 0, "op": "duplicate_loop"})
    assert dup_l["loop_end"] == 8.0
    tr = client.call("clip_edit_ops", {"track_id": bass_id, "scene_index": 0, "op": "transpose", "semitones": 12})
    assert tr["note_count"] == 2

    # Allowlisted LOM write works; private/disallowed blocked
    ok = client.call("lom_set", {"path": "song", "property": "tempo", "value": 134.0})
    assert ok["read_back"] == 134.0
    with pytest.raises(Exception, match="allowlist"):
        client.call("lom_set", {"path": "song", "property": "__class__", "value": 1})
    with pytest.raises(Exception, match="allowlist"):
        client.call("lom_call", {"path": "song", "method": "eval", "args": ["1+1"]})


def test_p1_midi_transforms_smf_roundtrip_genres_and_reference(tmp_path: Path):
    chord = [
        {"pitch": 60, "start_time": 0.0, "duration": 1.0, "velocity": 90},
        {"pitch": 64, "start_time": 0.0, "duration": 1.0, "velocity": 90},
        {"pitch": 67, "start_time": 0.0, "duration": 1.0, "velocity": 90},
    ]
    st = strum_notes(chord, spread_beats=0.1)
    assert st[0]["start_time"] < st[1]["start_time"] < st[2]["start_time"]
    assert [n["pitch"] for n in transpose_notes(chord, 2)] == [62, 66, 69]
    assert len(invert_notes(chord, axis_pitch=64)) == 3
    assert len(retrograde_notes(st, total_beats=4.0)) == 3
    assert len(ornament_notes(chord, grace_offset=0.125)) == 3  # st < grace_offset safely skipped
    assert quantize_notes([{"pitch": 60, "start_time": 0.22, "duration": 0.5}])[0]["start_time"] == 0.25
    vc = velocity_curve([{"pitch": 60, "start_time": 0.0}, {"pitch": 62, "start_time": 2.0}], 50, 110)
    assert vc[0]["velocity"] == 50 and vc[1]["velocity"] == 110

    mid_path = tmp_path / "test.mid"
    write_midi_file(mid_path, chord, bpm=124.0)
    parsed = read_midi_file(mid_path)
    assert abs(parsed["bpm"] - 124.0) < 0.2
    assert parsed["note_count"] == 3

    bp = get_genre_blueprint("dnb")
    assert bp["bpm_range"] == [170, 176]
    assert "roar_drum_glue" in list_live12_synth_presets()

    # Pure DSP reference comparison + key/BPM estimation
    sr = 44100
    t = np.arange(sr * 3) / sr
    mix = 0.25 * np.sin(2 * np.pi * 220 * t) + 0.02 * np.sin(2 * np.pi * 4000 * t)
    ref = 0.20 * np.sin(2 * np.pi * 220 * t) + 0.20 * np.sin(2 * np.pi * 4000 * t)
    cmp_res = compare_to_reference(np.stack([mix, mix], axis=1), sr, np.stack([ref, ref], axis=1), sr)
    assert cmp_res["evidence"] == "[MEASURED]"
    assert len(cmp_res["suggested_eq_moves"]) >= 1
    kb = estimate_key_and_bpm(mix, sr)
    assert kb["evidence"] == "[HEURISTIC]" and "estimated_key" in kb


def test_p2_extra_presets_als_patch_m4l_samples_and_ecosystem(tmp_path: Path, monkeypatch):
    # .fxp header round-trip inspection
    fxp = tmp_path / "lead.fxp"
    fxp.write_bytes(struct.pack(">4sI4sIII", b"CcnK", 64, b"FxCk", 1, int.from_bytes(b"SERM", "big"), 1) + b"\x00" * 4 + b"WarmPad" + b"\x00" * 30)
    assert inspect_extra_preset(fxp)["preset_name"] == "WarmPad"

    # .nksf RIFF header
    nksf = tmp_path / "patch.nksf"
    chunk = b"NISI" + struct.pack("<I", 4) + b"{}  "
    nksf.write_bytes(b"RIFF" + struct.pack("<I", 4 + len(chunk)) + b"NIKS" + chunk)
    assert inspect_extra_preset(nksf)["chunks"][0]["id"] == "NISI"

    # .h2p u-he text preset
    h2p = tmp_path / "diva.h2p"
    h2p.write_text("/*@Meta\nAuthor='Test'\n*/\nCutoff=50.0\n", encoding="utf-8")
    assert inspect_extra_preset(h2p)["meta"]["Author"] == "Test"

    # .als safe patch refuses in-place overwrite
    als_src = tmp_path / "set.als"
    als_dst = tmp_path / "set_patched.als"
    als_xml = (
        '<?xml version="1.0"?><Ableton><LiveSet>'
        '<MainTrack><DeviceChain><Mixer><Tempo><Manual Value="120.0"/></Tempo></Mixer></DeviceChain></MainTrack>'
        '<Tracks><MidiTrack><Name><UserName Value="OldBass"/><EffectiveName Value="OldBass"/></Name>'
        '<DeviceChain><Mixer><Speaker><Manual Value="true"/></Speaker></Mixer></DeviceChain></MidiTrack></Tracks>'
        '</LiveSet></Ableton>'
    )
    als_src.write_bytes(gzip.compress(als_xml.encode("utf-8")))
    with pytest.raises(ValueError, match="overwrite"):
        patch_als_safe(als_src, als_src, tempo=128.0)
    res = patch_als_safe(als_src, als_dst, tempo=128.0, track_renames={"OldBass": "Sub"}, mute_tracks=["OldBass"])
    assert res["change_count"] == 3
    out_xml = gzip.decompress(als_dst.read_bytes()).decode("utf-8")
    assert '128.0000' in out_xml and 'Sub' in out_xml and 'Value="false"' in out_xml

    # M4L .maxpat
    mp = tmp_path / "tap.maxpat"
    write_m4l_telemetry_patch(mp)
    assert "live.observer" in mp.read_text(encoding="utf-8")

    # Local sample search
    (tmp_path / "Samples").mkdir()
    (tmp_path / "Samples" / "Analog_Kick_01.wav").write_bytes(b"RIFF")
    hits = search_local_samples("kick", roots=[tmp_path / "Samples"])
    assert len(hits) == 1

    # Ecosystem checks
    assert "push_3" in CONTROL_SURFACE_PROFILES
    assert "critic" in PRODUCER_ROLES
    kb_hits = search_producer_kb("sidechain duck compressor")
    assert len(kb_hits) >= 1
    bus = SessionEventBus()
    bus.publish("track_created", {"name": "Lead"})
    assert len(bus.poll(0)) == 1
    assert probe_extensions_sdk("12.3.2")["sdk_available"] is False
    assert probe_extensions_sdk("12.4.5")["sdk_available"] is True
    monkeypatch.delenv("ULTIMATE_ABLETON_ENABLE_VOICE", raising=False)
    assert check_optional_modality("voice")["enabled"] is False
    html_doc = render_studio_dashboard_html("Test <Set>", {"LUFS": "-14.0"})
    assert "&lt;Set&gt;" in html_doc
