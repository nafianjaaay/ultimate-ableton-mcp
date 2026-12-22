"""CLI entry point: serve | install | doctor | analyze | als | vst3-scan | preset-inspect | chains."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from ultimate_ableton_mcp.bridge import (
    install_remote_script,
    run_doctor,
    verify_live_or_simulator,
)
from ultimate_ableton_mcp.config import get_settings
from ultimate_ableton_mcp.ears import (
    analyze_audio,
    build_bar_timeline,
    compare_to_reference,
    estimate_key_and_bpm,
    load_audio_file,
    psychoacoustic_profile,
    simulate_translation,
)
from ultimate_ableton_mcp.ecosystem import create_studio_server, search_producer_kb
from ultimate_ableton_mcp.music import get_genre_blueprint, list_device_chains
from ultimate_ableton_mcp.offline import (
    build_plugin_rack_from_map,
    diff_als,
    inspect_extra_preset,
    inspect_preset_file,
    lint_als,
    list_shipped_plugin_maps,
    patch_als_safe,
    scan_installed_vst3s,
    search_local_samples,
    summarize_als,
    write_m4l_telemetry_patch,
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
    sub.add_parser("plugin-maps", help="List bundled MIT VST3 and MIDI CC plugin maps")

    exp_p = sub.add_parser("expose-rack", help="Build .adg rack from a bundled VST3 parameter map")
    exp_p.add_argument("plugin")
    exp_p.add_argument("output", type=Path)
    exp_p.add_argument("--query", default="")

    smp_p = sub.add_parser("samples", help="Search local audio sample directories")
    smp_p.add_argument("--query", default="")

    ref_p = sub.add_parser("reference", help="Compare mix audio against a reference track")
    ref_p.add_argument("mix", type=Path)
    ref_p.add_argument("reference", type=Path)

    kb_p = sub.add_parser("kb", help="Search local producer knowledge base")
    kb_p.add_argument("query", nargs="?", default="")

    gen_p = sub.add_parser("genre", help="Show arrangement blueprint for a genre")
    gen_p.add_argument("name")

    m4l_p = sub.add_parser("m4l-tap", help="Write a Max for Live telemetry bridge .maxpat")
    m4l_p.add_argument("output", type=Path)

    px_p = sub.add_parser("preset-extra", help="Inspect .adv/.alc/.fxp/.fxb/.nksf/.h2p preset metadata")
    px_p.add_argument("path", type=Path)

    pa_p = sub.add_parser("als-patch", help="Patch an .als Set safely to a new output file")
    pa_p.add_argument("source", type=Path)
    pa_p.add_argument("output", type=Path)
    pa_p.add_argument("--tempo", type=float, default=None)

    kd_p = sub.add_parser("key-bpm", help="Estimate musical key and BPM from an audio file")
    kd_p.add_argument("path", type=Path)

    vl_p = sub.add_parser("verify-live", help="Run contract checks against live Ableton or --simulator")
    vl_p.add_argument("--simulator", action="store_true")
    vl_p.add_argument("--allow-edits", action="store_true")

    ui_p = sub.add_parser("serve-ui", help="Start loopback-only Dark Obsidian Studio dashboard")
    ui_p.add_argument("--host", default="127.0.0.1")
    ui_p.add_argument("--port", type=int, default=8765)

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
    elif cmd == "plugin-maps":
        print(json.dumps(list_shipped_plugin_maps(), indent=2))
    elif cmd == "expose-rack":
        print(json.dumps(build_plugin_rack_from_map(args.plugin, args.output, param_query=args.query), indent=2))
    elif cmd == "samples":
        items = search_local_samples(query=args.query)
        print(json.dumps({"count": len(items), "samples": items}, indent=2))
    elif cmd == "reference":
        m_arr, m_sr = load_audio_file(args.mix)
        r_arr, r_sr = load_audio_file(args.reference)
        print(json.dumps(compare_to_reference(m_arr, m_sr, r_arr, r_sr), indent=2))
    elif cmd == "kb":
        print(json.dumps(search_producer_kb(args.query), indent=2))
    elif cmd == "genre":
        print(json.dumps(get_genre_blueprint(args.name), indent=2))
    elif cmd == "m4l-tap":
        print(json.dumps({"written": str(write_m4l_telemetry_patch(args.output))}, indent=2))
    elif cmd == "preset-extra":
        print(json.dumps(inspect_extra_preset(args.path), indent=2))
    elif cmd == "als-patch":
        print(json.dumps(patch_als_safe(args.source, args.output, tempo=args.tempo), indent=2))
    elif cmd == "key-bpm":
        arr, sr = load_audio_file(args.path)
        print(json.dumps(estimate_key_and_bpm(arr, sr), indent=2))
    elif cmd == "verify-live":
        print(json.dumps(verify_live_or_simulator(use_simulator=args.simulator, safe_readonly=not args.allow_edits), indent=2))
    elif cmd == "serve-ui":
        ui_srv = create_studio_server(host=args.host, port=args.port)
        print(f"Studio UI listening on http://{args.host}:{args.port}", flush=True)
        try:
            ui_srv.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            ui_srv.server_close()


if __name__ == "__main__":
    main()
