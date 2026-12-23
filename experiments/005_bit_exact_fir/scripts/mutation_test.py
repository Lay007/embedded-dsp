"""Inject known defects into temporary copies and record which test notices them.

The repository files are never changed. Each mutant is built and tested in its
own temporary directory. A mutant that does not compile is INVALID and is left
out of the score. An unmodified copy must pass first.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[3]
EXPERIMENT = "experiments/005_bit_exact_fir"
NEEDED = (f"{EXPERIMENT}/CMakeLists.txt", f"{EXPERIMENT}/src", f"{EXPERIMENT}/scripts",
          "experiments/001_fir/scripts", "experiments/001_fir/results/target-216", "algorithms/fir", "tests/vectors/001_fir",
          "tests/vectors/005_bit_exact_fir")
FIR, DUAL = "algorithms/fir/fir_q15.c", "algorithms/fir/fir_q15_dual.c"
BACKEND, SINK = f"{EXPERIMENT}/src/backend.c", f"{EXPERIMENT}/src/sink.h"
ANALYZE, STUDY = f"{EXPERIMENT}/scripts/analyze.py", f"{EXPERIMENT}/scripts/numeric_study.py"
SESSION, BASELINE = f"{EXPERIMENT}/scripts/session.py", f"{EXPERIMENT}/scripts/baseline.py"

# id, file, [(original, mutated), ...], expected effect, a test that must fail
MUTANTS = (
    ("C1", FIR, [("-((-sum + 16384) / 32768)", "-((-sum + 16383) / 32768)")],
     "negative ties round toward zero", "kernels"),
    ("C2", FIR, [("rounded > INT16_MAX ? INT16_MAX :", "")],
     "positive overflow wraps instead of saturating", "kernels"),
    ("C3", FIR, [("int64_t sum = 0;", "int32_t sum = 0;")],
     "the accumulator wraps above 2^31", "kernels"),
    ("C4", FIR, [("filter->state + count, history", "filter->state + count - 1, history")],
     "history shifts by one sample between blocks", "kernels"),
    ("C5", FIR, [("memset(state, 0, (taps + max_block - 1) * sizeof(int16_t));", "")],
     "init keeps the previous stream", "kernels"),
    ("C6", DUAL, [("h + k + 2, newest - k - 2", "h + k + 2, newest - k")],
     "the second pair uses the wrong samples", "kernels"),
    ("C7", DUAL, [("sum < 0 ? -16384 : 16384", "sum < 0 ? 16384 : 16384")],
     "wrong rounding of negative sums", "kernels"),
    ("C8", BACKEND, [("c->taps.q15[padded - 1 - k] = h[k]", "c->taps.q15[taps - 1 - k] = h[k]")],
     "CMSIS zero padding lands on the newest sample", "kernels"),
    # The reviewed defects, put back one at a time.
    ("D1", ANALYZE, [("    if code:\n", "    if False:\n")],
     "a failed process passes with valid output", "analyzer"),
    ("D2", ANALYZE, [("len(hashes) != PASSES or ", "")],
     "one or three stream hashes are accepted", "analyzer"),
    ("D3", ANALYZE, [('    save_summary(output, {"status": "INCOMPLETE", "reason": "attempt started, no verdict recorded",\n'
                      '                          "raw_sha256": None})\n', ""),
                     ("    result = judge(attempt, mode, source, image=image)\n    save_summary(output, result)\n",
                      '    result = judge(attempt, mode, source, image=image)\n    if result["status"] == "PASS":\n'
                      "        save_summary(output, result)\n")],
     "an old PASS survives a later failure", "analyzer"),
    ("D4a", SINK, [("sink_byte(hash, from[i])",
                    "sink_byte(hash, (unsigned char)(((const uint32_t *)data)[i / 4] >> 8 * (i % 4)))")],
     "optimized code may miss typed stores", "sink_default"),
    ("D4b", SINK, [("    for (size_t i = 0; i < bytes; ++i) hash", "    for (size_t i = 0; i + 1 < bytes; ++i) hash")],
     "the last byte of a block is ignored", "sink_default"),
    ("D5", STUDY, [('"positive": int(np.sum(rounded > 32767))', '"positive": int(np.sum(rounded >= 32767))')],
     "an exact 32767 counts as saturated", "numeric_study"),
    ("D6a", SINK, [("(hash ^ byte) * 16777619u", "(hash << 1 | hash >> 31) ^ byte")],
     "a linear checksum cancels repeated blocks", "sink_default"),
    ("D6b", ANALYZE, [("if per_cycle * low[key] <", "if False and per_cycle * low[key] <")],
     "a call shorter than its arithmetic is accepted", "analyzer"),
    ("D7", ANALYZE, [("if typed(odd, name, int) != value:", "if typed(odd, name, int) != value and name != \"mismatches\":")],
     "impossible CMSIS probe counters are accepted", "analyzer"),
    ("D8a", ANALYZE, [("[examine(records) for records in frames]", "[examine(records) for records in frames[:1]]")],
     "a failed later frame of a capture stays hidden", "analyzer"),
    ("D8b", ANALYZE, [("json.loads(line, object_pairs_hook=unique, ", "json.loads(line, ")],
     "a repeated field overrides the verdict", "analyzer"),
    ("D9a", ANALYZE, [("if mode not in MODES[platform]:", "if mode not in MODES[HOST]:")],
     "a mode that the firmware does not have is accepted", "analyzer"),
    ("D9b", ANALYZE, [("if source not in SOURCES[begin[\"platform\"]]:", "if False:")],
     "a host record passes as a board capture", "analyzer"),
    ("D10a", SESSION, [("if not analyze.same(summary, result):", "if False:")],
     "a summary that contradicts its raw log is accepted", "analyzer"),
    ("D10b", BASELINE, [('for frame in rows_001(run["result"]):', 'for frame in rows_001(run["result"])[:1]:')],
     "a deviation in a later frame of a capture stays hidden", "analyzer"),
    ("D10c", SESSION, [('if new["sequence"] <= old["sequence"] < 2**31:', "if True:")],
     "a board that ran on counts as reset", "analyzer"),
    ("D10d", SESSION, [('if len({r["session"]["capture_id"] for r in runs}) != len(runs):', "if False:"),
                       ('elif len({r["session"]["order"] for r in runs}) != len(runs) or ', "elif ")],
     "one capture counts as several runs", "analyzer"),
    ("D10e", SESSION, [("if wanted is not None and not analyze.same(content_001(frame), wanted):", "if False:")],
     "another firmware passes as the Experiment 001 image", "analyzer"),
    ("D10f", BASELINE, [("    if worst > STOP_PERCENT:", "    if worst > 5:")],
     "the limit for STOP is too high", "analyzer"),
    ("D11a", ANALYZE, [('("intervals", [[calls, ["read", kernel, "read"]]],', '("intervals", record["intervals"],')],
     "a timed interval without the kernel is accepted", "analyzer"),
    ("D11b", ANALYZE, [('("elapsed", cycles,', '("elapsed", record["elapsed"],')],
     "a time of another interval is accepted", "analyzer"),
    ("D11c", ANALYZE, [("if products != (0 if idle else (32 if implementation == \"cmsis_q15\" else 31) * block):", "if False:")],
     "a replayed call without products is accepted", "analyzer"),
    ("D11d", ANALYZE, [("if set(traces) != set(timings):", "if False:")],
     "a series without a trace is accepted", "analyzer"),
    ("D12a", ANALYZE, [("if wanted is int and not low <= value < high:", "if False:")],
     "numbers outside the printed type are accepted", "analyzer"),
    ("D12b", ANALYZE, [("if type(record.get(name)) is not kind:", "if not isinstance(record.get(name), kind):")],
     "true is accepted as the number 1", "analyzer"),
    ("D12c", ANALYZE, [('if low[key] <= low[data.removesuffix("_ram"), "empty", block]:', "if False:")],
     "a filter as fast as the empty call is accepted", "analyzer"),
    ("D16a", SESSION, [("            independent += proven\n", "            independent += proven or bool(more[\"inferred\"])\n")],
     "a conclusion from the clocks counts as a proven reset", "analyzer"),
    ("D16b", SESSION, [('proven and action == "power-cycle" and bool(flags & POWER_ON_RESET)', 'proven and action == "power-cycle"')],
     "a power cycle without its reset flag is accepted", "analyzer"),
    ("D16c", SESSION, [("    if abs(difference) > CLOCKS_AGREE:\n", "    if False:\n")],
     "times are used although the clocks contradict each other", "analyzer"),
    ("D17a", ANALYZE, [("    if seen != expected_calls(digest, series):\n",
                        "    if not {WARMUP, calls - 1} < set(seen) or len(set(seen)) != len(seen):\n")],
     "a missing or exchanged observation is accepted", "analyzer"),
    ("D17b", ANALYZE, [("between.pop(draw % len(between))", "between[draw % len(between)]")],
     "both inner calls can coincide", "analyzer"),
    ("D17c", ANALYZE, [('if image is not None and begin.get("elf_sha256") != image:', "if False:")],
     "a trace of another image is accepted", "analyzer"),
)


def execute(command, cwd, timeout=300):
    done = subprocess.run(command, cwd=cwd, capture_output=True, text=True, timeout=timeout)
    return done.returncode, done.stdout + done.stderr


def attempt(work, name, changes, path, options):
    """Return (built, failed tests, executed tests, end of the log)."""
    copy = work / name
    for item in NEEDED:
        source, target = ROOT / item, copy / item
        target.parent.mkdir(parents=True, exist_ok=True)
        if source.is_dir():
            shutil.copytree(source, target, ignore=shutil.ignore_patterns("__pycache__"))
        else:
            shutil.copyfile(source, target)
    if path:
        text = (copy / path).read_text(encoding="utf-8")
        for original, mutated in changes:
            if text.count(original) != 1:
                raise SystemExit(f"{name}: expected one occurrence of {original!r} in {path}")
            text = text.replace(original, mutated)
        (copy / path).write_text(text, encoding="utf-8", newline="\n")
    build, scripts = copy / "build", copy / EXPERIMENT / "scripts"
    for command in (["cmake", "-S", str(copy / EXPERIMENT), "-B", str(build), *options],
                    ["cmake", "--build", str(build), "--config", "Release"]):
        code, log = execute(command, copy)
        if code:
            return False, [], 0, log[-600:]
    _, log = execute(["ctest", "--test-dir", str(build), "-C", "Release", "--timeout", "300"], copy)
    results = dict(re.findall(r"Test +#\d+: (\w+) \.+ *(?:\*+)?(Passed|Failed|Timeout|Not Run|Exception)", log))
    if not results:
        raise SystemExit(f"{name}: no tests were executed\n{log[-600:]}")
    code, study = execute([sys.executable, "-m", "unittest", "test_numeric_study"], scripts)
    if "Ran 4 tests" not in study:
        raise SystemExit(f"{name}: numeric study tests did not run\n{study[-600:]}")
    results["numeric_study"] = "Failed" if code else "Passed"
    # CTest skips the analyzer test when the kernel record is bad; that detects nothing.
    failed = sorted(k for k, v in results.items() if v not in ("Passed", "Not Run"))
    return True, failed, len(results), log[-600:]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--output", type=Path, help="write the results as JSON")
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--cmake-option", action="append", default=[], help="passed to every configuration")
    args = parser.parse_args()
    report = []
    with tempfile.TemporaryDirectory(prefix="exp005-mutation-") as temporary, ThreadPoolExecutor(args.jobs) as pool:
        work = Path(temporary)
        built, failed, total, log = attempt(work, "control", [], None, args.cmake_option)
        if not built or failed or "Not Run" in log:
            raise SystemExit(f"unmodified copy: failed {failed}\n{log}")
        print(f"control: {total} tests pass")

        def one(mutant):
            name, path, changes, effect, expected = mutant
            built, failed, _, _ = attempt(work, name, changes, path, args.cmake_option)
            status = "INVALID" if not built else "KILLED" if failed else "SURVIVED"
            return {"id": name, "file": path, "original": [a for a, _ in changes], "mutated": [b for _, b in changes],
                    "expected_effect": effect, "expected_test": expected, "status": status, "failed_tests": failed}

        for row in pool.map(one, MUTANTS):
            report.append(row)
            print(f"{row['id']}: {row['status']} by {', '.join(row['failed_tests']) or '-'} ({row['expected_effect']})")
    valid = [r for r in report if r["status"] != "INVALID"]
    killed = [r for r in valid if r["status"] == "KILLED"]
    unexpected = [r["id"] for r in report if r["expected_test"] not in r["failed_tests"]]
    print(f"score {len(killed)}/{len(valid)} executed mutants, {len(report) - len(valid)} invalid")
    if args.output:
        args.output.write_text(json.dumps({"control_tests": total, "executed": len(valid), "killed": len(killed),
                                           "mutants": report}, indent=1) + "\n", encoding="utf-8", newline="\n")
    if unexpected:
        raise SystemExit(f"not detected by the expected test: {', '.join(unexpected)}")


if __name__ == "__main__":
    main()
