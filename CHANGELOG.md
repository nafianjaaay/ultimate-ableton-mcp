# Changelog

## 0.6.0 - 2026-12-22

- **Research-First GenreBible Gate (`music/research_protocol.py`)**: requires `>=3` reference artists, `>=3` reference tracks, `>=2` tutorial insights, and explicit `do_rules`/`dont_rules` before track builds (`create_research_brief`, `check_research_readiness`), plus new blueprints (`speed_garage`, `speed_garage_dancehall`, `ukg`).
- **MIR Sample Pack & Preset Indexer (`offline/sample_indexer.py`)**: incremental SQLite index (`~/.ultimate_ableton_mcp/sample_index.db`) scanning audio samples (`.wav`/`.aif`/`.flac`/`.ogg`/`.mp3`) and presets (`.SerumPreset`, `.fxp`, `.nksf`, `.adv`, `.adg`, `.h2p`) with Krumhansl-Schmuckler key/Camelot, BPM, dynamics, full-duration averaged spectral descriptors, onset-first `attack_ms`, filename-vs-measured `key_mismatch` flags, kit-family clustering, and `build_coherent_kit` (`index_pack`, `search_sample_index`, `select_coherent_kit`). Verified read-only on 896 Dropgun WAVs + 43 `.SerumPreset` files (`0` errors).
- **Deep Start-to-End Sample Analyzer (`offline/sample_deep.py`)**: analyzes any sample from millisecond 0 to end (`inspect_sample`, `compare_two_samples`): LUFS, 4× true peak, stereo/sub-150 Hz phase (handles mono-cancelled inverted subs), leading/trailing silence, click risks, true 10%→90% first-peak attack/decay, onset/swing/BPM, main-lobe-skipped `f0` pitch/cents & pitch trajectory, full-duration 9-band spectrum, N-segment evolution timeline, and actionable mix notes.
- **Real Xfer Serum 2 `.SerumPreset` Analysis & Authoring (`offline/serum2_presets.py`, `offline/serum2_synth.py`)**: stdlib `XferJson` header parser, sample-render matcher, and MIT `serum2-preset-loader` dual-container (`<ProcessorState>` + `<ControllerState>`) embedding into Live 12 `.adg` racks (`inspect_serum2_patch`, `build_serum2_preset_rack`), omitting `selectedPresetPath` by default for safe sharing; plus deep synthesis decoding (`analyze_serum2_patch`), structural diff (`diff_serum2_patches`), parameter-based library search (`search_serum2_library`), DSP audio-to-recipe extraction (`serum2_recipe_from_audio`), and validated 9-archetype/custom `.SerumPreset` authoring (`create_serum2_patch`) with round-trip + VST3 dual-state verification. Verified on 43 Dropgun + 50 Factory presets (`0` errors) and live in Ableton Live 12.3.2 (caught hardcoded `+4st` major-3rd clash in `DS_SG_bass_reese_vibrations_harmonics` and `OPEN=0.0` macro state).
- **Symbolic Harmony Guard & Perceptual Musical QA (`music/harmony_check.py`, `ears/musical_qa.py`)**: catches minor-2nd clashes, out-of-scale notes, low-register mud, Plomp-Levelt sensory dissonance, phase-vocoder smearing, per-stem key drift, incoherent kit mixes, and section contrast (`check_midi_harmony_tool`, `audit_musical_quality`).
- **Optional Neural Scorers (`ml_worker/worker.py`)**: added `audiobox_aesthetics` (Meta PQ/PC/CE/CU) and `beat_this` (4 GB VRAM safe) handlers with fail-closed fallback.
- **Arrangement Section Meter Sweep (`music/arrangement_builder.py`)**: computes exact beat timelines/colors and sweeps Live playhead across sections (`verify_arrangement_sections`) to catch silent clips.
- **Live 12.3.2 Remote Script P0 fixes**: added `delete_clip` to `SAFE_LOM_CALL_METHODS` and `op="delete"` to `clip_edit_ops`; added `warping=False` seconds-as-beats truncation and `warp_mode=4` (Complex) `>=64`-beat silent-clip warnings in `audio_clip_props`; added post-write enum readback assertion in `set_device_parameter_by_display`; added clearer key hints (`is_master`, `is_return`) in `_resolve_track`; updated `ecosystem/profiles.py` BM25 quirks KB and added `researcher` role.
- **`ears/critic.py` & `ears/diff.py`**: integrated `musical_qa`, optional `audiobox_aesthetics`, and `genre_match_margin` into `critique_mix`, and added `roughness_delta`/`smear_delta` regression guards so `hear_diff` blocks false `"improved"` verdicts.

