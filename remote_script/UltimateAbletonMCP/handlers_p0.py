"""P0 Live Object Model handlers: audio clip warping/props, duplication, colors, follow actions, undo/redo, scene tempo, quantization, snapshots & morphing (stdlib only)."""

from __future__ import annotations

import json
import os
from typing import Any

from .protocol import finite_float

WARP_MODE_MAP = {
    "beats": 0,
    "tones": 1,
    "texture": 2,
    "repitch": 3,
    "complex": 4,
    "complex_pro": 6,
}
WARP_MODE_NAMES = {v: k for k, v in WARP_MODE_MAP.items()}
SNAPSHOT_DATA_KEY = "ua_mcp_device_snapshots_v1"
MAX_SNAPSHOTS = 32
SUPPORTED_AUDIO_EXTS = (".wav", ".aif", ".aiff", ".flac", ".mp3", ".ogg")


def _db_to_gain_norm(db: float) -> float:
    """Approximate Live clip gain (0.4 = 0 dB, 0.0 = -inf, 1.0 = +24 dB) safely clamped."""
    val = finite_float(db, "gain_db")
    if val <= -70.0:
        return 0.0
    if val >= 24.0:
        return 1.0
    if val >= 0.0:
        return max(0.0, min(1.0, 0.4 + (val / 24.0) * 0.6))
    return max(0.0, min(1.0, 0.4 * (10.0 ** (val / 24.0))))


