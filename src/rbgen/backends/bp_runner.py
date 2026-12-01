"""Runs inside .venvs/basicpitch (basic-pitch can't share our numpy 2 env).

usage: python bp_runner.py <stem.wav> <out.json> <min_hz> <max_hz>
Writes [[start, end, midi_pitch, amplitude], ...]
"""

import json
import sys

import scipy.signal as ss

if not hasattr(ss, "gaussian"):  # moved to scipy.signal.windows in scipy 1.13
    from scipy.signal.windows import gaussian

    ss.gaussian = gaussian

from basic_pitch import FilenameSuffix, build_icassp_2022_model_path  # noqa: E402
from basic_pitch.inference import Model, predict  # noqa: E402


def main() -> None:
    stem, out, lo, hi = sys.argv[1], sys.argv[2], float(sys.argv[3]), float(sys.argv[4])
    model = Model(build_icassp_2022_model_path(FilenameSuffix.onnx))
    _, _, events = predict(
        stem,
        model,
        onset_threshold=0.5,
        frame_threshold=0.3,
        minimum_note_length=60,
        minimum_frequency=lo,
        maximum_frequency=hi,
        melodia_trick=True,
    )
    notes = [[float(s), float(e), int(p), float(a)] for s, e, p, a, *_ in events]
    with open(out, "w") as fh:
        json.dump(notes, fh)


if __name__ == "__main__":
    main()
