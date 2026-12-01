# Making the charts better

STRUM is the best note engine we have, so most of the upside is in making STRUM better. This is the plan, cheapest first.

## Step 0: measure first

Without a score, "it feels better" is all we have. Collect a handful of human-made charts that include their audio (Clone Hero song folders work). Put each one in `reference/<Artist> - <Title>/`. Then chart the same audio and compare:

```
uv run rbgen make "reference/X - Y/song.ogg" --artist X --title Y
uv run rbgen score "out/X - Y" "reference/X - Y"
```

If the reference has separate stems instead of one mix, sum them into one file with ffmpeg first. Note F1 on Expert is the number to watch. Keep a small fixed set of songs, around 5 to 10 across genres, so changes can be compared over time.

## Step 1: get more out of STRUM without retraining

- **Tempo map.** We replace STRUM's tempo map with ours, which matters a lot for feel. Odd-meter songs still trip it up (see `tempo.py`, `_regularize`).
- **Per-instrument engine choice.** If scoring shows native wins on bass, say, make that the default (`pipeline.py`, `Options.backends`).
- **STRUM's knobs.** STRUM has onset thresholds and ensemble settings in `vendor/strum/configs/`. Sweep them against the scored set.
- **Better input audio.** Lossless files beat YouTube rips. Separation quality caps everything downstream.

## Step 2: fine-tune STRUM on more charts

STRUM ships its training code. Each model has a preprocess script and a train script, driven by YAML configs (see the "Training Your Own Models" section in `vendor/strum/README.md`):

| Model | Preprocess | Train |
|---|---|---|
| Drum onsets and classifier | `preprocess_onset_windows.py` | `train_onset_classifier.py` |
| Tom vs cymbal | uses the Demucs drum stem | `train_tom_refinement.py` |
| Guitar onsets | `build_guitar_manifest.py`, `preprocess_guitar_windows.py` | `train_guitar_v1.py` |
| Pitch to fret mapping | `build_mapper_dataset.py` | `train_fret_mapper.py` |

STRUM was trained on about 5,000 community drum charts. Guitar and bass have much less training behind them, so that's where more data helps most. The fret mapper is the piece that decides which notes go on which button, and it's the most "charter taste" part of the whole system.

Rough path:
1. Build a dataset of community song folders. Each one needs audio and a human `notes.mid`. Respect charters' wishes, since some don't want their charts used for training.
2. Hold out the scored set from Step 0 so it never gets trained on.
3. Run the preprocess scripts, then fine-tune from STRUM's released checkpoints rather than from scratch.
4. Training wants an NVIDIA GPU. STRUM was built on CUDA, and a Mac's MPS will be slow or won't run some of it. A rented cloud GPU by the hour is the practical route.
5. Drop the new checkpoints into `vendor/strum/checkpoints/` and rescore.

## Step 3: give it back

Improvements to STRUM itself (models, fixes, the Mac patch in `scripts/strum-macos.patch`) are worth sending upstream to [opria123/strum](https://github.com/opria123/strum) so everyone benefits.

## Smaller ideas

- Drum fills (overdrive activation lanes) and real section names. STRUM has a section classifier.
- Vocal harmonies (HARM1 to HARM3). STRUM's charter already guesses a harmony line, and we drop it.
- HOPO and tap markers for guitar.
- Smarter Easy and Medium guitar that keeps the hook of a riff instead of thinning it evenly.
