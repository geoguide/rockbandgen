"""Stem separation via python-audio-separator.

Pass 1: htdemucs_6s splits the song into drums / bass / guitar / piano / vocals / other.
Pass 2 (optional): the MDX23C DrumSep model splits the drum stem into
kick / snare / toms / hh / ride / crash for the native drum transcriber.
"""

from __future__ import annotations

import logging
from pathlib import Path

from .paths import MODELS_DIR

log = logging.getLogger(__name__)

SONG_MODEL = "htdemucs_6s.yaml"
SONG_STEMS = ("drums", "bass", "guitar", "piano", "vocals", "other")
DRUMSEP_MODEL = "MDX23C-DrumSep-aufr33-jarredou.ckpt"
DRUM_PARTS = ("kick", "snare", "toms", "hh", "ride", "crash")


def _run(model: str, audio: Path, out_dir: Path, names: dict[str, str]) -> dict[str, Path]:
    from audio_separator.separator import Separator

    out_dir.mkdir(parents=True, exist_ok=True)
    sep = Separator(
        output_dir=str(out_dir),
        model_file_dir=str(MODELS_DIR),
        output_format="WAV",
        log_level=logging.WARNING,
    )
    sep.load_model(model_filename=model)
    # audio-separator labels stems in Title case, e.g. "Drums", "HH"
    custom = {}
    for key, name in names.items():
        custom[key] = name
        custom[key.capitalize()] = name
        custom[key.upper()] = name
    sep.separate(str(audio), custom_output_names=custom)
    found = {}
    for name in names.values():
        p = out_dir / f"{name}.wav"
        if p.exists():
            found[name] = p
    missing = set(names.values()) - set(found)
    if missing:
        raise RuntimeError(f"{model}: missing stems {sorted(missing)} in {out_dir}")
    return found


def separate_song(audio: Path, work: Path, force: bool = False) -> dict[str, Path]:
    out = work / "stems"
    cached = {s: out / f"{s}.wav" for s in SONG_STEMS}
    if not force and all(p.exists() for p in cached.values()):
        log.info("stems: using cache")
        return cached
    log.info("stems: separating with %s", SONG_MODEL)
    return _run(SONG_MODEL, audio, out, {s: s for s in SONG_STEMS})


def separate_drums(drums_wav: Path, work: Path, force: bool = False) -> dict[str, Path]:
    out = work / "drum_parts"
    cached = {p: out / f"drum_{p}.wav" for p in DRUM_PARTS}
    if not force and all(p.exists() for p in cached.values()):
        log.info("drum parts: using cache")
        return {k: v for k, v in cached.items()}
    log.info("drum parts: separating with %s", DRUMSEP_MODEL)
    found = _run(DRUMSEP_MODEL, drums_wav, out, {p: f"drum_{p}" for p in DRUM_PARTS})
    return {p: found[f"drum_{p}"] for p in DRUM_PARTS}
