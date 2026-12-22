"""VST3 .adg rack generator exposing big plugin parameters (e.g. Serum 2, Pro-Q 4) without manual Configure.

Uses Ableton Live 12's real ``<GroupDevicePreset>`` / ``<Vst3Preset>`` / ``<PluginParameterSettings>``
XML schema (grounded against Live 12.3 Core Library presets and MIT DarkLive/LiveBridge docs).
"""

from __future__ import annotations

import gzip
import json
import re
import struct
from pathlib import Path
from typing import Any
from xml.sax.saxutils import quoteattr

MAX_PARAMETERS = 128
MAX_MACROS = 16
MAX_UINT32 = 0xFFFFFFFF
MACRO_RANGE = (-1000000000, 1000000000)
_XML_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_HEX_RE = re.compile(r"^[0-9A-Fa-f]{32}$")
_PROTECTION = '<OverwriteProtectionNumber Value="3076" />'
_LIVE_HEADER = (
    '<?xml version="1.0" encoding="UTF-8"?>\n'
    '<Ableton MajorVersion="5" MinorVersion="12.0_12120" SchemaChangeCount="5" '
    'Creator="Ableton Live 12.0">\n'
)
_KIND_DEVICE_TYPE = {"instrument": 1, "audio_effect": 2, "midi_effect": 4}


def vst3_uid_to_int32_tuple(hex_uid: str) -> tuple[int, int, int, int]:
    """Convert a 32-char VST3 class ID hex string into Ableton's 4 signed big-endian int32 fields."""
    clean = re.sub(r"[-{}\s]+", "", hex_uid)
    if not _HEX_RE.match(clean):
        raise ValueError(f"Expected 32 hex chars for VST3 class ID, got {hex_uid!r}")
    raw = bytes.fromhex(clean)
    a, b, c, d = struct.unpack(">4i", raw)
    return (int(a), int(b), int(c), int(d))


def _strip_trailing_commas_json(text: str) -> str:
    """Remove JSON5-style trailing commas outside quoted string literals."""
    out: list[str] = []
    in_str = False
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if in_str:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(text[i + 1])
                i += 2
                continue
            if ch == '"':
                in_str = False
        elif ch == '"':
            in_str = True
            out.append(ch)
        else:
            out.append(ch)
        i += 1
    # Only strip trailing commas when followed by whitespace and } or ] outside strings.
    result: list[str] = []
    in_str = False
    i = 0
    cleaned = "".join(out)
    n = len(cleaned)
    while i < n:
        ch = cleaned[i]
        if in_str:
            result.append(ch)
            if ch == "\\" and i + 1 < n:
                result.append(cleaned[i + 1])
                i += 2
                continue
            if ch == '"':
                in_str = False
        elif ch == '"':
            in_str = True
            result.append(ch)
        elif ch == ",":
            j = i + 1
            while j < n and cleaned[j] in " \t\r\n":
                j += 1
            if j < n and cleaned[j] in "}]":
                i += 1
                continue
            result.append(ch)
        else:
            result.append(ch)
        i += 1
    return "".join(result)


def read_vst3_moduleinfo(bundle_path: Path) -> dict[str, Any] | None:
    """Read Audio Module Class metadata from a .vst3 bundle's moduleinfo.json if present."""
    for rel in (Path("Contents/Resources/moduleinfo.json"), Path("Contents/moduleinfo.json")):
        info_path = bundle_path / rel
        if not info_path.is_file():
            continue
        try:
            raw = info_path.read_text(encoding="utf-8", errors="ignore")
            data = json.loads(_strip_trailing_commas_json(raw))
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        for cls in data.get("Classes", []):
            if not isinstance(cls, dict):
                continue
            if cls.get("Category") == "Audio Module Class" and cls.get("CID"):
                try:
                    uid = vst3_uid_to_int32_tuple(str(cls["CID"]))
                except ValueError:
                    continue
                return {
                    "name": cls.get("Name", bundle_path.stem),
                    "cid_hex": cls["CID"],
                    "uid_int32": list(uid),
                }
    return None


def _v(tag: str, value: Any) -> str:
    if isinstance(value, bool):
        value = "true" if value else "false"
    sanitized = _XML_CTRL_RE.sub("", str(value))
    return f"<{tag} Value={quoteattr(sanitized)} />"


def _range_xml(tag: str, low: Any, high: Any) -> str:
    return f"<{tag}><Min Value={quoteattr(str(low))} /><Max Value={quoteattr(str(high))} /></{tag}>"


