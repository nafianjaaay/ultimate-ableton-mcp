# Contributing

1. Fork the repository and create a branch from `main`.
2. Install dependencies with `uv sync --python 3.12 --extra dev`.
3. Run the existing checks before making changes:
   - `uv run pytest`
   - `uv run ruff check src tests remote_script`
   - `uv run mypy src/ultimate_ableton_mcp`
   - For changes under `remote_script/`, compile-check with Python 3.11 as well (`python3.11 -m compileall -q remote_script/UltimateAbletonMCP`).
   - For changes under `sidecar/wasapi-tap/`, run `cargo build --release` on Windows.
4. Add focused tests for parser, DSP, concurrency, or protocol fixes. Do not mock internal collaborators when the headless simulator (`ultimate_ableton_mcp.simulator`) can exercise the real dispatcher.
5. Keep comments short and explain constraints the code cannot show. Remove local paths, tokens, and personal data from fixtures and screenshots.
