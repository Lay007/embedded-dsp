"""Separate rounding, coefficient and saturation effects; replay Experiment 003 ADC codes.

Results are HOST arithmetic on exact integers. The ADC codes are recorded data;
the filter outputs computed from them here are not hardware measurements.
"""

import argparse
import hashlib
import importlib.util
import json
from pathlib import Path

import numpy as np

import vectors

ROOT = vectors.ROOT
EXP001_VECTORS = ROOT / "tests/vectors/001_fir/vectors.json"
EXP003_RECORD = ROOT / "experiments/003_dac_adc/results/hardware/uart.ndjson"
PROFILES = tuple(vectors.ROUND)


def round_only(acc):
    """Rounded integers of all profiles before saturation, for an int64 array."""
    tie_even = (acc & 0xFFFF) == 0x4000
    return {"half_away": (acc + 16384 - (acc < 0)) >> 15,
            "half_even": ((acc + 16384) >> 15) - tie_even,
            "half_up": (acc + 16384) >> 15, "floor": acc >> 15}


def saturate(rounded):
    """Clip one profile and count what clipping changed.

    An output of 32767 or -32768 alone is not saturation. The rounded integer
    has to lie outside the Q1.15 range, so the threshold depends on the profile.
    """
    y = np.clip(rounded, -32768, 32767)
    return y, {"positive": int(np.sum(rounded > 32767)), "negative": int(np.sum(rounded < -32768)),
               "max_error_lsb": int(np.abs(y - rounded).max())}


def requantize(acc):
    """All rounding profiles with saturation; checked against the vectors below."""
    return {k: saturate(v)[0] for k, v in round_only(acc).items()}


def accumulate(x, h):
    return np.convolve(np.asarray(x, dtype=np.int64), np.asarray(h, dtype=np.int64))[:len(x)]


def dbfs(power):
    """Power relative to a full-scale DC value of 1.0."""
    # Below 1e-30 only FFT roundoff remains, which varies between platforms.
    return float(10 * np.log10(power)) if power > 1e-30 else None


def rounding_statistics(acc):
    result = {"samples": len(acc), "tie_fraction": float(np.mean((acc & 0x7FFF) == 0x4000))}
    exact = acc / 32768
    for name, rounded in round_only(acc).items():
        y, saturation = saturate(rounded)
        error = (y - exact)[y == rounded]
        # The standard error tells a measured bias from sampling noise.
        result[name] = {"mean_lsb": float(error.mean()),
                        "standard_error_lsb": float(error.std() / np.sqrt(len(error))),
                        "rms_lsb": float(np.sqrt(np.mean(error**2))), "max_abs_lsb": float(np.abs(error).max()),
                        "saturation": saturation}
    return result


def spectrum(acc, count, tone_bin):
    """Error spectrum of a coherent record: DC, largest line and total power."""
    exact = acc / 32768
    result = {}
    for name, y in requantize(acc).items():
        bins = np.abs(np.fft.rfft((y - exact) / 32768)) / count
        power = bins**2
        power[1:-1] *= 2
        # Bins at multiples of the tone frequency hold signal-correlated error.
        line = 1 + int(np.argmax(power[1:]))
        result[name] = {"dc_dbfs": dbfs(power[0]), "largest_line_dbfs": dbfs(power[line]),
                        "largest_line_harmonic": line / tone_bin, "total_dbfs": dbfs(power.sum())}
    return result


def study(taps_real, taps_q15):
    rng = np.random.default_rng(0x5005)
    count = 1 << 18
    noise = rng.integers(-16384, 16384, count)
    course = [4096, 12288, 12288, 4096]
    filters = {"lowpass_31": taps_q15, "course_4_tap": course, "single_tap_half": [16384]}
    result = {"random_input": {"seed": 0x5005, "input_range": [-16384, 16383],
                               "filters": {k: rounding_statistics(accumulate(noise, h)) for k, h in filters.items()}}}
    # 101 cycles in 4800 samples at 48 kHz: 1010 Hz, coherent, after settling.
    period, cycles = 4800, 101
    tones = {}
    for amplitude in (0.5, 0.001):
        phase = 2 * np.pi * cycles * np.arange(period + 30) / period
        x = np.floor(amplitude * 32768 * np.sin(phase) + 0.5).astype(np.int64)
        tones[str(amplitude)] = {k: spectrum(accumulate(x, h)[30:], period, cycles) for k, h in filters.items()}
    result["tone_error_spectrum"] = {"samples": period, "cycles": cycles, "amplitudes": tones}
    response = np.fft.rfft(taps_q15, 65536) / 32768 - np.fft.rfft(taps_real, 65536)
    frequency = np.arange(len(response)) * 48000 / 65536
    reference = np.abs(np.fft.rfft(taps_real, 65536))
    quantized = np.abs(np.fft.rfft(taps_q15, 65536)) / 32768
    stop = frequency >= 9000
    result["coefficient_quantization"] = {
        "max_response_error": float(np.abs(response).max()),
        "bound_half_lsb_times_taps": len(taps_q15) / 65536,
        "dc_gain_q15": sum(taps_q15) / 32768,
        "stopband_from_hz": 9000, "stopband_peak_db_float32_taps": dbfs(float((reference[stop]**2).max())),
        "stopband_peak_db_q15_taps": dbfs(float((quantized[stop]**2).max())),
        "sum_abs_q15": int(sum(abs(v) for v in taps_q15)),
        "accumulator_bits_for_these_taps": int(sum(abs(v) for v in taps_q15) * 32768).bit_length() + 1}
    return result


