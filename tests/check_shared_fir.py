"""Check portable C streaming FIRs against shared CSV and optionally C++17."""

import argparse
import csv
import json
import math
import os
from pathlib import Path
import struct
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
FIR = ROOT / "algorithms" / "fir"
BLOCKS = (1, 2, 5, 16, 64)
BASE = ("impulse", "signed", "ties", "saturation", "negative_taps")
EXTRA = ("stream", "wide_sum")
TOL = 1e-6


def build(tmp, cpp=None):
    if cpp:
        core = cpp / "dsp_core"
        sources = [core / "src/dsp.cpp", ROOT / "tests/shared_fir.cpp"]
        include = core / "include"
    else:
        sources = [FIR / "fir_f32.c", FIR / "fir_q15.c", ROOT / "tests/shared_fir.c"]
        include = FIR
    exe = tmp / ("batch" if cpp else "stream")
    if os.name == "nt":
        exe = exe.with_suffix(".exe")
        flags = ["/std:c++17", "/EHsc"] if cpp else ["/std:c11"]
        command = ["cl", "/nologo", *flags, "/fp:strict", "/I", include, *sources,
                   "/Fe:" + str(exe)]
    else:
        flags = ["c++", "-std=c++17"] if cpp else ["cc", "-std=c11"]
        command = [*flags, "-ffp-contract=off", "-I", include, *sources, "-o", exe]
    subprocess.run(command, cwd=tmp, check=True)
    return exe


def read(path):
    with path.open(encoding="ascii", newline="") as stream:
        rows = list(csv.DictReader(stream))
    if not rows or any(not -32768 <= int(r["q15"]) <= 32767 for r in rows):
        raise ValueError(f"{path}: expected signed Q15 values")
    return rows


def execute(exe, h, x, block=None):
    header = [len(h), len(x)]
    if block is not None:
        header.append(block)
    data = " ".join(map(str, header + h + x)) + "\n"
    text = subprocess.run([exe], input=data, text=True, stdout=subprocess.PIPE,
                          check=True).stdout
    # Restore the exact binary32 represented by the nine significant digits.
    return [(int(q), struct.unpack("f", struct.pack("f", float(f)))[0])
            for q, f in (line.split() for line in text.splitlines())]


def check(label, actual, expected, baseline=None):
    if len(actual) != len(expected):
        raise ValueError(f"{label}: got {len(actual)} outputs, expected {len(expected)}")
    peak = 0.0
    for i, ((q, f), (ref_q, ref_f)) in enumerate(zip(actual, expected)):
        error = abs(f - ref_f)
        if q != ref_q or not math.isfinite(error) or error > TOL:
            raise ValueError(f"{label}[{i}]: got {(q, f)}, expected {(ref_q, ref_f)}")
        if baseline is not None and (q, f) != baseline[i]:
            raise ValueError(f"{label}[{i}]: differs from {baseline[i]}")
        peak = max(peak, error)
    return peak


def run(directory, cpp):
    cases = BASE
    if cpp or any(directory.glob("stream_*.csv")) or any(directory.glob("wide_sum_*.csv")):
        cases += EXTRA
    report = {"blocks": BLOCKS, "cpp": bool(cpp), "passes": 2, "cases": {}}
    with tempfile.TemporaryDirectory() as tmp:
        stream = build(Path(tmp))
        batch = build(Path(tmp), cpp) if cpp else None
        for name in cases:
            x = [int(r["q15"]) for r in read(directory / f"{name}_input.csv")]
            h = [int(r["q15"]) for r in read(directory / f"{name}_taps.csv")]
            expected = [(int(r["q15"]), float(r["float64"]))
                        for r in read(directory / f"{name}_expected.csv")]
            padded = x + [0] * (len(h) - 1)
            if len(expected) != len(padded):
                raise ValueError(f"{name}: incomplete full convolution")
            baseline = execute(batch, h, x) if batch else None
            if batch:
                check(f"{name}/C++", baseline, expected)
            peak = 0.0
            for block in BLOCKS:
                label = f"{name}/block={block}"
                rows = execute(stream, h, padded, block)
                if baseline is None:
                    baseline = rows[:len(expected)]
                peak = max(peak, check(label, rows, expected * 2, baseline * 2))
            report["cases"][name] = {"outputs": len(expected), "max_float32_error": peak}
            print(f"{name}: {len(expected)} outputs, Q15 exact, max float32 error {peak:.3g}")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("vectors", type=Path, help="shared fir_q15 CSV directory")
    parser.add_argument("--cpp", type=Path, help="cpp-dsp-showcase checkout for direct comparison")
    parser.add_argument("--report", type=Path, help="write a JSON summary on success")
    args = parser.parse_args()
    result = run(args.vectors, args.cpp.resolve() if args.cpp else None)
    if args.report:
        args.report.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
