"""How the tie rule shapes the output rounding error, and where ties-to-even loses.

HOST arithmetic on exact integers. Conventions used in the saved file:
- 0 dBFS is the power of a constant 1.0; a full-scale sine is -3.01 dBFS.
- Spectra are one-sided and coherent: N samples, whole cycles, no window.
- "fundamental" is the error line at the tone; "largest line" may be elsewhere.
"""

import argparse
import json
from pathlib import Path

import numpy as np

import numeric_study
import vectors

N, LSB = 4800, 1 << 15
RULES = ("half_away", "half_even")


def sine(amplitude, cycles, phase=0.0, count=N, lead=0):
    return amplitude * np.sin(2 * np.pi * cycles * np.arange(-lead, count) / N + phase)


def quantize(x):
    return np.clip(np.floor(x * LSB + 0.5), -LSB, LSB - 1).astype(np.int64)


def filtered(x, h, lead):
    """Exact accumulator after `lead` settling samples."""
    return np.convolve(x, np.asarray(h, dtype=np.int64))[lead:len(x)]


def level(lines):
    return numeric_study.dbfs(float(np.sum(lines)))


def metrics(acc, cycles=None):
    """Compare the tie rules on one accumulator record."""
    exact = acc / LSB
    signal = exact - exact.mean()
    result = {"tie_fraction": float(np.mean((acc & 0x7FFF) == 0x4000))}
    for rule in RULES:
        rounded = numeric_study.round_only(acc)[rule]
        y, _ = numeric_study.saturate(rounded)
        error = rounded - exact  # saturation is reported on its own
        row = {"mean_lsb": float(error.mean()), "rms_lsb": float(np.sqrt(np.mean(error**2))),
               "saturated_fraction": float(np.mean(y != rounded))}
        spread = error.std() * signal.std()
        row["correlation"] = float(np.mean((error - error.mean()) * signal) / spread) if spread > 1e-12 else None
        if cycles:
            power = np.abs(np.fft.rfft(error / LSB) / len(acc))**2
            power[1:-1] *= 2
            line = 1 + int(np.argmax(power[1:]))
            folded = {min(m * cycles % N, -m * cycles % N) for m in range(2, 11)} - {0, cycles}
            row.update(dc_dbfs=level(power[0]), fundamental_dbfs=level(power[cycles]),
                       largest_line_dbfs=level(power[line]), harmonics_2_to_10_dbfs=level(power[sorted(folded)]))
        result[rule] = row
    return result


def tone(amplitude=0.5, cycles=101, phase=0.0, h=(16384,)):
    lead = len(h) - 1
    return metrics(filtered(quantize(sine(amplitude, cycles, phase, lead=lead)), h, lead), cycles)


BITS, CYCLES = range(6, 16), (1, 7, 101, 479, 480, 600, 1200, 1999)
METRICS = ("fundamental_dbfs", "largest_line_dbfs", "harmonics_2_to_10_dbfs")


def coefficient_grid(coarse):
    """Low-pass taps with 6 to 15 fractional bits at every frequency of the sweep.

    A difference in dB is relative: 4 dB between two lines near -135 dBFS is far
    below the total error of about -101 dBFS, but it still is a difference.
    """
    cells, largest = {}, {}
    for bits in BITS:
        for cycles in CYCLES:
            row = tone(cycles=cycles, h=coarse(bits))
            away, even = (row[rule] for rule in RULES)
            cell = {"tie_fraction": row["tie_fraction"]}
            for metric in METRICS:
                cell[metric] = [away[metric], even[metric]]
                if away[metric] is None or even[metric] is None:
                    continue  # no error at all, only roundoff
                difference = away[metric] - even[metric]
                for group in ("all_bits", "10_bits_or_more", "12_bits_or_more"):
                    if bits < {"all_bits": 6, "10_bits_or_more": 10, "12_bits_or_more": 12}[group]:
                        continue
                    best = largest.setdefault(group, {}).setdefault(metric, {"away_minus_even_db": 0.0})
                    if abs(difference) > abs(best["away_minus_even_db"]) + 1e-6:
                        best.update(away_minus_even_db=difference, bits=bits, cycles=cycles,
                                    half_away_dbfs=away[metric], half_even_dbfs=even[metric])
            for metric in ("rms_lsb", "mean_lsb"):
                cell[metric] = [away[metric], even[metric]]
            cells[f"{bits}/{cycles}"] = cell
    return {"key": "fractional bits / cycles in 4800; pairs are [half_away, half_even]",
            "largest_differences": largest, "cells": cells}


