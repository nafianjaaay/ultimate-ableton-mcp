"""Music theory, notation, and MIDI generators."""

from .generators import (
    DRUM_PATTERNS_16,
    euclidean_pattern,
    generate_bassline,
    generate_chord_progression,
    generate_drum_pattern,
    humanize_notes,
)
from .notation import decode_clip_notation, encode_clip_notation, name_to_pitch, pitch_to_name
from .theory import (
    MAKAM_COMMAS,
    SCALES,
    chord_pitches,
    detect_key_from_notes,
    export_makam_ascl,
    scale_pitches,
    snap_pitch_to_scale,
    voice_lead_chord,
)

__all__ = [
    "DRUM_PATTERNS_16",
    "MAKAM_COMMAS",
    "SCALES",
    "chord_pitches",
    "decode_clip_notation",
    "detect_key_from_notes",
    "encode_clip_notation",
    "euclidean_pattern",
    "export_makam_ascl",
    "generate_bassline",
    "generate_chord_progression",
    "generate_drum_pattern",
    "humanize_notes",
    "name_to_pitch",
    "pitch_to_name",
    "scale_pitches",
    "snap_pitch_to_scale",
    "voice_lead_chord",
]
