"""Stage A: does the board still reproduce the recorded Experiment 001 cycles?

Give the output directories of at least three captures of the unchanged
Experiment 001 image, with a reset or power cycle between them. An Experiment
005 directory may follow with --a2; its deviations are only printed, because
they contain the image layout and are a result, not a criterion.

The limits are a preliminary convention, not a statistical guarantee. The two
recorded frames of one run have equal medians, so a repeat within one session
should deviate far less than 1 %; look for the reason even if it passes.
"""

import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
RECORDED = ROOT / "experiments/001_fir/results/target-216"
PASS_PERCENT, STOP_PERCENT, RUNS = 1.0, 3.0, 3
EXIT_CODE = {"PASS": 0, "STOP": 1, "REPEAT": 2, "INCOMPLETE": 3}


def medians(directory):
    """{(kernel, block): (median, minimum)} of the two float kernels at 216 MHz."""
    summary = json.loads((directory / "summary.json").read_bytes())
    begin = summary["configuration"]
    if summary["status"] != "PASS" or summary["evidence_level"] != "TARGET" or begin["core_hz"] != 216_000_000:
        raise ValueError(f"{directory}: not an accepted board record at 216 MHz")
    if begin["experiment"] == 1:
        rows = [(t["implementation"], t["block"], t["cycles"]["median"], t["cycles"]["min"]) for t in summary["timings"]]
    else:
        # Experiment 001 kept 101 calls, so compare the same number.
        rows = [(t["implementation"].removesuffix("_f32"), t["block"], t["median_of_first_101"], t["cycles"]["min"])
                for t in summary["timings"] if t["data"] == "exp001"]
    result = {(name, block): (median, low) for name, block, median, low in rows if name != "empty"}
    if set(result) != {(name, block) for name in ("c", "cmsis") for block in (16, 64, 128)}:
        raise ValueError(f"{directory}: unexpected timing set")
    return begin["experiment"], result


def deviations(measured, recorded):
    return {key: 100 * (measured[key][0] - recorded[key][0]) / recorded[key][0] for key in recorded}


def verdict(runs):
    """Judge the largest absolute deviation of every run, never an average."""
    worst = max(abs(d) for run in runs for d in run.values())
    if worst > STOP_PERCENT:
        return "STOP"
    if worst > PASS_PERCENT:
        return "REPEAT"
    return "PASS" if len(runs) >= RUNS else "INCOMPLETE"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("runs", type=Path, nargs="+", help="output directories of Experiment 001 captures")
    parser.add_argument("--a2", type=Path, help="output directory of an Experiment 005 board capture")
    args = parser.parse_args()
    _, recorded = medians(RECORDED)
    raw = [hashlib.sha256((d / "uart.ndjson").read_bytes()).hexdigest() for d in [RECORDED, *args.runs]]
    if len(set(raw)) != len(raw):
        raise SystemExit("the same record was given twice, or it is the committed one")
    runs = []
    for directory in [*args.runs, *([args.a2] if args.a2 else [])]:
        experiment, measured = medians(directory)
        if experiment != (5 if directory == args.a2 else 1):
            raise SystemExit(f"{directory}: record of another experiment")
        change = deviations(measured, recorded)
        print(f"{directory} (Experiment {experiment:03d})")
        for (name, block), percent in sorted(change.items()):
            median, low = measured[name, block]
            print(f"  {name:5s} {block:3d}: median {median:g}, minimum {low}, recorded {recorded[name, block][0]:g}, {percent:+.3f} %")
        if experiment == 1:
            runs.append(change)
    result = verdict(runs)
    print(f"stage A: {result}, {len(runs)} runs")
    raise SystemExit(EXIT_CODE[result])


if __name__ == "__main__":
    main()
