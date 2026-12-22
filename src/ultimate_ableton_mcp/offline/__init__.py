"""Offline Ableton project (.als/.adg), VST3 scanner, and preset codecs."""

from .als import diff_als, lint_als, read_live_xml, summarize_als
from .plugin_racks import (
    build_plugin_rack_adg_xml,
    read_vst3_moduleinfo,
    vst3_uid_to_int32_tuple,
    write_plugin_rack_adg,
)
from .vst3_scanner import default_vst3_dirs, load_shipped_plugin_map, scan_installed_vst3s
from .vstpreset import (
    build_vstpreset_info_xml,
    edit_vital_preset,
    inspect_preset_file,
    read_vital_preset,
    read_vstpreset,
    write_vstpreset,
)

__all__ = [
    "build_plugin_rack_adg_xml",
    "build_vstpreset_info_xml",
    "default_vst3_dirs",
    "diff_als",
    "edit_vital_preset",
    "inspect_preset_file",
    "lint_als",
    "load_shipped_plugin_map",
    "read_live_xml",
    "read_vital_preset",
    "read_vst3_moduleinfo",
    "read_vstpreset",
    "scan_installed_vst3s",
    "summarize_als",
    "vst3_uid_to_int32_tuple",
    "write_plugin_rack_adg",
    "write_vstpreset",
]