def _automation_block(tag: str, manual: Any, low: str = "0", high: str = "127", modulation: bool = True) -> str:
    parts = [
        f"<{tag}>",
        '<LomId Value="0" />',
        _v("Manual", manual),
        _range_xml("MidiControllerRange", low, high),
        '<AutomationTarget Id="0"><LockEnvelope Value="0" /></AutomationTarget>',
    ]
    if modulation:
        parts.append('<ModulationTarget Id="0"><LockEnvelope Value="0" /></ModulationTarget>')
    parts.append(f"</{tag}>")
    return "".join(parts)


def _on_block() -> str:
    return (
        '<On><LomId Value="0" /><Manual Value="true" />'
        '<AutomationTarget Id="0"><LockEnvelope Value="0" /></AutomationTarget>'
        '<MidiCCOnOffThresholds><Min Value="64" /><Max Value="127" /></MidiCCOnOffThresholds></On>'
    )


def _default_preset_ref(device_id: str) -> str:
    return (
        '<PresetRef><AbletonDefaultPresetRef Id="0"><FileRef>'
        '<RelativePathType Value="0" /><RelativePath Value="" /><Path Value="" />'
        '<Type Value="2" /><LivePackName Value="" /><LivePackId Value="" />'
        '<OriginalFileSize Value="0" /><OriginalCrc Value="0" /><SourceHint Value="" />'
        f"</FileRef><DeviceId Name={quoteattr(device_id)} /></AbletonDefaultPresetRef></PresetRef>"
    )


def _device_head(user_name: str = "") -> str:
    return (
        '<LomId Value="0" /><LomIdView Value="0" /><IsExpanded Value="true" />'
        '<BreakoutIsExpanded Value="false" />'
        + _on_block()
        + '<ModulationSourceCount Value="0" /><ParametersListWrapper LomId="0" />'
        '<Pointee Id="0" /><LastSelectedTimeableIndex Value="0" />'
        '<LastSelectedClipEnvelopeIndex Value="0" /><LastPresetRef><Value /></LastPresetRef>'
        '<LockedScripts /><IsFolded Value="false" /><ShouldShowPresetName Value="true" />'
        + _v("UserName", user_name)
        + '<Annotation Value="" /><SourceContext><Value /></SourceContext>'
        '<MpePitchBendUsesTuning Value="true" /><ViewData Value="{}" />'
        + _PROTECTION
    )


def _hex_block(data: bytes, width: int = 80) -> str:
    text = data.hex().upper()
    return "\n".join(text[i : i + width] for i in range(0, len(text), width))


def _mixer_preset() -> str:
    return (
        f'<MixerPreset><AbletonDevicePreset Id="0">{_PROTECTION}'
        f'<Device><AudioBranchMixerDevice Id="0">{_device_head()}'
        '<Speaker><LomId Value="0" /><Manual Value="true" />'
        '<AutomationTarget Id="0"><LockEnvelope Value="0" /></AutomationTarget>'
        '<MidiCCOnOffThresholds><Min Value="64" /><Max Value="127" /></MidiCCOnOffThresholds></Speaker>'
        + _automation_block("Volume", 1, "0.0003162277571", "1.99526238")
        + _automation_block("Panorama", 0, "-1", "1")
        + '<SendInfos /><RoutingHelper><Routable><Target Value="AudioOut/None" />'
        '<UpperDisplayString Value="No Output" /><LowerDisplayString Value="" />'
        '<MpeSettings><ZoneType Value="0" /><FirstNoteChannel Value="1" />'
        '<LastNoteChannel Value="15" /></MpeSettings>'
        '<MpePitchBendUsesTuning Value="true" /></Routable><TargetEnum Value="0" />'
        '</RoutingHelper><SendsListWrapper LomId="0" /></AudioBranchMixerDevice></Device>'
        + _default_preset_ref("AudioBranchMixerDevice")
        + "</AbletonDevicePreset></MixerPreset>"
    )


def _macro_section(macro_names: dict[int, str], macro_values: dict[int, float]) -> str:
    parts: list[str] = []
    for i in range(MAX_MACROS):
        parts.append(_automation_block(f"MacroControls.{i}", macro_values.get(i, 0)))
    for i in range(MAX_MACROS):
        parts.append(_v(f"MacroDisplayNames.{i}", macro_names.get(i, f"Macro {i + 1}")))
    for i in range(MAX_MACROS):
        parts.append(_v(f"MacroDefaults.{i}", -1))
    for i in range(MAX_MACROS):
        parts.append(_v(f"MacroAnnotations.{i}", ""))
    for i in range(MAX_MACROS):
        parts.append(_v(f"ForceDisplayGenericValue.{i}", False))
    return "".join(parts)


