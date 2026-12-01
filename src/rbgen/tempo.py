"""Beat tracking and the tempo map.

The tempo map is built so every detected beat lands exactly on a quarter-note
tick. That means the highway lines up with the real song even when the tempo
drifts (live drummers, no click track), and quantizing notes to the grid is
just rounding in tick space.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from .models import TPQ


@dataclass
class TempoMap:
    # Seconds of every grid beat, including synthetic lead-in beats before the
    # first detected beat and extrapolated beats after the last one.
    grid: np.ndarray
    # (tick, numerator) time signature changes, denominator always 4
    time_sigs: list[tuple[int, int]] = field(default_factory=list)
    end_time: float = 0.0

    # ---- conversions -------------------------------------------------------
    def time_to_tick(self, t: float | np.ndarray) -> np.ndarray:
        idx = np.arange(len(self.grid), dtype=float)
        return np.interp(t, self.grid, idx) * TPQ

    def tick_to_time(self, tick: float | np.ndarray) -> np.ndarray:
        idx = np.arange(len(self.grid), dtype=float)
        return np.interp(np.asarray(tick, dtype=float) / TPQ, idx, self.grid)

    @property
    def end_tick(self) -> int:
        return int(round(float(self.time_to_tick(self.end_time))))

    # ---- MIDI-facing views -------------------------------------------------
    def tempo_events(self) -> list[tuple[int, int]]:
        """(tick, microseconds per quarter) at every beat, deduped."""
        out: list[tuple[int, int]] = []
        for i in range(len(self.grid) - 1):
            us = int(round((self.grid[i + 1] - self.grid[i]) * 1_000_000))
            if not out or abs(out[-1][1] - us) > 0:
                out.append((i * TPQ, us))
        return out

    def measure_ticks(self) -> list[int]:
        """Tick of every measure start up to the end of the song."""
        end = self.end_tick
        ticks: list[int] = []
        sigs = sorted(self.time_sigs) or [(0, 4)]
        for n, (start, num) in enumerate(sigs):
            stop = sigs[n + 1][0] if n + 1 < len(sigs) else end + num * TPQ
            t = start
            while t < stop:
                ticks.append(t)
                t += num * TPQ
        return [t for t in ticks if t <= end]

    def beat_ticks(self) -> list[tuple[int, bool]]:
        """(tick, is_downbeat) for every beat, for the BEAT track."""
        downs = set(self.measure_ticks())
        return [(t, t in downs) for t in range(0, self.end_tick + 1, TPQ)]

    # ---- persistence -------------------------------------------------------
    def save(self, path: Path) -> None:
        path.write_text(
            json.dumps(
                {
                    "grid": self.grid.tolist(),
                    "time_sigs": self.time_sigs,
                    "end_time": self.end_time,
                }
            )
        )

    @classmethod
    def load(cls, path: Path) -> TempoMap:
        d = json.loads(path.read_text())
        return cls(np.array(d["grid"]), [tuple(x) for x in d["time_sigs"]], d["end_time"])


def detect_beats(audio_path: Path, device: str = "cpu") -> tuple[np.ndarray, np.ndarray]:
    """Run beat-this on a file. Returns (beats, downbeats) in seconds."""
    from beat_this.inference import File2Beats

    f2b = File2Beats(checkpoint_path="final0", device=device, dbn=False)
    beats, downbeats = f2b(str(audio_path))
    return np.asarray(beats, dtype=float), np.asarray(downbeats, dtype=float)


def _maybe_steady(beats: np.ndarray, max_resid: float = 0.025) -> np.ndarray:
    """If the song is basically on a click, use a perfectly steady grid.

    Detected beats jitter by a few ms; for click-track songs that jitter only
    makes the highway wobble, so fit a line and use it when it fits well.
    """
    if len(beats) < 8:
        return beats
    i = np.arange(len(beats))
    b, a = np.polyfit(i, beats, 1)
    fitted = a + b * i
    if np.max(np.abs(fitted - beats)) < max_resid:
        return fitted
    return beats


BPM_RANGE = (90.0, 200.0)


def _normalize_octave(beats: np.ndarray, downbeats: np.ndarray) -> np.ndarray:
    """Beat trackers often lock onto half or double time. Charts want the beat
    the drummer counts, which for almost all rock/pop is 90 to 200 BPM. Getting
    this wrong makes the 16th grid too coarse (or too fine) and the reductions
    feel wrong."""
    bpm = 60.0 / float(np.median(np.diff(beats)))
    while bpm < BPM_RANGE[0]:
        mids = (beats[:-1] + beats[1:]) / 2
        beats = np.sort(np.concatenate([beats, mids]))
        bpm *= 2
    while bpm >= BPM_RANGE[1]:
        # keep the phase that contains more downbeats
        def hits(b):
            return sum(np.min(np.abs(b - d)) < 0.03 for d in downbeats) if len(downbeats) else 0

        beats = max((beats[0::2], beats[1::2]), key=hits)
        bpm /= 2
    return beats


def _regularize(beats: np.ndarray) -> np.ndarray:
    """Make beat spacing locally consistent.

    Trackers sometimes switch between half and full time mid-song. Walk the
    beats keeping a rolling beat length; take the detected beat closest to
    where the next one should be, skip extras, and fill gaps.
    """
    if len(beats) < 8:
        return beats
    ibi = float(np.median(np.diff(beats)))
    out = [float(beats[0])]
    recent = [ibi] * 8
    i = 1
    while i < len(beats):
        m = float(np.median(recent))
        expected = out[-1] + m
        cands = [j for j in range(i, len(beats)) if beats[j] <= out[-1] + 1.35 * m]
        good = [j for j in cands if beats[j] >= out[-1] + 0.65 * m]
        if good:
            j = min(good, key=lambda k: abs(beats[k] - expected))
            out.append(float(beats[j]))
            i = j + 1
        elif i < len(beats) and beats[i] > out[-1] + 1.35 * m:
            out.append(expected)  # missed beat: fill at the expected spot
        else:
            i = (cands[-1] + 1) if cands else i + 1  # only too-close beats: skip them
            continue
        recent = recent[1:] + [out[-1] - out[-2]]
    return np.array(out)


def _dominant_meter(down_idx: list[int]) -> int:
    """Beats per bar, from the most common gap between downbeats."""
    gaps = np.diff(down_idx)
    gaps = gaps[(gaps >= 2) & (gaps <= 16)]
    if len(gaps) == 0:
        return 4
    vals, counts = np.unique(gaps, return_counts=True)
    meter = int(vals[np.argmax(counts)])
    while meter > 6 and meter % 2 == 0:  # downbeats every 2 bars after octave fix
        meter //= 2
    return meter if 2 <= meter <= 7 else 4


def build_tempo_map(
    beats: np.ndarray, downbeats: np.ndarray, song_length: float, steady: bool = True
) -> TempoMap:
    beats = np.sort(np.asarray(beats, dtype=float))
    downbeats = np.asarray(downbeats, dtype=float)
    if len(beats) < 4:
        raise ValueError(f"Only found {len(beats)} beats, can't build a tempo map")
    beats = _normalize_octave(beats, downbeats)
    beats = _regularize(beats)
    if steady:
        beats = _maybe_steady(beats)

    # Synthetic lead-in beats from t=0 to the first detected beat.
    # A sliver before the first beat would read as a crazy-fast first beat,
    # so fold it in (the first beat just gets a bit longer).
    first_ibi = beats[1] - beats[0]
    if 0 < beats[0] <= 0.5 * first_ibi + 1e-3:
        beats = beats[1:]
    t0 = beats[0]
    n_lead = max(1, int(round(t0 / first_ibi))) if t0 > 0.01 else 0
    lead = np.linspace(0.0, t0, n_lead, endpoint=False) if n_lead else np.array([])

    # Extrapolate past the last beat so notes near the end still convert.
    last_ibi = float(np.median(np.diff(beats[-8:])))
    n_tail = int(np.ceil((song_length - beats[-1]) / last_ibi)) + 8
    tail = beats[-1] + last_ibi * np.arange(1, n_tail + 1)
    grid = np.concatenate([lead, beats, tail])

    # One meter for the whole song. Downbeat detection is too noisy to trust
    # bar-by-bar changes, and a wobbly measure grid reads worse than a
    # slightly wrong one. Phase comes from the most-agreed-upon downbeat slot.
    beat_offset = len(lead)
    down_idx = sorted({int(np.argmin(np.abs(beats - d))) for d in downbeats})
    meter = _dominant_meter(down_idx)
    if down_idx:
        phases = np.bincount(np.array(down_idx) % meter, minlength=meter)
        phase = int(np.argmax(phases))
    else:
        phase = 0
    pre = (beat_offset + phase) % meter  # beats in the pickup measure
    time_sigs = [(0, pre), (pre * TPQ, meter)] if pre else [(0, meter)]
    return TempoMap(grid=grid, time_sigs=time_sigs, end_time=song_length)


def quantize_tick(tick: float, allow_triplets: bool = True) -> int:
    """Snap to the 16th grid, or the 8th-triplet grid if it fits much better."""
    straight = int(round(tick / (TPQ // 4)) * (TPQ // 4))
    if not allow_triplets:
        return straight
    trip = int(round(tick / (TPQ // 3)) * (TPQ // 3))
    e_s, e_t = abs(tick - straight), abs(tick - trip)
    if e_s > TPQ / 20 and e_t < 0.4 * e_s:
        return trip
    return straight
