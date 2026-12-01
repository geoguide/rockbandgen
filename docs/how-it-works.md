# How it works

`rbgen make` runs six stages. Each one caches its output in `work/<Artist> - <Title>/`, so a rerun only redoes what changed. Use `--redo decode|separate|tempo|transcribe` to force a stage.

## 1. Decode
ffmpeg turns the input into 44.1kHz stereo wav (`mix.wav`).

## 2. Separate
[audio-separator](https://github.com/nomadkaraoke/python-audio-separator) runs `htdemucs_6s`, which splits the song into drums, bass, guitar, piano, vocals and other. The native drum engine also runs a DrumSep model (`MDX23C-DrumSep-aufr33-jarredou`) that splits the drum stem into kick, snare, toms, hi-hat, ride and crash.

## 3. Tempo map
[beat-this](https://github.com/CPJKU/beat_this) finds beats and downbeats. Then `tempo.py` cleans them up:

- **Octave fix.** Trackers often lock onto half or double time, so the beat gets pulled into the 90 to 200 BPM range.
- **Regularize.** It walks the beats with a rolling beat length, fills missed beats, and drops extras. This catches trackers that switch between half and full time partway through a song.
- **Steady fit.** If every beat sits within 25ms of a straight line, the song is on a click, so it uses a perfectly steady grid.
- **One meter.** Downbeat detection is noisy, so the whole song gets the single most common bar length.

Every beat becomes exactly one quarter note in the MIDI file, with a tempo change at each beat if needed. That way the highway follows a live drummer who speeds up and slows down, and snapping notes to the grid is just rounding.

## 4. Transcribe (Expert only)
Each instrument picks an engine:

- **strum** runs the STRUM pipeline in `vendor/strum` (its own venv) and reads its Expert notes back. STRUM shifts its notes by a phase offset and trims its own copy of the audio, so we measure the real offset per instrument against that instrument's stem and correct it.
- **native drums** finds hits in each DrumSep piece. Kick is the kick lane, snare is red, hi-hat is yellow cymbal, ride is blue cymbal, crash is green cymbal, and toms are split into high, mid and floor by pitch. Hits that are really bleed from another piece get thrown out.
- **native guitar and bass** run [basic-pitch](https://github.com/spotify/basic-pitch) in a separate small venv (`.venvs/basicpitch`) to get pitched notes. Those get grouped into strums, then mapped onto 5 frets by relative pitch within a few seconds around each note, so higher notes go further right. Long notes become sustains.

## 5. Cleanup and difficulty levels
- `cleanup.py` snaps notes to the 16th grid, or to 8th triplets when they fit much better. It also enforces playability: at most two hands on drums, no tom and cymbal on the same color, chord size caps, and sustains that end before the next note.
- `reduce.py` builds Hard, Medium and Easy from Expert:
  - **Guitar and bass**: Hard is the 8th grid with 2-note chords. Medium drops the orange lane. Easy is single notes on quarter notes, green to yellow only.
  - **Drums**: lanes never move, notes only get dropped. Hard is 8ths with two hands. Medium is one hand plus fewer kicks. Easy is one thing at a time on quarter notes.

Any instrument with fewer than 30 Expert notes gets skipped, and its audio goes into the backing track.

## 6. Package
- `midi_out.py` writes `notes.mid` in Rock Band MIDI layout (480 ticks per quarter): tempo track, PART DRUMS, PART BASS, PART GUITAR, EVENTS (sections every 8 bars) and BEAT. Note ranges are Expert 96, Hard 84, Medium 72, Easy 60. Tom markers are 110 to 112 and overdrive is 116.
- The ogg files come from the stems through libsndfile, since Homebrew's ffmpeg has no vorbis encoder.
- `song.ini` gets difficulty ratings from Expert notes per second.
- `validate.py` checks the chart and writes `report.md`.

## Scoring
`rbgen score` matches generated notes against a human chart. It first finds the best overall time shift (within ±300ms), then matches notes greedily within ±50ms. It reports precision, recall, onset F1 (timing only) and note F1 (timing plus lane), per instrument and difficulty.
