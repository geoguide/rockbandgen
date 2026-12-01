"""Read a RB/CH notes.mid back into RawNotes (seconds), per instrument and difficulty."""

from __future__ import annotations

from bisect import bisect_right
from pathlib import Path

import mido

from .midi_out import DIFF_BASE, TOM_MARKER, TRACK_NAMES
from .models import RawNote

NAME_TO_INST = {v: k for k, v in TRACK_NAMES.items()}
NAME_TO_INST["PART RHYTHM"] = "rhythm"
NAME_TO_INST["PART GUITAR COOP"] = "guitar_coop"


class _Clock:
    """Tick -> seconds using the tempo map in the first track."""

    def __init__(self, mid: mido.MidiFile):
        self.tpq = mid.ticks_per_beat
        tempos = [(0, 500_000)]
        tick = 0
        for msg in mid.tracks[0]:
            tick += msg.time
            if msg.type == "set_tempo":
                if tempos and tempos[-1][0] == tick:
                    tempos[-1] = (tick, msg.tempo)
                else:
                    tempos.append((tick, msg.tempo))
        self.ticks = [t for t, _ in tempos]
        self.tempos = [us for _, us in tempos]
        self.secs = [0.0]
        for i in range(1, len(tempos)):
            dt = self.ticks[i] - self.ticks[i - 1]
            self.secs.append(self.secs[-1] + dt * self.tempos[i - 1] / 1e6 / self.tpq)

    def __call__(self, tick: int) -> float:
        i = bisect_right(self.ticks, tick) - 1
        return self.secs[i] + (tick - self.ticks[i]) * self.tempos[i] / 1e6 / self.tpq


def read_chart(path: Path) -> dict[str, dict[str, list[RawNote]]]:
    mid = mido.MidiFile(str(path))
    clock = _Clock(mid)
    out: dict[str, dict[str, list[RawNote]]] = {}
    for track in mid.tracks[1:]:
        name = next((m.name for m in track if m.type == "track_name"), "")
        inst = NAME_TO_INST.get(name.strip())
        if not inst:
            continue
        # collect (start, end, pitch)
        tick = 0
        open_: dict[int, int] = {}
        spans: list[tuple[int, int, int]] = []
        for msg in track:
            tick += msg.time
            if msg.type == "note_on" and msg.velocity > 0:
                open_[msg.note] = tick
            elif msg.type in ("note_off", "note_on") and msg.note in open_:
                spans.append((open_.pop(msg.note), tick, msg.note))
        # tom markers can be a short blip on one note or a long range in human charts
        tom_ranges = {
            lane: [(s, e) for s, e, p in spans if p == pitch] for lane, pitch in TOM_MARKER.items()
        }
        diffs: dict[str, list[RawNote]] = {}
        for diff, base in DIFF_BASE.items():
            notes = []
            for s, e, p in spans:
                lane = p - base
                if not 0 <= lane <= 4:
                    continue
                cymbal = False
                if inst == "drums" and lane >= 2:
                    cymbal = not any(a <= s < b for a, b in tom_ranges[lane])
                t = clock(s)
                notes.append(RawNote(t, lane, clock(e) - t, cymbal))
            notes.sort(key=lambda n: (n.time, n.lane))
            diffs[diff] = notes
        out[inst] = diffs
    return out
