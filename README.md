# rbgen

Give it a song, get back a chart you can play in YARG or Clone Hero.

It splits the song into stems, works out drums, guitar and bass notes, builds Easy, Medium, Hard and Expert for each, charts the vocals with lyrics and pitch, and writes a ready-to-play song folder.

The charts are auto-generated, so expect them to feel roughly right rather than hand-charted. Drums come out best. Guitar is the weakest because real charters make judgment calls a model can't fully copy yet. If you want to help make it better, see [docs/improving.md](docs/improving.md).

## Easiest way: let Claude Code do it

You don't need to touch the command line beyond this.

1. Install [Claude Code](https://claude.com/claude-code).
2. Download this repo (green Code button > Download ZIP, then unzip it), or `git clone` it.
3. Open a terminal in the repo folder and run `claude`.
4. Tell it what you want, in plain words:

```
set this up
```
```
chart ~/Downloads/song.mp3
```
```
chart everything in ~/Music/to-chart
```
```
make a native version of the Tool song too so I can compare
```

The first time, it installs everything, which downloads about 5GB. It also asks where your YARG or Clone Hero songs folder is. After that, every chart it makes gets copied straight into that folder, and all you do is rescan in the game. It works out the artist and title from the file, even messy YouTube download names.

Each song takes about 5 to 10 minutes. You can keep chatting while it runs.

## Doing it by hand

### What you need

- A Mac with Apple Silicon. That's the only setup tested so far. Linux will probably work, Windows hasn't been tried.
- [uv](https://docs.astral.sh/uv/) and ffmpeg: `brew install uv ffmpeg`
- About 5GB of free disk for the models

### Setup (once)

```
git clone <this repo>
cd rockbandgen
scripts/setup.sh
```

This installs everything and downloads the models. It's safe to re-run if something fails partway through.

### Make a chart

```
uv run rbgen make "path/to/song.mp3" --artist "Van Morrison" --title "Brown Eyed Girl"
```

Most audio formats work, including mp3, wav, flac, m4a and mp4. A full song takes a few minutes. When it's done you get a folder in `out/` named `Artist - Title`:

```
notes.mid     the chart
song.ini      title, artist, difficulty ratings
song.ogg      backing track (everything without its own part)
drums.ogg     guitar.ogg     rhythm.ogg (bass)     vocals.ogg
album.jpg     cover art, when it can find one
report.md     note counts and any problems it spotted
```

Optional flags:
- `--album`, `--year` and `--genre` fill in song info
- `--art cover.jpg` sets your own cover art
- `--backend native` uses the other note engine (more on that below)
- `--drums native`, `--guitar strum` and so on mix engines per instrument
- `--only drums` charts just one part (`drums`, `guitar`, `bass` or `vocals`)
- `--no-vocals` skips vocals
- `--no-triplets` snaps everything to straight 16ths, which helps on straight rock songs that come out swingy

## Play it

Copy the folder into your game's songs folder, then rescan in the game.

- **YARG**: make a songs folder anywhere (say `~/Music/YARG Songs`), add it under Settings > Songs, and scan.
- **Clone Hero**: put it in Clone Hero's songs folder and rescan.

Drums use pro drums with separate toms and cymbals. If every drum note shows as a plain pad, turn on pro drums for that song.

## Two note engines

- **strum** (default) runs [STRUM](https://github.com/opria123/strum), an open-source model trained on about 5,000 community drum charts.
- **native** is built from standard audio tools here. It splits the kit into kick, snare, toms, hi-hat, ride and crash, finds each hit, and follows guitar and bass pitch to place notes.

Both produce charts in the same format with the same difficulty rules, so you can make one of each and see which feels better:

```
uv run rbgen make song.mp3 --artist X --title Y --backend native --out out_native
```

## Working on the code with AI

Claude Code, Codex, Cursor and similar tools pick up [AGENTS.md](AGENTS.md), which covers the project layout, how to test, and the known traps. Try asking for something like "the tempo jumps in odd-meter songs, fix it and add a test".

## Other commands

- `rbgen preview <folder> --inst drums --start 30` prints a text highway of a stretch of the chart
- `rbgen inspect <folder>` shows note counts for any song folder, including human-made ones
- `rbgen score <generated folder> <human folder>` measures how close a generated chart is to a human chart of the same song

## Known rough spots

- Songs that switch time signatures a lot, like Tool, can get a few stretches where the tempo jumps.
- Electronic and R&B songs often have no real guitar, so the guitar part gets skipped, or with `native` it charts the synths instead.
- Vocals use the real lyrics from lrclib.net when the song is listed there, which most popular songs are. Otherwise Whisper guesses the words, so expect some misheard lyrics. No harmonies yet.
- No keys, drum fills, or named sections yet.

## Don't commit songs

Audio and generated charts stay out of git (`out/`, `work/` and `reference/` are ignored). Please keep it that way, since the stems are copyrighted recordings.

## Credits

Built on [STRUM](https://github.com/opria123/strum), [python-audio-separator](https://github.com/nomadkaraoke/python-audio-separator), [beat-this](https://github.com/CPJKU/beat_this), [basic-pitch](https://github.com/spotify/basic-pitch), librosa and mido. Check their licenses before reusing their models.

More detail on the pipeline: [docs/how-it-works.md](docs/how-it-works.md).

## License

MIT, see [LICENSE](LICENSE). The models it downloads (STRUM, Demucs, beat-this, basic-pitch, Whisper) come with their own licenses.
