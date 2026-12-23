"""Judge the board stages from registered captures.

Stage A asks whether the board still reproduces the recorded Experiment 001
cycles. Give at least three captures of the unchanged image, made by session.py.
Every number is derived again from the raw logs. With --exp005 the captures of
the Experiment 005 image follow; their comparisons (A2 to E) are results without
a limit and are printed only after stage A has passed.

The limits are an engineering convention, not a statistical bound. See
hardware_plan.md for the reasons.
"""

import argparse
from fractions import Fraction
import json
from pathlib import Path
import statistics

import analyze
import session

NORMAL_PERCENT, PASS_PERCENT, STOP_PERCENT, RUNS = Fraction("0.1"), 1, 3, 3
EXIT_CODE = {"PASS": 0, "STOP": 1, "REPEAT": 2, "INCOMPLETE": 3, "FAIL": 4}
# stage: [(series, reference), ...]; a series is (data, implementation)
STAGES = {
    "A3 tap memory": [(("exp001_ram", "c_f32"), ("exp001", "c_f32"))],
    "B coefficients and input": [(("q15_taps", "c_f32"), ("exp001_ram", "c_f32")),
                                 (("q15_taps", "cmsis_f32"), ("exp001", "cmsis_f32"))],
    "C number format": [(("q15_taps", "c_q15"), ("q15_taps", "c_f32"))],
    "D library kernel": [(("q15_taps", "cmsis_q15"), ("q15_taps", "c_q15")),
                         (("q15_taps", "cmsis_q15"), ("q15_taps", "dual_q15"))],
    "E two products per instruction": [(("q15_taps", "dual_q15"), ("q15_taps", "c_q15"))],
}


def percent(measured, reference):
    return 100 * (Fraction(measured) - Fraction(reference)) / Fraction(reference)


def rows_001(result):
    """[{(kernel, block): (median, minimum)}, ...], one entry for each complete frame."""
    return [{(t["implementation"], t["block"]): (t["median"], t["min"]) for t in frame} for frame in result["timings"]]


def rows_005(result):
    return {(t["data"], t["implementation"], t["block"]):
            {"median": t["cycles"]["median"], "min": t["cycles"]["min"], "first_101": t["median_of_first_101"]}
            for t in result["timings"]}


def deviations(measured, recorded):
    """Percent for the median and the minimum of every filter series."""
    return {(*key, name): percent(measured[key][i], recorded[key][i])
            for key in recorded if key[0] != "empty" for i, name in enumerate(("median", "minimum"))}


def verdict(worst, runs):
    if worst > STOP_PERCENT:
        return "STOP"
    if worst > PASS_PERCENT:
        return "REPEAT"
    return "PASS" if runs >= RUNS else "INCOMPLETE"


def combine(worst, runs):
    """Doubts about the independence of the runs limit a PASS, but never soften a worse verdict."""
    independent, notes = session.independence(runs)
    status = verdict(worst, independent)
    if notes["problems"] and status == "PASS":
        status = "INCOMPLETE"
    return {"status": status, "captures": len(runs), "independent_runs": independent}, notes


def stage_a(directories):
    recorded, content, _ = session.recorded_001()
    reference = rows_001(recorded)[0]
    manifest = json.loads((session.RECORDED / "manifest.json").read_bytes())
    runs = [session.load(d, 1, content) for d in directories]
    worst, listing, explain = Fraction(0), {}, []
    for run in runs:
        name = run["directory"].name
        if run["session"]["image_sha256"] != manifest["executable_sha256"]:
            raise analyze.EvidenceError(f"{name}: not the recorded Experiment 001 image")
        for frame in rows_001(run["result"]):
            change = deviations(frame, reference)
            key = max(change, key=lambda k: abs(change[k]))
            if name not in listing or abs(change[key]) > abs(Fraction(listing[name]["exact"])):
                listing[name] = {"largest_percent": round(float(change[key]), 4), "exact": str(change[key]),
                                 "series": f"{key[0]}/block={key[1]}/{key[2]}"}
            worst = max(worst, abs(change[key]))
            if abs(change[key]) > NORMAL_PERCENT:
                explain.append(f"{name}: {key[0]}/block={key[1]}: {key[2]} differs by {float(change[key]):+.3f} %")
            if any(frame[k] != reference[k] for k in reference if k[0] == "empty"):
                explain.append(f"{name}: the empty call takes another time than recorded")
    status, notes = combine(worst, runs)
    notes["explain"] += explain
    return {"stage": "A", **status, "largest_percent": round(float(worst), 4), "runs": listing, **notes}, runs


