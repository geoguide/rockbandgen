import numpy as np
import pytest

from rbgen.cleanup import clean_drums, clean_fretted
from rbgen.midi_in import read_chart
from rbgen.midi_out import write_notes_mid
from rbgen.models import DIFFICULTIES, TPQ, Note
from rbgen.reduce import reduce_all
from rbgen.tempo import build_tempo_map, quantize_tick
from rbgen.validate import validate

S16 = TPQ // 4


def steady_tempo(bpm=120.0, seconds=60.0, offset=0.5):
    ibi = 60 / bpm
    beats = offset + ibi * np.arange(int((seconds - offset) / ibi))
    return build_tempo_map(beats, beats[::4], seconds)


def busy_guitar(bars=8):
    """16th-note run climbing the frets with a 3-note chord every beat."""
    notes = []
    for i in range(bars * 16):
        t = 2 * TPQ + i * S16
        if i % 4 == 0:
            notes += [Note(t, 0), Note(t, 2), Note(t, 4)]
        else:
            notes.append(Note(t, i % 5))
    return notes


def rock_beat(bars=8):
    """Kick on 1/3 (plus 16th pickups), snare 2/4, 16th hats, crash on the 1."""
    notes = []
    for i in range(bars * 16):
        t = 2 * TPQ + i * S16
        notes.append(Note(t, 2, cymbal=True))  # hat every 16th
        pos = i % 16
        if pos in (0, 8, 7, 15):
            notes.append(Note(t, 0))
        if pos in (4, 12):
            notes.append(Note(t, 1))
        if pos == 0:
            notes.append(Note(t, 4, cymbal=True))
    return clean_drums(notes)


def by_tick(notes):
    g = {}
    for n in notes:
        g.setdefault(n.tick, []).append(n)
    return g


def test_guitar_levels_get_easier():
    levels = reduce_all("guitar", clean_fretted(busy_guitar()))
    counts = [len(levels[d]) for d in DIFFICULTIES]
    assert counts == sorted(counts, reverse=True) and counts[0] > counts[-1]
    assert all(len(c) == 1 for c in by_tick(levels["easy"]).values()), "no chords on easy"
    assert max(n.lane for n in levels["easy"]) <= 2
    assert max(n.lane for n in levels["medium"]) <= 3
    assert all(len(c) <= 2 for c in by_tick(levels["hard"]).values())
    assert all(n.tick % TPQ == 0 for n in levels["easy"]), "easy sits on quarter notes"


def test_drums_levels():
    levels = reduce_all("drums", rock_beat())
    for diff in DIFFICULTIES:
        for g in by_tick(levels[diff]).values():
            assert sum(1 for n in g if n.lane) <= 2, f"{diff}: more than two hands"
    for g in by_tick(levels["easy"]).values():
        assert len(g) == 1, "easy: one thing at a time"
    for g in by_tick(levels["medium"]).values():
        assert sum(1 for n in g if n.lane) <= 1
    assert all(n.tick % (TPQ // 2) == 0 for n in levels["medium"])
    # lanes never move on drums
    exp = {(n.tick, n.lane) for n in levels["expert"]}
    for d in DIFFICULTIES[1:]:
        assert {(n.tick, n.lane) for n in levels[d]} <= exp


def test_clean_drums_rules():
    t = 960
    notes = clean_drums([
        Note(t, 2, cymbal=True), Note(t, 2, cymbal=False),  # hat + high tom same color
        Note(t, 1), Note(t, 4, cymbal=True), Note(t, 0),
    ])
    hands = [n for n in notes if n.lane]
    assert len(hands) == 2
    assert {n.lane for n in hands} == {1, 4}, "snare and crash win"
    assert any(n.lane == 0 for n in notes)


def test_tempo_map_lands_beats_on_ticks():
    tm = steady_tempo(bpm=97.0, offset=0.73)
    ticks = tm.time_to_tick(0.73 + (60 / 97.0) * np.arange(10))
    assert np.allclose(ticks % TPQ, 0, atol=1) | np.allclose(ticks % TPQ, TPQ, atol=1)
    assert abs(float(tm.tick_to_time(tm.time_to_tick(12.345))) - 12.345) < 1e-6


def test_drifting_tempo_follows_beats():
    ibis = np.linspace(0.5, 0.42, 120)  # band speeds up
    beats = 0.3 + np.concatenate([[0], np.cumsum(ibis)])
    tm = build_tempo_map(beats, beats[::4], float(beats[-1] + 2))
    for k in (10, 60, 110):
        assert abs(float(tm.time_to_tick(beats[k])) % TPQ) < 1 or abs(float(tm.time_to_tick(beats[k])) % TPQ - TPQ) < 1


def test_half_time_detection_gets_doubled():
    ibi = 0.8  # tracker heard 75 BPM, song is 150
    beats = 0.2 + ibi * np.arange(100)
    tm = build_tempo_map(beats, beats[::4], 85.0)  # downbeats every 2 real bars
    bpm = 60 / np.median(np.diff(tm.grid))
    assert 149 < bpm < 151
    assert [n for _, n in tm.time_sigs][-1] == 4


def test_tracker_switching_octave_midsong():
    half = 0.2 + 0.8 * np.arange(40)  # first half heard at 75 BPM
    full = half[-1] + 0.4 * np.arange(1, 120)  # then locks to the real 150
    beats = np.concatenate([half, full])
    tm = build_tempo_map(beats, beats[::4], float(beats[-1] + 2))
    ibi = np.diff(tm.grid[3:])  # skip the synthetic lead-in before the first beat
    assert 60 / ibi.max() > 145 and 60 / ibi.min() < 155, (60 / ibi.max(), 60 / ibi.min())


def test_missed_beat_gets_filled():
    beats = np.delete(0.5 + 0.5 * np.arange(100), 50)
    tm = build_tempo_map(beats, beats[::4], 52.0)
    assert np.allclose(np.diff(tm.grid[5:80]), 0.5, atol=0.01)


def test_noisy_downbeats_give_one_meter():
    beats = 0.5 + 0.5 * np.arange(200)
    downs = list(beats[::4])
    downs[10] = beats[41]  # detector slips once
    downs.insert(20, beats[83])  # and adds a stray one
    tm = build_tempo_map(beats, np.array(downs), 101.0)
    assert len({n for t, n in tm.time_sigs if t > 0}) == 1


def test_quantize_prefers_straight():
    assert quantize_tick(125) == 120
    assert quantize_tick(158, allow_triplets=True) == 160
    assert quantize_tick(158, allow_triplets=False) == 120


def test_midi_roundtrip(tmp_path):
    tm = steady_tempo()
    chart = {"guitar": reduce_all("guitar", clean_fretted(busy_guitar())),
             "drums": reduce_all("drums", rock_beat())}
    issues, _ = validate(chart, tm)
    assert not issues, issues
    path = tmp_path / "notes.mid"
    write_notes_mid(path, chart, tm, "Test")
    back = read_chart(path)
    for inst in chart:
        for d in DIFFICULTIES:
            assert len(back[inst][d]) == len(chart[inst][d]), f"{inst}/{d}"
    # tom vs cymbal survives the round trip
    exp_cym = sorted((n.tick, n.lane) for n in chart["drums"]["expert"] if n.cymbal)
    back_cym = [n for n in back["drums"]["expert"] if n.cymbal]
    assert len(back_cym) == len(exp_cym)
    # times line up with the tempo map
    first = min(n.tick for n in chart["guitar"]["expert"])
    assert back["guitar"]["expert"][0].time == pytest.approx(float(tm.tick_to_time(first)), abs=0.002)
