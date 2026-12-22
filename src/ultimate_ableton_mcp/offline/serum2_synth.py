"""Deep Xfer Serum 2 (.SerumPreset) synthesis analyzer, diff, audio-to-recipe, and patch creator.

All binary I/O delegates to MIT-licensed ``serum2-preset-loader`` (optional extra ``[serum2]``).
Generated patches are validated by full decode round-trip plus VST3 processor/controller state
conversion so Serum 2 never falls back to Init or crashes on invalid FX type indices.
"""

from __future__ import annotations

import copy
import math
from pathlib import Path
from typing import Any

import numpy as np

# Verified from serum2_preset_loader.converter._FX_PARAM_COUNTS (0..15).
FX_TYPE_TO_NAME: dict[int, str] = {
    0: "FXDistortion",
    1: "FXFlanger",
    2: "FXPhaser",
    3: "FXChorus",
    4: "FXDelay",
    5: "FXComp",
    6: "FXReverb",
    7: "FXEQ",
    8: "FXFilter",
    9: "FXHyperD",
    10: "FXBode",
    11: "FXConv",
    12: "FXUtils",
    13: "FXSplit",
    14: "FXSplit3",
    15: "FXSplitMS",
}
FX_NAME_TO_TYPE: dict[str, int] = {v: k for k, v in FX_TYPE_TO_NAME.items()}

# Confirmed IDs from Serum 2.0.22/2.1.5 saved presets (1, 3, 6-9, 16, 17, 25-32).
# Positional IDs (2, 4, 5, 10-15) are clearly marked with '~' so callers never confuse confidence.
MOD_SOURCE_NAMES: dict[int, str] = {
    1: "Mod Wheel",
    2: "ENV 1~",
    3: "ENV 2",
    4: "ENV 3~",
    5: "ENV 4~",
    6: "LFO 1",
    7: "LFO 2",
    8: "LFO 3",
    9: "LFO 4",
    10: "LFO 5~",
    11: "LFO 6~",
    12: "LFO 7~",
    13: "LFO 8~",
    14: "LFO 9~",
    15: "LFO 10~",
    16: "Velocity",
    17: "Note",
    25: "Macro 1",
    26: "Macro 2",
    27: "Macro 3",
    28: "Macro 4",
    29: "Macro 5",
    30: "Macro 6",
    31: "Macro 7",
    32: "Macro 8",
}

MOD_SOURCE_ALIASES: dict[str, int] = {
    "mod_wheel": 1,
    "modwheel": 1,
    "env1": 2,
    "env2": 3,
    "env3": 4,
    "env4": 5,
    "lfo1": 6,
    "lfo2": 7,
    "lfo3": 8,
    "lfo4": 9,
    "lfo5": 10,
    "lfo6": 11,
    "lfo7": 12,
    "lfo8": 13,
    "lfo9": 14,
    "lfo10": 15,
    "velocity": 16,
    "vel": 16,
    "note": 17,
    "macro1": 25,
    "macro2": 26,
    "macro3": 27,
    "macro4": 28,
    "macro5": 29,
    "macro6": 30,
    "macro7": 31,
    "macro8": 32,
}

_VALID_DEST_MODULES = frozenset({
    "Oscillator",
    "WTOsc",
    "SampleOsc",
    "MultiSampleOsc",
    "GranularOsc",
    "SpectralOsc",
    "NoiseOsc",
    "SubOsc",
    "VoiceFilter",
    "Env",
    "LFO",
    "Macro",
    "Global",
    "Arp",
    "LFOPointModBus",
    *FX_NAME_TO_TYPE.keys(),
})

_DEFAULT_XFER_ROOTS = (
    Path.home() / "OneDrive" / "Documents" / "Xfer" / "Serum 2 Presets",
    Path.home() / "Documents" / "Xfer" / "Serum 2 Presets",
)

