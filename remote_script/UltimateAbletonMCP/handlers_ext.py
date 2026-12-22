"""Extended LOM handlers: browser, racks, drum pads, routing, sidechain, arrangement, display units, resampling."""

from __future__ import annotations

import time
from typing import Any

from .display_values import find_parameter, solve_display_value
from .protocol import CAPABILITIES, UNDO_EXCLUDED_FIELDS, finite_float

BROWSER_MAX_NODES = 2500
BROWSER_DEADLINE_S = 2.0

BROWSER_CATEGORIES = (
    "instruments",
    "audio_effects",
    "midi_effects",
    "drums",
    "sounds",
    "plugins",
    "user_library",
    "packs",
    "samples",
    "clips",
)


def _walk_browser(
    item: Any,
    query: str,
    results: list[dict[str, Any]],
    *,
    max_results: int = 30,
    depth: int = 0,
    max_depth: int = 4,
    path: str = "",
    state: dict[str, Any] | None = None,
) -> None:
    if state is None:
        state = {"visited": 0, "deadline": time.monotonic() + BROWSER_DEADLINE_S}
    if len(results) >= max_results or depth > max_depth:
        return
    if state["visited"] >= BROWSER_MAX_NODES or time.monotonic() > state["deadline"]:
        return
    state["visited"] += 1
    name = str(getattr(item, "name", ""))
    cur_path = f"{path}/{name}" if path else name
    is_loadable = bool(getattr(item, "is_loadable", False))
    if is_loadable and (not query or query in name.lower() or query in cur_path.lower()):
        results.append({
            "name": name,
            "path": cur_path,
            "uri": str(getattr(item, "uri", cur_path)),
            "is_device": bool(getattr(item, "is_device", False)),
            "is_folder": bool(getattr(item, "is_folder", False)),
        })
    try:
        children = list(getattr(item, "children", []) or [])
    except Exception:
        return
    for child in children:
        _walk_browser(child, query, results, max_results=max_results, depth=depth + 1, max_depth=max_depth, path=cur_path, state=state)
        if len(results) >= max_results or state["visited"] >= BROWSER_MAX_NODES or time.monotonic() > state["deadline"]:
            return


def _find_browser_item(browser: Any, *, uri: str | None = None, name: str | None = None) -> Any:
    if browser is None:
        raise RuntimeError("Browser API unavailable on this Live instance")
    target_uri = uri.lower() if uri else None
    target_name = name.lower() if name else None
    state = {"visited": 0, "deadline": time.monotonic() + BROWSER_DEADLINE_S}

    def _search(item: Any, depth: int = 0) -> Any:
        if depth > 5 or state["visited"] >= BROWSER_MAX_NODES or time.monotonic() > state["deadline"]:
            return None
        state["visited"] += 1
        is_loadable = bool(getattr(item, "is_loadable", False))
        item_uri = str(getattr(item, "uri", "")).lower()
        item_name = str(getattr(item, "name", "")).lower()
        if is_loadable:
            if target_uri and item_uri == target_uri:
                return item
            if target_name and item_name == target_name:
                return item
        try:
            children = list(getattr(item, "children", []) or [])
        except Exception:
            return None
        for child in children:
            hit = _search(child, depth + 1)
            if hit is not None:
                return hit
        return None

    for cat in BROWSER_CATEGORIES:
        root = getattr(browser, cat, None)
        if root is not None:
            hit = _search(root)
            if hit is not None:
                return hit
    return None


