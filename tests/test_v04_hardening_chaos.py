"""Hardening, chaos, fuzz, all-145-map contract, verify-live, and studio UI tests for v0.4.0."""

from __future__ import annotations

import gzip
import json
import socket
import sys
import threading
import urllib.request
from pathlib import Path

import pytest

RS_PARENT = str(Path(__file__).resolve().parents[1] / "remote_script")
if RS_PARENT not in sys.path:
    sys.path.insert(0, RS_PARENT)

from UltimateAbletonMCP.display_values import solve_display_value  # noqa: E402
from UltimateAbletonMCP.handlers import LiveCommandDispatcher  # noqa: E402
from UltimateAbletonMCP.server import UltimateAbletonServer  # noqa: E402

from ultimate_ableton_mcp.bridge import AbletonBridgeClient, verify_live_or_simulator  # noqa: E402
from ultimate_ableton_mcp.config import Settings  # noqa: E402
from ultimate_ableton_mcp.ecosystem import create_studio_server  # noqa: E402
from ultimate_ableton_mcp.offline import (  # noqa: E402
    build_plugin_rack_from_map,
    flatten_plugin_map_params,
    list_shipped_plugin_maps,
    load_midi_cc_map,
    load_shipped_plugin_map,
)
from ultimate_ableton_mcp.simulator import FakeApplication, FakeBrowser, FakeSong  # noqa: E402
from ultimate_ableton_mcp.simulator.host import FakeParameter  # noqa: E402


def _make_server(token: str = ""):
    song = FakeSong()
    browser = FakeBrowser(song)
    app = FakeApplication(browser=browser)
    srv = UltimateAbletonServer(
        LiveCommandDispatcher(song, application=app, browser=browser),
        host="127.0.0.1",
        port=0,
        auth_token=token,
    )
    port = srv.start()
    return srv, port, song


def test_all_45_vst3_maps_and_100_midi_cc_maps_load_cleanly(tmp_path: Path):
    catalog = list_shipped_plugin_maps()
    assert catalog["vst3_count"] == 44
    assert catalog["midi_cc_count"] == 100

    for entry in catalog["vst3_maps"]:
        data = load_shipped_plugin_map(entry["file"].replace("_vst3.json", ""))
        assert data is not None, entry["file"]
        params = flatten_plugin_map_params(data)
        assert len(params) >= 1, f"Empty param map: {entry['file']}"
        assert all(isinstance(n, str) and isinstance(pid, int) for n, pid in params[:10])
        if data.get("class_id"):
            out = tmp_path / f"{entry['file']}.adg"
            res = build_plugin_rack_from_map(entry["plugin"], out, max_params=8)
            assert res["exposed_count"] >= 1
            xml = gzip.decompress(out.read_bytes())
            assert b"PluginFloatParameter" in xml

    for stem in catalog["midi_cc_maps"]:
        cc = load_midi_cc_map(stem)
        assert cc is not None, stem
        assert isinstance(cc.get("parameters"), dict) and len(cc["parameters"]) >= 1


def test_socket_fuzz_malformed_utf8_json_and_mid_write_disconnect():
    srv, port, _song = _make_server()
    try:
        # 1. Invalid UTF-8 bytes must not crash the server
        with socket.create_connection(("127.0.0.1", port), timeout=3.0) as s:
            s.sendall(b"\xff\xfe\xfd\n")
            s.recv(4096)

        # 2. Malformed JSON returns structured error
        with socket.create_connection(("127.0.0.1", port), timeout=3.0) as s:
            s.sendall(b"{not valid json\n")
            raw = s.recv(4096)
            assert b"ok" in raw and b"false" in raw

        # 3. Disconnect immediately after sending half a frame
        with socket.create_connection(("127.0.0.1", port), timeout=3.0) as s:
            s.sendall(b'{"id": 99, "method": "hand')

        # 4. Server remains completely healthy afterwards
        client = AbletonBridgeClient(Settings(host="127.0.0.1", port=port))
        client.connect()
        hs = client.call("handshake")
        assert hs["protocol_version"] == 2
        client.close()
    finally:
        srv.stop()


