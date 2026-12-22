"""Multi-backend audio capture orchestrator (WASAPI process loopback, ASIO-proof Live Resampling, file)."""

from __future__ import annotations

import contextlib
import json
import math
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

import numpy as np
import soundfile as sf

from ultimate_ableton_mcp.config import Settings, get_settings


def _validate_duration(duration_seconds: float, *, lo: float = 0.5, hi: float = 60.0) -> float:
    if isinstance(duration_seconds, bool):
        raise ValueError("duration_seconds must be a finite number, not bool")
    val = float(duration_seconds)
    if not math.isfinite(val):
        raise ValueError(f"duration_seconds must be finite, got {duration_seconds!r}")
    return max(lo, min(hi, val))


def load_audio_file(path: Path, *, start_seconds: float = 0.0, max_seconds: float = 60.0) -> tuple[np.ndarray, int]:
    """Load WAV/FLAC/AIFF/OGG slice cleanly without exhausting RAM."""
    if not path.exists():
        raise FileNotFoundError(f"Audio file not found: {path}")
    info = sf.info(str(path))
    sr = int(info.samplerate)
    start_frame = max(0, int(start_seconds * sr))
    max_frames = int(max_seconds * sr)
    data, read_sr = sf.read(str(path), start=start_frame, frames=max_frames, dtype="float64", always_2d=True)
    return data, int(read_sr)


def wasapi_sidecar_path() -> Path:
    return Path(__file__).resolve().parents[3] / "sidecar" / "wasapi-tap" / "target" / "release" / "wasapi-tap.exe"


def capture_ableton_wasapi(
    duration_seconds: float,
    output_wav: Path,
    *,
    process_name: str = "Ableton Live 12 Suite.exe",
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Invoke compiled Windows WASAPI per-process loopback sidecar targeting Ableton's PID tree."""
    dur = _validate_duration(duration_seconds)
    tap_bin = wasapi_sidecar_path()
    if not tap_bin.exists():
        return {
            "ok": False,
            "backend": "wasapi_process_loopback",
            "reason": "wasapi-tap.exe not built yet; run 'cargo build --release' in sidecar/wasapi-tap/.",
            "fallback": "live_resampling_pass",
        }
    output_wav.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(tap_bin),
        "--process", process_name,
        "--duration", f"{dur:.2f}",
        "--output", str(output_wav),
    ]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=max(15.0, dur + 10.0))
    except subprocess.TimeoutExpired:
        return {
            "ok": False,
            "backend": "wasapi_process_loopback",
            "reason": f"wasapi-tap.exe timed out after {dur + 10.0:.1f}s.",
            "fallback": "live_resampling_pass",
        }
    if res.returncode != 0:
        return {
            "ok": False,
            "backend": "wasapi_process_loopback",
            "reason": (res.stderr or res.stdout).strip()[-400:],
            "fallback": "live_resampling_pass",
        }
    meta: dict[str, Any] = {}
    out_text = res.stdout.strip()
    if out_text.startswith("{"):
        with contextlib.suppress(ValueError):
            parsed = json.loads(out_text)
            if isinstance(parsed, dict):
                meta = parsed
    try:
        audio, sr = load_audio_file(output_wav, max_seconds=dur + 2.0)
    except (sf.LibsndfileError, OSError) as exc:
        return {
            "ok": False,
            "backend": "wasapi_process_loopback",
            "path": str(output_wav),
            "reason": f"Failed to read captured WAV: {exc}",
            "fallback": "live_resampling_pass",
        }
    rms = float(np.sqrt(np.mean(audio ** 2))) if audio.size else 0.0
    if rms < 1e-6:
        return {
            "ok": False,
            "backend": "wasapi_process_loopback",
            "path": str(output_wav),
            "sample_rate": sr,
            "reason": "Captured silence; Ableton may be stopped or using exclusive ASIO bypassing Windows mixer.",
            "fallback": "live_resampling_pass",
            "meta": meta,
        }
    return {
        "ok": True,
        "backend": "wasapi_process_loopback",
        "path": str(output_wav),
        "sample_rate": sr,
        "duration_seconds": round(audio.shape[0] / sr, 3),
        "meta": meta,
    }


def _find_track_index(bridge: Any, track_id: str) -> int | None:
    ps = bridge.call("get_project_state", {})
    for idx, t in enumerate(ps.get("tracks", [])):
        if str(t.get("id")) == str(track_id):
            return idx
    return None


