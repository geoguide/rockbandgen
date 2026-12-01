"""ffmpeg helpers: decoding, mixing and ogg encoding."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import soundfile as sf


def _ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if not exe:
        raise RuntimeError("ffmpeg not found on PATH (brew install ffmpeg)")
    return exe


def to_wav(src: Path, dst: Path) -> Path:
    """Decode anything ffmpeg understands to 44.1k stereo wav."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [_ffmpeg(), "-y", "-loglevel", "error", "-i", str(src), "-ar", "44100", "-ac", "2", str(dst)],
        check=True,
    )
    return dst


def duration(path: Path) -> float:
    info = sf.info(str(path))
    return info.frames / info.samplerate


def to_ogg(inputs: list[Path], dst: Path, quality: float = 0.5) -> Path:
    """Encode one wav, or a straight (unnormalized) sum of several, to ogg vorbis.

    Uses libsndfile rather than ffmpeg: Homebrew's ffmpeg ships without
    libvorbis, and its built-in vorbis encoder is experimental.
    """
    import numpy as np

    dst.parent.mkdir(parents=True, exist_ok=True)
    mix, sr = None, None
    for p in inputs:
        data, rate = sf.read(str(p), dtype="float32", always_2d=True)
        if sr is None:
            mix, sr = data, rate
        else:
            if rate != sr:
                raise ValueError(f"sample rate mismatch: {p}")
            n = min(len(mix), len(data))
            mix = mix[:n] + data[:n]
    mix = np.clip(mix, -1.0, 1.0)
    # libsndfile's vorbis encoder segfaults on huge single writes; stream it.
    with sf.SoundFile(str(dst), "w", sr, mix.shape[1], format="OGG", subtype="VORBIS",
                      compression_level=1 - quality) as fh:  # 0 = best quality
        for i in range(0, len(mix), 16384):
            fh.write(mix[i : i + 16384])
    return dst