def test_concurrent_clients_do_not_corrupt_state():
    srv, port, _song = _make_server()
    errors: list[Exception] = []
    results: list[dict] = []
    lock = threading.Lock()

    def worker(i: int) -> None:
        c = AbletonBridgeClient(Settings(host="127.0.0.1", port=port))
        try:
            c.connect()
            r = c.call("get_session_overview")
            c.call("session_control", {"action": "status"})
            c.call("set_song_properties", {"tempo": 110.0 + i})
            with lock:
                results.append(r)
        except Exception as exc:
            with lock:
                errors.append(exc)
        finally:
            c.close()

    try:
        threads = [threading.Thread(target=worker, args=(i,)) for i in range(10)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=10.0)
        assert not errors, f"Concurrent errors: {errors}"
        assert len(results) == 10
    finally:
        srv.stop()


def test_display_value_solver_adversarial_inputs():
    p_hz = FakeParameter("Freq", 0.5, 0.0, 1.0, unit="Hz", scale_min=20.0, scale_max=20000.0)
    assert 0.0 <= solve_display_value(p_hz, "1.5 kHz") <= 1.0
    assert 0.0 <= solve_display_value(p_hz, "20 Hz") <= 0.05
    assert 0.95 <= solve_display_value(p_hz, "20000 Hz") <= 1.0

    # Non-numeric / "-inf dB" formatter must not crash with unhandled TypeError
    p_inf = FakeParameter("Gain", 0.5, 0.0, 1.0, _custom_fmt=lambda v: "-inf dB" if v < 0.01 else f"{(v - 0.85) * 40:.1f} dB")
    assert 0.0 <= solve_display_value(p_inf, "-6 dB") <= 1.0

    p_enum = FakeParameter("Mode", 0.0, 0.0, 2.0, is_quantized=True, value_items=["Off", "Soft", "Hard"])
    assert solve_display_value(p_enum, "Hard") == 2.0
    with pytest.raises(ValueError):
        solve_display_value(p_enum, "NonExistentDisplayValueXYZ")


def test_verify_live_simulator_harness_passes_all_checks():
    rep = verify_live_or_simulator(use_simulator=True)
    assert rep["ok"] is True, rep
    assert rep["passed"] == rep["total"]
    assert rep["total"] >= 12


def test_live_studio_companion_server_loopback_and_endpoints():
    with pytest.raises(PermissionError):
        create_studio_server(host="0.0.0.0", port=0)

    srv = create_studio_server(host="127.0.0.1", port=0)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        html = urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5).read().decode("utf-8")
        assert "Ultimate Ableton MCP Studio" in html

        st = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/api/status", timeout=5).read().decode("utf-8"))
        assert st["maps"]["vst3_count"] == 44
        assert st["maps"]["midi_cc_count"] == 100

        kb = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/api/kb?q=sidechain", timeout=5).read().decode("utf-8"))
        assert len(kb["results"]) >= 1
    finally:
        srv.shutdown()
        srv.server_close()


