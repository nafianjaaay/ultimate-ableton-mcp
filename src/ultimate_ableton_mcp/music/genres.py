"""Genre arrangement blueprints and native Live 12 synth/FX starting patches."""

from __future__ import annotations

from typing import Any

GENRE_BLUEPRINTS: dict[str, dict[str, Any]] = {
    "house": {
        "bpm_range": [120, 128],
        "key_hint": "A minor",
        "swing": 0.14,
        "target_lufs": -9.0,
        "drums": "four_on_floor",
        "sections": [
            {"name": "Intro", "bars": 8, "layers": ["kick", "hat"]},
            {"name": "Build", "bars": 8, "layers": ["kick", "hat", "bass", "pad"]},
            {"name": "Drop", "bars": 16, "layers": ["kick", "hat", "clap", "bass", "pad", "lead"]},
            {"name": "Break", "bars": 8, "layers": ["pad", "lead"]},
            {"name": "Drop 2", "bars": 16, "layers": ["kick", "hat", "clap", "bass", "pad", "lead"]},
            {"name": "Outro", "bars": 8, "layers": ["kick", "hat"]},
        ],
    },
    "techno": {
        "bpm_range": [128, 138],
        "key_hint": "F minor",
        "swing": 0.08,
        "target_lufs": -8.5,
        "drums": "four_on_floor",
        "sections": [
            {"name": "Intro", "bars": 16, "layers": ["kick", "rumble"]},
            {"name": "Tension", "bars": 16, "layers": ["kick", "rumble", "hat", "perc"]},
            {"name": "Peak", "bars": 16, "layers": ["kick", "rumble", "hat", "perc", "stab", "acid"]},
            {"name": "Break", "bars": 8, "layers": ["pad", "fx"]},
            {"name": "Peak 2", "bars": 16, "layers": ["kick", "rumble", "hat", "perc", "stab", "acid"]},
            {"name": "Outro", "bars": 8, "layers": ["kick", "hat"]},
        ],
    },
    "lofi": {
        "bpm_range": [72, 88],
        "key_hint": "F major",
        "swing": 0.32,
        "target_lufs": -14.0,
        "drums": "boom_bap",
        "sections": [
            {"name": "Intro", "bars": 4, "layers": ["rhodes", "vinyl"]},
            {"name": "Verse A", "bars": 8, "layers": ["drums", "bass", "rhodes", "vinyl"]},
            {"name": "Verse B", "bars": 8, "layers": ["drums", "bass", "rhodes", "guitar", "vinyl"]},
            {"name": "Bridge", "bars": 4, "layers": ["rhodes", "vinyl"]},
            {"name": "Outro", "bars": 4, "layers": ["rhodes", "vinyl"]},
        ],
    },
    "trap": {
        "bpm_range": [132, 156],
        "key_hint": "D minor",
        "swing": 0.05,
        "target_lufs": -9.5,
        "drums": "trap",
        "sections": [
            {"name": "Intro", "bars": 8, "layers": ["melody", "pad"]},
            {"name": "Hook", "bars": 8, "layers": ["808", "snare", "hats", "melody"]},
            {"name": "Verse", "bars": 16, "layers": ["808", "snare", "hats", "melody"]},
            {"name": "Hook 2", "bars": 8, "layers": ["808", "snare", "hats", "melody", "counter"]},
            {"name": "Outro", "bars": 8, "layers": ["melody", "pad"]},
        ],
    },
    "dnb": {
        "bpm_range": [170, 176],
        "key_hint": "E minor",
        "swing": 0.06,
        "target_lufs": -7.5,
        "drums": "dnb",
        "sections": [
            {"name": "Intro", "bars": 16, "layers": ["pad", "atmos", "hat"]},
            {"name": "Build", "bars": 8, "layers": ["pad", "riser", "snare_roll"]},
            {"name": "Drop", "bars": 16, "layers": ["breakbeat", "reese_bass", "sub", "stab"]},
            {"name": "Breakdown", "bars": 8, "layers": ["pad", "vocal"]},
            {"name": "Drop 2", "bars": 16, "layers": ["breakbeat", "reese_bass", "sub", "lead"]},
            {"name": "Outro", "bars": 8, "layers": ["hat", "pad"]},
        ],
    },
    "afrobeat": {
        "bpm_range": [98, 114],
        "key_hint": "G major",
        "swing": 0.24,
        "target_lufs": -11.0,
        "drums": "afrobeat",
        "sections": [
            {"name": "Intro", "bars": 8, "layers": ["shaker", "keys"]},
            {"name": "Verse", "bars": 8, "layers": ["kick", "rim", "shaker", "bass", "keys"]},
            {"name": "Chorus", "bars": 8, "layers": ["kick", "rim", "shaker", "conga", "bass", "keys", "lead"]},
            {"name": "Verse 2", "bars": 8, "layers": ["kick", "rim", "shaker", "bass", "keys"]},
            {"name": "Chorus 2", "bars": 8, "layers": ["kick", "rim", "shaker", "conga", "bass", "keys", "lead"]},
            {"name": "Outro", "bars": 4, "layers": ["shaker", "keys"]},
        ],
    },
    "synthwave": {
        "bpm_range": [92, 118],
        "key_hint": "C minor",
        "swing": 0.04,
        "target_lufs": -11.5,
        "drums": "four_on_floor",
        "sections": [
            {"name": "Intro", "bars": 8, "layers": ["arp", "pad"]},
            {"name": "Verse", "bars": 8, "layers": ["drums", "bass_pulse", "arp", "pad"]},
            {"name": "Chorus", "bars": 16, "layers": ["drums", "bass_pulse", "arp", "pad", "lead"]},
            {"name": "Bridge", "bars": 8, "layers": ["pad", "arp"]},
            {"name": "Outro", "bars": 8, "layers": ["arp", "pad"]},
        ],
    },
    "boom_bap": {
        "bpm_range": [86, 98],
        "key_hint": "Bb minor",
        "swing": 0.36,
        "target_lufs": -11.0,
        "drums": "boom_bap",
        "sections": [
            {"name": "Intro", "bars": 4, "layers": ["sample", "hat"]},
            {"name": "Verse 1", "bars": 16, "layers": ["kick", "snare", "hat", "bass", "sample"]},
            {"name": "Hook", "bars": 8, "layers": ["kick", "snare", "hat", "bass", "sample", "horn"]},
            {"name": "Verse 2", "bars": 16, "layers": ["kick", "snare", "hat", "bass", "sample"]},
            {"name": "Outro", "bars": 4, "layers": ["sample"]},
        ],
    },
    "speed_garage": {
        "bpm_range": [135, 140],
        "key_hint": "E minor",
        "swing": 0.24,
        "target_lufs": -8.2,
        "drums": "four_on_floor",
        "reference_artists": ["NOTION", "Interplanetary Criminal", "Sammy Virji", "Oppidan"],
        "do_rules": [
            "Punchy saturated 4x4 kick with 2-step skip turnarounds every 8 bars.",
            "Aggressive Reese/warp/sub bassline with +7 semitone fifth tension, 16th stutters, and slides.",
            "Swung 16th hi-hats (Swing 16ths 60-66%) and choppy pitched vocal hooks.",
        ],
        "dont_rules": [
            "NO soulful jazz Rhodes or warm deep-house pads comping across drops.",
            "NO generic init sawtooth patches standing in for real presets.",
            "NO mixing >2 unrelated construction-kit families blindly.",
        ],
        "sections": [
            {"name": "Intro", "bars": 8, "layers": ["kick_hp", "hat", "atmos", "vocal_tease"]},
            {"name": "Build 1", "bars": 8, "layers": ["kick", "snare_roll", "riser", "vocal_radio"]},
            {"name": "Drop 1", "bars": 24, "layers": ["kick", "clap", "hats", "reese_bass", "sub", "vocal_chop", "stab"]},
            {"name": "Break", "bars": 16, "layers": ["vocal", "atmos", "filtered_bass"]},
            {"name": "Build 2", "bars": 8, "layers": ["kick", "snare_roll", "riser", "backspin", "gunshot"]},
            {"name": "Drop 2", "bars": 24, "layers": ["kick", "clap", "hats", "reese_bass", "sub", "lead", "vocal_chop"]},
            {"name": "Outro", "bars": 8, "layers": ["kick", "clap", "hat"]},
        ],
    },
    "speed_garage_dancehall": {
        "bpm_range": [134, 138],
        "key_hint": "B minor",
        "swing": 0.22,
        "target_lufs": -8.0,
        "drums": "four_on_floor",
        "reference_artists": ["NOTION", "Ian Asher", "Sammy Virji", "Conducta"],
        "do_rules": [
            "Layer subtle dembow 3-3-2 rim/pluck syncopation over hard 4x4 Speed Garage drums.",
            "Lock bassline, pluck stabs, and vocal chops tightly to the same minor key (+7 fifth jumps).",
            "Keep sub below 120 Hz mono and heavy sidechain pump on mid-bass and stabs.",
        ],
        "dont_rules": [
            "NO jazz Rhodes or un-synced lush house pads on drops.",
            "NO pitch-shifting tonal vocals > +/-2 semitones without auditioning.",
        ],
        "sections": [
            {"name": "Intro", "bars": 8, "layers": ["kick_hp", "hat", "dh_pluck", "vocal_tease"]},
            {"name": "Build 1", "bars": 8, "layers": ["kick", "snare_roll", "riser", "vocal_radio"]},
            {"name": "Drop 1", "bars": 24, "layers": ["kick", "clap_dembow", "hats", "dh_bass", "dh_pluck", "vocal_chop"]},
            {"name": "Break", "bars": 16, "layers": ["dh_chords", "vocal", "shaker"]},
            {"name": "Build 2", "bars": 8, "layers": ["kick", "snare_roll", "riser", "backspin", "gunshot"]},
            {"name": "Drop 2", "bars": 24, "layers": ["kick", "clap_dembow", "hats", "dh_bass", "dh_lead", "vocal_chop"]},
            {"name": "Outro", "bars": 8, "layers": ["kick", "clap", "hat"]},
        ],
    },
    "ukg": {
        "bpm_range": [130, 136],
        "key_hint": "F minor",
        "swing": 0.30,
        "target_lufs": -8.8,
        "drums": "four_on_floor",
        "reference_artists": ["Sammy Virji", "MJ Cole", "Conducta", "El-B"],
        "do_rules": ["Swung 16th MPC 60-66% groove on hats and ghost snares.", "Tight organ/FM bass answering the kick."],
        "dont_rules": ["NO un-swung quantized straight 16ths."],
        "sections": [
            {"name": "Intro", "bars": 8, "layers": ["hat", "chords", "vocal"]},
            {"name": "Drop 1", "bars": 16, "layers": ["kick", "clap", "hats", "bass", "chords", "vocal"]},
            {"name": "Break", "bars": 8, "layers": ["chords", "vocal"]},
            {"name": "Drop 2", "bars": 16, "layers": ["kick", "clap", "hats", "bass", "lead", "vocal"]},
            {"name": "Outro", "bars": 8, "layers": ["kick", "hat"]},
        ],
    },
}

