# Changelog

## 0.2.0 - 2026-12-22

- Added Remote Script v0.2.0 extensions (`handlers_ext.py` and `display_values.py`): browser search and load, device delete/move/enable/open plugin window, unit-aware parameter setting (`"800 Hz"`, `"-6 dB"`, `"High Pass 48dB"`) with Live 12 alias fallback, Rack chain mixer, Drum Rack pad mixer, macro control, track input/output/monitoring routing, Compressor/Glue sidechain source selection, scene management, crossfader control, and Arrangement View clip/section builder.
- Added 8 native Live 12 device chains (`vocal`, `drum_bus`, `bass`, `pad`, `lead`, `master`, `master_club`, `sidechain_duck`) and transition generators (`build_section_plan`, `build_snare_roll`, `build_automation_sweep`, `cut_gap`, `clip_segments`, `unroll_notes`).
- Added universal VST3 scanner (`vst3-scan`) covering both `Contents/Resources/moduleinfo.json` and `Contents/moduleinfo.json`, trailing-comma-tolerant JSON parsing for older VST 3.7.x bundles, multi-class shell bundles (such as `Serum 2` and `Serum 2 FX`), and nested bundle filtering.
- Bundled MIT-licensed Serum 2 (541 parameters) and Serum 2 FX parameter maps with attribution in `plugin_maps/LIVEBRIDGE_LICENSE.txt`.
- Added Steinberg `.vstpreset` binary reader/writer (48-byte header with bounds/overlap validation), `.vital` JSON preset editor preserving unknown keys, and read-only `.ffp` header inspection.
- Added opt-in Windows foreground-guarded hotkey bridge (`ULTIMATE_ABLETON_ENABLE_UI_BRIDGE=1`) for GUI-only actions (`group_tracks`, `ungroup_tracks`, `save_set`, `export_audio_dialog`, `toggle_browser`, `toggle_view`).
- Added `full`-profile MCP tools and CLI subcommands (`vst3-scan`, `preset-inspect`, `chains`), upgraded the headless Live simulator, and expanded the test suite to 40 tests.

## 0.1.0 - 2026-12-22

- Initial public release.
- Added Ableton Live 11/12 Remote Script (`UltimateAbletonMCP`) with loopback-only TCP NDJSON protocol v2, optional Bearer token auth, and main-thread queueing.
- Added optimistic concurrency (`expected_rev`, `expected_project_rev`), delta reads (`since_rev`), idempotent `operation_id` receipts, selective MIDI rollback, and explicit `undo_excluded` reporting.
- Added 5-layer audio perception modules: BS.1770-4 LUFS, 4x true peak, sub-150 Hz phase correlation, Bark/ERB masking detection, bar-aligned timeline, symbolic-vs-acoustic sanity checks, playback translation simulations, loudness-matched `hear_diff`, headless spectrogram PNG output, and MixAgent-style repair critic honoring `protected_tracks`.
- Added native Windows Rust sidecar (`wasapi-tap`) for per-process WASAPI loopback capture targeting `Ableton Live 12 Suite.exe` PID trees.
- Added sequential 4 GB VRAM-safe ML worker scaffold and fail-closed cloud audio privacy gate.
- Added `bar|beat` MIDI notation codec, music theory and Turkish makam `.ascl` export, offline `.als` inspect/diff/lint, VST3 `.adg` rack generator (verified Serum 2 UID mapping), read-only Cypher-like graph query, in-Set memory via `Song.set_data`, and local A/B taste ledger.
- Added `mcp` 2.x server with `default` and `full` tool profiles, producer skill reference, CLI (`serve`, `install`, `doctor`, `analyze`, `als`), headless Live simulator, and 33 automated tests.
