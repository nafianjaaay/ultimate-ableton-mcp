# Audio Capture on ASIO, macOS, and Optional 4 GB GPU Extras

## 1. Audio Capture Backends

`capture_audio(backend="auto")` picks the lowest-friction backend automatically:

| Backend | Works on | Notes |
|---|---|---|
| `wasapi_process_loopback` | Windows 10 (build 20438+) / Windows 11, non-ASIO | Zero-cable per-process capture targeting `Ableton Live 12 Suite.exe` via `wasapi-tap.exe`. |
| `live_resampling_pass` | **Windows ASIO, macOS CoreAudio, all Live editions** | Automatically creates a temporary muted `UA_RESAMPLE_TMP` audio track (monitor Off, zero feedback), records Live's internal master bus to disk, releases Windows `WinError 32` locks safely, copies the WAV, and deletes the temporary track. |
| `m4l_signal_tap` | Ableton Live 12 Suite | Generates a `.maxpat` tap patch for pre-FX or mid-chain inspection. |
| `offline_file` | All platforms | Direct WAV/FLAC/AIFF/OGG analysis with Live closed. |

### Using ASIO on Windows
Exclusive ASIO drivers bypass the Windows audio mixer, so `wasapi-tap.exe` captures digital silence. Pass `backend="auto"` (default) or `backend="resampling"` to record directly from Live's internal `Resampling` bus instead.

### Using macOS
`wasapi-tap.exe` is Windows-only. On macOS, use `capture_audio(backend="resampling")` for zero-setup internal capture. For external non-mutating monitoring without creating temporary tracks, route Live through a virtual loopback driver such as BlackHole and pass the bounced/recorded WAV file to `listen_audio_file`.

## 2. Optional Neural Extras (RTX 3050 / 4 GB VRAM Budget)

Core DSP perception (`numpy`, `scipy`, `soundfile`, `pyloudnorm`, `matplotlib`) runs on CPU with zero GPU dependencies. Optional extras run sequentially in `ultimate_ableton_mcp.ml_worker.worker` and clear CUDA cache after every task:

```powershell
# Basic CPU audio features (tempo, chroma, rolloff, flatness)
uv sync --extra ml-gpu

# Audio-to-MIDI transcription (~150 MB VRAM or CPU)
uv sync --extra ml-basic-pitch

# Stem separation with --segment 7 chunking (~1.5-2.2 GB VRAM)
uv sync --extra ml-demucs

# Semantic audio tagging (MuQ-MuLan / CLAP fp16, ~1.2-2.0 GB VRAM)
uv sync --extra ml-muq

# Zwicker loudness (sone), DIN sharpness (acum), roughness (asper)
uv sync --extra psychoacoustics
```

Check what is installed in your environment:

```powershell
echo '{"task":"probe"}' | uv run python -m ultimate_ableton_mcp.ml_worker.worker
```

## 3. PyPI / `uvx` Publishing

A manual Trusted Publishing workflow is included at `.github/workflows/publish-pypi.yml`. Configure a PyPI Trusted Publisher pointing to `nafianjaaay/ultimate-ableton-mcp` (`publish-pypi.yml`, environment `pypi`), then trigger it from GitHub Actions to publish `uvx ultimate-ableton-mcp`.
