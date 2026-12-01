"""Quantize raw notes onto the tempo grid and make them playable."""

from __future__ import annotations

from collections import defaultdict

from .models import TPQ, Note, RawNote
from .tempo import TempoMap, quantize_tick

HAND_ORDER = {1: 0, 4: 1, 2: 2, 3: 3}  # snare, green, yellow, blue
SUSTAIN_MIN = TPQ // 2


def quantize(raw: list[RawNote], tempo: TempoMap, triplets: bool = True) -> list[Note]:
    out = []
    for r in raw:
        tick = quantize_tick(float(tempo.time_to_tick(r.time)), triplets)
        if tick < 0:
            continue
        length = 0
        if r.duration > 0:
            end = quantize_tick(float(tempo.time_to_tick(r.time + r.duration)), triplets)
            length = end - tick if end - tick >= SUSTAIN_MIN else 0
        out.append(Note(tick, r.lane, length, r.cymbal, r.strength))
    return out


def clean_drums(notes: list[Note]) -> list[Note]:
    by_tick: dict[int, list[Note]] = defaultdict(list)
    for n in notes:
        by_tick[n.tick].append(n)
    out: list[Note] = []
    for tick, group in sorted(by_tick.items()):
        lanes: dict[int, Note] = {}
        toms: list[Note] = []
        for n in sorted(group, key=lambda n: -n.strength):
            if n.lane >= 2 and not n.cymbal:
                toms.append(n)
            elif n.lane not in lanes:
                lanes[n.lane] = Note(tick, n.lane, 0, n.cymbal and n.lane >= 2, n.strength)
        # a tom can't share a color with a cymbal; slide it to a free tom pad
        for t in toms:
            for lane in (t.lane, 3, 4, 2):
                if lane not in lanes:
                    lanes[lane] = Note(tick, lane, 0, False, t.strength)
                    break
        hands = sorted((n for n in lanes.values() if n.lane), key=lambda n: (HAND_ORDER[n.lane], -n.strength))
        out.extend(hands[:2])  # two sticks
        if 0 in lanes:
            out.append(lanes[0])
    return sorted(out)


def clean_fretted(notes: list[Note], max_chord: int = 3) -> list[Note]:
    by_tick: dict[int, dict[int, Note]] = defaultdict(dict)
    for n in notes:
        prev = by_tick[n.tick].get(n.lane)
        if prev is None or n.length > prev.length:
            by_tick[n.tick][n.lane] = Note(n.tick, n.lane, n.length, False, n.strength)
    out: list[Note] = []
    ticks = sorted(by_tick)
    for i, t in enumerate(ticks):
        chord = sorted(by_tick[t].values(), key=lambda n: n.lane)
        if len(chord) > max_chord:
            chord = [chord[0], chord[len(chord) // 2], chord[-1]][:max_chord]
        length = max(n.length for n in chord)
        # sustains end before the next note
        if length and i + 1 < len(ticks):
            room = ticks[i + 1] - t - TPQ // 8
            length = room if length > room else length
            if length < SUSTAIN_MIN:
                length = 0
        for n in chord:
            out.append(Note(t, n.lane, length, False, n.strength))
    return out
