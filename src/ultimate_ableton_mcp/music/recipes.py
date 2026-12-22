"""Ready-made native Ableton Live 12 device chains for mixing, sound design, and mastering."""

from __future__ import annotations

from typing import Any

# Glue Compressor stepped controls as raw LOM values.
GLUE_ATTACK_MS = {0.01: 0.0, 0.1: 1.0, 0.3: 2.0, 1: 3.0, 3: 4.0, 10: 5.0, 30: 6.0}
GLUE_RELEASE_S = {0.1: 0.0, 0.2: 1.0, 0.4: 2.0, 0.6: 3.0, 0.8: 4.0, 1.2: 5.0, "auto": 6.0}
GLUE_RATIO = {2: 0.0, 4: 1.0, 10: 2.0}

DEVICE_CHAINS: dict[str, dict[str, Any]] = {
    "vocal": {
        "description": "Lead vocal: low cut, mud dip, compression, subtle saturation, air shelf.",
        "devices": [
            ("EQ Eight", {"1 Filter Type A": "High Pass 48dB", "1 Frequency A": "90 Hz", "2 Frequency A": "300 Hz", "2 Gain A": "-2 dB", "4 Frequency A": "10 kHz", "4 Gain A": "2 dB"}),
            ("Compressor", {"Threshold": "-20 dB", "Ratio": "3", "Attack": "5 ms", "Release": "60 ms", "Output Gain": "3 dB"}),
            ("Saturator", {"Type": "Soft Sine", "Drive": "3 dB", "Dry/Wet": "25 %"}),
        ],
    },
    "drum_bus": {
        "description": "Drum bus: weight and transient snap followed by parallel glue compression.",
        "devices": [
            ("Drum Buss", {"Drive": "20 %", "Crunch": "10 %", "Transients": "0.2"}),
            ("Glue Compressor", {"Threshold": "-12 dB", "Ratio": GLUE_RATIO[4], "Attack": GLUE_ATTACK_MS[10], "Release": GLUE_RELEASE_S[0.2], "Makeup": "2 dB", "Dry/Wet": "70 %"}),
        ],
    },
    "bass": {
        "description": "Bass: sub cleanup, low-mid carve, steady compression, harmonics, mono lows.",
        "devices": [
            ("EQ Eight", {"1 Filter Type A": "High Pass 12dB", "1 Frequency A": "30 Hz", "2 Frequency A": "250 Hz", "2 Gain A": "-2 dB"}),
            ("Compressor", {"Threshold": "-18 dB", "Ratio": "4", "Attack": "10 ms", "Release": "100 ms", "Output Gain": "2 dB"}),
            ("Saturator", {"Type": "Soft Sine", "Drive": "4 dB", "Dry/Wet": "30 %"}),
            ("Utility", {"Bass Mono": "On", "Bass Freq": "120 Hz"}),
        ],
    },
    "pad": {
        "description": "Pad: clear low end, gentle width, chorus, and long space.",
        "devices": [
            ("EQ Eight", {"1 Filter Type A": "High Pass 48dB", "1 Frequency A": "150 Hz"}),
            ("Chorus-Ensemble", {"Dry/Wet": "25 %"}),
            ("Reverb", {"Decay Time": "3.5 s", "Dry/Wet": "30 %"}),
            ("Utility", {"Stereo Width": "120 %"}),
        ],
    },
    "lead": {
        "description": "Lead synth: clean lows, presence lift, compression, dotted delay.",
        "devices": [
            ("EQ Eight", {"1 Filter Type A": "High Pass 12dB", "1 Frequency A": "160 Hz", "3 Frequency A": "3 kHz", "3 Gain A": "2 dB"}),
            ("Compressor", {"Threshold": "-16 dB", "Ratio": "3", "Attack": "8 ms", "Release": "80 ms"}),
            ("Delay", {"Dry/Wet": "20 %", "Feedback": "35 %"}),
        ],
    },
    "master": {
        "description": "Streaming master bus: subsonic cut, 2:1 glue, mono below 120 Hz, true-peak limiter at -1 dBTP.",
        "devices": [
            ("EQ Eight", {"1 Filter Type A": "High Pass 12dB", "1 Frequency A": "25 Hz"}),
            ("Glue Compressor", {"Threshold": "-6 dB", "Ratio": GLUE_RATIO[2], "Attack": GLUE_ATTACK_MS[10], "Release": GLUE_RELEASE_S["auto"], "Makeup": "1 dB"}),
            ("Utility", {"Bass Mono": "On", "Bass Freq": "120 Hz"}),
            ("Limiter", {"Mode": "True Peak", "Ceiling": "-1 dB"}),
        ],
    },
    "master_club": {
        "description": "Club master bus: tighter low end, multiband control, true-peak ceiling at -0.3 dBTP.",
        "devices": [
            ("EQ Eight", {"1 Filter Type A": "High Pass 48dB", "1 Frequency A": "28 Hz"}),
            ("Glue Compressor", {"Threshold": "-8 dB", "Ratio": GLUE_RATIO[4], "Attack": GLUE_ATTACK_MS[3], "Release": GLUE_RELEASE_S[0.2], "Makeup": "2 dB"}),
            ("Utility", {"Bass Mono": "On", "Bass Freq": "140 Hz"}),
            ("Limiter", {"Mode": "True Peak", "Ceiling": "-0.3 dB"}),
        ],
    },
    "sidechain_duck": {
        "description": "Sidechain ducker triggered by another track (pair with set_sidechain_source).",
        "needs_sidechain": True,
        "devices": [
            ("Compressor", {"S/C On": "On", "Threshold": "-30 dB", "Ratio": "8", "Attack": "1 ms", "Release": "150 ms"}),
        ],
    },
}


def list_device_chains() -> dict[str, str]:
    return {name: spec["description"] for name, spec in DEVICE_CHAINS.items()}
