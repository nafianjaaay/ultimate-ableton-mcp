"""Offline Ableton project (.als/.adg), VST3 scanner, and preset codecs."""

from .als import diff_als, lint_als, read_live_xml, summarize_als
from .m4l_builder import build_m4l_telemetry_patch, write_m4l_telemetry_patch
from .plugin_racks import (
    build_plugin_rack_adg_xml,
    read_vst3_moduleinfo,
    vst3_uid_to_int32_tuple,
    write_plugin_rack_adg,
)
from .preset_formats import inspect_extra_preset, patch_als_safe
from .sample_deep import compare_samples, inspect_sample_deep
from .sample_indexer import (
    build_coherent_kit,
    camelot_distance,
    default_index_path,
    index_sample_pack,
    query_indexed_samples,
    semitone_shift_between,
)
from .samples import default_sample_dirs, search_local_samples
from .serum2_presets import (
    build_live12_serum2_states,
    build_serum2_rack_with_preset,
    inspect_serum2_preset,
    match_presets_to_samples,
    serum2_load_checklist,
)
from .serum2_synth import (
    SERUM2_ARCHETYPES,
    analyze_serum2_preset,
    create_serum2_preset,
    diff_serum2_presets,
    recipe_from_audio,
    search_serum2_presets,
)
from .vst3_scanner import (
    build_plugin_rack_from_map,
    default_vst3_dirs,
    flatten_plugin_map_params,
    list_shipped_plugin_maps,
    load_midi_cc_map,
    load_shipped_plugin_map,
    scan_installed_vst3s,
)
from .vstpreset import (
    build_vstpreset_info_xml,
    edit_vital_preset,
    inspect_preset_file,
    read_vital_preset,
    read_vstpreset,
    write_vstpreset,
)

__all__ = [
    "SERUM2_ARCHETYPES",
    "analyze_serum2_preset",
    "build_coherent_kit",
    "build_live12_serum2_states",
    "build_m4l_telemetry_patch",
    "build_plugin_rack_adg_xml",
    "build_plugin_rack_from_map",
    "build_serum2_rack_with_preset",
    "build_vstpreset_info_xml",
    "camelot_distance",
    "compare_samples",
    "create_serum2_preset",
    "default_index_path",
    "default_sample_dirs",
    "default_vst3_dirs",
    "diff_als",
    "diff_serum2_presets",
    "edit_vital_preset",
    "flatten_plugin_map_params",
    "index_sample_pack",
    "inspect_extra_preset",
    "inspect_preset_file",
    "inspect_sample_deep",
    "inspect_serum2_preset",
    "lint_als",
    "list_shipped_plugin_maps",
    "load_midi_cc_map",
    "load_shipped_plugin_map",
    "match_presets_to_samples",
    "patch_als_safe",
    "query_indexed_samples",
    "read_live_xml",
    "read_vital_preset",
    "read_vst3_moduleinfo",
    "read_vstpreset",
    "recipe_from_audio",
    "scan_installed_vst3s",
    "search_local_samples",
    "search_serum2_presets",
    "semitone_shift_between",
    "serum2_load_checklist",
    "summarize_als",
    "vst3_uid_to_int32_tuple",
    "write_m4l_telemetry_patch",
    "write_plugin_rack_adg",
    "write_vstpreset",
]