# Built-in synthesis archetypes grounded in measured Dropgun/Factory Serum 2 parameter ranges.
SERUM2_ARCHETYPES: dict[str, dict[str, Any]] = {
    "speed_garage_bass": {
        "description": "Punchy driven Speed Garage bass with unison fifth layer, sub, MgL18 filter pluck, and OPEN macro",
        "tags": ["Bass", "Wavetable", "Speed Garage", "Mono"],
        "oscillators": {
            "A": {"enabled": True, "wavetable": "S2 Tables/Default Shapes.wav", "volume": 0.62, "unison": 7, "detune": 0.16, "width": 20.0},
            "B": {"enabled": True, "wavetable": "S2 Tables/Default Shapes.wav", "volume": 0.34, "octave": 1, "pitch": 7, "fine": 14.0, "unison": 1},
            "Sub": {"enabled": True, "volume": 0.95},
        },
        "filter1": {"enabled": True, "type": "MgL18", "cutoff": 0.38, "reso": 20.0, "drive": 38.0, "keytrack": 1.0},
        "env1": {"attack": 0.0, "decay": 0.58, "sustain": 0.25, "release": 0.07},
        "env2": {"attack": 0.0, "decay": 0.32, "sustain": 0.0, "release": 0.08},
        "macros": {0: "OPEN", 1: "DRIVE", 2: "DETUNE"},
        "mod_matrix": [
            {"source": "env2", "dest_module": "VoiceFilter", "dest_id": 0, "dest_param": "kParamFreq", "amount": 32.0},
            {"source": "macro1", "dest_module": "VoiceFilter", "dest_id": 0, "dest_param": "kParamFreq", "amount": 55.0},
            {"source": "macro2", "dest_module": "FXDistortion", "dest_id": 0, "dest_param": "kParamWet", "amount": 45.0},
            {"source": "macro3", "dest_module": "Oscillator", "dest_id": 0, "dest_param": "kParamDetune", "amount": 28.0},
        ],
        "fx_chain": [
            {"type": "FXDistortion", "params": {"kParamMode": "kAsym", "kParamDrive": 20.0, "kParamWet": 32.0}},
            {"type": "FXComp", "params": {"kParamMultiband": 1.0, "kParamWet": 25.0, "kParamMakeup": 2.5}},
            {"type": "FXUtils", "params": {"kParamEnable": 1.0, "kParamLFMono": 1.0, "kParamLFXover": 115.0}},
        ],
    },
    "dancehall_wobble_bass": {
        "description": "Thick dancehall-influenced UKG/Speed Garage wobble bass with MgL18 drive and LFO cutoff movement",
        "tags": ["Bass", "Wavetable", "Dancehall", "Speed Garage"],
        "oscillators": {
            "A": {"enabled": True, "wavetable": "S2 Tables/Default Shapes.wav", "volume": 0.60, "unison": 7, "detune": 0.19, "width": 22.0},
            "B": {"enabled": True, "wavetable": "S2 Tables/Default Shapes.wav", "volume": 0.36, "octave": 1, "pitch": 7, "fine": 16.0},
            "Sub": {"enabled": True, "volume": 1.0},
        },
        "filter1": {"enabled": True, "type": "MgL18", "cutoff": 0.34, "reso": 24.0, "drive": 42.0, "keytrack": 1.0},
        "env1": {"attack": 0.0, "decay": 0.65, "sustain": 0.55, "release": 0.08},
        "env2": {"attack": 0.0, "decay": 0.28, "sustain": 0.0, "release": 0.08},
        "macros": {0: "OPEN", 1: "WOBBLE", 2: "GRIT"},
        "mod_matrix": [
            {"source": "env2", "dest_module": "VoiceFilter", "dest_id": 0, "dest_param": "kParamFreq", "amount": 26.0},
            {"source": "lfo1", "dest_module": "VoiceFilter", "dest_id": 0, "dest_param": "kParamFreq", "amount": 38.0},
            {"source": "macro1", "dest_module": "VoiceFilter", "dest_id": 0, "dest_param": "kParamFreq", "amount": 58.0},
            {"source": "macro3", "dest_module": "FXDistortion", "dest_id": 0, "dest_param": "kParamDrive", "amount": 35.0},
        ],
        "fx_chain": [
            {"type": "FXDistortion", "params": {"kParamMode": "kAsym", "kParamDrive": 18.0, "kParamWet": 35.0}},
            {"type": "FXFilter", "params": {"kParamType": "MgL18", "kParamFreq": 0.50}},
            {"type": "FXUtils", "params": {"kParamEnable": 1.0, "kParamLFMono": 1.0, "kParamLFXover": 120.0}},
        ],
    },
    "reese_bass": {
        "description": "Wide detuned dual-oscillator Reese bass with slow filter movement and mono low-end utility",
        "tags": ["Bass", "Reese", "Wavetable", "DnB"],
        "oscillators": {
            "A": {"enabled": True, "wavetable": "S2 Tables/Default Shapes.wav", "volume": 0.68, "unison": 9, "detune": 0.24, "width": 85.0},
            "B": {"enabled": True, "wavetable": "S2 Tables/Default Shapes.wav", "volume": 0.52, "octave": 0, "fine": -9.0, "unison": 5, "detune": 0.18, "width": 70.0},
            "Sub": {"enabled": True, "volume": 0.85},
        },
        "filter1": {"enabled": True, "type": "MgL24", "cutoff": 0.36, "reso": 14.0, "drive": 28.0, "keytrack": 0.5},
        "env1": {"attack": 0.015, "decay": 0.80, "sustain": 0.90, "release": 0.14},
        "macros": {0: "CUTOFF", 1: "DETUNE", 2: "DIRT"},
        "mod_matrix": [
            {"source": "lfo1", "dest_module": "VoiceFilter", "dest_id": 0, "dest_param": "kParamFreq", "amount": 22.0},
            {"source": "macro1", "dest_module": "VoiceFilter", "dest_id": 0, "dest_param": "kParamFreq", "amount": 55.0},
            {"source": "macro2", "dest_module": "Oscillator", "dest_id": 0, "dest_param": "kParamDetune", "amount": 40.0},
        ],
        "fx_chain": [
            {"type": "FXDistortion", "params": {"kParamMode": "kAsym", "kParamDrive": 24.0, "kParamWet": 40.0}},
            {"type": "FXHyperD", "params": {"kParamDimESize": 20.0, "kParamDimEWet": 22.0, "kParamWet": 18.0}},
            {"type": "FXUtils", "params": {"kParamEnable": 1.0, "kParamLFMono": 1.0, "kParamLFXover": 130.0}},
        ],
    },
    "acid_303_bass": {
        "description": "High-resonance squelchy MgL24 acid bass with fast filter envelope and overdrive",
        "tags": ["Bass", "Acid", "Mono"],
        "oscillators": {
            "A": {"enabled": True, "wavetable": "S2 Tables/Default Shapes.wav", "volume": 0.78, "unison": 1},
            "Sub": {"enabled": True, "volume": 0.45},
        },
        "filter1": {"enabled": True, "type": "MgL24", "cutoff": 0.24, "reso": 64.0, "drive": 45.0, "keytrack": 0.5},
        "env1": {"attack": 0.0, "decay": 0.36, "sustain": 0.20, "release": 0.05},
        "env2": {"attack": 0.0, "decay": 0.22, "sustain": 0.0, "release": 0.05},
        "macros": {0: "CUTOFF", 1: "RESO", 2: "DRIVE"},
        "mod_matrix": [
            {"source": "env2", "dest_module": "VoiceFilter", "dest_id": 0, "dest_param": "kParamFreq", "amount": 48.0},
            {"source": "velocity", "dest_module": "VoiceFilter", "dest_id": 0, "dest_param": "kParamFreq", "amount": 22.0},
            {"source": "macro1", "dest_module": "VoiceFilter", "dest_id": 0, "dest_param": "kParamFreq", "amount": 50.0},
            {"source": "macro2", "dest_module": "VoiceFilter", "dest_id": 0, "dest_param": "kParamReso", "amount": 30.0},
        ],
        "fx_chain": [
            {"type": "FXDistortion", "params": {"kParamMode": "kAsym", "kParamDrive": 38.0, "kParamWet": 50.0}},
        ],
    },
    "ukg_organ_chord": {
        "description": "Tight UKG/Speed Garage chord stab with +7 semitone fifth oscillator, crisp decay, and short space",
        "tags": ["Chord", "Stab", "UKG", "Poly"],
        "oscillators": {
            "A": {"enabled": True, "wavetable": "S2 Tables/Default Shapes.wav", "volume": 0.65, "unison": 3, "detune": 0.08, "width": 45.0},
            "B": {"enabled": True, "wavetable": "S2 Tables/Default Shapes.wav", "volume": 0.42, "octave": 0, "pitch": 7, "unison": 2, "detune": 0.06},
            "C": {"enabled": True, "wavetable": "S2 Tables/Default Shapes.wav", "volume": 0.28, "octave": 1, "pitch": 3},
        },
        "filter1": {"enabled": True, "type": "MgL18", "cutoff": 0.46, "reso": 16.0, "drive": 18.0, "keytrack": 0.8},
        "env1": {"attack": 0.002, "decay": 0.34, "sustain": 0.0, "release": 0.10},
        "env2": {"attack": 0.0, "decay": 0.24, "sustain": 0.0, "release": 0.08},
        "macros": {0: "TONE", 1: "DECAY", 2: "SPACE"},
        "mod_matrix": [
            {"source": "env2", "dest_module": "VoiceFilter", "dest_id": 0, "dest_param": "kParamFreq", "amount": 28.0},
            {"source": "velocity", "dest_module": "Oscillator", "dest_id": 0, "dest_param": "kParamVolume", "amount": 35.0},
            {"source": "macro1", "dest_module": "VoiceFilter", "dest_id": 0, "dest_param": "kParamFreq", "amount": 45.0},
        ],
        "fx_chain": [
            {"type": "FXChorus", "params": {"kParamWet": 24.0}},
            {"type": "FXEQ", "params": {"kParamType1": 1.0, "kParamFreq1": 240.0, "kParamGain1": -4.0}},
            {"type": "FXDelay", "params": {"kParamLink": 1.0, "kParamTimeL": 0.22, "kParamTimeR": 0.22, "kParamWet": 18.0}},
            {"type": "FXReverb", "params": {"kParamSize": 25.0, "kParamWet": 16.0, "kParamWidth": 70.0}},
        ],
    },
    "donk_pluck": {
        "description": "Tight percussive bass pluck with zero sustain, resonant bandpass-like click, and punchy decay",
        "tags": ["Pluck", "Percussive", "Speed Garage"],
        "oscillators": {
            "A": {"enabled": True, "wavetable": "S2 Tables/Default Shapes.wav", "volume": 0.72, "unison": 2, "detune": 0.05},
            "B": {"enabled": True, "wavetable": "S2 Tables/Default Shapes.wav", "volume": 0.38, "octave": 1, "pitch": 7},
            "Sub": {"enabled": True, "volume": 0.65},
        },
        "filter1": {"enabled": True, "type": "MgL24", "cutoff": 0.28, "reso": 26.0, "drive": 24.0, "keytrack": 1.0},
        "env1": {"attack": 0.0, "decay": 0.24, "sustain": 0.0, "release": 0.05},
        "env2": {"attack": 0.0, "decay": 0.14, "sustain": 0.0, "release": 0.04},
        "macros": {0: "SNAP", 1: "TAIL"},
        "mod_matrix": [
            {"source": "env2", "dest_module": "VoiceFilter", "dest_id": 0, "dest_param": "kParamFreq", "amount": 52.0},
            {"source": "macro1", "dest_module": "VoiceFilter", "dest_id": 0, "dest_param": "kParamFreq", "amount": 40.0},
        ],
        "fx_chain": [
            {"type": "FXDistortion", "params": {"kParamMode": "kAsym", "kParamDrive": 16.0, "kParamWet": 22.0}},
            {"type": "FXComp", "params": {"kParamMultiband": 1.0, "kParamWet": 20.0}},
        ],
    },
    "warm_pad": {
        "description": "Lush slow-attack stereo unison pad with gentle MgL18 rolloff, chorus, and wide reverb",
        "tags": ["Pad", "Atmospheric", "Poly"],
        "oscillators": {
            "A": {"enabled": True, "wavetable": "S2 Tables/Default Shapes.wav", "volume": 0.56, "unison": 7, "detune": 0.18, "width": 88.0},
            "B": {"enabled": True, "wavetable": "S2 Tables/Default Shapes.wav", "volume": 0.36, "octave": 1, "unison": 5, "detune": 0.15, "width": 90.0},
        },
        "filter1": {"enabled": True, "type": "MgL18", "cutoff": 0.42, "reso": 8.0, "drive": 6.0, "keytrack": 0.4},
        "env1": {"attack": 0.45, "decay": 1.20, "sustain": 0.85, "release": 1.40},
        "macros": {0: "OPEN", 1: "SPACE", 2: "MOTION"},
        "mod_matrix": [
            {"source": "lfo1", "dest_module": "VoiceFilter", "dest_id": 0, "dest_param": "kParamFreq", "amount": 16.0},
            {"source": "macro1", "dest_module": "VoiceFilter", "dest_id": 0, "dest_param": "kParamFreq", "amount": 48.0},
            {"source": "macro2", "dest_module": "FXReverb", "dest_id": 2, "dest_param": "kParamWet", "amount": 40.0},
        ],
        "fx_chain": [
            {"type": "FXChorus", "params": {"kParamWet": 35.0}},
            {"type": "FXEQ", "params": {"kParamType1": 1.0, "kParamFreq1": 220.0, "kParamGain1": -5.0}},
            {"type": "FXReverb", "params": {"kParamSize": 65.0, "kParamWet": 38.0, "kParamWidth": 90.0}},
        ],
    },
    "bright_lead": {
        "description": "Cutting stereo unison synth lead with crisp filter, subtle delay, and vibrato macro",
        "tags": ["Lead", "Wavetable", "Bright"],
        "oscillators": {
            "A": {"enabled": True, "wavetable": "S2 Tables/Default Shapes.wav", "volume": 0.68, "unison": 7, "detune": 0.14, "width": 65.0},
            "B": {"enabled": True, "wavetable": "S2 Tables/Default Shapes.wav", "volume": 0.34, "octave": 1, "unison": 3, "detune": 0.10, "width": 55.0},
        },
        "filter1": {"enabled": True, "type": "MgL18", "cutoff": 0.72, "reso": 15.0, "drive": 16.0, "keytrack": 0.75},
        "env1": {"attack": 0.004, "decay": 0.50, "sustain": 0.80, "release": 0.16},
        "macros": {0: "BRIGHT", 1: "WIDTH", 2: "SPACE"},
        "mod_matrix": [
            {"source": "velocity", "dest_module": "VoiceFilter", "dest_id": 0, "dest_param": "kParamFreq", "amount": 18.0},
            {"source": "macro1", "dest_module": "VoiceFilter", "dest_id": 0, "dest_param": "kParamFreq", "amount": 32.0},
        ],
        "fx_chain": [
            {"type": "FXDistortion", "params": {"kParamMode": "kAsym", "kParamDrive": 12.0, "kParamWet": 18.0}},
            {"type": "FXDelay", "params": {"kParamLink": 1.0, "kParamTimeL": 0.25, "kParamTimeR": 0.25, "kParamWet": 20.0}},
            {"type": "FXReverb", "params": {"kParamSize": 35.0, "kParamWet": 18.0, "kParamWidth": 75.0}},
        ],
    },
    "clean_sub": {
        "description": "Tight mono sub-bass foundation anchored to fundamental with gentle saturation",
        "tags": ["Bass", "Sub", "Mono"],
        "oscillators": {
            "A": {"enabled": True, "wavetable": "S2 Tables/Default Shapes.wav", "volume": 0.55, "unison": 1},
            "Sub": {"enabled": True, "volume": 1.0},
        },
        "filter1": {"enabled": True, "type": "MgL24", "cutoff": 0.22, "reso": 4.0, "drive": 8.0, "keytrack": 1.0},
        "env1": {"attack": 0.002, "decay": 0.50, "sustain": 0.90, "release": 0.06},
        "macros": {0: "WARMTH"},
        "mod_matrix": [
            {"source": "macro1", "dest_module": "FXDistortion", "dest_id": 0, "dest_param": "kParamDrive", "amount": 25.0},
        ],
        "fx_chain": [
            {"type": "FXDistortion", "params": {"kParamMode": "kAsym", "kParamDrive": 8.0, "kParamWet": 15.0}},
            {"type": "FXUtils", "params": {"kParamEnable": 1.0, "kParamLFMono": 1.0, "kParamLFXover": 150.0}},
        ],
    },
}


