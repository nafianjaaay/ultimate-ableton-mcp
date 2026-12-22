# Ultimate Ableton MCP: Design Contract

## Core Seams Under Test
1. **Remote Script Protocol & Concurrency Seam** (`remote_script/UltimateAbletonMCP/` + `simulator/host.py`): TCP NDJSON JSON-RPC v2 over localhost, `expected_rev` / `expected_project_rev` conflict rejection, idempotent `operation_id`, selective undo preserving unrelated user edits, and explicit `undo_excluded` reporting.
2. **Perceptual Ear Engine Seam** (`src/ultimate_ableton_mcp/ears/`): PCM numpy arrays in -> evidence-tagged (`[MEASURED]`, `[MODEL]`, `[HEURISTIC]`, `[TASTE]`) diagnostics out. Verified against synthetic ground-truth signals (reference sine loudness, clipped peak, inverted sub-bass phase, colliding 250 Hz stems, silent MIDI track, room translation).
3. **Music, Notation & Graph Seam** (`music/`, `graph/`): `bar|beat` text notation round-trips losslessly; generators stay strictly inside scale/meter; Turkish makam `.ascl` tuning exports valid Scala format; read-only graph queries return accurate Live Set topologies.
4. **Offline `.als` & VST3 Rack Seam** (`offline/`): gzipped XML `.als` parse/diff/lint and `.adg` rack preset generation matching Ableton's `<PluginParameterSettings>` schema.
5. **MCP Server Surface Seam** (`server.py`): `default` (focused entry points) and `full` (complete tool surface) profiles expose valid Pydantic schemas, read-only/destructive annotations, prompts, and resources.
6. **Hardware Capture Sidecar Seam** (`sidecar/wasapi-tap/`): compiled Windows binary (`cargo build --release`) supporting per-process WASAPI loopback capture targeting `Ableton Live 12 Suite.exe` PID trees, with clean JSON status and graceful fallback signaling.

## Hardware & Safety Constraints
- Target GPU: NVIDIA GeForce RTX 3050 Laptop GPU (4,096 MiB VRAM). Neural workers run strictly sequentially, unload weights, and clear CUDA cache after every job.
- Target OS: Windows 11 Build 26200 (supports WASAPI process loopback natively).
- Target DAW: Ableton Live 12.3.2 Suite (includes Max for Live; Extensions SDK requires 12.4.5+ Beta, so TCP Remote Script is primary).
- Security: Loopback-only (`127.0.0.1`), optional Bearer token, no unrestricted `exec()` enabled by default, explicit per-clip consent required before sending audio outside localhost.
- Licenses: MIT/Apache-2.0 only. Zero code copied from BSL-1.1 repositories.
