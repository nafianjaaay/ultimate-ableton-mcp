"""Tests for music theory, bar|beat codec round-trip, generators, and Turkish makam .ascl."""

from __future__ import annotations

from ultimate_ableton_mcp.music import (
    decode_clip_notation,
    detect_key_from_notes,
    encode_clip_notation,
    euclidean_pattern,
    export_makam_ascl,
    generate_bassline,
    generate_chord_progression,
    generate_drum_pattern,
    humanize_notes,
    scale_pitches,
    voice_lead_chord,
)


def test_bar_beat_notation_round_trip():
    notes = [
        {"pitch": 36, "start_time": 0.0, "duration": 0.25, "velocity": 110, "probability": 1.0, "mute": False},
        {"pitch": 42, "start_time": 4.5, "duration": 0.15, "velocity": 80, "probability": 0.65, "mute": True},
    ]
    text = encode_clip_notation(notes, beats_per_bar=4)
    decoded = decode_clip_notation(text, beats_per_bar=4)
    assert len(decoded) == 2
    assert decoded[0]["pitch"] == 36 and decoded[0]["start_time"] == 0.0
    assert decoded[1]["pitch"] == 42 and decoded[1]["start_time"] == 4.5
    assert decoded[1]["probability"] == 0.65 and decoded[1]["mute"] is True


def test_euclidean_pattern_pulse_count():
    pat = euclidean_pattern(5, 16)
    assert len(pat) == 16
    assert sum(pat) == 5


def test_drum_chord_bass_generators_and_humanize():
    drums = generate_drum_pattern("house", bars=2)
    assert any(n["pitch"] == 36 for n in drums)
    chords = generate_chord_progression(["Am7", "Fmaj7", "Cmaj7", "G7"], voice_lead=True)
    assert len(chords) == 16
    bass = generate_bassline(["Am7", "Fmaj7"], style="offbeat")
    assert len(bass) == 8
    hum = humanize_notes(drums, timing_jitter=0.01, velocity_jitter=5.0, seed=1)
    assert len(hum) == len(drums)


def test_voice_leading_reduces_jump():
    c1 = [60, 64, 67]  # C major
    c2_raw = [65, 69, 72]  # F major root pos
    c2_vl = voice_lead_chord(c1, c2_raw, low=55, high=75)
    assert sum(abs(a - b) for a, b in zip(sorted(c1), c2_vl, strict=True)) <= sum(abs(a - b) for a, b in zip(sorted(c1), c2_raw, strict=True))


def test_key_detection_and_makam_ascl():
    a_min = [{"pitch": p, "duration": 1.0} for p in scale_pitches("A", "minor", octave=3)]
    det = detect_key_from_notes(a_min)
    assert det["root"] == "A"

    ascl = export_makam_ascl("hicaz", reference_hz=440.0)
    assert "Makam Hicaz" in ascl
    assert "1200.0000" in ascl
    assert "!@ABL REFERENCE_PITCH" in ascl