def _require_loader() -> Any:
    try:
        import serum2_preset_loader as spl

        return spl
    except ImportError as exc:
        raise RuntimeError(
            "serum2-preset-loader is not installed. Run 'uv pip install serum2-preset-loader' "
            "or install the '[serum2]' extra."
        ) from exc


def _as_dict(val: Any) -> dict[str, Any]:
    return val if isinstance(val, dict) else {}


def _round_num(val: Any, ndigits: int = 3) -> Any:
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return round(float(val), ndigits)
    return val


def _approx_filter_hz(norm: float) -> int:
    """Rough perceptual estimate of Serum 2 normalized filter cutoff (0..1) -> Hz [HEURISTIC]."""
    n = max(0.0, min(1.0, float(norm)))
    return int(round(20.0 * (1000.0 ** n)))


def _detect_xfer_root() -> Path | None:
    for root in _DEFAULT_XFER_ROOTS:
        if root.is_dir():
            return root
    return None


def _resolve_source_label(source_pair: Any, macros: dict[int, str]) -> tuple[int | None, str]:
    if not isinstance(source_pair, list) or not source_pair:
        return None, "Unknown"
    sid = int(source_pair[0])
    if 25 <= sid <= 32:
        m_idx = sid - 25
        m_name = macros.get(m_idx, "")
        label = f"Macro {m_idx + 1} ({m_name})" if m_name else f"Macro {m_idx + 1}"
        return sid, label
    return sid, MOD_SOURCE_NAMES.get(sid, f"Source #{sid}")