## 0.5.1 - 2026-12-22

- Applied real-world fixes discovered while producing and mastering the 160-bar Liquid Drum & Bass track *Velvet Horizon* inside Ableton Live 12.3.2 Suite:
  - `browser_load` / `apply_device_chain`: auto-unfold collapsed Group Tracks when Live raises `RuntimeError: The given Track is invisible` during `selected_track` assignment, and return `replaced`, `unfolded_groups`, and `undo_excluded: ["selected_track"]`.
  - `transport` (`set_loop`): order `loop_length` before `loop_start` when shifting forward (preventing `RuntimeError: Cannot set the Loopstart behind the Songlength`), and validate `time`, `start`, and `length` with `finite_float()`.
  - `ears/capture.py` (`capture_ableton_resampling`): start playback before calling `jump_to_time(start_time_beats)` so Live 12.3 locks to the requested section instead of resetting to `start_marker`, and release Windows `WinError 32` locks before invoking `sf.info()`.
  - `ears/critic.py`: include `parameter_name: "Input Gain"` on `adjust_limiter_gain` proposals to match Live 12's Limiter parameter naming.
  - `ecosystem/profiles.py`: added 5 empirically verified Live 12.3.2 quirks (`collapsed_group_select`, `play_before_jump`, `set_loop_order`, `limiter_input_gain`, `instrument_replace`) to the bundled BM25 producer knowledge base.

## 0.5.0 - 2026-12-22

- Implemented automated ASIO-proof & cross-platform `live_resampling_pass` (`capture_ableton_resampling`) in `ears/capture.py`:
  - Creates a temporary muted `UA_RESAMPLE_TMP` audio track routed to `Resampling` with monitor Off (`2`, zero feedback), records Live's internal master bus to disk, releases Windows `WinError 32` sharing locks by deleting the temp track on `PermissionError`, copies the WAV safely, validates non-zero RMS, and restores `clip_trigger_quantization` and transport state in `finally`.
  - Updated `capture_audio` MCP tool with `backend="auto" | "wasapi" | "resampling"` so exclusive ASIO and macOS users automatically close the listen loop.
  - Verified live on Ableton Live 12.3.2 Suite (ASIO): captured 2.183s of 44.1 kHz stereo audio from `Operator` (`-7.84 LUFS`, `+0.01 dBTP`, 36 clipped samples, `297 Hz` centroid, `LOW_MID_BUILDUP` alert).
- Rebuilt `offline/plugin_racks.py` using Ableton Live 12's real `<GroupDevicePreset>` / `<Vst3Preset>` / `<PluginParameterSettings>` `.adg` schema (with `<MixerPreset>`, `<PresetRef>`, `<ZoneSettings>`, optional `.vstpreset` `ProcessorState`/`ControllerState`, and macro wiring with `-1e9..1e9` range):
  - Verified live inside Ableton Live 12.3.2 Suite: generated `Serum 2` (`4,250 B`) and `FabFilter Pro-Q 4` (`4,206 B`) `.adg` racks loaded cleanly and exposed **129/129 parameters** (`Device On` + all 128 VST3 parameters with real display units).
- Fixed 3 additional real Ableton Live 12.3.2 LOM quirks caught during P0/P1 live testing:
  - `audio_clip_props` (`add_warp_marker`): construct native `Live.Clip.WarpMarker(beat_time, sample_time)` inside Live instead of passing a raw `dict`; also return `file_path`.
  - `display_values.py`: parse ratio strings such as `"3.00 : 1"` and `"inf : 1"` and step inward when `hi` formats as infinity, fixing `Compressor.Ratio` across all built-in device chains (`vocal`, `bass`, `lead`, `sidechain_duck`).
  - `apply_device_chain`: accept both `{"name": ..., "params": ...}` dicts and `[name, params]` tuples; `lom_get`: support bracket notation (`song.tracks[0]`) alongside dot-digits (`song.tracks.0`).
