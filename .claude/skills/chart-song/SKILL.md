---
name: chart-song
description: Turn audio files into playable YARG / Clone Hero song folders (stems, notes.mid with Easy to Expert drums/guitar/bass, song.ini) and put them in the game's songs folder. Use when the user says "chart this song", points at a song file or a folder of songs, hands over an mp3/wav/flac/m4a/mp4 to make playable, or asks to regenerate/tune a chart made by rbgen.
---

# Chart songs with rbgen

The user may not be technical. Keep updates short and plain, do the steps
yourself, and only ask when you truly can't work something out.

## 0. First run: make sure setup is done
If `vendor/strum/.venv/bin/python` or `.venvs/basicpitch/bin/python` is missing:
- Check for `uv` and `ffmpeg` (`command -v`). If either is missing and Homebrew is installed, ask before running `brew install uv ffmpeg`. Without Homebrew, tell the user how to install it (https://brew.sh).
- Run `scripts/setup.sh` in the background. It downloads about 5GB, so say so up front.
- Then run `uv run pytest -q` as a quick check.

## 1. Find the songs
The user might give one file, several files, or a folder ("everything in ~/Downloads/songs"). For a folder, chart every audio or video file in it (mp3, wav, flac, m4a, ogg, mp4, webm). Skip songs that already have a folder in `out/`, unless the user asks to redo them.

## 2. Get metadata
Every song needs `--artist` and `--title`. Try these in order:
1. The user's message.
2. The file's tags: `ffprobe -v quiet -show_format "<file>"`.
3. The filename. Strip junk like download-site prefixes, "Official Audio", "(Lyrics)", video IDs, "1080p", DJ key/BPM suffixes, and track numbers. For example, `YTDown.com_YouTube_Media_GIuZUCpm9hc_TOOL-Forty-Six-2-Official-Audio_001_1080p.mp4` becomes artist "Tool", title "Forty Six & 2".

Fill in `--album`, `--year` and `--genre` when you know them. Only ask the user if a song is really unidentifiable.

## 2. Run
```
uv run rbgen make "<file>" --artist "<A>" --title "<T>" [--album ...] [--year ...] [--art cover.jpg]
```
- Default backend is STRUM for everything. It takes about 5 minutes per song on CPU. Run it in the background. For several songs, run them one after another in a single background command, not in parallel, since they'd fight over memory.
- If it complains about missing STRUM or basic-pitch, go back to step 0.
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
- **Vocals.** A `vocals` row with a few hundred notes is normal for a sung song. If it's under "Not charted" on a song with singing, check `work/<song>/vocals.log`. Lyrics come from lrclib.net when available, otherwise Whisper, so warn the user that some words may be misheard.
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

## 5. Put it in the game
The game's songs folder is saved in `.songs_dir` at the repo root (gitignored, one line, an absolute path).
- If that file doesn't exist, ask once: "Where's your YARG or Clone Hero songs folder?" If they don't have one yet, suggest `~/Music/YARG Songs`. Create it if needed, save the path to `.songs_dir`, and tell YARG users to add it under Settings > Songs.
- Copy each `out/<Artist> - <Title>/` into that folder. Skip `report.md`, since the game doesn't need it. If a copy is already there, replace it.
- If you also made a `native` version for comparison, copy it as `<Artist> - <Title> (native)` and append " (native)" to `name =` in that copy's song.ini, so both show up separately in the game.

## 6. Hand off
Tell the user to rescan songs in the game. For each song, give the headline stats (which instruments, Expert notes per second). Be honest about weak parts, and say which instrument is shakiest and why.
Ask them to say how it plays, and especially whether the timing feels early or late.
