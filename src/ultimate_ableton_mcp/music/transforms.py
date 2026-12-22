"""P1 MIDI transformations (strum, invert, retrograde, ornament, quantize, transpose) and stdlib .mid SMF codec."""

from __future__ import annotations

import struct
from pathlib import Path
from typing import Any


def _copy_note(n: dict[str, Any], **updates: Any) -> dict[str, Any]:
    out = dict(n)
    out.update(updates)
    return out


def transpose_notes(notes: list[dict[str, Any]], semitones: int) -> list[dict[str, Any]]:
    return [
        _copy_note(n, pitch=max(0, min(127, int(n["pitch"]) + int(semitones))))
        for n in notes
    ]


def invert_notes(notes: list[dict[str, Any]], axis_pitch: int | None = None) -> list[dict[str, Any]]:
    if not notes:
        return []
    axis = int(round(sum(int(n["pitch"]) for n in notes) / len(notes))) if axis_pitch is None else int(axis_pitch)
    return [
        _copy_note(n, pitch=max(0, min(127, 2 * axis - int(n["pitch"]))))
        for n in notes
    ]


def retrograde_notes(notes: list[dict[str, Any]], total_beats: float | None = None) -> list[dict[str, Any]]:
    if not notes:
        return []
    span = float(total_beats) if total_beats is not None else max(float(n["start_time"]) + float(n.get("duration", 0.25)) for n in notes)
    out = [
        _copy_note(n, start_time=round(max(0.0, span - float(n["start_time"]) - float(n.get("duration", 0.25))), 6))
        for n in notes
    ]
    out.sort(key=lambda x: (float(x["start_time"]), int(x["pitch"])))
    return out


def strum_notes(notes: list[dict[str, Any]], spread_beats: float = 0.06, *, direction: str = "up") -> list[dict[str, Any]]:
    """Stagger simultaneous chord notes (same quantized onset) upward or downward."""
    if not notes:
        return []
    groups: dict[int, list[dict[str, Any]]] = {}
    for n in notes:
        bucket = int(round(float(n["start_time"]) * 32))
        groups.setdefault(bucket, []).append(n)
    out: list[dict[str, Any]] = []
    for _bucket, grp in sorted(groups.items()):
        ordered = sorted(grp, key=lambda x: int(x["pitch"]), reverse=(direction.lower() == "down"))
        step = spread_beats / max(1, len(ordered) - 1) if len(ordered) > 1 else 0.0
        for i, n in enumerate(ordered):
            out.append(_copy_note(n, start_time=round(float(n["start_time"]) + i * step, 6)))
    out.sort(key=lambda x: (float(x["start_time"]), int(x["pitch"])))
    return out


def ornament_notes(notes: list[dict[str, Any]], grace_offset: float = 0.125, *, grace_semitones: int = -1, velocity_ratio: float = 0.62) -> list[dict[str, Any]]:
    """Add soft grace notes before notes longer than 0.5 beats."""
    out: list[dict[str, Any]] = []
    for n in notes:
        st = float(n["start_time"])
        dur = float(n.get("duration", 0.25))
        if dur >= 0.5 and st >= grace_offset:
            gp = max(0, min(127, int(n["pitch"]) + grace_semitones))
            gv = max(1, min(127, int(round(float(n.get("velocity", 96)) * velocity_ratio))))
            out.append({
                "pitch": gp,
                "start_time": round(st - grace_offset, 6),
                "duration": round(grace_offset * 0.85, 6),
                "velocity": gv,
                "mute": False,
            })
        out.append(_copy_note(n))
    out.sort(key=lambda x: (float(x["start_time"]), int(x["pitch"])))
    return out


def quantize_notes(notes: list[dict[str, Any]], grid_beats: float = 0.25, *, strength: float = 1.0) -> list[dict[str, Any]]:
    s = max(0.0, min(1.0, float(strength)))
    g = max(1.0 / 64.0, float(grid_beats))
    out: list[dict[str, Any]] = []
    for n in notes:
        st = float(n["start_time"])
        snapped = round(st / g) * g
        out.append(_copy_note(n, start_time=round(st + (snapped - st) * s, 6)))
    return out


def velocity_curve(notes: list[dict[str, Any]], start_vel: float = 60.0, end_vel: float = 115.0) -> list[dict[str, Any]]:
    if not notes:
        return []
    ordered = sorted(notes, key=lambda x: (float(x["start_time"]), int(x["pitch"])))
    if len(ordered) == 1:
        return [_copy_note(ordered[0], velocity=int(round(end_vel)))]
    t0 = float(ordered[0]["start_time"])
    t1 = float(ordered[-1]["start_time"])
    span = max(1e-6, t1 - t0)
    return [
        _copy_note(
            n,
            velocity=max(1, min(127, int(round(start_vel + (end_vel - start_vel) * ((float(n["start_time"]) - t0) / span))))),
        )
        for n in ordered
    ]


def _encode_vlq(val: int) -> bytes:
    val = max(0, int(val))
    buf = [val & 0x7F]
    val >>= 7
    while val:
        buf.append((val & 0x7F) | 0x80)
        val >>= 7
    return bytes(reversed(buf))


