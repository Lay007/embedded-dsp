"""Check the published board measurements without a board, a programmer or private files.

    python scripts/board_evidence.py            check results/target-216
    python scripts/board_evidence.py --write    after an intended change of the evidence

The check repeats the evaluation of stages A to E from the raw logs, compares sizes
and hashes with manifest.json, and computes the statistics again. The statistics do
not use analyze.py: they read only the timing records of raw.ndjson. Every row of the
tables in board_results.md and board_results_RU.md has to follow from them.
"""

import argparse
import hashlib
import json
from pathlib import Path
import re
import statistics
import subprocess
import sys
import tempfile

import numpy as np

HERE = Path(__file__).resolve().parent
RESULTS = HERE.parent / "results/target-216"
RUNS = (1, 2, 3)
KERNELS = {"c_f32": "C float32", "cmsis_f32": "CMSIS float32", "c_q15": "C Q15", "cmsis_q15": "CMSIS Q15",
           "dual_q15": "dual-MAC Q15"}
BLOCKS = (16, 32, 64, 128, 256)
CORE_HZ, SAMPLE_RATE, SYSTICK = 216_000_000, 48_000, 216_000
BUDGET = CORE_HZ // SAMPLE_RATE
PROLONGED = 40  # cycles above the minimum; one interrupt adds more than that
LOCAL_PATH = re.compile(rb"[A-Za-z]:[\\/]|/(home|Users|mnt)/|\\\\Users\\\\")


def timings(directory):
    """{(data, kernel, block): cycles in the order of the calls} of the one complete frame."""
    lines = (directory / "raw.ndjson").read_bytes().split(b"\n")
    records = [json.loads(line) for line in lines if line.startswith(b'{"type":"timing"')]
    return {(r.get("data", ""), r["implementation"], r["block"]): r["cycles"] for r in records}


