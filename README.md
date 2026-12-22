# Ultimate Ableton MCP

[![CI](https://github.com/nafianjaaay/ultimate-ableton-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/nafianjaaay/ultimate-ableton-mcp/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/nafianjaaay/ultimate-ableton-mcp)](https://github.com/nafianjaaay/ultimate-ableton-mcp/releases/latest)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

An Ableton MCP server (Model Context Protocol server for Ableton Live 12 Suite) built for Windows first, pairing guarded MIDI and project control with a 5-layer audio perception pipeline so an assistant can measure what it creates before making the next edit.

This project is independent open-source software and is not affiliated with or endorsed by Ableton AG.

Latest release downloads (wheel, Remote Script zip, Windows `wasapi-tap` binary, and SHA-256 checksums): [releases/latest](https://github.com/nafianjaaay/ultimate-ableton-mcp/releases/latest).

![Animated Dark Obsidian Liquid Glass dashboard from Ultimate Ableton MCP showing real 4-bar 124 BPM waveform, spectrogram, LUFS gauge, goniometer, MIDI, EQ Eight curve, and Mix Critic loop](docs/media/hero-demo.gif)

*Rendered from real `ultimate_ableton_mcp.ears` measurements on a 4-bar synthetic phrase (124 BPM: stereo pad intro in bars 1-2, kick, syncopated bass, and offbeat hi-hat entering in bars 3-4). Measured output: `-16.24 LUFS`, `-1.22 dBTP`, `16.66 dB` crest factor, `+10.30 dB` RMS jump from bar 2 to bar 3, and a `Pad` vs `Bass` low-mid masking clash detected in `250-500 Hz` (`354 Hz`). Regenerate with `scripts/render_liquid_glass_media.py`.*

## Why this exists

Most `ableton-mcp` servers send MIDI notes and parameter updates without checking what actually came out of the speakers. This project separates deterministic DSP measurements from neural inference and creative taste, then labels every output field with `[MEASURED]`, `[MODEL]`, `[HEURISTIC]`, or `[TASTE]`.

It also pulls together reliability patterns that matter during real sessions: revision-guarded MIDI writes, live object IDs instead of fragile track indices, offline `.als` auditing, VST3 `.adg` rack generation for large plugins such as Serum 2, and a native Rust Windows WASAPI per-process loopback capture helper (`wasapi-tap.exe`).

## Install

Requirements: Ableton Live 12 Suite (Live 11+ works for core Remote Script control), Python 3.11+, and [uv](https://docs.astral.sh/uv/). Per-process WASAPI capture requires Windows 10 build 20438 or newer (Windows 11 works out of the box).

1. Clone and install dependencies:

```powershell
git clone https://github.com/nafianjaaay/ultimate-ableton-mcp.git
cd ultimate-ableton-mcp
uv sync --python 3.12 --extra dev
```

2. Install the Remote Script into Ableton Live (automatically checks `Library.cfg` and backs up any existing copy). On Windows you can also run `.\install.ps1` for one-click setup:

```powershell
uv run ultimate-ableton-mcp install
```

3. Restart Ableton Live 12. Open **Settings > Link, Tempo & MIDI**, select **UltimateAbletonMCP** in an empty Control Surface slot, and set Input and Output to **None**.

4. Optional: build the Windows audio capture helper (`cargo` required):

```powershell
cd sidecar/wasapi-tap
cargo build --release
```

5. Check the setup:

```powershell
uv run ultimate-ableton-mcp doctor --json
```

### Connect an MCP client

Claude Desktop, Cursor, or any stdio MCP client:

```json
{
  "mcpServers": {
    "UltimateAbletonMCP": {
      "command": "uv",
      "args": [
        "--directory",
        "/path/to/ultimate-ableton-mcp",
        "run",
        "ultimate-ableton-mcp",
        "serve",
        "--profile",
        "full"
      ]
    }
  }
}
```

Use `--profile default` to advertise a smaller core tool list, or `--profile full` to expose every tool including `lom_get`, `generate_vst3_rack`, `export_makam_tuning`, and `get_taste_ledger`.

## What it includes

| Area | Capabilities |
|---|---|
| Bridge and safety | Loopback-only TCP NDJSON (`127.0.0.1:9880`), optional Bearer token, main-thread `schedule_message` queue, read-only `lom_get` (no arbitrary `exec()`). |
| Concurrency and undo | `expected_rev` and `expected_project_rev` conflict checks, delta reads (`since_rev`), idempotent `operation_id` receipts, selective MIDI rollback, and explicit `undo_excluded` reporting. |
| Audio perception | ITU-R BS.1770-4 LUFS, 4x oversampled true peak, sub-150 Hz phase correlation, Bark/ERB stem masking fixes, bar-aligned energy timeline, symbolic-vs-acoustic sanity checks, phone/club-mono/car/quiet translation simulations, loudness-matched `hear_diff`, and inline spectrogram PNG output. |
| Mix critic loop | MixAgent-inspired ranked repair proposals that honor `protected_tracks` stored in the Producer Brief and flag regressions for immediate revert. |
| Windows and ASIO capture | Native Rust `wasapi-tap.exe` targeting `Ableton Live 12 Suite.exe` PID trees (non-ASIO) plus automatic ASIO-proof and cross-platform `live_resampling_pass` via a temporary muted `Resampling` track. See [docs/MACOS_AND_ASIO.md](docs/MACOS_AND_ASIO.md). |
| Music and offline tools | Lossless `bar|beat` MIDI notation, 7 drum styles, Euclidean rhythms, voice-led chords, basslines, humanize, Turkish makam `.ascl` export, offline `.als` inspect/diff/lint, and VST3 `.adg` rack generation. |
| Memory and graph | Read-only Cypher-like `MATCH` queries over Live Set topology, project memory inside `.als` via `Song.set_data`, and a local A/B audition taste ledger. |
| Arrangement and mixing (v0.2) | Browser search/load, device reorder/enable/delete/open window, display-unit parameter setting (`"800 Hz"`, `"-6 dB"`, `"High Pass 48dB"`), 8 native Live 12 chains (`vocal`, `drum_bus`, `bass`, `pad`, `lead`, `master`, `master_club`, `sidechain_duck`), Rack chains, Drum Rack pads, macros, track routing, sidechain source, scene control, section arrangement builder, and snare-roll/sweep transitions. |
| VST3 and presets (v0.2) | Non-executing VST3 scanner (both `moduleinfo.json` layouts, trailing-comma tolerant, multi-class bundles), bundled MIT Serum 2 (541 params) and Serum 2 FX maps, Steinberg `.vstpreset` reader/writer, `.vital` JSON editor, and read-only `.ffp` header inspector. |
| P0-P2 completeness (v0.3-v0.4) | 44 VST3 maps + 100 MIDI CC maps (verified non-empty), `expose_plugin_rack`, audio clip warp/markers/gain/pitch, duplicate track/scene/clip, colors, follow actions, native undo/redo/tap tempo, scene tempo/signature, quantization, device snapshot + morph, Return CRUD + send dB, sub-routing channels, groove pool, song scale, cue points CRUD, Simpler slicing, macro variations, allowlisted `lom_set`/`lom_call`, stdlib `.mid` codec, MIDI transforms, 8 genre blueprints, reference-track EQ/LUFS matcher, key/BPM detector, `.adv`/`.alc`/`.fxp`/`.fxb`/`.nksf`/`.h2p` inspectors, safe `.als` patcher, M4L `.maxpat` generator, hardware profiles, multi-agent roles, local BM25 KB, loopback live Studio UI (`serve-ui`), and `verify-live` contract harness. |
| Research, sample intelligence & musical QA (v0.6) | Mandatory research-first `GenreBible` gate (`create_research_brief`, `check_research_readiness`), incremental SQLite MIR sample pack indexer (`index_pack`, `search_sample_index`, `select_coherent_kit`) with Krumhansl-Schmuckler key/Camelot, BPM, kit-family coherence, and filename-vs-measured `key_mismatch` detection; start-to-end deep sample analyzer (`inspect_sample`, `compare_two_samples`) covering loudness/4x TP/sub-phase, leading/trailing silence, click risks, true attack/decay, onsets/swing, `f0` pitch drop/cents, full-duration spectrum, and 8-segment evolution timeline; Xfer Serum 2 `.SerumPreset` deep synthesis analyzer (`analyze_serum2_patch`, `diff_serum2_patches`, `search_serum2_library`), audio-to-recipe extractor (`serum2_recipe_from_audio`), validated patch creator (`create_serum2_patch`), and dual-state Live 12 `.adg` rack converter (`[serum2]` extra via MIT `serum2-preset-loader`); symbolic harmony guard (`check_midi_harmony_tool`); perceptual musical QA (`audit_musical_quality`, optional `[audio-qa]` extra for Meta `audiobox-aesthetics` and `beat-this`); `hear_diff` roughness/smearing regression guards; and Live 12.3.2 Remote Script fixes (`delete_clip`, EQ Eight enum readback assertion, warp/Complex silent-clip warnings). |
| Opt-in Windows UI bridge (v0.2) | Foreground-verified hotkey bridge disabled by default (`ULTIMATE_ABLETON_ENABLE_UI_BRIDGE=1`) for Live actions blocked from Python (`group_tracks`, `ungroup_tracks`, `save_set`, `export_audio_dialog`, `toggle_browser`, `toggle_view`). |

## Quick comparison

| Capability | Manual workflow | Basic socket Remote Script | Ultimate Ableton MCP |
|---|---|---|---|
| Control Live 12 over MCP | No | Yes | Yes |
| Guarded MIDI concurrency and selective undo | Manual `Ctrl+Z` | Rare | Yes (`expected_rev`, `operation_id`, `rollback_by_history_id`) |
| Bar-aligned audio analysis and masking fixes | Separate meters/plugins | Rare | Yes (Layers 1 and 2 built in) |
| Windows per-process loopback helper | Virtual cable routing | Usually macOS-only | Yes (`wasapi-tap.exe`) |
| Offline `.als` diff/lint and VST3 `.adg` racks | Open Live manually | No | Yes |
| Default arbitrary `exec()` exposure | N/A | Common | Disabled (read-only `lom_get` only) |

## Technical notes and Ableton Live quirks

- Live's volume slider maps `0.85` to `0.0 dB` (and `1.0` to `+6.0 dB`). Use `volume_db` arguments rather than guessing normalized floats.
- Live's Python API does not record track name, solo, or arm changes in native Undo history. Tools modifying those fields return an `undo_excluded` array.
- Exclusive Windows ASIO drivers bypass the Windows WASAPI audio engine. `capture_audio(backend="auto")` detects silence from `wasapi-tap.exe` and automatically falls back to `live_resampling_pass` (records Live's internal `Resampling` bus via a temporary muted track). See [docs/MACOS_AND_ASIO.md](docs/MACOS_AND_ASIO.md).
- Large VST3 plugins such as Serum 2 and FabFilter Pro-Q 4 expose only `Device On` in Live's Configure list by default. `generate_vst3_rack` and `expose_plugin_rack` write Live 12 `<GroupDevicePreset>` `.adg` racks with `<PluginParameterSettings>` entries so Live exposes up to 128 VST3 parameters on load (verified live on Live 12.3.2 with 129/129 exposed parameters on both `Serum 2` and `Pro-Q 4`).
- Optional neural extras (`ml-gpu`, `ml-basic-pitch`, `ml-demucs`, `ml-muq`, `psychoacoustics`, `audio-qa`) run sequentially in an isolated subprocess (`ml_worker/worker.py`) and clear CUDA cache after each task so they fit inside a 4 GB VRAM GPU budget (such as an RTX 3050 Laptop GPU). Optional `[serum2]` installs MIT `serum2-preset-loader` for `.SerumPreset` → Live 12 VST3 `<ProcessorState>`/`<ControllerState>` rack embedding.

## Privacy and security

No telemetry is collected, and no audio leaves your machine by default. Cloud audio calls fail closed unless `ULTIMATE_ABLETON_ALLOW_CLOUD_AUDIO=1` is set and per-clip `user_consent=True` is supplied (capped at 15 seconds). See [PRIVACY.md](PRIVACY.md) and [SECURITY.md](SECURITY.md).

## CLI commands

```powershell
uv run ultimate-ableton-mcp serve --profile full
uv run ultimate-ableton-mcp install --dry-run
uv run ultimate-ableton-mcp doctor --json
uv run ultimate-ableton-mcp analyze path\to\mix.wav --bpm 124
uv run ultimate-ableton-mcp als path\to\project.als --action lint
uv run ultimate-ableton-mcp als v1.als --action diff --compare v2.als
uv run ultimate-ableton-mcp vst3-scan --query serum
uv run ultimate-ableton-mcp preset-inspect path\to\patch.vstpreset
uv run ultimate-ableton-mcp chains
uv run ultimate-ableton-mcp plugin-maps
uv run ultimate-ableton-mcp expose-rack "Pro-Q 4" out.adg --query "Band 1"
uv run ultimate-ableton-mcp samples --query kick
uv run ultimate-ableton-mcp reference mix.wav ref.wav
uv run ultimate-ableton-mcp key-bpm mix.wav
uv run ultimate-ableton-mcp genre house
uv run ultimate-ableton-mcp kb "sidechain duck"
uv run ultimate-ableton-mcp m4l-tap tap.maxpat
uv run ultimate-ableton-mcp als-patch in.als out.als --tempo 128
uv run ultimate-ableton-mcp verify-live --simulator
uv run ultimate-ableton-mcp serve-ui
```

## Development

```powershell
uv run pytest -v
uv run ruff check src tests remote_script
uv run mypy src/ultimate_ableton_mcp
python3.11 -m compileall -q remote_script/UltimateAbletonMCP
```

Repository layout:

```text
remote_script/UltimateAbletonMCP/   Python 3.11 ControlSurface (stdlib only)
sidecar/wasapi-tap/                 Rust Windows per-process WASAPI loopback binary
src/ultimate_ableton_mcp/           MCP server, bridge, ears, music, offline, graph, memory, simulator
tests/                              Unit tests and headless end-to-end evaluation scenarios
docs/                               Design contract and generated demo media
```

## Third-party attribution

Bundled MIT-licensed plugin parameter maps and MIDI CC maps under `src/ultimate_ableton_mcp/plugin_maps/` originate from:

- [valentijnh/livebridge-ableton-mcp](https://github.com/valentijnh/livebridge-ableton-mcp) (`LIVEBRIDGE_LICENSE.txt`)
- [Vilenchik/ableton-mcp-darklive](https://github.com/Vilenchik/ableton-mcp-darklive) (`DARKLIVE_LICENSE.txt`)
- [morpheasgr/livebridge-ableton-mcp](https://github.com/morpheasgr/livebridge-ableton-mcp) (`LIVEBRIDGE_LICENSE.txt`)
- [BAMBAM030/ableton-bridge-backup](https://github.com/BAMBAM030/ableton-bridge-backup) (`midi_cc/ABLETON_BRIDGE_LICENSE.txt`)

See [CONTRIBUTING.md](CONTRIBUTING.md) before opening a pull request. Released under the [MIT License](LICENSE).
