"""Music theory, notation, and MIDI generators."""

from .arrangement_builder import (
    GROUP_COLOR_MAP,
    SECTION_COLOR_MAP,
    build_section_timeline,
    verify_arrangement_meters,
)
from .generators import (
    DRUM_PATTERNS_16,
    euclidean_pattern,
    generate_bassline,
    generate_chord_progression,
    generate_drum_pattern,
    humanize_notes,
)
from .genres import (
    GENRE_BLUEPRINTS,
    LIVE12_SYNTH_PRESETS,
    get_genre_blueprint,
    list_live12_synth_presets,
)
from .harmony_check import check_midi_harmony
from .notation import decode_clip_notation, encode_clip_notation, name_to_pitch, pitch_to_name
from .recipes import DEVICE_CHAINS, list_device_chains
from .research_protocol import (
    build_research_brief,
    check_arrangement_against_bible,
    validate_research_brief,
)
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
from .transforms import (
    invert_notes,
    ornament_notes,
    quantize_notes,
    read_midi_file,
    retrograde_notes,
    strum_notes,
    transpose_notes,
    velocity_curve,
    write_midi_file,
)
from .transitions import (
    build_automation_sweep,
    build_section_plan,
    build_snare_roll,
    clip_segments,
    cut_gap,
    unroll_notes,
)

__all__ = [
    "DEVICE_CHAINS",
    "DRUM_PATTERNS_16",
    "GENRE_BLUEPRINTS",
    "GROUP_COLOR_MAP",
    "LIVE12_SYNTH_PRESETS",
    "MAKAM_COMMAS",
    "SCALES",
    "SECTION_COLOR_MAP",
    "build_automation_sweep",
    "build_research_brief",
    "build_section_plan",
    "build_section_timeline",
    "build_snare_roll",
    "check_arrangement_against_bible",
    "check_midi_harmony",
    "chord_pitches",
    "clip_segments",
    "cut_gap",
    "decode_clip_notation",
    "detect_key_from_notes",
    "encode_clip_notation",
    "euclidean_pattern",
    "export_makam_ascl",
    "generate_bassline",
    "generate_chord_progression",
    "generate_drum_pattern",
    "get_genre_blueprint",
    "humanize_notes",
    "invert_notes",
    "list_device_chains",
    "list_live12_synth_presets",
    "name_to_pitch",
    "ornament_notes",
    "pitch_to_name",
    "quantize_notes",
    "read_midi_file",
    "retrograde_notes",
    "scale_pitches",
    "snap_pitch_to_scale",
    "strum_notes",
    "transpose_notes",
    "unroll_notes",
    "validate_research_brief",
    "velocity_curve",
    "verify_arrangement_meters",
    "voice_lead_chord",
    "write_midi_file",
]
