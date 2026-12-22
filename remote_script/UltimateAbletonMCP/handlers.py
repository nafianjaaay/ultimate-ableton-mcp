"""Command handlers executing against Ableton's Live Object Model (or headless simulator)."""

from __future__ import annotations

import json
import time
from typing import Any

from .concurrency import (
    NOTE_FIELDS,
    SHORT_KEYS,
    ConcurrencyError,
    ConcurrencyStore,
    compact_note,
    normalize_note,
)
from .handlers_ext import ExtendedHandlersMixin
from .handlers_p0 import P0HandlersMixin
from .handlers_p1 import P1HandlersMixin
from .protocol import (
    CAPABILITIES,
    PROTOCOL_VERSION,
    SCRIPT_VERSION,
    UNDO_EXCLUDED_FIELDS,
    db_to_volume,
    finite_float,
    volume_to_db,
)

try:
    import Live.Clip  # type: ignore
except ImportError:
    Live = None  # Outside Ableton Live (tests/simulator).

SHORT_TO_FULL = {short: full for full, short in SHORT_KEYS.items()}


def _to_live_note_specs(notes: list[dict[str, Any]]) -> Any:
    """Convert normalized note dicts to Live.Clip.MidiNoteSpecification tuple when inside Live."""
    spec_cls = getattr(getattr(Live, "Clip", None), "MidiNoteSpecification", None) if Live is not None else None
    if spec_cls is not None:
        return tuple(
            spec_cls(**{k: n[k] for k in NOTE_FIELDS if k in n})
            for n in notes
        )
    return [dict(n) for n in notes]

SET_MEMORY_KEY = "ultimate_ableton_mcp_memory"
SET_BRIEF_KEY = "ultimate_ableton_mcp_brief"
MEMORY_LIMIT = 60


def _obj_id(obj: Any, fallback: str) -> str:
    val = getattr(obj, "_live_ptr", None)
    if val is None:
        val = getattr(obj, "live_id", None)
    return str(val) if val is not None else fallback


def _safe_get(obj: Any, attr: str, default: Any = None) -> Any:
    try:
        return getattr(obj, attr)
    except Exception:
        return default


def _note_from_live(n: Any) -> dict[str, Any]:
    if isinstance(n, dict):
        return normalize_note(n)
    return normalize_note({
        "note_id": _safe_get(n, "note_id", 0),
        "pitch": _safe_get(n, "pitch", 60),
        "start_time": _safe_get(n, "start_time", 0.0),
        "duration": _safe_get(n, "duration", 0.25),
        "velocity": _safe_get(n, "velocity", 100.0),
        "mute": _safe_get(n, "mute", False),
        "probability": _safe_get(n, "probability", 1.0),
        "velocity_deviation": _safe_get(n, "velocity_deviation", 0.0),
        "release_velocity": _safe_get(n, "release_velocity", 64.0),
    })


def _clip_meta(clip: Any) -> dict[str, Any]:
    return {
        "length": round(float(_safe_get(clip, "length", 0.0)), 6),
        "loop_start": round(float(_safe_get(clip, "loop_start", 0.0)), 6),
        "loop_end": round(float(_safe_get(clip, "loop_end", 0.0)), 6),
        "looping": bool(_safe_get(clip, "looping", True)),
        "start_marker": round(float(_safe_get(clip, "start_marker", 0.0)), 6),
        "end_marker": round(float(_safe_get(clip, "end_marker", 0.0)), 6),
        "is_midi_clip": bool(_safe_get(clip, "is_midi_clip", True)),
    }


def _structure_payload(song: Any) -> dict[str, Any]:
    tracks = []
    for idx, t in enumerate(song.tracks):
        tracks.append({
            "index": idx,
            "id": _obj_id(t, f"t{idx}"),
            "name": str(_safe_get(t, "name", "")),
            "is_midi": bool(_safe_get(t, "has_midi_input", False)),
            "devices": [
                {"index": di, "id": _obj_id(d, f"d{idx}_{di}"), "name": str(_safe_get(d, "name", ""))}
                for di, d in enumerate(_safe_get(t, "devices", []))
            ],
        })
    return {
        "tracks": tracks,
        "return_count": len(_safe_get(song, "return_tracks", [])),
        "scene_count": len(_safe_get(song, "scenes", [])),
    }


def _resolve_track(song: Any, params: dict[str, Any]) -> tuple[Any, str]:
    track_id = params.get("track_id")
    if track_id is not None:
        tid = str(track_id)
        for i, t in enumerate(song.tracks):
            if _obj_id(t, f"t{i}") == tid:
                return t, f"track:{i}"
        for i, t in enumerate(_safe_get(song, "return_tracks", [])):
            if _obj_id(t, f"r{i}") == tid:
                return t, f"return:{i}"
        master = _safe_get(song, "master_track", None)
        if master is not None and (_obj_id(master, "master") == tid or tid == "master"):
            return master, "master"
        raise ValueError(f"Track id '{tid}' not found")

    if params.get("is_master") or params.get("track_index") == -1:
        return song.master_track, "master"
    if params.get("master"):
        raise ValueError("Use 'is_master': true (not 'master') to target the Master track.")
    if params.get("is_return"):
        ridx = int(params.get("track_index", 0))
        return song.return_tracks[ridx], f"return:{ridx}"
    if "return_index" in params:
        raise ValueError("Use 'is_return': true with 'track_index': N (not 'return_index') to target a Return track.")
    idx = int(params.get("track_index", 0))
    return song.tracks[idx], f"track:{idx}"


