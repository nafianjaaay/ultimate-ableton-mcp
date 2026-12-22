"""Generate Dark Obsidian Studio Glass README GIF and social preview from real DSP data.

Usage:
  1. uv run python scripts/render_liquid_glass_media.py --stage dsp
  2. C:/Python314/python.exe scripts/render_liquid_glass_media.py --stage render
"""

from __future__ import annotations

import argparse
import base64
import json
import math
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
MEDIA_DIR = ROOT / "docs" / "media"
PAYLOAD_PATH = ROOT / ".cache" / "liquid_glass_dsp.json"


def _stage_dsp() -> None:
    import numpy as np
    from scipy import signal

    from ultimate_ableton_mcp.ears import (
        analyze_audio,
        build_bar_timeline,
        detect_stem_masking,
        psychoacoustic_profile,
    )

    sr = 48000
    bpm = 124.0
    beat_s = 60.0 / bpm
    total_beats = 16.0
    dur_s = beat_s * total_beats
    n = int(sr * dur_s)
    t = np.arange(n, dtype=np.float64) / sr

    # 1. Warm stereo pad across bars 1-4 (A minor7), slight swell in intro.
    intro_env = np.clip(t / (beat_s * 1.4), 0.0, 1.0)
    freqs_pad = (220.0, 261.63, 329.63, 392.0)
    pad_l = np.zeros(n, dtype=np.float64)
    pad_r = np.zeros(n, dtype=np.float64)
    for i, f in enumerate(freqs_pad):
        det = 0.35 + i * 0.17
        phase_off = i * 0.7
        pad_l += 0.055 * np.sin(2.0 * np.pi * (f - det) * t + phase_off)
        pad_r += 0.055 * np.sin(2.0 * np.pi * (f + det) * t + phase_off + 0.55)
    # Slow breathing shimmer on pad L/R.
    pad_l *= intro_env * (0.88 + 0.12 * np.sin(2.0 * np.pi * 0.25 * t))
    pad_r *= intro_env * (0.88 + 0.12 * np.cos(2.0 * np.pi * 0.25 * t))
    # Subtle extra warmth around 220 Hz in bars 3-4 so masking detector finds a real clash.
    drop_start = int(sr * beat_s * 8.0)
    pad_l[drop_start:] *= 1.18
    pad_r[drop_start:] *= 1.18
    pad_stereo = np.stack([pad_l, pad_r], axis=1)

    # 2. Punchy kick on beats 8..15 (bars 3-4).
    kick = np.zeros(n, dtype=np.float64)
    for b in range(8, 16):
        s0 = int(b * beat_s * sr)
        klen = min(int(0.32 * sr), n - s0)
        kt = np.arange(klen, dtype=np.float64) / sr
        f_inst = 46.0 + 135.0 * np.exp(-kt * 28.0)
        phase = 2.0 * np.pi * np.cumsum(f_inst) / sr
        amp = 0.62 * np.exp(-kt * 10.5)
        click = 0.10 * np.exp(-kt * 240.0) * np.sin(2.0 * np.pi * 1800.0 * kt)
        kick[s0 : s0 + klen] += amp * np.sin(phase) + click

    # 3. Offbeat crisp stereo hi-hat (bars 3-4).
    rng = np.random.default_rng(42)
    hat_l = np.zeros(n, dtype=np.float64)
    hat_r = np.zeros(n, dtype=np.float64)
    sos_hp = signal.butter(4, 6200.0, btype="highpass", fs=sr, output="sos")
    for b in range(8, 16):
        for off in (0.5,):
            s0 = int((b + off) * beat_s * sr)
            hlen = min(int(0.085 * sr), n - s0)
            ht = np.arange(hlen, dtype=np.float64) / sr
            env = np.exp(-ht * 42.0)
            nl = signal.sosfilt(sos_hp, rng.normal(0.0, 1.0, hlen)) * env * 0.28
            nr = signal.sosfilt(sos_hp, rng.normal(0.0, 1.0, hlen)) * env * 0.28
            hat_l[s0 : s0 + hlen] += nl * 0.9
            hat_r[s0 : s0 + hlen] += nr * 1.1
    drums_stereo = np.stack([kick + hat_l, kick + hat_r], axis=1)

    # 4. Syncopated bass in bars 3-4 (A1 -> C2 -> G1 -> E1, warm harmonics).
    bass_notes = [
        (8.25, 0.70, 110.0),
        (9.5, 0.45, 110.0),
        (10.25, 0.70, 130.81),
        (11.5, 0.45, 98.0),
        (12.25, 0.70, 110.0),
        (13.5, 0.45, 110.0),
        (14.25, 0.70, 130.81),
        (15.25, 0.65, 164.81),
    ]
    bass_l = np.zeros(n, dtype=np.float64)
    bass_r = np.zeros(n, dtype=np.float64)
    for b_pos, b_dur, freq in bass_notes:
        s0 = int(b_pos * beat_s * sr)
        blen = min(int(b_dur * beat_s * sr), n - s0)
        bt = np.arange(blen, dtype=np.float64) / sr
        env = np.minimum(bt / 0.008, 1.0) * np.exp(-bt * 2.4)
        sig = (0.30 * np.sin(2.0 * np.pi * freq * bt) + 0.14 * np.sin(4.0 * np.pi * freq * bt) + 0.05 * np.sin(6.0 * np.pi * freq * bt)) * env
        bass_l[s0 : s0 + blen] += sig * 0.97
        bass_r[s0 : s0 + blen] += sig * 1.03
    bass_stereo = np.stack([bass_l, bass_r], axis=1)

    mix = pad_stereo + drums_stereo + bass_stereo
    # Soft headroom normalize so peak stays clean around -1.3 dBTP.
    peak = float(np.max(np.abs(mix)))
    gain = 0.84 / max(peak, 1e-9)
    mix *= gain
    pad_stereo *= gain
    drums_stereo *= gain
    bass_stereo *= gain

    analysis = analyze_audio(mix, sr)
    timeline = build_bar_timeline(mix, sr, bpm=bpm)
    psycho = psychoacoustic_profile(mix, sr)
    masking = detect_stem_masking(
        {"Pad": (pad_stereo, sr), "Bass": (bass_stereo, sr), "Drums": (drums_stereo, sr)}
    )

    # Waveform min/max bins (240 columns) for crisp canvas rendering.
    mono = mix.mean(axis=1)
    bins = 240
    chunk = n // bins
    w_min = [round(float(mono[i * chunk : (i + 1) * chunk].min()), 4) for i in range(bins)]
    w_max = [round(float(mono[i * chunk : (i + 1) * chunk].max()), 4) for i in range(bins)]

    # Pre-slice stereo goniometer samples across 16 time windows (low point count for crisp canvas).
    gonio_slices: list[list[list[float]]] = []
    win_n = n // 16
    for w_idx in range(16):
        seg = mix[w_idx * win_n : (w_idx + 1) * win_n]
        step = max(1, len(seg) // 160)
        pts = seg[::step][:160]
        gonio_slices.append([[round(float(p[0]), 3), round(float(p[1]), 3)] for p in pts])

    # Instantaneous RMS & peak envelope per 96 animation frames.
    n_frames = 96
    frame_lufs_db: list[float] = []
    frame_peak_db: list[float] = []
    frame_sub_corr: list[float] = []
    sos_lp = signal.butter(4, 150.0, btype="lowpass", fs=sr, output="sos")
    sub_l = signal.sosfilt(sos_lp, mix[:, 0])
    sub_r = signal.sosfilt(sos_lp, mix[:, 1])
    w_half = int(sr * 0.22)
    for f in range(n_frames):
        center = int((f / n_frames) * (n - 1))
        a = max(0, center - w_half)
        b = min(n, center + w_half)
        seg_m = mono[a:b]
        rms = float(np.sqrt(np.mean(seg_m ** 2)) + 1e-9)
        pk = float(np.max(np.abs(mix[a:b])) + 1e-9)
        frame_lufs_db.append(round(max(-48.0, 20.0 * math.log10(rms) - 0.69), 2))
        frame_peak_db.append(round(max(-48.0, 20.0 * math.log10(pk)), 2))
        sl = sub_l[a:b]
        sr_ = sub_r[a:b]
        denom = float(np.sqrt(np.sum(sl ** 2) * np.sum(sr_ ** 2)) + 1e-12)
        corr = float(np.sum(sl * sr_) / denom) if denom > 1e-9 else 1.0
        frame_sub_corr.append(round(max(-1.0, min(1.0, corr)), 2))

    # Build a crisp pre-colored log-frequency STFT spectrogram PNG data URI (magma/obsidian palette).
    freqs, times, Sxx = signal.spectrogram(mono, fs=sr, nperseg=2048, noverlap=1536, scaling="spectrum")
    Sxx_db = 10.0 * np.log10(np.maximum(Sxx, 1e-12))
    vmax = float(np.max(Sxx_db))
    vmin = max(-96.0, vmax - 70.0)
    norm = np.clip((Sxx_db - vmin) / (vmax - vmin), 0.0, 1.0)

    # Resample spectrogram vertically to log frequency (240 rows: 20 Hz -> 20 kHz) and horizontally to 480 cols.
    spec_h, spec_w = 210, 520
    log_f = np.geomspace(20.0, 20000.0, spec_h)[::-1]
    t_grid = np.linspace(float(times[0]), float(times[-1]), spec_w)
    f_idx = np.clip(np.searchsorted(freqs, log_f), 0, len(freqs) - 1)
    t_idx = np.clip(np.searchsorted(times, t_grid), 0, len(times) - 1)
    img_norm = norm[f_idx[:, None], t_idx[None, :]]

    # Custom Dark Obsidian -> Deep Indigo -> Crimson Coral -> Warm Amber -> Ivory ramp.
    stops = np.array([
        [0.00,   6,   8,  14],
        [0.24,  28,  16,  54],
        [0.48, 122,  34,  96],
        [0.70, 224,  86,  62],
        [0.88, 255, 174,  82],
        [1.00, 255, 245, 220],
    ], dtype=np.float64)
    rgb = np.zeros((spec_h, spec_w, 3), dtype=np.uint8)
    for c in range(3):
        rgb[:, :, c] = np.clip(np.interp(img_norm, stops[:, 0], stops[:, c + 1]), 0, 255).astype(np.uint8)

    from io import BytesIO

    from PIL import Image

    buf = BytesIO()
    Image.fromarray(rgb, mode="RGB").save(buf, format="PNG")
    spec_b64 = base64.b64encode(buf.getvalue()).decode("ascii")

    # Compute exact jump from bar 2 to bar 3 from timeline output.
    bars = timeline.get("bars", [])
    bar_rms = [round(float(b.get("rms_db", -60.0)), 2) for b in bars]
    jump_db = round(bar_rms[2] - bar_rms[1], 2) if len(bar_rms) >= 3 else 0.0
    top_clash = masking["clashes"][0] if masking.get("clashes") else None

    payload: dict[str, Any] = {
        "bpm": bpm,
        "duration_seconds": round(dur_s, 3),
        "sample_rate": sr,
        "analysis": {
            "lufs": round(float(analysis["lufs"]), 2),
            "true_peak_db": round(float(analysis["true_peak_db"]), 2),
            "crest_db": round(float(analysis["crest_db"]), 2),
            "phase_correlation": round(float(analysis["phase_correlation"]), 2),
            "sub_phase_correlation": round(float(analysis["sub_phase_correlation"]), 2),
            "stereo_width": round(float(analysis["stereo_width"]), 2),
            "spectral_centroid_hz": round(float(analysis["spectral_centroid_hz"]), 0),
        },
        "bars_rms_db": bar_rms,
        "jump_db": jump_db,
        "largest_energy_jump": timeline.get("largest_energy_jump"),
        "sharpness_proxy": psycho["sharpness_proxy"],
        "roughness_proxy": psycho["roughness_proxy"],
        "top_clash": top_clash,
        "waveform_min": w_min,
        "waveform_max": w_max,
        "gonio_slices": gonio_slices,
        "frame_lufs_db": frame_lufs_db,
        "frame_peak_db": frame_peak_db,
        "frame_sub_corr": frame_sub_corr,
        "spectrogram_png_uri": f"data:image/png;base64,{spec_b64}",
        "midi_notes": [
            # track_row (0=Kick, 1=Bass, 2=Hat, 3=Pad), start_beat, duration_beat
            [3, 0.0, 8.0], [3, 8.0, 8.0],
            *[([0, float(b), 0.45]) for b in range(8, 16)],
            *[([2, float(b) + 0.5, 0.25]) for b in range(8, 16)],
            *[[1, p, d] for p, d, _ in bass_notes],
        ],
    }

    PAYLOAD_PATH.parent.mkdir(parents=True, exist_ok=True)
    PAYLOAD_PATH.write_text(json.dumps(payload), encoding="utf-8")
    print(f"DSP_READY lufs={payload['analysis']['lufs']} tp={payload['analysis']['true_peak_db']} "
          f"crest={payload['analysis']['crest_db']} jump={jump_db} clash={top_clash}")


def _build_hero_html(payload: dict[str, Any]) -> str:
    data_json = json.dumps(payload)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<style>
  :root {{
    --bg: #05070B;
    --glass: rgba(15, 20, 29, 0.58);
    --glass-inner: rgba(255, 255, 255, 0.045);
    --ink: #F5F7FA;
    --ink-dim: #98A3B3;
    --ink-muted: #657082;
    --amber: #FF9A4D;
    --amber-soft: rgba(255, 154, 77, 0.22);
    --cyan: #64D2FF;
    --cyan-soft: rgba(100, 210, 255, 0.16);
    --green: #30D158;
    --font: "Segoe UI", -apple-system, BlinkMacSystemFont, "SF Pro Display", sans-serif;
    --mono: "Cascadia Code", "SF Mono", Consolas, monospace;
  }}
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: 960px; height: 540px; overflow: hidden;
    background: var(--bg);
    font-family: var(--font);
    color: var(--ink);
    -webkit-font-smoothing: antialiased;
  }}
  #stage {{
    position: relative; width: 960px; height: 540px; overflow: hidden;
    background: radial-gradient(circle at 18% 12%, #131B2B 0%, #070A10 52%, #040508 100%);
  }}

  /* Studio optical backdrop lights that get refracted by the glass panels */
  .orb {{
    position: absolute; border-radius: 50%; filter: blur(56px); pointer-events: none;
    will-change: transform;
  }}
  .orb-amber {{
    width: 390px; height: 390px; left: -60px; top: -85px;
    background: radial-gradient(circle, rgba(255, 142, 62, 0.42) 0%, rgba(214, 76, 98, 0.18) 48%, transparent 72%);
  }}
  .orb-cyan {{
    width: 420px; height: 420px; right: -90px; bottom: -110px;
    background: radial-gradient(circle, rgba(84, 198, 255, 0.30) 0%, rgba(44, 102, 196, 0.16) 50%, transparent 74%);
  }}
  .orb-core {{
    width: 280px; height: 220px; left: 320px; top: 180px;
    background: radial-gradient(circle, rgba(168, 72, 128, 0.24) 0%, transparent 70%);
  }}

  /* Subtle curved architectural light arcs behind glass so refraction visibly bends geometry */
  .bg-arcs {{
    position: absolute; inset: 0; width: 960px; height: 540px; opacity: 0.42; pointer-events: none;
  }}

  /* Authentic Apple Liquid Glass surface (Dark Obsidian Studio) */
  .glass {{
    position: relative;
    background: linear-gradient(148deg, rgba(255,255,255,0.11) 0%, rgba(16,22,32,0.56) 36%, rgba(8,11,17,0.68) 100%);
    backdrop-filter: url(#liquid-lens) blur(20px) saturate(165%);
    -webkit-backdrop-filter: blur(20px) saturate(165%);
    border-radius: 26px;
    padding: 10px;
    box-shadow:
      0 22px 48px rgba(0, 0, 0, 0.52),
      0 4px 12px rgba(0, 0, 0, 0.34),
      inset 0 1px 0 rgba(255, 255, 255, 0.36),
      inset 1px 0 0 rgba(100, 210, 255, 0.16),
      inset -1px 0 0 rgba(255, 154, 77, 0.16),
      inset 0 -1px 0 rgba(255, 255, 255, 0.08);
    overflow: hidden;
  }}
  .glass::before {{
    content: ""; position: absolute; inset: 0; border-radius: inherit; padding: 1px; pointer-events: none;
    background: linear-gradient(140deg,
      rgba(255,255,255,0.48) 0%,
      rgba(100,210,255,0.18) 26%,
      rgba(255,255,255,0.06) 52%,
      rgba(255,154,77,0.22) 84%,
      rgba(255,255,255,0.28) 100%);
    -webkit-mask: linear-gradient(#000 0 0) content-box, linear-gradient(#000 0 0);
    -webkit-mask-composite: xor;
    mask-composite: exclude;
  }}
  .glass-sheen {{
    position: absolute; inset: 0; pointer-events: none; border-radius: inherit;
    background: linear-gradient(112deg, transparent 34%, rgba(255,255,255,0.10) 48%, rgba(255,255,255,0.02) 55%, transparent 66%);
  }}
  .inner {{
    position: relative; z-index: 1; height: 100%; width: 100%;
    border-radius: 16px;
    background: rgba(6, 9, 14, 0.48);
    border: 1px solid rgba(255, 255, 255, 0.065);
    padding: 12px 14px;
  }}

  /* Layout grid (960 x 540 exact) */
  #shell {{
    position: relative; z-index: 2;
    display: flex; flex-direction: column; gap: 10px;
    width: 960px; height: 540px; padding: 14px 16px;
  }}

  /* Top Floating Transport Capsule */
  #topbar {{
    height: 48px; border-radius: 24px; padding: 0 16px;
    display: flex; align-items: center; justify-content: space-between;
    background: linear-gradient(180deg, rgba(255,255,255,0.12) 0%, rgba(18,24,34,0.62) 55%, rgba(10,13,20,0.72) 100%);
  }}
  .brand {{ display: flex; align-items: center; gap: 10px; }}
  .brand-mark {{
    width: 28px; height: 28px; border-radius: 10px;
    background: linear-gradient(145deg, rgba(255,154,77,0.92), rgba(220,76,102,0.88));
    display: flex; align-items: center; justify-content: center;
    box-shadow: inset 0 1px 1px rgba(255,255,255,0.6), 0 4px 12px rgba(255,142,62,0.3);
  }}
  .brand-title {{ font-size: 14px; font-weight: 700; letter-spacing: -0.02em; }}
  .ver-pill {{
    font-size: 10px; font-weight: 600; color: var(--cyan);
    padding: 2px 7px; border-radius: 999px;
    background: rgba(100,210,255,0.12); border: 1px solid rgba(100,210,255,0.28);
  }}
  .transport-meta {{
    display: flex; align-items: center; gap: 10px;
    font-family: var(--mono); font-size: 11px; font-variant-numeric: tabular-nums;
  }}
  .t-chip {{
    padding: 4px 9px; border-radius: 12px;
    background: rgba(255,255,255,0.055); border: 1px solid rgba(255,255,255,0.09);
    color: var(--ink-dim);
  }}
  .t-chip strong {{ color: var(--ink); font-weight: 600; }}
  .sec-pill {{
    min-width: 72px; text-align: center;
    font-family: var(--font); font-size: 10.5px; font-weight: 700; letter-spacing: 0.08em;
    padding: 4px 10px; border-radius: 999px;
    background: rgba(100,210,255,0.16); border: 1px solid rgba(100,210,255,0.36); color: var(--cyan);
  }}
  .sec-pill.drop {{
    background: rgba(255,154,77,0.20); border-color: rgba(255,154,77,0.55); color: #FFB374;
  }}

  /* Middle row */
  #mid {{ display: flex; gap: 10px; height: 314px; }}
  #spec-panel {{ flex: 1; }}
  #ears-panel {{ width: 292px; }}

  .panel-head {{
    display: flex; align-items: center; justify-content: space-between;
    margin-bottom: 8px;
  }}
  .panel-title {{ font-size: 11.5px; font-weight: 600; color: var(--ink); letter-spacing: 0.01em; }}
  .ev-tag {{
    font-family: var(--mono); font-size: 9.5px; font-weight: 600;
    padding: 2px 6px; border-radius: 6px;
    background: rgba(48, 209, 88, 0.14); border: 1px solid rgba(48, 209, 88, 0.35); color: #67E48A;
  }}
  .ev-tag.amber {{
    background: rgba(255, 154, 77, 0.14); border-color: rgba(255, 154, 77, 0.4); color: #FFB374;
  }}
  .ev-tag.cyan {{
    background: rgba(100, 210, 255, 0.13); border-color: rgba(100, 210, 255, 0.35); color: #8CE0FF;
  }}

  #dsp-canvas {{
    display: block; width: 586px; height: 242px; border-radius: 10px;
  }}
  .spec-foot {{
    display: flex; justify-content: space-between; margin-top: 6px;
    font-family: var(--mono); font-size: 9.5px; color: var(--ink-muted); font-variant-numeric: tabular-nums;
  }}

  /* Right panel: AI Ears */
  .ears-top {{
    display: flex; align-items: center; gap: 10px; margin-bottom: 8px;
  }}
  #lufs-canvas {{ display: block; width: 108px; height: 108px; flex-shrink: 0; }}
  .ears-metrics {{ display: flex; flex-direction: column; gap: 6px; flex: 1; }}
  .metric-row {{
    display: flex; flex-direction: column; gap: 2px;
    padding: 5px 8px; border-radius: 10px;
    background: rgba(255,255,255,0.035); border: 1px solid rgba(255,255,255,0.06);
  }}
  .metric-label {{ font-size: 9.5px; color: var(--ink-dim); display: flex; justify-content: space-between; }}
  .metric-val {{ font-family: var(--mono); font-size: 13px; font-weight: 700; font-variant-numeric: tabular-nums; }}
  .bar-track {{ height: 4px; border-radius: 99px; background: rgba(255,255,255,0.09); overflow: hidden; margin-top: 2px; }}
  .bar-fill {{ height: 100%; border-radius: 99px; background: linear-gradient(90deg, var(--cyan), var(--amber)); }}

  .gonio-box {{
    display: flex; align-items: center; gap: 10px;
    padding: 8px 9px; border-radius: 12px;
    background: rgba(255,255,255,0.03); border: 1px solid rgba(255,255,255,0.065);
    margin-bottom: 7px;
  }}
  #gonio-canvas {{ width: 92px; height: 92px; flex-shrink: 0; border-radius: 10px; }}
  .gonio-stats {{ display: flex; flex-direction: column; gap: 4px; flex: 1; font-size: 10px; }}
  .gs-row {{ display: flex; justify-content: space-between; color: var(--ink-dim); font-variant-numeric: tabular-nums; }}
  .gs-row strong {{ font-family: var(--mono); color: var(--ink); font-size: 10.5px; }}
  .clash-line {{
    padding: 6px 8px; border-radius: 10px;
    font-size: 10px; line-height: 1.3;
    background: rgba(255,154,77,0.10); border: 1px solid rgba(255,154,77,0.28); color: #FFD0A6;
    font-family: var(--mono);
  }}

  /* Bottom row: 3 subsystem cards */
  #bottom {{ display: flex; gap: 10px; height: 130px; }}
  .sub-card {{ flex: 1; border-radius: 22px; padding: 7px; }}
  .sub-card .inner {{ border-radius: 15px; padding: 9px 11px; display: flex; flex-direction: column; justify-content: space-between; }}
  .sub-foot {{ font-family: var(--mono); font-size: 9.5px; color: var(--ink-dim); display: flex; justify-content: space-between; font-variant-numeric: tabular-nums; }}
  .sub-foot strong {{ color: var(--ink); }}

  #midi-canvas, #eq-canvas {{ display: block; width: 100%; height: 56px; border-radius: 8px; }}

  .critic-log {{
    display: flex; flex-direction: column; gap: 2.5px;
    font-size: 10px; line-height: 1.2;
  }}
  .c-row {{
    display: flex; align-items: center; justify-content: space-between; gap: 6px;
    padding: 2.5px 7px; border-radius: 6px;
    background: rgba(255,255,255,0.03); border: 1px solid rgba(255,255,255,0.05);
    color: var(--ink-dim); font-family: "Cascadia Code", monospace; font-size: 9.0px;
  }}
  .c-row.active {{
    background: rgba(255,154,77,0.14); border-color: rgba(255,154,77,0.42); color: #FFE1C6;
  }}
  .c-row.done {{
    background: rgba(48,209,88,0.12); border-color: rgba(48,209,88,0.34); color: #C2F7CF;
  }}
