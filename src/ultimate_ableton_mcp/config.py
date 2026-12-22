"""Runtime configuration tuned for Windows 11 + Ableton Live 12 Suite + RTX 3050 (4 GB VRAM)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Settings:
    host: str = field(default_factory=lambda: os.environ.get("ULTIMATE_ABLETON_HOST", "127.0.0.1"))
    port: int = field(default_factory=lambda: int(os.environ.get("ULTIMATE_ABLETON_PORT", "9880")))
    auth_token: str | None = field(default_factory=lambda: os.environ.get("ULTIMATE_ABLETON_TOKEN"))
    profile: str = field(default_factory=lambda: os.environ.get("ULTIMATE_ABLETON_PROFILE", "default"))
    data_dir: Path = field(
        default_factory=lambda: Path(
            os.environ.get("ULTIMATE_ABLETON_DATA_DIR", str(Path.home() / ".ultimate-ableton-mcp"))
        )
    )
    timeout_seconds: float = 10.0
    max_vram_mb: int = field(default_factory=lambda: int(os.environ.get("ULTIMATE_ABLETON_MAX_VRAM_MB", "3600")))
    allow_cloud_audio: bool = field(
        default_factory=lambda: os.environ.get("ULTIMATE_ABLETON_ALLOW_CLOUD_AUDIO", "0") == "1"
    )
    max_cloud_audio_seconds: float = 15.0
    sample_rate: int = 48000
    request_confirmation: bool = field(
        default_factory=lambda: os.environ.get("ULTIMATE_ABLETON_CONFIRM", "on").lower() != "off"
    )

    @property
    def memory_file(self) -> Path:
        return self.data_dir / "memory.json"

    @property
    def taste_file(self) -> Path:
        return self.data_dir / "taste_ledger.json"

    @property
    def captures_dir(self) -> Path:
        return self.data_dir / "captures"

    @property
    def snapshots_dir(self) -> Path:
        return self.data_dir / "snapshots"

    @property
    def user_library_override(self) -> Path | None:
        raw = os.environ.get("ABLETON_USER_LIBRARY")
        return Path(raw) if raw else None


def get_settings() -> Settings:
    return Settings()
