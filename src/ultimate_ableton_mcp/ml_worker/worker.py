"""Isolated ML worker enforcing sequential single-model GPU memory discipline (4 GB VRAM safe)."""

from __future__ import annotations

import gc
import json
import math
import os
import sys
import traceback
from pathlib import Path
from typing import Any

DEFAULT_SEMANTIC_TAGS = (
    "warm analog sound",
    "harsh or brittle highs",
    "muddy low mids",
    "punchy transient attack",
    "over-compressed or squashed",
    "wide stereo image",
    "thin weak low end",
    "clean balanced mix",
)

ALLOWED_DEMUCS_MODELS = frozenset({"htdemucs", "htdemucs_ft", "htdemucs_6s", "mdx_extra_q"})
ALLOWED_CLAP_MODELS = frozenset({"laion/clap-htsat-unfused", "laion/larger_clap_music"})
ALLOWED_MUQ_MODELS = frozenset({"OpenMuQ/MuQ-MuLan-large"})
MAX_AUDIO_SECONDS = 120.0
MAX_LABELS = 32


def _validate_audio_path(raw: Any) -> str:
    text = str(raw or "").strip()
    if not text:
        raise ValueError("audio_path is required")
    if text.startswith(("\\\\", "//")):
        raise ValueError("UNC/network paths are rejected")
    resolved = os.path.realpath(text)
    if not Path(resolved).is_file():
        raise FileNotFoundError(f"Audio file not found: {resolved}")
    return resolved


def _validate_max_seconds(raw: Any, default: float = 30.0) -> float:
    if isinstance(raw, bool):
        raise ValueError("max_seconds must be numeric")
    val = float(default if raw is None else raw)
    if not math.isfinite(val) or val <= 0.0:
        raise ValueError(f"max_seconds must be finite and > 0, got {raw!r}")
    return min(MAX_AUDIO_SECONDS, val)


def _validate_labels(raw: Any) -> list[str]:
    items = list(raw) if raw else list(DEFAULT_SEMANTIC_TAGS)
    if len(items) > MAX_LABELS:
        raise ValueError(f"At most {MAX_LABELS} labels allowed (got {len(items)})")
    cleaned = [str(x).strip()[:120] for x in items if str(x).strip()]
    if not cleaned:
        raise ValueError("labels must contain at least one non-empty string")
    return cleaned


def _read_audio_slice(audio_path: str, max_seconds: float) -> tuple[Any, int]:
    import soundfile as sf

    info = sf.info(audio_path)
    sr = int(info.samplerate)
    max_frames = max(1, int(sr * max_seconds))
    audio, read_sr = sf.read(audio_path, frames=max_frames, dtype="float32", always_2d=True)
    return audio.mean(axis=1), int(read_sr)


def _sanitize_json(obj: Any) -> Any:
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    if isinstance(obj, dict):
        return {k: _sanitize_json(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_sanitize_json(v) for v in obj]
    return obj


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
    for mod in ("torch", "librosa", "basic_pitch", "demucs", "muq", "transformers", "mosqito", "audiobox_aesthetics", "beat_this"):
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

    audio_path = _validate_audio_path(payload.get("audio_path"))
    out_raw = str(payload.get("output_dir") or "").strip()
    if not out_raw or out_raw.startswith(("\\\\", "//")):
        raise ValueError("Valid local output_dir is required")
    out_dir = os.path.realpath(out_raw)
    model = str(payload.get("model", "htdemucs")).strip()
    if model not in ALLOWED_DEMUCS_MODELS:
        raise ValueError(f"Demucs model '{model}' not allowed; use one of {sorted(ALLOWED_DEMUCS_MODELS)}")
    timeout_s = max(30.0, min(600.0, float(payload.get("timeout_seconds", 300.0))))
    # Segment=7 keeps peak VRAM safe on 4 GB GPUs; '--' prevents CLI flag injection.
    cmd = [sys.executable, "-m", "demucs", "--segment", "7", "-n", model, "-o", out_dir, "--", audio_path]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_s)
    if res.returncode != 0:
        return {"ok": False, "evidence": "[MODEL]", "error": (res.stderr or res.stdout).strip()[-400:]}
    return {"ok": True, "evidence": "[MODEL]", "model": model, "output_dir": out_dir}


def handle_basic_pitch(payload: dict[str, Any]) -> dict[str, Any]:
    from basic_pitch.inference import predict

    audio_path = _validate_audio_path(payload.get("audio_path"))
    _model_output, _midi_data, note_events = predict(audio_path)
    all_notes = [
        {"start_time": round(float(s), 4), "end_time": round(float(e), 4), "pitch": int(p), "velocity": round(float(a) * 127.0, 1)}
        for s, e, p, a, _b in note_events
    ]
    truncated = len(all_notes) > 500
    return {"ok": True, "evidence": "[MODEL]", "note_count": len(all_notes), "truncated": truncated, "notes": all_notes[:500]}


