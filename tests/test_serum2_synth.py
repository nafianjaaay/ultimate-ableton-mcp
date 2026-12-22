"""Tests for deep Xfer Serum 2 (.SerumPreset) analysis, diff, audio-to-recipe, and authoring."""

from __future__ import annotations

import gzip
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from ultimate_ableton_mcp.offline.serum2_synth import (
    SERUM2_ARCHETYPES,
    analyze_serum2_preset,
    create_serum2_preset,
    diff_serum2_presets,
    recipe_from_audio,
    search_serum2_presets,
)

spl = pytest.importorskip("serum2_preset_loader")


def _write_synthetic_base_preset(path: Path) -> Path:
    hdr: dict[str, Any] = {
        "fileType": "SerumPreset",
        "hash": "",
        "presetAuthor": "Fixture",
        "presetDescription": "Synthetic base",
        "presetName": "Base",
        "product": "Serum2",
        "productVersion": "2.0.22",
        "tags": ["Wavetable"],
        "url": "https://xferrecords.com/",
        "vendor": "Xfer Records",
        "version": 8.0,
    }
    tree: dict[str, Any] = {
        "fileType": "SerumPreset",
        "product": "Serum2",
        "productVersion": "2.0.22",
        "version": 8.0,
        "Global0": {"plainParams": {}},
        "Oscillator0": {
            "plainParams": {"kParamUnison": 1.0, "kParamVolume": 0.7},
            "WTOsc0": {"flex": {}, "plainParams": "default", "relativePathToWT": "S2 Tables/Default Shapes.wav"},
        },
        "Oscillator1": {
            "plainParams": "default",
            "WTOsc1": {"flex": {}, "plainParams": "default", "relativePathToWT": "S2 Tables/Default Shapes.wav"},
        },
        "Oscillator2": {
            "plainParams": "default",
            "WTOsc2": {"flex": {}, "plainParams": "default", "relativePathToWT": "S2 Tables/Default Shapes.wav"},
        },
        "Oscillator3": {"plainParams": "default", "NoiseOsc3": {"plainParams": "default"}},
        "Oscillator4": {"plainParams": "default", "SubOsc4": {"plainParams": "default"}},
        "VoiceFilter0": {"plainParams": {"kParamEnable": 1.0, "kParamType": "MgL18", "kParamFreq": 0.5}},
        "VoiceFilter1": {"plainParams": "default"},
        "FXRack0": {"displayName": "", "plainParams": "default", "FX": []},
        "FXRack1": {"displayName": "", "plainParams": "default", "FX": []},
        "FXRack2": {"displayName": "", "plainParams": "default", "FX": []},
    }
    for i in range(4):
        tree[f"Env{i}"] = {"plainParams": "default"}
    for i in range(10):
        tree[f"LFO{i}"] = {"curveData": {}, "pathData": {}, "plainParams": "default"}
    for i in range(8):
        tree[f"Macro{i}"] = {"name": "", "plainParams": "default"}
    for i in range(64):
        tree[f"ModSlot{i}"] = {"plainParams": "default"}
    path.write_bytes(spl.encode_preset(hdr, tree))
    return path


def test_all_archetypes_roundtrip_and_vst3_validate(tmp_path: Path) -> None:
    base = _write_synthetic_base_preset(tmp_path / "base.SerumPreset")
    for arch in SERUM2_ARCHETYPES:
        out = tmp_path / f"{arch}.SerumPreset"
        res = create_serum2_preset(out, name=f"Test_{arch}", archetype=arch, base_preset_path=base)
        assert out.is_file()
        assert res["vst3_state_validated"] is True
        assert res["processor_bytes"] > 100 and res["controller_bytes"] > 100

        decoded = analyze_serum2_preset(out)
        assert decoded["metadata"]["name"] == f"Test_{arch}"
        assert decoded["profile"]["active_osc_count"] >= 1
        assert decoded["filters"], f"{arch} missing filter1"
        assert decoded["fx_chain"], f"{arch} missing fx_chain"
        assert decoded["profile"]["summary"]


def test_custom_recipe_override_and_diff(tmp_path: Path) -> None:
    base = _write_synthetic_base_preset(tmp_path / "base.SerumPreset")
    a_path = tmp_path / "sg_a.SerumPreset"
    b_path = tmp_path / "sg_b.SerumPreset"
    create_serum2_preset(a_path, name="SG_A", archetype="speed_garage_bass", base_preset_path=base)
    create_serum2_preset(
        b_path,
        name="SG_B",
        archetype="speed_garage_bass",
        recipe={
            "filter1": {"type": "MgL24", "cutoff": 0.28, "reso": 45.0, "drive": 52.0},
            "macros": {0: "SLAM"},
        },
        base_preset_path=base,
    )
    info_b = analyze_serum2_preset(b_path)
    assert info_b["filters"][0]["type"] == "MgL24"
    assert info_b["filters"][0]["reso"] == 45.0
    assert info_b["macros"][0]["name"] == "SLAM"
    assert any(m["source"] == "Macro 1 (SLAM)" for m in info_b["mod_matrix"])

    d = diff_serum2_presets(a_path, b_path)
    assert not d["identical_synthesis"]
    assert "filters" in d["changed_sections"]
    assert "macros" in d["changed_sections"]


