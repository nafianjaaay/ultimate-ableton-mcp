"""Local sample library search and acoustic metadata inspector (no network, no binary exec)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

AUDIO_EXTS = {".wav", ".aif", ".aiff", ".flac", ".mp3", ".ogg"}


def default_sample_dirs() -> list[Path]:
    dirs: list[Path] = []
    override = os.environ.get("ULTIMATE_ABLETON_SAMPLE_DIRS")
    if override:
        dirs.extend(Path(p) for p in override.split(os.pathsep) if p.strip())
    home = Path.home()
    for rel in ("Music", "Documents/Ableton/User Library/Samples", "Downloads"):
        cand = home / rel
        if cand.exists():
            dirs.append(cand)
    return dirs


def search_local_samples(
    query: str = "",
    *,
    roots: list[Path] | None = None,
    category: str = "",
    max_results: int = 40,
) -> list[dict[str, Any]]:
    """Search local audio sample folders by keyword/category with file size and format metadata."""
    search_roots = roots if roots is not None else default_sample_dirs()
    q_tokens = [t for t in query.lower().split() if t]
    cat_tok = category.strip().lower()
    hits: list[dict[str, Any]] = []
    seen: set[str] = set()

    for root in search_roots:
        if not root.exists():
            continue
        for cur, _dirs, files in os.walk(root):
            for fn in files:
                if len(hits) >= max_results:
                    return hits
                ext = os.path.splitext(fn)[1].lower()
                if ext not in AUDIO_EXTS:
                    continue
                fp = Path(cur) / fn
                key = str(fp).lower()
                if key in seen:
                    continue
                text = key
                if q_tokens and not all(tok in text for tok in q_tokens):
                    continue
                if cat_tok and cat_tok not in text:
                    continue
                seen.add(key)
                try:
                    size = fp.stat().st_size
                except OSError:
                    size = 0
                hits.append({
                    "name": fn,
                    "path": str(fp),
                    "ext": ext,
                    "size_bytes": size,
                    "folder": fp.parent.name,
                })
    return hits
