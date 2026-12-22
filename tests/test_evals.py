"""End-to-end producer evaluation scenarios testing bridge + 5-layer AI Ears together."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest

RS_PARENT = str(Path(__file__).resolve().parents[1] / "remote_script")
if RS_PARENT not in sys.path:
    sys.path.insert(0, RS_PARENT)

from UltimateAbletonMCP.handlers import LiveCommandDispatcher  # noqa: E402
from UltimateAbletonMCP.server import UltimateAbletonServer  # noqa: E402

from ultimate_ableton_mcp.bridge import AbletonBridgeClient  # noqa: E402
from ultimate_ableton_mcp.config import Settings  # noqa: E402
from ultimate_ableton_mcp.ears import critique_mix, hear_diff  # noqa: E402
from ultimate_ableton_mcp.music import (  # noqa: E402
    decode_clip_notation,
    encode_clip_notation,
    generate_drum_pattern,
)
from ultimate_ableton_mcp.simulator import FakeApplication, FakeSong  # noqa: E402

SR = 48000


def _sine(freq: float, amp: float, seconds: float = 2.0) -> np.ndarray:
    t = np.arange(int(SR * seconds)) / SR
    return amp * np.sin(2.0 * np.pi * freq * t)


@pytest.fixture()
def eval_env():
    song = FakeSong()
    srv = UltimateAbletonServer(LiveCommandDispatcher(song, application=FakeApplication()), host="127.0.0.1", port=0)
    port = srv.start()
    client = AbletonBridgeClient(Settings(host="127.0.0.1", port=port))
    client.connect()
    try:
        yield client
    finally:
        client.close()
        srv.stop()


def test_eval_full_closed_loop_mix_and_arrange(eval_env):
    client = eval_env
    # 1. Brief & session overview
    client.call("memory", {"action": "set_brief", "brief": {"genre": "house", "target_lufs": -14.0, "protected_tracks": ["Drums"]}})
    ov = client.call("get_session_overview")
    client.call("set_song_properties", {"tempo": 124.0, "root_note": 9, "scale_name": "Minor"})

    # 2. Generate drums in bar|beat notation and write with optimistic concurrency guard
    drums_id = ov["tracks"][0]["track_id"]
    clip = client.call("create_clip", {"track_id": drums_id, "scene_index": 0, "length": 4.0, "name": "House Beat"})
    drum_notes = generate_drum_pattern("house", bars=1)
    notation = encode_clip_notation(drum_notes)
    parsed = decode_clip_notation(notation)
    written = client.call("replace_clip_notes", {"clip_id": clip["clip_id"], "expected_rev": clip["rev"], "notes": parsed})
    assert written["note_count"] == len(drum_notes)

    # 3. Duplicate to Arrangement and add locator
    client.call("duplicate_clip_to_arrangement", {"clip_id": clip["clip_id"], "destination_time": 0.0})
    client.call("set_cue_point", {"time": 0.0, "name": "Intro"})

    # 4. Run closed-loop MixAgent critique on muddy overlapping stems
    kick = _sine(315.0, 0.45)
    bass = _sine(330.0, 0.40)
    master_before = np.clip((kick + bass) * 0.7, -1.0, 1.0)
    brief = client.call("memory", {"action": "get_brief"})["brief"]
    crit = critique_mix(
        master_before,
        SR,
        stems={"Drums": (kick, SR), "Bass": (bass, SR)},
        target_lufs=brief["target_lufs"],
        protected_tracks=brief["protected_tracks"],
    )
    assert any(p["scope"] == "track:Bass" for p in crit["proposals"])
    assert all(p["scope"] != "track:Drums" for p in crit["proposals"])

    # 5. Simulate fixing mud & lowering peak; confirm hear_diff detects improvement
    master_after = (_sine(315.0, 0.14) + _sine(950.0, 0.18)) * 0.7
    diff = hear_diff(master_before, master_after, SR, loudness_match=True)
    assert diff["verdict"] == "improved"
