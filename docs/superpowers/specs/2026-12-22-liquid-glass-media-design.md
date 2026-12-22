# Liquid Glass README GIF and Social Preview Design

Status: approved (user selected Approach 1 and Dark Obsidian Studio Glass)
Date: 2026-12-22

## Intent

Upgrade the repository README hero visual and GitHub Open Graph social preview from static white matplotlib plots to high-detail Apple Liquid Glass (Dark Obsidian Studio Glass) visuals rendered from real DSP measurements produced by this repository's `ears` package.

## Goals

- Replace the static README figure with a continuous looping animated GIF (`docs/media/hero-demo.gif`, `960x540`, target under 5 MB for reliable GitHub Camo delivery).
- Rebuild `docs/media/social-preview.png` (`1280x640` PNG, under 1 MB) using the same Dark Obsidian Studio Glass design system.
- Ground every numeric readout, waveform sample, spectrogram frame, and stereo phase plot in real audio generated deterministically (4-bar 124 BPM phrase: quiet pad intro bars 1-2, kick/bass/offbeat hi-hat drop bars 3-4) and analyzed with `ultimate_ableton_mcp.ears`.
- Store the reproducible generator script at `scripts/render_liquid_glass_media.py` so assets can be regenerated cleanly.

## Non-Goals

- No runtime changes to `src/ultimate_ableton_mcp/` or `remote_script/`.
- No invented performance claims, user counts, or fake benchmarks.
- No heavy WebGL/Three.js bundle committed to the repo.

## Constraints

- Target GIF size: under 5 MB (ideal 2.5 to 4.5 MB), 12 to 14 fps, 7.7s or 8.0s gapless loop via `ffmpeg` two-pass `palettegen` (`stats_mode=diff`) and `paletteuse` (`bayer_scale=3`).
- Keep `docs/media/social-preview.png` at exact `1280x640` PNG under 1 MB.
- Anti-slop: zero em dashes, zero decorative emoji, zero generic buzzwords, zero local absolute paths in generated assets or docs.

## Approaches Considered

1. **HTML/CSS/SVG Liquid Glass + Canvas DSP -> Playwright Chromium Capture -> FFmpeg 2-Pass GIF (Selected)**
   Real SVG `<feDisplacementMap>` lensing/refraction, concentric squircle curvature ($R_{inner} = R_{outer} - p$), directional Fresnel specular rims, crisp sub-pixel typography, and live Canvas rendering of real waveform, STFT spectrogram, and goniometer data.
2. **Pure Python Pillow / OpenCV / Matplotlib**
   Fast, but cannot produce convincing SVG optical refraction, Fresnel rim lighting, or clean layered translucency.
3. **WebGL / Three.js 3D Glass Console**
   High 3D spectacle, but high banding risk and large file sizes under the 256-color GIF palette limit.

## Visual Architecture (Dark Obsidian Studio Glass)

- **Backdrop**: Volcanic obsidian (`#05070B` to `#0C121C`) with slow harmonic studio light orbs (warm amber tungsten top-left, cool slate-cyan bottom-right) and subtle architectural perspective lines so SVG `<feDisplacementMap>` lensing visibly bends light behind glass panels.
- **Glass Material**: Smoked obsidian quartz (`rgba(15, 20, 28, 0.56)`), `backdrop-filter: url(#liquid-refraction) blur(22px) saturate(165%)`, concentric radii (`28px` outer, `12px` pad, `16px` inner), directional top-left specular rim highlight, subtle inner shadow depth, and restrained chromatic rim edge sheen.
- **Data Accent**: Spectrogram inferno/magma ramp (`#0A0814` -> `#6A1B6D` -> `#E85D4A` -> `#FFB86C` -> `#FFF4D6`), warm amber peak accent (`#FF9A4D`), cool cyan phase/reference accent (`#5AC8FA`), crisp primary ink (`#F5F7FA`).
- **Panels in `hero-demo.gif`**:
  1. Top floating glass transport pill: brand emblem, `Ultimate Ableton MCP v0.2.0`, live `BAR.BEAT`, `124 BPM`, `WASAPI 48kHz`, live section pill (`INTRO` -> `DROP`).
  2. Center-left primary glass panel: real waveform + STFT spectrogram (`20 Hz` to `20 kHz`) with synchronized playhead beam, bar grid, and real drop energy jump callout (`bar 2 -> 3`).
  3. Right glass panel: circular LUFS gauge, true-peak meter, crest factor, stereo L/R goniometer phase scope computed from actual stereo samples, and `[MEASURED]` provenance tag.
  4. Bottom 3 concentric glass cards: MIDI piano roll (`expected_rev`), Control/EQ curve (`Serum 2 · 541p`, `Drums -> Bass SC`), and Critic Loop state progression synced to the playhead.

## Verification

- Confirm all displayed numbers come directly from `ultimate_ableton_mcp.ears` output on the generated audio.
- Inspect rendered `hero-demo.gif` metadata (dimensions, frame count, duration, file size < 5 MB) and visually inspect key extracted frames (intro, drop transient, end of loop) plus `social-preview.png` (`1280x640`, < 1 MB) via `read_file`.
- Run `audit_readme.py` and existing `pytest`/`ruff` checks to confirm repo hygiene.
