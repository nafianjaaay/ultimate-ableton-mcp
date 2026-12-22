"""Optimistic concurrency, delta snapshots, idempotency receipts, and selective undo."""

from __future__ import annotations

import hashlib
import json
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any

MAX_ENTRIES = 2048
TTL_SECONDS = 1800.0
MAX_BYTES = 16 * 1024 * 1024

NOTE_FIELDS = (
    "pitch",
    "start_time",
    "duration",
    "velocity",
    "mute",
    "probability",
    "velocity_deviation",
    "release_velocity",
)

SHORT_KEYS = {
    "note_id": "id",
    "pitch": "p",
    "start_time": "t",
    "duration": "d",
    "velocity": "v",
    "mute": "m",
    "probability": "pr",
    "velocity_deviation": "vd",
    "release_velocity": "rv",
}


class ConcurrencyError(Exception):
    def __init__(self, code: str, message: str, recovery: str, applied: bool | str = False):
        super().__init__(message)
        self.code = code
        self.message = message
        self.recovery = recovery
        self.applied = applied


def normalize_note(note: dict[str, Any]) -> dict[str, Any]:
    return {
        "note_id": int(note.get("note_id", note.get("id", 0))),
        "pitch": int(note.get("pitch", note.get("p", 60))),
        "start_time": round(float(note.get("start_time", note.get("t", 0.0))), 6),
        "duration": round(float(note.get("duration", note.get("d", 0.25))), 6),
        "velocity": round(float(note.get("velocity", note.get("v", 100.0))), 4),
        "mute": bool(note.get("mute", note.get("m", False))),
        "probability": round(float(note.get("probability", note.get("pr", 1.0))), 4),
        "velocity_deviation": round(float(note.get("velocity_deviation", note.get("vd", 0.0))), 4),
        "release_velocity": round(float(note.get("release_velocity", note.get("rv", 64.0))), 4),
    }


def compact_note(note: dict[str, Any]) -> dict[str, Any]:
    n = normalize_note(note)
    return {short: n[full] for full, short in SHORT_KEYS.items()}


def _stable_hash(payload: Any) -> str:
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]


@dataclass
class ClipSnapshot:
    rev: str
    clip_id: str
    scope: tuple[Any, ...] | None
    notes_by_id: dict[int, dict[str, Any]]
    meta: dict[str, Any]
    created_at: float
    size_bytes: int
    consumed: bool = False


@dataclass
class Receipt:
    operation_id: str
    args_hash: str
    outcome: dict[str, Any]
    created_at: float
    size_bytes: int


@dataclass
class UndoRecord:
    history_id: str
    clip_id: str
    added_ids: list[int] = field(default_factory=list)
    added_notes: dict[int, dict[str, Any]] = field(default_factory=dict)
    deleted_notes: list[dict[str, Any]] = field(default_factory=list)
    modified_before: dict[int, dict[str, Any]] = field(default_factory=dict)
    modified_after: dict[int, dict[str, Any]] = field(default_factory=dict)
    consumed: bool = False
    created_at: float = 0.0
    size_bytes: int = 0


