"""Break the benchmark firmware on purpose and record which check notices.

Every mutant is a real Arm image, built in a temporary directory and executed on
the emulated Cortex-M7, then judged by analyze.py like any other record. The
report counts the timed series with a wrong output hash and with a wrong
execution trace separately. A mutant with correct hashes shows what the board
record alone cannot reveal. The repository files are never changed. A mutant that
does not build is INVALID.

Needs the Arm toolchain, Ninja and requirements.txt.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

import analyze

ROOT = Path(__file__).resolve().parents[3]
EXPERIMENT = "experiments/005_bit_exact_fir"
BRINGUP = "experiments/000_bringup/exp000_bringup"
NEEDED = (f"{EXPERIMENT}/CMakeLists.txt", f"{EXPERIMENT}/src", f"{EXPERIMENT}/scripts",
          "experiments/001_fir/scripts", "algorithms/fir", "tests/vectors/001_fir", "tests/vectors/005_bit_exact_fir",
          f"{BRINGUP}/Src", f"{BRINGUP}/Inc", f"{BRINGUP}/cmake", f"{BRINGUP}/stm32f767xi_flash.ld")
TARGET, BACKEND = f"{EXPERIMENT}/src/main_target.c", f"{EXPERIMENT}/src/backend.c"
FIR = "algorithms/fir/fir_q15.c"

CALL = "        process(&context, &input, &output, block);\n"
LOOP = "r < WARMUP + REPETITIONS; ++r) {\n        /* The input repeats"
HASHED = "        sink = consume_output(sink, r, bytes);\n"
START, END = "        const uint32_t start = cycle_counter_read();\n", "        const uint32_t end = cycle_counter_read();\n"
# A correct shortcut inside a kernel: the same taps, history and input give the same block.
INPUT = "    memcpy(filter->state + history, input, count * sizeof(int16_t));\n"
HISTORY = "    memmove(filter->state, filter->state + count, history * sizeof(int16_t));\n"
CACHED = ("    static int16_t old_state[1024], old_output[1024];\n    static const int16_t *old_taps;\n"
          "    static size_t old_count, old_history, repeats;\n"
          "    const size_t used = history + count;\n    const bool fits = used <= 1024;\n"
          "    if (fits && old_taps == filter->coefficients && old_count == count && old_history == history &&\n"
          "        !memcmp(old_state, filter->state, used * sizeof(int16_t))) {\n        if (CONDITION) {\n"
          "            memcpy(output, old_output, count * sizeof(int16_t));\n"
          "            memmove(filter->state, filter->state + count, history * sizeof(int16_t));\n"
          "            return true;\n        }\n    } else {\n        repeats = 0;\n    }\n")
STORE = ("    if (fits) {\n        memcpy(old_state, filter->state, used * sizeof(int16_t));\n"
         "        memcpy(old_output, output, count * sizeof(int16_t));\n        old_taps = filter->coefficients;\n"
         "        old_count = count;\n        old_history = history;\n    }\n")
FILTERS = len([k for k in analyze.timing_keys() if k[1] != "empty"])
ALL = len(analyze.timing_keys())


def call(text):
    return [(CALL, text)]


STATIC = "static uint32_t cycles[REPETITIONS];\n"
SAVED = STATIC + "static uint32_t previous[MAX_BLOCK], current[MAX_BLOCK];\n"
SWAP = ("            memcpy(current, &output, bytes);\n            memcpy(&output, previous, bytes);\n"
        "            memcpy(previous, current, bytes);\n")

# DETECTED: the analyzer reports FAIL. REFUSED: the emulator cannot trace the image,
# so the record stays INCOMPLETE. BY CHANCE: a known limit, the record
# usually passes.
# id, file, changes (a change of another file names it first), defect, expected verdict, series that must notice (None: another check does)
MUTANTS = (
    ("M1", TARGET, call("        if (r < WARMUP) process(&context, &input, &output, block);\n"
                        "        else memset(&output, 0, sizeof(output));\n"),
     "zeros instead of a filter after the warm-up", "DETECTED", ALL),
    ("M2", TARGET, call("        if (r < WARMUP) process(&context, &input, &output, block);\n"),
     "no call after the warm-up, output left as it is", "DETECTED", FILTERS),
    ("M3", TARGET, call("        if (r != WARMUP) process(&context, &input, &output, block);\n"),
     "first measured call missing", "DETECTED", FILTERS),
    ("M4", TARGET, call("        if (r != WARMUP + REPETITIONS - 1) process(&context, &input, &output, block);\n"),
     "last measured call missing", "DETECTED", FILTERS),
    ("M5", TARGET, call("        if (r != WARMUP + REPETITIONS / 2) process(&context, &input, &output, block);\n"),
     "one call in the middle missing", "DETECTED", FILTERS),
    ("M6", TARGET, call("        if (r < WARMUP || r % 2) process(&context, &input, &output, block);\n"
                        "        else memset(&output, 0, sizeof(output));\n"),
     "every second call replaced by zeros", "DETECTED", ALL),
    ("M7", TARGET, call(CALL + "        if (r == WARMUP + REPETITIONS / 2) *(unsigned char *)&output ^= 1u;\n"),
     "lowest bit of one sample in one call", "DETECTED", ALL),
    ("M8", TARGET, call("        unsigned char last[4], *const end_of_output = (unsigned char *)&output + bytes;\n"
                        "        memcpy(last, end_of_output - bytes / block, bytes / block);\n" + CALL +
                        "        if (r >= WARMUP) memcpy(end_of_output - bytes / block, last, bytes / block);\n"),
     "last sample of the block not stored", "DETECTED", FILTERS),
    ("M9", TARGET, call("        if (r >= WARMUP) memset(&context.state, 0, sizeof(context.state));\n" + CALL),
     "filter state cleared between blocks", "DETECTED", FILTERS),
    ("M10a", TARGET, [(STATIC, SAVED), (CALL, CALL + "        {\n" + SWAP + "        }\n")],
     "every call returns the previous block", "DETECTED", ALL),
    # The empty series change on every call, so they expose a substitution in the
    # shared loop. M10b and M13 leave them alone to show the limit of the hash.
    # The previous block equals the current one, but memcpy has stored it.
    ("M10b", TARGET, [(STATIC, SAVED), (CALL, CALL + "        if (r < WARMUP) {\n            memcpy(previous, &output, bytes);\n"
                                        "        } else if (process != empty_process) {\n" + SWAP + "        }\n")],
     "measured filter calls return the previous block, which equals the current one", "DETECTED", 0),
    ("M10c", BACKEND, [("    (void)fir_q15_process(&c->filter.q15, in, out, count);\n",
                        "    static int16_t previous[MAX_BLOCK], current[MAX_BLOCK];\n"
                        "    (void)fir_q15_process(&c->filter.q15, in, current, count);\n"
                        "    memcpy(out, previous, count * sizeof(int16_t));\n"
                        "    memcpy(previous, current, count * sizeof(int16_t));\n")],
     "a kernel returns its previous block; streams with changing input notice", "DETECTED", None),
    ("M11a", TARGET, [(LOOP, LOOP.replace("REPETITIONS;", "REPETITIONS - 1;"))],
     "999 measured calls", "DETECTED", ALL),
    ("M11b", TARGET, [(LOOP, LOOP.replace("REPETITIONS;", "REPETITIONS + 1;")),
                      ("if (r >= WARMUP) cycles", "if (r >= WARMUP && r < WARMUP + REPETITIONS) cycles")],
     "one extra call", "DETECTED", ALL),
    ("M11c", TARGET, [("consume_output(sink, r, bytes)", "consume_output(sink, r + 1, bytes)")],
     "wrong call number", "DETECTED", ALL),
    ("M11d", TARGET, [("if (r >= WARMUP) cycles", "if (r > WARMUP) cycles")],
     "first measured time not stored", "DETECTED", None),
    # Unused taps would leave the image, and without their symbol nothing can be traced.
    ("M12", TARGET, [("    memcpy(input.f32, exp001_noise, block * sizeof(float));\n",
                      "    (void)*(const volatile float *)exp001_taps;\n    memcpy(input.f32, exp001_noise, block * sizeof(float));\n"),
                     ("(void)context_init(&context, b, f->h, f->taps);", "(void)context_init(&context, b, f->x, f->taps);"),
                     ("memcpy(context.taps.f32, exp001_taps, sizeof(exp001_taps));",
                      "memcpy(context.taps.f32, exp001_noise, sizeof(exp001_taps));"),
                     ("context.filter.f32.coefficients = exp001_taps;", "context.filter.f32.coefficients = exp001_noise;")],
     "correct kernels with wrong coefficients", "DETECTED", FILTERS),
    ("M13", TARGET, [(STATIC, SAVED), (CALL, "        if (r < WARMUP || process == empty_process) {\n"
                                       "            process(&context, &input, &output, block);\n"
                                       "            memcpy(previous, &output, bytes);\n        } else {\n"
                                       "            memcpy(&output, previous, bytes);\n        }\n")],
     "saved correct block copied instead of a call", "DETECTED", 0),
    ("M14", TARGET, [("        prepare_output(bytes);\n",
                      "        if (r < WARMUP || process == empty_process) prepare_output(bytes);\n"),
                     (CALL, "        if (r < WARMUP || process == empty_process) process(&context, &input, &output, block);\n")],
     "neither the inversion nor the call after the warm-up", "DETECTED", 0),
    # Correct outputs in every timed call; only the trace can notice.
    ("M15", BACKEND, [("(void)fir_q15_process(&c->filter.q15, in, out, count);", "(void)fir_q15_process_dual(&c->filter.q15, in, out, count);")],
     "c_q15 calls the other portable kernel with the same results; the linker drops the declared one", "REFUSED", None),
    ("M16", BACKEND, [('{"c_q15", false', '{"other", false'), ('{"dual_q15", false', '{"c_q15", false'), ('{"other", false', '{"dual_q15", false')],
     "names of two kernels with the same results exchanged", "DETECTED", 0),
    ("M17", TARGET, [(STATIC, SAVED), (CALL, "        if (r == WARMUP + REPETITIONS / 2 && process != empty_process) {\n"
                                       "            memcpy(&output, previous, bytes);\n        } else {\n    " + CALL +
                                       "        }\n"),
                     (HASHED, "        memcpy(previous, &output, bytes);\n" + HASHED)],
     "one measured call replaced by the saved block", "DETECTED", 0),
    ("M18", TARGET, [(HASHED, "        if (r == WARMUP + REPETITIONS / 2) {\n            static fir_context saved;\n"
                              "            memcpy(&saved, &context, sizeof(saved));\n    " + CALL +
                              "            memcpy(&context, &saved, sizeof(saved));\n        }\n" + HASHED)],
     "an extra call outside the timed interval", "DETECTED", 0),
    ("M19", TARGET, [(CALL, ""), (START, CALL + START)],
     "the call lies before the timed interval", "DETECTED", 0),
    ("M20", TARGET, [(CALL, ""), (END, END + CALL)],
     "the call lies after the timed interval", "DETECTED", 0),
    ("M21", TARGET, [(END, "        (void)cycle_counter_read();\n" + END)],
     "an additional counter read inside the interval", "DETECTED", 0),
    ("M22", TARGET, [(END, "        const uint32_t end = start + 100u;\n")],
     "the second counter read is missing and the time is invented", "DETECTED", 0),
    ("M23", TARGET, [("cycles[r - WARMUP] =", "cycles[WARMUP + REPETITIONS - 1 - r] =")],
     "times stored in the reverse order", "DETECTED", 0),
    ("M24", TARGET, [(CALL, "        void (*const chosen)(fir_context *, const void *, void *, size_t) =\n"
                            "            r != WARMUP + 100 ? process : process == backends[2].process ? backends[3].process :\n"
                            "            process == backends[3].process ? backends[2].process : process;\n"
                            "        chosen(&context, &input, &output, block);\n")],
     "one call exchanged between two series with the same results", "DETECTED", 0),
    ("M25", TARGET, [("    if (flash) context.filter.f32.coefficients = exp001_taps;\n", "    (void)flash;\n")],
     "the Flash taps of Experiment 001 are read from RAM", "DETECTED", 0),
    ("M26", FIR, [(HISTORY, STORE + HISTORY), (INPUT, INPUT + CACHED.replace("CONDITION", "true"))],
     "the kernel is entered, but copies its last block when nothing changed", "DETECTED", 0),
    # Correct work, but nothing passes the entry of the declared kernel.
    ("M28", BACKEND, [("#include <string.h>\n", "#include <string.h>\n#define fir_q15_init copy_init\n#define fir_q15_process copy_process\n"
                       "#include \"fir_q15.c\"\n#undef fir_q15_init\n#undef fir_q15_process\n"),
                      ("(void)fir_q15_process(&c->filter.q15, in, out, count);",
                       "bool (*volatile const declared)(fir_q15 *, const int16_t *, int16_t *, size_t) = fir_q15_process;\n"
                       "    (void)declared;\n    (void)copy_process(&c->filter.q15, in, out, count);")],
     "a private copy of the right kernel, as after inlining; refused because it cannot be identified", "DETECTED", 0),
    # Firmware that can tell an observed call from an unobserved one. A replay on a second
    # machine, whose counter started at zero, showed the convolution of M29.
    ("M29", FIR, [(TARGET, STATIC, STATIC + "volatile unsigned bench_start, shortcuts;\n"), (TARGET, START, START + "        bench_start = start;\n"),
                  ("#include <string.h>\n", "#include <string.h>\nextern volatile unsigned bench_start, shortcuts;\n"),
                  (HISTORY, STORE + HISTORY), (INPUT, INPUT + CACHED.replace("CONDITION", "bench_start != 0 && ++shortcuts"))],
     "the same shortcut in every call whose cycle counter does not start at zero", "DETECTED", 0),
    ("M30", FIR, [(HISTORY, STORE + HISTORY),
                  (INPUT, INPUT + CACHED.replace("CONDITION", "*(volatile const uint32_t *)0xE000E018u != 0u"))],
     "the same shortcut, but only while SysTick counts, which the emulator does not model", "REFUSED", None),
    # Four of 1000 calls are observed by instruction, chosen by the hash of the image. They
    # include this one in about one of 100 images. A board shows it as an impossible minimum.
    ("M27", FIR, [(HISTORY, STORE + HISTORY), (INPUT, INPUT + CACHED.replace("CONDITION", "++repeats == 500"))],
     "the same shortcut in one call of each series", "BY CHANCE", 0),
)


def run(command, log):
    done = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=600)
    log.append(done.stdout.decode(errors="replace"))
    return done.returncode


def follows(trace, timing, digest, series):
    try:
        analyze.check_trace(trace, timing, timing["cycles"], digest, series)
    except analyze.EvidenceError:
        return False
    return True


def attempt(work, name, path, changes, options):
    """Build one copy and return (status, reason, series with a wrong hash, series with a wrong trace)."""
    copy, log = work / name, []
    for item in NEEDED:
        source, target = ROOT / item, copy / item
        target.parent.mkdir(parents=True, exist_ok=True)
        if source.is_dir():
            shutil.copytree(source, target, ignore=shutil.ignore_patterns("__pycache__"))
        else:
            shutil.copyfile(source, target)
    for *other, original, mutated in changes:
        file = copy / (other[0] if other else path)
        text = file.read_text(encoding="utf-8")
        if text.count(original) != 1:
            raise SystemExit(f"{name}: expected one occurrence of {original!r} in {file.name}")
        file.write_text(text.replace(original, mutated), encoding="utf-8", newline="\n")
    build = copy / "build"
    if run(["cmake", "-S", str(copy / EXPERIMENT), "-B", str(build), "-G", "Ninja", "-DEXP005_TARGET=ON",
            "-DEXP005_EMULATION=ON", *options], log) or run(["cmake", "--build", str(build)], log):
        return "INVALID", log[-1][-600:], 0, 0
    # The unmodified emulator and analyzer of the repository judge the image.
    raw = build / "raw.ndjson"
    run([sys.executable, str(ROOT / EXPERIMENT / "scripts/emulate_m7.py"), str(build / "exp005_fir.elf"), str(raw)], log)
    if not raw.exists():
        raise SystemExit(f"{name}: the emulator did not start\n{log[-1][-600:]}")
    result = analyze.record(build / "checks", lambda: analyze.Attempt(raw.read_bytes()))
    if result["status"] == "INCOMPLETE":
        return "INCOMPLETE", log[-1].strip()[-600:], None, None
    records = [json.loads(line) for line in raw.read_bytes().splitlines()]
    timings = [r for r in records if r["type"] == "timing"]
    traces = [r for r in records if r["type"] == "trace"][:ALL]
    if len(timings) != ALL or len(traces) != ALL:
        raise SystemExit(f"{name}: {len(timings)} timed series with {len(traces)} traces, expected {ALL}\n{log[-1][-600:]}")
    wrong = sum(t["output_fnv1a"] != analyze.timed_hash(t["data"], t["implementation"], t["block"])[0] for t in timings)
    unproven = sum(not follows(trace, timing, records[0]["elf_sha256"], n) for n, (trace, timing) in enumerate(zip(traces, timings)))
    return result["status"], result.get("reason"), wrong, unproven


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--output", type=Path, help="write the results as JSON")
    parser.add_argument("--only", nargs="+", help="run these mutants")
    parser.add_argument("--jobs", type=int, default=os.cpu_count() or 1)
    parser.add_argument("--cmake-option", action="append", default=[], help="passed to every configuration")
    args = parser.parse_args()
    chosen = [m for m in MUTANTS if not args.only or m[0] in args.only]
    report, unexpected = [], []
    with tempfile.TemporaryDirectory(prefix="exp005-firmware-") as temporary, ThreadPoolExecutor(args.jobs) as pool:
        control = pool.submit(attempt, Path(temporary), "control", None, [], args.cmake_option)
        runs = [pool.submit(attempt, Path(temporary), m[0], m[1], m[2], args.cmake_option) for m in chosen]
        if control.result()[0] != "PASS" or control.result()[2:] != (0, 0):
            raise SystemExit(f"unmodified firmware: {control.result()}")
        print(f"control: PASS, {ALL} timed series")
        for (name, path, changes, defect, expected, series), future in zip(chosen, runs):
            status, reason, wrong, unproven = future.result()
            verdict = "INVALID" if status == "INVALID" else "DETECTED" if status == "FAIL" else \
                "REFUSED" if status == "INCOMPLETE" else \
                expected if expected == "BY CHANCE" else "SURVIVED"
            if verdict != expected and (verdict, expected) != ("DETECTED", "BY CHANCE") or series is not None and wrong != series or series == 0 and expected == "DETECTED" and not unproven:
                unexpected.append(name)
            report.append({"id": name, "file": path, "changes": [list(c) for c in changes], "defect": defect,
                           "verdict": verdict, "analyzer_status": status, "reason": reason,
                           "timed_series_with_wrong_hash": wrong, "timed_series_with_wrong_trace": unproven})
            print(f"{name}: {verdict}, hash {wrong}/{ALL}, trace {unproven}/{ALL} ({defect}){'' if reason is None else ' - ' + reason[:140]}")
    detected = sum(r["verdict"] in ("DETECTED", "REFUSED") for r in report)
    print(f"{detected}/{len(report)} detected or refused, {sum(r['verdict'] == 'INVALID' for r in report)} invalid")
    if args.output:
        args.output.write_text(json.dumps({"timed_series": ALL, "with_a_filter": FILTERS, "detected_or_refused": detected,
                                           "mutants": report}, indent=1) + "\n", encoding="utf-8", newline="\n")
    if unexpected:
        raise SystemExit(f"not as expected: {', '.join(unexpected)}")


if __name__ == "__main__":
    main()