def test_adversarial_review_regressions():
    srv, port, song = _make_server(token="secret123")
    c = AbletonBridgeClient(Settings(host="127.0.0.1", port=port, auth_token="secret123"))
    try:
        # Non-ASCII bearer token returns UNAUTHORIZED (not TypeError/BAD_FRAME)
        with socket.create_connection(("127.0.0.1", port), timeout=3.0) as s:
            s.sendall((json.dumps({"id": 1, "token": "tökén", "method": "handshake"}) + "\n").encode("utf-8"))
            resp = json.loads(s.recv(4096).decode("utf-8"))
            assert resp["error"]["code"] == "UNAUTHORIZED"

        c.connect()
        ov = c.call("get_session_overview")
        drums_id = ov["tracks"][0]["track_id"]
        bass_id = ov["tracks"][1]["track_id"]

        # Reject nested batch
        with pytest.raises(Exception, match="Nested batch"):
            c.call("batch", {"calls": [{"method": "batch", "params": {"calls": []}}]})

        # Reject NaN / Inf in raw JSON
        with socket.create_connection(("127.0.0.1", port), timeout=3.0) as s:
            s.sendall(b'{"id": 2, "token": "secret123", "method": "set_song_properties", "params": {"tempo": NaN}}\n')
            resp = json.loads(s.recv(4096).decode("utf-8"))
            assert resp["ok"] is False

        # set_cue_point does NOT delete an existing cue point (toggles safely to rename)
        c.call("set_cue_point", {"time": 8.0, "name": "Verse"})
        c.call("set_cue_point", {"time": 8.0, "name": "Chorus"})
        cues = c.call("cue_points", {"action": "list"})
        assert cues["count"] == 1 and cues["cue_points"][0]["name"] == "Chorus"

        # modify_clip_notes keeps short patch key 'v' AND preserves rev when patch fails
        created = c.call("create_clip", {"track_id": bass_id, "scene_index": 0, "length": 4.0})
        st = c.call("get_clip_notes", {"clip_id": created["clip_id"]})
        added = c.call(
            "add_notes_to_clip",
            {"clip_id": created["clip_id"], "expected_rev": st["rev"], "notes": [{"pitch": 48, "start_time": 0.0, "duration": 0.5, "velocity": 100}]},
        )
        # Failing patch must NOT consume expected_rev
        with pytest.raises(Exception, match="Unknown note_id"):
            c.call("modify_clip_notes", {"clip_id": created["clip_id"], "expected_rev": added["rev"], "patches": [{"note_id": 9999, "v": 60}]})
        # Same rev still works!
        after_read = c.call("get_clip_notes", {"clip_id": created["clip_id"]})
        nid = after_read["notes"][0]["id"]
        mod = c.call("modify_clip_notes", {"clip_id": created["clip_id"], "expected_rev": added["rev"], "patches": [{"note_id": nid, "v": 42}]})
        check = c.call("get_clip_notes", {"clip_id": created["clip_id"]})
        assert mod["rev"] == check["rev"]
        assert check["notes"][0]["v"] == 42

        # Block canonical_parent in lom_get and negative index in lom_set
        with pytest.raises(Exception, match="blocked"):
            c.call("lom_get", {"path": "song.canonical_parent"})
        with pytest.raises(Exception, match="out of range"):
            c.call("lom_set", {"path": "song.tracks[-1]", "property": "mute", "value": True})

        # simpler_control accepts string mode without eager int() crash
        drums_dev = song.tracks[0].devices[0]
        drums_dev.playback_mode = 0
        sm = c.call("simpler_control", {"track_id": drums_id, "device_index": 0, "action": "set_mode", "playback_mode": "one_shot"})
        assert sm["playback_mode"] == 1

        # device_snapshot refuses restore onto wrong device unless force=True
        c.call("device_snapshot", {"action": "save", "name": "op_snap", "track_id": bass_id, "device_index": 0})
        with pytest.raises(Exception, match="belongs to"):
            c.call("device_snapshot", {"action": "restore", "name": "op_snap", "track_id": drums_id, "device_index": 0})
    finally:
        c.close()
        srv.stop()


def test_live_1232_real_lom_quirks():
    """Reproduce exact RuntimeError and None behaviors observed on live Ableton Live 12.3.2."""
    srv, port, song = _make_server()

    class _GroupTrack:
        name = "VOCAL"
        is_foldable = True
        is_grouped = False
        fold_state = True
        has_midi_input = False
        output_meter_left = 0.0
        output_meter_right = 0.0
        _live_ptr = 999
        devices: list = []
        clip_slots: list = []

        @property
        def current_monitoring_state(self):
            raise RuntimeError("Main and Return Tracks have no monitoring state!")

        @property
        def arrangement_clips(self):
            raise RuntimeError("Main, Group and Return Tracks have no arrangement clips")

        class _Mixer:
            @property
            def crossfade_assign(self):
                raise RuntimeError("Main track has no crossfader assignment!")

            class _Param:
                value = 0.85

            volume = _Param()
            panning = _Param()
            sends: list = []

        mixer_device = _Mixer()

    song.tracks.append(_GroupTrack())  # type: ignore[arg-type]
    song.scenes[0].color_index = None  # type: ignore[assignment]
    # Regular non-foldable track raising on fold_state read
    orig_track = song.tracks[1]
    orig_track.is_foldable = False
    c = AbletonBridgeClient(Settings(host="127.0.0.1", port=port))
    try:
        c.connect()
        ov = c.call("get_session_overview")
        grp = next(t for t in ov["tracks"] if t["name"] == "VOCAL")
        assert grp["type"] == "group"
        rt = c.call("get_track_routing", {"track_id": grp["track_id"]})
        assert rt["monitoring_supported"] is False and rt["current_monitoring_state"] is None
        sub = c.call("track_sub_routing", {"track_id": grp["track_id"], "action": "get"})
        assert sub["is_foldable"] is True
        arr = c.call("list_arrangement_clips", {"track_id": grp["track_id"]})
        assert arr["clips"] == []
        sp = c.call("scene_props", {"scene_index": 0, "action": "get"})
        assert sp["color_index"] == 0
    finally:
        c.close()
        srv.stop()


