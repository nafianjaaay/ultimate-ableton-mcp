"""P1 Live Object Model handlers: return CRUD, sub-routing, track delay, groove pool, song scale, cue points CRUD, Simpler, clip edit/transforms, macro variations, chain selector, browser preview, allowlisted LOM write (stdlib only)."""

from __future__ import annotations

from typing import Any

from .protocol import db_to_volume, finite_float

# Strict allowlists for safe generic LOM mutation (no arbitrary exec/eval/traversal).
SAFE_LOM_SET_PROPS = frozenset({
    "tempo", "signature_numerator", "signature_denominator", "metronome",
    "loop", "loop_start", "loop_length", "swing_amount", "groove_amount",
    "root_note", "scale_name", "name", "mute", "solo", "arm", "color_index",
    "volume", "panning", "value", "fold_state", "crossfade_assign", "track_delay",
    "is_active", "warping", "warp_mode", "gain", "pitch_coarse", "pitch_fine",
    "looping", "start_marker", "end_marker", "legato", "launch_mode",
})
SAFE_LOM_CALL_METHODS = frozenset({
    "start_playing", "stop_playing", "continue_playing", "stop_all_clips",
    "fire", "stop", "tap_tempo", "undo", "redo", "re_enable_automation",
    "crop", "duplicate_loop", "clear_all_envelopes", "delete_clip",
    "store_variation", "recall_last_used_variation", "randomize_macros",
})
ROOT_NOTE_NAMES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")