- Expanded `ml_worker/worker.py` with `audio_features` (`librosa`), `clap` (zero-shot semantic audio tagging, fp16), `muq` (`MuQ-MuLan` similarity, fp16), and `mosqito` (Zwicker loudness/sharpness/roughness) while preserving strict sequential 4 GB VRAM cleanup.
- Added PyPI classifiers to `pyproject.toml`, manual Trusted Publishing workflow (`.github/workflows/publish-pypi.yml`), and `docs/MACOS_AND_ASIO.md`.

## 0.4.2 - 2026-12-22

- Fixed 3 additional real Ableton Live 12.3.2 Suite C++ LOM quirks caught during the exhaustive live torture test:
  - `modify_clip_notes`: keep the native Boost.Python `MidiNoteVector` returned by `get_all_notes_extended()` instead of converting to a Python `list`, matching Live's `apply_note_modifications(AClip, std::vector<NClipApi::TNoteInfo>)` signature.
  - `browser_load` / `browser_search` / `apply_device_chain` / `browser_preview`: switched from DFS (where `instruments` exhausted the node/time budget before reaching `audio_effects` or `plugins`) to breadth-first search with per-category fair budgets, URI prefix routing (`query:AudioFx#`, `query:Synths#`, `query:Plugins#`, etc.), optional `category` parameter, and exact `is_device` priority.
  - `set_cue_point` / `cue_points` (`delete`) / `build_arrangement`: Ableton Live updates `current_song_time` asynchronously across ticks; guarded `set_or_delete_cue()` so it never creates stray cues at the previous playhead position, and added an automatic 1-tick retry in `AbletonBridgeClient.call()` for single-call cue create/delete.

## 0.4.1 - 2026-12-22

- Fixed 4 real Ableton Live 12.3.2 Suite C++ LOM quirks caught during live `verify-live` testing:
  - `get_track_routing` / `set_track_routing`: handle `RuntimeError: Main and Return Tracks have no monitoring state!` on Group, Main, and Return tracks (`monitoring_supported: false`).
  - `track_sub_routing`: handle `RuntimeError: This Track can not be collapsed` when reading `fold_state` on non-foldable tracks, and `RuntimeError: Main track has no crossfader assignment!` on Main track.
  - `list_arrangement_clips` / `delete_arrangement_clips`: handle `RuntimeError: Main, Group and Return Tracks have no arrangement clips`.
  - `scene_props`: handle `None` values returned by Live for unset scene `color_index`, `tempo`, or time signature fields.
- `get_session_overview`: label foldable group tracks as `"type": "group"` instead of `"audio"`.

## 0.4.0 - 2026-12-22

- Hardened the entire Remote Script following a fresh-context adversarial audit of all 9 modules (38 findings addressed):
  - Construct `Live.Clip.MidiNoteSpecification` tuples on `add_new_notes` and mutate native note objects on `apply_note_modifications` when running inside Ableton Live 11/12.
  - Enforced `MAX_FRAME_BYTES` before buffering newlines in `server.py` (prevents OOM DoS inside Live), added thread-safe `schedule_message(1, ...)` coalescing with cancellation on timeout, per-tick task caps, IPv6 `::1` support, Windows `SO_EXCLUSIVEADDRUSE`, active socket cap/cleanup, and UTF-8 byte comparison for Bearer tokens.
  - Rejected `NaN`/`Inf`/`bool` via `finite_float()` and `allow_nan=False` / `parse_constant` in `protocol.py`.
  - Fixed eager `int()` crash on `simpler_control` string modes, `transpose` out-of-range note duplication, short patch key handling (`p`/`t`/`d`/`v`/`m`/`pr`/`vd`/`rv`), scoped `expected_rev` reads, post-commit token consumption, TTL eviction, duplicate `note_id` checks, added-note edit detection in selective rollback, `set_or_delete_cue()` silent deletion, arrangement clip `start_time`/`end_time`, `track_delay`/zone `NotImplementedError` honesty, `display_values.py` handling of `"-inf dB"`/`"Off"` and unit mismatches, browser walk time budget/node cap, nested `batch` rejection, `lom_get` `canonical_parent` block, `lom_set` range/index validation, `device_snapshot` cap and device mismatch guard, and accurate `undo_excluded` reporting (`color_index`, `selected_track`).
