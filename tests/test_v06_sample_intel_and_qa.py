"""Tests for Ultimate Ableton MCP v0.6.0: sample indexer, Serum 2 presets, GenreBible, harmony & musical QA, P0 fixes."""

from __future__ import annotations

import gzip
import json
import struct
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import soundfile as sf

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT / "remote_script") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "remote_script"))

from ultimate_ableton_mcp.ears import critique_mix, evaluate_musical_quality, hear_diff  # noqa: E402
from ultimate_ableton_mcp.music import (  # noqa: E402
    build_research_brief,
    build_section_timeline,
    check_arrangement_against_bible,
    check_midi_harmony,
    get_genre_blueprint,
    validate_research_brief,
)
from ultimate_ableton_mcp.offline import (  # noqa: E402
    build_coherent_kit,
    camelot_distance,
    index_sample_pack,
    inspect_extra_preset,
    inspect_serum2_preset,
    match_presets_to_samples,
    query_indexed_samples,
    semitone_shift_between,
)


def _tone(freq: float, dur_s: float = 2.0, sr: int = 44100, amp: float = 0.5) -> np.ndarray:
    t = np.arange(int(dur_s * sr), dtype=np.float32) / sr
    s = (amp * np.sin(2.0 * np.pi * freq * t)).astype(np.float32)
    return np.stack([s, s], axis=1)


def _write_wav(path: Path, arr: np.ndarray, sr: int = 44100) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(path), arr, sr, subtype="PCM_24")


def _write_fake_serumpreset(path: Path, name: str, author: str = "Dropgun Samples") -> None:
    hdr = json.dumps({
        "fileType": "SerumPreset",
        "presetName": name,
        "presetAuthor": author,
        "presetDescription": "Speed Garage",
        "product": "Serum2",
        "productVersion": "2.0.22",
        "tags": ["Wavetable"],
    }).encode("utf-8")
    payload = b"XferJson\x00" + struct.pack("<Q", len(hdr)) + hdr + b"\x00" * 16
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)


def test_sample_indexer_and_coherent_kit(tmp_path: Path) -> None:
    pack = tmp_path / "Dropgun Speed Garage"
    db = tmp_path / "index.db"
    _write_wav(pack / "One_Shots" / "Drum_One_Shots" / "Kicks" / "DS_SG_drum_kick_massive.wav", _tone(55.0, 0.25))
    _write_wav(pack / "One_Shots" / "Drum_One_Shots" / "Claps" / "DS_SG_drum_clap_best_hard.wav", _tone(1800.0, 0.15))
    _write_wav(pack / "One_Shots" / "Melodic_One_Shots" / "Bass_One_Shots" / "DS_SG_bass_reese_dancehall_Bmin.wav", _tone(123.47, 1.5))
    _write_wav(pack / "Loops" / "Melodic_Loops" / "Bass_Loops" / "DS_SG_135_bass_synth_dancehall_Bmin.wav", _tone(123.47, 7.11))
    _write_wav(pack / "One_Shots" / "Melodic_One_Shots" / "Synth_One_Shots" / "DS_SG_synth_chords_other_Fmin.wav", _tone(174.61, 1.2))
    # Ignored .asd file
    (pack / "One_Shots" / "Drum_One_Shots" / "Kicks" / "DS_SG_drum_kick_massive.wav.asd").write_bytes(b"asd")
    _write_fake_serumpreset(pack / "DS_SG_bass_dancehall.SerumPreset", "DS_SG_bass_dancehall")

    rep = index_sample_pack(pack, db_path=db, pack_name="Dropgun")
    assert rep["indexed_samples"] == 5
    assert rep["indexed_presets"] == 1
    # Second run skips unchanged files incrementally
    rep2 = index_sample_pack(pack, db_path=db, pack_name="Dropgun")
    assert rep2["indexed_samples"] == 0 and rep2["skipped_unchanged"] == 5

    assert camelot_distance("10A", "10A") == 0
    assert camelot_distance("10A", "11A") == 1
    assert semitone_shift_between("A#", "B") == 1

    hits = query_indexed_samples(db_path=db, pack="Dropgun", target_key="B minor", max_camelot_distance=0)
    names = [h["name"] for h in hits]
    assert "DS_SG_bass_reese_dancehall_Bmin.wav" in names
    assert "DS_SG_synth_chords_other_Fmin.wav" not in names

    kit = build_coherent_kit(db_path=db, pack="Dropgun", target_key="B minor", target_bpm=136.0, preferred_family="dancehall")
    assert kit["target_camelot"] == "10A"
    assert kit["one_shot_count"] >= 2
    assert kit["matching_presets"][0]["name"] == "DS_SG_bass_dancehall"


