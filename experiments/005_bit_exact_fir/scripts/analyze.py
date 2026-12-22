"""Recheck kernel evidence from a host program, emulator or board on the PC.

The output directory always describes the latest attempt: raw.ndjson, stderr.txt
and summary.json with status PASS, FAIL or INCOMPLETE. Exit codes: 0, 1 and 3.
"""

import argparse
import functools
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import statistics
import struct
import subprocess
import time
from typing import NamedTuple

import vectors

BLOCKS = (1, 2, 3, 5, 7, 16, 31, 32, 64, 128, 256)
TIMED_BLOCKS = (16, 32, 64, 128, 256)
PROFILE = {"c_q15": "half_away", "dual_q15": "half_away", "cmsis_q15": "floor"}
FLOATS = ("c_f32", "cmsis_f32")
CONTROL = "half_up_control"
PROTOCOL = 3  # 2 used a linear checksum that ignored skipped timed calls
PASSES = 2
WARMUP, REPETITIONS = 8, 1000
SAMPLE_RATE = 48_000
# What each program can really produce. A record that claims anything else is
# refused before its contents are examined.
HOST, EMULATOR, BOARD = "host", "unicorn-cortex-m7", "NUCLEO-F767ZI"
MODES = {HOST: ("checks", "negative_control"), EMULATOR: ("checks",), BOARD: ("checks",)}
SOURCES = {HOST: ("run", "input"), EMULATOR: ("input",), BOARD: ("port", "input")}
HASH = re.compile(r"[0-9a-f]{8}")
EXIT_CODE = {"PASS": 0, "FAIL": 1, "INCOMPLETE": 3}


class EvidenceError(ValueError):
    """The record is complete but does not support a PASS."""


class IncompleteEvidence(EvidenceError):
    """The record ends before the program reported its verdict."""


def typed(record, name, kind):
    """Exact type: a truthy string or False == 0 must not satisfy a check."""
    if type(record.get(name)) is not kind:
        raise EvidenceError(f"{record.get('type')}: {name} is missing or not {kind.__name__}")
    return record[name]


