"""Check the published study against UART with an independent NumPy calculation."""
import csv
import hashlib
import json
from pathlib import Path
import tempfile

import numpy as np

from analyze_loopback import CONTRACT, FIR, STIMULI, analyze
from finalize_scope_study import finalize

STUDY = CONTRACT.parent / 'results/scope-study'
FINAL = STUDY / 'final-analysis'
STAGES = dict(A='no_probe_before', B='ground_only', C='probe_battery', A2='no_probe_after')


def read(path):
    return json.loads(path.read_bytes())


def check(condition, context):
    if not condition:
        raise ValueError(f'Audit mismatch: {context}')


def close(actual, expected):
    # Host roundoff only. The original analyzer applies the frozen gates first.
    np.testing.assert_allclose(actual, expected, rtol=1e-11, atol=1e-11, equal_nan=False)


def compare_tree(a, b, key='result'):
    check(type(a) is type(b), key)
    if isinstance(a, dict):
        check(a.keys() == b.keys(), key)
        for name in a:
            compare_tree(a[name], b[name], f'{key}/{name}')
    elif isinstance(a, list):
        check(len(a) == len(b), key)
        for i, (x, y) in enumerate(zip(a, b)):
            compare_tree(x, y, f'{key}/{i}')
    elif isinstance(a, float):
        check(abs(a - b) <= 1e-12, key)
    else:
        check(a == b, key)


def table(path):
    return np.loadtxt(path, delimiter=',', skiprows=1)


def compare_csv(name, output):
    def rows(directory):
        with (directory / name).open(encoding='utf-8') as stream:
            return list(csv.reader(stream))

    for a, b in zip(rows(FINAL), rows(output), strict=True):
        for x, y in zip(a, b, strict=True):
            if x != y:
                close(float(x), float(y))


def independent_case(records, case, source, taps, contract):
    chunks = [r for r in records if r['type'] == 'chunk' and r['case'] == case]
    adc = np.array([x for r in chunks for x in r['adc']], dtype=np.float64)
    words = [int(x, 16) for r in chunks for x in r['output_hex']]
    output = np.array(words, dtype=np.uint32).view(np.float32)
    x = adc.astype(np.float32) * np.float32(1 / 4095)
    reference = np.convolve(x.astype(np.float64), taps)[:4096]
    error = abs(output - reference)
    check(np.all(error <= contract['atol'] + contract['rtol'] * abs(reference)), 'FIR')
    command = np.resize(source, adc.size)
    check(next(r['dac_dhr'] for r in records if r['type'] == 'case_begin' and r['case'] == case)
          == command[0], 'DAC preload')
    fits = {}
    for lag in contract['loopback_lag_candidates']:
        index = np.arange(max(lag, 0), min(4096, 4096 + lag))
        # Integer moments avoid LAPACK-dependent loss of precision. At 4096
        # 12-bit samples both products in the covariance fit in signed int64.
        x = command[index - lag].astype(np.int64)
        y = adc[index].astype(np.int64)
        slope = (x.size * (x @ y) - x.sum() * y.sum()) / (x.size * (x @ x) - x.sum()**2)
        fits[lag] = (y - y.mean()) - slope * (x - x.mean())
    check(min(fits, key=lambda k: np.mean(fits[k] ** 2)) == 0, 'observed lag')
    return adc, fits[0], error.max()


def spectra(residual):
    window = np.hanning(residual.size)
    bins = abs(np.fft.rfft(window * (residual - residual.mean()), n=4096))
    scale = np.full(bins.size, 2.)
    scale[[0, -1]] = 1.
    return bins * scale / window.sum(), bins**2 * scale / (48000 * np.dot(window, window))