def test_serum2_preset_header_and_matching(tmp_path: Path) -> None:
    p = tmp_path / "DS_SG_bass_dancehall.SerumPreset"
    _write_fake_serumpreset(p, "DS_SG_bass_dancehall")
    meta = inspect_serum2_preset(p)
    assert meta["format"] == "serumpreset"
    assert meta["name"] == "DS_SG_bass_dancehall"
    assert meta["author"] == "Dropgun Samples"
    assert inspect_extra_preset(p)["format"] == "serumpreset"

    s1 = tmp_path / "DS_SG_135_bass_synth_dancehall_Bmin.wav"
    s2 = tmp_path / "DS_SG_drum_kick_massive.wav"
    pairs = match_presets_to_samples([p], [s1, s2])
    assert pairs and pairs[0]["matches"][0]["name"] == s1.name

    bad = tmp_path / "bad.SerumPreset"
    bad.write_bytes(b"NOT_XFER_JSON")
    with pytest.raises(ValueError, match="magic"):
        inspect_serum2_preset(bad)


def test_research_bible_gate_and_genre_blueprints() -> None:
    sg = get_genre_blueprint("speed_garage_dancehall")
    assert sg["bpm_range"] == [134, 138]
    assert sg["do_rules"] and sg["dont_rules"]

    bad = validate_research_brief({"genre": "speed_garage"})
    assert not bad["ready_to_produce"]

    bible = build_research_brief(
        genre="speed_garage",
        bpm_range=[135, 140],
        target_key="E minor",
        reference_artists=["NOTION", "Interplanetary Criminal", "Sammy Virji"],
        reference_tracks=["The Days Remix", "B.O.T.A.", "Shella Verse"],
        tutorial_sources=["https://example.com/t1", "https://example.com/t2"],
        do_rules=["+7 semitone Reese bass", "Swung 16th hats"],
        dont_rules=["NO jazz Rhodes on drops", "NO init saw patches"],
        max_loops=4,
    )
    assert bible["ready_to_produce"]
    chk = check_arrangement_against_bible(
        {"bpm": 124, "loop_count": 9, "layers": ["rhodes", "kick"], "kit_families_used": ["a", "b", "c", "d"]},
        bible,
    )
    codes = {v["code"] for v in chk["violations"]}
    assert {"BPM_OUT_OF_RANGE", "LOOP_BUDGET_EXCEEDED", "BANNED_ROLE_PRESENT", "INCOHERENT_KIT_COUNT"} <= codes


def test_harmony_check_catches_clash_and_passes_clean_fifth() -> None:
    clean = check_midi_harmony(
        {
            "bass": [{"pitch": 35, "start_time": 0.0, "duration": 1.0}],  # B1
            "lead": [{"pitch": 66, "start_time": 0.0, "duration": 1.0}],  # F#4 (+7 fifth!)
        },
        target_key="B minor",
    )
    assert clean["ok"] and clean["clash_count"] == 0 and clean["out_of_scale_count"] == 0

    clashed = check_midi_harmony(
        {
            "bass": [{"pitch": 60, "start_time": 0.0, "duration": 1.0}],  # C4
            "chords": [{"pitch": 61, "start_time": 0.0, "duration": 1.0}],  # C#4 minor 2nd + out of scale!
        },
        target_key="C major",
    )
    assert not clashed["ok"] and clashed["clash_count"] >= 1 and clashed["out_of_scale_count"] >= 1