def experiment_001():
    """Reuse the frame parser and register checks validated in Experiment 001."""
    path = vectors.ROOT / "experiments/001_fir/scripts/analyze.py"
    spec = importlib.util.spec_from_file_location("exp001_analyze", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def fnv1a_update(value, data):
    for byte in data:
        value = (value ^ byte) * 16777619 & 0xFFFFFFFF
    return value


def fnv1a(data):
    return f"{fnv1a_update(2166136261, data):08x}"


def q15_hash(values):
    return fnv1a(struct.pack(f"<{len(values)}h", *values))


@functools.lru_cache(maxsize=None)
def reference():
    """The manifest and cases; one process judges several frames against them."""
    return vectors.load()


@functools.lru_cache(maxsize=None)
def float_bounds(name):
    """Forward error bound of every output, see numeric_contract.md."""
    case = reference()[1][name]
    taps, x, mu = case["taps"], case["x"], len(case["taps"]) * 2.0**-24
    return [mu / (1 - mu) * sum(abs(h * x[n - k]) for k, h in enumerate(taps) if k <= n) / 2**30
            for n in range(len(case["acc"]))]


def float_errors(name, words):
    """Return the largest error and the largest fraction of the forward bound."""
    acc = reference()[1][name]["acc"]
    if len(words) != 8 * len(acc):
        raise EvidenceError("incomplete float output")
    peak = used = 0.0
    for n, (exact, bound) in enumerate(zip(acc, float_bounds(name))):
        value = struct.unpack(">f", bytes.fromhex(words[8 * n:8 * n + 8]))[0]
        error = abs(value - exact / 2**30)
        if not error <= bound:
            raise EvidenceError(f"sample {n}: float error {error:.3g} exceeds bound {bound:.3g}")
        peak, used = max(peak, error), max(used, error / bound if bound else 0.0)
    return peak, used


def pass_hashes(record):
    """Return the hash shared by all passes, one entry per pass."""
    hashes = typed(record, "fnv1a", list)
    if len(hashes) != PASSES or any(type(h) is not str or not HASH.fullmatch(h) for h in hashes):
        raise EvidenceError(f"expected {PASSES} hashes of 8 hex digits, got {hashes!r}")
    if len(set(hashes)) != 1:
        raise EvidenceError("passes differ: init did not clear the previous stream")
    return hashes[0]


def binary32(value):
    return struct.unpack("<f", struct.pack("<f", value))[0]


def convolve_f32(taps, x, oldest_first):
    """Binary32 FIR with the summation order of the kernel and no contraction."""
    result, order = [], range(len(taps))
    for n in range(len(x)):
        total = 0.0
        for k in reversed(order) if oldest_first else order:
            # Products and sums of two binary32 values survive the double step.
            total = binary32(total + binary32(taps[k] * (x[n - k] if n >= k else 0.0)))
        result.append(total)
    return result


@functools.lru_cache(maxsize=None)
def timed_blocks(data, implementation, block):
    """Distinct output blocks of a timed series as bytes, and saturated outputs in each.

    The firmware repeats one input block without resetting the state. The last
    entry is the settled output, which every later call repeats.
    """
    case = reference()[1]["random_lowpass"]
    taps, x = case["taps"], case["x"][:block]
    blocks = (len(taps) - 1 + block - 1) // block + 1
    clipped = [False] * block * blocks
    if implementation in PROFILE:
        profile, acc = PROFILE[implementation], vectors.convolve(taps, x * blocks)
        outputs = [vectors.ROUND[profile](a) for a in acc]
        clipped = [vectors.UNCLIPPED[profile](a) != y for a, y in zip(acc, outputs)]
        packed = struct.pack(f"<{len(outputs)}h", *outputs)
    else:
        if data != "q15_taps":
            source = json.loads((vectors.ROOT / "tests/vectors/001_fir/vectors.json").read_bytes())
            noise = next(c for c in source["cases"] if c["name"] == "noise")
            taps, x = noise["coefficients"], noise["input"][:block]
        else:
            taps, x = [h / 32768 for h in taps], [v / 32768 for v in x]
        outputs = convolve_f32(taps, x * blocks, implementation == "cmsis_f32")
        packed = struct.pack(f"<{len(outputs)}f", *outputs)
    size = len(packed) // blocks
    return ([packed[i:i + size] for i in range(0, len(packed), size)],
            [sum(clipped[i:i + block]) for i in range(0, len(outputs), block)])


@functools.lru_cache(maxsize=None)
def timed_hash(data, implementation, block):
    """Hash of a correct timed series and the number of saturated outputs in it.

    It covers the call number and all output bytes of every call. The firmware
    complements the output buffer before each call, so a call that stores
    nothing leaves a value that differs from the expected one in every sample.
    """
    if implementation == "empty":
        # Only the complement acts on a zeroed buffer.
        outputs, counts = [b"\xff" * 4 * block, bytes(4 * block)], [0, 0]
    else:
        outputs, counts = timed_blocks(data, implementation, block)
    value, saturated = 2166136261, 0
    for r in range(WARMUP + REPETITIONS):
        i = r % 2 if implementation == "empty" else min(r, len(outputs) - 1)
        value = fnv1a_update(fnv1a_update(value, r.to_bytes(4, "little")), outputs[i])
        saturated += counts[i] if r >= WARMUP else 0
    return f"{value:08x}", saturated


def check_timing(record):
    """Validate one timed series; the PC recomputes the hash of its outputs."""
    implementation, block, data = (typed(record, n, k) for n, k in
                                   (("implementation", str), ("block", int), ("data", str)))
    cycles, actual = typed(record, "cycles", list), typed(record, "output_fnv1a", str)
    if (typed(record, "warmup", int), typed(record, "taps", int), len(cycles)) != (WARMUP, 31, REPETITIONS) or \
            any(type(c) is not int or not 0 < c < 2**32 for c in cycles):
        raise EvidenceError("invalid timing record")
    result = {"data": data, "implementation": implementation, "block": block}
    if (data, implementation, block) not in timing_keys():
        raise EvidenceError(f"unexpected timing {data}/{implementation}/block={block}")
    wanted, result["saturated_outputs"] = timed_hash(data, implementation, block)
    if actual != wanted:
        raise EvidenceError(f"{data}/{implementation}/block={block}: timed outputs differ from the reference")
    return result, cycles


def timing_statistics(cycles, block, core_hz):
    ordered = sorted(cycles)
    stats = {"min": ordered[0], "median": statistics.median(ordered),
             "p95": ordered[949], "p99": ordered[989], "max_observed": ordered[-1]}
    budget = core_hz / SAMPLE_RATE * block
    return {"cycles": stats, "cycles_per_sample": stats["median"] / block,
            # Experiment 001 kept 101 calls; compare like with like.
            "median_of_first_101": statistics.median(cycles[:101]),
            "nominal_block_us": stats["median"] * 1e6 / core_hz,
            "budget_cycles_at_48_khz": budget,
            # An observation, not a worst-case execution time.
            "observed_deadline_margin": 1 - stats["max_observed"] / budget}


def timing_keys():
    """Q15-derived taps for all kernels, Experiment 001 float data for the float kernels.

    In "exp001" the C kernel reads its taps from Flash, as Experiment 001 did.
    "exp001_ram" repeats it with taps in RAM, where all other series keep them.
    """
    return {("q15_taps", i, b) for i in ("empty", *PROFILE, *FLOATS) for b in TIMED_BLOCKS} | \
           {("exp001", i, b) for i in ("empty", *FLOATS) for b in (16, 64, 128)} | \
           {("exp001_ram", "c_f32", b) for b in (16, 64, 128)}


def unique(pairs):
    """Refuse {"pass": false, "pass": true}; json.loads would keep the last value."""
    if len({name for name, _ in pairs}) != len(pairs):
        raise ValueError("repeated field")
    return dict(pairs)


def parse(line):
    """One NDJSON record with a type, or ValueError."""
    record = json.loads(line, object_pairs_hook=unique)
    if type(record) is not dict or type(record.get("type")) is not str:
        raise ValueError("not a record with a type")
    return record


def split_frames(raw):
    """Return (records before the first begin, complete frames, unfinished frame).

    Only the first line may be damaged, because a capture can start inside it.
    A last line without a line feed is an unfinished transfer and is dropped.
    """
    lead, frames, active = [], [], None
    lines = raw.split(b"\n")[:-1]
    for number, line in enumerate(lines):
        try:
            record = parse(line)
        except (ValueError, RecursionError) as error:
            if number == 0:
                continue
            ends = any(b'"end"' in later for later in lines[number + 1:])
            raise (EvidenceError if frames or ends else IncompleteEvidence)(
                f"line {number + 1} is damaged: {error}") from None
        if record["type"] == "begin":
            if active is not None:
                raise EvidenceError("restart inside a frame")
            active = [record]
        elif active is not None:
            active.append(record)
            if record["type"] == "end":
                frames.append(active)
                active = None
        elif frames or any(r["type"] == "end" for r in lead):
            raise EvidenceError(f"{record['type']} record outside a frame")
        else:
            lead.append(record)
    return lead, frames, active


def check_begin(begin):
    """Accept only a configuration that one of the programs can report."""
    if (begin.get("experiment"), begin.get("protocol")) != (5, PROTOCOL):
        raise EvidenceError("unsupported experiment or protocol")
    platform, mode = typed(begin, "platform", str), typed(begin, "mode", str)
    if platform not in MODES:
        raise EvidenceError("unexpected platform")
    if mode not in MODES[platform]:
        raise EvidenceError(f"{platform} has no mode {mode}")
    if typed(begin, "fixture_sha256", str) != vectors.digest(vectors.SNAPSHOT / "manifest.json"):
        raise EvidenceError("fixture checksum mismatch")
    typed(begin, "compiler", str)
    if platform == HOST:
        typed(begin, "sanitizers", bool)
    elif "sanitizers" in begin:
        raise EvidenceError(f"{platform} has no sanitizers")
    if platform == BOARD:
        typed(begin, "sequence", int)
        # Experiment 001 requires caches off. Record them here instead.
        experiment_001().clock_check({**begin, "scb_ccr": begin["scb_ccr"] & ~0x30000})


def read_frames(raw):
    """Return all complete frames of one uninterrupted run."""
    lead, frames, tail = split_frames(raw)
    if any(r["type"] == "end" and r.get("pass") is not True for r in lead):
        raise EvidenceError("the capture starts inside a frame that reported failure")
    if not frames:
        raise IncompleteEvidence("no complete frame")
    for frame in frames:
        check_begin(frame[0])
    first = frames[0][0]
    if first["platform"] != BOARD:
        # A board repeats its frame; a program prints exactly one and nothing else.
        if len(raw.split(b"\n")) != len(frames[0]) + 1 or not raw.endswith(b"\n"):
            raise EvidenceError("data outside the frame")
        return frames
    if any(r["type"] == "mismatch" for r in [*lead, *(tail or [])]):
        raise EvidenceError("an incomplete frame of the capture holds a mismatch")
    for number, begin in enumerate([*(f[0] for f in frames), *(tail or [])[:1]]):
        if begin != {**first, "sequence": first["sequence"] + number}:
            raise EvidenceError("the frames do not come from one uninterrupted run")
    return frames


def analyze(raw, mode="checks", source="input"):
    """Return the PASS summary or raise EvidenceError.

    Every complete frame has to pass. The summary describes the first one.
    """
    try:
        frames = read_frames(raw)
        begin = frames[0][0]
        if source not in SOURCES[begin["platform"]]:
            raise EvidenceError(f"a record from {begin['platform']} cannot come from --{source}")
        if begin["mode"] != mode:
            raise EvidenceError(f"mode is {begin['mode']}, expected {mode}")
        results = [examine(records) for records in frames]
        return {**results[0], "source": source, "raw_sha256": hashlib.sha256(raw).hexdigest(),
                "complete_frames": len(frames)}
    except (KeyError, TypeError, AttributeError, IndexError, struct.error) as error:
        raise EvidenceError(f"malformed record: {error!r}") from error
    except EvidenceError:
        raise
    except ValueError as error:
        raise EvidenceError(str(error)) from error


def examine(records):
    begin = records[0]
    manifest, cases = reference()
    platform, control = begin["platform"], begin["mode"] == "negative_control"
    target = platform == BOARD
    implementations = (CONTROL,) if control else (*PROFILE, *FLOATS)
    expected = {(i, c, b) for i in implementations for c in cases for b in BLOCKS}
    differs = {e["name"]: e["differs_from_half_away"]["half_up"] for e in manifest["cases"]}
    checks, words, timings, mismatches, probes = {}, {}, {}, [], {}
    for record in records[1:-1]:
        kind = record["type"]
        if kind == "check":
            key = record["implementation"], record["case"], record["block"]
            if key not in expected or key in checks:
                raise EvidenceError(f"unexpected or duplicate check {key}")
            if typed(record, "init", bool) is False or typed(record, "guards", bool) is False:
                raise EvidenceError(f"init or guard failure {key}")
            checks[key] = pass_hashes(record), typed(record, "mismatches", int)
            if ("output_hex" in record) != (key[0] in FLOATS and key[2] == 64):
                raise EvidenceError(f"float output missing or unexpected {key}")
            if "output_hex" in record:
                words[key[:2]] = typed(record, "output_hex", str)
        elif kind == "timing" and platform != HOST and not control:
            timing, cycles = check_timing(record)
            key = timing["data"], timing["implementation"], timing["block"]
            if key in timings:
                raise EvidenceError(f"duplicate timing {key}")
            timings[key] = timing, cycles
        elif kind == "mismatch":
            mismatches.append(record)
        elif kind in ("cmsis_odd_taps", "cmsis_smlald") and kind not in probes and not control:
            probes[kind] = record
        else:
            raise EvidenceError(f"unexpected record {kind}")
    if set(checks) != expected:
        raise EvidenceError(f"missing {len(expected - set(checks))} checks")
    for (implementation, name, block), (actual_hash, count) in checks.items():
        if implementation in FLOATS:
            text = words[implementation, name]
            if not re.fullmatch(r"([0-9a-f]{8})*", text):
                raise EvidenceError("malformed float output")
            wanted_hash = fnv1a(b"".join(bytes.fromhex(text[i:i + 8])[::-1] for i in range(0, len(text), 8)))
            wanted = 0
        else:
            profile = "half_up" if control else PROFILE[implementation]
            wanted_hash = q15_hash(cases[name][profile])
            wanted = PASSES * differs[name] if control else 0
        # Compare hashes computed on the PC, so a broken on-device comparison
        # cannot report success.
        if actual_hash != wanted_hash:
            raise EvidenceError(f"{implementation}/{name}/block={block}: output differs from the reference")
        if count != wanted:
            raise EvidenceError(f"{implementation}/{name}/block={block}: {count} mismatches, expected {wanted}")
    # The program explains the first mismatch of every pass.
    explained = PASSES * len(BLOCKS) * sum(d > 0 for d in differs.values()) if control else 0
    if len(mismatches) != explained:
        raise EvidenceError(f"{len(mismatches)} mismatch explanations, expected {explained}")
    if records[-1].get("pass") is not True:
        raise EvidenceError("program reported failure")
    outputs = sum(len(c["x"]) for c in cases.values())
    result = {"status": "PASS", "mode": begin["mode"],
              "evidence_level": "TARGET" if target else "HOST", "configuration": begin,
              "cases": len(cases), "outputs_per_stream": outputs, "blocks": list(BLOCKS), "passes": PASSES,
              "streams": PASSES * len(checks), "implementations": {}}
    if control:
        result["implementations"][CONTROL] = {"mismatches_per_stream": sum(differs.values()),
                                              "first_mismatch_example": mismatches[0]}
        return result
    for name, profile in PROFILE.items():
        result["implementations"][name] = {"profile": profile, "mismatches": 0}
    for name in FLOATS:
        errors = [float_errors(c, words[name, c]) for c in cases]
        result["implementations"][name] = {"profile": "float32", "max_abs_error": max(e[0] for e in errors),
                                           "max_fraction_of_bound": max(e[1] for e in errors)}
    result.update(check_probes(probes, begin, cases["random_lowpass"]))
    if platform != HOST:
        if set(timings) != timing_keys():
            raise EvidenceError("incomplete timing set")
        # The timed outputs are checked on the emulator too; its cycles mean nothing.
        result["benchmark"] = {"series": len(timings), "calls_per_series": WARMUP + REPETITIONS,
                               "outputs_recomputed": True}
    if target:
        for (data, implementation, block), (_, cycles) in timings.items():
            # At most one multiply instruction completes per cycle, and SMLALD
            # holds two products. A call below that bound did not run the filter,
            # even if its output is right.
            if implementation != "empty" and 2 * min(cycles) < len(cases["random_lowpass"]["taps"]) * block:
                raise EvidenceError(f"{data}/{implementation}/block={block}: a call is too short for the arithmetic")
        result["caches"] = {"instruction": bool(begin["scb_ccr"] & 1 << 17),
                            "data": bool(begin["scb_ccr"] & 1 << 16)}
        result["timings"] = [{**t, **timing_statistics(c, t["block"], begin["core_hz"])} for t, c in timings.values()]
    return result


def check_probes(probes, begin, case):
    """Both CMSIS probes are mandatory, except SMLALD in a sanitizer build."""
    platform = begin["platform"]
    # The C fallback has undefined behavior for this input, so UBSan would stop it.
    sanitized = platform == HOST and begin["sanitizers"]
    wanted = {"cmsis_odd_taps"} | (set() if sanitized else {"cmsis_smlald"})
    if set(probes) != wanted:
        raise EvidenceError(f"CMSIS probes {sorted(probes)}, expected {sorted(wanted)}")
    odd, taps, samples = probes["cmsis_odd_taps"], case["taps"], len(case["x"])
    if platform == HOST:
        # The generic build accepts the odd length and must lose exactly h[0].
        # The number of outputs this changes follows from the vectors.
        changed = sum((a - taps[0] * x) >> 15 != a >> 15 for a, x in zip(case["acc"], case["x"]))
        expected = {"taps": len(taps), "status": 0, "samples": samples, "mismatches": changed,
                    "equal_without_h0": samples}
    else:
        # Arm DSP builds must reject it, so no output is compared.
        expected = {"taps": len(taps), "status": -1, "samples": samples, "mismatches": 0, "equal_without_h0": 0}
    for name, value in expected.items():
        if typed(odd, name, int) != value:
            raise EvidenceError(f"CMSIS odd-length probe: {name} is {odd[name]}, expected {value}")
    result = {"cmsis_odd_taps": odd}
    if not sanitized:
        high, low = (typed(probes["cmsis_smlald"], n, int) for n in ("high", "low"))
        # The fallback may only show its known wrap; the instruction must be exact.
        if (high, low) != (0, 2**31) and (platform != HOST or (high, low) != (2**32 - 1, 2**31)):
            raise EvidenceError(f"SMLALD result {high:#x}, {low:#x} is wrong")
        value = high << 32 | low
        result["cmsis_smlald_of_two_max_products"] = {"value": value, "exact": value == 2**31}
    return result


class Attempt(NamedTuple):
    """What one run or capture left behind. `problem` excludes a PASS."""
    raw: bytes
    stderr: bytes = b""
    exit_code: int | None = None
    problem: str | None = None
    interrupted: bool = False


def run_program(command, timeout=300):
    try:
        done = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
    except subprocess.TimeoutExpired as error:
        return Attempt((error.stdout or b"").replace(b"\r\n", b"\n"), error.stderr or b"", None,
                       f"timeout after {timeout:g} s", True)
    except OSError as error:
        return Attempt(b"", b"", None, f"not started: {error}", True)
    code, problem, abnormal = done.returncode, None, False
    if code:
        # POSIX reports a signal as a negative code, Windows an NTSTATUS value.
        abnormal = code < 0 or code >= 0x80000000
        problem = f"abnormal termination, code {code:#x}" if abnormal else f"exit code {code}"
    return Attempt(done.stdout.replace(b"\r\n", b"\n"), done.stderr, code, problem, abnormal)


def judge(attempt, mode="checks", source="input"):
    """Turn an attempt into a summary. Valid output never hides a failed process."""
    try:
        result, status, reason = analyze(attempt.raw, mode, source), "PASS", None
    except IncompleteEvidence as error:
        status, reason = "INCOMPLETE", str(error)
    except EvidenceError as error:
        status, reason = "FAIL", str(error)
    if attempt.problem:
        status = "INCOMPLETE" if attempt.interrupted or status == "INCOMPLETE" else "FAIL"
        reason = "; ".join(filter(None, (attempt.problem, reason)))
    if status != "PASS":
        result = {"status": status, "reason": reason, "raw_sha256": hashlib.sha256(attempt.raw).hexdigest(),
                  "raw_bytes": len(attempt.raw)}
    if attempt.exit_code is not None:
        result["exit_code"] = attempt.exit_code
    return result


def replace(path, data):
    """A reader sees the old file or the new one, never a partial write."""
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes(data)
    os.replace(temporary, path)


def save_summary(output, result):
    replace(output / "summary.json", (json.dumps(result, indent=1) + "\n").encode("utf-8"))


def record(output, obtain, mode="checks", source="input"):
    """Run obtain() and store its attempt. No earlier verdict survives the start."""
    output.mkdir(parents=True, exist_ok=True)
    save_summary(output, {"status": "INCOMPLETE", "reason": "attempt started, no verdict recorded",
                          "raw_sha256": None})
    attempt = obtain()
    replace(output / "raw.ndjson", attempt.raw)
    replace(output / "stderr.txt", attempt.stderr)
    result = judge(attempt, mode, source)
    save_summary(output, result)
    return result


def verify(output, mode="checks"):
    """Accept a stored PASS only if it follows from the raw record beside it."""
    summary = json.loads((output / "summary.json").read_bytes())
    raw = (output / "raw.ndjson").read_bytes()
    if summary.get("raw_sha256") != hashlib.sha256(raw).hexdigest():
        raise EvidenceError("summary.json belongs to a different raw.ndjson")
    code = summary.pop("exit_code", 0)
    if summary["status"] != "PASS" or code != 0 or \
            summary != json.loads(json.dumps(analyze(raw, mode, summary.get("source")))):
        raise EvidenceError(f"stored status {summary['status']} is not a reproducible PASS")
    return summary


def capture(port, seconds):
    """Read until the first complete frame or the deadline; keep partial data."""
    import serial
    raw, deadline, problem = bytearray(), time.monotonic() + seconds, None
    parsed, inside = 0, False
    try:
        with serial.Serial(port, 115200, timeout=0.5) as stream:
            while time.monotonic() < deadline:
                raw += stream.read(stream.in_waiting or 1)
                while (end := raw.find(b"\n", parsed)) >= 0:
                    try:
                        kind = parse(bytes(raw[parsed:end]))["type"]
                    except ValueError:
                        kind = None  # judged later, together with the whole record
                    parsed = end + 1
                    if inside and kind == "end":
                        return Attempt(bytes(raw))
                    inside = inside or kind == "begin"
    except (serial.SerialException, KeyboardInterrupt) as error:
        problem = f"capture interrupted: {error!r}"
    return Attempt(bytes(raw), problem=problem, interrupted=problem is not None)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--run", type=Path, help="host executable")
    source.add_argument("--input", type=Path, help="saved NDJSON")
    source.add_argument("--port", help="ST-LINK VCP; the board must already run this firmware")
    source.add_argument("--verify", action="store_true", help="recheck summary.json against raw.ndjson in --output")
    parser.add_argument("--negative-control", action="store_true",
                        help="expect the record of the deliberately wrong kernel; only the host program has one")
    parser.add_argument("--seconds", type=float, default=300, help="limit for --run and --port")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    mode = "negative_control" if args.negative_control else "checks"
    source = "run" if args.run else "input" if args.input else "port"
    if args.verify:
        try:
            print(f"stored {mode} {verify(args.output, mode)['status']} verified")
        except (EvidenceError, OSError) as error:
            raise SystemExit(f"FAIL: {error}") from None
        return
    if args.run:
        command = [str(args.run)] + ["--negative-control"] * args.negative_control

        def obtain():
            return run_program(command, args.seconds)
    elif args.input:
        # Read first: a wrong path must not touch the stored result.
        attempt = Attempt(args.input.read_bytes())

        def obtain():
            return attempt
    else:
        # A board run cannot be reproduced at will, so never overwrite one.
        if (args.output / "raw.ndjson").exists():
            parser.error(f"{args.output} already holds a record; choose a new directory")

        def obtain():
            return capture(args.port, args.seconds)
    result = record(args.output, obtain, mode, source)
    if result["status"] != "PASS":
        print(f"{result['status']}: {result['reason']}")
    else:
        print(f"{result['evidence_level']} {result['mode']} PASS: {result['streams']} streams, "
              f"{result['outputs_per_stream']} outputs each, {result['configuration']['compiler']}")
    raise SystemExit(EXIT_CODE[result["status"]])


if __name__ == "__main__":
    main()