def replay(taps_real, taps_q15):
    raw = EXP003_RECORD.read_bytes()
    spec = importlib.util.spec_from_file_location(
        "exp003_analyze", ROOT / "experiments/003_dac_adc/scripts/analyze_loopback.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.analyze(raw)  # reject altered or incomplete recordings
    codes, target = {}, {}
    for line in raw.splitlines():
        record = json.loads(line)
        if record["type"] == "chunk":
            codes.setdefault(record["case"], []).extend(record["adc"])
            target.setdefault(record["case"], []).extend(record["output_hex"])
    result = {"record": EXP003_RECORD.relative_to(ROOT).as_posix(), "record_sha256": hashlib.sha256(raw).hexdigest(),
              "conversion": "x_q15 = 8 * code (code / 4096, exact, unipolar); no offset removal", "cases": {}}
    for name, adc in codes.items():
        code = np.array(adc, dtype=np.int64)
        x = 8 * code
        acc = accumulate(x, taps_q15)
        outputs = requantize(acc)
        ideal = np.convolve(code / 4096, taps_real)[:len(code)]
        # The firmware normalized by 4095; rescale its binary32 output to compare.
        words = b"".join(bytes.fromhex(w) for w in target[name])
        measured = np.frombuffer(words, dtype=">f4").astype(float) * 4095 / 4096
        case = {"samples": len(code), "code_range": [int(code.min()), int(code.max())],
                "ties": int(np.sum((acc & 0x7FFF) == 0x4000)),
                "saturation": {k: saturate(v)[1] for k, v in round_only(acc).items()},
                "target_float32_vs_float64_max_abs": float(np.abs(measured - ideal).max()),
                "coefficient_error_lsb": {"mean": float(np.mean(acc / 32768 - ideal * 32768)),
                                          "max_abs": float(np.abs(acc / 32768 - ideal * 32768).max())},
                "differs_from_half_away": {k: int(np.sum(outputs[k] != outputs["half_away"]))
                                           for k in PROFILES if k != "half_away"},
                "rounding_error_mean_lsb": {k: float(np.mean(outputs[k] - acc / 32768)) for k in PROFILES},
                "half_away_sha256": hashlib.sha256(outputs["half_away"].astype("<i2").tobytes()).hexdigest()}
        result["cases"][name] = case
    return result


def compare(new, old, path=""):
    if isinstance(new, dict):
        if not isinstance(old, dict) or new.keys() != old.keys():
            raise SystemExit(f"{path}: different fields")
        for key in new:
            compare(new[key], old[key], f"{path}/{key}")
    elif isinstance(new, list) and isinstance(old, list) and len(new) == len(old):
        for i, pair in enumerate(zip(new, old)):
            compare(*pair, f"{path}/{i}")
    elif isinstance(new, float) and isinstance(old, float):
        # FFT and libm results may differ in the last digits.
        if not abs(new - old) <= 1e-9 + 1e-6 * abs(old):
            raise SystemExit(f"{path}: {new} differs from saved {old}")
    elif new != old:
        raise SystemExit(f"{path}: {new} differs from saved {old}")


def save_or_check(result, path, check, title):
    if check:
        compare(json.loads(json.dumps(result)), json.loads(path.read_text()))
        print(f"{title} PASS: saved results reproduced")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"saved {path}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--check", action="store_true", help="compare with the saved file")
    args = parser.parse_args()
    _, cases = vectors.load()
    for name, case in cases.items():
        acc = accumulate(case["x"], case["taps"])
        if acc.tolist() != case["acc"] or any(v.tolist() != case[k] for k, v in requantize(acc).items()):
            raise SystemExit(f"{name}: NumPy arithmetic differs from the vectors")
    taps_real = json.loads(EXP001_VECTORS.read_text())["cases"][0]["coefficients"]
    taps_q15 = cases["random_lowpass"]["taps"]
    if [int(np.floor(v * 32768 + 0.5)) for v in taps_real] != taps_q15:
        raise SystemExit("Q15 low-pass taps are not the quantized Experiment 001 taps")
    result = {"evidence_level": "HOST", **study(taps_real, taps_q15), "experiment_003_replay": replay(taps_real, taps_q15)}
    save_or_check(result, args.output, args.check, "Numeric study")


if __name__ == "__main__":
    main()
