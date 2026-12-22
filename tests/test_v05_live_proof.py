"""Regression tests for v0.5.0 live-caught Ableton Live 12.3.2 quirks, resampling capture, and ML worker."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import soundfile as sf

RS_ROOT = str(Path(__file__).resolve().parents[1] / "remote_script")
if RS_ROOT not in sys.path:
    sys.path.insert(0, RS_ROOT)

from UltimateAbletonMCP.display_values import parse_target_number, solve_display_value  # noqa: E402
from UltimateAbletonMCP.handlers import LiveCommandDispatcher  # noqa: E402

from ultimate_ableton_mcp.ears.capture import capture_ableton_resampling  # noqa: E402


def test_display_values_ratio_and_inf_endpoint():
    assert parse_target_number("3.00 : 1") == (3.0, "")
    assert parse_target_number("inf : 1") == (float("inf"), "")
    assert parse_target_number("∞ : 1") == (float("inf"), "")

    class _RatioParam:
        name = "Ratio"
        min = 0.0
        max = 1.0
        is_quantized = False

        @staticmethod
        def str_for_value(v: float) -> str:
            if v >= 0.999:
                return "inf : 1"
            ratio = 1.0 + (v / 0.999) * 19.0
            return f"{ratio:.2f} : 1"

    solved = solve_display_value(_RatioParam(), "3")
    disp = _RatioParam.str_for_value(solved)
    assert disp.startswith("3.00") or disp.startswith("2.99") or disp.startswith("3.01")


def test_capture_resampling_handles_winerror32_and_cleanup(tmp_path: Path, monkeypatch):
    src_wav = tmp_path / "recorded.wav"
    sr = 44100
    t = np.linspace(0, 0.5, int(sr * 0.5), endpoint=False)
    sig = 0.25 * np.sin(2 * np.pi * 440.0 * t)
    sf.write(str(src_wav), np.column_stack([sig, sig]), sr)
    out_wav = tmp_path / "out.wav"

    calls: list[str] = []
    deleted = False

    class _FakeBridge:
        def __init__(self):
            self.created = False

        def call(self, method: str, params: dict | None = None):
            nonlocal deleted
            params = params or {}
            calls.append(method)
            if method == "get_session_overview":
                return {"is_playing": False, "current_song_time": 0.0}
            if method == "quantization":
                return {"clip_trigger_quantization": 4}
            if method == "get_project_state":
                tracks = [{"id": "tmp_1"}] if self.created and not deleted else []
                return {"project_rev": "rev1", "tracks": tracks}
            if method == "create_track":
                self.created = True
                return {"track_id": "tmp_1"}
            if method == "lom_get":
                return {"value": str(src_wav)}
            if method == "delete_track":
                deleted = True
                return {"deleted": "tmp_1"}
            return {}

    import shutil as _shutil

    real_copy = _shutil.copy2
    attempts = {"n": 0}

    def _flaky_copy(src, dst):
        attempts["n"] += 1
        if attempts["n"] == 1:
            raise PermissionError("WinError 32 mock lock")
        return real_copy(src, dst)

    monkeypatch.setattr("ultimate_ableton_mcp.ears.capture.shutil.copy2", _flaky_copy)
    monkeypatch.setattr("ultimate_ableton_mcp.ears.capture.time.sleep", lambda _s: None)

    res = capture_ableton_resampling(_FakeBridge(), 0.5, out_wav)
    assert res["ok"] is True
    assert res["backend"] == "live_resampling_pass"
    assert deleted is True
    assert attempts["n"] == 2
    assert out_wav.exists() and out_wav.stat().st_size > 1000
    assert calls.count("delete_track") == 1


def test_lom_get_supports_bracket_and_dot_indexing():
    t0 = SimpleNamespace(name="LEAD", clip_slots=[SimpleNamespace(clip=SimpleNamespace(file_path="a.wav"))])
    song = SimpleNamespace(tracks=[t0], return_tracks=[], scenes=[])
    disp = LiveCommandDispatcher(song)
    assert disp.dispatch("lom_get", {"path": "song.tracks[0].clip_slots[0].clip.file_path"})["value"] == "a.wav"
    assert disp.dispatch("lom_get", {"path": "song.tracks.0.clip_slots.0.clip.file_path"})["value"] == "a.wav"
    for bad in ("song.undo", "song..tracks", "song.tracks[-1]", "song.tracks[abc]"):
        try:
            disp.dispatch("lom_get", {"path": bad})
            raise AssertionError(f"Expected rejection for {bad}")
        except (ValueError, PermissionError):
            pass


def test_adversarial_v050_edge_cases():
    import pytest

    from ultimate_ableton_mcp.offline.plugin_racks import (
        build_plugin_rack_adg_xml,
        vst3_uid_to_int32_tuple,
    )

    # NaN duration rejected cleanly instead of sleeping 60s
    with pytest.raises(ValueError, match="finite"):
        capture_ableton_resampling(None, float("nan"), Path("unused.wav"))

    # Garbage chars in VST3 UID rejected instead of silently stripped
    with pytest.raises(ValueError, match="32 hex"):
        vst3_uid_to_int32_tuple("56534558-XXXX-667350736572756D20320000")

    # bool rejected as VST3 ParameterId
    with pytest.raises(ValueError, match="ParameterId"):
        build_plugin_rack_adg_xml("Serum 2", "56534558667350736572756D20320000", [True])  # type: ignore[list-item]

    # "inf : 1" and "Off" work on 0..1 continuous params
    class _InfParam:
        name = "Ratio"
        min = 0.0
        max = 1.0
        is_quantized = False

        @staticmethod
        def str_for_value(v: float) -> str:
            return "inf : 1" if v >= 0.99 else f"{1.0 + v * 19.0:.2f} : 1"

    assert solve_display_value(_InfParam(), "inf : 1") == 1.0
    assert solve_display_value(_InfParam(), "∞") == 1.0


def test_ml_worker_probe_and_missing_optional_deps():
    worker = Path(__file__).resolve().parents[1] / "src" / "ultimate_ableton_mcp" / "ml_worker" / "worker.py"
    p = subprocess.run([sys.executable, str(worker)], input='{"task":"probe"}', capture_output=True, text=True)
    assert p.returncode == 0
    data = json.loads(p.stdout.strip())
    assert data["ok"] is True
    assert "muq" in data["available"] and "librosa" in data["available"]

    p2 = subprocess.run([sys.executable, str(worker)], input='{"task":"nonexistent"}', capture_output=True, text=True)
    assert p2.returncode == 0
    err = json.loads(p2.stdout.strip())
    assert err["ok"] is False and "Available:" in err["error"]


def test_browser_load_auto_unfolds_collapsed_group_and_reports_replaced():
    class _Group:
        name = "DRUMS"
        is_foldable = True
        fold_state = True
        has_midi_input = False
        devices: list = []

    class _Child:
        name = "KICK & SNARE"
        is_foldable = False
        has_midi_input = True

        def __init__(self):
            self.devices = [SimpleNamespace(name="Simpler")]

    group = _Group()
    child = _Child()

    class _View:
        @property
        def selected_track(self):
            return None

        @selected_track.setter
        def selected_track(self, t):
            if t is child and group.fold_state:
                raise RuntimeError("The given Track is invisible")

    class _Item:
        name = "909 Core Kit"
        uri = "query:Drums#909"
        is_loadable = True
        is_device = True
        children: list = []

    class _Browser:
        drums = SimpleNamespace(name="Drums", uri="query:Drums", is_loadable=False, is_device=False, children=[_Item()])

        @staticmethod
        def load_item(it):
            child.devices[0] = SimpleNamespace(name=it.name)

    song = SimpleNamespace(tracks=[group, child], return_tracks=[], scenes=[], view=_View())
    disp = LiveCommandDispatcher(song, browser=_Browser())
    res = disp.dispatch("browser_load", {"track_index": 1, "name": "909 Core Kit"})
    assert group.fold_state is False
    assert res["unfolded_groups"] == ["DRUMS"]
    assert res["replaced"] is True
    assert res["undo_excluded"] == ["selected_track"]


def test_transport_set_loop_orders_length_before_forward_start():
    order: list[str] = []

    class _LoopSong:
        loop = False
        _start = 0.0
        _length = 640.0
        song_length = 640.0
        is_playing = False
        record_mode = False
        current_song_time = 0.0
        back_to_arranger = False

        @property
        def loop_start(self):
            return self._start

        @loop_start.setter
        def loop_start(self, val):
            order.append("start")
            if val + self._length > self.song_length:
                raise RuntimeError("Cannot set the Loopstart behind the Songlength")
            self._start = val

        @property
        def loop_length(self):
            return self._length

        @loop_length.setter
        def loop_length(self, val):
            order.append("length")
            self._length = val

    disp = LiveCommandDispatcher(_LoopSong())
    disp.dispatch("transport", {"action": "set_loop", "enabled": True, "start": 256.0, "length": 32.0})
    assert order == ["length", "start"]


def test_critic_limiter_param_name_and_live_quirks_kb():
    from ultimate_ableton_mcp.ears.critic import critique_mix
    from ultimate_ableton_mcp.ecosystem.profiles import search_producer_kb

    sr = 44100
    t = np.linspace(0, 1.0, sr, endpoint=False)
    sig = 0.05 * np.sin(2 * np.pi * 220.0 * t)
    crit = critique_mix(np.column_stack([sig, sig]), sr, target_lufs=-11.0)
    lim_props = [p for p in crit["proposals"] if p["action"] == "adjust_limiter_gain"]
    assert lim_props and lim_props[0]["parameters"]["parameter_name"] == "Input Gain"

    kb_hits = [r["id"] for r in search_producer_kb("invisible collapsed group track")]
    assert "quirk:collapsed_group_select" in kb_hits
