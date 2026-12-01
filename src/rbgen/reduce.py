"""Expert -> Hard / Medium / Easy reduction.

Rules follow Rock Band charting conventions:

Guitar / bass
  hard    keep 8th-note grid (16ths only if isolated), chords max 2 notes
  medium  8th grid with a min gap of an 8th, chords max 2, lanes G..B
  easy    quarter grid with a min gap of a quarter, single notes, lanes G..Y

Drums (lanes never move on drums, so tom/cymbal markers stay consistent)
  hard    hands on the 8th grid, kicks at least an 8th apart
  medium  hands on the 8th grid, max one hand + kick per hit,
          kicks at least a quarter apart
  easy    one hand per hit on the quarter grid, kick only when no hand
          plays and at least a half note from the last kick
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable

from .models import DIFFICULTIES, TPQ, Note

EIGHTH = TPQ // 2
QUARTER = TPQ
SUSTAIN_MIN = {"expert": TPQ // 2, "hard": TPQ // 2, "medium": TPQ, "easy": TPQ}


def _by_tick(notes: Iterable[Note]) -> dict[int, list[Note]]:
    groups: dict[int, list[Note]] = defaultdict(list)
    for n in notes:
        groups[n.tick].append(n)
    return dict(sorted(groups.items()))


def _on_grid(tick: int, grid: int) -> bool:
    return tick % grid == 0


def _thin(ticks: list[int], grid: int, min_gap: int, keep_isolated: int | None = None) -> set[int]:
    """Pick ticks that sit on `grid` and are at least `min_gap` apart.

    `keep_isolated`: off-grid ticks survive if nothing else is within this many
    ticks (so a lone syncopated 16th still shows up on Hard).
    """
    kept: list[int] = []
    for i, t in enumerate(ticks):
        on = _on_grid(t, grid)
        if not on and keep_isolated is not None:
            prev_gap = t - ticks[i - 1] if i else 10**9
            next_gap = ticks[i + 1] - t if i + 1 < len(ticks) else 10**9
            on = min(prev_gap, next_gap) >= keep_isolated
        if not on:
            continue
        if kept and t - kept[-1] < min_gap:
            continue
        kept.append(t)
    return set(kept)


# ---------------------------------------------------------------- guitar/bass

def _remap_lane(lane: int, max_lane: int) -> int:
    return int(round(lane * max_lane / 4))


def _reduce_fretted(expert: list[Note], diff: str) -> list[Note]:
    if diff == "expert":
        return sorted(expert)
    groups = _by_tick(expert)
    ticks = list(groups)
    if diff == "hard":
        keep = _thin(ticks, EIGHTH, min_gap=TPQ // 4, keep_isolated=EIGHTH)
        max_chord, max_lane = 2, 4
    elif diff == "medium":
        keep = _thin(ticks, EIGHTH, min_gap=EIGHTH)
        max_chord, max_lane = 2, 3
    else:
        keep = _thin(ticks, QUARTER, min_gap=QUARTER)
        max_chord, max_lane = 1, 2

    out: list[Note] = []
    for t in ticks:
        if t not in keep:
            continue
        chord = sorted(groups[t], key=lambda n: n.lane)
        if len(chord) > max_chord:
            # keep the outer shape of the chord (lowest + highest)
            chord = [chord[0], chord[-1]][:max_chord] if max_chord > 1 else [chord[-1]]
        lanes = sorted({_remap_lane(n.lane, max_lane) for n in chord})
        if max_chord > 1 and len(chord) > 1 and len(lanes) == 1:
            # a chord collapsed onto one lane: spread it back out
            lo = lanes[0]
            lanes = [lo, lo + 1] if lo < max_lane else [lo - 1, lo]
        length = max(n.length for n in chord)
        if length < SUSTAIN_MIN[diff]:
            length = 0
        for lane in lanes:
            out.append(Note(t, lane, length))
    return _fix_overlaps(out)


def _fix_overlaps(notes: list[Note]) -> list[Note]:
    """Cut sustains short so they end before the next note starts."""
    notes = sorted(notes)
    ticks = sorted({n.tick for n in notes})
    nxt = {t: (ticks[i + 1] if i + 1 < len(ticks) else None) for i, t in enumerate(ticks)}
    for n in notes:
        if n.length and nxt[n.tick] is not None:
            room = nxt[n.tick] - n.tick - TPQ // 8
            if n.length > room:
                n.length = room if room >= TPQ // 2 else 0
    return notes


# ---------------------------------------------------------------- drums

HAND_PRIORITY = {1: 0, 4: 1, 2: 2, 3: 3}  # snare, green(crash), yellow, blue


def _reduce_drums(expert: list[Note], diff: str) -> list[Note]:
    if diff == "expert":
        return sorted(expert)
    groups = _by_tick(expert)
    hand_ticks = [t for t, g in groups.items() if any(n.lane != 0 for n in g)]
    kick_ticks = [t for t, g in groups.items() if any(n.lane == 0 for n in g)]

    if diff == "hard":
        hands_keep = _thin(hand_ticks, EIGHTH, min_gap=TPQ // 4, keep_isolated=EIGHTH)
        kicks_keep = _thin(kick_ticks, TPQ // 4, min_gap=EIGHTH)
        max_hands, kick_with_hands = 2, True
    elif diff == "medium":
        hands_keep = _thin(hand_ticks, EIGHTH, min_gap=EIGHTH)
        kicks_keep = _thin(kick_ticks, EIGHTH, min_gap=QUARTER)
        max_hands, kick_with_hands = 1, True
    else:
        hands_keep = _thin(hand_ticks, QUARTER, min_gap=QUARTER)
        kicks_keep = _thin(kick_ticks, QUARTER, min_gap=2 * QUARTER)
        max_hands, kick_with_hands = 1, False

    out: list[Note] = []
    for t, g in groups.items():
        hands = [n for n in g if n.lane != 0]
        has_kick = any(n.lane == 0 for n in g)
        kept_hands: list[Note] = []
        if t in hands_keep and hands:
            hands.sort(key=lambda n: HAND_PRIORITY.get(n.lane, 9))
            kept_hands = hands[:max_hands]
        if has_kick and t in kicks_keep and (kick_with_hands or not kept_hands):
            out.append(Note(t, 0))
        for n in kept_hands:
            out.append(Note(t, n.lane, 0, n.cymbal))
    return sorted(out)


# ---------------------------------------------------------------- entry point

def reduce_all(instrument: str, expert: list[Note]) -> dict[str, list[Note]]:
    fn = _reduce_drums if instrument == "drums" else _reduce_fretted
    return {d: fn(expert, d) for d in DIFFICULTIES}
