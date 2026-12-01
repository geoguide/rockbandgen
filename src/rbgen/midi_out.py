"""Write a Rock Band / YARG / Clone Hero compatible notes.mid."""

from __future__ import annotations

from pathlib import Path

import mido

from .models import TPQ, Chart, Note
from .tempo import TempoMap

DIFF_BASE = {"expert": 96, "hard": 84, "medium": 72, "easy": 60}
DIFF_INDEX = {"easy": 0, "medium": 1, "hard": 2, "expert": 3}
TOM_MARKER = {2: 110, 3: 111, 4: 112}  # yellow / blue / green tom
OVERDRIVE = 116
TRACK_NAMES = {"drums": "PART DRUMS", "guitar": "PART GUITAR", "bass": "PART BASS"}
SHORT = TPQ // 8  # written length of a non-sustained note

# Event = (tick, order, message); order puts note_offs before note_ons at a tick
Event = tuple[int, int, mido.Message | mido.MetaMessage]


def _to_track(name: str, events: list[Event]) -> mido.MidiTrack:
    track = mido.MidiTrack()
    track.append(mido.MetaMessage("track_name", name=name, time=0))
    last = 0
    for tick, _, msg in sorted(events, key=lambda e: (e[0], e[1])):
        track.append(msg.copy(time=tick - last))
        last = tick
    track.append(mido.MetaMessage("end_of_track", time=0))
    return track


def _note(events: list[Event], tick: int, pitch: int, length: int, vel: int = 100) -> None:
    length = max(1, length)
    events.append((tick, 1, mido.Message("note_on", note=pitch, velocity=vel, time=0)))
    events.append((tick + length, 0, mido.Message("note_off", note=pitch, velocity=0, time=0)))


def _text(events: list[Event], tick: int, text: str) -> None:
    events.append((tick, 2, mido.MetaMessage("text", text=text, time=0)))


def _short_len(notes: list[Note], i: int) -> int:
    """A short note length that never overlaps the next note in the same lane."""
    n = notes[i]
    for m in notes[i + 1 :]:
        if m.lane == n.lane and m.tick > n.tick:
            return max(1, min(SHORT, m.tick - n.tick - 1))
    return SHORT


def _overdrive_phrases(expert: list[Note], measures: list[int], offset: int) -> list[tuple[int, int]]:
    """One overdrive phrase roughly every 8 measures, staggered per instrument."""
    ticks = sorted({n.tick for n in expert})
    phrases = []
    for m in range(4 + offset, len(measures) - 1, 8):
        start, end = measures[m], measures[m + 1]
        inside = [t for t in ticks if start <= t < end]
        if len(inside) >= 2:
            phrases.append((inside[0], inside[-1] + 1))
    return phrases


def _instrument_track(inst: str, chart: dict[str, list[Note]], measures: list[int], od_offset: int):
    events: list[Event] = []
    if inst == "drums":
        for diff, idx in DIFF_INDEX.items():
            _text(events, 0, f"[mix {idx} drums0]")
        tom_ticks: dict[int, set[int]] = {}
        for notes in chart.values():
            for n in notes:
                if n.lane in TOM_MARKER and not n.cymbal:
                    tom_ticks.setdefault(n.lane, set()).add(n.tick)
        for lane, ticks in tom_ticks.items():
            for t in sorted(ticks):
                _note(events, t, TOM_MARKER[lane], SHORT // 2)

    for diff, notes in chart.items():
        notes = sorted(notes)
        base = DIFF_BASE[diff]
        for i, n in enumerate(notes):
            length = n.length if (n.length and inst != "drums") else _short_len(notes, i)
            _note(events, n.tick, base + n.lane, length)

    for start, end in _overdrive_phrases(chart.get("expert", []), measures, od_offset):
        _note(events, start, OVERDRIVE, end - start)
    return _to_track(TRACK_NAMES[inst], events)


PHRASE = 105  # vocal phrase marker


def _vocals_track(phrases) -> mido.MidiTrack:
    events: list[Event] = []
    for ph in phrases:
        _note(events, ph.start, PHRASE, ph.end - ph.start)
        for n in ph.notes:
            # lyric sits on the same tick as its note
            events.append((n.tick, 1, mido.MetaMessage("lyrics", text=n.lyric, time=0)))
            _note(events, n.tick, n.pitch, n.length)
    return _to_track("PART VOCALS", events)


def write_notes_mid(path: Path, chart: Chart, tempo: TempoMap, title: str, vocals=None) -> None:
    mid = mido.MidiFile(type=1, ticks_per_beat=TPQ)

    # Tempo track
    events: list[Event] = []
    for tick, num in tempo.time_sigs:
        events.append((tick, 0, mido.MetaMessage("time_signature", numerator=num, denominator=4, time=0)))
    for tick, us in tempo.tempo_events():
        events.append((tick, 1, mido.MetaMessage("set_tempo", tempo=us, time=0)))
    mid.tracks.append(_to_track(title, events))

    measures = tempo.measure_ticks()
    for offset, inst in enumerate(("drums", "bass", "guitar")):
        if inst in chart and chart[inst].get("expert"):
            mid.tracks.append(_instrument_track(inst, chart[inst], measures, offset * 2))
    if vocals:
        mid.tracks.append(_vocals_track(vocals))

    # EVENTS: music start/end, plus a section marker every 8 measures so
    # practice mode has something to jump between.
    all_ticks = [n.tick for c in chart.values() for notes in c.values() for n in notes]
    all_ticks += [n.tick for p in (vocals or []) for n in p.notes]
    first = min(all_ticks, default=0)
    last = max(all_ticks, default=tempo.end_tick)
    ev: list[Event] = []
    start_measure = max([m for m in measures if m <= first], default=0)
    _text(ev, start_measure, "[music_start]")
    sec = 1
    for i, m in enumerate(measures):
        if m >= start_measure and m <= last and (i % 8 == 0 or m == start_measure):
            _text(ev, m, f"[section Section {sec}]")
            sec += 1
    after = [m for m in measures if m > last]
    end_tick = after[0] if after else last + 4 * TPQ
    _text(ev, end_tick, "[music_end]")
    _text(ev, end_tick + 1, "[end]")
    mid.tracks.append(_to_track("EVENTS", ev))

    # BEAT track (12 = downbeat, 13 = other beats)
    bt: list[Event] = []
    for tick, down in tempo.beat_ticks():
        if tick > end_tick:
            break
        _note(bt, tick, 12 if down else 13, TPQ // 4)
    mid.tracks.append(_to_track("BEAT", bt))

    mid.save(path)
