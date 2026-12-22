"""Tests for symbolic-vs-acoustic sanity, loudness-matched hear_diff, critic loop, and spectrograms."""

from __future__ import annotations

import numpy as np

from ultimate_ableton_mcp.ears import (
    check_track_sanity,
    critique_mix,
    hear_diff,
    render_spectrogram_png,
)

SR = 48000


def _sine(freq: float, amp: float, seconds: float = 1.5) -> np.ndarray:
    t = np.arange(int(SR * seconds)) / SR
    return amp * np.sin(2.0 * np.pi * freq * t)


def test_sanity_catches_silent_track_with_midi():
    silence = np.zeros(SR, dtype=np.float64)
    res = check_track_sanity("Lead", [{"pitch": 64}], silence, SR)
    assert res["ok"] is False
    assert any(i["code"] == "SILENT_WITH_MIDI" for i in res["issues"])


def test_sanity_catches_high_register_bass():
    bright = _sine(2500.0, 0.4, seconds=1.0)
    res = check_track_sanity("Sub Bass", [{"pitch": 36}], bright, SR, expected_role="bass")
    assert res["ok"] is False
    assert any(i["code"] == "BASS_REGISTER_HIGH" for i in res["issues"])


def test_hear_diff_flags_regression_on_added_clipping():
    clean = _sine(440.0, 0.4, seconds=1.5)
    clipped = np.clip(_sine(440.0, 1.5, seconds=1.5), -1.0, 1.0)
    diff = hear_diff(clean, clipped, SR, loudness_match=True)
    assert diff["verdict"] == "revert"
    assert any(r["code"] == "NEW_CLIPPING" for r in diff["regressions"])


def test_hear_diff_detects_less_mud_improvement():
    muddy = _sine(320.0, 0.5, seconds=1.5) + _sine(900.0, 0.12, seconds=1.5)
    cleaner = _sine(320.0, 0.18, seconds=1.5) + _sine(900.0, 0.18, seconds=1.5)
    diff = hear_diff(muddy, cleaner, SR, loudness_match=True)
    assert any(im["code"] == "LESS_MUD" for im in diff["improvements"])
    assert diff["verdict"] == "improved"


def test_critic_respects_protected_tracks():
    kick = _sine(310.0, 0.4, seconds=1.5)
    pad = _sine(330.0, 0.35, seconds=1.5)
    master = np.clip((kick + pad) * 0.6, -1.0, 1.0)
    crit = critique_mix(master, SR, stems={"Kick": (kick, SR), "Pad": (pad, SR)}, protected_tracks=["Kick"])
    masking_props = [p for p in crit["proposals"] if p["defect"].startswith("MASKING_")]
    assert masking_props
    assert all(p["scope"] == "track:Pad" for p in masking_props)


def test_spectrogram_outputs_valid_png():
    png = render_spectrogram_png(_sine(440.0, 0.3, seconds=0.5), SR, title="Test")
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    assert len(png) > 5000