def _resolve_source_id(src: int | str) -> int:
    if isinstance(src, bool):
        raise ValueError(f"Invalid modulation source: {src!r}")
    if isinstance(src, int):
        if src < 0 or src > 127:
            raise ValueError(f"Modulation source ID out of range 0..127: {src}")
        return src
    norm = src.strip().lower().replace(" ", "").replace("-", "_")
    if norm in MOD_SOURCE_ALIASES:
        return MOD_SOURCE_ALIASES[norm]
    if norm.startswith("macro") and norm[5:].isdigit():
        idx = int(norm[5:])
        if 1 <= idx <= 8:
            return 24 + idx
    raise ValueError(f"Unknown modulation source {src!r}. Valid aliases: {sorted(MOD_SOURCE_ALIASES)}")


def analyze_serum2_preset(path: Path) -> dict[str, Any]:
    """Deeply decode and classify a .SerumPreset into human- and AI-readable synthesis structure."""
    if not path.is_file():
        raise FileNotFoundError(f"Serum 2 preset not found: {path}")
    spl = _require_loader()
    hdr, tree = spl.decode_preset_file(path)

    macros: dict[int, str] = {}
    macro_list: list[dict[str, Any]] = []
    for i in range(8):
        m = _as_dict(tree.get(f"Macro{i}"))
        name = str(m.get("name") or "")
        mp = _as_dict(m.get("plainParams"))
        val = mp.get("kParamValue")
        if name or val is not None:
            macros[i] = name
            macro_list.append({
                "index": i + 1,
                "name": name or f"Macro {i + 1}",
                "value": _round_num(val, 2) if val is not None else 0.0,
            })

    osc_labels = {0: "A", 1: "B", 2: "C", 3: "Noise", 4: "Sub"}
    oscillators: list[dict[str, Any]] = []
    for idx in range(5):
        node = _as_dict(tree.get(f"Oscillator{idx}"))
        pp = _as_dict(node.get("plainParams"))
        # In Serum 2, Osc A is enabled by default unless kParamEnable == 0.0; B/C/Noise/Sub default off unless enabled or volume set.
        if "kParamEnable" in pp:
            enabled = float(pp["kParamEnable"]) >= 0.5
        elif idx == 0:
            enabled = True
        else:
            enabled = "kParamVolume" in pp and float(pp.get("kParamVolume", 0.0)) > 0.01

        entry: dict[str, Any] = {
            "id": osc_labels[idx],
            "enabled": enabled,
            "mode": str(pp.get("kParamType") or ("sub" if idx == 4 else "noise" if idx == 3 else "wavetable")),
        }
        if idx < 3:
            wt_node = _as_dict(node.get(f"WTOsc{idx}"))
            if wt_node.get("relativePathToWT"):
                entry["wavetable"] = str(wt_node["relativePathToWT"])
            wt_pp = _as_dict(wt_node.get("plainParams"))
            if "kParamTablePos" in wt_pp:
                entry["wt_pos"] = _round_num(wt_pp["kParamTablePos"], 3)
            if "kParamWarpMenu" in wt_pp:
                entry["warp_mode"] = str(wt_pp["kParamWarpMenu"])
        elif idx == 3:
            nz = _as_dict(node.get("NoiseOsc3"))
            if nz.get("relativePathToNoiseSample"):
                entry["noise_sample"] = str(nz["relativePathToNoiseSample"])
        for src_k, dst_k in (
            ("kParamVolume", "volume"),
            ("kParamOctave", "octave"),
            ("kParamPitch", "pitch"),
            ("kParamFine", "fine"),
            ("kParamPan", "pan"),
            ("kParamUnison", "unison"),
            ("kParamDetune", "detune"),
            ("kParamUnisonStereo", "width"),
        ):
            if src_k in pp:
                entry[dst_k] = _round_num(pp[src_k], 3)
        if enabled or "volume" in entry or "unison" in entry:
            oscillators.append(entry)

    filters: list[dict[str, Any]] = []
    for i in range(2):
        fp = _as_dict(_as_dict(tree.get(f"VoiceFilter{i}")).get("plainParams"))
        if not fp:
            continue
        freq_norm = float(fp.get("kParamFreq", 0.5))
        filters.append({
            "index": i + 1,
            "enabled": float(fp.get("kParamEnable", 1.0)) >= 0.5,
            "type": str(fp.get("kParamType") or "default"),
            "cutoff_norm": round(freq_norm, 3),
            "approx_cutoff_hz": _approx_filter_hz(freq_norm),
            "approx_tag": "[HEURISTIC]",
            "reso": _round_num(fp.get("kParamReso", 0.0), 2),
            "drive": _round_num(fp.get("kParamDrive", 0.0), 2),
            "keytrack": _round_num(fp.get("kParamKeyTrack", 0.0), 2),
            "wet": _round_num(fp.get("kParamWet", 100.0), 2),
        })

    envelopes: list[dict[str, Any]] = []
    for i in range(4):
        ep = _as_dict(_as_dict(tree.get(f"Env{i}")).get("plainParams"))
        if not ep:
            continue
        envelopes.append({
            "index": i + 1,
            "attack_s": _round_num(ep.get("kParamAttack", 0.0), 4),
            "decay_s": _round_num(ep.get("kParamDecay", 0.5), 4),
            "sustain": _round_num(ep.get("kParamSustain", 1.0), 3),
            "release_s": _round_num(ep.get("kParamRelease", 0.215), 4),
        })

    lfos: list[dict[str, Any]] = []
    for i in range(10):
        ln = _as_dict(tree.get(f"LFO{i}"))
        lp = _as_dict(ln.get("plainParams"))
        cdata = _as_dict(ln.get("curveData"))
        if lp or cdata.get("numPoints"):
            lfos.append({
                "index": i + 1,
                "mode": str(lp.get("kParamMode") or "Trig"),
                "type": str(lp.get("kParamType") or "Shape"),
                "rate": _round_num(lp.get("kParamRate"), 3) if "kParamRate" in lp else None,
                "beat_sync": bool(float(lp.get("kParamBeatSync", 1.0)) >= 0.5) if "kParamBeatSync" in lp else None,
                "points": int(cdata.get("numPoints", 0)) if cdata else 0,
            })

    mod_matrix: list[dict[str, Any]] = []
    for i in range(64):
        ms = _as_dict(tree.get(f"ModSlot{i}"))
        if "source" not in ms or "destModuleTypeString" not in ms:
            continue
        sid, slabel = _resolve_source_label(ms.get("source"), macros)
        mp = _as_dict(ms.get("plainParams"))
        mod_matrix.append({
            "slot": i,
            "source_id": sid,
            "source": slabel,
            "dest_module": str(ms.get("destModuleTypeString") or ""),
            "dest_id": int(ms.get("destModuleID", 0)),
            "dest_param": str(ms.get("destModuleParamName") or ""),
            "amount_pct": _round_num(mp.get("kParamAmount", 0.0), 2),
            "bipolar": bool(float(mp.get("kParamBipolar", 0.0)) >= 0.5),
            "has_custom_curve": bool(float(mp.get("kParamMainCurveData", 0.0)) >= 0.5),
        })

    fx_chain: list[dict[str, Any]] = []
    for r in range(3):
        fx_list = _as_dict(tree.get(f"FXRack{r}")).get("FX")
        if not isinstance(fx_list, list):
            continue
        for pos, fx in enumerate(fx_list):
            if not isinstance(fx, dict):
                continue
            t_raw = fx.get("type")
            t_idx = int(t_raw) if isinstance(t_raw, (int, float)) else -1
            fx_name = FX_TYPE_TO_NAME.get(t_idx) or next((k for k in fx if k.startswith("FX")), f"FXType{t_idx}")
            fp = _as_dict(_as_dict(fx.get(fx_name)).get("plainParams"))
            fx_chain.append({
                "rack": r,
                "position": pos,
                "type_id": t_idx,
                "type": fx_name,
                "params": {k: _round_num(v, 3) for k, v in fp.items()},
            })

    profile = _classify_synthesis_profile(hdr, oscillators, filters, envelopes, mod_matrix, fx_chain, macro_list)
    return {
        "format": "serumpreset",
        "path": str(path),
        "measurement_tag": "[MEASURED]",
        "metadata": {
            "name": str(hdr.get("presetName") or path.stem),
            "author": str(hdr.get("presetAuthor") or ""),
            "description": str(hdr.get("presetDescription") or ""),
            "product_version": str(hdr.get("productVersion") or ""),
            "tags": list(hdr.get("tags") or []),
            "hash": str(hdr.get("hash") or ""),
        },
        "oscillators": oscillators,
        "filters": filters,
        "envelopes": envelopes,
        "lfos": lfos,
        "macros": macro_list,
        "mod_matrix": mod_matrix,
        "fx_chain": fx_chain,
        "profile": profile,
    }