def audit(output):
    for folder in (FINAL, STUDY / 'distribution-spectrum-comparison'):
        manifest = read(folder / 'manifest.json')
        for name, digest in manifest['artifact_sha256'].items():
            check(hashlib.sha256((folder / name).read_bytes()).hexdigest() == digest, name)
        for name, digest in manifest['source_sha256'].items():
            path = STUDY / name
            if not path.exists():
                path = CONTRACT.parent / name
            check(hashlib.sha256(path.read_bytes()).hexdigest() == digest, name)
    regenerated = finalize([STUDY / s for s in STAGES.values()], output, regenerate=True)
    published = read(FINAL / 'final_analysis.json')
    for key in published.keys() - {'reproduction'}:
        compare_tree(regenerated[key], published[key], key)
    for name in ('run_power.csv', 'power_changes.csv'):
        compare_csv(name, output)
    contract = read(CONTRACT)
    taps = read(FIR)['cases'][0]['coefficients']
    sources = {c['name']: c['codes'] for c in read(STIMULI)['cases']}
    runs = {(r['alias'], r['repetition'], r['case']): r for r in published['runs']}
    powers, densities, residuals = {}, {}, {}
    largest_error = 0
    for alias, stage in STAGES.items():
        compare_tree(read(STUDY / 'metadata' / f'{stage}.json'), read(STUDY / stage / 'connection.json'))
        for index in range(1, 6):
            path = Path(stage) / f'run-{index:03d}'
            fresh = output / 'replay' / path
            compare_tree(read(fresh / 'diagnostic.json'), read(STUDY / path / 'diagnostic.json'))
            records = [json.loads(line) for line in (STUDY / path / 'uart.ndjson').read_bytes().splitlines()]
            for case, source in sources.items():
                r = runs[alias, index, case]
                check(r['original_status'] == 'PASS', path)
                adc, e, error = independent_case(records, case, source, taps, contract)
                largest_error = max(largest_error, error)
                close(error, r['numerical_fir']['max_abs_error'])
                close(adc[:64], r['startup_adc'])
                close(e, table(fresh / f'{case}_residual.csv')[:, 4])
                close(e[0]**2 / np.dot(e, e), r['first_sample']['fraction_squared_residual'])
                for label, values in [('full', e), ('late', e[1024:])]:
                    power = np.mean(values**2)
                    close([power, np.sqrt(power), np.quantile(abs(values), .95), abs(values).max()],
                          [r[label][key] for key in ('power_codes2', 'rms_codes', 'abs_p95_codes', 'max_abs_codes')])
                    group = 'first' if index == 1 else 'subsequent'
                    powers.setdefault((alias, case, group, label), []).append(power)
                    amp, psd = spectra(values)
                    suffix = 'full' if label == 'full' else 'analysis'
                    close(amp, table(fresh / f'{case}_spectrum_{suffix}.csv')[:, 2])
                density = table(output / f'{alias}_run-{index:03d}_{case}_psd.csv')
                close(density[:, 0], np.fft.rfftfreq(4096, 1 / 48000))
                close(psd, density[:, 1])
                close(psd.sum() * 48000 / 4096, r['psd']['integrated_power_codes2'])
                if index > 1:
                    densities.setdefault((alias, case), []).append(psd)
                    residuals.setdefault((alias, case), []).append(e[1024:])
    for g in published['groups']:
        for label in ('full', 'late'):
            p = powers[g['alias'], g['case'], g['group'], label]
            check(len(p) == g[label]['runs'], 'group size')
            close([np.median(p), np.sqrt(np.median(p)), np.median(np.sqrt(p)), min(p), max(p)],
                  [g[label][k] for k in ('median_power_codes2', 'power_equivalent_rms_codes', 'median_rms_codes',
                                         'minimum_power_codes2', 'maximum_power_codes2')])
    for change in published['changes']:
        to, base = change['comparison'].split('/')
        ratio = np.median(powers[to, change['case'], 'subsequent', change['window']]) / np.median(
            powers[base, change['case'], 'subsequent', change['window']])
        close([ratio, np.sqrt(ratio), 10 * np.log10(ratio), 20 * np.log10(np.sqrt(ratio))],
              [change[k] for k in ('power_ratio', 'rms_ratio', 'power_change_db', 'rms_change_db')])
    for case in sources:
        hist = table(FINAL / f'{case}_histogram_mean.csv')
        psd = table(FINAL / f'{case}_psd_mean.csv')
        close(hist[:, 1], hist[:, 0] + 1)
        close(psd[:, 0], np.fft.rfftfreq(4096, 1 / 48000))
        for col, alias in enumerate(STAGES):
            close(np.mean(densities[alias, case], axis=0), psd[:, 1 + col])
            counts = [np.histogram(v, bins=np.r_[hist[:, 0], hist[-1, 1]])[0] for v in residuals[alias, case]]
            close(np.mean(counts, axis=0) / 3072, hist[:, 2 + col])
            close(hist[:, 2 + col].sum(), 1.)
    for name, expected in [('hardware', 'PASS'), ('scope-01-rejected', 'FAIL')]:
        raw = (STUDY.parent / name / 'uart.ndjson').read_bytes()
        try:
            status = analyze(raw)['status']
        except ValueError as exc:
            check(str(exc) == 'Physical loopback structure check failed', name)
            status = 'FAIL'
        check(status == expected, name)
        records = [json.loads(line) for line in raw.splitlines()]
        for case, source in sources.items():
            adc, e, _ = independent_case(records, case, source, taps, contract)
            if name == 'hardware' and case == 'step':
                check(list(adc[:2]) == [1650, 1025], name)
                print(f'Baseline step: residual {e[0]:.6f}, squared share {e[0]**2 / np.dot(e, e):.8%}')
            if expected == 'FAIL':
                print(f'Rejected {case}: RMS {np.sqrt(np.mean(e**2)):.6f}')
    print(f'Independent audit passed: {len(runs)} cases, peak FIR error {largest_error:.9g}')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp:
        audit(Path(tmp) / 'recomputed')