class ConcurrencyStore:
    """Bounded in-memory guard tracking clip revisions, receipts, and selective diffs."""

    def __init__(self, max_entries: int = MAX_ENTRIES, ttl_seconds: float = TTL_SECONDS, max_bytes: int = MAX_BYTES):
        self.max_entries = max_entries
        self.ttl_seconds = ttl_seconds
        self.max_bytes = max_bytes
        self._snapshots: OrderedDict[str, ClipSnapshot] = OrderedDict()
        self._latest_rev_by_clip: dict[str, str] = {}
        self._receipts: OrderedDict[str, Receipt] = OrderedDict()
        self._undo: OrderedDict[str, UndoRecord] = OrderedDict()
        self._project_rev: str | None = None
        self._hist_seq = 0

    def _evict(self, store: OrderedDict[str, Any]) -> None:
        now = time.monotonic()
        stale = [k for k, v in store.items() if (now - v.created_at) > self.ttl_seconds]
        for k in stale:
            store.pop(k, None)
        while len(store) > self.max_entries:
            store.popitem(last=False)
        total = sum(getattr(v, "size_bytes", 0) for v in store.values())
        while total > self.max_bytes and store:
            _, dropped = store.popitem(last=False)
            total -= getattr(dropped, "size_bytes", 0)

    def clear(self) -> None:
        self._snapshots.clear()
        self._latest_rev_by_clip.clear()
        self._receipts.clear()
        self._undo.clear()
        self._project_rev = None

    def compute_project_rev(self, structure_payload: dict[str, Any]) -> str:
        rev = _stable_hash(structure_payload)
        self._project_rev = rev
        return rev

    def verify_project_rev(self, expected_rev: str | None, current_structure: dict[str, Any]) -> str:
        current = _stable_hash(current_structure)
        if not expected_rev or expected_rev != current:
            raise ConcurrencyError(
                "PROJECT_STATE_CONFLICT",
                "Project structure changed since last get_project_state call.",
                "reread_replan",
            )
        return current

    def _index_unique_notes(self, notes: list[dict[str, Any]]) -> dict[int, dict[str, Any]]:
        out: dict[int, dict[str, Any]] = {}
        for idx, raw in enumerate(notes):
            n = normalize_note(raw)
            nid = n["note_id"]
            if nid in out:
                raise ConcurrencyError(
                    "MIDI_DUPLICATE_NOTE_ID",
                    f"Duplicate note_id {nid} at index {idx}.",
                    "reread_replan",
                )
            out[nid] = n
        return out

    def record_clip_state(
        self,
        clip_id: str,
        notes: list[dict[str, Any]],
        meta: dict[str, Any],
        scope: tuple[Any, ...] | None = None,
    ) -> ClipSnapshot:
        norm = self._index_unique_notes(notes)
        ordered_notes = [norm[k] for k in sorted(norm)]
        rev = _stable_hash({"clip_id": clip_id, "scope": scope, "notes": ordered_notes, "meta": meta})
        raw_size = len(json.dumps(ordered_notes)) + len(json.dumps(meta))
        snap = ClipSnapshot(
            rev=rev,
            clip_id=clip_id,
            scope=scope,
            notes_by_id=norm,
            meta=dict(meta),
            created_at=time.monotonic(),
            size_bytes=raw_size,
        )
        key = f"{clip_id}:{rev}"
        self._snapshots[key] = snap
        self._snapshots.move_to_end(key)
        self._latest_rev_by_clip[clip_id] = rev
        self._evict(self._snapshots)
        active_cids = {s.clip_id for s in self._snapshots.values()}
        for cid_k in [c for c in self._latest_rev_by_clip if c not in active_cids]:
            self._latest_rev_by_clip.pop(cid_k, None)
        return snap

    def compute_delta(
        self,
        clip_id: str,
        since_rev: str,
        new_snap: ClipSnapshot,
    ) -> dict[str, Any]:
        old = self._snapshots.get(f"{clip_id}:{since_rev}")
        if old is None or old.scope != new_snap.scope:
            return {
                "clip_id": clip_id,
                "mode": "full",
                "fallback": "baseline_unavailable",
                "rev": new_snap.rev,
                "notes": [compact_note(n) for n in new_snap.notes_by_id.values()],
            }
        added = []
        removed = []
        modified = []
        for nid, note in new_snap.notes_by_id.items():
            prev = old.notes_by_id.get(nid)
            if prev is None:
                added.append(compact_note(note))
            else:
                patch: dict[str, Any] = {"id": nid}
                for f in NOTE_FIELDS:
                    if prev[f] != note[f]:
                        patch[SHORT_KEYS[f]] = note[f]
                if len(patch) > 1:
                    modified.append(patch)
        for nid in old.notes_by_id:
            if nid not in new_snap.notes_by_id:
                removed.append(nid)
        return {
            "clip_id": clip_id,
            "mode": "delta",
            "since_rev": since_rev,
            "rev": new_snap.rev,
            "added": added,
            "removed": removed,
            "modified": modified,
        }

    def check_receipt(self, operation_id: str | None, args_payload: dict[str, Any]) -> dict[str, Any] | None:
        if not operation_id:
            return None
        self._evict(self._receipts)
        rec = self._receipts.get(operation_id)
        if rec is None:
            return None
        args_hash = _stable_hash(args_payload)
        if rec.args_hash != args_hash:
            raise ConcurrencyError(
                "MIDI_OPERATION_ID_REUSED",
                f"operation_id '{operation_id}' was already used with different arguments.",
                "fix_arguments",
            )
        replayed = dict(rec.outcome)
        replayed["replayed"] = True
        replayed.pop("rev", None)
        return replayed

    def store_receipt(self, operation_id: str | None, args_payload: dict[str, Any], outcome: dict[str, Any]) -> None:
        if not operation_id:
            return
        raw_size = len(json.dumps(outcome, default=str))
        self._receipts[operation_id] = Receipt(
            operation_id=operation_id,
            args_hash=_stable_hash(args_payload),
            outcome=dict(outcome),
            created_at=time.monotonic(),
            size_bytes=raw_size,
        )
        self._receipts.move_to_end(operation_id)
        self._evict(self._receipts)

    def peek_snapshot_scope(self, clip_id: str, expected_rev: str | None) -> tuple[Any, ...] | None:
        if not expected_rev:
            return None
        self._evict(self._snapshots)
        snap = self._snapshots.get(f"{clip_id}:{expected_rev}")
        return snap.scope if snap is not None else None

    def verify_clip_write(
        self,
        clip_id: str,
        expected_rev: str | None,
        current_notes: list[dict[str, Any]],
        current_meta: dict[str, Any],
        *,
        require_full_scope: bool = False,
    ) -> ClipSnapshot:
        if not expected_rev:
            raise ConcurrencyError(
                "MIDI_STATE_CONFLICT",
                "expected_rev is required; read the clip with get_clip_notes first.",
                "reread_replan",
            )
        self._evict(self._snapshots)
        snap = self._snapshots.get(f"{clip_id}:{expected_rev}")
        if snap is None or snap.consumed:
            raise ConcurrencyError(
                "MIDI_STATE_CONFLICT",
                "Revision token expired, unknown, or already consumed.",
                "reread_replan",
            )
        if require_full_scope and snap.scope is not None:
            raise ConcurrencyError(
                "MIDI_SCOPE_INSUFFICIENT",
                "This operation requires a full-clip read token.",
                "read_full_clip",
            )
        curr_norm = self._index_unique_notes(current_notes)
        curr_ordered = [curr_norm[k] for k in sorted(curr_norm)]
        curr_rev = _stable_hash({"clip_id": clip_id, "scope": snap.scope, "notes": curr_ordered, "meta": current_meta})
        if curr_rev != expected_rev:
            raise ConcurrencyError(
                "MIDI_STATE_CONFLICT",
                "Clip notes or metadata changed since last read.",
                "reread_replan",
            )
        return snap

    def mark_consumed(self, clip_id: str, rev: str) -> None:
        snap = self._snapshots.get(f"{clip_id}:{rev}")
        if snap is not None:
            snap.consumed = True

    def record_undo(
        self,
        clip_id: str,
        before_notes: dict[int, dict[str, Any]],
        after_notes: dict[int, dict[str, Any]],
    ) -> str:
        self._hist_seq += 1
        hid = f"h_{self._hist_seq}"
        added_ids = [nid for nid in after_notes if nid not in before_notes]
        added_notes = {nid: dict(after_notes[nid]) for nid in added_ids}
        deleted_notes = [dict(before_notes[nid]) for nid in before_notes if nid not in after_notes]
        mod_before: dict[int, dict[str, Any]] = {}
        mod_after: dict[int, dict[str, Any]] = {}
        for nid, after_n in after_notes.items():
            before_n = before_notes.get(nid)
            if before_n is None:
                continue
            b_diff = {}
            a_diff = {}
            for f in NOTE_FIELDS:
                if before_n[f] != after_n[f]:
                    b_diff[f] = before_n[f]
                    a_diff[f] = after_n[f]
            if b_diff:
                mod_before[nid] = b_diff
                mod_after[nid] = a_diff
        rec = UndoRecord(
            history_id=hid,
            clip_id=clip_id,
            added_ids=added_ids,
            added_notes=added_notes,
            deleted_notes=deleted_notes,
            modified_before=mod_before,
            modified_after=mod_after,
            created_at=time.monotonic(),
            size_bytes=len(json.dumps({"a": added_notes, "d": deleted_notes, "b": mod_before})),
        )
        self._undo[hid] = rec
        self._undo.move_to_end(hid)
        self._evict(self._undo)
        return hid

    def mark_undo_consumed(self, history_id: str) -> None:
        rec = self._undo.get(history_id)
        if rec is not None:
            rec.consumed = True

    def plan_selective_rollback(
        self,
        history_id: str,
        clip_id: str,
        current_notes: list[dict[str, Any]],
    ) -> tuple[list[int], list[dict[str, Any]], list[dict[str, Any]]]:
        """Compute (ids_to_delete, notes_to_restore, patches_to_apply) or raise conflict."""
        self._evict(self._undo)
        rec = self._undo.get(history_id)
        if rec is None or rec.clip_id != clip_id or rec.consumed:
            raise ConcurrencyError("MIDI_UNDO_EXPIRED", f"Undo record '{history_id}' not available.", "manual_review")
        curr = self._index_unique_notes(current_notes)

        for nid in rec.added_ids:
            if nid not in curr:
                raise ConcurrencyError("MIDI_UNDO_CONFLICT", f"Added note {nid} was later removed.", "manual_review")
            saved = rec.added_notes.get(nid)
            if saved is not None:
                for f in NOTE_FIELDS:
                    if curr[nid][f] != saved[f]:
                        raise ConcurrencyError(
                            "MIDI_UNDO_CONFLICT",
                            f"Added note {nid} field '{f}' was edited after '{history_id}'.",
                            "manual_review",
                        )
        for dn in rec.deleted_notes:
            if dn["note_id"] in curr:
                raise ConcurrencyError(
                    "MIDI_UNDO_CONFLICT",
                    f"Deleted note {dn['note_id']} already exists again.",
                    "manual_review",
                )
        for nid, after_fields in rec.modified_after.items():
            if nid not in curr:
                raise ConcurrencyError("MIDI_UNDO_CONFLICT", f"Modified note {nid} was later removed.", "manual_review")
            for f, expected_val in after_fields.items():
                if curr[nid][f] != expected_val:
                    raise ConcurrencyError(
                        "MIDI_UNDO_CONFLICT",
                        f"Field '{f}' on note {nid} was modified again after '{history_id}'.",
                        "manual_review",
                    )

        ids_to_delete = list(rec.added_ids)
        notes_to_restore = [dict(n) for n in rec.deleted_notes]
        patches_to_apply = [
            {"note_id": nid, **fields}
            for nid, fields in rec.modified_before.items()
        ]
        return ids_to_delete, notes_to_restore, patches_to_apply
