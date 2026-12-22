"""SQLite + FTS5 sample pack & preset MIR indexer with kit coherence and harmonic compatibility."""

from __future__ import annotations

import math
import os
import re
import sqlite3
import time
from pathlib import Path
from typing import Any

import numpy as np
import soundfile as sf

from .serum2_presets import inspect_serum2_preset

AUDIO_EXTS = frozenset({".wav", ".aif", ".aiff", ".flac", ".ogg", ".mp3"})
PRESET_EXTS = frozenset({".serumpreset", ".fxp", ".fxb", ".nksf", ".adv", ".adg", ".h2p"})

PITCH_NAMES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
_ENHARMONIC = {"DB": "C#", "EB": "D#", "GB": "F#", "AB": "G#", "BB": "A#"}

# Krumhansl-Schmuckler key profiles (major / natural minor)
_KS_MAJOR = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88], dtype=np.float64)
_KS_MINOR = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17], dtype=np.float64)

_CAMELOT_MAJOR = {"B": "1B", "F#": "2B", "C#": "3B", "G#": "4B", "D#": "5B", "A#": "6B", "F": "7B", "C": "8B", "G": "9B", "D": "10B", "A": "11B", "E": "12B"}
_CAMELOT_MINOR = {"G#": "1A", "D#": "2A", "A#": "3A", "F": "4A", "C": "5A", "G": "6A", "D": "7A", "A": "8A", "E": "9A", "B": "10A", "F#": "11A", "C#": "12A"}

_FAMILY_STOPWORDS = frozenset({
    "ds", "sg", "kshmr", "tp", "dn", "drum", "drums", "one", "shot", "shots", "loop", "loops",
    "kick", "kicks", "snare", "snares", "clap", "claps", "hat", "hats", "hihat", "hihats",
    "closed", "open", "cymbal", "cymbals", "crash", "ride", "fill", "fills", "perc", "percussion",
    "bass", "reese", "sub", "synth", "keys", "piano", "electric", "brass", "horn", "strings",
    "violin", "chords", "chord", "lead", "pad", "pluck", "vocal", "vocals", "adlib", "adlibs",
    "phrase", "phrases", "pitched", "female", "male", "dry", "wet", "high", "low", "mid", "middle",
    "short", "long", "soft", "hard", "alt", "intro", "drop", "buildup", "predrop", "end", "main",
    "fx", "riser", "risers", "downer", "downers", "impact", "impacts", "sweep", "sweeps", "siren",
    "sirens", "backspin", "backspins", "lazer", "lazers", "transition", "transitions", "ambience",
    "ambiences", "gun", "guns", "other", "reverse", "min", "maj", "major", "minor", "melodic",
    "stack", "stacks", "songstarter", "songstarters", "top", "full", "stripped", "shaker", "tamb",
    "tambourine", "wav", "aif", "flac", "mp3", "serumpreset", "sample", "samples", "pack",
})

_KEY_RE = re.compile(r"(?:^|[_\-\s])([A-G](?:#|b)?)\s*(min|minor|m|maj|major)?(?=$|[_\-\s.])", re.IGNORECASE)
_BPM_RE = re.compile(r"(?:^|[_\-\s])(\d{2,3})(?=[_\-\sA-Za-z.]|$)")


def default_index_path() -> Path:
    return Path.home() / ".ultimate_ableton_mcp" / "sample_index.db"


def normalize_key(text: str) -> tuple[str, str] | None:
    """Parse 'Bmin', 'A#min', 'F# major', 'Bb minor', or 'E' into (root_sharp, 'minor'|'major')."""
    s = text.strip()
    if not s:
        return None
    m = re.match(r"^([A-Ga-g])([#bB]?)\s*(min(?:or)?|maj(?:or)?|m)?$", s)
    if not m:
        return None
    root = (m.group(1).upper() + (m.group(2).upper() if m.group(2) else "")).replace("BB", "A#")
    root = _ENHARMONIC.get(root, root)
    if root not in PITCH_NAMES:
        return None
    qual = (m.group(3) or "").lower()
    if qual.startswith("maj"):
        scale = "major"
    elif qual.startswith("m"):
        scale = "minor"
    else:
        scale = "minor" if "min" in s.lower() else "major"
    return root, scale


