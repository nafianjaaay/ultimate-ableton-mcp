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
from .samples import default_sample_dirs, search_local_samples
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
    "build_m4l_telemetry_patch",
    "build_plugin_rack_adg_xml",
    "build_plugin_rack_from_map",
    "build_vstpreset_info_xml",
    "default_sample_dirs",
    "default_vst3_dirs",
    "diff_als",
    "edit_vital_preset",
    "flatten_plugin_map_params",
    "inspect_extra_preset",
    "inspect_preset_file",
    "lint_als",
    "list_shipped_plugin_maps",
    "load_midi_cc_map",
    "load_shipped_plugin_map",
    "patch_als_safe",
    "read_live_xml",
    "read_vital_preset",
    "read_vst3_moduleinfo",
    "read_vstpreset",
    "scan_installed_vst3s",
    "search_local_samples",
    "summarize_als",
    "vst3_uid_to_int32_tuple",
    "write_m4l_telemetry_patch",
    "write_plugin_rack_adg",
    "write_vstpreset",
]
