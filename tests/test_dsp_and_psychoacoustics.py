"""Ground-truth synthetic audio tests for Layer 1 DSP, Layer 2 psychoacoustics, timeline, and room sim."""

from __future__ import annotations

import numpy as np

from ultimate_ableton_mcp.ears import (
    analyze_audio,
    build_bar_timeline,
    detect_stem_masking,
    hz_to_bark,
    hz_to_erb_rate,
    integrated_lufs,
    psychoacoustic_profile,
    simulate_translation,
    sub_phase_correlation,
)

SR = 48000


def _sine(freq: float, amp: float, seconds: float = 2.0) -> np.ndarray:
    t = np.arange(int(SR * seconds)) / SR
    return amp * np.sin(2.0 * np.pi * freq * t)


def test_bs1770_reference_sine_loudness():
    # A 1 kHz stereo sine at -20 dBFS RMS (amp = 0.1 * sqrt(2)) measures ~ -17.0 LUFS stereo (or ~ -20.0 mono).
    mono = _sine(1000.0, 0.1 * np.sqrt(2.0), seconds=2.0)
    lufs = integrated_lufs(mono[:, None], SR)
    assert abs(lufs - (-20.0)) < 0.8


def test_clipping_and_true_peak_alert():
    wave = _sine(440.0, 1.35, seconds=1.0)
    clipped = np.clip(wave, -1.0, 1.0)
    stats = analyze_audio(clipped, SR)
    codes = {a["code"] for a in stats["alerts"]}
    assert "CLIPPING" in codes
    assert stats["clipped_samples"] > 0


def test_sub_phase_cancellation_detected():
    sub = _sine(70.0, 0.5, seconds=1.5)
    inverted_stereo = np.column_stack([sub, -sub])
    corr = sub_phase_correlation(inverted_stereo, SR)
    assert corr < -0.9
    stats = analyze_audio(inverted_stereo, SR)
    assert any(a["code"] == "SUB_PHASE_CANCEL" for a in stats["alerts"])
    trans = simulate_translation(inverted_stereo, SR)
    assert any(w["target"] == "club_mono" for w in trans["warnings"])


def test_bark_and_erb_monotonic_and_known_anchors():
    assert hz_to_bark(1000.0) > 8.0 and hz_to_bark(1000.0) < 9.0
    assert hz_to_erb_rate(1000.0) > 15.0 and hz_to_erb_rate(1000.0) < 16.0
    assert hz_to_bark(4000.0) > hz_to_bark(500.0)


def test_psychoacoustic_profile_distinguishes_dark_vs_bright():
    dark = _sine(180.0, 0.4, seconds=1.0)
    bright = _sine(5500.0, 0.4, seconds=1.0)
    pd = psychoacoustic_profile(dark, SR)
    pb = psychoacoustic_profile(bright, SR)
    assert pb["sharpness_proxy"] > pd["sharpness_proxy"]
    assert pb["evidence"] == "[HEURISTIC]"


def test_stem_masking_detects_competing_low_mids():
    bass = _sine(320.0, 0.35, seconds=2.0)
    pad = _sine(340.0, 0.32, seconds=2.0)
    hat = _sine(9000.0, 0.2, seconds=2.0)
    rep = detect_stem_masking({"bass": (bass, SR), "pad": (pad, SR), "hat": (hat, SR)})
    assert rep["clashes"]
    top = rep["clashes"][0]
    assert set(top["stems"]) == {"bass", "pad"}
    assert top["band"] == "low_mids"
    assert top["collision_ratio"] > 0.8


def test_bar_timeline_detects_drop_energy_jump():
    bpm = 120.0
    bar_s = 2.0
    quiet = _sine(220.0, 0.08, seconds=bar_s * 2)
    loud = _sine(110.0, 0.6, seconds=bar_s * 2)
    song = np.concatenate([quiet, loud])
    tl = build_bar_timeline(song, SR, bpm=bpm, beats_per_bar=4)
    assert tl["bar_count"] == 4
    assert tl["largest_energy_jump"]["from_bar"] == 2
    assert tl["largest_energy_jump"]["to_bar"] == 3
    assert tl["largest_energy_jump"]["delta_db"] > 12.0


def test_phone_translation_warns_sub_only_mix():
    sub_only = _sine(55.0, 0.6, seconds=1.5)
    trans = simulate_translation(sub_only, SR)
    assert trans["targets"]["phone_speaker"]["loss_vs_full_db"] < -15.0
    assert any(w["target"] == "phone_speaker" for w in trans["warnings"])