def summary(cycles):
    """Minimum, median, p95, p99 and maximum; the percentiles are the smallest value that covers the share."""
    ordered = sorted(cycles)
    return [ordered[0], statistics.median(ordered), *(ordered[-(-len(ordered) * p // 100) - 1] for p in (95, 99)), ordered[-1]]


def number(value, digits, russian):
    text = f"{value:,.{digits}f}"
    return text.replace(",", " ").replace(".", ",") if russian else text


def table_rows(runs, russian):
    """The rows of both tables. Median from the first run, the other columns over all runs."""
    rows = []
    for block in BLOCKS:
        stats = {k: [summary(r["q15_taps", k, block]) for r in runs] for k in KERNELS}
        for kernel, name in KERNELS.items():
            s, median = stats[kernel], stats[kernel][0][1]
            medians, maxima = [x[1] for x in s], [x[4] for x in s]
            columns = ([(min(x[0] for x in s), 0), (median, 0), (max(x[2] for x in s), 0), (max(x[3] for x in s), 0),
                        (max(maxima), 0), (median / block, 2)],
                       [(median * 1e6 / CORE_HZ, 2), (100 * median / (BUDGET * block), 2),
                        (100 - 100 * max(maxima) / (BUDGET * block), 2), (stats["c_f32"][0][1] / median, 2),
                        (stats["c_q15"][0][1] / median, 2), (100 * (max(medians) / min(medians) - 1), 4),
                        (max(maxima) - min(maxima), 0)])
            rows += [f"| {block} | {name} | " + " | ".join(number(v, d, russian) for v, d in c) + " |" for c in columns]
    return rows


def fit(rows, columns, weights):
    """Least squares of the relative error, with a constant."""
    x = np.array([[*(r[c] for c in columns), 1] for r in rows], float)
    return np.linalg.lstsq(x[weights] / np.array([r["cycles"] for r in rows])[weights, None],
                           np.ones(int(weights.sum())), rcond=None)[0], x


def line_model(run):
    """Cycles against the counts of flash_lines.py. Found after the measurement, no proof of a cause."""
    rows = [json.loads(line) for line in (RESULTS / "flash_lines.ndjson").read_text().splitlines()]
    rows = [{**r, "cycles": statistics.median(run[r["data"], r["implementation"], r["block"]])}
            for r in rows if r["implementation"] != "empty"]
    cycles, every = np.array([r["cycles"] for r in rows]), np.ones(len(rows), bool)
    result = {"series": len(rows)}
    for name, columns in (("lines", ("code_lines", "data_lines")), ("instructions", ("instructions",))):
        factors, x = fit(rows, columns, every)
        ratio = [r["cycles"] / r[columns[0]] for r in rows]
        left_out = {}
        for kernel in KERNELS:
            others = np.array([r["implementation"] != kernel for r in rows])
            predicted = x[~others] @ fit(rows, columns, others)[0]
            left_out[kernel] = round(float(100 * np.abs(predicted / cycles[~others] - 1).max()), 1)
        result[name] = {"cycles_per_unit": [round(min(ratio), 2), round(max(ratio), 2)],
                        "factors_and_constant": [round(float(f), 2) for f in factors],
                        "largest_error_percent": round(float(100 * np.abs(x @ factors / cycles - 1).max()), 1),
                        "largest_error_percent_for_a_kernel_left_out": left_out}
    return result


def period(cycles, length):
    """The most frequent duration for each position in a repeating group of calls, and its share."""
    groups = [cycles[i::length] for i in range(length)]
    return [[statistics.mode(g), round(g.count(statistics.mode(g)) / len(g), 2)] for g in groups]


def derive(directory):
    runs = [timings(directory / f"exp005-{n:02d}") for n in RUNS]
    first = runs[0]
    minima = {b: min(first["q15_taps", "cmsis_q15", b]) for b in BLOCKS}
    share, added = {}, []
    for (data, kernel, block), cycles in first.items():
        if data == "q15_taps" and (kernel.startswith("cmsis") or kernel == "c_q15" and block <= 128):
            low = min(cycles)
            longer = [c - low for c in cycles if c > low + PROLONGED]
            added += longer
            share[f"{kernel}/{block}"] = [round(100 * len(longer) / len(cycles), 1),
                                          round(100 * statistics.median(cycles) / SYSTICK, 1)]
    start = {}
    for path in sorted(directory.glob("exp00*/session.json")):
        s = json.loads(path.read_bytes())
        start[path.parent.name] = round(s["frames"][0]["begin"] - s["started"], 2)
    return {
        "note": "Computed from raw.ndjson, session.json and flash_lines.ndjson. See README.md for what each entry can support.",
        "calls_that_differ_from_the_first_run": {
            name: [sum(a != b for k in group[0] for a, b in zip(group[0][k], g[k])) for g in group[1:]]
            for name, group in (("exp001", [timings(directory / f"exp001-{n:02d}") for n in RUNS]), ("exp005", runs))},
        "seconds_from_opening_the_port_to_the_first_frame": start,
        "cmsis_q15_minimum": {"cycles": minima, "minus_641_minus_132_n": {b: m - 641 - 132 * b for b, m in minima.items()}},
        "systick": {"percent_of_prolonged_calls_and_duration_by_period": share,
                    "added_cycles": [min(added), max(added)]},
        "taps_in_ram_save_cycles_per_sample": {
            b: round((statistics.median(first["exp001", "c_f32", b]) - statistics.median(first["exp001_ram", "c_f32", b])) / b, 2)
            for b in (16, 64, 128)},
        "dual_q15_period_of_4": {b: period(first["q15_taps", "dual_q15", b], 4) for b in BLOCKS},
        "exp001_c_f32_period_of_3": {b: period(first["exp001", "c_f32", b], 3) for b in (16, 64, 128)},
        "flash_line_model": line_model(first)}


def encode(value):
    return (json.dumps(value, indent=1) + "\n").encode()


def published(directory):
    """The data files. The guides beside them may be edited without a new manifest."""
    return {p.relative_to(directory).as_posix(): {"bytes": p.stat().st_size, "sha256": hashlib.sha256(p.read_bytes()).hexdigest()}
            for p in sorted(directory.rglob("*")) if p.is_file() and p.name != "manifest.json" and p.suffix != ".md"}


def check(directory):
    """Return a list of problems."""
    problems, manifest = [], json.loads((directory / "manifest.json").read_bytes())
    actual = published(directory)
    problems += [f"{n}: size or SHA-256 differs from the manifest, or the file is missing or not listed"
                 for n in sorted(actual.keys() | manifest["files"].keys()) if actual.get(n) != manifest["files"].get(n)]
    problems += [f"{p.name}: holds a local path" for p in directory.rglob("*") if p.is_file() and LOCAL_PATH.search(p.read_bytes())]
    # The conditions in the manifest are those that the board itself has reported.
    for run in RUNS:
        for name, image in manifest["images"].items():
            begin = json.loads((directory / f"{name}-{run:02d}/raw.ndjson").read_bytes().split(b"\n")[0])
            session = json.loads((directory / f"{name}-{run:02d}/session.json").read_bytes())
            wrong = [r for r, v in manifest["registers"].items() if begin[r] != v]
            if wrong or session["image_sha256"] != image["elf_sha256"]:
                problems.append(f"{name}-{run:02d}: registers {wrong} or the image differ from the manifest")
    with tempfile.TemporaryDirectory() as temporary:
        report = Path(temporary) / "report.json"
        done = subprocess.run([sys.executable, HERE / "baseline.py", *(directory / f"exp001-{n:02d}" for n in RUNS), "--exp005",
                               *(directory / f"exp005-{n:02d}" for n in RUNS), "--output", report], capture_output=True, text=True)
        print("\n".join(line for line in done.stdout.splitlines() if line.startswith(("stage A", "A2 to E"))))
        if done.returncode or report.read_bytes() != (directory / "report.json").read_bytes():
            problems.append(f"report.json does not follow from the raw logs: {done.stdout[-500:]}{done.stderr[-500:]}")
    if encode(derive(directory)) != (directory / "derived.json").read_bytes():
        problems.append("derived.json does not follow from the raw logs")
    runs = [timings(directory / f"exp005-{n:02d}") for n in RUNS]
    for name, russian in (("board_results.md", False), ("board_results_RU.md", True)):
        shown = [line for line in (HERE.parent / name).read_text(encoding="utf-8").splitlines()
                 if re.match(rf"\| ({'|'.join(map(str, BLOCKS))}) \| ", line)]
        wanted = table_rows(runs, russian)
        if sorted(shown) != sorted(wanted):
            problems.append(f"{name}: rows that do not follow from the raw logs: {sorted(set(shown) ^ set(wanted))[:4]}")
        else:
            print(f"{name}: {len(shown)} table rows computed again")
    print(f"{len(actual)} data files, {sum(f['bytes'] for f in actual.values())} bytes")
    return problems


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--write", action="store_true", help="write derived.json and the file list of manifest.json first")
    args = parser.parse_args()
    if args.write:
        (RESULTS / "derived.json").write_bytes(encode(derive(RESULTS)))
        manifest = json.loads((RESULTS / "manifest.json").read_bytes())
        (RESULTS / "manifest.json").write_bytes(encode({**manifest, "files": published(RESULTS)}))
    problems = check(RESULTS)
    print("\n".join(f"FAIL: {p}" for p in problems) or "board evidence: PASS")
    raise SystemExit(bool(problems))


if __name__ == "__main__":
    main()
