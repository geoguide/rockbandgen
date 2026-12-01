"""Put looked-up lyrics on Whisper's word timing.

The looked-up lyrics decide *which* words get charted. Whisper only says
*when* they're sung. Whisper-only words (misheard, backing vocals) are
dropped, and lyric words Whisper missed get times interpolated between
their neighbours.

When the lyrics come with line timestamps (LRC), each line is matched only
against Whisper words near that line's time, so a chorus that repeats four
times can't grab timing from the wrong chorus.

Standard library only: this runs inside STRUM's venv as well as ours.
"""

from __future__ import annotations

import re
from difflib import SequenceMatcher
from statistics import median


def clean(w: str) -> str:
    return re.sub(r"[^\w']", "", w.lower()).replace("'", "")


def tokens(text: str) -> list[str]:
    return [w for w in text.split() if clean(w)]


def _match(lyr: list[str], heard: list[dict]) -> dict[int, int]:
    """lyric index -> whisper index, for words that line up."""
    a = [clean(w) for w in lyr]
    b = [clean(w["word"]) for w in heard]
    pairs: dict[int, int] = {}
    for tag, i1, i2, j1, j2 in SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag == "equal":
            pairs.update({i1 + k: j1 + k for k in range(i2 - i1)})
        elif tag == "replace" and i2 - i1 == j2 - j1:
            # same number of words, different spelling: Whisper misheard them
            for k in range(i2 - i1):
                x, y = a[i1 + k], b[j1 + k]
                if x[:1] == y[:1] or SequenceMatcher(None, x, y).ratio() >= 0.5:
                    pairs[i1 + k] = j1 + k
    return pairs


def _fill(words: list[str], anchors: dict[int, tuple[float, float]], lo: float, hi: float,
          per_word: float = 0.35) -> list[dict]:
    """Give every word a time, interpolating between anchored neighbours."""
    out: list[dict] = []
    n = len(words)
    i = 0
    while i < n:
        if i in anchors:
            s, e = anchors[i]
            out.append({"word": words[i], "start": s, "end": e})
            i += 1
            continue
        j = i
        while j < n and j not in anchors:
            j += 1
        left = out[-1]["end"] if out else lo
        right = anchors[j][0] if j < n else min(hi, left + per_word * (j - i))
        right = max(right, left + 0.05 * (j - i))
        step = (right - left) / (j - i)
        for k in range(i, j):
            s = left + step * (k - i)
            out.append({"word": words[k], "start": s, "end": s + step * 0.9})
        i = j
    return out


def _lrc_offset(lines: list[tuple[float, list[str]]], heard: list[dict]) -> float:
    """Shift that makes the most line openings land on Whisper hearing that word.

    Every (line's first word, same word heard) pair votes for an offset; the
    offset that lines up the most lines wins. Repeated choruses vote for wrong
    offsets too, but only the true one gets votes from every line.
    """
    firsts = [(t, clean(ws[0])) for t, ws in lines]
    by_word: dict[str, list[float]] = {}
    for h in heard:
        by_word.setdefault(clean(h["word"]), []).append(h["start"])
    cands = {round(s - t, 1) for t, w in firsts for s in by_word.get(w, []) if abs(s - t) < 60}
    if not cands:
        return 0.0

    def votes(off: float) -> int:
        return sum(1 for t, w in firsts if any(abs(s - (t + off)) < 0.6 for s in by_word.get(w, [])))

    best = max(sorted(cands, key=abs), key=votes)
    near = [s - t - best for t, w in firsts for s in by_word.get(w, []) if abs(s - t - best) < 0.6]
    return best + (median(near) if near else 0.0)


def align(heard: list[dict], text: str, synced: list[tuple[float, str]] | None = None) -> list[dict]:
    """heard: Whisper words [{word, start, end}]. Returns lyric words with times."""
    heard = sorted(heard, key=lambda w: w["start"])
    if not heard:
        return []
    if not synced:
        lyr = tokens(text)
        pairs = _match(lyr, heard)
        if len(pairs) < 0.3 * len(lyr):
            return heard  # lyrics don't fit this recording; trust what was heard
        anchors = {i: (heard[j]["start"], heard[j]["end"]) for i, j in pairs.items()}
        return _fill(lyr, anchors, heard[0]["start"], heard[-1]["end"])

    lines = [(t, tokens(s)) for t, s in synced if tokens(s)]
    # the LRC may be timed against a different cut of the song (longer intro,
    # radio edit), so measure its offset from the line starts Whisper agrees on
    offset = _lrc_offset(lines, heard)

    out: list[dict] = []
    for li, (t, ws) in enumerate(lines):
        lo = t + offset
        hi = (lines[li + 1][0] + offset) if li + 1 < len(lines) else lo + 0.6 * len(ws) + 2
        near = [w for w in heard if lo - 1.0 <= w["start"] < hi + 0.5]
        if out:
            near = [w for w in near if w["start"] >= out[-1]["end"] - 0.05]
        pl = _match(ws, near)
        anchors = {i: (near[j]["start"], near[j]["end"]) for i, j in pl.items()}
        start = max(lo, out[-1]["end"]) if out else lo
        out += _fill(ws, anchors, start, hi)
    return out
