# Privacy Policy

Ultimate Ableton MCP runs locally on your machine.

## What is collected

Nothing is sent to external servers, analytics services, or third parties by default. The project includes no telemetry.

## Audio and network boundaries

- The Remote Script binds only to `127.0.0.1` (loopback) on port `9880` by default and refuses non-loopback hosts.
- Captured WAV files, session memory, and the taste ledger stay under `~/.ultimate-ableton-mcp/` unless you override `ULTIMATE_ABLETON_DATA_DIR`. Project notes written via `manage_memory(scope="set")` are stored inside the `.als` file itself via `Song.set_data`.
- Cloud audio upload is disabled unless you set `ULTIMATE_ABLETON_ALLOW_CLOUD_AUDIO=1` and pass explicit per-clip consent (`user_consent=True`), capped at 15 seconds per excerpt.
- No passwords, browser cookies, or API keys are stored inside Live Sets or logged to disk.

## Clearing local data

Delete `~/.ultimate-ableton-mcp/` to remove all cached captures, global memory notes, and the taste ledger.
