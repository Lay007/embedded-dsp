"""Supplementary source-residual diagnostics; never replace frozen acceptance."""
import argparse
import cmath
import csv
import hashlib
import json
import math
from pathlib import Path
import statistics
import struct

from analyze_loopback import (CONTRACT, FIR, STIMULI, analyze, evaluate_case,
                              fit_loopback, reference)


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + '\n',
                    encoding='utf-8', newline='\n')


def write_csv(path, fields, rows):
    with path.open('w', encoding='utf-8', newline='') as stream:
        writer = csv.writer(stream)
        writer.writerow(fields)
        writer.writerows(rows)


def metrics(values):
    if not values:
        return None
    return dict(count=len(values), mean_codes=statistics.mean(values),
                rms_codes=math.sqrt(math.fsum(v * v for v in values) / len(values)),
                std_codes=statistics.pstdev(values), minimum_codes=min(values),
                maximum_codes=max(values), max_abs_codes=max(map(abs, values)))


def fft(values):
    """Radix-2 forward transform, without a numerical-library dependency."""
    size = len(values)
    if not size or size & (size - 1):
        raise ValueError('FFT length must be a positive power of two')
    out = [complex(v) for v in values]
    j = 0
    for i in range(1, size):
        bit = size >> 1
        while j & bit:
            j ^= bit
            bit >>= 1
        j ^= bit
        if i < j:
            out[i], out[j] = out[j], out[i]
    width = 2
    while width <= size:
        root = cmath.exp(-2j * math.pi / width)
        for start in range(0, size, width):
            phase = 1 + 0j
            for k in range(width // 2):
                left = out[start + k]
                right = phase * out[start + k + width // 2]
                out[start + k], out[start + k + width // 2] = left + right, left - right
                phase *= root
        width *= 2
    return out


def spectrum(values, rate):
    size = 1 << (len(values) - 1).bit_length()
    window = [0.5 - 0.5 * math.cos(2 * math.pi * n / (len(values) - 1)) for n in range(len(values))]
    mean = statistics.mean(values)
    transformed = fft([(v - mean) * w for v, w in zip(values, window)] + [0] * (size - len(values)))
    rows = [(k, k * rate / size,
             abs(transformed[k]) * (1 if k in (0, size // 2) else 2) / math.fsum(window))
            for k in range(size // 2 + 1)]
    info = dict(samples=len(values), fft_samples=size, nominal_rate_hz=rate,
                window='symmetric Hann', mean_removed_codes=mean,
                normalization='one-sided peak amplitude / sum(window); DC and Nyquist not doubled',
                zero_padding='interpolates bins; does not improve independent frequency resolution',
                largest_bins=[dict(bin=k, frequency_hz_nominal=f, amplitude_codes=a)
                              for k, f, a in sorted(rows[1:], key=lambda row: row[2], reverse=True)[:10]])
    return rows, info


def complete_cases(raw):
    """Extract diagnostic cases only when indexing and word shapes are intact."""
    records, issues = [], []
    for line_number, line in enumerate(raw.splitlines(), 1):
        try:
            record = json.loads(line)
            if not isinstance(record, dict):
                raise ValueError('expected object')
            records.append(record)
        except (ValueError, UnicodeError) as error:
            issues.append(f'Line {line_number}: {error}')
    cases = {}
    for spec in json.loads(CONTRACT.read_bytes())['cases']:
        name = spec['name']
        chunks = [r for r in records if r.get('type') == 'chunk' and r.get('case') == name]
        if not chunks:
            issues.append(f'{name}: no chunks')
            continue
        try:
            if len(chunks) != 64:
                raise ValueError(f'{len(chunks)} chunks, expected 64')
            adc, output = [], []
            for index, record in enumerate(chunks):
                if (record.get('block') != index or record.get('first_sample') != 64 * index or
                        len(record['adc']) != 64 or len(record['output_hex']) != 64):
                    raise ValueError('noncontiguous or malformed chunks')
                if any(type(code) is not int or not 0 <= code <= 4095 for code in record['adc']):
                    raise ValueError('invalid 12-bit ADC code')
                adc.extend(record['adc'])
                for word in record['output_hex']:
                    if not isinstance(word, str) or len(word) != 8 or any(c not in '0123456789abcdefABCDEF' for c in word):
                        raise ValueError('invalid binary32 word')
                    value = struct.unpack('<f', struct.pack('<I', int(word, 16)))[0]
                    if not math.isfinite(value):
                        raise ValueError('nonfinite FIR output')
                    output.append(value)
            cases[name] = (adc, output)
        except (KeyError, TypeError, ValueError) as error:
            issues.append(f'{name}: {error}')
    return records, cases, issues


def diagnose_case(name, adc, output, destination):
    c = json.loads(CONTRACT.read_bytes())
    table = next(s['codes'] for s in json.loads(STIMULI.read_bytes())['cases'] if s['name'] == name)
    source = [table[n % len(table)] for n in range(len(adc))]
    fit = fit_loopback(adc, source, c['loopback_lag_candidates'])
    lag = fit['lag_samples']
    indices = [n for n in range(len(adc)) if 0 <= n - lag < len(source)]
    residual = [adc[n] - (fit['gain'] * source[n - lag] + fit['offset_codes']) for n in indices]
    by_index = dict(zip(indices, residual))
    rows = [(n, source[n], source[n - lag] if n in by_index else '', adc[n],
             by_index.get(n, '')) for n in range(len(adc))]
    fields = ['sample', 'dac_command', 'aligned_dac_command', 'adc_code', 'residual_codes']
    write_csv(destination / f'{name}_residual.csv', fields, rows)
    write_csv(destination / f'{name}_startup.csv', fields, rows[:64])
    bins = {}
    for value in residual:
        key = math.floor(value)
        bins[key] = bins.get(key, 0) + 1
    histogram = [(key, key + 1, bins.get(key, 0)) for key in range(min(bins), max(bins) + 1)]
    write_csv(destination / f'{name}_histogram.csv', ['lower_codes', 'upper_exclusive_codes', 'count'], histogram)
    windows = [(0, 1), (1, 8), (8, 32), (32, 64), (64, 256), (256, 1024), (1024, 4096)]
    if name == 'step':
        windows += [(1008, 1024), (1024, 1040), (1040, 1088)]
    window_metrics = [dict(start=start, stop=stop, metrics=metrics([by_index[n] for n in range(start, stop) if n in by_index]))
                      for start, stop in windows]
    spectra = {}
    for label, start, stop in [('full', 0, c['samples']), ('analysis', c['analysis_start'], c['samples'])]:
        values = [by_index[n] for n in range(start, stop) if n in by_index]
        spectrum_rows, info = spectrum(values, c['sample_rate_hz'])
        info.update(first_sample=max(start, indices[0]), stop_sample=min(stop, indices[-1] + 1))
        write_csv(destination / f'{name}_spectrum_{label}.csv',
                  ['bin', 'frequency_hz_nominal', 'amplitude_codes'], spectrum_rows)
        spectra[label] = info
    _, expected = reference(adc, json.loads(FIR.read_bytes())['cases'][0]['coefficients'])
    errors = [abs(a - b) for a, b in zip(output, expected)]
    numeric_pass = all(error <= c['atol'] + c['rtol'] * abs(value) for error, value in zip(errors, expected))
    total_square = math.fsum(v * v for v in residual)
    largest = sorted(indices, key=lambda n: abs(by_index[n]), reverse=True)[:16]
    try:
        original = dict(status='PASS', result=evaluate_case(name, adc, output))
    except ValueError as error:
        original = dict(status='FAIL', reason=str(error))
    return dict(case=name, original_case_acceptance=original, input_fit=fit,
                residual=metrics(residual), windows=window_metrics,
                rms_excluding_sample0=metrics([by_index[n] for n in indices if n != 0]),
                first_sample=dict(dac_command=source[0], adc_code=adc[0],
                                  adc_minus_command_codes=adc[0] - source[0],
                                  fitted_residual_codes=by_index.get(0),
                                  fraction_squared_residual=(by_index.get(0, 0)**2 / total_square if total_square else 0)),
                largest_deviations=[dict(sample=n, adc_code=adc[n], dac_command=source[n],
                                         residual_codes=by_index[n]) for n in largest],
                numerical_fir=dict(passed=numeric_pass, max_abs_error=max(errors),
                                   rms_error=math.sqrt(math.fsum(e * e for e in errors) / len(errors))),
                spectra=spectra, diagnostic_only=True)


def diagnose(raw, destination):
    destination.mkdir(parents=True, exist_ok=True)
    records, cases, issues = complete_cases(raw)
    begins = [r for r in records if r.get('type') == 'begin']
    evidence = ('MODEL' if begins[0].get('platform') == 'MODEL' else
                'TARGET' if begins[0].get('platform') == 'NUCLEO-F767ZI' else 'UNKNOWN') if len(begins) == 1 else 'UNKNOWN'
    try:
        acceptance = analyze(raw)
    except (ValueError, KeyError, TypeError, OverflowError) as error:
        acceptance = dict(status='FAIL', reason=str(error))
    # Ambiguous sessions must not silently merge into apparently complete cases.
    if len(begins) != 1:
        cases = {}
        issues.append('Diagnostic cases unavailable: missing or ambiguous session begin')
    result = dict(evidence_level=evidence, raw_sha256=hashlib.sha256(raw).hexdigest(),
                  contract_sha256=hashlib.sha256(CONTRACT.read_bytes()).hexdigest(),
                  original_acceptance=acceptance, extraction_issues=issues,
                  fit_scope='Full record at frozen lags; all diagnostic windows reuse this fit',
                  cases=[diagnose_case(name, adc, output, destination) for name, (adc, output) in cases.items()],
                  limits='Diagnostic only; no sample removal from acceptance; nominal frequency/code units; not ENOB/THD/SNR')
    write_json(destination / 'diagnostic.json', result)
    return result


def plot_diagnostics(destination, result):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt

    for case in result['cases']:
        name = case['case']
        def read(suffix):
            with (destination / f'{name}_{suffix}.csv').open(encoding='utf-8') as stream:
                return list(csv.DictReader(stream))
        residual = read('residual')
        histogram = read('histogram')
        spec = read('spectrum_analysis')
        figure, axes = plt.subplots(2, 2, figsize=(12, 7), constrained_layout=True)
        axes[0, 0].plot([int(r['sample']) for r in residual if r['residual_codes']],
                        [float(r['residual_codes']) for r in residual if r['residual_codes']], linewidth=0.5)
        axes[0, 0].set(xlabel='Sample', ylabel='Residual, codes')
        startup = residual[:64]
        axes[0, 1].plot([int(r['sample']) for r in startup], [int(r['adc_code']) for r in startup], '.-', label='ADC')
        axes[0, 1].plot([int(r['sample']) for r in startup], [int(r['dac_command']) for r in startup], label='DAC command')
        axes[0, 1].set(xlabel='Startup sample', ylabel='Code')
        axes[0, 1].legend()
        axes[1, 0].bar([float(r['lower_codes']) for r in histogram], [int(r['count']) for r in histogram], width=1)
        axes[1, 0].set(xlabel='Residual bin lower edge, codes', ylabel='Count')
        axes[1, 1].semilogy([float(r['frequency_hz_nominal']) for r in spec],
                           [max(float(r['amplitude_codes']), 1e-12) for r in spec])
        axes[1, 1].set(xlabel='Nominal frequency, Hz', ylabel='Peak amplitude, codes')
        figure.suptitle(f"{result['evidence_level']} {name}: {result['original_acceptance']['status']} (frozen acceptance)")
        figure.savefig(destination / f'{name}.png', dpi=150)
        plt.close(figure)
    write_json(destination / 'plot_versions.json', dict(matplotlib=matplotlib.__version__))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--plots', action='store_true')
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    raw = args.input.read_bytes()
    (args.output / 'uart.ndjson').write_bytes(raw)
    result = diagnose(raw, args.output)
    if args.plots:
        plot_diagnostics(args.output, result)
    print(f"{result['evidence_level']} {result['original_acceptance']['status']}: {len(result['cases'])} diagnostic cases")


if __name__ == '__main__':
    main()
