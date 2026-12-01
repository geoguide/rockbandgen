"""song file in -> YARG / Clone Hero song folder out."""

from __future__ import annotations

import json
import logging
import re
import shutil
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import audio, vocals
from .cleanup import clean_drums, clean_fretted, quantize
from .midi_out import write_notes_mid
from .models import INSTRUMENTS, Chart, RawNote
from .paths import OUT_DIR, WORK_DIR
from .reduce import reduce_all
from .separate import separate_drums, separate_song
from .tempo import build_tempo_map, detect_beats
from .validate import tier, validate

log = logging.getLogger(__name__)

MIN_NOTES = 30  # fewer Expert notes than this = the song doesn't have this part
STEM_FOR = {"drums": "drums", "guitar": "guitar", "bass": "bass"}
OGG_NAME = {"drums": "drums.ogg", "guitar": "guitar.ogg", "bass": "rhythm.ogg"}


@dataclass
class SongMeta:
    artist: str
    title: str
    album: str = ""
    year: str = ""
    genre: str = ""


@dataclass
class Options:
    backends: dict[str, str] = field(default_factory=dict)  # instrument -> strum|native
    instruments: tuple[str, ...] = INSTRUMENTS
    device: str = "cpu"
    triplets: bool = True
    vocals: bool = True
    force: set[str] = field(default_factory=set)  # stages to recompute
    art: Path | None = None
    out_dir: Path = OUT_DIR


def slugify(meta: SongMeta) -> str:
    return re.sub(r'[<>:"/\\|?*]', "_", f"{meta.artist} - {meta.title}").strip()


def _raw_cache(work: Path, inst: str, backend: str) -> Path:
    return work / f"raw_{inst}_{backend}.json"


def _save_raw(path: Path, notes: list[RawNote]) -> None:
    path.write_text(json.dumps([asdict(n) for n in notes]))


def _load_raw(path: Path) -> list[RawNote]:
    return [RawNote(**d) for d in json.loads(path.read_text())]


def make(src: Path, meta: SongMeta, opts: Options) -> Path:
    t_start = time.time()
    slug = slugify(meta)
    work = WORK_DIR / slug
    work.mkdir(parents=True, exist_ok=True)
    timings: dict[str, float] = {}

    def stage(name: str):
        timings[name] = time.time()

    # 1. decode
    stage("decode")
    mix = work / "mix.wav"
    if not mix.exists() or "decode" in opts.force:
        audio.to_wav(src, mix)
    length = audio.duration(mix)

    # 2. stems
    stage("separate")
    stems = separate_song(mix, work, force="separate" in opts.force)

    # 3. tempo map
    stage("tempo")
    # raw detections are cached; the map itself is cheap and always rebuilt
    beats_path = work / "beats.json"
    if beats_path.exists() and "tempo" not in opts.force:
        b = json.loads(beats_path.read_text())
        beats, downbeats = b["beats"], b["downbeats"]
    else:
        beats, downbeats = detect_beats(mix, device=opts.device)
        beats_path.write_text(json.dumps({"beats": list(map(float, beats)),
                                          "downbeats": list(map(float, downbeats))}))
    tempo = build_tempo_map(beats, downbeats, length)
    tempo.save(work / "tempo.json")

    # 4. transcribe (Expert)
    stage("transcribe")
    raw: dict[str, list[RawNote]] = {}
    want = {i: opts.backends.get(i, "strum") for i in opts.instruments}
    need_strum = [
        i for i, b in want.items()
        if b == "strum" and (not _raw_cache(work, i, b).exists() or "transcribe" in opts.force)
    ]
    if need_strum:
        from .backends import strum

        got = strum.transcribe(mix, work, meta.artist, meta.title, opts.device,
                               force="transcribe" in opts.force, stems=stems)
        for inst in INSTRUMENTS:
            _save_raw(_raw_cache(work, inst, "strum"), got.get(inst, []))

    for inst, backend in want.items():
        cache = _raw_cache(work, inst, backend)
        if cache.exists() and "transcribe" not in opts.force:
            raw[inst] = _load_raw(cache)
            continue
        if backend == "native":
            if inst == "drums":
                from .backends.native_drums import transcribe_drums

                parts = separate_drums(stems["drums"], work, force="separate" in opts.force)
                raw[inst] = transcribe_drums(parts)
            else:
                from .backends.native_pitched import transcribe_pitched

                raw[inst] = transcribe_pitched(stems[STEM_FOR[inst]], work, inst)
            _save_raw(cache, raw[inst])

    # 5. quantize, clean, reduce
    stage("chart")
    chart: Chart = {}
    skipped: dict[str, str] = {}
    for inst, notes in raw.items():
        q = quantize(notes, tempo, opts.triplets)
        expert = clean_drums(q) if inst == "drums" else clean_fretted(q)
        if len(expert) < MIN_NOTES:
            skipped[inst] = f"only {len(expert)} notes found"
            continue
        chart[inst] = reduce_all(inst, expert)

    # 5b. lead vocals (one track; the game handles vocal difficulty)
    vocal_phrases = None
    if opts.vocals:
        stage("vocals")
        try:
            raw_v = vocals.transcribe(stems["vocals"], work, meta.artist, meta.title,
                                      force="transcribe" in opts.force)
            vp = vocals.chart_vocals(raw_v, tempo)
            words = vocals.word_count(vp)
            if words >= vocals.MIN_WORDS:
                vocal_phrases = vp
            else:
                skipped["vocals"] = f"only {words} words found (instrumental?)"
        except RuntimeError as e:
            log.warning("vocals skipped: %s", e)
            skipped["vocals"] = str(e)

    # 6. write the song folder
    stage("package")
    out = opts.out_dir / slug
    out.mkdir(parents=True, exist_ok=True)
    write_notes_mid(out / "notes.mid", chart, tempo, meta.title, vocal_phrases)

    backing = [stems["other"], stems["piano"]]
    for inst in INSTRUMENTS:
        stem = stems[STEM_FOR[inst]]
        if inst in chart:
            audio.to_ogg([stem], out / OGG_NAME[inst])
        else:
            backing.append(stem)  # uncharted parts stay audible in the backing track
            (out / OGG_NAME[inst]).unlink(missing_ok=True)
    audio.to_ogg([stems["vocals"]], out / "vocals.ogg")
    audio.to_ogg(backing, out / "song.ogg")

    art = opts.art or next(iter(sorted((work / "strum_out").glob("*/album.jpg"))), None)
    if art and Path(art).exists():
        shutil.copy(art, out / "album.jpg")

    issues, stats = validate(chart, tempo)
    if vocal_phrases:
        v_issues, v_stats = vocals.validate_vocals(vocal_phrases, tempo)
        issues += v_issues
        stats.append(v_stats)
    _write_ini(out / "song.ini", meta, chart, stats, length)
    timings["end"] = time.time()
    _write_report(out / "report.md", meta, want, skipped, issues, stats, timings, t_start)
    return out


