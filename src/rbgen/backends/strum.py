"""STRUM backend: run the vendored STRUM pipeline in its own venv, read its chart back.

STRUM (MIT, github.com/opria123/strum) lives in vendor/strum with its own
.venv because it pins older librosa/setuptools than we use. We only take its
Expert notes; tempo map, difficulty reduction and packaging stay ours so
every backend produces charts in the same style.
"""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
from pathlib import Path

from ..midi_in import read_chart
from ..models import RawNote
from ..paths import STRUM_DIR

log = logging.getLogger(__name__)


def available() -> bool:
    return (STRUM_DIR / ".venv" / "bin" / "python").exists() and (
        STRUM_DIR / "checkpoints" / "drums_v14" / "best.pt"
    ).exists()


def run_strum(audio: Path, work: Path, artist: str, title: str, device: str = "cpu",
              force: bool = False) -> Path:
    """Run STRUM on one song. Returns the path to its notes.mid."""
    out_dir = work / "strum_out"
    existing = sorted(out_dir.glob("*/notes.mid"))
    if existing and not force:
        log.info("strum: using cache %s", existing[0])
        return existing[0]
    if not available():
        raise RuntimeError(
            "STRUM isn't set up. Expected vendor/strum/.venv and vendor/strum/checkpoints. "
            "See README 'STRUM setup'."
        )

    in_dir = work / "strum_in"
    shutil.rmtree(in_dir, ignore_errors=True)
    shutil.rmtree(out_dir, ignore_errors=True)
    in_dir.mkdir(parents=True)
    # STRUM parses "Artist - Title" from the filename
    safe = f"{artist} - {title}".replace("/", "_")
    (in_dir / f"{safe}{audio.suffix}").symlink_to(audio.resolve())

    env = {**os.environ, "WANDB_MODE": "offline", "PYTORCH_ENABLE_MPS_FALLBACK": "1"}
    cmd = [
        str(STRUM_DIR / ".venv" / "bin" / "python"),
        "scripts/batch_pipeline.py",
        str(in_dir),
        str(out_dir),
        "--device", device,
        "--no-vocals",
    ]
    log.info("strum: running (this takes a few minutes on CPU)")
    log_path = work / "strum.log"
    with open(log_path, "w") as fh:
        proc = subprocess.run(cmd, cwd=STRUM_DIR, env=env, stdout=fh, stderr=subprocess.STDOUT)
    found = sorted(out_dir.glob("*/notes.mid"))
    if proc.returncode != 0 or not found:
        raise RuntimeError(f"STRUM failed (exit {proc.returncode}). Log: {log_path}")
    return found[0]


def measure_offset(times: list[float], stem: Path, search: float = 0.6) -> tuple[float, float]:
    """Find the shift that best lines note times up with onsets in `stem`.

    STRUM shifts its notes by a "phase offset" and trims the same amount
    off the front of *its own* audio copy. We play the untrimmed stems, so
    we have to undo that. Rather than trusting STRUM's bookkeeping we
    measure it: slide the notes over the stem's onset envelope and keep the
    shift where notes land on the most energy.
    Returns (offset_seconds, confidence) where confidence is best/at-zero.
    """
    import librosa
    import numpy as np

    if len(times) < 20:
        return 0.0, 0.0
    y, sr = librosa.load(str(stem), sr=22050, mono=True)
    hop = 128
    env = librosa.onset.onset_strength(y=y, sr=sr, hop_length=hop)
    fr = sr / hop
    t = np.asarray(times)

    def energy(off: float) -> float:
        idx = np.round((t + off) * fr).astype(int)
        idx = idx[(idx >= 0) & (idx < len(env))]
        return float(env[idx].mean()) if len(idx) else 0.0

    offs = np.arange(-search, search + 1e-9, 0.005)
    scores = np.array([energy(o) for o in offs])
    best = float(offs[int(np.argmax(scores))])
    return best, float(scores.max() / (energy(0.0) + 1e-9))


def transcribe(audio: Path, work: Path, artist: str, title: str, device: str = "cpu",
               force: bool = False, stems: dict[str, Path] | None = None) -> dict[str, list[RawNote]]:
    mid = run_strum(audio, work, artist, title, device, force)
    chart = read_chart(mid)
    out = {inst: chart[inst]["expert"] for inst in ("drums", "guitar", "bass") if inst in chart}
    if not stems:
        return out

    # one shift per instrument, measured against that instrument's own stem;
    # if a part is too sparse to measure, fall back to the drums' shift
    offsets: dict[str, float] = {}
    for inst, notes in out.items():
        off, conf = measure_offset(sorted({n.time for n in notes}), stems[inst])
        if conf >= 1.2 or abs(off) < 0.02:
            offsets[inst] = off
        log.info("strum: %s offset %+.0fms (confidence %.1f)", inst, off * 1000, conf)
    fallback = offsets.get("drums", 0.0)
    for inst, notes in out.items():
        shift = offsets.get(inst, fallback)
        for n in notes:
            n.time += shift
    return out
