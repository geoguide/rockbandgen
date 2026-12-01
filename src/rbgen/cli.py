from __future__ import annotations

import logging
import warnings
from pathlib import Path

import click

from .models import INSTRUMENTS
from .paths import OUT_DIR

BACKENDS = click.Choice(["strum", "native"])
STAGES = click.Choice(["decode", "separate", "tempo", "transcribe"])


@click.group()
@click.option("-v", "--verbose", is_flag=True)
def cli(verbose: bool) -> None:
    """rbgen: turn a song into a playable YARG / Clone Hero chart."""
    warnings.filterwarnings("ignore")
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )
    for noisy in ("audio_separator", "httpx", "urllib3", "numba"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


@cli.command()
@click.argument("audio_file", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option("--artist", required=True)
@click.option("--title", required=True)
@click.option("--album", default="")
@click.option("--year", default="")
@click.option("--genre", default="")
@click.option("--art", type=click.Path(exists=True, dir_okay=False, path_type=Path), help="album art image")
@click.option("--backend", type=BACKENDS, default="strum", show_default=True, help="default for all instruments")
@click.option("--drums", "drums_backend", type=BACKENDS, help="override backend for drums")
@click.option("--guitar", "guitar_backend", type=BACKENDS, help="override backend for guitar")
@click.option("--bass", "bass_backend", type=BACKENDS, help="override backend for bass")
@click.option("--only", multiple=True, type=click.Choice(INSTRUMENTS + ("vocals",)), help="chart only these parts")
@click.option("--no-vocals", is_flag=True, help="skip the vocals part")
@click.option("--no-triplets", is_flag=True, help="snap to straight 16ths only")
@click.option("--redo", multiple=True, type=STAGES, help="recompute a cached stage")
@click.option("--device", default="cpu", show_default=True)
@click.option("--out", "out_dir", type=click.Path(file_okay=False, path_type=Path), default=OUT_DIR)
def make(audio_file, artist, title, album, year, genre, art, backend, drums_backend,
         guitar_backend, bass_backend, only, no_vocals, no_triplets, redo, device, out_dir):
    """Chart AUDIO_FILE and write a song folder."""
    from .pipeline import Options, SongMeta, make as run

    backends = {i: backend for i in INSTRUMENTS}
    for inst, b in (("drums", drums_backend), ("guitar", guitar_backend), ("bass", bass_backend)):
        if b:
            backends[inst] = b
    opts = Options(
        backends=backends,
        instruments=tuple(i for i in only if i != "vocals") if only else INSTRUMENTS,
        vocals=not no_vocals and (not only or "vocals" in only),
        device=device,
        triplets=not no_triplets,
        force=set(redo),
        art=art,
        out_dir=out_dir,
    )
    out = run(audio_file, SongMeta(artist, title, album, year, genre), opts)
    click.echo(f"\nDone: {out}")
    click.echo((out / "report.md").read_text())


@cli.command()
@click.argument("generated", type=click.Path(exists=True, path_type=Path))
@click.argument("reference", type=click.Path(exists=True, path_type=Path))
@click.option("--tol", default=0.05, show_default=True, help="match window in seconds")
def score(generated: Path, reference: Path, tol: float) -> None:
    """Compare a generated notes.mid (or song folder) with a human-made one."""
    from .score import score as run

    def mid(p: Path) -> Path:
        return p / "notes.mid" if p.is_dir() else p

    rows = run(mid(generated), mid(reference), tol)
    if not rows:
        raise click.ClickException("No instruments in common")
    cols = list(rows[0])
    click.echo("| " + " | ".join(cols) + " |")
    click.echo("|" + "---|" * len(cols))
    for r in rows:
        click.echo("| " + " | ".join(str(r[c]) for c in cols) + " |")


@cli.command()
@click.argument("folder", type=click.Path(exists=True, file_okay=False, path_type=Path))
@click.option("--inst", type=click.Choice(INSTRUMENTS), default="drums", show_default=True)
@click.option("--diff", type=click.Choice(["expert", "hard", "medium", "easy"]), default="expert", show_default=True)
@click.option("--start", default=30.0, show_default=True, help="seconds")
@click.option("--seconds", default=8.0, show_default=True)
def preview(folder: Path, inst: str, diff: str, start: float, seconds: float) -> None:
    """ASCII highway of a chunk of a chart (time runs down, one row per 16th at ~this tempo)."""
    from .midi_in import read_chart

    notes = [n for n in read_chart(folder / "notes.mid").get(inst, {}).get(diff, [])
             if start <= n.time < start + seconds]
    if not notes:
        raise click.ClickException("no notes in that window")
    gaps = sorted({round(b.time - a.time, 3) for a, b in zip(notes, notes[1:]) if b.time - a.time > 0.04})
    step = gaps[0] if gaps else 0.1
    rows: dict[int, list[str]] = {}
    for n in notes:
        r = int(round((n.time - start) / step))
        row = rows.setdefault(r, ["."] * 5)
        if inst == "drums":
            row[n.lane] = "K" if n.lane == 0 else ("o" if n.cymbal else "#") if n.lane >= 2 else "S"
        else:
            row[n.lane] = "=" if n.duration > 0.25 else "o"
    head = "K S Y B G" if inst == "drums" else "G R Y B O"
    click.echo(f"{inst}/{diff}  {start:.1f}s to {start + seconds:.1f}s  (row = {step * 1000:.0f}ms)")
    click.echo("        " + head)
    for r in range(0, max(rows) + 1):
        click.echo(f"{start + r * step:7.2f} " + " ".join(rows.get(r, [" "] * 5)))
    if inst == "drums":
        click.echo("K kick  S snare  o cymbal  # tom")


@cli.command()
@click.argument("folder", type=click.Path(exists=True, file_okay=False, path_type=Path))
def inspect(folder: Path) -> None:
    """Print note counts per instrument/difficulty for any song folder."""
    from .midi_in import read_chart

    chart = read_chart(folder / "notes.mid")
    for inst, diffs in chart.items():
        click.echo(f"{inst:8s} " + "  ".join(f"{d}={len(n)}" for d, n in diffs.items()))