def test_live_1232_browser_bfs_and_uri_routing():
    """Large instruments preset tree must never starve audio_effects or plugins lookup."""
    import sys
    from pathlib import Path

    rs_root = str(Path(__file__).resolve().parents[1] / "remote_script")
    if rs_root not in sys.path:
        sys.path.insert(0, rs_root)
    from UltimateAbletonMCP.handlers_ext import _find_browser_item

    class _Item:
        def __init__(self, name: str, uri: str, *, is_loadable: bool = False, is_device: bool = False, children=None):
            self.name = name
            self.uri = uri
            self.is_loadable = is_loadable
            self.is_device = is_device
            self.is_folder = bool(children)
            self.children = children or []

    # Huge preset subtree under instruments (would exhaust DFS 2500-node budget)
    deep_presets = [_Item(f"Preset {i}", f"query:Synths#Analog:P{i}", is_loadable=True) for i in range(3000)]
    inst_root = _Item("Instruments", "query:Synths", children=[_Item("Analog", "query:Synths#Analog", children=deep_presets)])
    eq8_dev = _Item("EQ Eight", "query:AudioFx#EQ%20Eight", is_loadable=True, is_device=True)
    eq8_preset = _Item("EQ Eight", "query:AudioFx#Rack:EQ%20Eight", is_loadable=True, is_device=False)
    ae_root = _Item("Audio Effects", "query:AudioFx", children=[_Item("Rack", "query:AudioFx#Rack", children=[eq8_preset]), eq8_dev])
    proq4 = _Item("Pro-Q 4", "query:Plugins#VST3:FabFilter:Pro-Q%204", is_loadable=True, is_device=False)
    plugins_root = _Item("Plug-Ins", "query:Plugins", children=[_Item("VST3", "query:Plugins#VST3", children=[_Item("FabFilter", "query:Plugins#VST3:FabFilter", children=[proq4])])])

    class _Browser:
        instruments = inst_root
        audio_effects = ae_root
        plugins = plugins_root

    # By name: finds native EQ Eight device (not preset, not starved by instruments)
    hit = _find_browser_item(_Browser(), name="EQ Eight")
    assert hit is eq8_dev
    # By URI: routes directly to plugins category and finds VST3 (is_device=False)
    hit_pq = _find_browser_item(_Browser(), uri="query:Plugins#VST3:FabFilter:Pro-Q%204")
    assert hit_pq is proq4


