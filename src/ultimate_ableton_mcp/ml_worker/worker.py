"""Isolated ML worker enforcing sequential single-model GPU memory discipline (4 GB VRAM safe)."""

from __future__ import annotations

import gc
import json
import sys
from typing import Any


def _release_vram() -> None:
    gc.collect()
    try:
        import torch

        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except ImportError:
        pass


def handle_probe(_payload: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {"ok": True, "evidence": "[MODEL]", "available": {}}
    for mod in ("torch", "librosa", "basic_pitch", "demucs", "muq", "transformers", "mosqito"):
        try:
            __import__(mod)
            out["available"][mod] = True
        except ImportError:
            out["available"][mod] = False
    try:
        import torch

        out["cuda_available"] = bool(torch.cuda.is_available())
        if torch.cuda.is_available():
            props = torch.cuda.get_device_properties(0)
            out["gpu_name"] = props.name
            out["vram_mb"] = int(props.total_memory // (1024 * 1024))
    except ImportError:
        out["cuda_available"] = False
    return out


def handle_demucs(payload: dict[str, Any]) -> dict[str, Any]:
    import subprocess

    audio_path = str(payload["audio_path"])
    out_dir = str(payload["output_dir"])
    model = str(payload.get("model", "htdemucs"))
    # Segment=7 keeps peak VRAM safe on 4 GB GPUs.
    cmd = [sys.executable, "-m", "demucs", "--segment", "7", "-n", model, "-o", out_dir, audio_path]
    res = subprocess.run(cmd, capture_output=True, text=True)
    _release_vram()
    if res.returncode != 0:
        return {"ok": False, "evidence": "[MODEL]", "error": (res.stderr or res.stdout).strip()[:400]}
    return {"ok": True, "evidence": "[MODEL]", "model": model, "output_dir": out_dir}


def handle_basic_pitch(payload: dict[str, Any]) -> dict[str, Any]:
    from basic_pitch.inference import predict

    audio_path = str(payload["audio_path"])
    _model_output, _midi_data, note_events = predict(audio_path)
    notes = [
        {"start_time": round(float(s), 4), "end_time": round(float(e), 4), "pitch": int(p), "velocity": round(float(a) * 127.0, 1)}
        for s, e, p, a, _b in note_events
    ]
    _release_vram()
    return {"ok": True, "evidence": "[MODEL]", "note_count": len(notes), "notes": notes[:500]}


def main() -> None:
    raw = sys.stdin.read().strip()
    if not raw:
        print(json.dumps({"ok": False, "error": "Empty worker request"}))
        return
    req = json.loads(raw)
    task = req.get("task", "")
    payload = req.get("payload") or {}
    handlers = {
        "probe": handle_probe,
        "demucs": handle_demucs,
        "basic_pitch": handle_basic_pitch,
    }
    fn = handlers.get(task)
    if fn is None:
        print(json.dumps({"ok": False, "error": f"Unknown ML task '{task}'"}))
        return
    try:
        result = fn(payload)
    except ImportError as exc:
        result = {"ok": False, "evidence": "[MODEL]", "error": f"Optional dependency missing: {exc}. Install matching extra."}
    except Exception as exc:
        result = {"ok": False, "evidence": "[MODEL]", "error": str(exc)}
    finally:
        _release_vram()
    print(json.dumps(result))


if __name__ == "__main__":
    main()