</style>
</head>
<body>
<!-- Optical refraction filter approximating Apple Liquid Glass edge lensing -->
<svg width="0" height="0" style="position:absolute">
  <defs>
    <filter id="liquid-lens" x="-10%" y="-10%" width="120%" height="120%">
      <feTurbulence type="fractalNoise" baseFrequency="0.008 0.012" numOctaves="2" seed="7" result="noise"/>
      <feGaussianBlur in="noise" stdDeviation="2.5" result="smoothNoise"/>
      <feDisplacementMap in="SourceGraphic" in2="smoothNoise" scale="8" xChannelSelector="R" yChannelSelector="G"/>
    </filter>
  </defs>
</svg>

<div id="stage">
  <div id="orb-a" class="orb orb-amber"></div>
  <div id="orb-b" class="orb orb-cyan"></div>
  <div id="orb-c" class="orb orb-core"></div>

  <svg class="bg-arcs" viewBox="0 0 960 540" fill="none">
    <path d="M-40 430 Q 240 160 560 280 T 1010 110" stroke="url(#g1)" stroke-width="1.4"/>
    <path d="M-40 470 Q 280 230 580 330 T 1010 175" stroke="url(#g2)" stroke-width="1.0"/>
    <path d="M120 -20 Q 430 220 790 120" stroke="url(#g1)" stroke-width="0.9" opacity="0.5"/>
    <defs>
      <linearGradient id="g1" x1="0" y1="0" x2="960" y2="540">
        <stop offset="0%" stop-color="#FF9A4D" stop-opacity="0.7"/>
        <stop offset="55%" stop-color="#64D2FF" stop-opacity="0.45"/>
        <stop offset="100%" stop-color="#FFFFFF" stop-opacity="0.1"/>
      </linearGradient>
      <linearGradient id="g2" x1="960" y1="0" x2="0" y2="540">
        <stop offset="0%" stop-color="#64D2FF" stop-opacity="0.5"/>
        <stop offset="100%" stop-color="#FF9A4D" stop-opacity="0.25"/>
      </linearGradient>
    </defs>
  </svg>

  <div id="shell">
    <!-- Top Floating Glass Pill -->
    <div id="topbar" class="glass">
      <div class="glass-sheen" id="sheen-top"></div>
      <div class="brand" style="position:relative;z-index:1;">
        <div class="brand-mark">
          <svg width="16" height="16" viewBox="0 0 16 16" fill="none">
            <rect x="2" y="6" width="2" height="4" rx="1" fill="#fff"/>
            <rect x="5.5" y="3" width="2" height="10" rx="1" fill="#fff"/>
            <rect x="9" y="5" width="2" height="6" rx="1" fill="#fff"/>
            <rect x="12.5" y="2" width="2" height="12" rx="1" fill="#fff"/>
          </svg>
        </div>
        <span class="brand-title">Ultimate Ableton MCP</span>
        <span class="ver-pill">v0.2.0</span>
      </div>
      <div class="transport-meta" style="position:relative;z-index:1;">
        <div class="t-chip">POS <strong id="pos-txt">01.1.0</strong></div>
        <div class="t-chip"><strong>124</strong> BPM</div>
        <div class="t-chip">WASAPI <strong>48kHz</strong></div>
        <div id="sec-pill" class="sec-pill">INTRO</div>
      </div>
    </div>

    <!-- Middle Row -->
    <div id="mid">
      <!-- Primary Spectrogram & Waveform Glass Panel -->
      <div id="spec-panel" class="glass">
        <div class="glass-sheen" id="sheen-spec"></div>
        <div class="inner">
          <div class="panel-head">
            <span class="panel-title">Live Signal &amp; Log-Frequency Spectrogram (20 Hz - 20 kHz)</span>
            <span id="jump-badge" class="ev-tag cyan">BAR 1-2 INTRO</span>
          </div>
          <canvas id="dsp-canvas" width="1172" height="484"></canvas>
          <div class="spec-foot">
            <span>4-bar synthetic phrase (pad, kick, bass, offbeat hat)</span>
            <span id="bar-rms-txt">RMS: -- dB</span>
          </div>
        </div>
      </div>

      <!-- Right AI Ears Telemetry Panel -->
      <div id="ears-panel" class="glass">
        <div class="glass-sheen" id="sheen-ears"></div>
        <div class="inner">
          <div class="panel-head">
            <span class="panel-title">5-Layer AI Ears</span>
            <span class="ev-tag">[MEASURED]</span>
          </div>
          <div class="ears-top">
            <canvas id="lufs-canvas" width="216" height="216"></canvas>
            <div class="ears-metrics">
              <div class="metric-row">
                <div class="metric-label"><span>True Peak</span><span>dBTP</span></div>
                <div class="metric-val" id="tp-val">--</div>
                <div class="bar-track"><div class="bar-fill" id="tp-bar" style="width:65%"></div></div>
              </div>
              <div class="metric-row">
                <div class="metric-label"><span>Crest Factor</span><span>dB</span></div>
                <div class="metric-val" id="crest-val">--</div>
                <div class="bar-track"><div class="bar-fill" id="crest-bar" style="width:55%"></div></div>
              </div>
            </div>
          </div>
          <div class="gonio-box">
            <canvas id="gonio-canvas" width="184" height="184"></canvas>
            <div class="gonio-stats">
              <div class="gs-row"><span>Sub &lt;150Hz</span><strong id="sub-val">--</strong></div>
              <div class="gs-row"><span>Phase Corr</span><strong id="corr-val">--</strong></div>
              <div class="gs-row"><span>Width</span><strong id="width-val">--</strong></div>
              <div class="gs-row"><span>Centroid</span><strong id="cent-val">--</strong></div>
            </div>
          </div>
          <div class="clash-line" id="clash-line">Scanning Bark/ERB masking...</div>
        </div>
      </div>
    </div>

    <!-- Bottom Row: 3 Concentric Glass Subsystem Cards -->
    <div id="bottom">
      <div class="glass sub-card">
        <div class="inner">
          <div class="panel-head" style="margin-bottom:4px;">
            <span class="panel-title">MIDI &amp; Concurrency</span>
            <span class="ev-tag cyan" id="rev-tag">rev #042</span>
          </div>
          <canvas id="midi-canvas" width="560" height="112"></canvas>
          <div class="sub-foot"><span>expected_rev guard</span><strong>4 tracks synced</strong></div>
        </div>
      </div>

      <div class="glass sub-card">
        <div class="inner">
          <div class="panel-head" style="margin-bottom:4px;">
            <span class="panel-title">LOM Control &amp; EQ Eight</span>
            <span class="ev-tag amber">Serum 2 · 541p</span>
          </div>
          <canvas id="eq-canvas" width="560" height="112"></canvas>
          <div class="sub-foot"><span>Drums -&gt; Bass SC</span><strong id="eq-readout">Flat 0.0 dB</strong></div>
        </div>
      </div>

      <div class="glass sub-card">
        <div class="inner">
          <div class="panel-head" style="margin-bottom:4px;">
            <span class="panel-title">Mix Critic Loop</span>
            <span class="ev-tag" id="critic-badge">READY</span>
          </div>
          <div class="critic-log">
            <div class="c-row" id="c1"><span>01 Measure BS.1770-4</span><span>OK</span></div>
            <div class="c-row" id="c2"><span>02 Bark mask detect</span><span id="c2-st">WAIT</span></div>
            <div class="c-row" id="c3"><span id="c3-lbl">03 EQ dip -2.5 dB</span><span id="c3-st">WAIT</span></div>
          </div>
          <div class="sub-foot"><span>protected_tracks: [Vocal]</span><strong id="critic-st">Pass 1/1</strong></div>
        </div>
      </div>
    </div>
  </div>
