"""Inline log-frequency spectrogram and waveform PNG renderer for MCP ImageContent."""

from __future__ import annotations

import base64
import io

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy import signal

from .dsp import to_mono


def render_spectrogram_png(audio: np.ndarray, sample_rate: int, title: str = "Audio Capture") -> bytes:
    """Render waveform + log-scaled spectrogram PNG bytes without opening a GUI window."""
    mono = to_mono(audio)
    if mono.size == 0:
        raise ValueError("Cannot render empty audio buffer")

    nperseg = min(2048, max(256, mono.size // 4))
    noverlap = nperseg // 2
    freqs, times, Sxx = signal.spectrogram(mono, fs=sample_rate, nperseg=nperseg, noverlap=noverlap, scaling="spectrum")
    Sxx_db = 10.0 * np.log10(np.maximum(Sxx, 1e-12))
    vmax = float(np.max(Sxx_db))
    vmin = max(-100.0, vmax - 75.0)

    fig, (ax_wave, ax_spec) = plt.subplots(
        2, 1, figsize=(10, 5), gridspec_kw={"height_ratios": [1, 2.5]}, sharex=True
    )
    t_axis = np.arange(mono.size) / sample_rate
    ax_wave.plot(t_axis, mono, color="#1d4ed8", linewidth=0.6)
    ax_wave.set_ylim(-1.05, 1.05)
    ax_wave.set_ylabel("Amp")
    ax_wave.set_title(title)
    ax_wave.grid(alpha=0.2)

    valid = freqs >= 20.0
    mesh = ax_spec.pcolormesh(times, freqs[valid], Sxx_db[valid, :], shading="auto", vmin=vmin, vmax=vmax, cmap="magma")
    ax_spec.set_yscale("log")
    ax_spec.set_ylim(20.0, min(20000.0, sample_rate * 0.49))
    ax_spec.set_xlim(0.0, mono.size / sample_rate)
    ax_spec.set_ylabel("Hz")
    ax_spec.set_xlabel("Seconds")
    fig.subplots_adjust(left=0.08, right=0.88, top=0.91, bottom=0.11, hspace=0.14)
    cax = fig.add_axes((0.90, 0.11, 0.02, 0.56))
    fig.colorbar(mesh, cax=cax, format="%+.0f dB")

    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=110)
    plt.close(fig)
    return buf.getvalue()


def render_spectrogram_b64(audio: np.ndarray, sample_rate: int, title: str = "Audio Capture") -> str:
    return base64.b64encode(render_spectrogram_png(audio, sample_rate, title=title)).decode("ascii")