def to_camelot(root: str, scale: str) -> str:
    table = _CAMELOT_MINOR if scale == "minor" else _CAMELOT_MAJOR
    return table.get(root, "")


def camelot_distance(code_a: str, code_b: str) -> int:
    """Return minimal harmonic steps on the Camelot wheel (0 = exact, 1 = adjacent/relative)."""
    if not code_a or not code_b:
        return 99
    try:
        na, ma = int(code_a[:-1]), code_a[-1].upper()
        nb, mb = int(code_b[:-1]), code_b[-1].upper()
    except ValueError:
        return 99
    diff = abs(na - nb)
    circ = min(diff, 12 - diff)
    return circ + (0 if ma == mb else 1)


def semitone_shift_between(src_root: str, dst_root: str) -> int:
    """Return shortest signed semitone shift in -6..+6 from src_root to dst_root."""
    if src_root not in PITCH_NAMES or dst_root not in PITCH_NAMES:
        return 0
    d = (PITCH_NAMES.index(dst_root) - PITCH_NAMES.index(src_root)) % 12
    return d - 12 if d > 6 else d


def parse_filename_tags(path: Path) -> dict[str, Any]:
    stem = path.stem
    low = stem.lower()
    full_low = str(path).lower()

    # BPM from filename (e.g. DS_SG_135_..., DS_SG_142drum_...)
    bpm: float | None = None
    m_bpm = re.search(r"(?:^|[_\-\s])(6\d|7\d|8\d|9\d|1\d{2}|200)(?=[_\-\sa-z]|$)", stem)
    if m_bpm:
        cand = float(m_bpm.group(1))
        if 65.0 <= cand <= 195.0:
            bpm = cand

    # Key from trailing token(s)
    fn_key: str | None = None
    fn_scale: str | None = None
    for tok in reversed(re.split(r"[_\-\s]+", stem)):
        if len(tok) > 8:
            continue
        parsed = normalize_key(tok)
        if parsed and (len(tok) >= 2 or tok in ("A", "B", "C", "D", "E", "F", "G")):
            fn_key, fn_scale = parsed
            if len(tok) == 1 or tok in ("C#", "D#", "F#", "G#", "A#", "Bb", "Eb", "Ab", "Db", "Gb"):
                fn_scale = "unknown"
            break

    # Role detection from path + filename
    role = "other"
    if "songstarter" in full_low:
        role = "songstarter"
    elif "melodic_stack" in full_low or "melodic stack" in full_low:
        role = "melodic_stack"
    elif "kick" in low:
        role = "kick"
    elif "clap" in low:
        role = "clap"
    elif "snare" in low or "rim" in low:
        role = "snare"
    elif "hat" in low and "open" in low:
        role = "hat_open"
    elif "hat" in low:
        role = "hat_closed"
    elif "crash" in low or "ride" in low or "cymbal" in low:
        role = "cymbal"
    elif "synth_fill" in full_low or ("fill" in low and "synth" in low):
        role = "fill_synth"
    elif "fill" in low:
        role = "fill_drum"
    elif "sub_drop" in low:
        role = "sub_drop"
    elif "riser" in low:
        role = "riser"
    elif "downer" in low or "downlifter" in low:
        role = "downer"
    elif "backspin" in low:
        role = "backspin"
    elif "impact" in low:
        role = "impact"
    elif "siren" in low:
        role = "siren"
    elif "ambience" in low or "atmosphere" in low:
        role = "ambience"
    elif "sweep" in low or "transition" in low or "lazer" in low or "gun" in low:
        role = "fx"
    elif "phrase" in low and "vocal" in full_low:
        role = "vocal_phrase"
    elif "vocal" in full_low or "adlib" in low:
        role = "vocal_adlib"
    elif "reese" in low:
        role = "bass_reese"
    elif "sub" in low and "bass" in full_low:
        role = "bass_sub"
    elif "bass" in low:
        role = "bass_synth"
    elif "brass" in low or "horn" in low:
        role = "brass"
    elif "piano" in low or "keys" in low:
        role = "keys"
    elif "pluck" in low:
        role = "pluck"
    elif "chord" in low:
        role = "chords"
    elif "lead" in low:
        role = "lead"
    elif "pad" in low:
        role = "pad"
    elif "perc" in full_low or "shaker" in low or "tamb" in low:
        role = "perc"

    # Asset type classification (folder tag + role)
    if role == "songstarter":
        asset_type = "songstarter"
    elif "loop" in full_low:
        asset_type = "loop"
    elif role in ("fill_drum", "fill_synth"):
        asset_type = "fill"
    elif role in ("vocal_phrase", "vocal_adlib"):
        asset_type = "vocal"
    elif role in ("riser", "downer", "backspin", "impact", "siren", "ambience", "fx", "sub_drop"):
        asset_type = "fx"
    else:
        asset_type = "one_shot"

    # Kit family heuristic: pick the most distinctive remaining pack theme token (e.g. dancehall, vibrations, feel, excuses)
    raw_toks = [t for t in re.split(r"[^a-z0-9]+", low) if t and not t.isdigit() and len(t) >= 3]
    family_cands = [t for t in raw_toks if t not in _FAMILY_STOPWORDS]
    kit_family = family_cands[0] if family_cands else "misc"

    return {
        "filename_bpm": bpm,
        "filename_key": fn_key,
        "filename_scale": fn_scale,
        "role": role,
        "asset_type_hint": asset_type,
        "kit_family": kit_family,
    }