def _resolve_clip(song: Any, params: dict[str, Any]) -> tuple[Any, Any, str]:
    clip_id = params.get("clip_id")
    if clip_id is not None:
        cid = str(clip_id)
        for ti, t in enumerate(song.tracks):
            for si, slot in enumerate(_safe_get(t, "clip_slots", [])):
                if _safe_get(slot, "has_clip", False):
                    c = slot.clip
                    if _obj_id(c, f"c{ti}_{si}") == cid:
                        return c, t, cid
            for ai, c in enumerate(_safe_get(t, "arrangement_clips", [])):
                if _obj_id(c, f"ac{ti}_{ai}") == cid:
                    return c, t, cid
        raise ValueError(f"Clip id '{cid}' not found")

    track, tlabel = _resolve_track(song, params)
    scene_index = int(params.get("scene_index", params.get("clip_index", 0)))
    slot = track.clip_slots[scene_index]
    if not slot.has_clip:
        raise ValueError(f"No clip in {tlabel} slot {scene_index}")
    c = slot.clip
    return c, track, _obj_id(c, f"c_{tlabel}_{scene_index}")


def _read_clip_notes_raw(clip: Any, scope: tuple[Any, ...] | None = None) -> list[dict[str, Any]]:
    if hasattr(clip, "get_notes_extended"):
        if scope is not None:
            fp, ps, ft, ts = scope
            raw = clip.get_notes_extended(fp, ps, ft, ts)
        else:
            raw = clip.get_all_notes_extended() if hasattr(clip, "get_all_notes_extended") else clip.get_notes_extended(0, 128, 0.0, float(clip.length))
        return [_note_from_live(n) for n in raw]
    return [_note_from_live(n) for n in _safe_get(clip, "notes", [])]


def _resolve_device(track: Any, params: dict[str, Any]) -> Any:
    devices = list(_safe_get(track, "devices", []))
    device_id = params.get("device_id")
    if device_id is not None:
        did = str(device_id)
        for i, d in enumerate(devices):
            if _obj_id(d, f"d{i}") == did:
                return d
            for ci, chain in enumerate(_safe_get(d, "chains", [])):
                for di2, cd in enumerate(_safe_get(chain, "devices", [])):
                    if _obj_id(cd, f"d{i}_c{ci}_{di2}") == did:
                        return cd
        raise ValueError(f"Device id '{did}' not found")

    path = params.get("device_path")
    if isinstance(path, list) and path:
        curr = devices[int(path[0])]
        for seg in path[1:]:
            if isinstance(seg, dict) and "chain" in seg:
                curr = curr.chains[int(seg["chain"])]
            elif isinstance(seg, dict) and "device" in seg:
                curr = curr.devices[int(seg["device"])]
            elif isinstance(seg, int):
                curr = curr.devices[seg]
        return curr

    idx = int(params.get("device_index", 0))
    return devices[idx]


def _run_undo_step(song: Any, fn: Any) -> Any:
    begun = False
    if hasattr(song, "begin_undo_step"):
        song.begin_undo_step()
        begun = True
    try:
        return fn()
    finally:
        if begun and hasattr(song, "end_undo_step"):
            song.end_undo_step()


