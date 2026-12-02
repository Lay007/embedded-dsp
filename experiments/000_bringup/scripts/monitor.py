"""Capture stability evidence, retain failures and summarize independent DWT samples."""

import argparse
import csv
import json
import math
import statistics
import time
from pathlib import Path

from serial import Serial

from uart import choose_port, reports, serial_lines


def summarize(data):
    samples = [r["CLOCK_CHECK"]["cycles"] for r in data]
    expected = data[0]["CLOCK_CHECK"]["expected_cycles"]
    mean = statistics.mean(samples)
    return dict(
        count=len(samples), mean=mean,
        standard_deviation=statistics.stdev(samples) if len(samples) > 1 else 0.0,
        minimum=min(samples), maximum=max(samples), expected=expected,
        absolute_error_cycles=abs(mean - expected), signed_error_cycles=mean - expected,
        relative_error_percent=(mean - expected) / expected * 100,
        overhead_minimum=min(r["TIMING"]["overhead"]["min"] for r in data),
        overhead_maximum=max(r["TIMING"]["overhead"]["max"] for r in data),
    )


def signature(report):
    raw = report.get("REGISTERS", {}).copy()
    if raw:
        # Reading CTRL clears COUNTFLAG, so exclude that transient from stability comparison.
        raw["systick_ctrl"] &= ~(1 << 16)
    return {"DIAG": report["DIAG"], "REGISTERS": raw,
            "CLOCK": report.get("CLOCK"), "MCO": report.get("MCO"),
            "PWM": {k: v for k, v in report.get("PWM", {}).items() if k not in {"cnt1", "cnt2"}}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--clock", required=True, type=int, choices=(16, 216))
    parser.add_argument("--duration", type=float, default=610)
    parser.add_argument("--minimum-span", type=float, default=600)
    parser.add_argument("--port")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if (not math.isfinite(args.duration) or not math.isfinite(args.minimum_span)
            or args.minimum_span < 0 or args.duration <= args.minimum_span):
        parser.error("duration must exceed a finite nonnegative minimum-span")
    args.output.mkdir(parents=True, exist_ok=True)
    start = time.monotonic()
    data = []
    summary = dict(status="FAIL", reports=0, parse_errors=0, missing_reports=0,
                   unexpected_resets=0, parameter_changes=0, error=None)
    previous = None
    last_received = start
    try:
        with Serial(choose_port(args.port), 115200, timeout=0.1) as port:
            with (args.output / "uart.txt").open("wb") as log:
                for report in reports(serial_lines(port, start + args.duration, log), args.clock):
                    if report["DIAG"].get("protocol") != 2:
                        raise ValueError("Stability run requires protocol 2")
                    last_received = time.monotonic()
                    current = signature(report)
                    if previous is not None and current != previous:
                        summary["parameter_changes"] += 1
                        raise ValueError("Diagnostic parameters changed")
                    previous = current
                    data.append(report)
                    if len(data) % 60 == 0:
                        print(f"Validated {len(data)} reports, {time.monotonic() - start:.1f} s", flush=True)
        if time.monotonic() - last_received > 2.5:
            raise ValueError("UART stopped before the end of the capture")
        if not data:
            raise ValueError("No complete reports")
        span = (data[-1]["BOOT_OK"]["tick_ms"] - data[0]["BOOT_OK"]["tick_ms"]) % (1 << 32)
        summary["target_span_seconds"] = span / 1000
        if span / 1000 < args.minimum_span:
            raise ValueError("Insufficient target uptime coverage")
        summary["status"] = "PASS"
    except (OSError, ValueError) as exc:
        summary["error"] = str(exc)
        summary["parse_errors"] = 1
        summary["missing_reports"] = int("heartbeat" in str(exc).lower() or "sequence" in str(exc).lower())
        summary["unexpected_resets"] = int("reset" in str(exc).lower())
    summary.update(reports=len(data), host_elapsed_seconds=time.monotonic() - start)
    if data:
        summary["dwt"] = summarize(data)
    (args.output / "reports.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    (args.output / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    with (args.output / "dwt.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(("sequence", "uptime_ms", "cycles", "expected_cycles"))
        for r in data:
            writer.writerow((r["HEALTH"]["sequence"], r["HEALTH"]["uptime_ms"],
                             r["CLOCK_CHECK"]["cycles"], r["CLOCK_CHECK"]["expected_cycles"]))
    print(json.dumps(summary), flush=True)
    return 0 if summary["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
