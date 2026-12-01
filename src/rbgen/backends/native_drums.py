"""Native drum transcription: onset detection on each DrumSep part.

DrumSep gives us one stem per drum voice, so "which pad" is mostly answered
by which stem the hit came from. The remaining jobs are finding hits and
rejecting bleed (e.g. the snare ringing quietly in the tom stem).
"""

from __future__ import annotations

import logging
from pathlib import Path

import librosa
import numpy as np

from ..models import RawNote

log = logging.getLogger(__name__)

SR = 44100
HOP = 256  # ~5.8ms

# part -> (lane, cymbal, min seconds between hits, bleed threshold vs loud hits)
PARTS = {
    "kick": (0, False, 0.07, 0.22),
    "snare": (1, False, 0.06, 0.20),
    "hh": (2, True, 0.05, 0.18),
    "ride": (3, True, 0.08, 0.25),
    "crash": (4, True, 0.15, 0.30),
    "toms": (None, False, 0.06, 0.25),  # lane decided by pitch below
}


def _hits(path: Path, min_gap: float, bleed: float) -> tuple[np.ndarray, np.ndarray, np.ndarray, int]:
    """Return (times, strengths, peak-sample-indices, sr) for one part."""
    y, sr = librosa.load(str(path), sr=SR, mono=True)
    if np.max(np.abs(y)) < 1e-4:
        return np.array([]), np.array([]), np.array([], dtype=int), sr
    env = librosa.onset.onset_strength(y=y, sr=sr, hop_length=HOP, aggregate=np.median)
    frames = librosa.onset.onset_detect(
        onset_envelope=env,
        sr=sr,
        hop_length=HOP,
        backtrack=False,
        wait=max(1, int(min_gap * sr / HOP)),
        delta=0.05,
        units="frames",
    )
    if len(frames) == 0:
        return np.array([]), np.array([]), np.array([], dtype=int), sr
    # loudness of the 40ms right after each onset decides bleed vs real hit
    win = int(0.04 * sr)
    samples = librosa.frames_to_samples(frames, hop_length=HOP)
    rms = np.array([np.sqrt(np.mean(y[s : s + win] ** 2)) if s < len(y) else 0.0 for s in samples])
    ref = np.percentile(rms, 95) if len(rms) else 0.0
    keep = rms >= bleed * ref
    strength = np.clip(rms / (ref + 1e-9), 0, 1)
    times = librosa.frames_to_time(frames, sr=sr, hop_length=HOP)
    return times[keep], strength[keep], samples[keep], sr


def _tom_lanes(path: Path, samples: np.ndarray) -> np.ndarray:
    """High tom -> yellow, mid -> blue, floor -> green, by spectral centroid."""
    if len(samples) == 0:
        return np.array([], dtype=int)
    y, sr = librosa.load(str(path), sr=SR, mono=True)
    win = int(0.06 * sr)
    cents = []
    for s in samples:
        seg = y[s : s + win]
        if len(seg) < 512:
            cents.append(0.0)
            continue
        spec = np.abs(np.fft.rfft(seg * np.hanning(len(seg))))
        freqs = np.fft.rfftfreq(len(seg), 1 / sr)
        # toms live low; ignore stick-click highs
        band = freqs < 1500
        cents.append(float(np.sum(freqs[band] * spec[band]) / (np.sum(spec[band]) + 1e-9)))
    cents = np.array(cents)
    if len(cents) < 6 or np.ptp(cents) < 15:
        return np.full(len(cents), 3)  # not enough spread: put everything on blue
    lo, hi = np.percentile(cents, [33, 66])
    return np.where(cents >= hi, 2, np.where(cents >= lo, 3, 4))


def transcribe_drums(parts: dict[str, Path]) -> list[RawNote]:
    notes: list[RawNote] = []
    for part, (lane, cymbal, gap, bleed) in PARTS.items():
        times, strength, samples, _ = _hits(parts[part], gap, bleed)
        if part == "toms":
            lanes = _tom_lanes(parts[part], samples)
        else:
            lanes = np.full(len(times), lane)
        log.info("drums/%s: %d hits", part, len(times))
        for t, s, ln in zip(times, strength, lanes):
            notes.append(RawNote(float(t), int(ln), 0.0, cymbal, float(s)))
    notes.sort(key=lambda n: n.time)
    return notes
