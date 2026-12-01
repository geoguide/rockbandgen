---
name: chart-song
description: Turn an audio file into a playable YARG / Clone Hero song folder (stems, notes.mid with Easy to Expert drums/guitar/bass, song.ini). Use when the user says "chart this song", hands over an mp3/wav/flac/ogg to make playable, or asks to regenerate/tune a chart made by rbgen.
---

# Chart a song with rbgen

## 1. Get metadata
You need `--artist` and `--title`. Take them from the user's message or the
filename ("Artist - Title.mp3"). If neither has them, read tags with
`ffprobe -v quiet -show_format "<file>"`. Only ask if all of that fails.

## 2. Run
```
uv run rbgen make "<file>" --artist "<A>" --title "<T>" [--album ...] [--year ...] [--art cover.jpg]
```
- Default backend is STRUM for everything. It takes about 5 minutes per song on CPU. Run it in the background.
- First run on a machine: if it complains about missing STRUM or basic-pitch, run `scripts/setup.sh`.
- Output goes to `out/<Artist> - <Title>/`. Intermediates are cached in `work/<Artist> - <Title>/`, so reruns only redo what changed.

## 3. Read `out/<Artist> - <Title>/report.md` and sanity-check it
Look for these problems:
- **Issues section not empty.** Fix or explain each item.
- **An instrument under "Not charted".** The part may really be missing (no bass in the song). It may also be a separation failure. Check that `work/.../stems/<inst>.wav` isn't near-silent.
- **Expert avg_nps far outside normal.**
  - Drums are usually 4 to 9.
  - Guitar is usually 2 to 7.
  - Bass is usually 1.5 to 5.
  - Over ~12 means ghost notes or doubled onsets. Under ~1 means the transcriber mostly missed.
- **first_s / last_s.** These should roughly match where the instrument plays. Notes starting at 0.0 in a song with an intro usually mean bleed.
- **Lane distribution.** If one lane holds more than 60% of guitar notes, the fret mapping collapsed.

## 4. Fix
If one instrument looks bad, try the other backend for just that part, then compare:
```
uv run rbgen make "<file>" --artist A --title T --drums native     # or --guitar / --bass
```
Other knobs:
- Swung or shuffle songs whose notes land oddly: leave triplets on (the default). For a straight song with stray triplets, use `--no-triplets`.
- To recompute a cached stage, add `--redo separate|tempo|transcribe`. With no `--redo`, the cache is reused.

If the user has a human-made chart of the same song, measure instead of guessing:
```
uv run rbgen score "out/<Artist> - <Title>" "<reference song folder>"
```
For context, note_f1 above 0.7 on Expert drums is good, and guitar is harder (0.5 is decent).

## 5. Hand off
Tell the user the folder path and the headline stats. To play it, they copy the folder into YARG's songs folder (or Clone Hero's `songs/`) and rescan.
Be honest about weak parts. Say which instrument is shakiest and why.