def _classify_synthesis_profile(
    hdr: dict[str, Any],
    oscillators: list[dict[str, Any]],
    filters: list[dict[str, Any]],
    envelopes: list[dict[str, Any]],
    mod_matrix: list[dict[str, Any]],
    fx_chain: list[dict[str, Any]],
    macros: list[dict[str, Any]],
) -> dict[str, Any]:
    name_low = str(hdr.get("presetName") or "").lower()
    tags_low = " ".join(str(t).lower() for t in (hdr.get("tags") or []))
    traits: list[str] = []

    enabled_oscs = [o for o in oscillators if o.get("enabled")]
    max_unison = max((int(round(float(o.get("unison", 1)))) for o in enabled_oscs), default=1)
    has_sub = any(o["id"] == "Sub" and o.get("enabled") for o in oscillators)
    has_noise = any(o["id"] == "Noise" and o.get("enabled") for o in oscillators)
    has_fifth = any(o["id"] in ("B", "C") and o.get("enabled") and abs(float(o.get("pitch", 0))) in (7.0, 19.0) for o in oscillators)

    if max_unison >= 5:
        traits.append("heavy_unison")
    if has_sub:
        traits.append("sub_reinforced")
    if has_noise:
        traits.append("noise_layer")
    if has_fifth:
        traits.append("fifth_harmonic_layer")

    f1 = filters[0] if filters else None
    if f1:
        ft = str(f1.get("type", ""))
        if ft.startswith("MgL"):
            traits.append("moog_ladder_filter")
        if float(f1.get("drive", 0.0)) >= 20.0:
            traits.append("driven_filter")
        if float(f1.get("reso", 0.0)) >= 35.0:
            traits.append("high_resonance")
        cutoff = float(f1.get("cutoff_norm", 0.5))
        brightness_hint = "dark" if cutoff < 0.35 else "balanced" if cutoff < 0.65 else "bright"
    else:
        brightness_hint = "open"

    env1 = next((e for e in envelopes if e["index"] == 1), None)
    atk = float(env1.get("attack_s", 0.0)) if env1 else 0.0
    sus = float(env1.get("sustain", 1.0)) if env1 else 1.0
    dec = float(env1.get("decay_s", 0.5)) if env1 else 0.5
    attack_hint = "instant" if atk < 0.01 else "soft" if atk < 0.12 else "slow_pad"

    if any(m["dest_module"] == "VoiceFilter" and m["dest_param"] == "kParamFreq" and "ENV" in m["source"] for m in mod_matrix):
        traits.append("env_filter_mod")
    if any(m["dest_module"] == "VoiceFilter" and m["dest_param"] == "kParamFreq" and "LFO" in m["source"] for m in mod_matrix):
        traits.append("lfo_filter_mod")
    if any(m["source"].startswith("Macro ") for m in mod_matrix):
        traits.append("macro_mapped")

    fx_types = {f["type"] for f in fx_chain}
    if "FXDistortion" in fx_types:
        traits.append("distorted")
    if "FXComp" in fx_types:
        traits.append("compressed")
    if "FXReverb" in fx_types or "FXDelay" in fx_types:
        traits.append("spatial_fx")
    if "FXUtils" in fx_types:
        traits.append("utility_fx")

    if "reese" in name_low:
        category = "reese_bass"
    elif "acid" in name_low or (f1 and float(f1.get("reso", 0.0)) >= 50.0 and "bass" in name_low):
        category = "acid_bass"
    elif "chord" in name_low or "stab" in name_low:
        category = "chord_stab"
    elif "pluck" in name_low or "pluck" in tags_low:
        category = "pluck"
    elif "pad" in name_low or "pad" in tags_low:
        category = "pad"
    elif "lead" in name_low or "lead" in tags_low:
        category = "lead"
    elif "sub" in name_low and "bass" in name_low:
        category = "sub_bass"
    elif "bass" in name_low or "bass" in tags_low:
        category = "bass"
    elif max_unison >= 7 and has_sub and atk <= 0.03:
        category = "reese_bass"
    elif has_sub and len(enabled_oscs) <= 2 and brightness_hint == "dark":
        category = "sub_bass"
    elif atk >= 0.18:
        category = "pad"
    elif sus <= 0.1 and dec <= 0.45 and atk < 0.02:
        category = "pluck"
    else:
        category = "synth"

    max_width = max((float(o.get("width", 0.0)) for o in enabled_oscs), default=0.0)
    width_hint = "mono" if max_width < 20.0 else "focused" if max_width < 55.0 else "wide"
    fx_summary = ", ".join(f["type"].replace("FX", "") for f in fx_chain) or "none"
    f_summary = f"{f1['type']} cutoff={f1['cutoff_norm']} (~{f1['approx_cutoff_hz']}Hz) drive={f1['drive']} reso={f1['reso']}" if f1 else "bypassed"
    summary = (
        f"{category} | {len(enabled_oscs)} active oscs (max unison {max_unison}, sub={'yes' if has_sub else 'no'}) | "
        f"Filter: {f_summary} | Attack: {attack_hint} ({atk}s) | {len(mod_matrix)} mod routes | FX: {fx_summary}"
    )
    return {
        "category": category,
        "sonic_traits": traits,
        "active_osc_count": len(enabled_oscs),
        "max_unison": max_unison,
        "has_sub": has_sub,
        "brightness_hint": brightness_hint,
        "attack_hint": attack_hint,
        "width_hint": width_hint,
        "mod_density": len(mod_matrix),
        "fx_count": len(fx_chain),
        "macro_count": len(macros),
        "summary": summary,
    }