LIVE12_SYNTH_PRESETS: dict[str, dict[str, Any]] = {
    "drift_warm_pad": {
        "device": "Drift",
        "role": "pad",
        "params": {"LP Freq": "950 Hz", "LP Res": "18 %", "Amp Attack": "650 ms", "Amp Release": "1800 ms", "Drift": "45 %"},
    },
    "meld_metallic_lead": {
        "device": "Meld",
        "role": "lead",
        "params": {"Voice A Volume": "0 dB", "Filter Freq": "2400 Hz", "Env Attack": "12 ms"},
    },
    "roar_drum_glue": {
        "device": "Roar",
        "role": "drums",
        "params": {"Routing": "Parallel", "Drive": "6.0 dB", "Dry/Wet": "28 %", "Feedback": "8 %"},
    },
    "wavetable_reese": {
        "device": "Wavetable",
        "role": "bass",
        "params": {"Filter 1 Freq": "320 Hz", "Filter 1 Res": "22 %", "Unison Mode": "Shimmer", "Unison Amount": "38 %"},
    },
    "operator_fm_sub": {
        "device": "Operator",
        "role": "sub",
        "params": {"A Coarse": 1, "B Level": "-18 dB", "Filter Freq": "240 Hz", "Time": "0 %"},
    },
    "hybrid_reverb_hall": {
        "device": "Hybrid Reverb",
        "role": "return",
        "params": {"Decay": "3.2 s", "Pre-Delay": "28 ms", "Dry/Wet": "100 %", "Low Cut": "180 Hz"},
    },
    "spectral_time_wash": {
        "device": "Spectral Time",
        "role": "fx",
        "params": {"Dry/Wet": "35 %", "Feedback": "42 %", "Tilt": "-12 %"},
    },
    "granulator_texture": {
        "device": "Granulator III",
        "role": "texture",
        "params": {"Grain Size": "120 ms", "Spray": "25 %", "Filter Freq": "1800 Hz"},
    },
}


def get_genre_blueprint(genre: str) -> dict[str, Any]:
    key = genre.strip().lower().replace("-", "_").replace(" ", "_")
    if key not in GENRE_BLUEPRINTS:
        raise ValueError(f"Unknown genre '{genre}'. Available: {sorted(GENRE_BLUEPRINTS.keys())}")
    return {"genre": key, **GENRE_BLUEPRINTS[key]}


def list_live12_synth_presets() -> dict[str, str]:
    return {k: f"{v['device']} ({v['role']})" for k, v in LIVE12_SYNTH_PRESETS.items()}
