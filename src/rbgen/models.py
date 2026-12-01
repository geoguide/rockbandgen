"""Core data types shared across pipeline stages."""

from __future__ import annotations

from dataclasses import dataclass, field

TPQ = 480  # ticks per quarter note, standard for RB/CH charts

INSTRUMENTS = ("drums", "guitar", "bass")
DIFFICULTIES = ("expert", "hard", "medium", "easy")

# Lanes
#   guitar/bass: 0=green 1=red 2=yellow 3=blue 4=orange
#   drums:       0=kick  1=red(snare) 2=yellow 3=blue 4=green
#                lanes 2-4 carry a `cymbal` flag (pro drums)
LANE_NAMES = {
    "drums": ["kick", "red", "yellow", "blue", "green"],
    "guitar": ["green", "red", "yellow", "blue", "orange"],
    "bass": ["green", "red", "yellow", "blue", "orange"],
}


@dataclass
class RawNote:
    """A transcribed note in seconds, before quantizing to the beat grid."""

    time: float
    lane: int
    duration: float = 0.0
    cymbal: bool = False
    strength: float = 1.0  # detector confidence / loudness, used when thinning


@dataclass(order=True)
class Note:
    """A note on the chart grid, in ticks."""

    tick: int
    lane: int
    length: int = 0  # sustain length in ticks (0 = no sustain)
    cymbal: bool = field(default=False, compare=False)
    strength: float = field(default=1.0, compare=False)


# instrument -> difficulty -> notes
Chart = dict[str, dict[str, list[Note]]]
