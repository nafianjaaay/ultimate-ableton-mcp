# Changelog

## 0.1.0 - 2026-12-22

- Initial public release.
- Added Ableton Live 11/12 Remote Script (`UltimateAbletonMCP`) with loopback-only TCP NDJSON protocol v2, optional Bearer token auth, and main-thread queueing.
- Added optimistic concurrency (`expected_rev`, `expected_project_rev`), delta reads (`since_rev`), idempotent `operation_id` receipts, selective MIDI rollback, and explicit `undo_excluded` reporting.
- Added 5-layer audio perception modules: BS.1770-4 LUFS, 4x true peak, sub-150 Hz phase correlation, Bark/ERB masking detection, bar-aligned timeline, symbolic-vs-acoustic sanity checks, playback translation simulations, loudness-matched `hear_diff`, headless spectrogram PNG output, and MixAgent-style repair critic honoring `protected_tracks`.
- Added native Windows Rust sidecar (`wasapi-tap`) for per-process WASAPI loopback capture targeting `Ableton Live 12 Suite.exe` PID trees.
- Added sequential 4 GB VRAM-safe ML worker scaffold and fail-closed cloud audio privacy gate.
- Added `bar|beat` MIDI notation codec, music theory and Turkish makam `.ascl` export, offline `.als` inspect/diff/lint, VST3 `.adg` rack generator (verified Serum 2 UID mapping), read-only Cypher-like graph query, in-Set memory via `Song.set_data`, and local A/B taste ledger.
- Added `mcp` 2.x server with `default` and `full` tool profiles, producer skill reference, CLI (`serve`, `install`, `doctor`, `analyze`, `als`), headless Live simulator, and 33 automated tests.
