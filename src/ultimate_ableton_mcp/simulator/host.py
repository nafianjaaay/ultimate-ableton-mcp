"""Headless in-memory Ableton Live 12 simulator for CI, TDD, and eval suites."""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any


@dataclass
class FakeParameter:
    name: str
    value: float = 0.5
    min: float = 0.0
    max: float = 1.0

    def str_for_value(self, v: float) -> str:
        return f"{v:.3f}"


@dataclass
class FakeMixer:
    volume: FakeParameter = field(default_factory=lambda: FakeParameter("Track Volume", 0.85, 0.0, 1.0))
    panning: FakeParameter = field(default_factory=lambda: FakeParameter("Track Panning", 0.0, -1.0, 1.0))
    sends: list[FakeParameter] = field(default_factory=lambda: [FakeParameter("Send A", 0.0), FakeParameter("Send B", 0.0)])


@dataclass
class FakeDevice:
    name: str
    class_name: str
    parameters: list[FakeParameter] = field(default_factory=list)
    chains: list[Any] = field(default_factory=list)
    _live_ptr: int = 0


@dataclass
class FakeEnvelope:
    steps: list[tuple[float, float, float]] = field(default_factory=list)

    def insert_step(self, time: float, duration: float, value: float) -> None:
        self.steps.append((time, duration, value))


@dataclass
class FakeClip:
    name: str = ""
    length: float = 4.0
    loop_start: float = 0.0
    loop_end: float = 4.0
    looping: bool = True
    start_marker: float = 0.0
    end_marker: float = 4.0
    is_midi_clip: bool = True
    notes: list[dict[str, Any]] = field(default_factory=list)
    _next_note_id: int = 1
    _live_ptr: int = 0
    _envelopes: dict[int, FakeEnvelope] = field(default_factory=dict)

    def get_all_notes_extended(self) -> list[dict[str, Any]]:
        return [dict(n) for n in self.notes]

    def get_notes_extended(self, from_pitch: int, pitch_span: int, from_time: float, time_span: float) -> list[dict[str, Any]]:
        return [
            dict(n)
            for n in self.notes
            if from_pitch <= n["pitch"] < from_pitch + pitch_span
            and from_time <= n["start_time"] < from_time + time_span
        ]

    def add_new_notes(self, new_notes: list[dict[str, Any]]) -> None:
        for raw in new_notes:
            n = dict(raw)
            if not n.get("note_id"):
                n["note_id"] = self._next_note_id
                self._next_note_id += 1
            else:
                self._next_note_id = max(self._next_note_id, int(n["note_id"]) + 1)
            self.notes.append(n)

    def remove_notes_extended(self, from_pitch: int, pitch_span: int, from_time: float, time_span: float) -> None:
        self.notes = [
            n
            for n in self.notes
            if not (
                from_pitch <= n["pitch"] < from_pitch + pitch_span
                and from_time <= n["start_time"] < from_time + time_span
            )
        ]

    def apply_note_modifications(self, updated: list[dict[str, Any]]) -> None:
        by_id = {int(n["note_id"]): dict(n) for n in updated}
        self.notes = [by_id.get(int(n["note_id"]), n) for n in self.notes]

    def automation_envelope(self, param: FakeParameter) -> FakeEnvelope | None:
        return self._envelopes.get(id(param))

    def create_automation_envelope(self, param: FakeParameter) -> FakeEnvelope:
        env = FakeEnvelope()
        self._envelopes[id(param)] = env
        return env


@dataclass
class FakeClipSlot:
    clip: FakeClip | None = None
    _host_alloc_id: Any = None

    @property
    def has_clip(self) -> bool:
        return self.clip is not None

    def create_clip(self, length: float) -> None:
        ptr = self._host_alloc_id() if self._host_alloc_id else 0
        self.clip = FakeClip(length=length, loop_end=length, end_marker=length, _live_ptr=ptr)


@dataclass
class FakeTrack:
    name: str
    has_midi_input: bool = True
    mute: bool = False
    solo: bool = False
    arm: bool = False
    output_meter_left: float = 0.0
    output_meter_right: float = 0.0
    mixer_device: FakeMixer = field(default_factory=FakeMixer)
    devices: list[FakeDevice] = field(default_factory=list)
    clip_slots: list[FakeClipSlot] = field(default_factory=list)
    arrangement_clips: list[FakeClip] = field(default_factory=list)
    _live_ptr: int = 0

    def duplicate_clip_to_arrangement(self, clip: FakeClip, dest_time: float) -> None:
        cloned = copy.deepcopy(clip)
        cloned.start_marker = dest_time
        self.arrangement_clips.append(cloned)


@dataclass
class FakeScene:
    name: str = ""


@dataclass
class FakeCuePoint:
    name: str
    time: float


class FakeApplication:
    def get_major_version(self) -> int:
        return 12

    def get_minor_version(self) -> int:
        return 3