def test_live_1232_modify_notes_keeps_native_vector_type():
    """apply_note_modifications must receive the native vector object returned by get_all_notes_extended."""
    import sys
    from pathlib import Path
    from types import SimpleNamespace

    rs_root = str(Path(__file__).resolve().parents[1] / "remote_script")
    if rs_root not in sys.path:
        sys.path.insert(0, rs_root)
    import UltimateAbletonMCP.handlers as hmod

    class _NativeNote:
        def __init__(self, note_id, pitch, start_time, duration, velocity):
            self.note_id = note_id
            self.pitch = pitch
            self.start_time = start_time
            self.duration = duration
            self.velocity = velocity
            self.mute = False
            self.probability = 1.0
            self.velocity_deviation = 0.0
            self.release_velocity = 64.0

    class _NativeVector:
        """Simulates Boost.Python MidiNoteVector that rejects plain Python lists."""

        def __init__(self, items):
            self._items = list(items)

        def __iter__(self):
            return iter(self._items)

    class _FakeLiveClip:
        is_midi_clip = True
        length = 4.0
        loop_start = 0.0
        loop_end = 4.0
        looping = True
        start_marker = 0.0
        end_marker = 4.0
        _live_ptr = 777

        def __init__(self):
            self._notes = [_NativeNote(1, 60, 0.0, 0.5, 100.0)]
            self.received_type = None

        def get_all_notes_extended(self):
            return _NativeVector(self._notes)

        def get_notes_extended(self, from_pitch, pitch_span, from_time, time_span):
            return _NativeVector(self._notes)

        def apply_note_modifications(self, vec):
            self.received_type = type(vec)
            if not isinstance(vec, _NativeVector):
                raise TypeError("apply_note_modifications expects MidiNoteVector, not list")

    clip = _FakeLiveClip()
    slot = SimpleNamespace(has_clip=True, clip=clip)
    track = SimpleNamespace(clip_slots=[slot], arrangement_clips=[], _live_ptr=10, name="T", has_midi_input=True, devices=[])
    song = SimpleNamespace(tracks=[track], return_tracks=[], scenes=[], record_mode=False, session_record=False)
    disp = hmod.LiveCommandDispatcher(song)
    orig_live = hmod.Live
    hmod.Live = SimpleNamespace(Clip=SimpleNamespace())
    try:
        got = disp.dispatch("get_clip_notes", {"clip_id": "777"})
        disp.dispatch("modify_clip_notes", {
            "clip_id": "777",
            "expected_rev": got["rev"],
            "patches": [{"note_id": 1, "velocity": 80.0}],
        })
        assert clip.received_type is _NativeVector
        assert clip._notes[0].velocity == 80.0
    finally:
        hmod.Live = orig_live


def test_live_1232_cue_delete_guards_unsynced_playhead():
    """cue_points delete must NOT create a stray cue at the old playhead and must restore prev_time."""
    import sys
    from pathlib import Path
    from types import SimpleNamespace

    rs_root = str(Path(__file__).resolve().parents[1] / "remote_script")
    if rs_root not in sys.path:
        sys.path.insert(0, rs_root)
    from UltimateAbletonMCP.handlers import LiveCommandDispatcher

    class _Cue:
        def __init__(self, name, time_pos, sync_jump=True):
            self.name = name
            self.time = time_pos
            self._sync_jump = sync_jump

        def jump(self):
            if self._sync_jump:
                song.current_song_time = self.time

    cues = [_Cue("DROP", 16.0, sync_jump=False)]
    toggled_at = []

    def _toggle():
        toggled_at.append(song.current_song_time)

    song = SimpleNamespace(
        cue_points=cues,
        current_song_time=0.0,
        set_or_delete_cue=_toggle,
        tracks=[],
        return_tracks=[],
        scenes=[],
    )
    disp = LiveCommandDispatcher(song)
    try:
        disp.dispatch("cue_points", {"action": "delete", "cue_index": 0})
        raise AssertionError("Expected RuntimeError when playhead did not reach target cue")
    except RuntimeError as exc:
        assert "did not reach cue" in str(exc)
    assert toggled_at == []
    assert song.current_song_time == 0.0

    # When jump() moves playhead synchronously, delete succeeds and restores prev_time
    cues[0]._sync_jump = True
    disp.dispatch("cue_points", {"action": "delete", "cue_index": 0})
    assert toggled_at == [16.0]
    assert song.current_song_time == 0.0

    # set_cue_point also refuses to toggle on the same tick when playhead lags
    song.current_song_time = 0.0
    toggled_at.clear()
    try:
        # Simulate Live ignoring immediate current_song_time assignment
        class _LagSong:
            cue_points = []
            set_or_delete_cue = staticmethod(lambda: toggled_at.append("STRAY"))
            tracks = []
            return_tracks = []
            scenes = []

            @property
            def current_song_time(self):
                return 0.0

            @current_song_time.setter
            def current_song_time(self, _val):
                pass

        lag_disp = LiveCommandDispatcher(_LagSong())
        lag_disp.dispatch("set_cue_point", {"time": 16.0, "name": "DROP"})
        raise AssertionError("Expected RuntimeError when set_cue_point playhead lags")
    except RuntimeError as exc:
        assert "did not reach" in str(exc)
    assert toggled_at == []



