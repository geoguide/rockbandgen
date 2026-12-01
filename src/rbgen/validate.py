"""Sanity checks and stats for a finished chart."""

from __future__ import annotations

from collections import Counter, defaultdict

import numpy as np

from .models import DIFFICULTIES, TPQ, Chart
from .tempo import TempoMap

MAX_LANE = {"expert": 4, "hard": 4, "medium": 3, "easy": 2}


def nps_peak(times: np.ndarray, window: float = 2.0) -> float:
    if len(times) == 0:
        return 0.0
    j, best = 0, 0
    for i in range(len(times)):
        while times[i] - times[j] > window:
            j += 1
        best = max(best, i - j + 1)
    return best / window


def tier(avg_nps: float) -> int:
    """Rough 0-6 difficulty tier for song.ini, from Expert notes per second."""
    for t, limit in enumerate((1.5, 2.5, 3.5, 4.5, 6.0, 8.0)):
        if avg_nps < limit:
            return t
    return 6


def validate(chart: Chart, tempo: TempoMap) -> tuple[list[str], list[dict]]:
    issues: list[str] = []
    stats: list[dict] = []
    end = tempo.end_tick
    for inst, diffs in chart.items():
        for diff in DIFFICULTIES:
            notes = diffs.get(diff, [])
            where = f"{inst}/{diff}"
            if not notes:
                issues.append(f"{where}: no notes")
                continue
            by_tick: dict[int, list] = defaultdict(list)
            for n in notes:
                by_tick[n.tick].append(n)
            if any(n.tick > end for n in notes):
                issues.append(f"{where}: notes after the end of the audio")
            dupes = sum(c - 1 for c in Counter((n.tick, n.lane) for n in notes).values() if c > 1)
            if dupes:
                issues.append(f"{where}: {dupes} duplicate notes")
            if inst == "drums":
                too_many = sum(1 for g in by_tick.values() if sum(1 for n in g if n.lane) > 2)
                if too_many:
                    issues.append(f"{where}: {too_many} hits need more than two hands")
            else:
                if any(n.lane > MAX_LANE[diff] for n in notes):
                    issues.append(f"{where}: lanes above {MAX_LANE[diff]} used")
                if diff == "easy" and any(len(g) > 1 for g in by_tick.values()):
                    issues.append(f"{where}: chords on Easy")
            times = tempo.tick_to_time(np.array(sorted({n.tick for n in notes})))
            span = max(float(times[-1] - times[0]), 1.0)
            lanes = Counter(n.lane for n in notes)
            stats.append(
                {
                    "part": where,
                    "notes": len(notes),
                    "avg_nps": round(len(times) / span, 2),
                    "peak_nps": round(nps_peak(times), 2),
                    "chords": sum(1 for g in by_tick.values() if len([n for n in g if inst != "drums" or n.lane]) > 1),
                    "sustains": sum(1 for n in notes if n.length >= TPQ // 2),
                    "lanes": " ".join(f"{k}:{lanes[k]}" for k in sorted(lanes)),
                    "first_s": round(float(times[0]), 1),
                    "last_s": round(float(times[-1]), 1),
                }
            )
    # each level should be easier than the one above it
    for inst in chart:
        counts = [len(chart[inst].get(d, [])) for d in DIFFICULTIES]
        if any(b > a for a, b in zip(counts, counts[1:])):
            issues.append(f"{inst}: a lower difficulty has more notes than a higher one {counts}")
    return issues, stats
