"""CLI entry point: serve | install | doctor | analyze | als | vst3-scan | preset-inspect | chains."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from ultimate_ableton_mcp.bridge import install_remote_script, run_doctor
from ultimate_ableton_mcp.config import get_settings
from ultimate_ableton_mcp.ears import (
    analyze_audio,
    build_bar_timeline,
    load_audio_file,
    psychoacoustic_profile,
    simulate_translation,
)
from ultimate_ableton_mcp.music import list_device_chains
from ultimate_ableton_mcp.offline import (
    diff_als,
    inspect_preset_file,
    lint_als,
    scan_installed_vst3s,
    summarize_als,
)
from ultimate_ableton_mcp.server import create_server


def main() -> None:
    parser = argparse.ArgumentParser(prog="ultimate-ableton-mcp")
    sub = parser.add_subparsers(dest="command")

    serve_p = sub.add_parser("serve", help="Run the MCP server")
    serve_p.add_argument("--transport", choices=("stdio", "sse", "streamable-http"), default="stdio")
    serve_p.add_argument("--profile", choices=("default", "full"), default=None)

    inst_p = sub.add_parser("install", help="Install the UltimateAbletonMCP Remote Script into Ableton Live")
    inst_p.add_argument("--target", type=Path, default=None)
    inst_p.add_argument("--dry-run", action="store_true")

    doc_p = sub.add_parser("doctor", help="Check Windows build, GPU VRAM, Remote Script hash, and bridge port")
    doc_p.add_argument("--json", action="store_true", dest="as_json")

    an_p = sub.add_parser("analyze", help="Analyze a local WAV/FLAC/OGG file with Layers 1-2 AI Ears")
    an_p.add_argument("path", type=Path)
    an_p.add_argument("--bpm", type=float, default=120.0)

    als_p = sub.add_parser("als", help="Inspect, diff, or lint saved Ableton .als files offline")
    als_p.add_argument("path", type=Path)
    als_p.add_argument("--action", choices=("summary", "lint", "diff"), default="summary")
    als_p.add_argument("--compare", type=Path, default=None)

    vst_p = sub.add_parser("vst3-scan", help="Scan installed VST3 plugins and class IDs")
    vst_p.add_argument("--query", default="")

    preset_p = sub.add_parser("preset-inspect", help="Inspect .vstpreset, .vital, or .ffp metadata")
    preset_p.add_argument("path", type=Path)

    sub.add_parser("chains", help="List built-in native Live 12 device chains")

    args = parser.parse_args()
    cmd = args.command or "serve"

    if cmd == "serve":
        cfg = get_settings()
        if args.profile:
            cfg.profile = args.profile
        srv = create_server(cfg)
        srv.run(transport=args.transport)
    elif cmd == "install":
        print(json.dumps(install_remote_script(args.target, dry_run=args.dry_run), indent=2))
    elif cmd == "doctor":
        print(json.dumps(run_doctor(), indent=2))
    elif cmd == "analyze":
        audio, sr = load_audio_file(args.path)
        out = {
            "dsp": analyze_audio(audio, sr),
            "psychoacoustics": psychoacoustic_profile(audio, sr),
            "timeline": build_bar_timeline(audio, sr, bpm=args.bpm),
            "translation": simulate_translation(audio, sr),
        }
        print(json.dumps(out, indent=2))
    elif cmd == "als":
        if args.action == "diff":
            if not args.compare:
                parser.error("--compare is required for --action diff")
            print(json.dumps(diff_als(args.path, args.compare), indent=2))
        elif args.action == "lint":
            print(json.dumps(lint_als(args.path), indent=2))
        else:
            print(json.dumps(summarize_als(args.path), indent=2))
    elif cmd == "vst3-scan":
        items = scan_installed_vst3s(query=args.query)
        print(json.dumps({"count": len(items), "plugins": items}, indent=2))
    elif cmd == "preset-inspect":
        print(json.dumps(inspect_preset_file(args.path), indent=2))
    elif cmd == "chains":
        print(json.dumps(list_device_chains(), indent=2))


if __name__ == "__main__":
    main()
