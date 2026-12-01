# Notes for AI coding agents (and humans)

rbgen turns an audio file into a YARG / Clone Hero song folder.

If the user wants songs charted, or asks to "set this up" or install it, follow `.claude/skills/chart-song/SKILL.md` (step 0 covers setup). Many users are players, not developers, so keep it plain and do the work yourself. Read `docs/how-it-works.md` for the pipeline and `docs/improving.md` for where quality work is headed.

## Layout
- `src/rbgen/cli.py`: click CLI (`make`, `score`, `preview`, `inspect`)
- `src/rbgen/pipeline.py`: the `make` orchestration, caching, packaging, song.ini
- `src/rbgen/separate.py`: audio-separator wrappers (6-stem split, DrumSep)
- `src/rbgen/tempo.py`: beat tracking and the tempo map (every beat is one quarter-note tick)
- `src/rbgen/backends/strum.py`: runs vendored STRUM in its own venv, then offset correction
- `src/rbgen/backends/native_drums.py`, `native_pitched.py`: the in-house engine
- `src/rbgen/backends/bp_runner.py`: runs inside `.venvs/basicpitch`, never imported by the main env
- `src/rbgen/lyrics_align.py`: puts looked-up lyrics on Whisper's timing (stdlib only, also runs in STRUM's venv)
- `src/rbgen/vocals.py`: lead vocals. `backends/vocals_runner.py` runs STRUM's vocal charter in STRUM's venv, and vocals.py fits it to our grid
- `src/rbgen/cleanup.py`, `reduce.py`: quantize, playability rules, Expert to Hard/Medium/Easy
- `src/rbgen/midi_out.py`, `midi_in.py`: Rock Band MIDI writer and reader
- `src/rbgen/validate.py`, `score.py`: report checks, accuracy against human charts
- `.claude/skills/chart-song/SKILL.md`: the "chart this song" workflow for Claude Code
- `scripts/setup.sh`: one-time install. `scripts/strum-macos.patch`: fixes applied to STRUM.

## Commands
```
scripts/setup.sh              # install everything (idempotent)
uv run pytest                 # unit tests, fast, no models needed
uv run rbgen make <audio> --artist A --title T
uv run rbgen preview out/<song> --inst drums --start 30
uv run rbgen score out/<song> reference/<song>
```

## Three Python environments
1. The main env (uv, Python 3.12, `pyproject.toml`).
2. `.venvs/basicpitch`: basic-pitch 0.3 needs old numpy/TF pins that conflict with uv's universal lock, so it runs as a subprocess.
3. `vendor/strum/.venv`: STRUM pins librosa <0.11 and needs `setuptools<81` (for `pkg_resources`). Vocals also need `openai-whisper` and `pyphen` there.

Don't add basic-pitch or STRUM deps to the main env.

## Traps we already hit
- **Python version.** It has to be 3.12. Newer system Pythons break the audio ML libs.
- **No ogg from ffmpeg.** Homebrew ffmpeg lacks libvorbis, so oggs are written with soundfile. Write in chunks, because one huge write segfaults libsndfile.
- **STRUM timing.** STRUM's notes come out early, since it trims its own audio by its phase offset. `strum.transcribe` measures and corrects that per instrument. Don't remove it.
- **STRUM failing quietly.** basic-pitch inside STRUM reconfigures logging, so failures can look like "0 guitar notes" with no error. Check `work/<song>/strum.log`.
- **STRUM is unpinned.** `setup.sh` downloads STRUM's master branch, so a new upstream commit can break the patch. If the patch fails to apply, that's why.
- **Tempo edge cases.** Lead-in slivers, half and double time, and mid-song octave switches are all handled in `tempo.py` and covered by tests. Odd-meter songs (Tool) still produce a few tempo spikes.

## Conventions
- All charts go through our tempo map, cleanup and reducer, whatever the engine, so every chart has the same style.
- Caches live in `work/`. If you change transcription, pass `--redo transcribe`. Tempo-map changes apply on every run, since only the raw beats are cached.
- Add a unit test in `tests/test_core.py` for any change to tempo, cleanup or reduction logic. Use synthetic data, no audio.
- Never commit audio, stems or generated charts. `out/`, `work/`, `reference/`, `models/` and `vendor/` are gitignored.
- When judging a quality change, score it against reference charts instead of eyeballing one song.
