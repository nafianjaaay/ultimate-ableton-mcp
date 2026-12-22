"""Global producer taste ledger, audition choice log, and persistent memory store."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any


def _load_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _save_json_atomic(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


class TasteStore:
    """Stores producer preferences and A/B audition wins locally with atomic writes."""

    def __init__(self, memory_path: Path, taste_path: Path):
        self.memory_path = memory_path
        self.taste_path = taste_path

    def list_notes(self) -> list[dict[str, Any]]:
        data = _load_json(self.memory_path, [])
        return data if isinstance(data, list) else []

    def add_note(self, text: str, key: str | None = None, limit: int = 100) -> dict[str, Any]:
        clean = text.strip()
        if not clean:
            raise ValueError("Memory text cannot be empty")
        notes = self.list_notes()
        entry: dict[str, Any] = {"text": clean, "at": time.strftime("%Y-%m-%d %H:%M")}
        if key:
            entry["key"] = key.strip()
            notes = [n for n in notes if n.get("key") != entry["key"]]
        notes.append(entry)
        notes = notes[-limit:]
        _save_json_atomic(self.memory_path, notes)
        return {"status": "ok", "count": len(notes)}

    def record_audition_choice(
        self,
        context: str,
        winner: str,
        losers: list[str],
        notes: str = "",
        evidence_delta: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Log which variant the producer chose next to the alternatives it beat."""
        ledger = _load_json(self.taste_path, [])
        if not isinstance(ledger, list):
            ledger = []
        rec = {
            "evidence": "[TASTE]",
            "at": time.strftime("%Y-%m-%d %H:%M"),
            "context": context,
            "winner": winner,
            "losers": losers,
            "notes": notes,
            "evidence_delta": evidence_delta or {},
        }
        ledger.append(rec)
        _save_json_atomic(self.taste_path, ledger[-200:])
        return rec

    def get_taste_ledger(self, limit: int = 20) -> list[dict[str, Any]]:
        ledger = _load_json(self.taste_path, [])
        return ledger[-limit:] if isinstance(ledger, list) else []