- Verified live `wasapi-tap.exe` capture against running `Ableton Live 12 Suite.exe` on Windows 11 Build 26200; upgraded `wasapi-tap` to `0.2.0` with strict flag validation (`--help`, exit 64 on unknown flags) and final audio drain before stream stop.
- Added loopback-only live Dark Obsidian Studio companion server (`serve-ui`), contract verifier (`verify-live --simulator` or live bridge), 1-click `install.ps1`, `.mcpb`-compatible `manifest.json`, and slim `sdist` excluding `docs/media`.
- Removed empty `neutron5visualmixer_vst3.json` so all **44 VST3 maps + 100 MIDI CC maps** are verified non-empty and generate valid `.adg` rack XMLs.
- Expanded automated suite to 52 tests covering fuzzing, concurrent clients, adversarial display-value formatting, all 144 plugin maps, and review regressions.

## 0.3.0 - 2026-12-22

- Bundled 45 MIT-licensed VST3 parameter maps (FabFilter Pro-Q 4 / Pro-C 3 / Pro-L 2, iZotope Ozone 12 suite, Neutron 5 suite, ShaperBox 3, RC-20, Trash, Glitch 2, FXEQ, Surge XT, Massive, Serum 2 / FX) plus 100 MIT MIDI CC synth/sampler maps (Kontakt 8, Arturia V Collection, Massive X) with full license notices under `plugin_maps/`.
- Added `expose_plugin_rack` (`expose-rack` CLI) generating `.adg` racks exposing up to 128 mapped VST3 parameters with macro names wired automatically.
- Added P0 Remote Script handlers (`handlers_p0.py`): audio clip warping, `warp_mode`, warp markers, gain in dB, pitch coarse/fine, RAM mode, track/scene/clip duplication, `color_index` (reporting `undo_excluded`), follow actions and launch mode, native undo/redo/metronome/tap tempo/nudge/session record/punch, scene tempo and time signature, global and clip quantization, local audio clip import, and device preset snapshots with diff/restore/morph (`alpha` 0..1).
- Added P1 Remote Script handlers (`handlers_p1.py`): Return track CRUD and sends in dB, sub-routing channels, `track_delay_ms`, `crossfade_assign`, group folding, Groove Pool, Live 12 song scale/root, Cue Points CRUD/jump, Simpler modes/slicing, clip crop/duplicate_loop/clear_all_envelopes/transpose, Rack macro variations, chain selector note/velocity zones, browser preview/collections, and allowlisted `lom_set`/`lom_call` with read-back (no arbitrary `exec()`).
- Added P1 offline/music/audio modules: MIDI transforms (`strum`, `invert`, `retrograde`, `ornament`, `quantize`, `transpose`, `velocity_curve`), stdlib Standard MIDI File (`.mid`) reader/writer, 8 genre arrangement blueprints (`house`, `techno`, `lofi`, `trap`, `dnb`, `afrobeat`, `synthwave`, `boom_bap`), 8 native Live 12 synth/FX starting patches (`Drift`, `Meld`, `Roar`, `Wavetable`, `Operator`, `Hybrid Reverb`, `Spectral Time`, `Granulator III`), pure numpy/scipy reference-track EQ/LUFS/dynamic matcher, and key/BPM estimator.
- Added P2 ecosystem modules: local sample library search, extra preset inspectors (`.adv`, `.alc`, `.fxp`, `.fxb`, `.nksf`, `.h2p`), safe offline `.als` XML patcher (`patch_als_safe`, refuses in-place overwrite), Max for Live `.maxpat` telemetry tap generator, hardware control surface profiles (`Push 2/3`, `Launchpad Pro`, `APC40 MkII`), multi-agent producer roles, dependency-free BM25 producer knowledge base search, observer event ring buffer, Live 12.4 Extensions SDK availability probe, Dark Obsidian dashboard HTML snapshot, and fail-closed opt-in flags for voice/vision-GUI/text-to-audio modalities.
- Fixed recursive `copy.deepcopy` bug in `FakeClipSlot` inside the headless simulator and upgraded the test suite to 45 tests.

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