</div>

<script>
const DATA = {data_json};
const SPEC_IMG = new Image();
SPEC_IMG.src = DATA.spectrogram_png_uri;

function clamp(v, lo, hi) {{ return Math.max(lo, Math.min(hi, v)); }}
function lerp(a, b, t) {{ return a + (b - a) * t; }}

window.__ready = new Promise((resolve) => {{
  if (SPEC_IMG.complete) resolve(true);
  else SPEC_IMG.onload = () => resolve(true);
}});

window.__setFrame = function(frameIdx, totalFrames) {{
  const p = frameIdx / totalFrames; // [0, 1) seamless periodic loop
  const theta = p * Math.PI * 2.0;

  // Ambient studio lights drift on seamless 2pi orbit behind glass.
  document.getElementById("orb-a").style.transform =
    `translate(${{(Math.sin(theta) * 28).toFixed(1)}}px, ${{(Math.cos(theta) * 18).toFixed(1)}}px)`;
  document.getElementById("orb-b").style.transform =
    `translate(${{(Math.cos(theta) * -26).toFixed(1)}}px, ${{(Math.sin(theta) * 20).toFixed(1)}}px)`;
  document.getElementById("orb-c").style.transform =
    `translate(${{(Math.sin(theta * 2) * 32).toFixed(1)}}px, ${{(Math.cos(theta) * -14).toFixed(1)}}px)`;

  // Subtle moving specular glint across glass bezels.
  const sx = -40 + p * 80;
  document.getElementById("sheen-top").style.transform = `translateX(${{sx.toFixed(1)}}%)`;
  document.getElementById("sheen-spec").style.transform = `translateX(${{(sx * 0.7).toFixed(1)}}%)`;
  document.getElementById("sheen-ears").style.transform = `translateX(${{(-sx * 0.5).toFixed(1)}}%)`;

  // Playhead & transport
  const totalBeats = 16.0;
  const beatPos = p * totalBeats;
  const bar = Math.floor(beatPos / 4) + 1;
  const beat = Math.floor(beatPos % 4) + 1;
  const sub = Math.floor((beatPos % 1) * 4);
  document.getElementById("pos-txt").textContent =
    `${{String(bar).padStart(2,"0")}}.${{beat}}.${{sub}}`;

  const isDrop = beatPos >= 8.0;
  const secPill = document.getElementById("sec-pill");
  secPill.textContent = isDrop ? "DROP" : "INTRO";
  secPill.classList.toggle("drop", isDrop);

  const jumpBadge = document.getElementById("jump-badge");
  if (beatPos >= 7.6) {{
    jumpBadge.textContent = `DROP +${{DATA.jump_db.toFixed(2)}} dB (bar 2->3)`;
    jumpBadge.className = "ev-tag amber";
  }} else {{
    jumpBadge.textContent = "BAR 1-2 INTRO";
    jumpBadge.className = "ev-tag cyan";
  }}
  const barIdx = clamp(bar - 1, 0, DATA.bars_rms_db.length - 1);
  document.getElementById("bar-rms-txt").textContent =
    `Bar ${{bar}} RMS: ${{DATA.bars_rms_db[barIdx].toFixed(2)}} dB`;

  // DSP Canvas (Waveform + Spectrogram + Playhead + Mud Region)
  const dc = document.getElementById("dsp-canvas");
  const dctx = dc.getContext("2d");
  const W = dc.width, H = dc.height;
  dctx.clearRect(0, 0, W, H);

  const waveH = 128;
  const gap = 14;
  const specY = waveH + gap;
  const specH = H - specY - 28;
  const padL = 56, padR = 82;
  const plotW = W - padL - padR;
  const playX = padL + p * plotW;

  // Waveform box
  dctx.fillStyle = "rgba(8, 12, 19, 0.72)";
  dctx.fillRect(padL, 0, plotW, waveH);
  dctx.strokeStyle = "rgba(255,255,255,0.08)";
  dctx.lineWidth = 2;
  dctx.strokeRect(padL, 0, plotW, waveH);

  // Centerline & bar grid
  dctx.strokeStyle = "rgba(255,255,255,0.09)";
  dctx.beginPath();
  dctx.moveTo(padL, waveH / 2);
  dctx.lineTo(padL + plotW, waveH / 2);
  dctx.stroke();

  const bins = DATA.waveform_min.length;
  const bw = plotW / bins;
  for (let i = 0; i < bins; i++) {{
    const x = padL + i * bw;
    const y1 = waveH / 2 - DATA.waveform_max[i] * (waveH * 0.44);
    const y2 = waveH / 2 - DATA.waveform_min[i] * (waveH * 0.44);
    const played = x <= playX;
    if (played) {{
      dctx.fillStyle = i >= bins / 2 ? "#FF9A4D" : "#64D2FF";
    }} else {{
      dctx.fillStyle = "rgba(152, 163, 179, 0.30)";
    }}
    dctx.fillRect(x, y1, Math.max(2, bw * 0.72), Math.max(2, y2 - y1));
  }}

  // Spectrogram box
  dctx.fillStyle = "#06080E";
  dctx.fillRect(padL, specY, plotW, specH);
  dctx.save();
  dctx.drawImage(SPEC_IMG, padL, specY, plotW, specH);
  // Subtle veil over unplayed future portion
  dctx.fillStyle = "rgba(5, 8, 14, 0.50)";
  dctx.fillRect(playX, specY, Math.max(0, padL + plotW - playX), specH);
  dctx.restore();

  // Masking callout band from REAL detect_stem_masking() result
  const clash = DATA.top_clash;
  const clashLo = clash ? clash.range_hz[0] : 250;
  const clashHi = clash ? clash.range_hz[1] : 500;
  const clashCenter = clash ? clash.center_hz : 354;
  document.getElementById("c3-lbl").textContent = `03 EQ ${{clashCenter}} Hz -2.5 dB`;

  const logMin = Math.log10(20), logMax = Math.log10(20000);
  const yFreq = (f) => specY + specH * (1 - (Math.log10(f) - logMin) / (logMax - logMin));
  const showMask = beatPos >= 8.0;
  const yTop = yFreq(clashHi), yBot = yFreq(clashLo);
  if (showMask) {{
    const alpha = clamp((beatPos - 8.0) / 1.0, 0, 1) * (beatPos >= 12.0 ? 0.55 : 1.0);
    dctx.fillStyle = beatPos >= 12.0
      ? `rgba(48, 209, 88, ${{(0.15 * alpha).toFixed(3)}})`
      : `rgba(255, 154, 77, ${{(0.19 * alpha).toFixed(3)}})`;
    dctx.fillRect(padL + plotW * 0.5, yTop, plotW * 0.5, yBot - yTop);
    dctx.strokeStyle = beatPos >= 12.0 ? "rgba(103,228,138,0.82)" : "rgba(255,179,116,0.88)";
    dctx.lineWidth = 2;
    dctx.setLineDash([6, 4]);
    dctx.strokeRect(padL + plotW * 0.5, yTop, plotW * 0.5, yBot - yTop);
    dctx.setLineDash([]);
  }}

  // Bar dividers & labels
  dctx.font = "600 18px 'Cascadia Code', monospace";
  dctx.strokeStyle = "rgba(255,255,255,0.16)";
  dctx.lineWidth = 1.5;
  for (let b = 0; b <= 4; b++) {{
    const bx = padL + (b / 4) * plotW;
    dctx.beginPath();
    dctx.moveTo(bx, 0);
    dctx.lineTo(bx, specY + specH);
    dctx.stroke();
    if (b < 4) {{
      dctx.fillStyle = "rgba(245,247,250,0.65)";
      dctx.fillText(`BAR ${{b + 1}}`, bx + 10, specY + specH + 22);
    }}
  }}

  // Y axis frequency ticks
  dctx.fillStyle = "rgba(152,163,179,0.82)";
  dctx.textAlign = "right";
  for (const [f, lbl] of [[10000,"10k"],[1000,"1k"],[clashCenter,`${{clashCenter}}`],[60,"60"]]) {{
    const yy = yFreq(f);
    dctx.fillText(lbl, padL - 8, yy + 6);
  }}
  dctx.fillText("+1", padL - 8, 18);
  dctx.fillText("0", padL - 8, waveH / 2 + 6);
  dctx.fillText("-1", padL - 8, waveH - 4);
  dctx.textAlign = "left";

  // Colorbar on right
  const cbX = padL + plotW + 14, cbW = 14;
  const cg = dctx.createLinearGradient(0, specY, 0, specY + specH);
  cg.addColorStop(0.00, "#FFF5DC");
  cg.addColorStop(0.18, "#FFAE52");
  cg.addColorStop(0.42, "#E0563E");
  cg.addColorStop(0.68, "#7A2260");
  cg.addColorStop(1.00, "#0A0C16");
  dctx.fillStyle = cg;
  dctx.fillRect(cbX, specY, cbW, specH);
  dctx.fillStyle = "rgba(152,163,179,0.88)";
  dctx.font = "600 16px 'Cascadia Code', monospace";
  dctx.fillText("0 dB", cbX + 20, specY + 14);
  dctx.fillText("-35", cbX + 20, specY + specH * 0.5);
  dctx.fillText("-70", cbX + 20, specY + specH - 2);

  dctx.strokeStyle = "rgba(255,255,255,0.12)";
  dctx.lineWidth = 2;
  dctx.strokeRect(padL, specY, plotW, specH);

  // Specular Playhead Beam (drawn BEFORE floating masking pill so text stays razor sharp)
  const pg = dctx.createLinearGradient(playX - 18, 0, playX + 6, 0);
  pg.addColorStop(0, "rgba(255, 255, 255, 0)");
  pg.addColorStop(0.85, isDrop ? "rgba(255, 154, 77, 0.34)" : "rgba(100, 210, 255, 0.30)");
  pg.addColorStop(1, "rgba(255, 255, 255, 0)");
  dctx.fillStyle = pg;
  dctx.fillRect(playX - 18, 0, 24, specY + specH);

  dctx.strokeStyle = "#FFFFFF";
  dctx.lineWidth = 3;
  dctx.beginPath();
  dctx.moveTo(playX, 0);
  dctx.lineTo(playX, specY + specH);
  dctx.stroke();

  if (showMask) {{
    const maskText = beatPos >= 12.0
      ? `${{clashCenter}} Hz cleared (-2.5 dB)`
      : `masking ${{clashLo}}-${{clashHi}} Hz`;
    dctx.font = "600 17px 'Cascadia Code', monospace";
    const tw = dctx.measureText(maskText).width;
    const lx = padL + plotW * 0.5 + 10;
    const ly = yTop - 32;
    dctx.fillStyle = "rgba(6, 10, 16, 0.86)";
    dctx.beginPath();
    dctx.roundRect(lx, ly, tw + 18, 25, 8);
    dctx.fill();
    dctx.strokeStyle = beatPos >= 12.0 ? "rgba(103,228,138,0.65)" : "rgba(255,179,116,0.65)";
    dctx.lineWidth = 1.5;
    dctx.stroke();
    dctx.fillStyle = beatPos >= 12.0 ? "#A9F5BC" : "#FFD4AD";
    dctx.fillText(maskText, lx + 9, ly + 18);
  }}

  // Right panel: LUFS concentric gauge
  const liveLufs = DATA.frame_lufs_db[frameIdx];
  const livePeak = DATA.frame_peak_db[frameIdx];
  const liveSub = DATA.frame_sub_corr[frameIdx];

  const lc = document.getElementById("lufs-canvas");
  const lctx = lc.getContext("2d");
  lctx.clearRect(0, 0, 216, 216);
  const cx = 108, cy = 108, r = 84;
  lctx.strokeStyle = "rgba(255,255,255,0.10)";
  lctx.lineWidth = 14;
  lctx.lineCap = "round";
  lctx.beginPath();
  lctx.arc(cx, cy, r, Math.PI * 0.75, Math.PI * 2.25);
  lctx.stroke();

  const lufsNorm = clamp((liveLufs + 36) / 30, 0.05, 1.0);
  const lg = lctx.createLinearGradient(24, 180, 192, 30);
  lg.addColorStop(0, "#64D2FF");
  lg.addColorStop(0.6, "#FF9A4D");
  lg.addColorStop(1, "#FF6961");
  lctx.strokeStyle = lg;
  lctx.beginPath();
  lctx.arc(cx, cy, r, Math.PI * 0.75, Math.PI * (0.75 + 1.5 * lufsNorm));
  lctx.stroke();

  lctx.fillStyle = "#F5F7FA";
  lctx.font = "700 38px 'Cascadia Code', monospace";
  lctx.textAlign = "center";
  lctx.fillText(liveLufs.toFixed(1), cx, cy + 4);
  lctx.fillStyle = "#98A3B3";
  lctx.font = "600 18px 'Segoe UI', sans-serif";
  lctx.fillText("LUFS (mom)", cx, cy + 32);
  lctx.fillStyle = "#64D2FF";
  lctx.font = "600 15px 'Cascadia Code', monospace";
  lctx.fillText(`INT ${{DATA.analysis.lufs.toFixed(2)}}`, cx, cy + 68);

  document.getElementById("tp-val").textContent = `${{DATA.analysis.true_peak_db.toFixed(2)}}`;
  document.getElementById("crest-val").textContent = `${{DATA.analysis.crest_db.toFixed(2)}}`;
  document.getElementById("tp-bar").style.width = `${{clamp((livePeak + 24) / 24 * 100, 8, 96).toFixed(0)}}%`;
  document.getElementById("crest-bar").style.width = `${{clamp(DATA.analysis.crest_db / 20 * 100, 15, 95).toFixed(0)}}%`;
  document.getElementById("sub-val").textContent = isDrop ? ((liveSub >= 0 ? "+" : "") + liveSub.toFixed(2)) : "quiet";
  document.getElementById("corr-val").textContent = (DATA.analysis.phase_correlation >= 0 ? "+" : "") + DATA.analysis.phase_correlation.toFixed(2);
  document.getElementById("width-val").textContent = DATA.analysis.stereo_width.toFixed(2);
  document.getElementById("cent-val").textContent = `${{Math.round(DATA.analysis.spectral_centroid_hz)}}Hz`;

  // Goniometer
  const gc = document.getElementById("gonio-canvas");
  const gctx = gc.getContext("2d");
  gctx.clearRect(0, 0, 184, 184);
  gctx.fillStyle = "rgba(8,12,18,0.8)";
  gctx.fillRect(0, 0, 184, 184);
  gctx.strokeStyle = "rgba(255,255,255,0.12)";
  gctx.lineWidth = 1.5;
  gctx.beginPath();
  gctx.moveTo(92, 12); gctx.lineTo(92, 172);
  gctx.moveTo(12, 92); gctx.lineTo(172, 92);
  gctx.moveTo(22, 22); gctx.lineTo(162, 162);
  gctx.moveTo(162, 22); gctx.lineTo(22, 162);
  gctx.stroke();

  const sliceIdx = Math.floor(p * DATA.gonio_slices.length) % DATA.gonio_slices.length;
  const pts = DATA.gonio_slices[sliceIdx];
  gctx.fillStyle = isDrop ? "rgba(255,154,77,0.80)" : "rgba(100,210,255,0.80)";
  for (let i = 0; i < pts.length; i++) {{
    const l = pts[i][0], rv = pts[i][1];
    // Rotate 45 deg so mono lies vertical
    const mx = 92 + (l - rv) * 62;
    const my = 92 - (l + rv) * 52;
    gctx.fillRect(mx - 2, my - 2, 4, 4);
  }}
  gctx.fillStyle = "rgba(152,163,179,0.75)";
  gctx.font = "600 14px 'Cascadia Code', monospace";
  gctx.fillText("L", 16, 26); gctx.fillText("R", 156, 26);

  const clashEl = document.getElementById("clash-line");
  if (clash) {{
    clashEl.textContent = beatPos >= 12.0
      ? `Resolved: ${{clash.stems.join(" vs ")}} @ ${{clashCenter}} Hz`
      : `Clash: ${{clash.stems.join(" vs ")}} (${{clashLo}}-${{clashHi}} Hz)`;
  }} else {{
    clashEl.textContent = "No severe Bark/ERB masking detected";
  }}

  // Bottom 1: MIDI Piano Roll
  const mc = document.getElementById("midi-canvas");
  const mctx = mc.getContext("2d");
  mctx.clearRect(0, 0, 560, 112);
  mctx.fillStyle = "rgba(8,12,18,0.6)";
  mctx.fillRect(0, 0, 560, 112);
  const rowColors = ["#FF9A4D", "#64D2FF", "#FFD60A", "#BF5AF2"];
  for (let rIdx = 0; rIdx < 4; rIdx++) {{
    mctx.fillStyle = "rgba(255,255,255,0.03)";
    if (rIdx % 2 === 0) mctx.fillRect(0, rIdx * 28, 560, 28);
  }}
  for (const [row, sb, db] of DATA.midi_notes) {{
    const x = (sb / 16.0) * 560;
    const w = Math.max(8, (db / 16.0) * 560 - 2);
    const active = beatPos >= sb && beatPos < sb + db;
    mctx.fillStyle = active ? "#FFFFFF" : rowColors[row];
    mctx.globalAlpha = active ? 1.0 : 0.55;
    mctx.beginPath();
    mctx.roundRect(x + 1, row * 28 + 6, w, 16, 4);
    mctx.fill();
  }}
  mctx.globalAlpha = 1.0;
  mctx.strokeStyle = "#FFFFFF";
  mctx.lineWidth = 2.5;
  mctx.beginPath();
  mctx.moveTo(p * 560, 0); mctx.lineTo(p * 560, 112);
  mctx.stroke();
  document.getElementById("rev-tag").textContent = beatPos >= 12.0 ? "rev #043" : "rev #042";

  // Bottom 2: Animated EQ Eight curve (smooth dip at 220 Hz when Critic triggers)
  const dipAmount = beatPos < 10.5 ? 0 : (beatPos < 12.5 ? lerp(0, 1, (beatPos - 10.5) / 2.0) : 1.0);
  const ec = document.getElementById("eq-canvas");
  const ectx = ec.getContext("2d");
  ectx.clearRect(0, 0, 560, 112);
  ectx.fillStyle = "rgba(8,12,18,0.6)";
  ectx.fillRect(0, 0, 560, 112);
  ectx.strokeStyle = "rgba(255,255,255,0.10)";
  ectx.lineWidth = 1.5;
  ectx.beginPath(); ectx.moveTo(0, 56); ectx.lineTo(560, 56); ectx.stroke();

  const notchU = clamp((Math.log10(clashCenter) - logMin) / (logMax - logMin), 0.15, 0.85);
  ectx.beginPath();
  for (let x = 0; x <= 560; x += 4) {{
    const u = x / 560;
    const bell = Math.exp(-Math.pow((u - notchU) / 0.11, 2));
    const shelf = 1 / (1 + Math.exp(-(u - 0.78) * 14));
    const y = 56 + dipAmount * (30 * bell - 10 * shelf);
    if (x === 0) ectx.moveTo(x, y); else ectx.lineTo(x, y);
  }}
  ectx.strokeStyle = dipAmount > 0.1 ? "#FF9A4D" : "#64D2FF";
  ectx.lineWidth = 3.5;
  ectx.stroke();
  ectx.lineTo(560, 112); ectx.lineTo(0, 112); ectx.closePath();
  const eg = ectx.createLinearGradient(0, 30, 0, 112);
  eg.addColorStop(0, dipAmount > 0.1 ? "rgba(255,154,77,0.28)" : "rgba(100,210,255,0.20)");
  eg.addColorStop(1, "rgba(0,0,0,0)");
  ectx.fillStyle = eg;
  ectx.fill();
  // Active node
  ectx.fillStyle = "#FFFFFF";
  ectx.beginPath();
  ectx.arc(560 * notchU, 56 + dipAmount * 30, 6, 0, Math.PI * 2);
  ectx.fill();
  document.getElementById("eq-readout").textContent =
    dipAmount > 0.05 ? `${{clashCenter}}Hz -${{(2.5 * dipAmount).toFixed(1)}} dB` : "Flat 0.0 dB";

  // Bottom 3: Critic Loop states
  const c1 = document.getElementById("c1");
  const c2 = document.getElementById("c2");
  const c3 = document.getElementById("c3");
  const cb = document.getElementById("critic-badge");
  c1.className = "c-row done";
  if (beatPos < 8.0) {{
    c2.className = "c-row"; document.getElementById("c2-st").textContent = "SCAN";
    c3.className = "c-row"; document.getElementById("c3-st").textContent = "WAIT";
    cb.textContent = "LISTEN"; cb.className = "ev-tag cyan";
  }} else if (beatPos < 11.5) {{
    c2.className = "c-row active"; document.getElementById("c2-st").textContent = "CLASH";
    c3.className = "c-row"; document.getElementById("c3-st").textContent = "PLAN";
    cb.textContent = "REPAIR"; cb.className = "ev-tag amber";
  }} else {{
    c2.className = "c-row done"; document.getElementById("c2-st").textContent = "FIXED";
    c3.className = "c-row done"; document.getElementById("c3-st").textContent = "APPLY";
    cb.textContent = "VERIFIED"; cb.className = "ev-tag";
  }}
}};
</script>
</body>
</html>"""


def _build_social_html(payload: dict[str, Any]) -> str:
    data_json = json.dumps(payload)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: 1280px; height: 640px; overflow: hidden;
    background: #05070B;
    font-family: "Segoe UI", -apple-system, BlinkMacSystemFont, "SF Pro Display", sans-serif;
    color: #F5F7FA;
    -webkit-font-smoothing: antialiased;
  }}
  #stage {{
    position: relative; width: 1280px; height: 640px; overflow: hidden;
    background: radial-gradient(circle at 15% 18%, #161F31 0%, #070A10 55%, #040508 100%);
  }}
  .orb {{ position: absolute; border-radius: 50%; filter: blur(78px); pointer-events: none; }}
  .o1 {{ width: 520px; height: 520px; left: -120px; top: -140px; background: radial-gradient(circle, rgba(255,146,66,0.42), rgba(210,70,96,0.16) 52%, transparent 74%); }}
  .o2 {{ width: 560px; height: 560px; right: -120px; bottom: -160px; background: radial-gradient(circle, rgba(84,198,255,0.34), rgba(40,98,190,0.18) 52%, transparent 74%); }}
  .o3 {{ width: 420px; height: 320px; left: 520px; top: 150px; background: radial-gradient(circle, rgba(168,72,128,0.22), transparent 72%); }}

  .glass {{
    position: relative;
    background: linear-gradient(148deg, rgba(255,255,255,0.13) 0%, rgba(16,22,32,0.58) 38%, rgba(8,11,17,0.72) 100%);
    backdrop-filter: url(#liquid-lens) blur(24px) saturate(170%);
    border-radius: 30px; padding: 12px;
    box-shadow:
      0 30px 70px rgba(0,0,0,0.58),
      inset 0 1px 0 rgba(255,255,255,0.42),
      inset 1px 0 0 rgba(100,210,255,0.20),
      inset -1px 0 0 rgba(255,154,77,0.20),
      inset 0 -1px 0 rgba(255,255,255,0.08);
  }}
  .glass::before {{
    content: ""; position: absolute; inset: 0; border-radius: inherit; padding: 1px; pointer-events: none;
    background: linear-gradient(140deg, rgba(255,255,255,0.52), rgba(100,210,255,0.22) 30%, rgba(255,255,255,0.06) 58%, rgba(255,154,77,0.26));
    -webkit-mask: linear-gradient(#000 0 0) content-box, linear-gradient(#000 0 0);
    -webkit-mask-composite: xor; mask-composite: exclude;
  }}
  .inner {{
    border-radius: 18px;
    background: rgba(6,9,14,0.54);
    border: 1px solid rgba(255,255,255,0.07);
    padding: 18px;
  }}
  .layout {{
    position: relative; z-index: 2;
    display: flex; align-items: center; justify-content: space-between;
    width: 1280px; height: 640px; padding: 54px 58px; gap: 40px;
  }}
  .left {{ width: 520px; display: flex; flex-direction: column; gap: 22px; }}
  .brand-row {{ display: flex; align-items: center; gap: 14px; }}
  .mark {{
    width: 48px; height: 48px; border-radius: 16px;
    background: linear-gradient(145deg, rgba(255,154,77,0.95), rgba(220,76,102,0.9));
    display: flex; align-items: center; justify-content: center;
    box-shadow: inset 0 1px 2px rgba(255,255,255,0.65), 0 10px 26px rgba(255,142,62,0.34);
  }}
  .ver {{
    font-family: "Cascadia Code", monospace; font-size: 14px; font-weight: 600; color: #64D2FF;
    padding: 5px 12px; border-radius: 999px;
    background: rgba(100,210,255,0.12); border: 1px solid rgba(100,210,255,0.34);
  }}
  h1 {{ font-size: 62px; font-weight: 800; line-height: 1.03; letter-spacing: -0.035em; }}
  .sub {{ font-size: 21px; line-height: 1.42; color: #B4BECB; font-weight: 400; }}
  .pills {{ display: flex; flex-wrap: wrap; gap: 10px; margin-top: 6px; }}
  .pill {{
    font-family: "Cascadia Code", monospace; font-size: 13px; font-weight: 600;
    padding: 7px 14px; border-radius: 999px;
    background: rgba(255,255,255,0.06); border: 1px solid rgba(255,255,255,0.14); color: #E8EEF6;
  }}
  .pill.accent {{ background: rgba(255,154,77,0.14); border-color: rgba(255,154,77,0.42); color: #FFC08A; }}

  .right {{ width: 610px; position: relative; }}
  #spec {{ width: 100%; height: 224px; border-radius: 12px; display: block; }}
  .row-stat {{
    display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px; margin-top: 14px;
  }}
  .scard {{
    border-radius: 14px; padding: 12px 14px;
    background: rgba(255,255,255,0.045); border: 1px solid rgba(255,255,255,0.08);
  }}
  .scard .lbl {{ font-size: 11px; color: #98A3B3; margin-bottom: 4px; }}
  .scard .val {{ font-family: "Cascadia Code", monospace; font-size: 22px; font-weight: 700; color: #F5F7FA; }}
  .scard .val.amber {{ color: #FFB374; }}
  .scard .val.cyan {{ color: #7CD8FF; }}

  .float-badge {{
    position: absolute; right: -12px; top: -28px;
    border-radius: 20px; padding: 6px;
  }}
  .back-plane {{
    position: absolute; left: -24px; bottom: -26px; width: 320px; height: 180px;
    border-radius: 28px; opacity: 0.55; transform: rotate(-2.5deg);
    background: linear-gradient(140deg, rgba(100,210,255,0.12), rgba(15,20,30,0.42));
    border: 1px solid rgba(255,255,255,0.14);
    backdrop-filter: blur(18px);
    pointer-events: none;
  }}
  .float-badge .inner {{
    padding: 9px 14px; border-radius: 14px;
    font-family: "Cascadia Code", monospace; font-size: 12.5px; font-weight: 700; color: #7AE897;
  }}
</style>
</head>
<body>
<svg width="0" height="0" style="position:absolute">
  <defs>
    <filter id="liquid-lens" x="-10%" y="-10%" width="120%" height="120%">
      <feTurbulence type="fractalNoise" baseFrequency="0.007 0.011" numOctaves="2" seed="7" result="noise"/>
      <feGaussianBlur in="noise" stdDeviation="2.5" result="smoothNoise"/>
      <feDisplacementMap in="SourceGraphic" in2="smoothNoise" scale="9" xChannelSelector="R" yChannelSelector="G"/>
    </filter>
  </defs>
</svg>
<div id="stage">
  <div class="orb o1"></div>
  <div class="orb o2"></div>
  <div class="orb o3"></div>
  <svg style="position:absolute;inset:0;opacity:0.35" viewBox="0 0 1280 640" fill="none">
    <path d="M-40 510 Q 320 200 720 340 T 1320 130" stroke="url(#sg1)" stroke-width="1.8"/>
    <path d="M-40 560 Q 380 280 760 400 T 1320 210" stroke="url(#sg2)" stroke-width="1.2"/>
    <defs>
      <linearGradient id="sg1" x1="0" y1="0" x2="1280" y2="640">
        <stop offset="0%" stop-color="#FF9A4D" stop-opacity="0.75"/>
        <stop offset="55%" stop-color="#64D2FF" stop-opacity="0.5"/>
        <stop offset="100%" stop-color="#FFFFFF" stop-opacity="0.1"/>
      </linearGradient>
      <linearGradient id="sg2" x1="1280" y1="0" x2="0" y2="640">
        <stop offset="0%" stop-color="#64D2FF" stop-opacity="0.55"/>
        <stop offset="100%" stop-color="#FF9A4D" stop-opacity="0.25"/>
      </linearGradient>
    </defs>
  </svg>

  <div class="layout">
    <div class="left">
      <div class="brand-row">
        <div class="mark">
          <svg width="26" height="26" viewBox="0 0 16 16" fill="none">
            <rect x="2" y="6" width="2" height="4" rx="1" fill="#fff"/>
            <rect x="5.5" y="3" width="2" height="10" rx="1" fill="#fff"/>
            <rect x="9" y="5" width="2" height="6" rx="1" fill="#fff"/>
            <rect x="12.5" y="2" width="2" height="12" rx="1" fill="#fff"/>
          </svg>
        </div>
        <span class="ver">v0.2.0 · MIT</span>
      </div>
      <h1>Ultimate<br/>Ableton MCP</h1>
      <p class="sub">Ableton Live 12 Suite MCP server with 5-layer AI Ears, VST3 rack control, and guarded MIDI edits.</p>
      <div class="pills">
        <span class="pill accent">WASAPI Windows</span>
        <span class="pill">Serum 2 · 541p</span>
        <span class="pill">40 Tests</span>
        <span class="pill">No arbitrary exec()</span>
      </div>
    </div>

    <div class="right">
      <div class="back-plane"></div>
      <div class="glass">
        <div class="inner">
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;">
            <span style="font-size:13px;font-weight:600;color:#E8EEF6;">4-Bar 124 BPM · Live DSP Capture</span>
            <span style="font-family:'Cascadia Code',monospace;font-size:11px;color:#FFB374;">DROP +<span id="jmp">--</span> dB</span>
          </div>
          <canvas id="spec" width="1080" height="448"></canvas>
          <div class="row-stat">
            <div class="scard"><div class="lbl">Integrated</div><div class="val cyan" id="lufs">--</div></div>
            <div class="scard"><div class="lbl">True Peak</div><div class="val amber" id="tp">--</div></div>
            <div class="scard"><div class="lbl">Crest</div><div class="val" id="crest">--</div></div>
          </div>
        </div>
      </div>
      <div class="glass float-badge"><div class="inner">[MEASURED] BS.1770-4</div></div>
    </div>
  </div>
</div>
<script>
const DATA = {data_json};
document.getElementById("lufs").textContent = `${{DATA.analysis.lufs.toFixed(1)}} LUFS`;
document.getElementById("tp").textContent = `${{DATA.analysis.true_peak_db.toFixed(2)}} dB`;
document.getElementById("crest").textContent = `${{DATA.analysis.crest_db.toFixed(1)}} dB`;
document.getElementById("jmp").textContent = DATA.jump_db.toFixed(2);
const img = new Image();
img.src = DATA.spectrogram_png_uri;
window.__ready = new Promise((res) => {{
  const draw = () => {{
    const c = document.getElementById("spec");
    const ctx = c.getContext("2d");
    const w = c.width, h = c.height;
    ctx.fillStyle = "#06080E"; ctx.fillRect(0, 0, w, h);
    ctx.drawImage(img, 0, 120, w, h - 120);
    // Crisp waveform overlay strip on top
    ctx.fillStyle = "rgba(10,14,22,0.85)";
    ctx.fillRect(0, 0, w, 114);
    const bins = DATA.waveform_min.length;
    const bw = w / bins;
    for (let i = 0; i < bins; i++) {{
      const x = i * bw;
      const y1 = 57 - DATA.waveform_max[i] * 48;
      const y2 = 57 - DATA.waveform_min[i] * 48;
      ctx.fillStyle = i >= bins / 2 ? "#FF9A4D" : "#64D2FF";
      ctx.fillRect(x, y1, Math.max(2, bw * 0.72), Math.max(2, y2 - y1));
    }}
    // Crisp bar 3 drop beam
    ctx.strokeStyle = "#FFFFFF"; ctx.lineWidth = 4;
    ctx.beginPath(); ctx.moveTo(w * 0.5, 0); ctx.lineTo(w * 0.5, h); ctx.stroke();
    res(true);
  }};
  if (img.complete) draw(); else img.onload = draw;
}});
</script>
</body>
</html>"""


