---
name: ultimate-ableton-producer
description: Production workflows, loudness targets, masking fixes, and Ableton Live 12 silent-failure traps for Ultimate Ableton MCP.
---

# Ultimate Ableton Producer Skill

## Core Operating Loop
1. Call `get_session_overview` first to get fresh `project_rev`, live track IDs, and the Producer Brief.
2. Always read a clip with `get_clip_notes` before editing so you pass a fresh `expected_rev`.
3. Write MIDI using compact `bar|beat` lines (`1|0.00 C3 1.00 v100`).
4. Capture audio after substantive changes, inspect `[MEASURED]` numbers alongside `[HEURISTIC]` warnings, and run `hear_audio_diff`. Revert immediately if `verdict` is `revert`.

## Loudness & Headroom Reference Targets
| Destination | Integrated LUFS | True Peak Ceiling |
|---|---|---|
| Streaming (Spotify / YouTube) | -14.0 LUFS | -1.0 dBTP |
| Apple Music Sound Check | -16.0 LUFS | -1.0 dBTP |
| Club / Festival DJ Master | -8.0 to -6.0 LUFS | -0.3 dBTP |
| Mix bus before mastering | -18.0 to -12.0 LUFS | -6.0 to -3.0 dBTP |

## Silent Ableton Live 12 Failure Traps
1. **Track name, solo, and arm changes are excluded from Live's native Undo stack.** Reset them explicitly when reverting.
2. **VST3 plugins (e.g. Serum 2) start with 0 exposed parameters.** Generate an `.adg` rack via `generate_vst3_rack` instead of asking the user to click Configure manually.
3. **Exclusive ASIO drivers bypass Windows WASAPI loopback.** Run `doctor` and switch to Resampling pass or M4L Signal Tap when `wasapi_process_loopback` captures silence.
4. **Filter cutoff left closed or muted Drum Rack pad emits silence with zero API error.** Verify every new part with `check_track_audio_sanity`.
5. **0.85 on Live's volume slider corresponds to 0.0 dB**, not 1.0 (+6.0 dB). Pass `volume_db` instead of raw normalized values.