def handle_audio_features(payload: dict[str, Any]) -> dict[str, Any]:
    import librosa
    import numpy as np

    audio_path = _validate_audio_path(payload.get("audio_path"))
    max_s = _validate_max_seconds(payload.get("max_seconds"), 30.0)
    y, sr = librosa.load(audio_path, sr=None, mono=True, duration=max_s)
    if y.size == 0:
        raise ValueError("Audio file contains zero samples")
    tempo_raw, beats = librosa.beat.beat_track(y=y, sr=sr)
    tempo_val = float(np.atleast_1d(tempo_raw)[0])
    rolloff = float(np.mean(librosa.feature.spectral_rolloff(y=y, sr=sr)))
    flatness = float(np.mean(librosa.feature.spectral_flatness(y=y)))
    zcr = float(np.mean(librosa.feature.zero_crossing_rate(y=y)))
    chroma = np.mean(librosa.feature.chroma_stft(y=y, sr=sr), axis=1)
    notes = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
    return {
        "ok": True,
        "evidence": "[MEASURED]",
        "sample_rate": int(sr),
        "duration_seconds": round(float(len(y)) / max(1.0, float(sr)), 3),
        "tempo_bpm": round(tempo_val, 2),
        "beat_count": int(len(beats)),
        "spectral_rolloff_hz": round(rolloff, 1),
        "spectral_flatness": round(flatness, 5),
        "zero_crossing_rate": round(zcr, 5),
        "dominant_pitch_class": notes[int(np.argmax(chroma)) % 12],
    }


def handle_clap(payload: dict[str, Any]) -> dict[str, Any]:
    import torch
    from scipy import signal
    from transformers import ClapModel, ClapProcessor

    audio_path = _validate_audio_path(payload.get("audio_path"))
    labels = _validate_labels(payload.get("labels"))
    max_s = _validate_max_seconds(payload.get("max_seconds"), 15.0)
    model_id = str(payload.get("model_id", "laion/clap-htsat-unfused")).strip()
    if model_id not in ALLOWED_CLAP_MODELS:
        raise ValueError(f"CLAP model '{model_id}' not allowed; use one of {sorted(ALLOWED_CLAP_MODELS)}")

    mono, sr = _read_audio_slice(audio_path, max_s)
    # CLAP expects 48000 Hz input; resample when source rate differs.
    if sr != 48000:
        mono = signal.resample_poly(mono, 48000, sr).astype("float32")
        sr = 48000

    device = "cuda" if torch.cuda.is_available() else "cpu"
    dtype = torch.float16 if device == "cuda" else torch.float32
    processor = ClapProcessor.from_pretrained(model_id)
    model = ClapModel.from_pretrained(model_id, torch_dtype=dtype, use_safetensors=True).to(device)
    model.eval()
    inputs: dict[str, Any] | None = None
    outputs: Any = None
    try:
        inputs = processor(text=labels, audios=mono, sampling_rate=sr, return_tensors="pt", padding=True)
        inputs = {k: v.to(device) for k, v in inputs.items()}
        with torch.no_grad():
            outputs = model(**inputs)
            probs = outputs.logits_per_audio.softmax(dim=-1)[0].float().cpu().tolist()
        ranked_pairs = sorted(
            ((round(float(sc), 4), lbl) for lbl, sc in zip(labels, probs, strict=False)),
            key=lambda pair: pair[0],
            reverse=True,
        )
        ranked = [{"label": lbl, "score": sc} for sc, lbl in ranked_pairs]
        return {"ok": True, "evidence": "[MODEL]", "model": model_id, "device": device, "tags": ranked}
    finally:
        del outputs, inputs, model, processor


def handle_muq(payload: dict[str, Any]) -> dict[str, Any]:
    import torch
    from muq import MuQMuLan

    audio_path = _validate_audio_path(payload.get("audio_path"))
    labels = _validate_labels(payload.get("labels"))
    max_s = _validate_max_seconds(payload.get("max_seconds"), 15.0)
    model_id = str(payload.get("model_id", "OpenMuQ/MuQ-MuLan-large")).strip()
    if model_id not in ALLOWED_MUQ_MODELS:
        raise ValueError(f"MuQ model '{model_id}' not allowed; use one of {sorted(ALLOWED_MUQ_MODELS)}")

    mono, _sr = _read_audio_slice(audio_path, max_s)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    dtype = torch.float16 if device == "cuda" else torch.float32
    model = MuQMuLan.from_pretrained(model_id).to(device=device, dtype=dtype)
    model.eval()
    wav_t: Any = None
    audio_emb: Any = None
    text_emb: Any = None
    try:
        wav_t = torch.from_numpy(mono).unsqueeze(0).to(device=device, dtype=dtype)
        with torch.no_grad():
            audio_emb = model(wavs=wav_t)
            text_emb = model(texts=labels)
            sims = model.calc_similarity(audio_emb, text_emb)[0].float().cpu().tolist()
        ranked_pairs = sorted(
            ((round(float(sc), 4), lbl) for lbl, sc in zip(labels, sims, strict=False)),
            key=lambda pair: pair[0],
            reverse=True,
        )
        ranked = [{"label": lbl, "similarity": sc} for sc, lbl in ranked_pairs]
        return {"ok": True, "evidence": "[MODEL]", "model": model_id, "device": device, "tags": ranked}
    finally:
        del text_emb, audio_emb, wav_t, model