def test_create_preset_exports_live12_adg_rack(tmp_path: Path) -> None:
    base = _write_synthetic_base_preset(tmp_path / "base.SerumPreset")
    out_p = tmp_path / "dancehall_gen.SerumPreset"
    out_adg = tmp_path / "dancehall_gen.adg"
    res = create_serum2_preset(
        out_p,
        name="Dancehall_Gen",
        archetype="dancehall_wobble_bass",
        base_preset_path=base,
        output_adg_path=out_adg,
        vst3_cid_hex="0123456789ABCDEF0123456789ABCDEF",
        parameter_ids=[1, 2, 3],
    )
    assert out_adg.is_file()
    assert res["adg_rack"]["preset_name"] == "Dancehall_Gen"
    xml = gzip.decompress(out_adg.read_bytes()).decode("utf-8")
    assert "ProcessorState" in xml and "ControllerState" in xml


def test_search_serum2_presets_filters_by_synthesis_attributes(tmp_path: Path) -> None:
    base = _write_synthetic_base_preset(tmp_path / "base.SerumPreset")
    create_serum2_preset(tmp_path / "bass.SerumPreset", name="Bass_SG", archetype="speed_garage_bass", base_preset_path=base)
    create_serum2_preset(tmp_path / "pad.SerumPreset", name="Pad_Warm", archetype="warm_pad", base_preset_path=base)
    create_serum2_preset(tmp_path / "acid.SerumPreset", name="Bass_Acid", archetype="acid_303_bass", base_preset_path=base)

    found = search_serum2_presets(tmp_path, filter_type="MgL18", require_sub=True, min_unison=5, fx_required="Distortion")
    names = [m["name"] for m in found["matches"]]
    assert "Bass_SG" in names
    assert "Pad_Warm" not in names
    assert "Bass_Acid" not in names


def test_recipe_from_audio_distinguishes_sub_bass_vs_slow_pad() -> None:
    sr = 44100
    t = np.linspace(0, 1.0, sr, endpoint=False)

    # Plucky mono sub bass at 55 Hz
    bass = np.sin(2 * np.pi * 55 * t) * np.exp(-t * 4.5)
    bass_rec = recipe_from_audio(bass, sr, hint_name="sub_bass")
    assert bass_rec["suggested_recipe"]["oscillators"]["Sub"]["enabled"] is True
    assert bass_rec["suggested_recipe"]["env1"]["attack"] < 0.03

    # Slow stereo pad chord
    env_pad = np.clip(t / 0.45, 0.0, 1.0)
    left = (np.sin(2 * np.pi * 220 * t) + 0.5 * np.sin(2 * np.pi * 440 * t)) * env_pad
    right = (np.sin(2 * np.pi * 221.5 * t) + 0.5 * np.sin(2 * np.pi * 443 * t)) * env_pad
    pad_rec = recipe_from_audio(np.stack([left, right], axis=1), sr, hint_name="stereo_pad")
    assert pad_rec["suggested_recipe"]["env1"]["attack"] >= 0.14
    assert pad_rec["suggested_recipe"]["archetype"] == "warm_pad"


def test_real_invalid_fx_and_source_fail_closed(tmp_path: Path) -> None:
    base = _write_synthetic_base_preset(tmp_path / "base.SerumPreset")
    with pytest.raises(ValueError, match="Unknown FX"):
        create_serum2_preset(tmp_path / "bad_fx.SerumPreset", name="Bad", recipe={"fx_chain": [{"type": "FXFake"}]}, base_preset_path=base)
    with pytest.raises(ValueError, match="Unknown modulation source"):
        create_serum2_preset(
            tmp_path / "bad_mod.SerumPreset",
            name="Bad",
            recipe={"mod_matrix": [{"source": "telepathy", "dest_module": "VoiceFilter", "dest_param": "kParamFreq", "amount": 10.0}]},
            base_preset_path=base,
        )


def test_chord_preset_with_high_unison_and_sub_not_misclassified_as_reese(tmp_path: Path) -> None:
    base = _write_synthetic_base_preset(tmp_path / "base.SerumPreset")
    out = tmp_path / "DS_SG_chords_best.SerumPreset"
    create_serum2_preset(
        out,
        name="DS_SG_chords_best",
        recipe={
            "oscillators": {
                "A": {"enabled": True, "unison": 9, "detune": 0.16, "width": 65.0},
                "Sub": {"enabled": True, "volume": 0.5},
            },
            "filter1": {"enabled": True, "type": "MgL18", "cutoff": 0.46, "reso": 12.0, "drive": 5.0},
            "env1": {"attack": 0.003, "decay": 0.4, "sustain": 0.3, "release": 0.1},
        },
        base_preset_path=base,
    )
    info = analyze_serum2_preset(out)
    assert info["profile"]["category"] == "chord_stab"