def test_musical_qa_critic_and_diff_block_bad_audio() -> None:
    sr = 44100
    # Clean B minor triad (B3=246.94, D4=293.66, F#4=369.99)
    good = (_tone(246.94, 2.0, sr, 0.25) + _tone(293.66, 2.0, sr, 0.22) + _tone(369.99, 2.0, sr, 0.22))
    qa_ok = evaluate_musical_quality(good, sr, target_key="B minor")
    assert qa_ok["ok"] and qa_ok["key_alignment"] > 0.9

    # Dissonant out-of-key beating cluster (C4 + C#4 + F4 + F#4 against B minor)
    bad = _tone(261.63, 2.0, sr, 0.25) + _tone(277.18, 2.0, sr, 0.25) + _tone(349.23, 2.0, sr, 0.25) + _tone(369.99, 2.0, sr, 0.25)
    qa_bad = evaluate_musical_quality(
        bad, sr, target_key="B minor",
        audiobox_scores={"PQ": 4.2, "CE": 3.8},
        genre_match_margin=-0.12,
    )
    codes = {i["code"] for i in qa_bad["issues"]}
    assert {"KEY_CLASH", "LOW_PRODUCTION_QUALITY", "LOW_CONTENT_ENJOYMENT", "GENRE_DRIFT"} <= codes

    cr = critique_mix(bad, sr, target_key="B minor", target_lufs=-8.5, audiobox_scores={"PQ": 4.2, "CE": 3.8})
    assert any(p["defect"] == "KEY_CLASH" for p in cr["proposals"])

    hd = hear_diff(good, bad, sr)
    assert "roughness_delta" in hd and "smear_delta" in hd

    tl = build_section_timeline([{"name": "INTRO", "bars": 8}, {"name": "DROP 1", "bars": 16}])
    assert tl[0]["start_beat"] == 0.0 and tl[1]["start_beat"] == 32.0 and tl[1]["end_beat"] == 96.0


def test_p0_remote_script_regressions() -> None:
    from UltimateAbletonMCP.handlers_ext import ExtendedHandlersMixin
    from UltimateAbletonMCP.handlers_p1 import SAFE_LOM_CALL_METHODS

    assert "delete_clip" in SAFE_LOM_CALL_METHODS

    # Fake EQ Eight Filter Type A parameter that stays on 'Low Shelf' to verify readback assertion raises ValueError
    class _StubParam:
        def __init__(self) -> None:
            self.name = "1 Filter Type A"
            self.value = 2.0
            self.min = 0.0
            self.max = 7.0
            self.is_enabled = True
            self._labels = ["High Pass 48dB", "High Pass 12dB", "Low Shelf", "Bell", "Notch", "High Shelf", "Low Pass 12dB", "Low Pass 48dB"]

        def str_for_value(self, v: float) -> str:
            return self._labels[max(0, min(7, int(round(v))))]

    class _StubDev:
        name = "EQ Eight"
        parameters = [_StubParam()]

    class _FakeDisp(ExtendedHandlersMixin):
        def __init__(self) -> None:
            self.song = None
            self.app = None
            self.browser = None

        def _resolve_track_ext(self, params: dict[str, Any]) -> tuple[Any, str]:
            return object(), "track:0"

        def _resolve_device_ext(self, track: Any, params: dict[str, Any]) -> Any:
            return _StubDev()

        def _undo(self, fn: Any) -> Any:
            return fn()

    disp = _FakeDisp()
    with pytest.raises(ValueError, match="Could not parse|did not match"):
        disp.cmd_set_device_parameter_by_display({"track_index": 0, "device_index": 0, "values": {"1 Filter Type A": "No Such Filter"}})


def test_plugin_rack_accepts_serum2_states_xml_roundtrip(tmp_path: Path) -> None:
    from ultimate_ableton_mcp.offline.plugin_racks import write_plugin_rack_adg

    out = tmp_path / "test_s2.adg"
    write_plugin_rack_adg(
        out,
        "Serum 2",
        "0123456789ABCDEF0123456789ABCDEF",
        [1, 2, 3],
        rack_type="instrument",
        processor_state=b"XferJson\x00PROC_TEST",
        controller_state=b"XferJson\x00CTRL_TEST",
    )
    xml = gzip.decompress(out.read_bytes()).decode("utf-8")
    assert "ProcessorState" in xml and "ControllerState" in xml


def test_build_serum2_rack_with_preset_returns_path_dict(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from ultimate_ableton_mcp.offline import serum2_presets

    preset = tmp_path / "dummy.SerumPreset"
    preset.write_bytes(b"XferJson\x00")
    out_adg = tmp_path / "dummy_s2.adg"

    monkeypatch.setattr(
        serum2_presets,
        "build_live12_serum2_states",
        lambda *_a, **_kw: {
            "preset_name": "Dummy",
            "author": "Test",
            "product_version": "2.0.0",
            "processor_state": b"PROC",
            "controller_state": b"CTRL",
            "processor_bytes": 4,
            "controller_bytes": 4,
        },
    )
    res = serum2_presets.build_serum2_rack_with_preset(
        preset,
        out_adg,
        "0123456789ABCDEF0123456789ABCDEF",
        [1, 2],
    )
    assert res["path"] == str(out_adg)
    assert res["preset_name"] == "Dummy"
    assert res["processor_bytes"] == 4 and res["controller_bytes"] == 4
    assert out_adg.is_file()