def handle_mosqito(payload: dict[str, Any]) -> dict[str, Any]:
    import numpy as np
    from mosqito.sq_metrics import loudness_zwtv, roughness_dw, sharpness_din_tv

    audio_path = _validate_audio_path(payload.get("audio_path"))
    max_s = _validate_max_seconds(payload.get("max_seconds"), 10.0)
    mono, sr = _read_audio_slice(audio_path, max_s)
    n_sone, _n_spec, _bark, _t = loudness_zwtv(mono.astype("float64"), fs=sr, field_type="free")
    sharp, _t2 = sharpness_din_tv(mono.astype("float64"), fs=sr, weighting="din")
    rough, _r_spec, _bark2, _t3 = roughness_dw(mono.astype("float64"), fs=sr)
    return {
        "ok": True,
        "evidence": "[MEASURED]",
        "zwicker_loudness_sone_mean": round(float(np.mean(n_sone)), 3),
        "zwicker_loudness_sone_max": round(float(np.max(n_sone)), 3),
        "din_sharpness_acum_mean": round(float(np.mean(sharp)), 3),
        "roughness_asper_mean": round(float(np.mean(rough)), 3),
    }


def handle_audiobox_aesthetics(payload: dict[str, Any]) -> dict[str, Any]:
    """Run Meta Audiobox Aesthetics (PQ/PC/CE/CU, 1-10 scale) sequentially with strict VRAM release."""
    from audiobox_aesthetics.infer import initialize_predictor

    audio_path = _validate_audio_path(payload.get("audio_path"))
    req_item: dict[str, Any] = {"path": audio_path}
    if payload.get("start_time") is not None:
        req_item["start_time"] = float(payload["start_time"])
    if payload.get("end_time") is not None:
        req_item["end_time"] = float(payload["end_time"])

    predictor = initialize_predictor()
    try:
        preds = predictor.forward([req_item])
        raw = preds[0] if isinstance(preds, list) and preds else {}
        scores = {axis: round(float(raw[axis]), 3) for axis in ("PQ", "PC", "CE", "CU") if axis in raw}
        return {"ok": True, "evidence": "[MODEL]", "model": "facebook/audiobox-aesthetics", "scores": scores}
    finally:
        del predictor


def handle_beat_this(payload: dict[str, Any]) -> dict[str, Any]:
    """Run CPJKU/beat_this downbeat/beat tracker (4 GB VRAM safe, dbn=False)."""
    from beat_this.inference import File2Beats

    audio_path = _validate_audio_path(payload.get("audio_path"))
    f2b = File2Beats(checkpoint_path="final0", dbn=False)
    try:
        beats, downbeats = f2b(audio_path)
        return {
            "ok": True,
            "evidence": "[MODEL]",
            "model": "CPJKU/beat_this",
            "beats_s": [round(float(t), 4) for t in list(beats)[:256]],
            "downbeats_s": [round(float(t), 4) for t in list(downbeats)[:128]],
        }
    finally:
        del f2b


def main() -> None:
    handlers = {
        "probe": handle_probe,
        "demucs": handle_demucs,
        "basic_pitch": handle_basic_pitch,
        "audio_features": handle_audio_features,
        "clap": handle_clap,
        "muq": handle_muq,
        "mosqito": handle_mosqito,
        "audiobox_aesthetics": handle_audiobox_aesthetics,
        "beat_this": handle_beat_this,
    }
    result: dict[str, Any]
    try:
        raw = sys.stdin.read().strip()
        if not raw:
            result = {"ok": False, "error": "Empty worker request"}
        else:
            req = json.loads(raw)
            if not isinstance(req, dict):
                raise ValueError("Request JSON must be an object")
            task = req.get("task", "")
            payload = req.get("payload") or {}
            if not isinstance(task, str) or not isinstance(payload, dict):
                raise ValueError("task must be a string and payload must be an object")
            fn = handlers.get(task)
            if fn is None:
                result = {"ok": False, "error": f"Unknown ML task '{task}'. Available: {sorted(handlers)}"}
            else:
                result = fn(payload)
    except ImportError as exc:
        if exc.__traceback__ is not None:
            traceback.clear_frames(exc.__traceback__)
        result = {
            "ok": False,
            "evidence": "[MODEL]",
            "error": f"Optional dependency missing: {exc}. Install matching extra (ml-gpu, ml-basic-pitch, ml-demucs, ml-muq, or psychoacoustics).",
        }
    except Exception as exc:
        if exc.__traceback__ is not None:
            traceback.clear_frames(exc.__traceback__)
        result = {"ok": False, "evidence": "[MODEL]", "error": str(exc)}
    _release_vram()
    print(json.dumps(_sanitize_json(result), allow_nan=False))


if __name__ == "__main__":
    main()