def explain():
    """Predict the ties-away fundamental for a single tap of 0.5.

    Every odd input sample is a tie. Ties away from zero then adds half an LSB
    with the sign of the signal, so the error is a rectified copy of it.
    """
    x = quantize(sine(0.5, 101))
    phase = np.abs(np.sin(2 * np.pi * 101 * np.arange(N) / N))

    def line(mean):  # one-sided power of a sine line with this quadrature mean
        return numeric_study.dbfs((0.5 / LSB * mean)**2 * 2)

    predicted, measured = line(float(np.mean((x & 1) * phase))), tone()
    if abs(predicted - measured["half_away"]["fundamental_dbfs"]) > 1e-6:
        raise SystemExit("the tie model does not explain the measured fundamental")
    return {"odd_samples_fraction": float(np.mean(x & 1)),
            "fundamental_from_actual_odd_samples_dbfs": predicted,
            "fundamental_if_half_the_samples_were_odd_dbfs": line(0.5 * 2 / np.pi),
            "measured": measured}


def error_budget(taps_real):
    """Split the total error of the 31-tap filter; the parts add up exactly."""
    lead = len(taps_real) - 1
    x = sine(0.5, 101, lead=lead)
    xq = quantize(x)
    hq = np.array([int(np.floor(v * LSB + 0.5)) for v in taps_real])

    def through(samples, h):
        return np.convolve(samples, h)[lead:len(x)]

    ideal, exact = through(x, taps_real), filtered(xq, hq, lead) / LSB**2
    rounded = numeric_study.round_only(filtered(xq, hq, lead))["half_away"]
    y, _ = numeric_study.saturate(rounded)
    parts = {"input_quantization": through(xq / LSB - x, taps_real),
             "coefficient_quantization": through(xq / LSB, hq / LSB - np.array(taps_real)),
             "output_rounding": rounded / LSB - exact, "saturation": (y - rounded) / LSB}
    residual = float(np.abs(y / LSB - ideal - sum(parts.values())).max())
    if residual > 1e-13:
        raise SystemExit(f"error budget does not add up: {residual}")
    return {"rms_dbfs": {k: numeric_study.dbfs(float(np.mean(v**2))) for k, v in parts.items()},
            "implementation_error": "zero for the tested streams: the kernels match every reference output"}


