"""Compare a generated notes.mid against a human-charted reference."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from .midi_in import read_chart
from .models import DIFFICULTIES


def _match(ref: list[tuple[float, int]], est: list[tuple[float, int]], tol: float, use_lane: bool) -> int:
    """Greedy one-to-one matching within `tol` seconds. Returns # of hits."""
    used = [False] * len(est)
    hits = 0
    j0 = 0
    for t, lane in ref:
        while j0 < len(est) and est[j0][0] < t - tol:
            j0 += 1
        j = j0
        while j < len(est) and est[j][0] <= t + tol:
            if not used[j] and (not use_lane or est[j][1] == lane):
                used[j] = True
                hits += 1
                break
            j += 1
    return hits


def _f1(hits: int, n_ref: int, n_est: int) -> tuple[float, float, float]:
    p = hits / n_est if n_est else 0.0
    r = hits / n_ref if n_ref else 0.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return p, r, f


def _best_offset(ref_t: np.ndarray, est_t: np.ndarray, tol: float) -> float:
    """Charts can be offset by an audio delay; search +-300ms for the best alignment."""
    best, best_hits = 0.0, -1
    ref = [(float(t), 0) for t in ref_t]
    for off in np.arange(-0.3, 0.301, 0.01):
        hits = _match(ref, [(float(t) + off, 0) for t in est_t], tol, False)
        if hits > best_hits:
            best, best_hits = float(off), hits
    return best


def score(generated: Path, reference: Path, tol: float = 0.05) -> list[dict]:
    gen, ref = read_chart(generated), read_chart(reference)
    rows = []
    for inst in ("drums", "guitar", "bass"):
        if inst not in gen or inst not in ref:
            continue
        r_exp = sorted({n.time for n in ref[inst]["expert"]})
        g_exp = sorted({n.time for n in gen[inst]["expert"]})
        if not r_exp or not g_exp:
            continue
        off = _best_offset(np.array(r_exp), np.array(g_exp), tol)
        for diff in DIFFICULTIES:
            r = [(n.time, n.lane) for n in ref[inst][diff]]
            g = sorted((n.time + off, n.lane) for n in gen[inst][diff])
            r_on = sorted({(round(t, 3), 0) for t, _ in r})
            g_on = sorted({(round(t, 3), 0) for t, _ in g})
            _, _, f_on = _f1(_match(r_on, g_on, tol, False), len(r_on), len(g_on))
            p, rc, f_lane = _f1(_match(sorted(r), g, tol, True), len(r), len(g))
            rows.append(
                {
                    "part": f"{inst}/{diff}",
                    "ref_notes": len(r),
                    "gen_notes": len(g),
                    "onset_f1": round(f_on, 3),
                    "note_f1": round(f_lane, 3),
                    "precision": round(p, 3),
                    "recall": round(rc, 3),
                    "offset_ms": round(off * 1000),
                }
            )
    return rows
