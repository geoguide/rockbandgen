"""Lead vocals: STRUM's vocal charter (lyrics + pitch) placed on our tempo map.

STRUM's charter fetches synced lyrics from lrclib.net when it can, uses
Whisper for word timing, and pYIN for pitch. We run it on our own vocal
stem in STRUM's venv (see backends/vocals_runner.py), then snap the result
to the beat grid lightly and clean it up so the game accepts it.

Vocals have no per-difficulty tracks: the game sets vocal difficulty by how
strictly it judges pitch, so one PART VOCALS track covers all four levels.
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from .models import TPQ
from .paths import STRUM_DIR
from .tempo import TempoMap

log = logging.getLogger(__name__)

PITCH_MIN, PITCH_MAX = 36, 84  # singable range the games accept
SNAP = TPQ // 8  # 32nd-note grid: tight enough to keep the singer's feel
MIN_LEN = TPQ // 16
MIN_WORDS = 20  # fewer lyric notes than this = instrumental, skip vocals
RUNNER = Path(__file__).parent / "backends" / "vocals_runner.py"


@dataclass
class VocalNote:
    tick: int
    length: int
    pitch: int
    lyric: str


@dataclass
class VocalPhrase:
    start: int
    end: int
    notes: list[VocalNote] = field(default_factory=list)


def available() -> bool:
    py = STRUM_DIR / ".venv" / "bin" / "python"
    if not py.exists():
        return False
    ok = subprocess.run([str(py), "-c", "import whisper, pyphen"], capture_output=True)
    return ok.returncode == 0


def transcribe(stem: Path, work: Path, artist: str, title: str, force: bool = False) -> list[dict]:
    """Raw phrases in seconds, cached in work/vocals_strum.json."""
    cache = work / "vocals_strum.json"
    if cache.exists() and not force:
        return json.loads(cache.read_text())
    if not available():
        raise RuntimeError("Vocals need Whisper in STRUM's venv. Re-run scripts/setup.sh.")
    log.info("vocals: transcribing (Whisper downloads ~1.5GB the first time)")
    log_path = work / "vocals.log"
    env = {**os.environ, "PYTHONWARNINGS": "ignore"}
    with open(log_path, "w") as fh:
        proc = subprocess.run(
            [str(STRUM_DIR / ".venv" / "bin" / "python"), "-I", str(RUNNER), str(STRUM_DIR),
             str(stem), artist, title, str(cache)],
            cwd=work, env=env, stdout=fh, stderr=subprocess.STDOUT,
        )
    if proc.returncode != 0 or not cache.exists():
        raise RuntimeError(f"Vocal charting failed (exit {proc.returncode}). Log: {log_path}")
    return json.loads(cache.read_text())


def _snap(tick: float) -> int:
    return int(round(tick / SNAP) * SNAP)


def _fit_pitch(p: int) -> int:
    while p < PITCH_MIN:
        p += 12
    while p > PITCH_MAX:
        p -= 12
    return p


def chart_vocals(raw: list[dict], tempo: TempoMap) -> list[VocalPhrase]:
    """Seconds -> ticks, plus the cleanup the games insist on."""
    # flatten, convert, snap
    notes: list[tuple[int, int, int, str, bool, int]] = []  # tick, end, pitch, lyric, slide, phrase#
    for pi, ph in enumerate(raw):
        lyr = [(n.get("lyric") or "").strip() for n in ph["notes"]]
        for k, n in enumerate(ph["notes"]):
            # STRUM leaves a join hyphen on a word's last syllable when that
            # syllable is held over several pitches ("Listen-", "+"), which
            # glues it to the next word in game. Join hyphens only belong
            # before another real syllable.
            nxt = lyr[k + 1] if k + 1 < len(lyr) else ""
            if lyr[k].endswith("-") and nxt in ("", "+"):
                lyr[k] = lyr[k][:-1]
            start = _snap(float(tempo.time_to_tick(n["start"])))
            end = _snap(float(tempo.time_to_tick(n["end"])))
            lyric = lyr[k]
            pitch = int(n["pitch"])
            pitchless = n.get("pitchless") or pitch <= 0
            pitch = _fit_pitch(pitch if pitch > 0 else 60)
            if pitchless and lyric and not lyric.endswith("#"):
                lyric = lyric.rstrip("-") + ("#-" if lyric.endswith("-") else "#")
            notes.append((start, max(end, start + MIN_LEN), pitch, lyric, bool(n.get("slide")), pi))
    notes.sort(key=lambda x: x[0])

    # one note per tick, no overlaps; slides touch the next note exactly
    clean: list[list] = []
    for start, end, pitch, lyric, slide, pi in notes:
        if clean and start <= clean[-1][0]:
            if not lyric or lyric == "+":
                continue  # a slide piece snapped onto its syllable: drop it
            # two fast syllables snapped together: nudge this one a 64th later
            start = clean[-1][0] + SNAP // 2
            end = max(end, start + MIN_LEN)
        if clean:
            prev = clean[-1]
            limit = start if prev[4] else start - SNAP // 2
            prev[1] = max(prev[0] + 1, min(prev[1], limit))
        if not lyric:
            if not clean or clean[-1][5] != pi:
                continue  # a phrase can't start on a lyric-less note
            lyric = "+"  # continuation of the previous syllable
        clean.append([start, end, pitch, lyric, slide, pi])
    if clean:
        clean[-1][1] = min(clean[-1][1], tempo.end_tick)

    # rebuild phrases around their notes, never overlapping each other
    phrases: list[VocalPhrase] = []
    src: list[int] = []  # STRUM phrase index each of our phrases came from
    for start, end, pitch, lyric, _slide, pi in clean:
        note = VocalNote(start, max(1, end - start), pitch, lyric)
        if src and src[-1] == pi:
            phrases[-1].notes.append(note)
        else:
            phrases.append(VocalPhrase(start, 0, [note]))
            src.append(pi)
    for i, ph in enumerate(phrases):
        last = ph.notes[-1]
        ph.end = last.tick + last.length
        if i + 1 < len(phrases):
            ph.end = min(ph.end, phrases[i + 1].start - 1)
            last.length = max(1, min(last.length, ph.end - last.tick))
    return phrases


def word_count(phrases: list[VocalPhrase]) -> int:
    return sum(1 for p in phrases for n in p.notes if n.lyric not in ("+", "") and not n.lyric.startswith("+"))


def validate_vocals(phrases: list[VocalPhrase], tempo: TempoMap) -> tuple[list[str], dict]:
    issues: list[str] = []
    notes = [n for p in phrases for n in p.notes]
    if not notes:
        return ["vocals: no notes"], {}
    if any(not PITCH_MIN <= n.pitch <= PITCH_MAX for n in notes):
        issues.append("vocals: pitches outside the singable range")
    overlaps = sum(1 for a, b in zip(notes, notes[1:]) if a.tick + a.length > b.tick)
    if overlaps:
        issues.append(f"vocals: {overlaps} overlapping notes")
    if any(not (p.start <= n.tick and n.tick + n.length <= p.end + 1) for p in phrases for n in p.notes):
        issues.append("vocals: notes outside their phrase")
    if any(a.end >= b.start for a, b in zip(phrases, phrases[1:])):
        issues.append("vocals: overlapping phrases")
    if any(n.tick > tempo.end_tick for n in notes):
        issues.append("vocals: notes after the end of the audio")
    times = tempo.tick_to_time(np.array([n.tick for n in notes]))
    span = max(float(times[-1] - times[0]), 1.0)
    stats = {
        "part": "vocals",
        "notes": len(notes),
        "avg_nps": round(len(notes) / span, 2),
        "peak_nps": "",
        "chords": "",
        "sustains": f"{len(phrases)} phrases",
        "lanes": f"pitch {min(n.pitch for n in notes)} to {max(n.pitch for n in notes)}",
        "first_s": round(float(times[0]), 1),
        "last_s": round(float(times[-1]), 1),
    }
    return issues, stats