def diff_serum2_presets(path_a: Path, path_b: Path) -> dict[str, Any]:
    """Compare two .SerumPreset files structurally across oscillators, filters, envs, mod matrix, and FX."""
    a = analyze_serum2_preset(path_a)
    b = analyze_serum2_preset(path_b)
    changes: dict[str, Any] = {}
    for section in ("oscillators", "filters", "envelopes", "macros", "mod_matrix", "fx_chain"):
        if a[section] != b[section]:
            changes[section] = {"before": a[section], "after": b[section]}
    return {
        "preset_a": a["metadata"]["name"],
        "preset_b": b["metadata"]["name"],
        "changed_sections": sorted(changes.keys()),
        "identical_synthesis": len(changes) == 0,
        "changes": changes,
        "summary_a": a["profile"]["summary"],
        "summary_b": b["profile"]["summary"],
    }


def search_serum2_presets(
    preset_dir: Path,
    *,
    category: str | None = None,
    filter_type: str | None = None,
    min_unison: int = 0,
    require_sub: bool = False,
    fx_required: str | None = None,
    trait: str | None = None,
    text: str | None = None,
    limit: int = 25,
) -> dict[str, Any]:
    """Analyze and filter a folder of .SerumPreset files by real synthesis parameters."""
    if not preset_dir.is_dir():
        raise FileNotFoundError(f"Preset directory not found: {preset_dir}")
    cat_q = (category or "").strip().lower()
    ft_q = (filter_type or "").strip().lower()
    fx_q = (fx_required or "").strip().lower().removeprefix("fx")
    tr_q = (trait or "").strip().lower()
    txt_q = (text or "").strip().lower()

    scanned = 0
    errors = 0
    matches: list[dict[str, Any]] = []
    for pp in sorted(preset_dir.rglob("*.SerumPreset")):
        if pp.name.startswith("."):
            continue
        scanned += 1
        try:
            info = analyze_serum2_preset(pp)
        except Exception:
            errors += 1
            continue
        prof = info["profile"]
        if cat_q and prof["category"].lower() != cat_q:
            continue
        if ft_q and not any(ft_q in f["type"].lower() for f in info["filters"]):
            continue
        if min_unison > 0 and prof["max_unison"] < min_unison:
            continue
        if require_sub and not prof["has_sub"]:
            continue
        if fx_q and not any(fx_q in f["type"].lower() for f in info["fx_chain"]):
            continue
        if tr_q and not any(tr_q in t.lower() for t in prof["sonic_traits"]):
            continue
        hay = f"{info['metadata']['name']} {info['metadata']['description']} {' '.join(info['metadata']['tags'])} {prof['summary']}".lower()
        if txt_q and txt_q not in hay:
            continue
        matches.append({
            "name": info["metadata"]["name"],
            "path": info["path"],
            "category": prof["category"],
            "traits": prof["sonic_traits"],
            "max_unison": prof["max_unison"],
            "has_sub": prof["has_sub"],
            "filter": info["filters"][0]["type"] if info["filters"] else "none",
            "fx": [f["type"].replace("FX", "") for f in info["fx_chain"]],
            "summary": prof["summary"],
        })
        if len(matches) >= limit:
            break
    return {
        "preset_dir": str(preset_dir),
        "scanned": scanned,
        "errors": errors,
        "match_count": len(matches),
        "matches": matches,
    }


