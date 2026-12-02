"""Discover, capture and validate Experiment 000 UART reports."""

import argparse
import csv
import json
import math
import sys
import time
from contextlib import ExitStack
from pathlib import Path

from clock_reports import FIELDS, TEXT_FIELDS, validate_clock_report
from serial import Serial, SerialException
from serial.tools import list_ports

SCHEMAS = {
    "DIAG": (
        "board mcu cpuid device revision sysclk_hz hclk_hz core_hz pclk1_hz "
        "pclk2_hz flash_kib fpu icache dcache dwt_available dwt_enabled "
        "dwt_running reset_flags clock_ok"
    ).split(),
    "DSP": "f32_ok f32_x8 f32_reference_x8 q15_ok q15 q15_reference".split(),
    "TIMING": "workload min median p95 p99 max cycles".split(),
    "CLOCK_CHECK": "interval_ms cycles expected_cycles elapsed_us within_2pct".split(),
    "BOOT_OK": ["hclk_hz", "tick_ms"],
}
LEGACY_SCHEMAS = set(SCHEMAS)
SCHEMAS.update(FIELDS)
WORKLOADS = ("overhead", "nop", "integer", "float32", "float64", "dot_f32", "dot_q15")
CLOCKS = {16: (16_000_000, 16_000_000), 216: (54_000_000, 108_000_000)}
REPETITIONS = 32


def parse_fields(kind, tokens):
    fields = {}
    for token in tokens:
        key, separator, value = token.partition("=")
        if not separator or not value or key in fields:
            raise ValueError(f"Invalid {kind} field {token!r}")
        if key in TEXT_FIELDS:
            fields[key] = value
        elif kind == "TIMING" and key == "cycles":
            fields[key] = [int(sample) for sample in value.split("|")]
        else:
            fields[key] = int(value, 0)
    if missing := set(SCHEMAS[kind]) - fields.keys():
        raise ValueError(f"{kind} missing {', '.join(sorted(missing))}")
    return fields


def validate_report(report, clock_mhz):
    diag, dsp, clock, boot = (report[k] for k in ("DIAG", "DSP", "CLOCK_CHECK", "BOOT_OK"))
    if (diag["board"], diag["mcu"]) != ("NUCLEO-F767ZI", "STM32F767ZIT6"):
        raise ValueError("Unexpected target identity")
    hz = clock_mhz * 1_000_000
    if any(diag[key] != hz for key in ("sysclk_hz", "hclk_hz", "core_hz")):
        raise ValueError(f"Expected {hz} Hz, received {diag['hclk_hz']} Hz HCLK")
    if (diag["pclk1_hz"], diag["pclk2_hz"]) != CLOCKS[clock_mhz] or boot["hclk_hz"] != hz:
        raise ValueError("Inconsistent peripheral or heartbeat clocks")
    for field in ("clock_ok", "fpu", "dwt_available", "dwt_enabled", "dwt_running"):
        if diag[field] != 1:
            raise ValueError(f"Unexpected diagnostic state for {field}")
    for fmt in ("f32", "q15"):
        suffix = "_x8" if fmt == "f32" else ""
        if dsp[f"{fmt}_ok"] != 1 or dsp[f"{fmt}{suffix}"] != dsp[f"{fmt}_reference{suffix}"]:
            raise ValueError(f"CMSIS-DSP reference comparison failed for {fmt}")
    expected = hz // 1000 * clock["interval_ms"]
    if (expected <= 0 or clock["expected_cycles"] != expected
            or abs(clock["cycles"] - expected) > expected // 50
            or clock["within_2pct"] != 1):
        raise ValueError("DWT and SysTick interval check failed")
    if report["TIMING"].keys() != set(WORKLOADS):
        raise ValueError("Missing or unexpected timing workloads")
    for name, row in report["TIMING"].items():
        samples = sorted(row["cycles"])
        if len(samples) != REPETITIONS or samples[0] < 0 or samples[-1] > 0xFFFFFFFF:
            raise ValueError(f"Invalid raw cycle counts for {name}")
        keys = ("min", "median", "p95", "p99", "max")
        indexes = (0, (REPETITIONS - 1) // 2, math.ceil(0.95 * REPETITIONS) - 1,
                   math.ceil(0.99 * REPETITIONS) - 1, REPETITIONS - 1)
        if any(row[key] != samples[index] for key, index in zip(keys, indexes)):
            raise ValueError(f"Inconsistent timing summary for {name}")