def _macro_tail() -> str:
    parts = [_v(f"MacroColor.{i}", -1) for i in range(MAX_MACROS)]
    parts.append(
        '<LockId Value="0" /><LockSeal Value="0" /><ChainsListWrapper LomId="0" />'
        '<ReturnChainsListWrapper LomId="0" /><MacroVariations><MacroSnapshots /></MacroVariations>'
    )
    parts.extend(_v(f"ExcludeMacroFromRandomization.{i}", False) for i in range(MAX_MACROS))
    parts.extend(_v(f"ExcludeMacroFromSnapshots.{i}", False) for i in range(MAX_MACROS))
    parts.append(
        '<AreMacroVariationsControlsVisible Value="false" />'
        '<ChainSelectorFilterMidiCtrl Value="false" /><RangeTypeIndex Value="1" />'
        '<ShowsZonesInsteadOfNoteNames Value="false" />'
    )
    return "".join(parts)


def build_plugin_rack_adg_xml(
    plugin_name: str,
    vst3_cid_hex: str,
    parameter_ids: list[int],
    *,
    rack_type: str = "instrument",
    macro_names: list[str] | None = None,
    macro_map: dict[int, int] | None = None,
    processor_state: bytes | None = None,
    controller_state: bytes | None = None,
    rack_name: str | None = None,
) -> bytes:
    """Build a valid gzip-compressed Ableton Live 12 .adg rack exposing up to 128 VST3 ParamIDs."""
    if len(parameter_ids) > MAX_PARAMETERS:
        raise ValueError(f"Ableton rack presets expose at most {MAX_PARAMETERS} configured parameters")
    if rack_type not in ("instrument", "audio_effect"):
        raise ValueError(f"rack_type must be 'instrument' or 'audio_effect', got {rack_type!r}")

    validated_pids: list[int] = []
    for pid in parameter_ids:
        if isinstance(pid, bool) or not isinstance(pid, int) or not 0 <= pid <= MAX_UINT32:
            raise ValueError(f"VST3 ParameterId must be int in 0..{MAX_UINT32}, got {pid!r}")
        validated_pids.append(pid)

    active_macro_map: dict[int, int] = {}
    if macro_map:
        for slot_idx, macro_val in macro_map.items():
            if isinstance(slot_idx, bool) or not isinstance(slot_idx, int) or not 0 <= slot_idx < len(validated_pids):
                raise ValueError(f"macro_map slot index {slot_idx!r} out of range 0..{len(validated_pids) - 1}")
            if isinstance(macro_val, bool) or not isinstance(macro_val, int) or not -1 <= macro_val < MAX_MACROS:
                raise ValueError(f"Macro index for slot {slot_idx} must be int in -1..{MAX_MACROS - 1}, got {macro_val!r}")
            if macro_val >= 0:
                active_macro_map[slot_idx] = macro_val

    uid = vst3_uid_to_int32_tuple(vst3_cid_hex)
    group_tag = "InstrumentGroupDevice" if rack_type == "instrument" else "AudioEffectGroupDevice"
    branch_tag = "InstrumentBranchPreset" if rack_type == "instrument" else "AudioEffectBranchPreset"

    m_names = {i: lbl for i, lbl in enumerate(macro_names[:MAX_MACROS])} if macro_names else {}
    m_vals: dict[int, float] = {}
    visible_macros = 16 if any(i >= 8 for i in m_names) or any(m >= 8 for m in active_macro_map.values()) else 8

    rows: list[str] = []
    for idx, pid in enumerate(validated_pids):
        macro_idx = active_macro_map.get(idx, -1)
        range_el = (
            f'<MidiControllerRange><MidiControllerRange Id="0">'
            f'<Min Value="{MACRO_RANGE[0]}" /><Max Value="{MACRO_RANGE[1]}" />'
            f"</MidiControllerRange></MidiControllerRange>"
            if macro_idx >= 0
            else "<MidiControllerRange />"
        )
        rows.append(
            f'<PluginParameterSettings Id="{idx}">'
            + _v("Index", idx)
            + _v("VisualIndex", idx)
            + _v("ParameterId", pid)
            + '<Type Value="PluginFloatParameter" />'
            + _v("MacroControlIndex", macro_idx)
            + range_el
            + '<LomId Value="0" /></PluginParameterSettings>'
        )
    uid_xml = "<Uid>" + "".join(_v(f"Fields.{i}", val) for i, val in enumerate(uid)) + "</Uid>"
    vst3_preset = (
        f'<Vst3Preset Id="0">{_PROTECTION}'
        '<MpeEnabled Value="0" /><MpeSettings><ZoneType Value="0" />'
        '<FirstNoteChannel Value="1" /><LastNoteChannel Value="15" /></MpeSettings>'
        f'<ParameterSettings>{"".join(rows)}</ParameterSettings>'
        '<IsOn Value="true" /><PowerMacroControlIndex Value="-1" />'
        + _range_xml("PowerMacroMappingRange", 64, 127)
        + '<IsFolded Value="false" /><StoredAllParameters Value="true" />'
        '<DeviceLomId Value="0" /><DeviceViewLomId Value="0" /><IsOnLomId Value="0" />'
        '<ParametersListWrapperLomId Value="0" />'
        + uid_xml
        + _v("DeviceType", _KIND_DEVICE_TYPE[rack_type])
        + f"<ProcessorState>{_hex_block(processor_state) if processor_state else ''}</ProcessorState>"
        + f"<ControllerState>{_hex_block(controller_state) if controller_state else ''}</ControllerState>"
        + _v("Name", plugin_name)
        + "<PresetRef /></Vst3Preset>"
    )

    device_xml = (
        f'<{group_tag} Id="0">'
        + _device_head(rack_name if rack_name is not None else f"UA {plugin_name}")
        + '<Branches /><IsBranchesListVisible Value="false" />'
        '<IsReturnBranchesListVisible Value="false" />'
        '<IsRangesEditorVisible Value="false" /><AreDevicesVisible Value="true" />'
        + _v("NumVisibleMacroControls", visible_macros)
        + _macro_section(m_names, m_vals)
        + _v("AreMacroControlsVisible", bool(m_names or active_macro_map))
        + '<IsAutoSelectEnabled Value="false" />'
        + _automation_block("ChainSelector", 0)
        + '<ChainSelectorRelativePosition Value="-1073741824" />'
        '<ViewsToRestoreWhenUnfolding Value="0" /><ReturnBranches />'
        '<BranchesSplitterProportion Value="0.5" />'
        '<ShowBranchesInSessionMixer Value="false" />'
        + _macro_tail()
        + f"</{group_tag}>"
    )
    zone_xml = (
        '<ZoneSettings><KeyRange><Min Value="0" /><Max Value="127" />'
        '<CrossfadeMin Value="0" /><CrossfadeMax Value="127" /></KeyRange>'
        '<VelocityRange><Min Value="1" /><Max Value="127" />'
        '<CrossfadeMin Value="1" /><CrossfadeMax Value="127" /></VelocityRange></ZoneSettings>'
        if rack_type == "instrument"
        else ""
    )
    branch_xml = (
        f'<{branch_tag} Id="0">'
        + _v("Name", plugin_name)
        + f'<IsSoloed Value="false" /><DevicePresets>{vst3_preset}</DevicePresets>'
        + _mixer_preset()
        + '<BranchSelectorRange><Min Value="0" /><Max Value="0" />'
        '<CrossfadeMin Value="0" /><CrossfadeMax Value="0" /></BranchSelectorRange>'
        '<SessionViewBranchWidth Value="55" /><DocumentColorIndex Value="22" />'
        '<AutoColored Value="true" /><AutoColorScheme Value="0" /><SourceContext />'
        + zone_xml
        + f"</{branch_tag}>"
    )
    xml = (
        _LIVE_HEADER
        + f"<GroupDevicePreset>{_PROTECTION}<Device>{device_xml}</Device>"
        + _default_preset_ref(group_tag)
        + f"<BranchPresets>{branch_xml}</BranchPresets>"
        "<ReturnBranchPresets /></GroupDevicePreset>\n</Ableton>\n"
    )
    return gzip.compress(xml.encode("utf-8"))


def write_plugin_rack_adg(
    output_path: Path,
    plugin_name: str,
    vst3_cid_hex: str,
    parameter_ids: list[int],
    *,
    rack_type: str = "instrument",
    macro_names: list[str] | None = None,
    macro_map: dict[int, int] | None = None,
    processor_state: bytes | None = None,
    controller_state: bytes | None = None,
    rack_name: str | None = None,
) -> Path:
    data = build_plugin_rack_adg_xml(
        plugin_name,
        vst3_cid_hex,
        parameter_ids,
        rack_type=rack_type,
        macro_names=macro_names,
        macro_map=macro_map,
        processor_state=processor_state,
        controller_state=controller_state,
        rack_name=rack_name,
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(data)
    return output_path
