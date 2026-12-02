"""Convert repeated physical PWM measurements into an estimated SYSCLK."""

import argparse
import csv
import json
import math
import statistics
from pathlib import Path


def analyze(report, measurements, timebase_ppm=None):
    clock, pwm = report["CLOCK"], report["PWM"]
    divider = (pwm["psc"] + 1) * (pwm["arr"] + 1)
    expected = pwm["timer_hz"] / divider
    factor = clock["sysclk_hz"] / expected
    if timebase_ppm is not None and (not math.isfinite(timebase_ppm) or timebase_ppm < 0):
        raise ValueError("A timebase bound must be finite and nonnegative")
    rows = []
    for hz in measurements:
        if not math.isfinite(hz) or hz <= 0:
            raise ValueError("Measured frequency must be positive and finite")
        error = hz - expected
        rows.append(dict(measured_hz=hz, error_hz=error, error_percent=error / expected * 100,
                         error_ppm=error / expected * 1e6, estimated_sysclk_hz=hz * factor))
    if not rows:
        raise ValueError("Supply at least one physical frequency measurement")
    values = [r["measured_hz"] for r in rows]
    mean = statistics.mean(values)
    return dict(
        status="PASS", expected_hz=expected, sysclk_per_pwm_hz=factor, measurements=rows,
        mean_hz=mean, standard_deviation_hz=statistics.stdev(values) if len(values) > 1 else None,
        minimum_hz=min(values), maximum_hz=max(values), range_hz=max(values) - min(values),
        mean_error_hz=mean - expected, mean_error_percent=(mean - expected) / expected * 100,
        mean_error_ppm=(mean - expected) / expected * 1e6, estimated_sysclk_hz=mean * factor,
        timebase_bound_ppm=timebase_ppm,
        timebase_sysclk_bound_hz=mean * factor * timebase_ppm / 1e6 if timebase_ppm is not None else None,
        uncertainty_status="PARTIAL" if timebase_ppm is not None else "UNKNOWN",
        acceptance="No oscillator accuracy acceptance threshold is defined",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reports", type=Path, required=True, help="matching decoded UART capture")
    parser.add_argument("--measurements", type=Path, required=True, help="CSV with measured_hz column")
    parser.add_argument("--instrument", required=True)
    parser.add_argument("--observation", help="select one photo/measurement ID from the CSV")
    parser.add_argument("--timebase-ppm", type=float, help="documented instrument bound, when available")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    report = json.loads(args.reports.read_text(encoding="utf-8"))[0]
    with args.measurements.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    if args.observation:
        rows = [row for row in rows if row.get("observation_id") == args.observation]
        if not rows:
            raise ValueError("Observation ID was not found")
    settings = ("probe_ratio", "coupling", "physical_probe_ratio",
                "timebase_setting", "vertical_scale_v_per_div")
    if len({tuple(row.get(key, "") for key in settings) for row in rows}) > 1:
        raise ValueError("Acquisition settings differ. Select an --observation before analysis")
    for row in rows:
        if (int(row["profile_mhz"]) * 1_000_000 != report["CLOCK"]["configured_hz"]
                or row["pwm_mode"] != report["PWM"]["mode"]):
            raise ValueError("Measurement profile or mode differs from the UART capture")
    measurements = [float(row["measured_hz"]) for row in rows]
    result = analyze(report, measurements, args.timebase_ppm)
    result["instrument"] = args.instrument
    result["source_observations"] = rows
    result["interpretation"] = "PROVISIONAL: instrument uncertainty and probe setup require confirmation"
    result["clock"] = report["CLOCK"]
    result["pwm"] = report["PWM"]
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
