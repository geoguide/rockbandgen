#!/usr/bin/env bash
# One-time setup: main env, basic-pitch sidecar, and STRUM (vendored, own venv).
# Safe to re-run; skips anything already in place.
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT="$PWD"

command -v uv >/dev/null || { echo "need uv (brew install uv)"; exit 1; }
command -v ffmpeg >/dev/null || { echo "need ffmpeg (brew install ffmpeg)"; exit 1; }

echo "== main env"
uv sync

echo "== basic-pitch sidecar (.venvs/basicpitch)"
if [ ! -x .venvs/basicpitch/bin/python ]; then
  uv venv --python 3.12 .venvs/basicpitch -q
  VIRTUAL_ENV=.venvs/basicpitch uv pip install "basic-pitch==0.3.0" onnxruntime "setuptools<81"
fi

echo "== STRUM (vendor/strum)"
if [ ! -d vendor/strum/scripts ]; then
  mkdir -p vendor/strum
  curl -sL "https://codeload.github.com/opria123/strum/tar.gz/refs/heads/master" \
    | tar xz -C vendor/strum --strip-components=1
  (cd vendor/strum && patch -p1 < "$ROOT/scripts/strum-macos.patch")
fi
if [ ! -x vendor/strum/.venv/bin/python ]; then
  (cd vendor/strum && uv venv --python 3.12 .venv -q && \
    VIRTUAL_ENV=.venv uv pip install -e ".[full]" huggingface_hub onnxruntime openai-whisper pyphen \
      "librosa>=0.10,<0.11" "setuptools<81")
fi
# vocals (added later): make sure older installs get Whisper too
if ! vendor/strum/.venv/bin/python -c "import whisper, pyphen" 2>/dev/null; then
  (cd vendor/strum && VIRTUAL_ENV=.venv uv pip install openai-whisper pyphen)
fi
if [ ! -f vendor/strum/checkpoints/drums/drums_v14/best.pt ]; then
  echo "   downloading STRUM weights (~1.7GB)"
  vendor/strum/.venv/bin/python -c "
from huggingface_hub import snapshot_download
snapshot_download('opria123/strum', local_dir='vendor/strum/checkpoints')"
fi
# STRUM's code expects a flat checkpoints/ layout; the HF repo nests them.
(
  cd vendor/strum/checkpoints
  for d in drums/* drums_classifier_ensemble/*; do ln -sfn "$d" "$(basename "$d")"; done
  mkdir -p guitar_v2 && ln -sfn ../guitar/guitar_v2_onset guitar_v2/guitar_v2_onset
  ln -sfn guitar/fret_mapper_v4.pt fret_mapper_v4.pt
)

echo "== done. Try: uv run rbgen make song.mp3 --artist A --title T"