def recipe_from_audio(audio: np.ndarray, sample_rate: int, *, hint_name: str = "") -> dict[str, Any]:
    """Derive a [HEURISTIC] Serum 2 synthesis recipe from a reference audio clip using pure DSP."""
    arr = np.asarray(audio, dtype=np.float64)
    if arr.ndim == 1:
        mono = arr
        width_est = 0.0
    else:
        if arr.shape[0] <= 8 and arr.shape[1] > arr.shape[0]:
            arr = arr.T
        mono = arr.mean(axis=1)
        if arr.shape[1] >= 2:
            mid = 0.5 * (arr[:, 0] + arr[:, 1])
            side = 0.5 * (arr[:, 0] - arr[:, 1])
            mid_e = float(np.sqrt(np.mean(mid ** 2)) + 1e-12)
            side_e = float(np.sqrt(np.mean(side ** 2)))
            width_est = min(1.0, side_e / mid_e)
        else:
            width_est = 0.0

    peak = float(np.max(np.abs(mono)) + 1e-12)
    mono = mono / peak
    dur_s = len(mono) / float(sample_rate)

    # Envelope measurements (10 ms RMS window).
    win = max(64, int(0.01 * sample_rate))
    hop = max(32, win // 2)
    frames = [mono[i : i + win] for i in range(0, max(1, len(mono) - win + 1), hop)]
    env = np.array([float(np.sqrt(np.mean(f ** 2))) for f in frames], dtype=np.float64)
    env_max = float(np.max(env)) + 1e-12
    env_norm = env / env_max
    peak_idx = int(np.argmax(env_norm))
    above_10 = np.where(env_norm >= 0.1)[0]
    onset_idx = int(above_10[0]) if len(above_10) else 0
    attack_s = max(0.0, (peak_idx - onset_idx) * hop / float(sample_rate))

    tail = env_norm[peak_idx:]
    below_35 = np.where(tail <= 0.35)[0]
    decay_s = float(below_35[0] * hop / float(sample_rate)) if len(below_35) else max(0.18, dur_s * 0.65)
    sustain_est = float(np.median(env_norm[int(len(env_norm) * 0.55) : int(len(env_norm) * 0.85)])) if len(env_norm) >= 10 else 0.3
    sustain_est = max(0.0, min(1.0, sustain_est))

    # Spectral centroid, rolloff, low-end share, and flatness.
    n_fft = min(8192, max(1024, 1 << int(math.ceil(math.log2(max(1024, len(mono)))))))
    seg = mono[:n_fft] if len(mono) >= n_fft else np.pad(mono, (0, n_fft - len(mono)))
    spec = np.abs(np.fft.rfft(seg * np.hanning(n_fft))) + 1e-12
    freqs = np.fft.rfftfreq(n_fft, 1.0 / sample_rate)
    power = spec ** 2
    centroid_hz = float(np.sum(freqs * power) / np.sum(power))
    sub_ratio = float(np.sum(power[freqs < 130.0]) / np.sum(power))
    flatness = float(np.exp(np.mean(np.log(spec))) / np.mean(spec))
    crest = 1.0 / float(np.sqrt(np.mean(mono ** 2)) + 1e-12)

    # Map measured DSP descriptors to Serum 2 synthesis controls.
    cutoff_norm = max(0.12, min(0.95, math.log(max(30.0, min(18000.0, centroid_hz * 1.4)) / 20.0) / math.log(1000.0)))
    unison = 1 if width_est < 0.08 else 3 if width_est < 0.22 else 7 if width_est < 0.45 else 9
    detune = round(min(0.32, 0.04 + width_est * 0.45), 3)
    width_pct = round(min(95.0, width_est * 180.0), 1)
    drive = round(max(0.0, min(60.0, (4.5 - min(4.5, crest)) * 16.0)), 1)
    needs_sub = sub_ratio >= 0.28
    needs_noise = flatness >= 0.22

    if needs_sub and attack_s < 0.03:
        archetype = "speed_garage_bass" if width_est < 0.45 else "reese_bass"
    elif attack_s >= 0.14:
        archetype = "warm_pad"
    elif sustain_est <= 0.18 and decay_s <= 0.45:
        archetype = "donk_pluck"
    else:
        archetype = "bright_lead"

    recipe: dict[str, Any] = {
        "archetype": archetype,
        "oscillators": {
            "A": {
                "enabled": True,
                "wavetable": "S2 Tables/Default Shapes.wav",
                "volume": 0.65,
                "unison": unison,
                "detune": detune,
                "width": width_pct,
            },
            "Sub": {"enabled": needs_sub, "volume": 0.90 if needs_sub else 0.0},
            "Noise": {"enabled": needs_noise, "volume": 0.18 if needs_noise else 0.0},
        },
        "filter1": {
            "enabled": True,
            "type": "MgL18",
            "cutoff": round(cutoff_norm, 3),
            "reso": 18.0 if needs_sub else 12.0,
            "drive": drive,
            "keytrack": 1.0 if needs_sub else 0.5,
        },
        "env1": {
            "attack": round(min(2.0, attack_s), 4),
            "decay": round(max(0.08, min(3.0, decay_s)), 4),
            "sustain": round(sustain_est, 3),
            "release": round(0.08 if sustain_est < 0.35 else 0.35, 3),
        },
        "fx_chain": [
            *([{"type": "FXDistortion", "params": {"kParamMode": "kAsym", "kParamDrive": drive, "kParamWet": 25.0}}] if drive > 12.0 else []),
            *([{"type": "FXUtils", "params": {"kParamEnable": 1.0, "kParamLFMono": 1.0, "kParamLFXover": 120.0}}] if needs_sub else []),
            *([{"type": "FXReverb", "params": {"kParamSize": 45.0, "kParamWet": 24.0, "kParamWidth": 80.0}}] if not needs_sub and sustain_est > 0.2 else []),
        ],
    }
    return {
        "measurement_tag": "[HEURISTIC]",
        "hint_name": hint_name,
        "measured_audio": {
            "duration_s": round(dur_s, 3),
            "attack_s": round(attack_s, 4),
            "decay_s": round(decay_s, 4),
            "sustain_est": round(sustain_est, 3),
            "centroid_hz": round(centroid_hz, 1),
            "sub_ratio": round(sub_ratio, 3),
            "spectral_flatness": round(flatness, 3),
            "stereo_width_ratio": round(width_est, 3),
            "crest_ratio": round(crest, 2),
        },
        "suggested_recipe": recipe,
    }


def _find_default_base_preset() -> Path | None:
    xfer = _detect_xfer_root()
    if xfer is None:
        return None
    candidates = sorted((xfer / "Presets").rglob("*.SerumPreset")) if (xfer / "Presets").is_dir() else []
    if not candidates:
        return None
    # Prefer a small clean wavetable preset rather than giant multisample templates.
    for kw in ("dancehall", "acid", "clean"):
        for p in candidates:
            if kw in p.name.lower() and p.stat().st_size < 10_000:
                return p
    return min(candidates, key=lambda p: p.stat().st_size)


def _reset_tree_for_authoring(tree: dict[str, Any]) -> None:
    """Clear patch-specific modules while preserving Serum 2 version metadata and structural keys."""
    for i in range(5):
        node = tree.get(f"Oscillator{i}")
        if isinstance(node, dict):
            node["plainParams"] = "default"
            if i < 3 and isinstance(node.get(f"WTOsc{i}"), dict):
                node[f"WTOsc{i}"]["plainParams"] = "default"
    for i in range(2):
        node = tree.get(f"VoiceFilter{i}")
        if isinstance(node, dict):
            node["plainParams"] = "default"
    for i in range(4):
        node = tree.get(f"Env{i}")
        if isinstance(node, dict):
            node["plainParams"] = "default"
    for i in range(10):
        node = tree.get(f"LFO{i}")
        if isinstance(node, dict):
            node["plainParams"] = "default"
    for i in range(8):
        tree[f"Macro{i}"] = {"name": "", "plainParams": "default"}
    for i in range(64):
        tree[f"ModSlot{i}"] = {"plainParams": "default"}
    for r in range(3):
        fxr = tree.get(f"FXRack{r}")
        if isinstance(fxr, dict):
            fxr["FX"] = []
            fxr["plainParams"] = "default"


def _set_osc(tree: dict[str, Any], key: str, spec: dict[str, Any], warnings: list[str]) -> None:
    idx_map = {"A": 0, "B": 1, "C": 2, "NOISE": 3, "SUB": 4, "0": 0, "1": 1, "2": 2, "3": 3, "4": 4}
    norm_k = str(key).upper()
    if norm_k not in idx_map:
        raise ValueError(f"Unknown oscillator key {key!r}; expected A, B, C, Noise, or Sub")
    idx = idx_map[norm_k]
    node = tree.setdefault(f"Oscillator{idx}", {"plainParams": {}})
    pp: dict[str, Any] = {}
    if "enabled" in spec:
        pp["kParamEnable"] = 1.0 if spec["enabled"] else 0.0
    elif idx > 0:
        pp["kParamEnable"] = 1.0
    field_map = {
        "volume": ("kParamVolume", 0.0, 1.0),
        "octave": ("kParamOctave", -4.0, 4.0),
        "pitch": ("kParamPitch", -24.0, 24.0),
        "fine": ("kParamFine", -100.0, 100.0),
        "pan": ("kParamPan", -100.0, 100.0),
        "unison": ("kParamUnison", 1.0, 16.0),
        "detune": ("kParamDetune", 0.0, 1.0),
        "width": ("kParamUnisonStereo", 0.0, 100.0),
    }
    for src, (dst, lo, hi) in field_map.items():
        if src in spec and spec[src] is not None:
            pp[dst] = max(lo, min(hi, float(spec[src])))
    node["plainParams"] = pp if pp else "default"

    if idx < 3 and "wavetable" in spec and spec["wavetable"]:
        wt_rel = str(spec["wavetable"])
        xfer = _detect_xfer_root()
        if xfer is not None and not (xfer / "Tables" / wt_rel).is_file():
            warnings.append(f"Wavetable not found on disk: {wt_rel}")
        wt_node = node.setdefault(f"WTOsc{idx}", {"flex": {}, "plainParams": "default"})
        wt_node["relativePathToWT"] = wt_rel
        if "wt_pos" in spec and spec["wt_pos"] is not None:
            wt_node["plainParams"] = {"kParamTablePos": max(0.0, min(1.0, float(spec["wt_pos"])))}


def _set_filter(tree: dict[str, Any], idx: int, spec: dict[str, Any]) -> None:
    node = tree.setdefault(f"VoiceFilter{idx}", {"plainParams": {}})
    pp: dict[str, Any] = {"kParamEnable": 1.0 if spec.get("enabled", True) else 0.0}
    if spec.get("type"):
        pp["kParamType"] = str(spec["type"])
    for src, dst, lo, hi in (
        ("cutoff", "kParamFreq", 0.0, 1.0),
        ("reso", "kParamReso", 0.0, 100.0),
        ("drive", "kParamDrive", 0.0, 100.0),
        ("keytrack", "kParamKeyTrack", 0.0, 1.0),
        ("wet", "kParamWet", 0.0, 100.0),
    ):
        if src in spec and spec[src] is not None:
            pp[dst] = max(lo, min(hi, float(spec[src])))
    node["plainParams"] = pp


def _set_env(tree: dict[str, Any], idx: int, spec: dict[str, Any]) -> None:
    node = tree.setdefault(f"Env{idx}", {"plainParams": {}})
    pp: dict[str, Any] = {}
    for src, dst, lo, hi in (
        ("attack", "kParamAttack", 0.0, 10.0),
        ("decay", "kParamDecay", 0.0, 15.0),
        ("sustain", "kParamSustain", 0.0, 1.0),
        ("release", "kParamRelease", 0.0, 15.0),
    ):
        if src in spec and spec[src] is not None:
            pp[dst] = max(lo, min(hi, float(spec[src])))
    node["plainParams"] = pp if pp else "default"


def _build_fx_entry(spec: dict[str, Any]) -> dict[str, Any]:
    raw_type = spec.get("type")
    if isinstance(raw_type, int):
        if raw_type not in FX_TYPE_TO_NAME:
            raise ValueError(f"FX type index out of range 0..15: {raw_type}")
        t_idx = raw_type
        fx_name = FX_TYPE_TO_NAME[t_idx]
    else:
        fx_name = str(raw_type or "")
        if not fx_name.startswith("FX"):
            fx_name = f"FX{fx_name}"
        if fx_name not in FX_NAME_TO_TYPE:
            raise ValueError(f"Unknown FX name {raw_type!r}. Valid: {sorted(FX_NAME_TO_TYPE)}")
        t_idx = FX_NAME_TO_TYPE[fx_name]
    params = dict(spec.get("params") or {})
    entry: dict[str, Any] = {
        fx_name: {"plainParams": params if params else "default"},
        "type": t_idx,
    }
    if t_idx == 0:
        entry["flex"] = [{}, {}]
        entry["kUIParamMixOrGain"] = 0.0
    elif t_idx == 9:
        entry["kUIParamMixOrGainDimE"] = 0.0
        entry["kUIParamMixOrGainHyper"] = 0.0
    elif t_idx != 7:
        entry["kUIParamMixOrGain"] = 0.0
    return entry


def create_serum2_preset(
    output_path: Path,
    *,
    name: str,
    archetype: str | None = None,
    recipe: dict[str, Any] | None = None,
    author: str = "Ultimate Ableton MCP",
    description: str = "",
    tags: list[str] | None = None,
    base_preset_path: Path | None = None,
    output_adg_path: Path | None = None,
    vst3_cid_hex: str | None = None,
    parameter_ids: list[int] | None = None,
) -> dict[str, Any]:
    """Synthesize a validated .SerumPreset (and optional Live 12 .adg rack) from an archetype/recipe."""
    spl = _require_loader()
    base = base_preset_path or _find_default_base_preset()
    if base is None or not base.is_file():
        raise FileNotFoundError(
            "No base .SerumPreset template found. Pass 'base_preset_path' pointing to any local Serum 2 preset."
        )

    hdr, tree = spl.decode_preset_file(base)
    hdr = copy.deepcopy(hdr)
    tree = copy.deepcopy(tree)
    _reset_tree_for_authoring(tree)

    merged: dict[str, Any] = {}
    chosen_arch = archetype or (recipe or {}).get("archetype")
    if chosen_arch:
        if chosen_arch not in SERUM2_ARCHETYPES:
            raise ValueError(f"Unknown archetype {chosen_arch!r}. Valid: {sorted(SERUM2_ARCHETYPES)}")
        merged = copy.deepcopy(SERUM2_ARCHETYPES[chosen_arch])
    if recipe:
        for k, v in recipe.items():
            if k == "archetype":
                continue
            if k == "oscillators" and isinstance(v, dict):
                merged.setdefault("oscillators", {}).update(v)
            elif k in ("filter1", "filter2", "env1", "env2", "env3", "env4", "macros") and isinstance(v, dict):
                merged.setdefault(k, {}).update(v)
            else:
                merged[k] = v

    warnings: list[str] = []
    for osc_key, osc_spec in (merged.get("oscillators") or {}).items():
        _set_osc(tree, osc_key, osc_spec, warnings)
    if merged.get("filter1"):
        _set_filter(tree, 0, merged["filter1"])
    if merged.get("filter2"):
        _set_filter(tree, 1, merged["filter2"])
    for e_idx in range(4):
        if merged.get(f"env{e_idx + 1}"):
            _set_env(tree, e_idx, merged[f"env{e_idx + 1}"])

    for m_idx, m_name in (merged.get("macros") or {}).items():
        mi = int(m_idx)
        if 0 <= mi <= 7:
            tree[f"Macro{mi}"] = {"name": str(m_name), "plainParams": "default"}

    for slot_idx, mspec in enumerate((merged.get("mod_matrix") or [])[:64]):
        sid = _resolve_source_id(mspec["source"])
        dest_mod = str(mspec["dest_module"])
        if dest_mod not in _VALID_DEST_MODULES:
            raise ValueError(f"Invalid modulation destination module: {dest_mod!r}")
        pp_mod: dict[str, Any] = {"kParamAmount": max(-100.0, min(100.0, float(mspec.get("amount", 0.0))))}
        if mspec.get("bipolar"):
            pp_mod["kParamBipolar"] = 1.0
        tree[f"ModSlot{slot_idx}"] = {
            "source": [sid, int(mspec.get("aux_id", 0))],
            "destModuleTypeString": dest_mod,
            "destModuleID": int(mspec.get("dest_id", 0)),
            "destModuleParamID": int(mspec.get("dest_param_id", 0)),
            "destModuleParamName": str(mspec["dest_param"]),
            "plainParams": pp_mod,
        }

    fx_entries = [_build_fx_entry(fx) for fx in (merged.get("fx_chain") or [])]
    tree.setdefault("FXRack0", {"displayName": "", "plainParams": "default"})["FX"] = fx_entries

    final_desc = description or str(merged.get("description") or f"Generated by Ultimate Ableton MCP ({chosen_arch or 'custom'})")
    final_tags = list(tags or merged.get("tags") or ["Custom"])
    hdr["presetName"] = name
    hdr["presetAuthor"] = author
    hdr["presetDescription"] = final_desc
    hdr["tags"] = final_tags
    for k in ("presetName", "presetAuthor", "presetDescription", "tags"):
        tree[k] = hdr[k]

    # Round-trip encode -> decode -> VST3 dual-state validation before returning success.
    encoded = spl.encode_preset(hdr, tree)
    hdr_chk, tree_chk = spl.decode_preset_bytes(encoded)
    proc = spl.build_processor_state(tree_chk)
    ctrl = spl.build_controller_state(tree_chk, header=hdr_chk)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(encoded)

    analysis = analyze_serum2_preset(output_path)
    result: dict[str, Any] = {
        "path": str(output_path),
        "name": name,
        "archetype": chosen_arch or "custom",
        "base_template": str(base),
        "file_bytes": len(encoded),
        "processor_bytes": len(proc),
        "controller_bytes": len(ctrl),
        "vst3_state_validated": True,
        "warnings": warnings,
        "analysis": analysis["profile"],
    }

    if output_adg_path is not None:
        if not vst3_cid_hex or not parameter_ids:
            raise ValueError("output_adg_path requires both vst3_cid_hex and parameter_ids")
        from .serum2_presets import build_serum2_rack_with_preset

        result["adg_rack"] = build_serum2_rack_with_preset(
            output_path,
            output_adg_path,
            vst3_cid_hex,
            parameter_ids,
            rack_name=f"Serum2_{name}",
        )
    return result