class P1HandlersMixin:
    """P1 deep mixing, sound design, MIDI transform, and safe LOM extensions."""

    song: Any
    app: Any
    browser: Any

    def _p1_track(self, params: dict[str, Any]) -> tuple[Any, str]:
        from .handlers import _resolve_track

        return _resolve_track(self.song, params)

    def _p1_clip(self, params: dict[str, Any]) -> tuple[Any, Any, int]:
        track, _ = self._p1_track(params)
        sidx = int(params.get("scene_index", 0))
        slots = list(getattr(track, "clip_slots", []))
        if not 0 <= sidx < len(slots):
            raise IndexError(f"scene_index {sidx} out of range")
        clip = getattr(slots[sidx], "clip", None)
        if clip is None:
            raise ValueError(f"No clip in scene {sidx}")
        return track, clip, sidx

    def _p1_device(self, track: Any, params: dict[str, Any]) -> Any:
        from .handlers import _resolve_device

        return _resolve_device(track, params)

    def _p1_undo(self, fn: Any) -> Any:
        from .handlers import _run_undo_step

        return _run_undo_step(self.song, fn)

    def _resolve_lom_object(self, path: str) -> Any:
        raw_path = path.strip()
        if not raw_path:
            raise ValueError("path is required")
        cur: Any = self.song
        parts = [p.strip() for p in raw_path.split(".") if p.strip()]
        if not parts or parts[0] != "song":
            raise PermissionError("LOM path must start with 'song'")
        parts = parts[1:]
        allowed_roots = {
            "tracks", "return_tracks", "master_track", "scenes", "cue_points",
            "groove_pool", "view", "mixer_device", "volume", "panning", "sends",
            "clip_slots", "clip", "devices", "parameters", "chains", "drum_pads",
        }
        for part in parts:
            if part.startswith("_"):
                raise PermissionError(f"Private attribute access blocked: '{part}'")
            if "[" in part and part.endswith("]"):
                attr, idx_s = part[:-1].split("[", 1)
                if attr not in allowed_roots:
                    raise PermissionError(f"Path segment not allowlisted: '{attr}'")
                idx = int(idx_s)
                seq = list(getattr(cur, attr))
                if not (0 <= idx < len(seq)):
                    raise IndexError(f"Index {idx} out of range for '{attr}'")
                cur = seq[idx]
            else:
                if part not in allowed_roots:
                    raise PermissionError(f"Path segment not allowlisted: '{part}'")
                cur = getattr(cur, part)
        return cur

    def cmd_return_tracks(self, params: dict[str, Any]) -> dict[str, Any]:
        action = str(params.get("action", "list")).lower()
        if action == "create":
            self._p1_undo(lambda: self.song.create_return_track())
        elif action == "delete":
            idx = int(params["return_index"])
            rets = list(getattr(self.song, "return_tracks", []))
            if not 0 <= idx < len(rets):
                raise IndexError(f"return_index {idx} out of range")
            self._p1_undo(lambda: self.song.delete_return_track(idx))
        elif action == "rename":
            idx = int(params["return_index"])
            rets = list(getattr(self.song, "return_tracks", []))
            if not 0 <= idx < len(rets):
                raise IndexError(f"return_index {idx} out of range")
            rets[idx].name = str(params["name"])
        elif action == "set_send_db":
            track, label = self._p1_track(params)
            sidx = int(params["send_index"])
            db = float(params["send_db"])
            sends = list(getattr(track.mixer_device, "sends", []))
            if not 0 <= sidx < len(sends):
                raise IndexError(f"send_index {sidx} out of range")
            val = db_to_volume(db)
            self._p1_undo(lambda: setattr(sends[sidx], "value", val))
            return {"track": label, "send_index": sidx, "send_db": db, "value": float(sends[sidx].value)}
        elif action != "list":
            raise ValueError("action must be list, create, delete, rename, or set_send_db")

        rets = list(getattr(self.song, "return_tracks", []))
        return {
            "count": len(rets),
            "return_tracks": [
                {
                    "index": i,
                    "name": str(getattr(r, "name", f"Return {i}")),
                    "volume": round(float(getattr(r.mixer_device.volume, "value", 0.85)), 4),
                    "mute": bool(getattr(r, "mute", False)),
                }
                for i, r in enumerate(rets)
            ],
        }

    def cmd_track_sub_routing(self, params: dict[str, Any]) -> dict[str, Any]:
        track, label = self._p1_track(params)
        action = str(params.get("action", "get")).lower()
        changed: dict[str, Any] = {}
        if action == "set":
            if "input_channel" in params and hasattr(track, "available_input_routing_channels"):
                want = str(params["input_channel"]).lower()
                for ch in getattr(track, "available_input_routing_channels", []):
                    if want in str(getattr(ch, "display_name", "")).lower():
                        track.input_routing_channel = ch
                        changed["input_routing_channel"] = str(ch.display_name)
                        break
            if "output_channel" in params and hasattr(track, "available_output_routing_channels"):
                want = str(params["output_channel"]).lower()
                for ch in getattr(track, "available_output_routing_channels", []):
                    if want in str(getattr(ch, "display_name", "")).lower():
                        track.output_routing_channel = ch
                        changed["output_routing_channel"] = str(ch.display_name)
                        break
            if "track_delay_ms" in params:
                td = getattr(track.mixer_device, "track_delay", None)
                if td is None:
                    raise NotImplementedError("Live MixerDevice does not expose track_delay via Python LOM on this build")
                ms = finite_float(params["track_delay_ms"], "track_delay_ms", -1000.0, 1000.0)
                td.value = ms
                changed["track_delay_ms"] = float(td.value)
            if "crossfade_assign" in params and hasattr(track.mixer_device, "crossfade_assign"):
                raw = params["crossfade_assign"]
                cf_map = {"a": 0, "none": 1, "b": 2}
                if isinstance(raw, str) and raw.strip().lower() in cf_map:
                    val = cf_map[raw.strip().lower()]
                else:
                    val = int(raw)
                track.mixer_device.crossfade_assign = max(0, min(2, val))
                changed["crossfade_assign"] = int(track.mixer_device.crossfade_assign)
            if "fold_state" in params and hasattr(track, "fold_state") and getattr(track, "is_foldable", False):
                track.fold_state = bool(params["fold_state"])
                changed["fold_state"] = bool(track.fold_state)
        elif action != "get":
            raise ValueError("action must be get or set")

        def _safe_attr(obj: Any, attr: str, default: Any = None) -> Any:
            try:
                return getattr(obj, attr)
            except (RuntimeError, AttributeError):
                return default

        is_fold = bool(_safe_attr(track, "is_foldable", False))
        fold_val = bool(_safe_attr(track, "fold_state", False)) if is_fold else False
        in_ch = _safe_attr(track, "input_routing_channel", None)
        out_ch = _safe_attr(track, "output_routing_channel", None)
        td_obj = _safe_attr(track.mixer_device, "track_delay", None)
        cf_val = _safe_attr(track.mixer_device, "crossfade_assign", 1)

        return {
            "track": label,
            "changed": changed,
            "input_routing_channel": str(getattr(in_ch, "display_name", "")) if in_ch is not None else "",
            "output_routing_channel": str(getattr(out_ch, "display_name", "")) if out_ch is not None else "",
            "track_delay_ms": float(getattr(td_obj, "value", 0.0)) if td_obj is not None else 0.0,
            "crossfade_assign": int(cf_val) if cf_val is not None else 1,
            "is_foldable": is_fold,
            "is_grouped": bool(_safe_attr(track, "is_grouped", False)),
            "fold_state": fold_val,
            "output_meter_left": round(float(_safe_attr(track, "output_meter_left", 0.0)), 4),
            "output_meter_right": round(float(_safe_attr(track, "output_meter_right", 0.0)), 4),
        }

    def cmd_groove_pool(self, params: dict[str, Any]) -> dict[str, Any]:
        action = str(params.get("action", "list")).lower()
        pool = getattr(self.song, "groove_pool", None)
        grooves = list(getattr(pool, "grooves", []) or []) if pool is not None else []
        if action == "set_amount" and hasattr(self.song, "groove_amount"):
            self.song.groove_amount = finite_float(params["amount"], "amount", 0.0, 1.0)
        elif action == "assign":
            _t, clip, sidx = self._p1_clip(params)
            gidx = int(params.get("groove_index", 0))
            if not 0 <= gidx < len(grooves):
                raise IndexError(f"groove_index {gidx} out of range (pool has {len(grooves)})")
            clip.groove = grooves[gidx]
            return {"assigned": str(getattr(grooves[gidx], "name", gidx)), "scene_index": sidx}
        elif action != "list":
            raise ValueError("action must be list, set_amount, or assign")
        return {
            "groove_amount": float(getattr(self.song, "groove_amount", 1.0)),
            "count": len(grooves),
            "grooves": [{"index": i, "name": str(getattr(g, "name", f"Groove {i}"))} for i, g in enumerate(grooves)],
        }

    def cmd_song_scale(self, params: dict[str, Any]) -> dict[str, Any]:
        if str(params.get("action", "get")).lower() == "set":
            if "root_note" in params and hasattr(self.song, "root_note"):
                rn = params["root_note"]
                idx = ROOT_NOTE_NAMES.index(str(rn).upper()) if isinstance(rn, str) and str(rn).upper() in ROOT_NOTE_NAMES else int(rn)
                self.song.root_note = max(0, min(11, idx))
            if "scale_name" in params and hasattr(self.song, "scale_name"):
                self.song.scale_name = str(params["scale_name"])
        rn_i = int(getattr(self.song, "root_note", 0))
        return {
            "root_note": rn_i,
            "root_note_name": ROOT_NOTE_NAMES[rn_i % 12],
            "scale_name": str(getattr(self.song, "scale_name", "Major")),
        }

    def cmd_cue_points(self, params: dict[str, Any]) -> dict[str, Any]:
        action = str(params.get("action", "list")).lower()
        cues = list(getattr(self.song, "cue_points", []) or [])
        if action == "jump_next":
            fn = getattr(self.song, "jump_to_next_cue", None)
            if callable(fn):
                fn()
        elif action == "jump_prev":
            fn = getattr(self.song, "jump_to_prev_cue", None)
            if callable(fn):
                fn()
        elif action == "delete":
            idx = int(params["cue_index"])
            if not 0 <= idx < len(cues):
                raise IndexError("cue_index out of range")
            cue = cues[idx]
            target_time = float(getattr(cue, "time", 0.0))
            prev_time = float(getattr(self.song, "current_song_time", 0.0))
            jump_fn = getattr(cue, "jump", None)
            del_fn = getattr(self.song, "set_or_delete_cue", None)
            if abs(prev_time - target_time) >= 1e-3:
                if callable(jump_fn):
                    jump_fn()
                else:
                    self.song.current_song_time = target_time
                # Only toggle when Live actually reports the playhead at target_time;
                # otherwise leave playhead moving to target_time and retry next tick.
                cur_t = float(getattr(self.song, "current_song_time", -1.0))
                if abs(cur_t - target_time) >= 1e-3:
                    raise RuntimeError(
                        f"Playhead at {cur_t} did not reach cue at {target_time} synchronously; "
                        "retry delete on the next tick."
                    )
            try:
                if callable(del_fn):
                    del_fn()
            finally:
                if abs(prev_time - target_time) >= 1e-3:
                    self.song.current_song_time = prev_time
        elif action == "rename":
            idx = int(params["cue_index"])
            if not 0 <= idx < len(cues):
                raise IndexError("cue_index out of range")
            cues[idx].name = str(params["name"])
        elif action == "jump_to":
            idx = int(params["cue_index"])
            if not 0 <= idx < len(cues):
                raise IndexError("cue_index out of range")
            self.song.current_song_time = float(getattr(cues[idx], "time", 0.0))
        elif action != "list":
            raise ValueError("action must be list, jump_next, jump_prev, jump_to, rename, or delete")

        cues = list(getattr(self.song, "cue_points", []) or [])
        return {
            "count": len(cues),
            "cue_points": [
                {"index": i, "name": str(getattr(c, "name", "")), "time": float(getattr(c, "time", 0.0))}
                for i, c in enumerate(cues)
            ],
        }

    def cmd_simpler_control(self, params: dict[str, Any]) -> dict[str, Any]:
        track, _ = self._p1_track(params)
        dev = self._p1_device(track, params)
        mode_map = {"classic": 0, "one_shot": 1, "slicing": 2}
        action = str(params.get("action", "get")).lower()
        sample = getattr(dev, "sample", None)
        if action == "set_mode" and hasattr(dev, "playback_mode"):
            raw = params.get("playback_mode", "classic")
            if isinstance(raw, str) and raw.strip().lower() in mode_map:
                dev.playback_mode = mode_map[raw.strip().lower()]
            else:
                dev.playback_mode = max(0, min(2, int(raw)))
        elif action == "insert_slice" and sample is not None and callable(getattr(sample, "insert_slice", None)):
            sample.insert_slice(int(params["slice_time"]))
        elif action == "clear_slices" and sample is not None and callable(getattr(sample, "clear_slices", None)):
            sample.clear_slices()
        elif action != "get":
            raise ValueError("action must be get, set_mode, insert_slice, or clear_slices")

        return {
            "device": str(getattr(dev, "name", "")),
            "playback_mode": int(getattr(dev, "playback_mode", 0)),
            "sample_path": str(getattr(sample, "file_path", "")) if sample is not None else "",
            "slices": list(getattr(sample, "slices", []) or []) if sample is not None else [],
        }

    def cmd_clip_edit_ops(self, params: dict[str, Any]) -> dict[str, Any]:
        _t, clip, sidx = self._p1_clip(params)
        op = str(params.get("op", "")).lower()
        if op == "delete":
            slot = list(getattr(_t, "clip_slots", []))[sidx]
            fn = getattr(slot, "delete_clip", None)
            if not callable(fn):
                raise RuntimeError("ClipSlot does not support delete_clip()")
            self._p1_undo(fn)
            return {"op": "delete", "scene_index": sidx, "deleted": True}
        if op == "crop":
            fn = getattr(clip, "crop", None)
            if not callable(fn):
                raise RuntimeError("Clip does not support crop()")
            self._p1_undo(fn)
            return {"op": "crop", "scene_index": sidx}
        if op == "duplicate_loop":
            fn = getattr(clip, "duplicate_loop", None)
            if not callable(fn):
                raise RuntimeError("Clip does not support duplicate_loop()")
            self._p1_undo(fn)
            return {"op": "duplicate_loop", "scene_index": sidx, "loop_end": float(getattr(clip, "loop_end", 0.0))}
        if op == "clear_all_envelopes":
            fn = getattr(clip, "clear_all_envelopes", None)
            if not callable(fn):
                raise RuntimeError("Clip does not support clear_all_envelopes()")
            self._p1_undo(fn)
            return {"op": "clear_all_envelopes", "scene_index": sidx}
        if op == "transpose":
            from .handlers import _read_clip_notes_raw, _to_live_note_specs

            if not bool(getattr(clip, "is_midi_clip", True)):
                raise ValueError("transpose requires a MIDI clip")
            if bool(getattr(self.song, "record_mode", False)) or bool(getattr(self.song, "session_record", False)):
                raise RuntimeError("Stop recording before transposing MIDI notes")
            semis = max(-48, min(48, int(params.get("semitones", 0))))
            notes = _read_clip_notes_raw(clip)
            updated = []
            for n in notes:
                p_new = max(0, min(127, int(n["pitch"]) + semis))
                updated.append({
                    "pitch": p_new,
                    "start_time": float(n["start_time"]),
                    "duration": float(n["duration"]),
                    "velocity": float(n["velocity"]),
                    "mute": bool(n.get("mute", False)),
                    "probability": float(n.get("probability", 1.0)),
                    "velocity_deviation": float(n.get("velocity_deviation", 0.0)),
                    "release_velocity": float(n.get("release_velocity", 64.0)),
                })

            def _replace() -> None:
                clip.remove_notes_extended(0, 128, -1000.0, 100000.0)
                clip.add_new_notes(_to_live_note_specs(updated))

            self._p1_undo(_replace)
            return {"op": "transpose", "semitones": semis, "note_count": len(updated)}
        raise ValueError("op must be delete, crop, duplicate_loop, clear_all_envelopes, or transpose")

    def cmd_macro_variations(self, params: dict[str, Any]) -> dict[str, Any]:
        track, _ = self._p1_track(params)
        dev = self._p1_device(track, params)
        action = str(params.get("action", "list")).lower()
        if action == "store" and callable(getattr(dev, "store_variation", None)):
            self._p1_undo(lambda: dev.store_variation())
        elif action == "recall":
            idx = int(params.get("index", 0))
            if hasattr(dev, "selected_variation_index"):
                dev.selected_variation_index = idx
            if callable(getattr(dev, "recall_selected_variation", None)):
                self._p1_undo(lambda: dev.recall_selected_variation())
        elif action == "delete":
            idx = int(params.get("index", 0))
            if hasattr(dev, "selected_variation_index"):
                dev.selected_variation_index = idx
            if callable(getattr(dev, "delete_selected_variation", None)):
                self._p1_undo(lambda: dev.delete_selected_variation())
        elif action == "randomize" and callable(getattr(dev, "randomize_macros", None)):
            self._p1_undo(lambda: dev.randomize_macros())
        elif action != "list":
            raise ValueError("action must be list, store, recall, delete, or randomize")

        return {
            "device": str(getattr(dev, "name", "")),
            "variation_count": int(getattr(dev, "variation_count", 0)),
            "selected_variation_index": int(getattr(dev, "selected_variation_index", -1)),
        }

    def cmd_chain_selector(self, params: dict[str, Any]) -> dict[str, Any]:
        track, _ = self._p1_track(params)
        dev = self._p1_device(track, params)
        chains = list(getattr(dev, "chains", []) or [])
        cidx = int(params.get("chain_index", 0))
        if not 0 <= cidx < len(chains):
            raise IndexError(f"chain_index {cidx} out of range")
        ch = chains[cidx]
        action = str(params.get("action", "get")).lower()
        if action == "set":
            changed_any = False
            for fld in ("in_note_min", "in_note_max", "out_note_min", "vel_min", "vel_max"):
                if fld in params:
                    if not hasattr(ch, fld):
                        raise NotImplementedError(f"Chain does not expose '{fld}' via Python LOM on this build")
                    setattr(ch, fld, max(0, min(127, int(params[fld]))))
                    changed_any = True
            if not changed_any and any(k in params for k in ("in_note_min", "in_note_max", "out_note_min", "vel_min", "vel_max")):
                raise NotImplementedError("Chain zone properties unavailable")
        elif action != "get":
            raise ValueError("action must be get or set")
        return {
            "chain_index": cidx,
            "name": str(getattr(ch, "name", "")),
            "in_note_min": int(getattr(ch, "in_note_min", 0)),
            "in_note_max": int(getattr(ch, "in_note_max", 127)),
            "out_note_min": int(getattr(ch, "out_note_min", 60)),
            "vel_min": int(getattr(ch, "vel_min", 1)),
            "vel_max": int(getattr(ch, "vel_max", 127)),
        }

    def cmd_browser_preview(self, params: dict[str, Any]) -> dict[str, Any]:
        if self.browser is None:
            raise RuntimeError("Browser API unavailable")
        action = str(params.get("action", "stop")).lower()
        if action == "stop":
            fn = getattr(self.browser, "stop_preview", None)
            if callable(fn):
                fn()
            return {"action": "stop"}
        if action == "preview":
            from .handlers_ext import _find_browser_item

            item = _find_browser_item(
                self.browser,
                uri=params.get("uri"),
                name=params.get("name"),
                category=params.get("category"),
            )
            if item is None:
                raise ValueError("Browser item not found")
            fn = getattr(self.browser, "preview_item", None)
            if callable(fn):
                fn(item)
            return {"action": "preview", "name": str(getattr(item, "name", ""))}
        if action == "collections":
            cols = list(getattr(self.browser, "colors", []) or [])
            return {"count": len(cols), "collections": [str(getattr(c, "name", "")) for c in cols]}
        raise ValueError("action must be preview, stop, or collections")

    def cmd_lom_set(self, params: dict[str, Any]) -> dict[str, Any]:
        path = str(params.get("path", ""))
        prop = str(params.get("property", ""))
        if prop not in SAFE_LOM_SET_PROPS:
            raise PermissionError(f"Property '{prop}' is not in SAFE_LOM_SET_PROPS allowlist")
        obj = self._resolve_lom_object(path)
        val = params.get("value")
        range_map: dict[str, tuple[float, float]] = {
            "tempo": (20.0, 999.0),
            "swing_amount": (0.0, 1.0),
            "groove_amount": (0.0, 1.0),
            "root_note": (0.0, 11.0),
            "color_index": (0.0, 69.0),
            "volume": (0.0, 1.0),
            "panning": (-1.0, 1.0),
            "gain": (0.0, 1.0),
            "pitch_coarse": (-48.0, 48.0),
            "pitch_fine": (-50.0, 50.0),
            "crossfade_assign": (0.0, 2.0),
        }
        if prop in range_map:
            lo, hi = range_map[prop]
            val = finite_float(val, prop, lo, hi)
            if prop in ("root_note", "color_index", "pitch_coarse", "pitch_fine", "crossfade_assign"):
                val = int(round(val))
        undo_excl = [prop] if prop in ("name", "solo", "arm", "color_index") else []
        self._p1_undo(lambda: setattr(obj, prop, val))
        return {"path": path, "property": prop, "read_back": getattr(obj, prop, None), "undo_excluded": undo_excl}

    def cmd_lom_call(self, params: dict[str, Any]) -> dict[str, Any]:
        path = str(params.get("path", ""))
        method = str(params.get("method", ""))
        if method not in SAFE_LOM_CALL_METHODS:
            raise PermissionError(f"Method '{method}' is not in SAFE_LOM_CALL_METHODS allowlist")
        if method in ("crop", "duplicate_loop", "clear_all_envelopes") and (
            bool(getattr(self.song, "record_mode", False)) or bool(getattr(self.song, "session_record", False))
        ):
            raise RuntimeError(f"Stop recording before calling '{method}'")
        obj = self._resolve_lom_object(path)
        fn = getattr(obj, method)
        args = list(params.get("args", []))
        res = self._p1_undo(lambda: fn(*args))
        return {"path": path, "method": method, "result": str(res) if res is not None else None}