class ExtendedHandlersMixin:
    """Mixin adding full arrangement, mixing, mastering, routing, rack, and browser commands."""

    song: Any
    app: Any
    browser: Any

    def _resolve_track_ext(self, params: dict[str, Any]) -> tuple[Any, str]:
        from .handlers import _resolve_track

        return _resolve_track(self.song, params)

    def _resolve_device_ext(self, track: Any, params: dict[str, Any]) -> Any:
        from .handlers import _resolve_device

        return _resolve_device(track, params)

    def _undo(self, fn: Any) -> Any:
        from .handlers import _run_undo_step

        return _run_undo_step(self.song, fn)

    def cmd_capabilities(self, _params: dict[str, Any]) -> dict[str, Any]:
        return {"capabilities": list(CAPABILITIES), "undo_excluded": sorted(UNDO_EXCLUDED_FIELDS)}

    def cmd_browser_search(self, params: dict[str, Any]) -> dict[str, Any]:
        if self.browser is None:
            raise RuntimeError("Browser API unavailable on this Live instance")
        query = str(params.get("query", "")).strip().lower()
        category = str(params.get("category", "")).strip().lower()
        max_results = max(1, min(100, int(params.get("max_results", 30))))
        results: list[dict[str, Any]] = []
        cats = (category,) if category in BROWSER_CATEGORIES else BROWSER_CATEGORIES
        for cat in cats:
            root = getattr(self.browser, cat, None)
            if root is not None:
                _walk_browser(root, query, results, max_results=max_results, path=cat)
            if len(results) >= max_results:
                break
        return {"query": query, "count": len(results), "items": results}

    def cmd_browser_load(self, params: dict[str, Any]) -> dict[str, Any]:
        track, label = self._resolve_track_ext(params)
        item = _find_browser_item(self.browser, uri=params.get("uri"), name=params.get("name"))
        if item is None:
            raise ValueError(f"Browser item not found: uri={params.get('uri')} name={params.get('name')}")
        before_count = len(getattr(track, "devices", []))

        def _apply() -> None:
            if hasattr(self.song, "view") and hasattr(self.song.view, "selected_track"):
                self.song.view.selected_track = track
            self.browser.load_item(item)

        self._undo(_apply)
        devices = list(getattr(track, "devices", []))
        loaded = devices[-1].name if len(devices) > before_count else str(getattr(item, "name", ""))
        return {"track": label, "loaded": loaded, "device_count_before": before_count, "device_count_after": len(devices)}

    def cmd_delete_device(self, params: dict[str, Any]) -> dict[str, Any]:
        track, label = self._resolve_track_ext(params)
        devices = list(getattr(track, "devices", []))
        idx = int(params.get("device_index", -1))
        if idx < 0 or idx >= len(devices):
            raise ValueError(f"Invalid device_index {idx} on {label}")
        removed_name = str(devices[idx].name)
        self._undo(lambda: track.delete_device(idx))
        return {"track": label, "deleted": removed_name, "device_count_after": len(track.devices)}

    def cmd_move_device(self, params: dict[str, Any]) -> dict[str, Any]:
        track, label = self._resolve_track_ext(params)
        src = int(params["from_index"])
        dst = int(params["to_index"])
        device = track.devices[src]
        self._undo(lambda: self.song.move_device(device, track, dst))
        return {"track": label, "device": str(device.name), "from_index": src, "to_index": dst}

    def cmd_set_device_enabled(self, params: dict[str, Any]) -> dict[str, Any]:
        track, _ = self._resolve_track_ext(params)
        device = self._resolve_device_ext(track, params)
        enabled = bool(params.get("enabled", True))
        on_param = find_parameter(device, "Device On")
        self._undo(lambda: setattr(on_param, "value", 1.0 if enabled else 0.0))
        return {"device": str(device.name), "enabled": enabled}

    def cmd_show_plugin_window(self, params: dict[str, Any]) -> dict[str, Any]:
        track, _ = self._resolve_track_ext(params)
        device = self._resolve_device_ext(track, params)
        show = bool(params.get("visible", True))
        if not hasattr(device, "is_window_visible"):
            return {"supported": False, "device": str(device.name), "reason": "Not a plugin window or Live version lacks API."}
        device.is_window_visible = show
        return {"supported": True, "device": str(device.name), "visible": show}

    def cmd_set_device_parameter_by_display(self, params: dict[str, Any]) -> dict[str, Any]:
        track, _ = self._resolve_track_ext(params)
        device = self._resolve_device_ext(track, params)
        values: dict[str, Any] = params.get("values", {})
        applied: dict[str, Any] = {}

        def _apply() -> None:
            for pname, target in values.items():
                p = find_parameter(device, pname)
                if not getattr(p, "is_enabled", True):
                    raise ValueError(f"Parameter '{p.name}' is disabled or macro-mapped")
                solved = solve_display_value(p, target)
                p.value = solved
                try:
                    disp = str(p.str_for_value(p.value)) if hasattr(p, "str_for_value") else str(p.value)
                except Exception:
                    disp = f"{float(p.value):.4f}"
                applied[p.name] = {"value": round(float(p.value), 6), "display": disp, "requested": target}

        self._undo(_apply)
        return {"device": str(device.name), "applied": applied}

    def cmd_apply_device_chain(self, params: dict[str, Any]) -> dict[str, Any]:
        track, label = self._resolve_track_ext(params)
        chain_steps: list[dict[str, Any]] = params.get("devices", [])
        loaded_summary: list[dict[str, Any]] = []
        for step in chain_steps:
            dev_name = str(step["name"])
            item = _find_browser_item(self.browser, name=dev_name)
            if item is None:
                loaded_summary.append({"name": dev_name, "loaded": False, "reason": "not found in browser"})
                continue
            before_count = len(list(getattr(track, "devices", [])))
            self._undo(lambda it=item: (setattr(self.song.view, "selected_track", track) if hasattr(self.song, "view") else None, self.browser.load_item(it)))
            devs = list(getattr(track, "devices", []))
            if len(devs) == 0 or len(devs) == before_count:
                loaded_summary.append({"name": dev_name, "loaded": False, "reason": "browser load did not add a device"})
                continue
            dev = devs[-1]
            param_results: dict[str, Any] = {}
            for pname, target in (step.get("params") or {}).items():
                try:
                    p = find_parameter(dev, pname)
                    if not getattr(p, "is_enabled", True):
                        param_results[p.name] = "skipped: disabled or macro-mapped"
                        continue
                    solved = solve_display_value(p, target)
                    p.value = solved
                    try:
                        param_results[p.name] = str(p.str_for_value(p.value)) if hasattr(p, "str_for_value") else p.value
                    except Exception:
                        param_results[p.name] = round(float(p.value), 6)
                except (ValueError, RuntimeError) as exc:
                    param_results[pname] = f"skipped: {exc}"
            loaded_summary.append({"name": str(dev.name), "loaded": True, "params": param_results})
        return {"track": label, "chain": loaded_summary, "undo_excluded": ["selected_track"]}

    def cmd_get_rack_chains(self, params: dict[str, Any]) -> dict[str, Any]:
        track, _ = self._resolve_track_ext(params)
        device = self._resolve_device_ext(track, params)
        chains = []
        for i, ch in enumerate(getattr(device, "chains", [])):
            chains.append({
                "index": i,
                "name": str(getattr(ch, "name", "")),
                "mute": bool(getattr(ch, "mute", False)),
                "solo": bool(getattr(ch, "solo", False)),
                "devices": [str(getattr(d, "name", "")) for d in getattr(ch, "devices", [])],
            })
        return {"device": str(device.name), "chain_count": len(chains), "chains": chains}

    def cmd_set_chain_mixer(self, params: dict[str, Any]) -> dict[str, Any]:
        track, _ = self._resolve_track_ext(params)
        device = self._resolve_device_ext(track, params)
        chain = device.chains[int(params["chain_index"])]
        if "mute" in params:
            chain.mute = bool(params["mute"])
        if "solo" in params:
            chain.solo = bool(params["solo"])
        if "volume" in params and hasattr(chain, "mixer_device"):
            chain.mixer_device.volume.value = max(0.0, min(1.0, float(params["volume"])))
        return {"chain": str(chain.name), "mute": bool(chain.mute), "solo": bool(chain.solo)}

    def cmd_get_drum_pads(self, params: dict[str, Any]) -> dict[str, Any]:
        track, _ = self._resolve_track_ext(params)
        device = self._resolve_device_ext(track, params)
        pads = []
        for pad in getattr(device, "drum_pads", []):
            chains = getattr(pad, "chains", [])
            if chains or params.get("include_empty"):
                pads.append({
                    "note": int(getattr(pad, "note", 0)),
                    "name": str(getattr(pad, "name", "")),
                    "mute": bool(getattr(pad, "mute", False)),
                    "solo": bool(getattr(pad, "solo", False)),
                    "chain_count": len(chains),
                })
        return {"device": str(device.name), "pads": pads}

    def cmd_set_drum_pad_mixer(self, params: dict[str, Any]) -> dict[str, Any]:
        track, _ = self._resolve_track_ext(params)
        device = self._resolve_device_ext(track, params)
        note = int(params["note"])
        pad = next((p for p in getattr(device, "drum_pads", []) if int(p.note) == note), None)
        if pad is None:
            raise ValueError(f"Drum pad note {note} not found")
        if "mute" in params:
            pad.mute = bool(params["mute"])
        if "solo" in params:
            pad.solo = bool(params["solo"])
        return {"note": note, "name": str(pad.name), "mute": bool(pad.mute), "solo": bool(pad.solo)}

    def cmd_set_rack_macro(self, params: dict[str, Any]) -> dict[str, Any]:
        track, _ = self._resolve_track_ext(params)
        device = self._resolve_device_ext(track, params)
        idx = int(params["macro_index"])
        val = max(0.0, min(127.0, float(params["value"])))
        param = find_parameter(device, f"Macro {idx + 1}")
        self._undo(lambda: setattr(param, "value", max(float(param.min), min(float(param.max), val))))
        return {"device": str(device.name), "macro": param.name, "value": float(param.value)}

    def cmd_get_track_routing(self, params: dict[str, Any]) -> dict[str, Any]:
        track, label = self._resolve_track_ext(params)

        def _safe_disp(attr: str) -> str:
            try:
                obj = getattr(track, attr, None)
                return str(getattr(obj, "display_name", "")) if obj is not None else ""
            except (RuntimeError, AttributeError):
                return ""

        def _safe_list(attr: str) -> list[str]:
            try:
                return [str(x.display_name) for x in getattr(track, attr, [])]
            except (RuntimeError, AttributeError):
                return []

        mon_state: int | None
        try:
            mon_state = int(track.current_monitoring_state)
        except (RuntimeError, AttributeError):
            mon_state = None

        return {
            "track": label,
            "input_routing_type": _safe_disp("input_routing_type"),
            "input_routing_channel": _safe_disp("input_routing_channel"),
            "output_routing_type": _safe_disp("output_routing_type"),
            "output_routing_channel": _safe_disp("output_routing_channel"),
            "available_input_types": _safe_list("available_input_routing_types"),
            "available_output_types": _safe_list("available_output_routing_types"),
            "current_monitoring_state": mon_state,
            "monitoring_supported": mon_state is not None,
        }

    def cmd_set_track_routing(self, params: dict[str, Any]) -> dict[str, Any]:
        track, label = self._resolve_track_ext(params)
        changed: dict[str, Any] = {}
        if "input_type" in params:
            want = str(params["input_type"]).lower()
            match = next((x for x in getattr(track, "available_input_routing_types", []) if x.display_name.lower() == want or want in x.display_name.lower()), None)
            if match is None:
                raise ValueError(f"Input routing '{params['input_type']}' not available on {label}")
            track.input_routing_type = match
            changed["input_routing_type"] = match.display_name
        if "output_type" in params:
            want = str(params["output_type"]).lower()
            match = next((x for x in getattr(track, "available_output_routing_types", []) if x.display_name.lower() == want or want in x.display_name.lower()), None)
            if match is None:
                raise ValueError(f"Output routing '{params['output_type']}' not available on {label}")
            track.output_routing_type = match
            changed["output_routing_type"] = match.display_name
        if "monitoring_state" in params:
            try:
                track.current_monitoring_state = int(params["monitoring_state"])
            except (RuntimeError, AttributeError) as exc:
                raise ValueError(f"Monitoring state is not supported on track '{label}'") from exc
            changed["monitoring_state"] = int(params["monitoring_state"])
        return {"track": label, "changed": changed, "undo_excluded": ["monitoring_state"] if "monitoring_state" in changed else []}

    def cmd_set_sidechain_source(self, params: dict[str, Any]) -> dict[str, Any]:
        track, label = self._resolve_track_ext(params)
        device = self._resolve_device_ext(track, params)
        source_name = str(params["source_track_name"]).lower()
        avail = list(getattr(device, "available_input_routing_types", []))
        if not avail:
            raise ValueError(f"Device '{device.name}' does not expose sidechain routing")
        match = next((x for x in avail if source_name == x.display_name.lower() or source_name in x.display_name.lower()), None)
        if match is None:
            raise ValueError(f"Sidechain source '{params['source_track_name']}' not found in {[x.display_name for x in avail]}")
        device.input_routing_type = match
        try:
            sc_on = find_parameter(device, "S/C On")
            sc_on.value = 1.0
        except ValueError:
            pass
        return {"track": label, "device": str(device.name), "sidechain_source": match.display_name}

    def cmd_manage_scene(self, params: dict[str, Any]) -> dict[str, Any]:
        action = str(params.get("action", "list")).lower()
        scenes = list(self.song.scenes)
        if action == "create":
            idx = int(params.get("index", -1))
            if idx < -1 or idx > len(scenes):
                raise IndexError(f"scene index {idx} out of range")
            self._undo(lambda: self.song.create_scene(idx))
            scenes = list(self.song.scenes)
            scene = scenes[idx if idx >= 0 else -1]
            if params.get("name"):
                scene.name = str(params["name"])
            return {"action": "create", "name": str(scene.name), "scene_count": len(scenes)}
        if action == "delete":
            idx = int(params["index"])
            if not (0 <= idx < len(scenes)):
                raise IndexError(f"scene index {idx} out of range")
            self._undo(lambda: self.song.delete_scene(idx))
            return {"action": "delete", "scene_count": len(self.song.scenes)}
        if action == "rename":
            idx = int(params["index"])
            if not (0 <= idx < len(scenes)):
                raise IndexError(f"scene index {idx} out of range")
            scenes[idx].name = str(params["name"])
            return {"action": "rename", "index": idx, "name": str(params["name"])}
        if action == "fire":
            idx = int(params["index"])
            if not (0 <= idx < len(scenes)):
                raise IndexError(f"scene index {idx} out of range")
            scenes[idx].fire()
            return {"action": "fire", "index": idx}
        if action != "list":
            raise ValueError("action must be list, create, delete, rename, or fire")
        return {"scenes": [{"index": i, "name": str(s.name)} for i, s in enumerate(scenes)]}

    def cmd_set_crossfader(self, params: dict[str, Any]) -> dict[str, Any]:
        val = finite_float(params["value"], "value", -1.0, 1.0)
        self.song.master_track.mixer_device.crossfader.value = val
        return {"crossfader": val}

    def cmd_list_arrangement_clips(self, params: dict[str, Any]) -> dict[str, Any]:
        track, label = self._resolve_track_ext(params)
        clips = []
        try:
            raw_clips = list(getattr(track, "arrangement_clips", []) or [])
        except (RuntimeError, AttributeError):
            raw_clips = []
        for idx, c in enumerate(raw_clips):
            clips.append({
                "index": idx,
                "name": str(getattr(c, "name", "")),
                "start_time": float(getattr(c, "start_time", getattr(c, "start_marker", 0.0))),
                "end_time": float(getattr(c, "end_time", float(getattr(c, "start_time", 0.0)) + float(getattr(c, "length", 0.0)))),
                "length": float(getattr(c, "length", 0.0)),
                "is_midi": bool(getattr(c, "is_midi_clip", True)),
            })
        return {"track": label, "clips": clips}

    def cmd_delete_arrangement_clips(self, params: dict[str, Any]) -> dict[str, Any]:
        track, label = self._resolve_track_ext(params)
        start = finite_float(params["start_time"], "start_time", 0.0)
        end = finite_float(params["end_time"], "end_time", 0.0)
        if end < start:
            raise ValueError("end_time must be >= start_time")
        try:
            clips = list(getattr(track, "arrangement_clips", []) or [])
        except (RuntimeError, AttributeError):
            return {"track": label, "deleted_count": 0}
        to_del = []
        for c in clips:
            ct = float(getattr(c, "start_time", getattr(c, "start_marker", 0.0)))
            ce = float(getattr(c, "end_time", ct + float(getattr(c, "length", 0.0))))
            if ct >= start - 1e-6 and ce <= end + 1e-6:
                to_del.append(c)

        def _del() -> None:
            for c in to_del:
                track.delete_clip(c)

        if to_del:
            self._undo(_del)
        return {"track": label, "deleted_count": len(to_del)}

    def cmd_build_arrangement(self, params: dict[str, Any]) -> dict[str, Any]:
        sections: list[dict[str, Any]] = params.get("sections", [])
        placed: list[dict[str, Any]] = []
        prev_time = float(getattr(self.song, "current_song_time", 0.0))
        try:
            for sec in sections:
                scene_idx = int(sec.get("scene_index", 0))
                if scene_idx < 0:
                    raise IndexError(f"scene_index {scene_idx} must be >= 0")
                start_beat = finite_float(sec["start_beat"], "start_beat", 0.0)
                muted = {str(x).lower() for x in sec.get("muted_tracks", [])}
                sec_name = str(sec.get("name", "Section"))
                existing = next((cp for cp in getattr(self.song, "cue_points", []) if abs(float(cp.time) - start_beat) < 1e-4), None)
                if existing is not None:
                    existing.name = sec_name
                else:
                    self.song.current_song_time = start_beat
                    self.song.set_or_delete_cue()
                    for cp in getattr(self.song, "cue_points", []):
                        if abs(float(cp.time) - start_beat) < 1e-4:
                            cp.name = sec_name
                sec_placed = 0
                for t in self.song.tracks:
                    if str(t.name).lower() in muted:
                        continue
                    slots = getattr(t, "clip_slots", [])
                    if scene_idx < len(slots) and slots[scene_idx].has_clip:
                        t.duplicate_clip_to_arrangement(slots[scene_idx].clip, start_beat)
                        sec_placed += 1
                placed.append({"section": sec_name, "start_beat": start_beat, "clips_placed": sec_placed})
        finally:
            self.song.current_song_time = prev_time
        self.song.back_to_arranger = False
        return {"status": "ok", "sections_placed": placed}