def _decode_vlq(data: bytes, pos: int) -> tuple[int, int]:
    val = 0
    while True:
        if pos >= len(data):
            raise ValueError("Truncated VLQ in MIDI track")
        b = data[pos]
        pos += 1
        val = (val << 7) | (b & 0x7F)
        if not (b & 0x80):
            return val, pos


def write_midi_file(
    output_path: Path,
    notes: list[dict[str, Any]],
    *,
    bpm: float = 120.0,
    ticks_per_beat: int = 480,
    channel: int = 0,
) -> Path:
    """Write a clean Format-0 Standard MIDI File (.mid) with tempo meta event using stdlib only."""
    ch = max(0, min(15, int(channel)))
    mpqn = int(round(60_000_000 / max(20.0, min(999.0, float(bpm)))))
    events: list[tuple[int, int, bytes]] = [
        (0, 0, b"\xFF\x51\x03" + mpqn.to_bytes(3, "big")),
    ]
    for n in notes:
        if n.get("mute"):
            continue
        p = max(0, min(127, int(n["pitch"])))
        v = max(1, min(127, int(round(float(n.get("velocity", 100))))))
        st_tick = max(0, int(round(float(n["start_time"]) * ticks_per_beat)))
        dur_tick = max(1, int(round(float(n.get("duration", 0.25)) * ticks_per_beat)))
        events.append((st_tick, 2, bytes([0x90 | ch, p, v])))
        events.append((st_tick + dur_tick, 1, bytes([0x80 | ch, p, 0])))
    events.sort(key=lambda e: (e[0], e[1]))

    track_data = bytearray()
    last_tick = 0
    for tick, _ord, payload in events:
        track_data.extend(_encode_vlq(tick - last_tick))
        track_data.extend(payload)
        last_tick = tick
    track_data.extend(b"\x00\xFF\x2F\x00")

    header = b"MThd" + struct.pack(">IHHH", 6, 0, 1, ticks_per_beat)
    track = b"MTrk" + struct.pack(">I", len(track_data)) + bytes(track_data)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(header + track)
    return output_path


def read_midi_file(path: Path) -> dict[str, Any]:
    """Read a Format-0 or Format-1 Standard MIDI File (.mid) into note dicts and BPM."""
    raw = path.read_bytes()
    if len(raw) < 14 or raw[:4] != b"MThd":
        raise ValueError("Invalid MIDI header (missing MThd)")
    hdr_len, fmt, ntracks, division = struct.unpack(">IHHH", raw[4:14])
    pos = 8 + hdr_len
    if division & 0x8000:
        raise ValueError("SMPTE timecode MIDI files are not supported")
    tpb = max(1, division)
    bpm = 120.0
    notes: list[dict[str, Any]] = []

    for _ in range(ntracks):
        if pos + 8 > len(raw) or raw[pos : pos + 4] != b"MTrk":
            break
        tlen = struct.unpack(">I", raw[pos + 4 : pos + 8])[0]
        t_end = min(len(raw), pos + 8 + tlen)
        tpos = pos + 8
        tick = 0
        running = 0
        open_notes: dict[tuple[int, int], list[tuple[int, int]]] = {}
        while tpos < t_end:
            delta, tpos = _decode_vlq(raw, tpos)
            tick += delta
            if tpos >= t_end:
                break
            status = raw[tpos]
            if status & 0x80:
                tpos += 1
                if status < 0xF0:
                    running = status
            else:
                status = running
            if status == 0xFF:
                if tpos >= t_end:
                    break
                mtype = raw[tpos]
                tpos += 1
                mlen, tpos = _decode_vlq(raw, tpos)
                mdata = raw[tpos : tpos + mlen]
                tpos += mlen
                if mtype == 0x51 and len(mdata) == 3:
                    mpqn = int.from_bytes(mdata, "big")
                    if mpqn > 0:
                        bpm = round(60_000_000 / mpqn, 3)
            elif status in (0xF0, 0xF7):
                slen, tpos = _decode_vlq(raw, tpos)
                tpos += slen
            else:
                etype = status & 0xF0
                ch = status & 0x0F
                if etype in (0xC0, 0xD0):
                    tpos += 1
                else:
                    if tpos + 2 > t_end:
                        break
                    d1, d2 = raw[tpos], raw[tpos + 1]
                    tpos += 2
                    if etype == 0x90 and d2 > 0:
                        open_notes.setdefault((ch, d1), []).append((tick, d2))
                    elif etype == 0x80 or (etype == 0x90 and d2 == 0):
                        stack = open_notes.get((ch, d1))
                        if stack:
                            st_tick, vel = stack.pop(0)
                            notes.append({
                                "pitch": d1,
                                "start_time": round(st_tick / tpb, 6),
                                "duration": round(max(1, tick - st_tick) / tpb, 6),
                                "velocity": vel,
                                "mute": False,
                            })
        pos = t_end

    notes.sort(key=lambda x: (float(x["start_time"]), int(x["pitch"])))
    return {"format": fmt, "ticks_per_beat": tpb, "bpm": bpm, "note_count": len(notes), "notes": notes}