class LiveCommandDispatcher(ExtendedHandlersMixin, P0HandlersMixin, P1HandlersMixin):
    """Executes protocol v2 commands synchronously on Live's main thread."""

    def __init__(self, song: Any, application: Any = None, browser: Any = None):
        self.song = song
        self.app = application
        self.browser = browser
        self.concurrency = ConcurrencyStore()

    def _is_recording(self) -> bool:
        return bool(
            _safe_get(self.song, "record_mode", False)
            or _safe_get(self.song, "session_record", False)
        )

    def dispatch(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        if not isinstance(method, str) or not method:
            raise ValueError("method must be a non-empty string")
        if params is None:
            params = {}
        if not isinstance(params, dict):
            raise ValueError("params must be an object")
        op_id = params.get("operation_id")
        if op_id is not None and not isinstance(op_id, str):
            raise ValueError("operation_id must be a string")
        if op_id:
            replayed = self.concurrency.check_receipt(op_id, {"method": method, "params": params})
            if replayed is not None:
                return replayed

        handler = getattr(self, f"cmd_{method}", None)
        if handler is None:
            raise ValueError(f"Unknown command '{method}'")
        result = handler(params)
        if op_id and isinstance(result, dict):
            self.concurrency.store_receipt(op_id, {"method": method, "params": params}, result)
        return result

    def cmd_handshake(self, params: dict[str, Any]) -> dict[str, Any]:
        return {
            "protocol_version": PROTOCOL_VERSION,
            "script_version": SCRIPT_VERSION,
            "capabilities": list(CAPABILITIES),
            "live_version": str(self.app.get_major_version()) + "." + str(self.app.get_minor_version())
            if self.app and hasattr(self.app, "get_major_version")
            else "unknown",
            "undo_excluded": sorted(UNDO_EXCLUDED_FIELDS),
        }

    def cmd_get_project_state(self, params: dict[str, Any]) -> dict[str, Any]:
        struct = _structure_payload(self.song)
        rev = self.concurrency.compute_project_rev(struct)
        return {"project_rev": rev, **struct}

    def cmd_get_session_overview(self, params: dict[str, Any]) -> dict[str, Any]:
        struct = _structure_payload(self.song)
        project_rev = self.concurrency.compute_project_rev(struct)
        tracks_out = []
        for idx, t in enumerate(self.song.tracks):
            mixer = _safe_get(t, "mixer_device", None)
            vol = float(_safe_get(_safe_get(mixer, "volume", None), "value", 0.85))
            pan = float(_safe_get(_safe_get(mixer, "panning", None), "value", 0.0))
            sends = [round(float(_safe_get(s, "value", 0.0)), 4) for s in _safe_get(mixer, "sends", [])]
            clips_out = []
            for si, slot in enumerate(_safe_get(t, "clip_slots", [])):
                if _safe_get(slot, "has_clip", False):
                    c = slot.clip
                    clips_out.append({
                        "scene_index": si,
                        "clip_id": _obj_id(c, f"c{idx}_{si}"),
                        "name": str(_safe_get(c, "name", "")),
                        "length": float(_safe_get(c, "length", 0.0)),
                        "is_midi": bool(_safe_get(c, "is_midi_clip", True)),
                    })
            tracks_out.append({
                "index": idx,
                "track_id": _obj_id(t, f"t{idx}"),
                "name": str(_safe_get(t, "name", "")),
                "type": "group" if _safe_get(t, "is_foldable", False) else ("midi" if _safe_get(t, "has_midi_input", False) else "audio"),
                "mute": bool(_safe_get(t, "mute", False)),
                "solo": bool(_safe_get(t, "solo", False)),
                "arm": bool(_safe_get(t, "arm", False)),
                "volume": round(vol, 4),
                "volume_db": volume_to_db(vol),
                "pan": round(pan, 4),
                "sends": sends,
                "meter_left": round(float(_safe_get(t, "output_meter_left", 0.0)), 4),
                "meter_right": round(float(_safe_get(t, "output_meter_right", 0.0)), 4),
                "devices": [
                    {"index": di, "device_id": _obj_id(d, f"d{idx}_{di}"), "name": str(_safe_get(d, "name", "")), "class_name": str(_safe_get(d, "class_name", ""))}
                    for di, d in enumerate(_safe_get(t, "devices", []))
                ],
                "clips": clips_out,
                "arrangement_clip_count": len(_safe_get(t, "arrangement_clips", [])),
            })

        master = _safe_get(self.song, "master_track", None)
        master_vol = float(_safe_get(_safe_get(_safe_get(master, "mixer_device", None), "volume", None), "value", 0.85))
        return {
            "project_rev": project_rev,
            "tempo": float(_safe_get(self.song, "tempo", 120.0)),
            "signature_numerator": int(_safe_get(self.song, "signature_numerator", 4)),
            "signature_denominator": int(_safe_get(self.song, "signature_denominator", 4)),
            "is_playing": bool(_safe_get(self.song, "is_playing", False)),
            "current_song_time": round(float(_safe_get(self.song, "current_song_time", 0.0)), 4),
            "root_note": int(_safe_get(self.song, "root_note", 0)),
            "scale_name": str(_safe_get(self.song, "scale_name", "Major")),
            "groove_amount": float(_safe_get(self.song, "groove_amount", 0.0)),
            "loop": bool(_safe_get(self.song, "loop", False)),
            "loop_start": float(_safe_get(self.song, "loop_start", 0.0)),
            "loop_length": float(_safe_get(self.song, "loop_length", 4.0)),
            "back_to_arranger": bool(_safe_get(self.song, "back_to_arranger", False)),
            "track_count": len(tracks_out),
            "tracks": tracks_out,
            "return_tracks": [
                {"index": ri, "track_id": _obj_id(r, f"r{ri}"), "name": str(_safe_get(r, "name", ""))}
                for ri, r in enumerate(_safe_get(self.song, "return_tracks", []))
            ],
            "scenes": [
                {"index": si, "name": str(_safe_get(s, "name", ""))}
                for si, s in enumerate(_safe_get(self.song, "scenes", []))
            ],
            "cue_points": [
                {"name": str(_safe_get(cp, "name", "")), "time": float(_safe_get(cp, "time", 0.0))}
                for cp in _safe_get(self.song, "cue_points", [])
            ],
            "master": {
                "volume": round(master_vol, 4),
                "volume_db": volume_to_db(master_vol),
                "meter_left": round(float(_safe_get(master, "output_meter_left", 0.0)), 4),
                "meter_right": round(float(_safe_get(master, "output_meter_right", 0.0)), 4),
                "devices": [str(_safe_get(d, "name", "")) for d in _safe_get(master, "devices", [])],
            },
            "brief": self._get_set_data(SET_BRIEF_KEY),
            "memory": self._get_set_data(SET_MEMORY_KEY) or [],
        }

    def cmd_transport(self, params: dict[str, Any]) -> dict[str, Any]:
        action = str(params.get("action", "status"))
        if action == "play":
            self.song.start_playing()
        elif action == "stop":
            self.song.stop_playing()
        elif action == "continue":
            self.song.continue_playing()
        elif action == "record":
            self.song.record_mode = bool(params.get("enabled", True))
        elif action == "undo":
            if getattr(self.song, "can_undo", True):
                self.song.undo()
        elif action == "redo":
            if getattr(self.song, "can_redo", True):
                self.song.redo()
        elif action == "capture_midi":
            self.song.capture_midi()
        elif action == "back_to_arranger":
            self.song.back_to_arranger = False
        elif action == "jump_to_time":
            self.song.current_song_time = finite_float(params.get("time", 0.0), "time", 0.0)
        elif action == "set_loop":
            self.song.loop = bool(params.get("enabled", True))
            has_start = "start" in params
            has_length = "length" in params
            if has_start and has_length:
                new_start = finite_float(params["start"], "start", 0.0)
                new_len = finite_float(params["length"], "length", 0.0625)
                cur_start = float(_safe_get(self.song, "loop_start", 0.0))
                # Avoid 'Cannot set the Loopstart behind the Songlength' when shifting forward.
                if new_start >= cur_start:
                    self.song.loop_length = new_len
                    self.song.loop_start = new_start
                else:
                    self.song.loop_start = new_start
                    self.song.loop_length = new_len
            elif has_start:
                self.song.loop_start = finite_float(params["start"], "start", 0.0)
            elif has_length:
                self.song.loop_length = finite_float(params["length"], "length", 0.0625)
        elif action != "status":
            raise ValueError(f"Unsupported transport action '{action}'")
        return {
            "action": action,
            "is_playing": bool(_safe_get(self.song, "is_playing", False)),
            "record_mode": bool(_safe_get(self.song, "record_mode", False)),
            "current_song_time": float(_safe_get(self.song, "current_song_time", 0.0)),
            "back_to_arranger_lit": bool(_safe_get(self.song, "back_to_arranger", False)),
            "arrangement_active": not bool(_safe_get(self.song, "back_to_arranger", False)),
        }

    def cmd_set_song_properties(self, params: dict[str, Any]) -> dict[str, Any]:
        changed: dict[str, Any] = {}

        def _apply() -> None:
            if "tempo" in params:
                t = float(params["tempo"])
                if not 20.0 <= t <= 999.0:
                    raise ValueError("tempo must be between 20 and 999 BPM")
                self.song.tempo = t
                changed["tempo"] = t
            if "signature_numerator" in params:
                self.song.signature_numerator = int(params["signature_numerator"])
                changed["signature_numerator"] = self.song.signature_numerator
            if "signature_denominator" in params:
                self.song.signature_denominator = int(params["signature_denominator"])
                changed["signature_denominator"] = self.song.signature_denominator
            if "root_note" in params:
                self.song.root_note = int(params["root_note"]) % 12
                changed["root_note"] = self.song.root_note
            if "scale_name" in params:
                self.song.scale_name = str(params["scale_name"])
                changed["scale_name"] = self.song.scale_name
            if "groove_amount" in params:
                self.song.groove_amount = max(0.0, min(1.0, float(params["groove_amount"])))
                changed["groove_amount"] = self.song.groove_amount
            if "metronome" in params:
                self.song.metronome = bool(params["metronome"])
                changed["metronome"] = self.song.metronome

        _run_undo_step(self.song, _apply)
        return {"changed": changed}

    def cmd_create_track(self, params: dict[str, Any]) -> dict[str, Any]:
        self.concurrency.verify_project_rev(params.get("expected_project_rev"), _structure_payload(self.song))
        kind = str(params.get("kind", "midi")).lower()
        index = int(params.get("index", -1))
        name = params.get("name")

        def _apply() -> Any:
            if kind == "midi":
                self.song.create_midi_track(index)
                t = self.song.tracks[index if index >= 0 else -1]
            elif kind == "audio":
                self.song.create_audio_track(index)
                t = self.song.tracks[index if index >= 0 else -1]
            elif kind == "return":
                self.song.create_return_track()
                t = self.song.return_tracks[-1]
            else:
                raise ValueError(f"Unsupported track kind '{kind}'")
            if name:
                t.name = str(name)
            return t

        t = _run_undo_step(self.song, _apply)
        new_struct = _structure_payload(self.song)
        return {
            "track_id": _obj_id(t, "new"),
            "name": str(t.name),
            "kind": kind,
            "project_rev": self.concurrency.compute_project_rev(new_struct),
            "undo_excluded": ["track_name"] if name else [],
        }

    def cmd_delete_track(self, params: dict[str, Any]) -> dict[str, Any]:
        self.concurrency.verify_project_rev(params.get("expected_project_rev"), _structure_payload(self.song))
        target, label = _resolve_track(self.song, params)
        if label == "master":
            raise ValueError("Cannot delete master track")
        idx = int(label.split(":")[1])
        deleted_id = _obj_id(target, label)

        def _apply() -> None:
            if label.startswith("return:"):
                self.song.delete_return_track(idx)
            else:
                self.song.delete_track(idx)

        _run_undo_step(self.song, _apply)
        new_struct = _structure_payload(self.song)
        return {"deleted": deleted_id, "project_rev": self.concurrency.compute_project_rev(new_struct)}

    def cmd_set_track_mixer(self, params: dict[str, Any]) -> dict[str, Any]:
        track, label = _resolve_track(self.song, params)
        is_master = label == "master"
        mixer = track.mixer_device
        changed: dict[str, Any] = {}
        undo_excluded: list[str] = []

        def _apply() -> None:
            if "name" in params:
                track.name = str(params["name"])
                changed["name"] = track.name
                undo_excluded.append("track_name")
            if "volume_db" in params:
                vdb = finite_float(params["volume_db"], "volume_db")
                val = db_to_volume(vdb)
                mixer.volume.value = val
                changed["volume_db"] = vdb
                changed["volume"] = val
            elif "volume" in params:
                val = finite_float(params["volume"], "volume", 0.0, 1.0)
                mixer.volume.value = val
                changed["volume"] = val
                changed["volume_db"] = volume_to_db(val)
            if "pan" in params:
                val = finite_float(params["pan"], "pan", -1.0, 1.0)
                mixer.panning.value = val
                changed["pan"] = val
            if "mute" in params:
                if is_master:
                    raise ValueError("Cannot mute master track")
                track.mute = bool(params["mute"])
                changed["mute"] = track.mute
            if "solo" in params:
                if is_master:
                    raise ValueError("Cannot solo master track")
                track.solo = bool(params["solo"])
                changed["solo"] = track.solo
                undo_excluded.append("solo")
            if "arm" in params:
                if not _safe_get(track, "can_be_armed", False) and (is_master or label.startswith("return:")):
                    raise ValueError(f"Track '{label}' cannot be armed")
                track.arm = bool(params["arm"])
                changed["arm"] = track.arm
                undo_excluded.append("arm")
            if "sends" in params and isinstance(params["sends"], dict):
                if is_master:
                    raise ValueError("Master track has no sends")
                sends = list(_safe_get(mixer, "sends", []))
                for sidx_s, sval in params["sends"].items():
                    sidx = int(sidx_s)
                    if not (0 <= sidx < len(sends)):
                        raise IndexError(f"send index {sidx} out of range")
                    sends[sidx].value = finite_float(sval, f"sends[{sidx}]", 0.0, 1.0)
                changed["sends"] = params["sends"]

        _run_undo_step(self.song, _apply)
        return {"track_id": _obj_id(track, ""), "changed": changed, "undo_excluded": undo_excluded}

    def cmd_create_clip(self, params: dict[str, Any]) -> dict[str, Any]:
        track, label = _resolve_track(self.song, params)
        if label == "master" or label.startswith("return:"):
            raise ValueError(f"Cannot create clip on '{label}' track")
        if not bool(_safe_get(track, "has_midi_input", True)):
            raise ValueError("create_clip requires a MIDI track")
        scene_index = int(params.get("scene_index", 0))
        slots = list(track.clip_slots)
        if not (0 <= scene_index < len(slots)):
            raise IndexError(f"scene_index {scene_index} out of range")
        length = finite_float(params.get("length", 4.0), "length", 0.0625, 10000.0)
        name = params.get("name")
        slot = slots[scene_index]
        if slot.has_clip:
            raise ValueError(f"Clip slot {scene_index} already has a clip")

        def _apply() -> Any:
            slot.create_clip(length)
            c = slot.clip
            if name:
                c.name = str(name)
            return c

        c = _run_undo_step(self.song, _apply)
        cid = _obj_id(c, f"c_{scene_index}")
        snap = self.concurrency.record_clip_state(cid, _read_clip_notes_raw(c), _clip_meta(c))
        return {"clip_id": cid, "name": str(c.name), "length": float(c.length), "rev": snap.rev}

    def cmd_get_clip_notes(self, params: dict[str, Any]) -> dict[str, Any]:
        clip, _, cid = _resolve_clip(self.song, params)
        range_keys = ("from_pitch", "pitch_span", "from_time", "time_span")
        provided = [k for k in range_keys if k in params and params[k] is not None]
        if provided and len(provided) != 4:
            raise ValueError("Supply all four range keys (from_pitch, pitch_span, from_time, time_span) or none")
        scope = (
            int(params["from_pitch"]),
            int(params["pitch_span"]),
            float(params["from_time"]),
            float(params["time_span"]),
        ) if provided else None
        notes = _read_clip_notes_raw(clip, scope)
        meta = _clip_meta(clip)
        snap = self.concurrency.record_clip_state(cid, notes, meta, scope=scope)
        since_rev = params.get("since_rev")
        if since_rev:
            return self.concurrency.compute_delta(cid, str(since_rev), snap)
        return {
            "clip_id": cid,
            "mode": "full",
            "rev": snap.rev,
            "notes": [compact_note(n) for n in snap.notes_by_id.values()],
            "meta": meta,
        }

    def _mutate_clip_notes(self, clip: Any, cid: str, expected_rev: str | None, require_full: bool, mutator: Any) -> dict[str, Any]:
        if not bool(_safe_get(clip, "is_midi_clip", True)):
            raise ValueError("MIDI note operations require a MIDI clip")
        if self._is_recording():
            raise ConcurrencyError("RECORDING_ACTIVE", "Stop recording before editing MIDI notes.", "stop_recording")
        scope = None if require_full else self.concurrency.peek_snapshot_scope(cid, expected_rev)
        before_list = _read_clip_notes_raw(clip, scope=scope)
        meta = _clip_meta(clip)
        snap = self.concurrency.verify_clip_write(cid, expected_rev, before_list, meta, require_full_scope=require_full)

        def _apply() -> None:
            mutator(clip)

        _run_undo_step(self.song, _apply)
        # Consume expected_rev only after mutation succeeds.
        self.concurrency.mark_consumed(cid, snap.rev)
        after_list = _read_clip_notes_raw(clip, scope=snap.scope)
        new_meta = _clip_meta(clip)
        new_snap = self.concurrency.record_clip_state(cid, after_list, new_meta, scope=snap.scope)
        hid = self.concurrency.record_undo(cid, snap.notes_by_id, new_snap.notes_by_id)
        return {"status": "ok", "clip_id": cid, "rev": new_snap.rev, "history_id": hid, "note_count": len(after_list)}

    def cmd_replace_clip_notes(self, params: dict[str, Any]) -> dict[str, Any]:
        clip, _, cid = _resolve_clip(self.song, params)
        new_notes = [normalize_note(n) for n in params.get("notes", [])]

        def _do(c: Any) -> None:
            if hasattr(c, "remove_notes_extended"):
                c.remove_notes_extended(0, 128, -1000.0, 100000.0)
                c.add_new_notes(_to_live_note_specs(new_notes))
            else:
                c.notes = list(new_notes)

        return self._mutate_clip_notes(clip, cid, params.get("expected_rev"), True, _do)

    def cmd_add_notes_to_clip(self, params: dict[str, Any]) -> dict[str, Any]:
        clip, _, cid = _resolve_clip(self.song, params)
        new_notes = [normalize_note(n) for n in params.get("notes", [])]

        def _do(c: Any) -> None:
            if hasattr(c, "add_new_notes"):
                c.add_new_notes(_to_live_note_specs(new_notes))
            else:
                c.notes.extend(new_notes)

        return self._mutate_clip_notes(clip, cid, params.get("expected_rev"), False, _do)

    def cmd_modify_clip_notes(self, params: dict[str, Any]) -> dict[str, Any]:
        clip, _, cid = _resolve_clip(self.song, params)
        patches = params.get("patches", [])
        patch_ids = [int(p["note_id"]) for p in patches]
        if len(patch_ids) != len(set(patch_ids)):
            raise ValueError("Duplicate note_id in patches")

        def _expand_patch(p: dict[str, Any]) -> dict[str, Any]:
            out: dict[str, Any] = {}
            for k, v in p.items():
                if k in ("note_id", "id"):
                    continue
                out[SHORT_TO_FULL.get(k, k)] = v
            return out

        def _do(c: Any) -> None:
            existing = {n["note_id"]: n for n in _read_clip_notes_raw(c)}
            expanded_by_id: dict[int, dict[str, Any]] = {}
            for p in patches:
                nid = int(p["note_id"])
                if nid not in existing:
                    raise ValueError(f"Unknown note_id {nid}")
                exp = _expand_patch(p)
                expanded_by_id[nid] = exp
                existing[nid] = normalize_note({**existing[nid], **exp})
            if hasattr(c, "apply_note_modifications"):
                # Inside Live, mutate native MidiNoteVector objects in-place (Boost.Python requires the vector type, not a Python list).
                if Live is not None and hasattr(c, "get_all_notes_extended"):
                    raw_vec = c.get_all_notes_extended()
                    mutated_any = False
                    for obj in raw_vec:
                        nid = int(getattr(obj, "note_id", -1))
                        if nid in expanded_by_id:
                            norm = existing[nid]
                            for fk in expanded_by_id[nid]:
                                if fk in norm:
                                    setattr(obj, fk, norm[fk])
                            mutated_any = True
                    if mutated_any:
                        c.apply_note_modifications(raw_vec)
                else:
                    c.apply_note_modifications(list(existing.values()))
            elif hasattr(c, "remove_notes_extended"):
                c.remove_notes_extended(0, 128, -1000.0, 100000.0)
                c.add_new_notes(_to_live_note_specs(list(existing.values())))
            else:
                c.notes = list(existing.values())

        return self._mutate_clip_notes(clip, cid, params.get("expected_rev"), False, _do)

    def cmd_rollback_by_history_id(self, params: dict[str, Any]) -> dict[str, Any]:
        clip, _, cid = _resolve_clip(self.song, params)
        if not bool(_safe_get(clip, "is_midi_clip", True)):
            raise ValueError("MIDI rollback requires a MIDI clip")
        hid = str(params["history_id"])
        before_list = _read_clip_notes_raw(clip)
        meta = _clip_meta(clip)
        snap = self.concurrency.verify_clip_write(cid, params.get("expected_rev"), before_list, meta, require_full_scope=True)
        ids_del, notes_restore, patches = self.concurrency.plan_selective_rollback(hid, cid, before_list)

        def _apply() -> None:
            curr = {n["note_id"]: n for n in _read_clip_notes_raw(clip)}
            for nid in ids_del:
                curr.pop(nid, None)
            for p in patches:
                nid = int(p["note_id"])
                if nid in curr:
                    curr[nid] = normalize_note({**curr[nid], **{k: v for k, v in p.items() if k != "note_id"}})
            final_notes = list(curr.values()) + [normalize_note(n) for n in notes_restore]
            if hasattr(clip, "remove_notes_extended"):
                clip.remove_notes_extended(0, 128, -1000.0, 100000.0)
                clip.add_new_notes(_to_live_note_specs(final_notes))
            else:
                clip.notes = final_notes

        _run_undo_step(self.song, _apply)
        self.concurrency.mark_consumed(cid, snap.rev)
        self.concurrency.mark_undo_consumed(hid)
        after_list = _read_clip_notes_raw(clip)
        new_snap = self.concurrency.record_clip_state(cid, after_list, _clip_meta(clip))
        return {"status": "ok", "rolled_back": hid, "clip_id": cid, "rev": new_snap.rev}

    def cmd_get_device_parameters(self, params: dict[str, Any]) -> dict[str, Any]:
        track, _ = _resolve_track(self.song, params)
        device = _resolve_device(track, params)
        out = []
        for idx, p in enumerate(_safe_get(device, "parameters", [])):
            val = float(_safe_get(p, "value", 0.0))
            if hasattr(p, "str_for_value"):
                try:
                    disp = str(p.str_for_value(val))
                except Exception:
                    disp = f"{val:.4f}"
            else:
                disp = f"{val:.4f}"
            out.append({
                "index": idx,
                "name": str(_safe_get(p, "name", "")),
                "value": val,
                "min": float(_safe_get(p, "min", 0.0)),
                "max": float(_safe_get(p, "max", 1.0)),
                "display": disp,
            })
        return {"device_id": _obj_id(device, ""), "name": str(_safe_get(device, "name", "")), "parameters": out}

    def cmd_set_device_parameters(self, params: dict[str, Any]) -> dict[str, Any]:
        track, _ = _resolve_track(self.song, params)
        device = _resolve_device(track, params)
        values: dict[str, Any] = params.get("values", {})
        by_name = {str(p.name).lower(): p for p in _safe_get(device, "parameters", [])}
        updated: dict[str, Any] = {}

        def _apply() -> None:
            for key, raw in values.items():
                p = by_name.get(key.lower())
                if p is None:
                    raise ValueError(f"Parameter '{key}' not found on device '{device.name}'")
                if not getattr(p, "is_enabled", True):
                    raise ValueError(f"Parameter '{p.name}' is disabled or macro-mapped")
                p.value = finite_float(raw, str(p.name), float(p.min), float(p.max))
                updated[p.name] = float(p.value)

        _run_undo_step(self.song, _apply)
        return {"device_id": _obj_id(device, ""), "updated": updated}

    def cmd_write_clip_automation(self, params: dict[str, Any]) -> dict[str, Any]:
        clip, track, cid = _resolve_clip(self.song, params)
        device = _resolve_device(track, params)
        param_name = str(params["parameter_name"])
        target = next((p for p in device.parameters if str(p.name).lower() == param_name.lower()), None)
        if target is None:
            raise ValueError(f"Parameter '{param_name}' not found on '{device.name}'")
        points = params.get("points", [])

        def _apply() -> None:
            env = clip.automation_envelope(target) or clip.create_automation_envelope(target)
            for pt in points:
                env.insert_step(float(pt["time"]), float(pt.get("duration", 0.125)), float(pt["value"]))

        _run_undo_step(self.song, _apply)
        return {"clip_id": cid, "parameter": target.name, "points_written": len(points)}

    def cmd_duplicate_clip_to_arrangement(self, params: dict[str, Any]) -> dict[str, Any]:
        clip, track, _ = _resolve_clip(self.song, params)
        dest_time = float(params.get("destination_time", 0.0))

        def _apply() -> None:
            track.duplicate_clip_to_arrangement(clip, dest_time)

        _run_undo_step(self.song, _apply)
        return {"status": "ok", "destination_time": dest_time}

    def cmd_set_cue_point(self, params: dict[str, Any]) -> dict[str, Any]:
        t = finite_float(params.get("time", 0.0), "time", 0.0, 1_000_000.0)
        name = str(params.get("name", ""))
        existing = next((cp for cp in _safe_get(self.song, "cue_points", []) if abs(float(cp.time) - t) < 1e-3), None)
        if existing is not None:
            if name:
                existing.name = name
            return {"time": float(existing.time), "name": str(existing.name), "updated": True}
        prev_time = float(_safe_get(self.song, "current_song_time", 0.0))
        if abs(prev_time - t) >= 1e-3:
            self.song.current_song_time = t
            cur_t = float(_safe_get(self.song, "current_song_time", prev_time))
            if abs(cur_t - t) >= 1e-3:
                raise RuntimeError(
                    f"Playhead at {cur_t} did not reach cue time {t} synchronously; "
                    "retry on the next tick."
                )
        try:
            self.song.set_or_delete_cue()
            for cp in _safe_get(self.song, "cue_points", []):
                if abs(float(cp.time) - t) < 1e-3 and name:
                    cp.name = name
        finally:
            if abs(prev_time - t) >= 1e-3:
                self.song.current_song_time = prev_time
        return {"time": t, "name": name, "updated": False}

    def cmd_measure_levels(self, params: dict[str, Any]) -> dict[str, Any]:
        tracks = []
        for i, t in enumerate(self.song.tracks):
            tracks.append({
                "index": i,
                "track_id": _obj_id(t, f"t{i}"),
                "name": str(t.name),
                "mute": bool(t.mute),
                "solo": bool(t.solo),
                "meter_left": round(float(_safe_get(t, "output_meter_left", 0.0)), 4),
                "meter_right": round(float(_safe_get(t, "output_meter_right", 0.0)), 4),
                "volume_db": volume_to_db(float(t.mixer_device.volume.value)),
            })
        master = self.song.master_track
        return {
            "tracks": tracks,
            "master": {
                "meter_left": round(float(_safe_get(master, "output_meter_left", 0.0)), 4),
                "meter_right": round(float(_safe_get(master, "output_meter_right", 0.0)), 4),
                "volume_db": volume_to_db(float(master.mixer_device.volume.value)),
            },
        }

    def cmd_batch(self, params: dict[str, Any]) -> dict[str, Any]:
        calls = params.get("calls", [])
        if not isinstance(calls, list):
            raise ValueError("calls must be a list")
        if len(calls) > 64:
            raise ValueError("batch supports at most 64 calls")
        results = []
        for c in calls:
            if not isinstance(c, dict) or not isinstance(c.get("method"), str):
                raise ValueError("Each batch entry must be an object with string 'method'")
            if c["method"] == "batch":
                raise ValueError("Nested batch calls are forbidden")
            sub_params = c.get("params") or {}
            if not isinstance(sub_params, dict):
                raise ValueError("Batch entry 'params' must be an object")
            results.append(self.dispatch(c["method"], sub_params))
        return {"count": len(results), "results": results}

    def _get_set_data(self, key: str) -> Any:
        if not hasattr(self.song, "get_data"):
            return None
        raw = self.song.get_data(key, None)
        if isinstance(raw, str) and raw.strip():
            try:
                return json.loads(raw)
            except ValueError:
                return raw
        return raw

    def _put_set_data(self, key: str, value: Any) -> None:
        if not hasattr(self.song, "set_data"):
            raise RuntimeError("Live set_data API unavailable in this Live version")
        self.song.set_data(key, json.dumps(value, ensure_ascii=False, separators=(",", ":")))

    def cmd_memory(self, params: dict[str, Any]) -> dict[str, Any]:
        action = str(params.get("action", "list"))
        if action == "get_brief":
            return {"brief": self._get_set_data(SET_BRIEF_KEY)}
        if action == "set_brief":
            brief = params.get("brief", {})
            self._put_set_data(SET_BRIEF_KEY, brief)
            return {"status": "ok", "brief": brief}

        notes = self._get_set_data(SET_MEMORY_KEY)
        if not isinstance(notes, list):
            notes = []
        if action == "list":
            return {"notes": notes}
        if action == "add":
            text = str(params.get("text", "")).strip()
            if not text:
                raise ValueError("Memory text cannot be empty")
            key = params.get("key")
            entry: dict[str, Any] = {"text": text, "at": time.strftime("%Y-%m-%d %H:%M")}
            if key:
                entry["key"] = str(key).strip()
                notes = [n for n in notes if n.get("key") != entry["key"]]
            notes.append(entry)
            notes = notes[-MEMORY_LIMIT:]
            self._put_set_data(SET_MEMORY_KEY, notes)
            return {"status": "ok", "count": len(notes)}
        if action == "clear":
            self._put_set_data(SET_MEMORY_KEY, [])
            return {"status": "ok", "count": 0}
        raise ValueError(f"Unknown memory action '{action}'")

    def cmd_lom_get(self, params: dict[str, Any]) -> dict[str, Any]:
        """Read-only allowlisted path traversal over the Live Object Model (no arbitrary exec)."""
        import re

        path = str(params.get("path", "")).strip()
        if not path or len(path) > 256:
            raise ValueError("path must be 1..256 characters")
        parts = path.split(".")
        if parts[0] != "song" or len(parts) > 12:
            raise ValueError("Read-only LOM path must start with 'song' and have at most 12 segments")
        allowed_attrs = frozenset({
            "tracks", "return_tracks", "master_track", "scenes", "cue_points", "groove_pool",
            "grooves", "view", "mixer_device", "volume", "panning", "crossfader", "sends",
            "clip_slots", "clip", "arrangement_clips", "devices", "parameters", "chains",
            "drum_pads", "name", "file_path", "tempo", "signature_numerator", "signature_denominator",
            "is_playing", "current_song_time", "root_note", "scale_name", "groove_amount",
            "loop", "loop_start", "loop_length", "value", "min", "max", "mute", "solo", "arm",
            "color_index", "length", "start_time", "end_time", "is_midi_clip", "is_audio_clip",
            "has_clip", "warping", "warp_mode", "gain", "pitch_coarse", "pitch_fine", "class_name",
        })
        seg_re = re.compile(r"^([A-Za-z][A-Za-z0-9_]*)(?:\[([0-9]{1,6})\])?$")
        curr: Any = self.song
        for seg in parts[1:]:
            if not seg or seg.startswith("_") or seg == "canonical_parent":
                raise ValueError(f"Invalid or blocked LOM path segment '{seg}'")
            if seg.isascii() and seg.isdigit():
                idx = int(seg)
                if idx < 0 or idx >= len(curr):
                    raise IndexError(f"LOM index {idx} out of range")
                curr = curr[idx]
                continue
            m = seg_re.match(seg)
            if not m:
                raise ValueError(f"Malformed LOM path segment '{seg}'")
            attr, idx_s = m.group(1), m.group(2)
            if attr not in allowed_attrs:
                raise PermissionError(f"LOM attribute '{attr}' is not in the read-only allowlist")
            curr = getattr(curr, attr)
            if idx_s is not None:
                idx = int(idx_s)
                if idx < 0 or idx >= len(curr):
                    raise IndexError(f"LOM index {idx} out of range for '{attr}'")
                curr = curr[idx]
        if isinstance(curr, (int, float, bool, str)) or curr is None:
            return {"path": path, "value": curr}
        return {"path": path, "type": type(curr).__name__, "repr": str(curr)[:300]}
