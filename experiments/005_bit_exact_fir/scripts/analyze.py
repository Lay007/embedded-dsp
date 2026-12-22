"""Recheck kernel evidence from a host program, emulator or board on the PC."""

import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import statistics
import struct
import subprocess
import time

import vectors

BLOCKS = (1, 2, 3, 5, 7, 16, 31, 32, 64, 128, 256)
TIMED_BLOCKS = (16, 32, 64, 128, 256)
PROFILE = {"c_q15": "half_away", "dual_q15": "half_away", "cmsis_q15": "floor"}
FLOATS = ("c_f32", "cmsis_f32")
CONTROL = "half_up_control"


def experiment_001():
    """Reuse the frame parser and register checks validated in Experiment 001."""
    path = vectors.ROOT / "experiments/001_fir/scripts/analyze.py"
    spec = importlib.util.spec_from_file_location("exp001_analyze", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def fnv1a(data):
    value = 2166136261
    for byte in data:
        value = (value ^ byte) * 16777619 & 0xFFFFFFFF
    return f"{value:08x}"


def q15_hash(values):
    return fnv1a(struct.pack(f"<{len(values)}h", *values))


def float_errors(case, words):
    """Return the largest error and the largest fraction of the forward bound."""
    taps, x, acc = case["taps"], case["x"], case["acc"]
    if len(words) != 8 * len(acc):
        raise ValueError("incomplete float output")
    mu = len(taps) * 2.0**-24
    peak = used = 0.0
    for n, reference in enumerate(acc):
        value = struct.unpack(">f", bytes.fromhex(words[8 * n:8 * n + 8]))[0]
        magnitude = sum(abs(h * x[n - k]) for k, h in enumerate(taps) if k <= n)
        bound = mu / (1 - mu) * magnitude / 2**30
        error = abs(value - reference / 2**30)
        if not error <= bound:
            raise ValueError(f"sample {n}: float error {error:.3g} exceeds bound {bound:.3g}")
        peak, used = max(peak, error), max(used, error / bound if bound else 0.0)
    return peak, used


def check_timing(record, core_hz):
    cycles = record["cycles"]
    if record["warmup"] != 8 or record["taps"] != 31 or len(cycles) != 1000 or \
            any(type(c) is not int or not 0 < c < 2**32 for c in cycles):
        raise ValueError("invalid timing record")
    ordered = sorted(cycles)
    stats = {"min": ordered[0], "median": statistics.median(ordered),
             "p95": ordered[949], "p99": ordered[989], "max": ordered[-1]}
    return {"implementation": record["implementation"], "block": record["block"],
            "cycles": stats, "cycles_per_sample": stats["median"] / record["block"],
            "nominal_block_us": stats["median"] * 1e6 / core_hz}


def analyze(raw):
    exp001 = experiment_001()
    manifest, cases = vectors.load()
    records = exp001.frames(raw)
    begin = records[0]
    if (begin.get("experiment"), begin.get("protocol")) != (5, 1):
        raise ValueError("unsupported experiment or protocol")
    if begin["fixture_sha256"] != vectors.digest(vectors.SNAPSHOT / "manifest.json"):
        raise ValueError("fixture checksum mismatch")
    platform, control = begin["platform"], begin["mode"] == "negative_control"
    target = platform == "NUCLEO-F767ZI"
    if platform not in ("host", "unicorn-cortex-m7", "NUCLEO-F767ZI"):
        raise ValueError("unexpected platform")
    if target:
        # Experiment 001 requires caches off. Record them here instead.
        exp001.clock_check({**begin, "scb_ccr": begin["scb_ccr"] & ~0x30000})
    implementations = (CONTROL,) if control else (*PROFILE, *FLOATS)
    expected = {(i, c, b) for i in implementations for c in cases for b in BLOCKS}
    differs = {e["name"]: e["differs_from_half_away"]["half_up"] for e in manifest["cases"]}
    checks, words, timings, mismatches, probes = {}, {}, {}, [], {}
    for record in records[1:-1]:
        kind = record["type"]
        if kind == "check":
            key = record["implementation"], record["case"], record["block"]
            if key not in expected or key in checks:
                raise ValueError(f"unexpected or duplicate check {key}")
            if not record["init"] or not record["guards"] or len(set(record["fnv1a"])) != 1:
                raise ValueError(f"init, guard or reset failure {key}")
            checks[key] = record
            if "output_hex" in record:
                words[key[:2]] = record["output_hex"]
        elif kind == "timing" and target:
            key = record["implementation"], record["block"]
            if key in timings:
                raise ValueError(f"duplicate timing {key}")
            timings[key] = check_timing(record, begin["core_hz"])
        elif kind == "mismatch":
            mismatches.append(record)
        elif kind in ("cmsis_odd_taps", "cmsis_smlald") and kind not in probes and not control:
            probes[kind] = record
        else:
            raise ValueError(f"unexpected record {kind}")
    if set(checks) != expected:
        raise ValueError(f"missing {len(expected - set(checks))} checks")
    for (implementation, name, block), record in checks.items():
        if implementation in FLOATS:
            wanted_hash = fnv1a(b"".join(bytes.fromhex(words[implementation, name][i:i + 8])[::-1]
                                         for i in range(0, len(words[implementation, name]), 8)))
            wanted = 0
        else:
            profile = "half_up" if control else PROFILE[implementation]
            wanted_hash = q15_hash(cases[name][profile])
            wanted = 2 * differs[name] if control else 0
        # Compare hashes computed on the PC, so a broken on-device comparison
        # cannot report success.
        if record["fnv1a"][0] != wanted_hash:
            raise ValueError(f"{implementation}/{name}/block={block}: output differs from the reference")
        if record["mismatches"] != wanted:
            raise ValueError(f"{implementation}/{name}/block={block}: "
                             f"{record['mismatches']} mismatches, expected {wanted}")
    if records[-1].get("pass") is not True or (mismatches and not control):
        raise ValueError("program reported failure")
    outputs = sum(len(c["x"]) for c in cases.values())
    result = {"status": "PASS", "mode": begin["mode"],
              "evidence_level": "TARGET" if target else "HOST", "configuration": begin,
              "raw_sha256": hashlib.sha256(raw).hexdigest(),
              "cases": len(cases), "outputs_per_stream": outputs, "blocks": BLOCKS, "passes": 2,
              "streams": 2 * len(checks), "implementations": {}}
    if control:
        result["implementations"][CONTROL] = {"mismatches_per_stream": sum(differs.values()),
                                              "first_mismatch_example": mismatches[0]}
        return result
    for name, profile in PROFILE.items():
        result["implementations"][name] = {"profile": profile, "mismatches": 0}
    for name in FLOATS:
        errors = [float_errors(cases[c], words[name, c]) for c in cases]
        result["implementations"][name] = {"profile": "float32", "max_abs_error": max(e[0] for e in errors),
                                           "max_fraction_of_bound": max(e[1] for e in errors)}
    odd = probes["cmsis_odd_taps"]
    # Arm DSP builds must reject the odd length; the generic build accepts it
    # and must then lose exactly h[0].
    if odd["status"] != (0 if platform == "host" else -1) or \
            (odd["status"] == 0 and odd["equal_without_h0"] != odd["samples"]):
        raise ValueError("CMSIS odd-length behavior changed")
    result["cmsis_odd_taps"] = odd
    if "cmsis_smlald" in probes:
        value = probes["cmsis_smlald"]["high"] << 32 | probes["cmsis_smlald"]["low"]
        if platform != "host" and value != 2**31:
            raise ValueError("SMLALD instruction result is wrong")
        result["cmsis_smlald_of_two_max_products"] = {"value": value, "exact": value == 2**31}
    if target:
        wanted = {(i, b) for i in ("empty", *PROFILE, *FLOATS) for b in TIMED_BLOCKS}
        if set(timings) != wanted:
            raise ValueError("incomplete timing set")
        result["caches"] = {"instruction": bool(begin["scb_ccr"] & 1 << 17),
                            "data": bool(begin["scb_ccr"] & 1 << 16)}
        result["timings"] = list(timings.values())
    return result


def capture(port, seconds):
    """Read until the first complete frame or the deadline."""
    import serial
    raw, deadline = bytearray(), time.monotonic() + seconds
    with serial.Serial(port, 115200, timeout=0.5) as stream:
        while time.monotonic() < deadline:
            raw += stream.read(stream.in_waiting or 1)
            begin = raw.find(b'{"type":"begin"')
            end = raw.find(b'{"type":"end"', begin) if begin >= 0 else -1
            if end >= 0 and raw.find(b"\n", end) >= 0:
                break
    return bytes(raw)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--run", type=Path, help="host executable")
    source.add_argument("--input", type=Path, help="saved NDJSON")
    source.add_argument("--port", help="ST-LINK VCP; the board must already run this firmware")
    parser.add_argument("--negative-control", action="store_true")
    parser.add_argument("--seconds", type=float, default=300)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.run:
        command = [str(args.run)] + ["--negative-control"] * args.negative_control
        raw = subprocess.run(command, stdout=subprocess.PIPE, timeout=300).stdout.replace(b"\r\n", b"\n")
    else:
        raw = args.input.read_bytes() if args.input else capture(args.port, args.seconds)
    # Keep the raw record even when validation fails.
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "raw.ndjson").write_bytes(raw)
    result = analyze(raw)
    if (result["mode"] == "negative_control") != args.negative_control and args.run:
        raise ValueError("wrong mode")
    (args.output / "summary.json").write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"{result['evidence_level']} {result['mode']} PASS: {result['streams']} streams, "
          f"{result['outputs_per_stream']} outputs each, {result['configuration']['compiler']}")


if __name__ == "__main__":
    main()