def stages_005(directories, runs_a):
    """Repeatability of the Experiment 005 runs and the comparisons A2 to E."""
    runs = [session.load(d, 5) for d in directories]
    for run in runs:
        if any(run["result"]["caches"].values()):
            raise analyze.EvidenceError(f"{run['directory'].name}: a cache image is a separate series")
    series = [rows_005(r["result"]) for r in runs]
    worst = max(abs(percent(s[k][n], series[0][k][n])) for s in series for k in s if k[1] != "empty" for n in ("median", "min"))
    status, notes = combine(worst, runs)
    if worst > NORMAL_PERCENT:
        notes["explain"].append(f"the runs differ by up to {float(worst):.3f} %")
    notes["explain"] += [f"{r['directory'].name}: {f}" for r in runs for f in r["result"]["plausibility"]["findings"]]

    def middle(key, name):
        return statistics.median(s[key][name] for s in series)

    def row(series_name, reference_name, block, values):
        return {"series": series_name, "reference": reference_name, "block": block,
                **{n: {"cycles": a, "reference": b, "percent": round(float(percent(a, b)), 3)} for n, (a, b) in values.items()}}

    frames_a = [f for r in runs_a for f in rows_001(r["result"])]
    comparisons = {"A2 layout and measurement code": [
        row(f"exp001/{name}_f32", f"Experiment 001 {name}", block, {
            # Experiment 001 kept 101 calls, so compare the same number.
            "median": (middle(("exp001", name + "_f32", block), "first_101"), statistics.median(f[name, block][0] for f in frames_a)),
            "minimum": (middle(("exp001", name + "_f32", block), "min"), statistics.median(f[name, block][1] for f in frames_a))})
        for name in ("c", "cmsis") for block in (16, 64, 128)]}
    for stage, pairs in STAGES.items():
        comparisons[stage] = [
            row("/".join(new), "/".join(old), block, {
                "median": (middle((*new, block), "median"), middle((*old, block), "median")),
                "minimum": (middle((*new, block), "min"), middle((*old, block), "min"))})
            for new, old in pairs for block in analyze.TIMED_BLOCKS if (*new, block) in series[0] and (*old, block) in series[0]]
    return {"stage": "A2 to E", **status, "largest_percent_between_runs": round(float(worst), 4), **notes,
            "comparisons": comparisons}


def show(report):
    for title, name in (("verified", "verified"), ("concluded from the clocks", "inferred"),
                        ("stated by the operator, not verifiable", "stated_by_operator"),
                        ("needs an explanation in the report", "explain"), ("problem", "problems")):
        for text in report[name]:
            print(f"  {title}: {text}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("runs", type=Path, nargs="+", help="session directories of the Experiment 001 image")
    parser.add_argument("--exp005", type=Path, nargs="+", default=[], help="session directories of the Experiment 005 image")
    parser.add_argument("--output", type=Path, help="write the report as JSON")
    args = parser.parse_args()
    if args.output:
        # No earlier verdict may survive an attempt that ends in an error.
        args.output.unlink(missing_ok=True)
    try:
        report, runs = stage_a(args.runs)
        reports = [report]
        if args.exp005 and report["status"] == "PASS":
            reports.append(stages_005(args.exp005, runs))
    except (analyze.EvidenceError, OSError, KeyError, TypeError, AttributeError) as error:
        status = "INCOMPLETE" if isinstance(error, analyze.IncompleteEvidence) else "FAIL"
        print(f"stage A: {status}: {error}" if not isinstance(error, KeyError) else f"stage A: FAIL: malformed: {error!r}")
        raise SystemExit(EXIT_CODE[status]) from None
    print(f"stage A: {report['status']}, {report['independent_runs']} independent runs in {len(runs)} captures, "
          f"largest deviation {report['largest_percent']} %")
    for name, entry in report["runs"].items():
        print(f"  {name}: {entry['series']} {entry['largest_percent']:+} %")
    show(report)
    if args.exp005 and len(reports) == 1:
        print("A2 to E: not evaluated, because stage A has not passed")
    for later in reports[1:]:
        print(f"A2 to E: {later['status']}, runs differ by up to {later['largest_percent_between_runs']} %")
        show(later)
        for stage, rows in later["comparisons"].items():
            print(f" {stage}")
            for r in rows:
                print(f"  {r['series']:22s} / {r['reference']:22s} {r['block']:3d}: median {r['median']['percent']:+9.3f} %, "
                      f"minimum {r['minimum']['percent']:+9.3f} %")
    if args.output:
        analyze.replace(args.output, (json.dumps(reports, indent=1) + "\n").encode())
    raise SystemExit(max(EXIT_CODE[r["status"]] for r in reports))


if __name__ == "__main__":
    main()
