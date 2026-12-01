"""Runs inside vendor/strum/.venv. Never imported by the main env.

usage: python -I vocals_runner.py <strum_dir> <vocals.wav> <artist> <title> <out.json>

Calls STRUM's VocalsCharter on our own (untrimmed) vocal stem and writes the
lead phrases as JSON: [{"start", "end", "notes": [{"start", "end", "pitch",
"lyric", "pitchless", "slide"}]}].
"""

import json
import logging
import sys
from pathlib import Path


def main() -> None:
    strum_dir, wav, artist, title, out = sys.argv[1:6]
    strum = Path(strum_dir)
    sys.path[:0] = [str(strum / "scripts"), str(strum / "src")]
    logging.basicConfig(level=logging.INFO, format="%(asctime)s vocals: %(message)s", datefmt="%H:%M:%S")

    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # our src/, for lyrics_align
    import vocals_charter
    from rbgen.lyrics_align import align
    from vocals_charter import VocalsCharter

    found = {}
    fetch = vocals_charter.fetch_lyrics

    def fetch_and_keep(*a, **kw):
        found["lyrics"] = lyr = fetch(*a, **kw)
        if lyr and lyr.text:
            Path("lyrics.txt").write_text(lyr.text)  # kept for checking the chart against
        return lyr

    vocals_charter.fetch_lyrics = fetch_and_keep
    cache = Path("whisper_words.json")  # cwd is the song's work dir

    class Charter(VocalsCharter):
        def transcribe_lyrics(self, audio_path):
            if cache.exists():
                return json.loads(cache.read_text())
            lyr = found.get("lyrics")
            if lyr and lyr.text:
                # a hint about vocabulary and spelling; Whisper only reads ~200 tokens
                model = self._load_whisper()
                plain = model.transcribe
                model.transcribe = lambda *a, **kw: plain(*a, initial_prompt=" ".join(lyr.text.split())[:600], **kw)
            words = super().transcribe_lyrics(audio_path)
            cache.write_text(json.dumps(words))
            return words

        def _split_into_syllables(self, word, num_parts):
            # STRUM drops a word's leftover syllables when it has more
            # syllables than notes ("insecure" sung on two notes became
            # "in- sec-"). Fold the leftovers into the last note instead.
            if num_parts <= 1:
                return [word]
            syl = [x for x in self._hyphenator.inserted(word.strip()).split("-") if x] or [word]
            if len(syl) > num_parts:
                syl = syl[: num_parts - 1] + ["".join(syl[num_parts - 1 :])]
            out = [x + "-" for x in syl[:-1]] + [syl[-1]]
            return out + [""] * (num_parts - len(syl))  # held notes; rbgen marks them "+"

        def _align_lyrics_to_whisper(self, whisper_words, lrclib_text):
            lyr = found.get("lyrics")
            synced = [(l.time, l.text) for l in lyr.synced] if lyr and lyr.synced else None
            words = align(whisper_words, lrclib_text, synced)
            logging.info("lyrics: %d words placed from looked-up lyrics (%s)", len(words),
                         "line-timed" if synced else "plain text")
            return words

    charter = Charter(whisper_model="medium", device="cpu")
    lead, _harmonies = charter.transcribe(wav, artist=artist, title=title)
    phrases = [
        {
            "start": float(p.start_time),
            "end": float(p.end_time),
            "notes": [
                {
                    "start": float(n.start_time),
                    "end": float(n.end_time),
                    "pitch": int(n.midi_pitch),
                    "lyric": n.lyric or "",
                    "pitchless": bool(n.is_pitchless),
                    "slide": bool(n.connects_to_next),
                }
                for n in p.notes
            ],
        }
        for p in lead
    ]
    Path(out).write_text(json.dumps(phrases))


if __name__ == "__main__":
    main()
