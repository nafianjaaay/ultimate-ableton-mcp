"""Sequential 4 GB VRAM-safe neural worker client and opt-in audio LLM privacy gate."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from ultimate_ableton_mcp.config import Settings, get_settings


class PrivacyConsentError(PermissionError):
    pass


def check_cloud_audio_allowed(duration_seconds: float, *, user_consent: bool, settings: Settings | None = None) -> None:
    cfg = settings or get_settings()
    if not cfg.allow_cloud_audio:
        raise PrivacyConsentError(
            "Cloud audio upload is disabled by default. Set ULTIMATE_ABLETON_ALLOW_CLOUD_AUDIO=1 to opt in."
        )
    if not user_consent:
        raise PrivacyConsentError("Explicit per-clip user_consent=True is required before sending audio externally.")
    if duration_seconds > cfg.max_cloud_audio_seconds:
        raise ValueError(
            f"Excerpt duration {duration_seconds:.1f}s exceeds max_cloud_audio_seconds={cfg.max_cloud_audio_seconds:.1f}s."
        )


def probe_ml_capabilities() -> dict[str, Any]:
    """Check which optional neural extras are installed in the current environment."""
    caps: dict[str, bool] = {}
    for mod in ("torch", "librosa", "basic_pitch", "demucs", "muq", "transformers", "mosqito"):
        try:
            __import__(mod)
            caps[mod] = True
        except ImportError:
            caps[mod] = False
    return {
        "installed": caps,
        "vram_policy": "sequential_single_model_unload",
        "recommended_rtx3050_4gb": {
            "basic_pitch": "fits (CPU or ~150 MB VRAM)",
            "clap": "fits (~0.8-1.2 GB VRAM fp16)",
            "muq_mulan": "fits (~1.2-2.0 GB VRAM fp16)",
            "demucs_htdemucs": "fits (~1.5-2.2 GB VRAM with chunking)",
            "qwen3_omni_30b": "too large for 4 GB VRAM; use opt-in API instead",
        },
    }


def run_ml_worker_task(task: str, payload: dict[str, Any], *, timeout: float = 300.0) -> dict[str, Any]:
    """Spawn isolated ml_worker subprocess so GPU memory is reclaimed by OS exit."""
    worker_script = Path(__file__).resolve().parents[1] / "ml_worker" / "worker.py"
    req = json.dumps({"task": task, "payload": payload})
    res = subprocess.run(
        [sys.executable, str(worker_script)],
        input=req,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    if res.returncode != 0:
        return {"ok": False, "evidence": "[MODEL]", "error": (res.stderr or res.stdout).strip()[:500]}
    return json.loads(res.stdout.strip())
