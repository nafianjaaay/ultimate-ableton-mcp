"""Multi-backend audio capture orchestrator (WASAPI process loopback, file, fallback notice)."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import numpy as np
import soundfile as sf

from ultimate_ableton_mcp.config import Settings, get_settings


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
    tap_bin = wasapi_sidecar_path()
    if not tap_bin.exists():
        return {
            "ok": False,
            "backend": "wasapi_process_loopback",
            "reason": "wasapi-tap.exe not built yet; run 'cargo build --release' in sidecar/wasapi-tap/.",
            "fallback": "resampling_pass",
        }
    output_wav.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(tap_bin),
        "--process", process_name,
        "--duration", f"{duration_seconds:.2f}",
        "--output", str(output_wav),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=max(15.0, duration_seconds + 10.0))
    if res.returncode != 0:
        return {
            "ok": False,
            "backend": "wasapi_process_loopback",
            "reason": (res.stderr or res.stdout).strip()[:400],
            "fallback": "resampling_pass",
        }
    meta = json.loads(res.stdout.strip()) if res.stdout.strip().startswith("{") else {}
    audio, sr = load_audio_file(output_wav, max_seconds=duration_seconds + 2.0)
    rms = float(np.sqrt(np.mean(audio ** 2))) if audio.size else 0.0
    if rms < 1e-6:
        return {
            "ok": False,
            "backend": "wasapi_process_loopback",
            "path": str(output_wav),
            "sample_rate": sr,
            "reason": "Captured silence; Ableton may be stopped or using exclusive ASIO bypassing Windows mixer.",
            "fallback": "resampling_pass_or_m4l_tap",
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


def list_capture_backends(settings: Settings | None = None) -> dict[str, Any]:
    _ = settings or get_settings()
    tap_bin = wasapi_sidecar_path()
    return {
        "backends": [
            {"name": "wasapi_process_loopback", "available": tap_bin.exists(), "note": "Zero-cable per-process capture (non-ASIO)."},
            {"name": "live_resampling_pass", "available": True, "note": "Works with ASIO and all Live editions via temporary Resampling track."},
            {"name": "m4l_signal_tap", "available": True, "note": "Optional pre-FX/mid-chain tap on Ableton Live 12 Suite."},
            {"name": "offline_file", "available": True, "note": "Direct WAV/FLAC/AIFF/OGG analysis with Live closed."},
        ]
    }