def _stage_render() -> None:
    from playwright.sync_api import sync_playwright

    if not PAYLOAD_PATH.exists():
        print("Missing DSP payload; run --stage dsp first.", file=sys.stderr)
        sys.exit(1)

    payload = json.loads(PAYLOAD_PATH.read_text(encoding="utf-8"))
    MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    n_frames = 96

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        hero_html = tmp_dir / "hero.html"
        social_html = tmp_dir / "social.html"
        hero_html.write_text(_build_hero_html(payload), encoding="utf-8")
        social_html.write_text(_build_social_html(payload), encoding="utf-8")

        frames_dir = tmp_dir / "frames"
        frames_dir.mkdir()

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            # Social preview (exact 1280x640 PNG)
            sp = browser.new_page(viewport={"width": 1280, "height": 640}, device_scale_factor=1)
            sp.goto(social_html.as_uri(), wait_until="load")
            sp.evaluate("() => window.__ready")
            sp.screenshot(path=str(MEDIA_DIR / "social-preview.png"), type="png")
            sp.close()

            # Animated hero frames (960x540)
            hp = browser.new_page(viewport={"width": 960, "height": 540}, device_scale_factor=1)
            hp.goto(hero_html.as_uri(), wait_until="load")
            hp.evaluate("() => window.__ready")
            for idx in range(n_frames):
                hp.evaluate(f"() => window.__setFrame({idx}, {n_frames})")
                hp.screenshot(path=str(frames_dir / f"frame_{idx:03d}.png"), type="png")
            hp.close()
            browser.close()

        # Save two inspection PNGs in .cache (gitignored/temporary)
        cache_prev = ROOT / ".cache"
        cache_prev.mkdir(exist_ok=True)
        (cache_prev / "preview_intro.png").write_bytes((frames_dir / "frame_024.png").read_bytes())
        (cache_prev / "preview_drop.png").write_bytes((frames_dir / "frame_066.png").read_bytes())
        (cache_prev / "preview_resolved.png").write_bytes((frames_dir / "frame_084.png").read_bytes())

        # Encode crisp compact looping GIF via FFmpeg 2-pass palettegen/paletteuse.
        out_gif = MEDIA_DIR / "hero-demo.gif"
        palette = tmp_dir / "palette.png"
        subprocess.run(
            [
                "ffmpeg", "-y", "-framerate", "12",
                "-i", str(frames_dir / "frame_%03d.png"),
                "-vf", "palettegen=max_colors=256:stats_mode=diff",
                str(palette),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        subprocess.run(
            [
                "ffmpeg", "-y", "-framerate", "12",
                "-i", str(frames_dir / "frame_%03d.png"),
                "-i", str(palette),
                "-lavfi", "paletteuse=dither=bayer:bayer_scale=3:diff_mode=rectangle",
                "-loop", "0",
                str(out_gif),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        print(f"RENDERED social={ (MEDIA_DIR / 'social-preview.png').stat().st_size }B "
              f"gif={ out_gif.stat().st_size }B")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", choices=["dsp", "render"], required=True)
    args = parser.parse_args()
    if args.stage == "dsp":
        _stage_dsp()
    else:
        _stage_render()


if __name__ == "__main__":
    main()