class FakeSong:
    def __init__(self) -> None:
        self._ptr_seq = 100
        self.tempo = 120.0
        self.signature_numerator = 4
        self.signature_denominator = 4
        self.is_playing = False
        self.record_mode = False
        self.session_record = False
        self.current_song_time = 0.0
        self.root_note = 0
        self.scale_name = "Minor"
        self.groove_amount = 0.0
        self.metronome = False
        self.loop = False
        self.loop_start = 0.0
        self.loop_length = 8.0
        self.back_to_arranger = False
        self.tracks: list[FakeTrack] = []
        self.return_tracks: list[FakeTrack] = []
        self.scenes: list[FakeScene] = [FakeScene(f"Scene {i+1}") for i in range(4)]
        self.cue_points: list[FakeCuePoint] = []
        self.master_track = FakeTrack(name="Master", has_midi_input=False, _live_ptr=1)
        self._data: dict[str, Any] = {}
        self._undo_stack: list[tuple[float, list[FakeTrack]]] = []
        self._redo_stack: list[tuple[float, list[FakeTrack]]] = []
        self._in_undo_group = False

        self.create_midi_track(-1)
        self.tracks[0].name = "Drums"
        self.tracks[0].devices.append(
            FakeDevice(
                name="Drum Rack",
                class_name="DrumGroupDevice",
                parameters=[FakeParameter("Device On", 1.0), FakeParameter("Macro 1", 0.5)],
                _live_ptr=self._alloc_id(),
            )
        )
        self.create_midi_track(-1)
        self.tracks[1].name = "Bass"
        self.tracks[1].devices.append(
            FakeDevice(
                name="Operator",
                class_name="Operator",
                parameters=[FakeParameter("Device On", 1.0), FakeParameter("Filter Freq", 0.45, 0.0, 1.0)],
                _live_ptr=self._alloc_id(),
            )
        )

    def _alloc_id(self) -> int:
        self._ptr_seq += 1
        return self._ptr_seq

    def begin_undo_step(self) -> None:
        if not self._in_undo_group:
            self._undo_stack.append((self.tempo, copy.deepcopy(self.tracks)))
            self._redo_stack.clear()
            self._in_undo_group = True

    def end_undo_step(self) -> None:
        self._in_undo_group = False

    @property
    def can_undo(self) -> bool:
        return bool(self._undo_stack)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo_stack)

    def undo(self) -> None:
        if not self._undo_stack:
            return
        self._redo_stack.append((self.tempo, copy.deepcopy(self.tracks)))
        self.tempo, self.tracks = self._undo_stack.pop()

    def redo(self) -> None:
        if not self._redo_stack:
            return
        self._undo_stack.append((self.tempo, copy.deepcopy(self.tracks)))
        self.tempo, self.tracks = self._redo_stack.pop()

    def start_playing(self) -> None:
        self.is_playing = True

    def stop_playing(self) -> None:
        self.is_playing = False

    def continue_playing(self) -> None:
        self.is_playing = True

    def capture_midi(self) -> None:
        return None

    def set_or_delete_cue(self) -> None:
        for i, cp in enumerate(self.cue_points):
            if abs(cp.time - self.current_song_time) < 1e-4:
                self.cue_points.pop(i)
                return
        self.cue_points.append(FakeCuePoint(name="", time=self.current_song_time))

    def create_midi_track(self, index: int = -1) -> None:
        t = FakeTrack(
            name=f"MIDI {len(self.tracks)+1}",
            has_midi_input=True,
            clip_slots=[FakeClipSlot(_host_alloc_id=self._alloc_id) for _ in self.scenes],
            _live_ptr=self._alloc_id(),
        )
        if index < 0 or index >= len(self.tracks):
            self.tracks.append(t)
        else:
            self.tracks.insert(index, t)

    def create_audio_track(self, index: int = -1) -> None:
        t = FakeTrack(
            name=f"Audio {len(self.tracks)+1}",
            has_midi_input=False,
            clip_slots=[FakeClipSlot(_host_alloc_id=self._alloc_id) for _ in self.scenes],
            _live_ptr=self._alloc_id(),
        )
        if index < 0 or index >= len(self.tracks):
            self.tracks.append(t)
        else:
            self.tracks.insert(index, t)

    def delete_track(self, index: int) -> None:
        self.tracks.pop(index)

    def create_return_track(self) -> None:
        self.return_tracks.append(FakeTrack(name=f"Return {len(self.return_tracks)+1}", has_midi_input=False, _live_ptr=self._alloc_id()))

    def delete_return_track(self, index: int) -> None:
        self.return_tracks.pop(index)

    def get_data(self, key: str, default: Any = None) -> Any:
        return self._data.get(key, default)

    def set_data(self, key: str, value: Any) -> None:
        self._data[key] = value
