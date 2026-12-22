"""Tests for deep start-to-end sample analysis and sample comparison."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import soundfile as sf

from ultimate_ableton_mcp.offline.sample_deep import compare_samples, inspect_sample_deep
from ultimate_ableton_mcp.offline.sample_indexer import analyze_sample_file


def _write_wav(path: Path, data: np.ndarray, sr: int = 44100) -> Path:
    sf.write(str(path), data.astype(np.float32), sr, subtype="PCM_24")
    return path


def test_kick_with_leading_silence_and_pitch_drop(tmp_path: Path) -> None:
    sr = 44100
    lead = np.zeros(int(sr * 0.04))  # 40 ms dead air
    t = np.linspace(0, 0.36, int(sr * 0.36), endpoint=False)
    # Pitch sweeps from 160 Hz down to 49 Hz (G1)
    freqs = 49.0 + 111.0 * np.exp(-t * 18.0)
    phase = 2 * np.pi * np.cumsum(freqs) / sr
    kick = np.sin(phase) * np.exp(-t * 7.5) * 0.9
    audio = np.concatenate([lead, kick])
    wav = _write_wav(tmp_path / "kick_drop.wav", audio, sr)

    rep = inspect_sample_deep(wav, num_segments=6, target_key="G minor")
    assert rep["envelope"]["leading_silence_ms"] >= 35.0
    assert rep["envelope"]["attack_ms"] < 20.0
    assert rep["pitch_and_key"]["pitch_trend"] == "dropping"
    assert rep["pitch_and_key"]["pitch_shift_st"] <= -2.5
    assert any("leading silence" in n.lower() for n in rep["mix_notes"])
    assert len(rep["timeline"]) == 6
    assert rep["classification"]["evolution_summary"]


def test_swelling_riser_detects_rising_energy_and_brightness(tmp_path: Path) -> None:
    sr = 44100
    dur = 2.0
    t = np.linspace(0, dur, int(sr * dur), endpoint=False)
    env = (t / dur) ** 2
    freqs = 200.0 + 3800.0 * (t / dur) ** 1.5
    phase = 2 * np.pi * np.cumsum(freqs) / sr
    wav = _write_wav(tmp_path / "fx_riser.wav", np.sin(phase) * env * 0.85, sr)

    rep = inspect_sample_deep(wav, num_segments=8)
    assert rep["spectrum"]["brightness_trend"] == "rising"
    assert rep["classification"]["shape_class"] == "swelling_riser"
    assert rep["timeline"][-1]["centroid_hz"] > rep["timeline"][0]["centroid_hz"] * 2.0


def test_multi_hit_loop_counts_hits_and_fixes_attack_ms(tmp_path: Path) -> None:
    sr = 44100
    buf = np.zeros(int(sr * 2.0))
    # 8 percussive hits spaced every 0.25s, with the LOUDEST hit at 1.5s
    hit_t = np.linspace(0, 0.08, int(sr * 0.08), endpoint=False)
    hit = np.sin(2 * np.pi * 180 * hit_t) * np.exp(-hit_t * 45.0)
    for idx in range(8):
        amp = 0.95 if idx == 6 else 0.55
        s = int(idx * 0.25 * sr)
        buf[s : s + hit.size] = hit * amp
    wav = _write_wav(tmp_path / "drum_loop_120.wav", buf, sr)

    rep = inspect_sample_deep(wav, num_segments=8)
    assert rep["rhythm"]["hit_count"] >= 6
    assert rep["classification"]["shape_class"] == "multi_hit_loop"
    assert rep["envelope"]["attack_ms"] < 25.0

    # Fast indexer must ALSO report true first-hit attack (< 30 ms), not 1500 ms!
    fast = analyze_sample_file(wav)
    assert fast["attack_ms"] < 30.0


def test_phasey_sub_and_abrupt_cut_mix_notes(tmp_path: Path) -> None:
    sr = 44100
    t = np.linspace(0, 0.504, int(sr * 0.504), endpoint=False)  # ends off zero-crossing
    sub_l = np.sin(2 * np.pi * 55 * t) * 0.8
    sub_r = -sub_l  # 180 deg inverted sub!
    wav = _write_wav(tmp_path / "phasey_sub.wav", np.stack([sub_l, sub_r], axis=1), sr)

    rep = inspect_sample_deep(wav)
    assert rep["loudness_and_phase"]["sub_phase_correlation"] < -0.9
    assert "phasey_sub" in rep["classification"]["timbre_tags"]
    assert any("bass mono" in n.lower() for n in rep["mix_notes"])
    assert rep["envelope"]["end_click_risk"] is True


def test_compare_samples_reports_deltas(tmp_path: Path) -> None:
    sr = 44100
    t = np.linspace(0, 0.4, int(sr * 0.4), endpoint=False)
    dark = _write_wav(tmp_path / "dark_sub.wav", np.sin(2 * np.pi * 55 * t) * 0.7, sr)
    bright = _write_wav(tmp_path / "bright_lead.wav", np.sin(2 * np.pi * 2200 * t) * 0.7, sr)

    cmp_rep = compare_samples(dark, bright)
    assert cmp_rep["deltas_b_minus_a"]["centroid_hz"] > 1500.0
    assert cmp_rep["sample_a"] == "dark_sub.wav"
    assert cmp_rep["sample_b"] == "bright_lead.wav"