def _estimate_key_from_audio(mono: np.ndarray, sr: int) -> tuple[str | None, str | None, float]:
    if mono.size < int(sr * 0.25):
        return None, None, 0.0
    # Aggregate magnitude spectrum mapped to 12 pitch classes (C0..B8, 45 Hz..4200 Hz)
    n_fft = 16384 if mono.size >= 16384 else 4096
    hop = max(512, n_fft // 4)
    win = np.hanning(min(n_fft, mono.size))
    if mono.size < n_fft:
        seg = mono * win
        mag = np.abs(np.fft.rfft(seg, n=n_fft))
    else:
        frames = [np.abs(np.fft.rfft(mono[i : i + n_fft] * win, n=n_fft)) for i in range(0, min(mono.size - n_fft + 1, sr * 8), hop)]
        mag = np.mean(frames, axis=0) if frames else np.abs(np.fft.rfft(mono[:n_fft] * win, n=n_fft))
    freqs = np.fft.rfftfreq(n_fft, 1.0 / sr)
    mask = (freqs >= 45.0) & (freqs <= 4200.0)
    f_sel = freqs[mask]
    m_sel = mag[mask]
    if m_sel.size == 0 or float(np.sum(m_sel)) < 1e-6:
        return None, None, 0.0
    midi = 69.0 + 12.0 * np.log2(f_sel / 440.0)
    pc = np.round(midi).astype(int) % 12
    chroma = np.bincount(pc, weights=m_sel ** 2, minlength=12).astype(np.float64)
    if float(np.sum(chroma)) < 1e-12:
        return None, None, 0.0
    chroma /= np.linalg.norm(chroma) + 1e-12

    best_score = -2.0
    best_root = "C"
    best_scale = "minor"
    for shift in range(12):
        maj_rot = np.roll(_KS_MAJOR, shift)
        min_rot = np.roll(_KS_MINOR, shift)
        cmaj = float(np.corrcoef(chroma, maj_rot)[0, 1])
        cmin = float(np.corrcoef(chroma, min_rot)[0, 1])
        if cmaj > best_score:
            best_score, best_root, best_scale = cmaj, PITCH_NAMES[shift], "major"
        if cmin > best_score:
            best_score, best_root, best_scale = cmin, PITCH_NAMES[shift], "minor"
    conf = round(max(0.0, min(1.0, (best_score + 1.0) * 0.5)), 3)
    return best_root, best_scale, conf


def _estimate_bpm_from_audio(mono: np.ndarray, sr: int) -> tuple[float | None, float]:
    if mono.size < int(sr * 2.0):
        return None, 0.0
    hop = 512
    n_frames = mono.size // hop
    if n_frames < 64:
        return None, 0.0
    energy = np.sqrt(np.mean(mono[: n_frames * hop].reshape(n_frames, hop) ** 2, axis=1) + 1e-12)
    onset = np.maximum(0.0, np.diff(energy))
    onset -= np.mean(onset)
    if float(np.linalg.norm(onset)) < 1e-9:
        return None, 0.0
    ac = np.correlate(onset, onset, mode="full")[len(onset) - 1 :]
    fps = sr / hop
    lo_lag = max(1, int(fps * 60.0 / 185.0))
    hi_lag = min(len(ac) - 1, int(fps * 60.0 / 68.0))
    if hi_lag <= lo_lag:
        return None, 0.0
    window = ac[lo_lag : hi_lag + 1]
    best_i = int(np.argmax(window))
    bpm = 60.0 * fps / (lo_lag + best_i)
    conf = float(window[best_i] / max(ac[0], 1e-9))
    return round(float(bpm), 2), round(max(0.0, min(1.0, conf)), 3)


def analyze_sample_file(path: Path) -> dict[str, Any]:
    """Compute acoustic MIR metadata for a single audio file using NumPy/soundfile."""
    tags = parse_filename_tags(path)
    info = sf.info(str(path))
    sr = int(info.samplerate)
    ch = int(info.channels)
    dur = float(info.duration)
    max_frames = min(int(info.frames), sr * 12)
    data, _ = sf.read(str(path), frames=max(1, max_frames), dtype="float32", always_2d=True)
    mono = data.mean(axis=1)

    pk = float(np.max(np.abs(mono))) if mono.size else 0.0
    rms = float(np.sqrt(np.mean(mono ** 2))) if mono.size else 0.0
    pk_db = round(max(-120.0, 20.0 * math.log10(max(pk, 1e-12))), 2)
    rms_db = round(max(-120.0, 20.0 * math.log10(max(rms, 1e-12))), 2)
    crest_db = round(max(0.0, pk_db - rms_db), 2)
    dc = round(float(np.mean(mono)), 6) if mono.size else 0.0
    clipped = int(np.sum(np.abs(data) >= 0.9999))

    # Attack / decay proxies from first significant onset -> first peak (not global argmax across loops)
    abs_m = np.abs(mono)
    thr_onset = max(pk * 0.05, 1e-5)
    above = np.where(abs_m >= thr_onset)[0]
    onset_idx = int(above[0]) if above.size else 0
    win_p = min(mono.size, onset_idx + max(64, int(sr * 0.35)))
    peak_idx = onset_idx + int(np.argmax(abs_m[onset_idx:win_p])) if win_p > onset_idx else onset_idx
    attack_ms = round(max(0.0, peak_idx - onset_idx) * 1000.0 / max(sr, 1), 1)
    tail_thr = pk * 0.1
    after = np.where(abs_m[peak_idx:] >= tail_thr)[0]
    decay_ms = round(int(after[-1]) * 1000.0 / max(sr, 1), 1) if after.size else 0.0

    # Full-duration averaged spectral descriptors (covers start, middle, and tail, not just first ~185 ms)
    n_fft = min(4096, max(1024, 1 << int(math.log2(max(mono.size, 1024)))))
    if mono.size <= n_fft:
        mag = np.abs(np.fft.rfft(mono * np.hanning(max(1, mono.size)), n=n_fft)) + 1e-12
    else:
        max_w = 8
        step = max(n_fft, (mono.size - n_fft) // max(1, max_w - 1))
        win_h = np.hanning(n_fft)
        mags = [np.abs(np.fft.rfft(mono[i : i + n_fft] * win_h, n=n_fft)) for i in range(0, mono.size - n_fft + 1, step)][:max_w]
        mag = np.mean(mags, axis=0) + 1e-12
    freqs = np.fft.rfftfreq(n_fft, 1.0 / sr)
    mag_sum = float(np.sum(mag))
    centroid = float(np.sum(freqs * mag) / mag_sum)
    flatness = float(np.exp(np.mean(np.log(mag))) / np.mean(mag))
    pow_s = mag ** 2
    tot_p = float(np.sum(pow_s)) + 1e-12
    low_r = float(np.sum(pow_s[freqs < 150.0]) / tot_p)
    mid_r = float(np.sum(pow_s[(freqs >= 150.0) & (freqs < 2500.0)]) / tot_p)
    high_r = float(np.sum(pow_s[freqs >= 2500.0]) / tot_p)

    # Asset type refinement with actual duration
    asset_type = tags["asset_type_hint"]
    if asset_type == "one_shot" and dur > 4.0 and tags["filename_bpm"] is not None:
        asset_type = "loop"

    # Key & BPM analysis where meaningful
    tonal_roles = {"bass_sub", "bass_reese", "bass_synth", "brass", "keys", "pluck", "chords", "lead", "pad", "vocal_phrase", "vocal_adlib", "fill_synth", "songstarter", "melodic_stack"}
    m_key, m_scale, key_conf = (None, None, 0.0)
    if tags["role"] in tonal_roles or asset_type in ("loop", "songstarter"):
        m_key, m_scale, key_conf = _estimate_key_from_audio(mono, sr)

    m_bpm, bpm_conf = (None, 0.0)
    if dur >= 2.0 and asset_type in ("loop", "fill", "songstarter"):
        m_bpm, bpm_conf = _estimate_bpm_from_audio(mono, sr)

    # Effective key prefers explicit filename minor/major tag when confidence is moderate; flags mismatch!
    eff_key = tags["filename_key"] or m_key
    eff_scale = tags["filename_scale"] if tags["filename_scale"] in ("major", "minor") else (m_scale or "minor")
    key_mismatch = bool(
        tags["filename_key"] and m_key and key_conf >= 0.72 and tags["filename_key"] != m_key
        and camelot_distance(to_camelot(tags["filename_key"], eff_scale), to_camelot(m_key, m_scale or eff_scale)) >= 2
    )
    camelot = to_camelot(eff_key, eff_scale) if eff_key else ""

    return {
        "path": str(path),
        "name": path.name,
        "folder": path.parent.name,
        "duration_s": round(dur, 3),
        "sample_rate": sr,
        "channels": ch,
        "peak_db": pk_db,
        "rms_db": rms_db,
        "crest_db": crest_db,
        "dc_offset": dc,
        "clipped_samples": clipped,
        "attack_ms": attack_ms,
        "decay_ms": decay_ms,
        "spectral_centroid_hz": round(centroid, 1),
        "spectral_flatness": round(flatness, 4),
        "low_ratio": round(low_r, 3),
        "mid_ratio": round(mid_r, 3),
        "high_ratio": round(high_r, 3),
        "asset_type": asset_type,
        "role": tags["role"],
        "kit_family": tags["kit_family"],
        "filename_bpm": tags["filename_bpm"],
        "measured_bpm": m_bpm,
        "bpm_confidence": bpm_conf,
        "filename_key": tags["filename_key"],
        "measured_key": m_key,
        "measured_scale": m_scale,
        "key_confidence": key_conf,
        "effective_key": eff_key,
        "effective_scale": eff_scale,
        "camelot": camelot,
        "key_mismatch": int(key_mismatch),
    }


def _init_db(conn: sqlite3.Connection) -> None:
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS samples (
            path TEXT PRIMARY KEY,
            pack TEXT,
            mtime_ns INTEGER,
            size_bytes INTEGER,
            name TEXT,
            folder TEXT,
            duration_s REAL,
            sample_rate INTEGER,
            channels INTEGER,
            peak_db REAL,
            rms_db REAL,
            crest_db REAL,
            dc_offset REAL,
            clipped_samples INTEGER,
            attack_ms REAL,
            decay_ms REAL,
            spectral_centroid_hz REAL,
            spectral_flatness REAL,
            low_ratio REAL,
            mid_ratio REAL,
            high_ratio REAL,
            asset_type TEXT,
            role TEXT,
            kit_family TEXT,
            filename_bpm REAL,
            measured_bpm REAL,
            bpm_confidence REAL,
            filename_key TEXT,
            measured_key TEXT,
            measured_scale TEXT,
            key_confidence REAL,
            effective_key TEXT,
            effective_scale TEXT,
            camelot TEXT,
            key_mismatch INTEGER
        );
        CREATE TABLE IF NOT EXISTS presets (
            path TEXT PRIMARY KEY,
            pack TEXT,
            mtime_ns INTEGER,
            size_bytes INTEGER,
            name TEXT,
            format TEXT,
            author TEXT,
            description TEXT,
            tags TEXT,
            kit_family TEXT,
            role TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_samples_role ON samples(role);
        CREATE INDEX IF NOT EXISTS idx_samples_family ON samples(kit_family);
        CREATE INDEX IF NOT EXISTS idx_samples_camelot ON samples(camelot);
        CREATE INDEX IF NOT EXISTS idx_presets_family ON presets(kit_family);
    """)


def index_sample_pack(
    root_dir: Path,
    *,
    db_path: Path | None = None,
    pack_name: str | None = None,
    include_presets: bool = True,
) -> dict[str, Any]:
    """Incrementally analyze and index audio samples and Serum 2 presets into SQLite."""
    if not root_dir.is_dir():
        raise FileNotFoundError(f"Sample pack directory not found: {root_dir}")
    target_db = db_path or default_index_path()
    target_db.parent.mkdir(parents=True, exist_ok=True)
    pack = pack_name or root_dir.name
    t0 = time.monotonic()

    conn = sqlite3.connect(str(target_db))
    _init_db(conn)
    existing_s = {r[0]: (r[1], r[2]) for r in conn.execute("SELECT path, mtime_ns, size_bytes FROM samples")}
    existing_p = {r[0]: (r[1], r[2]) for r in conn.execute("SELECT path, mtime_ns, size_bytes FROM presets")}

    indexed_s = skipped_s = err_s = indexed_p = skipped_p = 0
    for cur, _dirs, files in os.walk(root_dir):
        for fn in files:
            if fn.startswith(".") or fn.lower().endswith(".asd"):
                continue
            fp = Path(cur) / fn
            ext = fp.suffix.lower()
            try:
                st = fp.stat()
            except OSError:
                continue
            key_p = str(fp)
            if ext in AUDIO_EXTS:
                if existing_s.get(key_p) == (st.st_mtime_ns, st.st_size):
                    skipped_s += 1
                    continue
                try:
                    rec = analyze_sample_file(fp)
                    rec["pack"] = pack
                    rec["mtime_ns"] = st.st_mtime_ns
                    rec["size_bytes"] = st.st_size
                    cols = list(rec.keys())
                    placeholders = ",".join("?" for _ in cols)
                    conn.execute(
                        f"INSERT OR REPLACE INTO samples ({','.join(cols)}) VALUES ({placeholders})",
                        [rec[c] for c in cols],
                    )
                    indexed_s += 1
                except Exception:
                    err_s += 1
            elif include_presets and ext in PRESET_EXTS:
                if existing_p.get(key_p) == (st.st_mtime_ns, st.st_size):
                    skipped_p += 1
                    continue
                tags = parse_filename_tags(fp)
                author = desc = ""
                ptags: list[str] = []
                if ext == ".serumpreset":
                    try:
                        meta = inspect_serum2_preset(fp)
                        author = meta["author"]
                        desc = meta["description"]
                        ptags = meta["tags"]
                    except (OSError, ValueError):
                        pass
                conn.execute(
                    "INSERT OR REPLACE INTO presets (path,pack,mtime_ns,size_bytes,name,format,author,description,tags,kit_family,role) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (key_p, pack, st.st_mtime_ns, st.st_size, fp.stem, ext.lstrip("."), author, desc, ",".join(ptags), tags["kit_family"], tags["role"]),
                )
                indexed_p += 1

    conn.commit()
    families = conn.execute(
        "SELECT kit_family, COUNT(*) FROM samples WHERE pack=? GROUP BY kit_family ORDER BY COUNT(*) DESC LIMIT 12",
        (pack,),
    ).fetchall()
    conn.close()
    return {
        "db_path": str(target_db),
        "pack": pack,
        "indexed_samples": indexed_s,
        "skipped_unchanged": skipped_s,
        "errors": err_s,
        "indexed_presets": indexed_p,
        "skipped_presets": skipped_p,
        "top_families": [{"family": f, "count": c} for f, c in families],
        "elapsed_s": round(time.monotonic() - t0, 2),
    }


def query_indexed_samples(
    *,
    db_path: Path | None = None,
    pack: str | None = None,
    role: str | None = None,
    asset_type: str | None = None,
    kit_family: str | None = None,
    target_key: str | None = None,
    max_camelot_distance: int = 2,
    text: str | None = None,
    limit: int = 40,
) -> list[dict[str, Any]]:
    """Query indexed samples with harmonic Camelot compatibility and family filtering."""
    target_db = db_path or default_index_path()
    if not target_db.is_file():
        return []
    conn = sqlite3.connect(str(target_db))
    conn.row_factory = sqlite3.Row
    clauses: list[str] = []
    args: list[Any] = []
    if pack:
        clauses.append("LOWER(pack) LIKE ?")
        args.append(f"%{pack.lower()}%")
    if role:
        clauses.append("role = ?")
        args.append(role.lower())
    if asset_type:
        clauses.append("asset_type = ?")
        args.append(asset_type.lower())
    if kit_family:
        clauses.append("kit_family = ?")
        args.append(kit_family.lower())
    if text:
        clauses.append("(LOWER(name) LIKE ? OR LOWER(path) LIKE ?)")
        tok = f"%{text.lower()}%"
        args.extend([tok, tok])
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = [dict(r) for r in conn.execute(f"SELECT * FROM samples {where} LIMIT ?", (*args, max(200, limit * 4)))]
    conn.close()

    dst_parsed = normalize_key(target_key) if target_key else None
    dst_cam = to_camelot(*dst_parsed) if dst_parsed else ""
    out: list[dict[str, Any]] = []
    for r in rows:
        if dst_parsed and r.get("camelot"):
            dist = camelot_distance(r["camelot"], dst_cam)
            if dist > max_camelot_distance:
                continue
            r["camelot_distance"] = dist
            r["shift_semitones"] = semitone_shift_between(r.get("effective_key") or "", dst_parsed[0])
        out.append(r)
    if dst_parsed:
        out.sort(key=lambda x: (x.get("camelot_distance", 9), abs(x.get("shift_semitones", 0)), -x.get("key_confidence", 0.0)))
    return out[:limit]


def build_coherent_kit(
    *,
    db_path: Path | None = None,
    pack: str | None = None,
    target_key: str = "B minor",
    target_bpm: float = 136.0,
    preferred_family: str | None = None,
    prefer_oneshots: bool = True,
    max_loops: int = 4,
    max_stretch_pct: float = 6.0,
    max_shift_st: int = 2,
) -> dict[str, Any]:
    """Assemble a key-locked, stretch-safe, kit-coherent sample palette (heavily favoring one-shots)."""
    target_db = db_path or default_index_path()
    if not target_db.is_file():
        raise FileNotFoundError(f"Sample index not found at {target_db}. Run index_sample_pack first.")
    dst_parsed = normalize_key(target_key)
    if not dst_parsed:
        raise ValueError(f"Could not parse target_key: {target_key!r}")
    dst_root, dst_scale = dst_parsed
    dst_cam = to_camelot(dst_root, dst_scale)

    conn = sqlite3.connect(str(target_db))
    conn.row_factory = sqlite3.Row
    sql = "SELECT * FROM samples" + (" WHERE LOWER(pack) LIKE ?" if pack else "")
    rows = [dict(r) for r in conn.execute(sql, (f"%{pack.lower()}%",) if pack else ())]
    psql = "SELECT * FROM presets" + (" WHERE LOWER(pack) LIKE ?" if pack else "")
    presets = [dict(r) for r in conn.execute(psql, (f"%{pack.lower()}%",) if pack else ())]
    conn.close()

    wanted_roles = (
        "kick", "clap", "snare", "hat_closed", "hat_open", "cymbal", "perc", "fill_drum",
        "bass_reese", "bass_synth", "bass_sub", "chords", "pluck", "lead", "vocal_phrase",
        "vocal_adlib", "riser", "downer", "impact", "backspin", "siren", "sub_drop", "ambience",
    )
    tonal_roles = {"bass_reese", "bass_synth", "bass_sub", "chords", "pluck", "lead", "brass", "keys", "pad", "vocal_phrase", "vocal_adlib"}

    palette: dict[str, list[dict[str, Any]]] = {}
    warnings: list[str] = []
    used_families: set[str] = set()
    os_count = lp_count = 0

    for role in wanted_roles:
        cands = [r for r in rows if r["role"] == role]
        if not cands:
            continue

        def _score(item: dict[str, Any], _role: str = role) -> tuple[Any, ...]:
            fam_match = 0 if (preferred_family and item["kit_family"] == preferred_family.lower()) else 1
            is_lp = 1 if item["asset_type"] in ("loop", "songstarter") else 0
            os_pref = is_lp if prefer_oneshots else 0
            if _role in tonal_roles and item.get("effective_key"):
                shift = abs(semitone_shift_between(item["effective_key"], dst_root))
                cd = camelot_distance(item.get("camelot", ""), dst_cam)
            else:
                shift, cd = 0, 0
            src_bpm = item.get("filename_bpm") or item.get("measured_bpm")
            stretch = abs((target_bpm / float(src_bpm) - 1.0) * 100.0) if src_bpm and item["asset_type"] in ("loop", "fill") else 0.0
            return (fam_match, os_pref, 1 if shift > max_shift_st else 0, 1 if stretch > max_stretch_pct else 0, cd, shift, stretch)

        cands.sort(key=_score)
        picked: list[dict[str, Any]] = []
        for item in cands:
            if len(picked) >= (2 if role in ("kick", "clap", "snare", "hat_closed", "hat_open", "bass_synth", "vocal_adlib") else 1):
                break
            is_lp = item["asset_type"] in ("loop", "songstarter")
            if is_lp and lp_count >= max_loops and not (preferred_family and item["kit_family"] == preferred_family.lower()):
                continue
            src_bpm = item.get("filename_bpm") or item.get("measured_bpm")
            stretch_pct = round((target_bpm / float(src_bpm) - 1.0) * 100.0, 2) if src_bpm and item["asset_type"] in ("loop", "fill") else 0.0
            shift_st = semitone_shift_between(item["effective_key"], dst_root) if (role in tonal_roles and item.get("effective_key")) else 0
            if abs(shift_st) > max_shift_st and role in tonal_roles:
                warnings.append(f"{item['name']} requires {shift_st:+d} st shift (> ±{max_shift_st} st artifact risk).")
            if abs(stretch_pct) > max_stretch_pct and item["asset_type"] in ("loop", "fill"):
                warnings.append(f"{item['name']} requires {stretch_pct:+.1f}% stretch (> ±{max_stretch_pct:.1f}% risk).")
            if item.get("key_mismatch"):
                warnings.append(f"{item['name']} filename key disagrees with measured audio key ({item.get('measured_key')} {item.get('measured_scale')}).")
            picked.append({
                "name": item["name"],
                "path": item["path"],
                "asset_type": item["asset_type"],
                "kit_family": item["kit_family"],
                "camelot": item["camelot"],
                "shift_st": shift_st,
                "stretch_pct": stretch_pct,
                "rms_db": item["rms_db"],
                "centroid_hz": item["spectral_centroid_hz"],
            })
            used_families.add(item["kit_family"])
            if is_lp:
                lp_count += 1
            else:
                os_count += 1
        if picked:
            palette[role] = picked

    matching_presets = [
        {"name": p["name"], "path": p["path"], "kit_family": p["kit_family"], "role": p["role"], "tags": p["tags"]}
        for p in presets
        if not preferred_family or p["kit_family"] == preferred_family.lower()
    ][:16]

    return {
        "target_key": f"{dst_root} {dst_scale}",
        "target_camelot": dst_cam,
        "target_bpm": target_bpm,
        "preferred_family": preferred_family,
        "one_shot_count": os_count,
        "loop_count": lp_count,
        "kit_families_used": sorted(used_families),
        "palette": palette,
        "matching_presets": matching_presets,
        "warnings": warnings,
    }
