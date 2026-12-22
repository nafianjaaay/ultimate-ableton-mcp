"""Tests for offline .als parse/diff/lint and VST3 .adg rack XML generation."""

from __future__ import annotations

import gzip
import xml.etree.ElementTree as ET
from pathlib import Path

from ultimate_ableton_mcp.offline import (
    build_plugin_rack_adg_xml,
    diff_als,
    lint_als,
    summarize_als,
    vst3_uid_to_int32_tuple,
)


def _write_fake_als(path: Path, tempo: float, track_names: list[str], sample_path: str = "C:/missing/kick.wav") -> None:
    tracks_xml = "".join(
        f"""
        <MidiTrack>
            <Name><EffectiveName Value="{name}"/></Name>
            <DeviceChain><DeviceChain><Devices>{'<Operator/>' if i == 0 else ''}</Devices></DeviceChain></DeviceChain>
            <SampleRef><FileRef><Path Value="{sample_path}"/></FileRef></SampleRef>
        </MidiTrack>"""
        for i, name in enumerate(track_names)
    )
    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
    <Ableton>
      <LiveSet>
        <MasterTrack><DeviceChain><Mixer><Tempo><Manual Value="{tempo}"/></Tempo></Mixer></DeviceChain></MasterTrack>
        <Tracks>{tracks_xml}</Tracks>
        <Scenes><Scene/><Scene/></Scenes>
      </LiveSet>
    </Ableton>"""
    path.write_bytes(gzip.compress(xml.encode("utf-8")))


def test_als_summarize_diff_and_lint(tmp_path: Path):
    a = tmp_path / "v1.als"
    b = tmp_path / "v2.als"
    _write_fake_als(a, 120.0, ["Drums", "MIDI 2"])
    _write_fake_als(b, 128.0, ["Drums", "MIDI 2", "Bass"])

    info = summarize_als(a)
    assert info["tempo"] == 120.0
    assert info["track_count"] == 2
    assert info["scene_count"] == 2
    assert len(info["missing_samples"]) == 1

    d = diff_als(a, b)
    assert d["tempo_delta"] == 8.0
    assert d["tracks_added"] == ["Bass"]

    lint = lint_als(a)
    codes = {i["code"] for i in lint["issues"]}
    assert {"MISSING_SAMPLE", "UNNAMED_TRACK", "EMPTY_DEVICE_CHAIN"}.issubset(codes)


def test_serum2_vst3_uid_conversion_and_adg_xml():
    # Ground-truth Serum 2 class ID -> big-endian signed int32 tuple documented by LiveBridge.
    uid = vst3_uid_to_int32_tuple("56534558667350736572756D20320000")
    assert uid == (1448297816, 1718833267, 1701999981, 540147712)

    adg_gz = build_plugin_rack_adg_xml(
        "Serum 2",
        "56534558667350736572756D20320000",
        [0, 2000003, 7000000],
        rack_type="instrument",
        macro_names=["Cutoff", "Drive"],
        macro_map={0: 0, 1: 1},
    )
    root = ET.fromstring(gzip.decompress(adg_gz))
    assert root.find("./GroupDevicePreset/Device/InstrumentGroupDevice") is not None
    assert root.find("./GroupDevicePreset/BranchPresets/InstrumentBranchPreset/ZoneSettings") is not None
    assert root.find("./GroupDevicePreset/BranchPresets/InstrumentBranchPreset/MixerPreset") is not None
    assert root.find("./GroupDevicePreset/PresetRef/AbletonDefaultPresetRef") is not None
    param_ids = [el.attrib["Value"] for el in root.findall(".//PluginParameterSettings/ParameterId")]
    assert param_ids == ["0", "2000003", "7000000"]
    macro_idxs = [el.attrib["Value"] for el in root.findall(".//PluginParameterSettings/MacroControlIndex")]
    assert macro_idxs == ["0", "1", "-1"]
    uid_fields = [root.find(f".//Vst3Preset/Uid/Fields.{i}").attrib["Value"] for i in range(4)]
    assert uid_fields == ["1448297816", "1718833267", "1701999981", "540147712"]
