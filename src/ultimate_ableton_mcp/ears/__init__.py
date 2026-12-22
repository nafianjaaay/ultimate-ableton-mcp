"""5-layer AI Ears perception package."""

from .capture import (
    capture_ableton_resampling,
    capture_ableton_wasapi,
    list_capture_backends,
    load_audio_file,
)
from .critic import critique_mix
from .diff import hear_diff, match_loudness
from .dsp import (
    analyze_audio,
    integrated_lufs,
    phase_correlation,
    stereo_width,
    sub_phase_correlation,
    true_peak_db,
)
from .ml_client import PrivacyConsentError, check_cloud_audio_allowed, probe_ml_capabilities
from .musical_qa import artifact_smearing_proxy, evaluate_musical_quality, sensory_dissonance_proxy
from .psychoacoustics import detect_stem_masking, hz_to_bark, hz_to_erb_rate, psychoacoustic_profile
from .reference import compare_to_reference, estimate_key_and_bpm
from .room_sim import simulate_translation
from .sanity import check_track_sanity
from .spectrogram import render_spectrogram_b64, render_spectrogram_png
from .timeline import build_bar_timeline

__all__ = [
    "PrivacyConsentError",
    "analyze_audio",
    "artifact_smearing_proxy",
    "build_bar_timeline",
    "capture_ableton_resampling",
    "capture_ableton_wasapi",
    "check_cloud_audio_allowed",
    "check_track_sanity",
    "compare_to_reference",
    "critique_mix",
    "detect_stem_masking",
    "estimate_key_and_bpm",
    "evaluate_musical_quality",
    "hear_diff",
    "hz_to_bark",
    "hz_to_erb_rate",
    "integrated_lufs",
    "list_capture_backends",
    "load_audio_file",
    "match_loudness",
    "phase_correlation",
    "probe_ml_capabilities",
    "psychoacoustic_profile",
    "render_spectrogram_b64",
    "render_spectrogram_png",
    "sensory_dissonance_proxy",
    "simulate_translation",
    "stereo_width",
    "sub_phase_correlation",
    "true_peak_db",
]