def capture_ableton_resampling(
    bridge: Any,
    duration_seconds: float,
    output_wav: Path,
    *,
    start_time_beats: float | None = None,
    stop_transport_after: bool = True,
    source_clip_slot: tuple[int, int] | None = None,
) -> dict[str, Any]:
    """ASIO-proof & cross-platform capture via a temporary muted Resampling audio track."""
    dur = _validate_duration(duration_seconds)
    ov = bridge.call("get_session_overview", {})
    prev_playing = bool(ov.get("is_playing", False))
    prev_song_time = float(ov.get("current_song_time", 0.0))
    prev_ctq = int(bridge.call("quantization", {"action": "get"}).get("clip_trigger_quantization", 4))

    ps = bridge.call("get_project_state", {})
    if source_clip_slot is not None:
        st_idx, sc_idx = source_clip_slot
        if st_idx < 0 or st_idx >= len(ps.get("tracks", [])) or sc_idx < 0:
            raise ValueError(f"Invalid source_clip_slot: {source_clip_slot}")

    prev_arms = {str(t["track_id"]): bool(t.get("arm", False)) for t in ov.get("tracks", []) if t.get("arm")}
    created = bridge.call(
        "create_track",
        {"kind": "audio", "name": "UA_RESAMPLE_TMP", "expected_project_rev": ps["project_rev"]},
    )
    rid = str(created["track_id"])
    recorded_path: Path | None = None
    track_deleted = False
    cleanup_error: str | None = None

    def _delete_temp_track() -> None:
        nonlocal track_deleted, cleanup_error
        if track_deleted:
            return
        try:
            ps_end = bridge.call("get_project_state", {})
            bridge.call("delete_track", {"track_id": rid, "expected_project_rev": ps_end["project_rev"]})
            track_deleted = True
            cleanup_error = None
        except Exception as exc:
            cleanup_error = str(exc)

    rec_idx: int | None = None
    try:
        # Monitor Off (2) + mute prevent any feedback loop or double-summing.
        bridge.call("set_track_routing", {"track_id": rid, "input_type": "Resampling", "monitoring_state": 2})
        bridge.call("set_track_mixer", {"track_id": rid, "arm": True, "mute": True})
        bridge.call("quantization", {"action": "set", "clip_trigger_quantization": 0})
        if start_time_beats is not None:
            st_val = float(start_time_beats)
            if not math.isfinite(st_val) or st_val < 0.0:
                raise ValueError(f"start_time_beats must be finite and >= 0, got {start_time_beats!r}")
        time.sleep(0.15)

        rec_idx = _find_track_index(bridge, rid)
        if rec_idx is None:
            return {
                "ok": False,
                "backend": "live_resampling_pass",
                "reason": "Temporary resampling track disappeared before recording started.",
                "temp_track_deleted": track_deleted,
            }
        if source_clip_slot is not None and source_clip_slot[0] == rec_idx:
            raise ValueError("source_clip_slot cannot reference the temporary resampling track")

        if source_clip_slot is not None:
            st_idx, sc_idx = source_clip_slot
            bridge.call("lom_call", {"path": f"song.tracks[{rec_idx}].clip_slots[0]", "method": "fire"})
            bridge.call("lom_call", {"path": f"song.tracks[{st_idx}].clip_slots[{sc_idx}]", "method": "fire"})
        else:
            # In Live 12.3, play() resets to start_marker; jump_to_time() sticks cleanly only AFTER play().
            if start_time_beats is not None:
                bridge.call("transport", {"action": "back_to_arranger"})
            if not prev_playing:
                bridge.call("transport", {"action": "play"})
            if start_time_beats is not None:
                time.sleep(0.12)
                bridge.call("transport", {"action": "jump_to_time", "time": float(start_time_beats)})
                time.sleep(0.1)
            bridge.call("lom_call", {"path": f"song.tracks[{rec_idx}].clip_slots[0]", "method": "fire"})

        time.sleep(dur)

        cur_rec_idx = _find_track_index(bridge, rid)
        if cur_rec_idx is not None:
            rec_idx = cur_rec_idx
            bridge.call("lom_call", {"path": f"song.tracks[{rec_idx}].clip_slots[0]", "method": "stop"})
        if source_clip_slot is not None:
            st_idx, sc_idx = source_clip_slot
            with contextlib.suppress(Exception):
                bridge.call("lom_call", {"path": f"song.tracks[{st_idx}].clip_slots[{sc_idx}]", "method": "stop"})
        if stop_transport_after and not prev_playing:
            bridge.call("transport", {"action": "stop"})

        # Wait for Live to stop writing and expose a stable WAV path on disk.
        # Note: on Windows Live holds an exclusive handle until the temp track is deleted,
        # so sf.info() may raise LibsndfileError while locked; release the lock before reading.
        last_size = -1
        for _ in range(25):
            time.sleep(0.15)
            cur_rec_idx = _find_track_index(bridge, rid)
            if cur_rec_idx is None:
                break
            rec_idx = cur_rec_idx
            try:
                fp_res = bridge.call("lom_get", {"path": f"song.tracks.{rec_idx}.clip_slots.0.clip.file_path"})
                raw_path = str(fp_res.get("value", "") or "")
            except Exception:
                raw_path = ""
            if raw_path:
                cand = Path(raw_path)
                if cand.is_file():
                    sz = cand.stat().st_size
                    if sz > 100 and sz == last_size:
                        recorded_path = cand
                        break
                    last_size = sz

        if recorded_path is None:
            _delete_temp_track()
            return {
                "ok": False,
                "backend": "live_resampling_pass",
                "reason": "Recording completed but Ableton did not expose a finalized WAV file in time.",
                "temp_track_deleted": track_deleted,
                "cleanup_error": cleanup_error,
            }

        output_wav.parent.mkdir(parents=True, exist_ok=True)
        # On Windows, Live may briefly hold a sharing lock on the recorded clip WAV.
        # Release the clip by deleting the temporary track only if the source WAV itself is locked.
        copied = False
        last_err: Exception | None = None
        for attempt in range(10):
            try:
                shutil.copy2(recorded_path, output_wav)
                copied = True
                break
            except PermissionError as exc:
                last_err = exc
                locked_src = exc.filename is None or Path(exc.filename) == recorded_path
                if attempt == 0 and locked_src:
                    _delete_temp_track()
                time.sleep(0.15)
        if not copied and last_err is not None:
            raise last_err
    finally:
        with contextlib.suppress(Exception):
            bridge.call("quantization", {"action": "set", "clip_trigger_quantization": prev_ctq})
        if stop_transport_after and not prev_playing:
            with contextlib.suppress(Exception):
                bridge.call("transport", {"action": "stop"})
        if start_time_beats is not None:
            with contextlib.suppress(Exception):
                bridge.call("transport", {"action": "jump_to_time", "time": prev_song_time})
        _delete_temp_track()
        for armed_tid in prev_arms:
            with contextlib.suppress(Exception):
                bridge.call("set_track_mixer", {"track_id": armed_tid, "arm": True})

    try:
        audio, sr = load_audio_file(output_wav, max_seconds=dur + 2.0)
    except (sf.LibsndfileError, OSError) as exc:
        return {
            "ok": False,
            "backend": "live_resampling_pass",
            "path": str(output_wav),
            "reason": f"Failed to read resampled WAV: {exc}",
            "temp_track_deleted": track_deleted,
            "cleanup_error": cleanup_error,
        }

    rms = float(np.sqrt(np.mean(audio ** 2))) if audio.size else 0.0
    if rms < 1e-6:
        return {
            "ok": False,
            "backend": "live_resampling_pass",
            "path": str(output_wav),
            "sample_rate": sr,
            "duration_seconds": round(audio.shape[0] / sr, 3),
            "reason": "Resampling track recorded silence; ensure tracks are unmuted and have active notes/clips.",
            "temp_track_deleted": track_deleted,
            "cleanup_error": cleanup_error,
        }
    result: dict[str, Any] = {
        "ok": True,
        "backend": "live_resampling_pass",
        "path": str(output_wav),
        "sample_rate": sr,
        "duration_seconds": round(audio.shape[0] / sr, 3),
        "rms": round(rms, 6),
        "source_clip_path": str(recorded_path),
        "temp_track_deleted": track_deleted,
    }
    if cleanup_error is not None:
        result["cleanup_error"] = cleanup_error
    return result


def list_capture_backends(settings: Settings | None = None) -> dict[str, Any]:
    _ = settings or get_settings()
    tap_bin = wasapi_sidecar_path()
    return {
        "backends": [
            {
                "name": "wasapi_process_loopback",
                "available": tap_bin.exists(),
                "note": "Zero-cable Windows per-process capture (non-ASIO).",
            },
            {
                "name": "live_resampling_pass",
                "available": True,
                "note": "Automated ASIO-proof & cross-platform capture via temporary muted Resampling track.",
            },
            {
                "name": "m4l_signal_tap",
                "available": True,
                "note": "Optional pre-FX/mid-chain tap generator (.maxpat) on Ableton Live 12 Suite.",
            },
            {
                "name": "offline_file",
                "available": True,
                "note": "Direct WAV/FLAC/AIFF/OGG analysis with Live closed.",
            },
        ]
    }