def statistics(taps_q15):
    """Mean error of different input distributions over independent seeds."""
    result = {}
    half, filters = 1 << 15, {"single_tap_half": [16384], "course_4_tap": [4096, 12288, 12288, 4096],
                              "lowpass_31": taps_q15}
    sources = {"uniform": lambda r: r.integers(-half // 2, half // 2, 1 << 16),
               "gaussian": lambda r: quantize(r.normal(0, 0.1, 1 << 16)),
               "positive_only": lambda r: r.integers(0, half, 1 << 16),
               "few_lsb": lambda r: r.integers(-4, 5, 1 << 16)}
    for source, draw in sources.items():
        for name, h in filters.items():
            runs = [metrics(filtered(draw(np.random.default_rng(seed)), h, len(h) - 1)) for seed in range(8)]
            row = {"tie_fraction": float(np.mean([r["tie_fraction"] for r in runs]))}
            for rule in RULES:
                means = np.array([r[rule]["mean_lsb"] for r in runs])
                row[rule] = {"mean_lsb": float(means.mean()), "seed_std_lsb": float(means.std(ddof=1)),
                             "rms_lsb": float(np.mean([r[rule]["rms_lsb"] for r in runs]))}
            result[f"{source}/{name}"] = row
    return result


def counterexamples():
    """Search a grid fixed in advance for cases where ties-to-even is worse."""
    wins = {}
    rng = np.random.default_rng(0x5006)
    trials = 2000
    for _ in range(trials):
        amplitude = float(10**rng.uniform(-4, 0))
        cycles = int(rng.integers(1, N // 2))
        phase = float(rng.uniform(0, 2 * np.pi))
        row = tone(amplitude, cycles, phase)
        for metric in ("dc_dbfs", "fundamental_dbfs", "largest_line_dbfs", "harmonics_2_to_10_dbfs"):
            away, even = (row[rule][metric] for rule in RULES)
            away, even = (-400.0 if v is None else v for v in (away, even))
            entry = wins.setdefault(metric, {"even_worse": 0, "away_worse": 0, "equal": 0, "largest_loss_db": 0.0})
            entry["equal" if abs(even - away) < 1e-3 else "even_worse" if even > away else "away_worse"] += 1
            # Levels below -200 dBFS are roundoff; a ratio to them means nothing.
            if away > -200 and even - away > entry["largest_loss_db"]:
                entry.update(largest_loss_db=even - away, half_away_dbfs=away, half_even_dbfs=even,
                             example={"amplitude": amplitude, "cycles": cycles, "phase": phase,
                                      "peak_input_lsb": amplitude * LSB})
    # Inputs +1 and -3 with a tap of 0.5 give +0.5 and -1.5.
    periodic = metrics(np.tile([1, -3], N // 2) * 16384)
    return {"random_tones": {"seed": 0x5006, "trials": trials, "tap": 0.5, "metrics": wins},
            "input_plus_1_minus_3_tap_half": periodic}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("output", type=Path)
    parser.add_argument("--check", action="store_true", help="compare with the saved file")
    args = parser.parse_args()
    taps_real = json.loads(numeric_study.EXP001_VECTORS.read_text())["cases"][0]["coefficients"]
    taps_q15 = vectors.load()[1]["random_lowpass"]["taps"]

    def coarse(bits):  # taps with fewer fractional bits, stored as Q1.15
        return [int(np.floor(v * (1 << bits) + 0.5)) << (15 - bits) for v in taps_real]

    def lowpass(count):  # windowed sinc with cutoff Fs/8, 7 fractional bits
        t = np.arange(count) - (count - 1) / 2
        h = np.sinc(t / 4) * np.hamming(count)
        return [int(v) << 8 for v in np.floor(h / h.sum() * 128 + 0.5)]

    result = {
        "evidence_level": "HOST", "samples": N, "explanation": explain(), "error_budget_lowpass_31": error_budget(taps_real),
        "sweeps": {
            "amplitude": {str(a): tone(amplitude=a) for a in (1.0, 0.5, 0.25, 0.1, 0.01, 0.001, 0.0001)},
            "cycles_in_4800": {str(k): tone(cycles=k) for k in CYCLES},
            # Phases off the 2*pi/N grid. On the grid, and for any cycle count
            # coprime with N, the record is a permutation of the same samples.
            "phase_grid_steps": {str(p): tone(phase=p * 2 * np.pi / N) for p in (0, 0.2, 0.31, 0.5, 0.77)},
            "single_tap_fractional_bits": {str(b): tone(h=[1 << (15 - b)]) for b in (1, 2, 3, 4, 6, 8)},
            "lowpass_31_fractional_bits": {str(b): tone(h=coarse(b)) for b in BITS},
            "lowpass_7_bit_taps": {str(m): tone(h=lowpass(m)) for m in (4, 9, 31, 63, 127)}},
        "lowpass_31_bits_and_frequency": coefficient_grid(coarse),
        "input_statistics": statistics(taps_q15), "counterexamples": counterexamples()}
    numeric_study.save_or_check(result, args.output, args.check, "Rounding study")


if __name__ == "__main__":
    main()
