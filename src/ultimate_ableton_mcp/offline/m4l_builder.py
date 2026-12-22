"""Generate clean Max for Live (.maxpat JSON) telemetry bridge patchers."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def build_m4l_telemetry_patch(
    *,
    osc_host: str = "127.0.0.1",
    osc_port: int = 11005,
    title: str = "UA Live Telemetry Tap",
) -> dict[str, Any]:
    """Build a minimal valid Max for Live patcher JSON forwarding Live peak meter & tempo over UDP."""
    boxes = [
        {
            "box": {
                "id": "obj-title",
                "maxclass": "comment",
                "text": title,
                "patching_rect": [20.0, 16.0, 260.0, 24.0],
            }
        },
        {
            "box": {
                "id": "obj-init",
                "maxclass": "newobj",
                "text": "live.thisdevice",
                "numinlets": 1,
                "numoutlets": 3,
                "patching_rect": [20.0, 56.0, 100.0, 22.0],
            }
        },
        {
            "box": {
                "id": "obj-metro",
                "maxclass": "newobj",
                "text": "metro 100",
                "numinlets": 2,
                "numoutlets": 1,
                "patching_rect": [20.0, 96.0, 72.0, 22.0],
            }
        },
        {
            "box": {
                "id": "obj-path",
                "maxclass": "message",
                "text": "path live_set master_track",
                "numinlets": 2,
                "numoutlets": 1,
                "patching_rect": [120.0, 96.0, 180.0, 22.0],
            }
        },
        {
            "box": {
                "id": "obj-obs",
                "maxclass": "newobj",
                "text": "live.observer output_meter_left",
                "numinlets": 2,
                "numoutlets": 2,
                "patching_rect": [120.0, 136.0, 190.0, 22.0],
            }
        },
        {
            "box": {
                "id": "obj-prep",
                "maxclass": "newobj",
                "text": "prepend /ua/meter/left",
                "numinlets": 1,
                "numoutlets": 1,
                "patching_rect": [120.0, 176.0, 150.0, 22.0],
            }
        },
        {
            "box": {
                "id": "obj-udp",
                "maxclass": "newobj",
                "text": f"udpsend {osc_host} {int(osc_port)}",
                "numinlets": 1,
                "numoutlets": 0,
                "patching_rect": [120.0, 216.0, 160.0, 22.0],
            }
        },
    ]
    lines = [
        {"patchline": {"source": ["obj-init", 0], "destination": ["obj-metro", 0]}},
        {"patchline": {"source": ["obj-metro", 0], "destination": ["obj-path", 0]}},
        {"patchline": {"source": ["obj-path", 0], "destination": ["obj-obs", 1]}},
        {"patchline": {"source": ["obj-obs", 0], "destination": ["obj-prep", 0]}},
        {"patchline": {"source": ["obj-prep", 0], "destination": ["obj-udp", 0]}},
    ]
    return {
        "patcher": {
            "fileversion": 1,
            "appversion": {"major": 8, "minor": 6, "revision": 0, "architecture": "x64"},
            "rect": [100.0, 100.0, 460.0, 300.0],
            "bglocked": 0,
            "openinpresentation": 0,
            "boxes": boxes,
            "lines": lines,
        }
    }


def write_m4l_telemetry_patch(output_path: Path, *, osc_host: str = "127.0.0.1", osc_port: int = 11005) -> Path:
    patch = build_m4l_telemetry_patch(osc_host=osc_host, osc_port=osc_port)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(patch, indent=2), encoding="utf-8")
    return output_path
