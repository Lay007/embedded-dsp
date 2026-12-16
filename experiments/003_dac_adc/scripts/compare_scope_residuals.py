"""Compare late-window residual distributions and spectra without acceptance changes."""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
import statistics

from diagnose_scope import metrics, write_csv, write_json


def quantile(values, probability):
    ordered = sorted(values)
    position = (len(ordered) - 1) * probability
    low = math.floor(position)
    high = math.ceil(position)
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


def read_csv(path):
    with path.open(encoding='utf-8') as stream:
        return list(csv.DictReader(stream))


def compare_residuals(inputs, output, plots=False):
    output.mkdir(parents=True, exist_ok=False)
    entries, aggregate = [], []
    source_hashes = {}
    histograms, spectra = {}, {}
    for folder in inputs:
        stage = json.loads((folder / 'stage.json').read_bytes())
        name = stage['stage']
        if name in histograms:
            raise ValueError('Duplicate stage')
        histograms[name], spectra[name] = {}, {}
        for run in stage['runs']:
            directory = folder / run['directory']
            manifest = json.loads((directory / 'run.json').read_bytes())
            for filename, digest in manifest['artifact_sha256'].items():
                path = directory / filename
                if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
                    raise ValueError(f'Artifact hash mismatch: {directory.name}/{filename}')
            diagnostic_path = directory / 'diagnostic.json'
            diagnostic = json.loads(diagnostic_path.read_bytes())
            if diagnostic['evidence_level'] != 'TARGET' or diagnostic['extraction_issues']:
                raise ValueError('Comparison requires intact TARGET cases; retain failed acceptance separately')
            for filename in ('run.json', 'diagnostic.json'):
                source_hashes[f'{name}/{run["directory"]}/{filename}'] = hashlib.sha256((directory / filename).read_bytes()).hexdigest()
            for case in diagnostic['cases']:
                case_name = case['case']
                rows = read_csv(directory / f'{case_name}_residual.csv')
                selected = [float(row['residual_codes']) for row in rows
                            if 1024 <= int(row['sample']) < 4096 and row['residual_codes'] != '']
                if len(selected) != 3072:
                    raise ValueError('Expected the same complete 3072-sample late window')
                spec_info = case['spectra']['analysis']
                if (spec_info['first_sample'], spec_info['stop_sample'], spec_info['fft_samples'],
                        spec_info['nominal_rate_hz']) != (1024, 4096, 4096, 48000):
                    raise ValueError('Spectrum configurations differ')
                spec = read_csv(directory / f'{case_name}_spectrum_analysis.csv')
                if len(spec) != 2049:
                    raise ValueError('Incomplete spectrum')
                amplitudes = [float(row['amplitude_codes']) for row in spec]
                late = metrics(selected)
                entry = dict(stage=name, repetition=run['repetition'], case=case_name,
                             original_run_status=run['status'], late_window=late,
                             quantiles_codes={str(q): quantile(selected, q) for q in (0.01, 0.05, 0.5, 0.95, 0.99)},
                             abs_p95_codes=quantile(list(map(abs, selected)), 0.95),
                             abs_p99_codes=quantile(list(map(abs, selected)), 0.99),
                             spectrum_largest_bins=spec_info['largest_bins'])
                entries.append(entry)
                if run['repetition'] > 1:
                    counts = {}
                    for value in selected:
                        key = math.floor(value)
                        counts[key] = counts.get(key, 0) + 1
                    histograms[name].setdefault(case_name, []).append({k: v / len(selected) for k, v in counts.items()})
                    spectra[name].setdefault(case_name, []).append(amplitudes)
        for case_name in ('step', 'tone_1k', 'two_tone'):
            for group in ('first', 'subsequent'):
                chosen = [entry for entry in entries if entry['stage'] == name and entry['case'] == case_name and
                          ((entry['repetition'] == 1) if group == 'first' else (entry['repetition'] > 1))]
                if not chosen:
                    continue
                values = {key: [entry['late_window'][key] for entry in chosen]
                          for key in ('rms_codes', 'std_codes', 'minimum_codes', 'maximum_codes')}
                values.update({key: [entry[key] for entry in chosen] for key in ('abs_p95_codes', 'abs_p99_codes')})
                aggregate.append(dict(stage=name, case=case_name, group=group, runs=len(chosen),
                                      metrics={key: dict(minimum=min(v), median=statistics.median(v), maximum=max(v))
                                               for key, v in values.items()}))
    for case_name in ('step', 'tone_1k', 'two_tone'):
        all_bins = [k for stage in histograms.values() for hist in stage.get(case_name, []) for k in hist]
        if not all_bins:
            continue
        names = [name for name in histograms if case_name in histograms[name]]
        write_csv(output / f'{case_name}_histogram_median.csv', ['lower_codes', 'upper_exclusive_codes', *names],
                  [(k, k + 1, *(statistics.median(h.get(k, 0) for h in histograms[name][case_name]) for name in names))
                   for k in range(min(all_bins), max(all_bins) + 1)])
        write_csv(output / f'{case_name}_spectrum_median.csv', ['frequency_hz_nominal', *names],
                  [(k * 48000 / 4096, *(statistics.median(s[k] for s in spectra[name][case_name]) for name in names))
                   for k in range(2049)])
    result = dict(window=dict(start=1024, stop=4096, samples=3072),
                  method='Per-run late residual at unchanged full-record fit; linear-interpolated quantiles; pointwise medians across repetitions 2..5, no sample pooling',
                  spectrum='Existing mean-removed symmetric Hann one-sided peak amplitude, FFT=4096, nominal Fs=48000; medians are descriptive, not a pooled physical spectrum',
                  source_diagnostic_sha256=source_hashes,
                  analysis_script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                  runs=entries, groups=aggregate,
                  limits='Diagnostic comparison only; no changed acceptance, independence, significance, calibrated noise or causal claim')
    write_json(output / 'residual_comparison.json', result)
    if plots:
        plot_comparison(output)
    write_json(output / 'manifest.json', dict(source_sha256=source_hashes,
               artifact_sha256={p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                                for p in sorted(output.iterdir()) if p.is_file()}))
    return result


def plot_comparison(output):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(3, 2, figsize=(13, 10), constrained_layout=True)
    for row, case in enumerate(('step', 'tone_1k', 'two_tone')):
        histogram = read_csv(output / f'{case}_histogram_median.csv')
        spectrum = read_csv(output / f'{case}_spectrum_median.csv')
        names = list(histogram[0])[2:]
        for name in names:
            axes[row, 0].step([float(r['lower_codes']) for r in histogram],
                              [float(r[name]) for r in histogram], where='post', label=name, linewidth=0.8)
            axes[row, 1].semilogy([float(r['frequency_hz_nominal']) for r in spectrum],
                                  [max(float(r[name]), 1e-12) for r in spectrum], label=name, linewidth=0.7)
        axes[row, 0].set(title=case, xlabel='Late residual bin, codes', ylabel='Median bin fraction')
        axes[row, 1].set(title=case, xlabel='Nominal frequency, Hz', ylabel='Median peak amplitude, codes')
        axes[row, 0].legend(fontsize=8)
        axes[row, 1].legend(fontsize=8)
    fig.suptitle('TARGET residual comparison: late window, repetitions 2..5')
    fig.savefig(output / 'residual_comparison.png', dpi=150)
    plt.close(fig)
    write_json(output / 'plot_versions.json', dict(matplotlib=matplotlib.__version__))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--stages', type=Path, nargs='+', required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--plots', action='store_true')
    args = parser.parse_args()
    compare_residuals(args.stages, args.output, args.plots)


if __name__ == '__main__':
    main()