def reports(lines, clock_mhz):
    report = None
    previous_tick = None
    previous_health = None
    for line in lines:
        kind, *tokens = line.strip().split(",")
        if kind == "DIAG":
            if report is not None and report["DIAG"].get("protocol") == 2:
                raise ValueError("Incomplete protocol 2 report before next DIAG")
            report = {"DIAG": parse_fields(kind, tokens), "TIMING": {}}
        elif report is not None and kind in SCHEMAS:
            row = parse_fields(kind, tokens)
            if kind == "TIMING":
                name = row["workload"]
                if name in report["TIMING"]:
                    raise ValueError(f"Duplicate timing workload {name}")
                report["TIMING"][name] = row
            else:
                if kind in report:
                    raise ValueError(f"Duplicate {kind} record")
                report[kind] = row
            if kind == "BOOT_OK":
                version = report["DIAG"].get("protocol", 1)
                if version not in (1, 2):
                    raise ValueError("Unsupported UART protocol")
                required = set(SCHEMAS) if version == 2 else LEGACY_SCHEMAS
                if report.keys() != required:
                    raise ValueError("Incomplete report at BOOT_OK")
                validate_report(report, clock_mhz)
                if version == 2:
                    validate_clock_report(report, clock_mhz)
                    health = report["HEALTH"]
                    if previous_health is not None:
                        if (health["uptime_ms"] - previous_health["uptime_ms"]) % (1 << 32) > (1 << 31):
                            raise ValueError("Unexpected reset or uptime discontinuity")
                        if health["sequence"] != (previous_health["sequence"] + 1) % (1 << 32):
                            raise ValueError("UART sequence gap")
                    previous_health = health
                tick = row["tick_ms"]
                if previous_tick is not None and (tick - previous_tick) % (1 << 32) != 1000:
                    raise ValueError("Consecutive heartbeats must be 1000 SysTick ticks apart")
                previous_tick = tick
                yield report
                report = None


def serial_lines(port, deadline, log):
    pending = bytearray()
    while time.monotonic() < deadline:
        block = port.read(min(port.in_waiting or 1, 4096))
        if log:
            log.write(block)
        pending.extend(block)
        while (end := pending.find(b"\n")) >= 0:
            line = bytes(pending[:end])
            del pending[:end + 1]
            yield line.decode("ascii", errors="replace")
        if len(pending) > 4096:
            pending.clear()


def log_lines(stream):
    # A timed serial capture may end halfway through its final UART line.
    for line in stream:
        if line.endswith("\n"):
            yield line

def choose_port(explicit):
    if explicit:
        return explicit
    candidates = [p.device for p in list_ports.comports() if (p.vid, p.pid) == (0x0483, 0x374B)]
    if len(candidates) != 1:
        raise ValueError("Specify --port after checking the list of serial ports")
    return candidates[0]


def write_exports(args, data):
    if args.json:
        args.json.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    if args.csv:
        fields = ("tick_ms", "hclk_hz", "workload", "min", "median", "p95", "p99", "max")
        with args.csv.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
            writer.writeheader()
            for report in data:
                for row in report["TIMING"].values():
                    writer.writerow(report["BOOT_OK"] | row)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list", help="list ports without USB serial numbers")
    capture = commands.add_parser("capture", help="capture and validate live UART data")
    capture.add_argument("--port", help="default: the sole ST-LINK VCP with PID 374B")
    capture.add_argument("--timeout", type=float, default=20.0, help="overall timeout in seconds")
    capture.add_argument("--log", type=Path, help="save raw UART bytes")
    check = commands.add_parser("check", help="validate a previously captured UART log")
    check.add_argument("file", type=Path)
    for command in (capture, check):
        command.add_argument("--clock", type=int, choices=CLOCKS, required=True, help="nominal MHz")
        command.add_argument("--samples", type=int, default=10, help="complete reports to validate")
        command.add_argument("--json", type=Path, help="write complete structured reports")
        command.add_argument("--csv", type=Path, help="write the timing summary")

    args = parser.parse_args()
    if args.command == "list":
        for info in sorted(list_ports.comports()):
            print(f"{info.device}\t{info.description}")
        return 0
    if args.samples <= 0:
        parser.error("--samples must be positive")
    if args.command == "capture" and (not math.isfinite(args.timeout) or args.timeout <= 0):
        parser.error("--timeout must be positive and finite")
    try:
        with ExitStack() as stack:
            if args.command == "capture":
                port = stack.enter_context(Serial(choose_port(args.port), 115200, timeout=0.1))
                log = stack.enter_context(args.log.open("wb")) if args.log else None
                lines = serial_lines(port, time.monotonic() + args.timeout, log)
            else:
                stream = stack.enter_context(args.file.open(encoding="ascii", errors="replace"))
                lines = log_lines(stream)
            data = []
            for report in reports(lines, args.clock):
                data.append(report)
                if len(data) == args.samples:
                    break
        if len(data) != args.samples:
            raise ValueError(f"Received {len(data)} of {args.samples} complete reports")
        write_exports(args, data)
    except (OSError, SerialException, ValueError) as exc:
        print(exc, file=sys.stderr)
        return 1
    start = data[0]["BOOT_OK"]["tick_ms"]
    end = data[-1]["BOOT_OK"]["tick_ms"]
    print(f"Validated {len(data)} reports at {args.clock} MHz (ticks {start} to {end}).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