def _write_ini(path: Path, meta: SongMeta, chart: Chart, stats: list[dict], length: float) -> None:
    nps = {s["part"].split("/")[0]: s["avg_nps"] for s in stats if s["part"].endswith("/expert")}
    diffs = {i: (tier(nps[i]) if i in chart else -1) for i in INSTRUMENTS}
    v = next((s for s in stats if s["part"] == "vocals"), None)
    diffs["vocals"] = tier(v["avg_nps"] * 3) if v else -1  # a sung syllable is worth several taps
    charted = [d for d in diffs.values() if d >= 0]
    lines = [
        "[song]",
        f"name = {meta.title}",
        f"artist = {meta.artist}",
        f"album = {meta.album}",
        f"genre = {meta.genre}",
        f"year = {meta.year}",
        "charter = rbgen (auto)",
        f"song_length = {int(length * 1000)}",
        f"preview_start_time = {int(length * 0.3 * 1000)}",
        f"diff_band = {round(sum(charted) / len(charted)) if charted else -1}",
        f"diff_drums = {diffs['drums']}",
        f"diff_drums_real = {diffs['drums']}",
        f"diff_guitar = {diffs['guitar']}",
        f"diff_bass = {diffs['bass']}",
        f"diff_vocals = {diffs['vocals']}",
        "pro_drums = True",
        "delay = 0",
        "loading_phrase = Auto-charted by rbgen. Expect some weird notes.",
    ]
    path.write_text("\n".join(lines) + "\n")


def _write_report(path, meta, backends, skipped, issues, stats, timings, t_start) -> None:
    keys = list(timings)
    durs = {k: timings[keys[i + 1]] - timings[k] for i, k in enumerate(keys[:-1])}
    lines = [
        f"# {meta.artist} - {meta.title}",
        "",
        "Backends: " + ", ".join(f"{i}={b}" for i, b in backends.items()),
        f"Total time: {timings['end'] - t_start:.0f}s ("
        + ", ".join(f"{k} {v:.0f}s" for k, v in durs.items())
        + ")",
        "",
        "## Issues",
    ]
    lines += [f"- {i}" for i in issues] or ["- none"]
    if skipped:
        lines += ["", "## Not charted"] + [f"- {i}: {why}" for i, why in skipped.items()]
    if stats:
        cols = list(stats[0])
        lines += ["", "## Stats", "", "| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
        lines += ["| " + " | ".join(str(s[c]) for c in cols) + " |" for s in stats]
    path.write_text("\n".join(lines) + "\n")
