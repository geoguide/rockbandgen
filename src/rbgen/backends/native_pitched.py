"""Native guitar/bass transcription: basic-pitch notes -> 5 fret lanes.

There is no "correct" fret for a pitch in Rock Band. Charters map the
*shape* of a riff: higher notes go further right, repeated notes repeat a
fret, and a rising line climbs the frets. So we:

1. group basic-pitch notes that start together into one onset (a chord),
2. place each onset by where its pitch sits within the local range of the
   part (a sliding window), and
3. fix up the contour so pitch going up/down/same moves the lane the same way.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from ..models import RawNote

log = logging.getLogger(__name__)

CHORD_WINDOW = 0.035  # notes starting within this many seconds are one strum
WINDOW = 4.0  # seconds either side for the local pitch range


@dataclass
class Onset:
    time: float
    pitches: list[int]
    duration: float
    amp: float


def _basic_pitch(stem: Path, work: Path, kind: str) -> list[tuple[float, float, int, float]]:
    """Run basic-pitch in its sidecar venv (it needs numpy<2 / old TF-era deps)."""
    import json
    import subprocess

    from ..paths import BP_PYTHON

    cache = work / f"basicpitch_{kind}.json"
    if not cache.exists():
        if not BP_PYTHON.exists():
            raise RuntimeError("basic-pitch sidecar missing. Run scripts/setup.sh")
        lo, hi = (28.0, 400.0) if kind == "bass" else (70.0, 1400.0)
        runner = Path(__file__).with_name("bp_runner.py")
        subprocess.run(
            [str(BP_PYTHON), "-I", str(runner), str(stem), str(cache), str(lo), str(hi)],
            check=True,
            capture_output=True,
        )
    return [tuple(x) for x in json.loads(cache.read_text())]


def _onsets(notes: list[tuple[float, float, int, float]], mono: bool, min_amp: float) -> list[Onset]:
    notes = sorted(n for n in notes if n[3] >= min_amp)
    out: list[Onset] = []
    for s, e, p, a in notes:
        if out and s - out[-1].time < CHORD_WINDOW:
            o = out[-1]
            o.pitches.append(p)
            o.duration = max(o.duration, e - s)
            o.amp = max(o.amp, a)
        else:
            out.append(Onset(s, [p], e - s, a))
    # drop onsets too close together to be real picking (basic-pitch double-hits)
    clean: list[Onset] = []
    for o in out:
        if clean and o.time - clean[-1].time < 0.06:
            if o.amp > clean[-1].amp:
                clean[-1] = o
            continue
        clean.append(o)
    for o in clean:
        o.pitches = sorted(set(o.pitches))
        if mono:
            o.pitches = o.pitches[:1]
    return clean


def _lanes(onsets: list[Onset]) -> list[int]:
    if not onsets:
        return []
    times = np.array([o.time for o in onsets])
    roots = np.array([o.pitches[0] for o in onsets], dtype=float)
    lanes: list[int] = []
    for i, o in enumerate(onsets):
        m = (times >= o.time - WINDOW) & (times <= o.time + WINDOW)
        lo, hi = np.percentile(roots[m], [10, 90])
        span = max(hi - lo, 5.0)  # under a 4th of range: don't spread across all frets
        centre = (lo + hi) / 2
        lane = int(np.clip(round(2 + (roots[i] - centre) / span * 4), 0, 4))
        if lanes:
            prev_p, prev_l = roots[i - 1], lanes[-1]
            if roots[i] == prev_p:
                lane = prev_l
            elif roots[i] > prev_p and lane <= prev_l:
                lane = min(prev_l + 1, 4)
            elif roots[i] < prev_p and lane >= prev_l:
                lane = max(prev_l - 1, 0)
        lanes.append(lane)
    return lanes


def transcribe_pitched(stem: Path, work: Path, kind: str) -> list[RawNote]:
    raw = _basic_pitch(stem, work, kind)
    amps = np.array([n[3] for n in raw]) if raw else np.array([0.0])
    min_amp = float(np.percentile(amps, 25)) if len(amps) > 20 else 0.0
    onsets = _onsets(raw, mono=(kind == "bass"), min_amp=min_amp)
    lanes = _lanes(onsets)
    notes: list[RawNote] = []
    for o, lane in zip(onsets, lanes):
        dur = o.duration if o.duration > 0.35 else 0.0
        notes.append(RawNote(o.time, lane, dur, False, o.amp))
        # wide strums become 2-note chords (power-chord shape)
        if kind != "bass" and len(o.pitches) >= 3 and o.pitches[-1] - o.pitches[0] >= 7:
            second = lane + 1 if lane < 4 else lane - 1
            notes.append(RawNote(o.time, second, dur, False, o.amp))
    log.info("%s: %d onsets from %d basic-pitch notes", kind, len(onsets), len(raw))
    return notes
