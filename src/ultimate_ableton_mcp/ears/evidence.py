"""Evidence provenance tags separating measurements, model outputs, heuristics, and taste."""

from __future__ import annotations

from typing import Any, Literal

EvidenceKind = Literal["MEASURED", "MODEL", "HEURISTIC", "TASTE"]


def tag(kind: EvidenceKind, label: str, value: Any, *, confidence: float | None = None, unit: str | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {"evidence": f"[{kind}]", "label": label, "value": value}
    if unit is not None:
        out["unit"] = unit
    if confidence is not None:
        out["confidence"] = round(float(confidence), 3)
    return out