class P0HandlersMixin:
    """P0 Live Object Model mixin keeping every write read-back verified."""

    song: Any
    app: Any
    browser: Any

    def _p0_track(self, params: dict[str, Any]) -> tuple[Any, str]:
        from .handlers import _resolve_track

        return _resolve_track(self.song, params)

    def _p0_clip(self, params: dict[str, Any]) -> tuple[Any, Any, int]:
        track, _ = self._p0_track(params)
        scene_index = int(params.get("scene_index", 0))
        slots = list(getattr(track, "clip_slots", []))
        if not 0 <= scene_index < len(slots):
            raise IndexError(f"scene_index {scene_index} out of range (0..{len(slots) - 1})")
        slot = slots[scene_index]
        clip = getattr(slot, "clip", None)
        if clip is None:
            raise ValueError(f"No clip in scene {scene_index}")
        return track, clip, scene_index

    def _p0_device(self, track: Any, params: dict[str, Any]) -> Any:
        from .handlers import _resolve_device

        return _resolve_device(track, params)

    def _p0_undo(self, fn: Any) -> Any:
        from .handlers import _run_undo_step

        return _run_undo_step(self.song, fn)

    def _read_snapshots(self) -> dict[str, Any]:
        get_data = getattr(self.song, "get_data", None)
        if callable(get_data):
            raw = get_data(SNAPSHOT_DATA_KEY, "{}")
            if isinstance(raw, str) and raw.strip():
                try:
                    data = json.loads(raw)
                    if isinstance(data, dict):
                        return data
                except ValueError:
                    pass
        if not hasattr(self, "_fallback_snapshots"):
            self._fallback_snapshots: dict[str, Any] = {}
        return self._fallback_snapshots

    def _write_snapshots(self, data: dict[str, Any]) -> None:
        set_data = getattr(self.song, "set_data", None)
        if callable(set_data):
            set_data(SNAPSHOT_DATA_KEY, json.dumps(data))
        else:
            self._fallback_snapshots = data

    def cmd_audio_clip_props(self, params: dict[str, Any]) -> dict[str, Any]:
        _track, clip, scene_index = self._p0_clip(params)
        if not bool(getattr(clip, "is_audio_clip", False)):
            raise ValueError("audio_clip_props requires an Audio clip")
        action = str(params.get("action", "get")).lower()

        if action == "add_warp_marker":
            if not bool(getattr(clip, "warping", False)):
                raise ValueError("Enable warping before adding warp markers")
            beat_time = finite_float(params["beat_time"], "beat_time")
            sample_time = finite_float(params["sample_time"], "sample_time")
            add_fn = getattr(clip, "add_warp_marker", None)
            if not callable(add_fn):
                raise RuntimeError("Clip does not support add_warp_marker")
            wm_arg: Any = {"beat_time": beat_time, "sample_time": sample_time}
            try:
                import Live.Clip  # type: ignore

                wm_cls = getattr(getattr(Live, "Clip", None), "WarpMarker", None)
                if wm_cls is not None:
                    wm_arg = wm_cls(beat_time=beat_time, sample_time=sample_time)
            except (ImportError, TypeError, RuntimeError):
                pass
            self._p0_undo(lambda: add_fn(wm_arg))
        elif action == "remove_warp_marker":
            beat_time = finite_float(params["beat_time"], "beat_time")
            rem_fn = getattr(clip, "remove_warp_marker", None)
            if not callable(rem_fn):
                raise RuntimeError("Clip does not support remove_warp_marker")
            self._p0_undo(lambda: rem_fn(beat_time))
        elif action == "set":
            def _apply() -> None:
                if "warping" in params and hasattr(clip, "warping"):
                    clip.warping = bool(params["warping"])
                if "warp_mode" in params and hasattr(clip, "warp_mode"):
                    wm = params["warp_mode"]
                    if isinstance(wm, str):
                        key = wm.strip().lower().replace(" ", "_")
                        if key not in WARP_MODE_MAP:
                            raise ValueError(f"Unknown warp_mode '{wm}'")
                        clip.warp_mode = WARP_MODE_MAP[key]
                    else:
                        wmi = int(wm)
                        if wmi not in WARP_MODE_NAMES:
                            raise ValueError(f"Invalid warp_mode {wmi}; valid values: {sorted(WARP_MODE_NAMES)}")
                        clip.warp_mode = wmi
                if "gain_db" in params and hasattr(clip, "gain"):
                    clip.gain = _db_to_gain_norm(finite_float(params["gain_db"], "gain_db"))
                elif "gain" in params and hasattr(clip, "gain"):
                    clip.gain = finite_float(params["gain"], "gain", 0.0, 1.0)
                if "pitch_coarse" in params and hasattr(clip, "pitch_coarse"):
                    clip.pitch_coarse = max(-48, min(48, int(params["pitch_coarse"])))
                if "pitch_fine" in params and hasattr(clip, "pitch_fine"):
                    clip.pitch_fine = max(-50, min(50, int(params["pitch_fine"])))
                if "ram_mode" in params and hasattr(clip, "ram_mode"):
                    clip.ram_mode = bool(params["ram_mode"])
                if "looping" in params and hasattr(clip, "looping"):
                    clip.looping = bool(params["looping"])
                for fld in ("start_marker", "end_marker", "loop_start", "loop_end"):
                    if fld in params and hasattr(clip, fld):
                        setattr(clip, fld, finite_float(params[fld], fld, 0.0))

            self._p0_undo(_apply)
        elif action != "get":
            raise ValueError("action must be get, set, add_warp_marker, or remove_warp_marker")

        wm_val = int(getattr(clip, "warp_mode", 0))
        markers_raw = list(getattr(clip, "warp_markers", []) or [])
        def _opt_float_m(obj: Any, attr: str, default: float = 0.0) -> float:
            v = getattr(obj, attr, obj.get(attr, default) if isinstance(obj, dict) else default)
            return float(v) if v is not None else default

        markers = [
            {
                "beat_time": _opt_float_m(m, "beat_time"),
                "sample_time": _opt_float_m(m, "sample_time"),
            }
            for m in markers_raw
        ]
        warping_on = bool(getattr(clip, "warping", False))
        end_m = float(getattr(clip, "end_marker", 0.0))
        loop_e = float(getattr(clip, "loop_end", 0.0))
        warnings: list[str] = []
        if not warping_on and end_m > 0.0 and loop_e > 0.0 and abs(end_m - loop_e) > 1.0:
            warnings.append(
                "warping=False with end_marker != loop_end: Live 12.3 uses duration_seconds as "
                "arrangement clip length when unwarped; keep warping=True (warp_mode=0 Beats) "
                "before duplicate_clip_to_arrangement for exact beat alignment."
            )
        if warping_on and wm_val == 4 and end_m >= 64.0 and len(markers) <= 2:
            warnings.append(
                "warp_mode=4 (Complex) on a >=64-beat clip with <=2 warp_markers can play silent "
                "in Live 12.3 if duplicated before decode completes; prefer warp_mode=0 (Beats) "
                "for 1.0x exact-BPM stems and verify live meters."
            )
        out: dict[str, Any] = {
            "name": str(getattr(clip, "name", "")),
            "scene_index": scene_index,
            "is_audio_clip": bool(getattr(clip, "is_audio_clip", False)),
            "file_path": str(getattr(clip, "file_path", "") or ""),
            "warping": warping_on,
            "warp_mode": wm_val,
            "warp_mode_name": WARP_MODE_NAMES.get(wm_val, str(wm_val)),
            "gain": round(float(getattr(clip, "gain", 0.4)), 4),
            "pitch_coarse": int(getattr(clip, "pitch_coarse", 0)),
            "pitch_fine": int(getattr(clip, "pitch_fine", 0)),
            "ram_mode": bool(getattr(clip, "ram_mode", False)),
            "looping": bool(getattr(clip, "looping", False)),
            "start_marker": float(getattr(clip, "start_marker", 0.0)),
            "end_marker": end_m,
            "loop_start": float(getattr(clip, "loop_start", 0.0)),
            "loop_end": loop_e,
            "warp_markers": markers,
        }
        if warnings:
            out["warnings"] = warnings
        return out

    def cmd_duplicate_object(self, params: dict[str, Any]) -> dict[str, Any]:
        kind = str(params.get("kind", "")).lower()
        if kind == "track":
            tracks = list(self.song.tracks)
            if "track_index" in params and params["track_index"] is not None:
                idx = int(params["track_index"])
            else:
                t, label = self._p0_track(params)
                if label == "master" or label.startswith("return:"):
                    raise ValueError(f"Cannot duplicate '{label}' track")
                idx = tracks.index(t)
            if not 0 <= idx < len(tracks):
                raise IndexError(f"track_index {idx} out of range")
            self._p0_undo(lambda: self.song.duplicate_track(idx))
            new_t = list(self.song.tracks)[min(idx + 1, len(list(self.song.tracks)) - 1)]
            return {"kind": "track", "source_index": idx, "new_index": idx + 1, "new_name": str(getattr(new_t, "name", ""))}
        if kind == "scene":
            idx = int(params.get("scene_index", 0))
            scenes = list(self.song.scenes)
            if not 0 <= idx < len(scenes):
                raise IndexError(f"scene_index {idx} out of range")
            self._p0_undo(lambda: self.song.duplicate_scene(idx))
            return {"kind": "scene", "source_index": idx, "new_scene_count": len(list(self.song.scenes))}
        if kind == "clip":
            track, _ = self._p0_track(params)
            src_idx = int(params.get("scene_index", 0))
            dst_idx = int(params.get("target_scene_index", src_idx + 1))
            slots = list(track.clip_slots)
            if not (0 <= src_idx < len(slots) and 0 <= dst_idx < len(slots)):
                raise IndexError("clip slot index out of range")
            src_slot = slots[src_idx]
            dst_slot = slots[dst_idx]
            if not getattr(src_slot, "has_clip", False):
                raise ValueError(f"Source slot {src_idx} has no clip")
            self._p0_undo(lambda: src_slot.duplicate_clip_to(dst_slot))
            return {"kind": "clip", "source_scene": src_idx, "target_scene": dst_idx, "has_clip": bool(getattr(dst_slot, "has_clip", False))}
        raise ValueError("kind must be track, scene, or clip")

    def cmd_set_color(self, params: dict[str, Any]) -> dict[str, Any]:
        target = str(params.get("target", "track")).lower()
        color_index = params.get("color_index")
        if color_index is None:
            raise ValueError("color_index (0..69) is required")
        ci = max(0, min(69, int(color_index)))
        excluded: list[str] = []

        if target == "track":
            obj, label = self._p0_track(params)
            if hasattr(obj, "color_index"):
                obj.color_index = ci
            excluded.append("color_index")
            return {"target": "track", "label": label, "color_index": int(getattr(obj, "color_index", ci)), "undo_excluded": excluded}
        if target == "clip":
            _t, obj, sidx = self._p0_clip(params)
            if hasattr(obj, "color_index"):
                obj.color_index = ci
            return {"target": "clip", "scene_index": sidx, "color_index": int(getattr(obj, "color_index", ci)), "undo_excluded": ["color_index"]}
        if target == "scene":
            sidx = int(params.get("scene_index", 0))
            scenes = list(self.song.scenes)
            if not 0 <= sidx < len(scenes):
                raise IndexError(f"scene_index {sidx} out of range")
            obj = scenes[sidx]
            if hasattr(obj, "color_index"):
                obj.color_index = ci
            return {"target": "scene", "scene_index": sidx, "color_index": int(getattr(obj, "color_index", ci)), "undo_excluded": ["color_index"]}
        raise ValueError("target must be track, clip, or scene")

    def cmd_follow_actions(self, params: dict[str, Any]) -> dict[str, Any]:
        _track, clip, sidx = self._p0_clip(params)
        action = str(params.get("action", "get")).lower()
        if action == "set":
            def _apply() -> None:
                for fld in (
                    "launch_mode",
                    "launch_quantization",
                    "follow_action_a",
                    "follow_action_b",
                ):
                    if fld in params and hasattr(clip, fld):
                        setattr(clip, fld, int(params[fld]))
                for fld in ("legato", "follow_action_enabled"):
                    if fld in params and hasattr(clip, fld):
                        setattr(clip, fld, bool(params[fld]))
                for fld in ("velocity_amount", "follow_action_time", "follow_action_chance_a", "follow_action_chance_b"):
                    if fld in params and hasattr(clip, fld):
                        setattr(clip, fld, float(params[fld]))

            self._p0_undo(_apply)
        elif action != "get":
            raise ValueError("action must be get or set")

        return {
            "scene_index": sidx,
            "launch_mode": int(getattr(clip, "launch_mode", 0)),
            "launch_quantization": int(getattr(clip, "launch_quantization", 0)),
            "legato": bool(getattr(clip, "legato", False)),
            "velocity_amount": float(getattr(clip, "velocity_amount", 0.0)),
            "follow_action_enabled": bool(getattr(clip, "follow_action_enabled", False)),
            "follow_action_time": float(getattr(clip, "follow_action_time", 4.0)),
            "follow_action_a": int(getattr(clip, "follow_action_a", 0)),
            "follow_action_b": int(getattr(clip, "follow_action_b", 0)),
            "follow_action_chance_a": float(getattr(clip, "follow_action_chance_a", 1.0)),
            "follow_action_chance_b": float(getattr(clip, "follow_action_chance_b", 0.0)),
        }

    def cmd_session_control(self, params: dict[str, Any]) -> dict[str, Any]:
        action = str(params.get("action", "status")).lower()
        if action == "undo":
            if bool(getattr(self.song, "can_undo", False)):
                self.song.undo()
            return {"action": "undo", "can_undo": bool(getattr(self.song, "can_undo", False)), "can_redo": bool(getattr(self.song, "can_redo", False))}
        if action == "redo":
            if bool(getattr(self.song, "can_redo", False)):
                self.song.redo()
            return {"action": "redo", "can_undo": bool(getattr(self.song, "can_undo", False)), "can_redo": bool(getattr(self.song, "can_redo", False))}
        if action == "tap_tempo":
            fn = getattr(self.song, "tap_tempo", None)
            if callable(fn):
                fn()
        elif action == "re_enable_automation":
            fn = getattr(self.song, "re_enable_automation", None)
            if callable(fn):
                fn()
        elif action == "back_to_arranger":
            if hasattr(self.song, "back_to_arranger"):
                self.song.back_to_arranger = 0
        elif action == "set":
            for fld in ("metronome", "session_record", "arrangement_overdub", "punch_in", "punch_out", "nudge_up", "nudge_down"):
                if fld in params and hasattr(self.song, fld):
                    setattr(self.song, fld, bool(params[fld]))
        elif action != "status":
            raise ValueError("action must be status, undo, redo, tap_tempo, re_enable_automation, back_to_arranger, or set")

        return {
            "tempo": float(getattr(self.song, "tempo", 120.0)),
            "metronome": bool(getattr(self.song, "metronome", False)),
            "can_undo": bool(getattr(self.song, "can_undo", False)),
            "can_redo": bool(getattr(self.song, "can_redo", False)),
            "session_record": bool(getattr(self.song, "session_record", False)),
            "arrangement_overdub": bool(getattr(self.song, "arrangement_overdub", False)),
            "punch_in": bool(getattr(self.song, "punch_in", False)),
            "punch_out": bool(getattr(self.song, "punch_out", False)),
            "nudge_up": bool(getattr(self.song, "nudge_up", False)),
            "nudge_down": bool(getattr(self.song, "nudge_down", False)),
        }

    def cmd_scene_props(self, params: dict[str, Any]) -> dict[str, Any]:
        sidx = int(params.get("scene_index", 0))
        scenes = list(self.song.scenes)
        if not 0 <= sidx < len(scenes):
            raise IndexError(f"scene_index {sidx} out of range")
        scene = scenes[sidx]
        if str(params.get("action", "get")).lower() == "set":
            def _apply() -> None:
                if "name" in params and hasattr(scene, "name"):
                    scene.name = str(params["name"])
                if "tempo" in params and hasattr(scene, "tempo"):
                    scene.tempo = finite_float(params["tempo"], "tempo", 20.0, 999.0)
                if "tempo_enabled" in params and hasattr(scene, "tempo_enabled"):
                    scene.tempo_enabled = bool(params["tempo_enabled"])
                if "time_signature_numerator" in params and hasattr(scene, "time_signature_numerator"):
                    scene.time_signature_numerator = max(1, min(99, int(params["time_signature_numerator"])))
                if "time_signature_denominator" in params and hasattr(scene, "time_signature_denominator"):
                    scene.time_signature_denominator = int(params["time_signature_denominator"])
                if "time_signature_enabled" in params and hasattr(scene, "time_signature_enabled"):
                    scene.time_signature_enabled = bool(params["time_signature_enabled"])
                if "color_index" in params and hasattr(scene, "color_index"):
                    scene.color_index = max(0, min(69, int(params["color_index"])))

            self._p0_undo(_apply)
        def _opt_float(attr: str, default: float = 0.0) -> float:
            v = getattr(scene, attr, None)
            return float(v) if v is not None else default

        def _opt_int(attr: str, default: int = 0) -> int:
            v = getattr(scene, attr, None)
            return int(v) if v is not None else default

        return {
            "scene_index": sidx,
            "name": str(getattr(scene, "name", "") or ""),
            "tempo": _opt_float("tempo", 0.0),
            "tempo_enabled": bool(getattr(scene, "tempo_enabled", False)),
            "time_signature_numerator": _opt_int("time_signature_numerator", 4),
            "time_signature_denominator": _opt_int("time_signature_denominator", 4),
            "time_signature_enabled": bool(getattr(scene, "time_signature_enabled", False)),
            "color_index": _opt_int("color_index", 0),
        }

    def cmd_quantization(self, params: dict[str, Any]) -> dict[str, Any]:
        action = str(params.get("action", "get")).lower()
        if action == "quantize_clip":
            _t, clip, sidx = self._p0_clip(params)
            grid = int(params.get("quantization_grid", 5))  # 5 = 1/16 in Live
            strength = finite_float(params.get("strength", 1.0), "strength", 0.0, 1.0)
            q_fn = getattr(clip, "quantize", None)
            if not callable(q_fn):
                raise RuntimeError("Clip does not support quantize()")
            self._p0_undo(lambda: q_fn(grid, strength))
            return {"action": "quantize_clip", "scene_index": sidx, "grid": grid, "strength": strength}
        if action == "set":
            for fld in ("clip_trigger_quantization", "midi_recording_quantization"):
                if fld in params and hasattr(self.song, fld):
                    setattr(self.song, fld, int(params[fld]))
            if "swing_amount" in params and hasattr(self.song, "swing_amount"):
                self.song.swing_amount = finite_float(params["swing_amount"], "swing_amount", 0.0, 1.0)
        elif action != "get":
            raise ValueError("action must be get, set, or quantize_clip")

        return {
            "clip_trigger_quantization": int(getattr(self.song, "clip_trigger_quantization", 4)),
            "midi_recording_quantization": int(getattr(self.song, "midi_recording_quantization", 5)),
            "swing_amount": float(getattr(self.song, "swing_amount", 0.0)),
        }

    def cmd_import_audio_clip(self, params: dict[str, Any]) -> dict[str, Any]:
        file_path = str(params.get("file_path", "")).strip()
        if not file_path:
            raise ValueError("file_path is required")
        if file_path.startswith(("\\\\", "//")):
            raise ValueError("Network/UNC paths are not allowed for import_audio_clip")
        resolved = os.path.realpath(file_path)
        ext = os.path.splitext(resolved)[1].lower()
        if ext not in SUPPORTED_AUDIO_EXTS:
            raise ValueError(f"Unsupported audio extension '{ext}'")
        if not os.path.isfile(resolved):
            raise FileNotFoundError(f"Audio file not found: {resolved}")
        track, label = self._p0_track(params)
        scene_index = int(params.get("scene_index", 0))
        slots = list(getattr(track, "clip_slots", []))
        if not 0 <= scene_index < len(slots):
            raise IndexError(f"scene_index {scene_index} out of range")
        slot = slots[scene_index]
        creator = getattr(slot, "create_audio_clip", None)
        if not callable(creator):
            raise RuntimeError("This Live build/track does not expose ClipSlot.create_audio_clip; drag file or load via browser.")
        self._p0_undo(lambda: creator(resolved))
        clip = getattr(slot, "clip", None)
        return {
            "track": label,
            "scene_index": scene_index,
            "file_path": resolved,
            "clip_name": str(getattr(clip, "name", os.path.basename(resolved))),
        }

    def cmd_device_snapshot(self, params: dict[str, Any]) -> dict[str, Any]:
        action = str(params.get("action", "list")).lower()
        snaps = self._read_snapshots()

        if action == "list":
            return {"count": len(snaps), "names": sorted(snaps.keys())}

        name = str(params.get("name", "")).strip()
        if not name:
            raise ValueError("snapshot name is required")

        if action == "delete":
            existed = snaps.pop(name, None) is not None
            if existed:
                self._write_snapshots(snaps)
            return {"deleted": name, "existed": existed}

        track, label = self._p0_track(params)
        device = self._p0_device(track, params)
        cur_params = {
            str(p.name): float(p.value)
            for p in getattr(device, "parameters", [])
            if getattr(p, "is_enabled", True)
        }

        if action == "save":
            if name not in snaps and len(snaps) >= MAX_SNAPSHOTS:
                raise ValueError(f"Snapshot limit reached ({MAX_SNAPSHOTS}); delete an old snapshot first")
            snaps[name] = {
                "track": label,
                "device": str(getattr(device, "name", "")),
                "params": cur_params,
            }
            self._write_snapshots(snaps)
            return {"saved": name, "device": snaps[name]["device"], "param_count": len(cur_params)}

        if name not in snaps:
            raise KeyError(f"Snapshot '{name}' not found")
        snap_device = str(snaps[name].get("device", ""))
        cur_device = str(getattr(device, "name", ""))
        if snap_device and cur_device != snap_device and not bool(params.get("force", False)):
            raise ValueError(f"Snapshot '{name}' belongs to '{snap_device}', not '{cur_device}' (pass force=True to override)")
        saved = snaps[name]["params"]

        if action == "diff":
            diffs: dict[str, dict[str, float]] = {}
            for k, old_v in saved.items():
                if k in cur_params and abs(cur_params[k] - float(old_v)) > 1e-5:
                    diffs[k] = {"snapshot": float(old_v), "current": cur_params[k], "delta": round(cur_params[k] - float(old_v), 6)}
            return {"name": name, "diff_count": len(diffs), "diffs": diffs}

        if action in ("restore", "morph"):
            alpha = 1.0 if action == "restore" else finite_float(params.get("alpha", 0.5), "alpha", 0.0, 1.0)
            applied: dict[str, float] = {}

            def _apply() -> None:
                for p in getattr(device, "parameters", []):
                    pname = str(p.name)
                    if pname not in saved or not getattr(p, "is_enabled", True):
                        continue
                    target = finite_float(saved[pname], pname)
                    cur = float(p.value)
                    blended = cur + (target - cur) * alpha
                    lo = float(getattr(p, "min", blended))
                    hi = float(getattr(p, "max", blended))
                    clamped = max(lo, min(hi, blended))
                    p.value = clamped
                    applied[pname] = round(float(p.value), 6)

            self._p0_undo(_apply)
            return {"action": action, "name": name, "alpha": alpha, "applied_count": len(applied), "applied": applied}

        raise ValueError("action must be list, save, diff, restore, morph, or delete")
