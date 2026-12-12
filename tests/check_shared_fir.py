"""Compare the portable streaming FIR with the cpp-dsp-showcase CSV references.

Run from the embedded-dsp root with Python 3 and cc or an MSVC developer shell:
python tests/check_shared_fir.py ../cpp-dsp-showcase/verification/vectors/fir_q15
The reference set was checked at cpp-dsp-showcase e584fae. No board is used.
"""

import csv
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIR = ROOT / "algorithms" / "fir"


def read(path, column):
    with path.open(encoding="utf-8", newline="") as stream:
        return [float(row[column]) for row in csv.DictReader(stream)]


def run(directory):
    with tempfile.TemporaryDirectory() as tmp:
        sources = [str(FIR / "fir_f32.c"), str(ROOT / "tests/shared_fir.c")]
        if os.name == "nt":
            exe = Path(tmp) / "stream.exe"
            command = ["cl", "/nologo", "/std:c11", "/fp:strict", "/I", str(FIR),
                       *sources, "/Fe:" + str(exe)]
        else:
            exe = Path(tmp) / "stream"
            command = ["cc", "-std=c11", "-ffp-contract=off", "-I", str(FIR),
                       *sources, "-o", str(exe)]
        subprocess.run(command, cwd=tmp, check=True)
        for name in ("impulse", "negative_taps", "saturation", "signed", "ties"):
            x = read(directory / f"{name}_input.csv", "q15")
            h = read(directory / f"{name}_taps.csv", "q15")
            expected = read(directory / f"{name}_expected.csv", "float64")
            # Float outputs must retain values outside the Q15 saturation range.
            samples = [v / 32768 for v in h + x] + [0] * (len(h) - 1)
            data = f"{len(h)} {len(x) + len(h) - 1}\n" + " ".join(map(str, samples))
            result = subprocess.run([str(exe)], input=data, text=True, check=True,
                                    capture_output=True)
            rows = result.stdout.splitlines()
            if len(rows) != 3 or not expected:
                raise ValueError(f"{name}: missing block runs or reference")
            for block, line in zip((1, 2, 5), rows):
                actual = list(map(float, line.split()))
                if len(actual) != len(expected) or not all(
                    abs(a - b) <= 1e-6 for a, b in zip(actual, expected)
                ):
                    raise ValueError(f"{name}: mismatch for block size {block}")
            print(f"{name}: {len(expected)} outputs passed for blocks 1, 2, 5")


if __name__ == "__main__":
    run(Path(sys.argv[1]))
