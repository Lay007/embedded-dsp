"""Reproduce the four-stage study and export residual power, PSD and publication figures."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import platform
import statistics

from analyze_loopback import CONTRACT
from compare_scope_residuals import quantile, read_csv
from diagnose_scope import diagnose, fft, metrics, write_csv, write_json
from repeat_scope import STAGES, validate_connection

CASES = ('step', 'tone_1k', 'two_tone')
ALIASES = dict(zip(STAGES, ('A', 'B', 'C', 'A2')))


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def power_metrics(values):
    result = metrics(values)
    result['power_codes2'] = math.fsum(v * v for v in values) / len(values)
    result['abs_p95_codes'] = quantile(list(map(abs, values)), 0.95)
    result['abs_p99_codes'] = quantile(list(map(abs, values)), 0.99)
    result['quantiles_codes'] = {str(q): quantile(values, q) for q in (0.01, 0.05, 0.5, 0.95, 0.99)}
    return result


def power_change(to_power, from_power):
    if to_power <= 0 or from_power <= 0:
        raise ValueError('Positive powers required for dB comparison')
    to_rms, from_rms = math.sqrt(to_power), math.sqrt(from_power)
    return dict(rms_to_codes=to_rms, rms_from_codes=from_rms,
                power_to_codes2=to_power, power_from_codes2=from_power,
                rms_difference_codes=to_rms - from_rms, power_difference_codes2=to_power - from_power,
                rms_ratio=to_rms / from_rms, power_ratio=to_power / from_power,
                rms_change_db=20 * math.log10(to_rms / from_rms),
                power_change_db=10 * math.log10(to_power / from_power))


def periodogram(values, rate=48000):
    if len(values) < 3 or rate <= 0:
        raise ValueError('At least three samples and positive sample rate required')
    size = 1 << (len(values) - 1).bit_length()
    mean = statistics.mean(values)
    window = [0.5 - 0.5 * math.cos(2 * math.pi * n / (len(values) - 1)) for n in range(len(values))]
    energy = math.fsum(w * w for w in window)
    weighted = [(v - mean) * w for v, w in zip(values, window)]
    transformed = fft(weighted + [0] * (size - len(values)))
    psd = [abs(transformed[k])**2 * (1 if k in (0, size // 2) else 2) / (rate * energy)
           for k in range(size // 2 + 1)]
    integrated = math.fsum(psd) * rate / size
    expected = math.fsum(v * v for v in weighted) / energy
    error = abs(integrated - expected) / max(expected, 1e-300)
    if error > 1e-10:
        raise ValueError('Periodogram Parseval check failed')
    return psd, dict(samples=len(values), fft_samples=size, nominal_rate_hz=rate,
                     bin_spacing_hz_nominal=rate / size, window='symmetric Hann',
                     mean_removed_codes=mean, window_energy=energy,
                     integrated_power_codes2=integrated, window_weighted_power_codes2=expected,
                     parseval_relative_error=error, units='code^2/nominal Hz')


CSV_FILES = {f'{case}_{suffix}.csv' for case in CASES
             for suffix in ('residual', 'startup', 'histogram', 'spectrum_full', 'spectrum_analysis')}
NUMERIC_FILES = CSV_FILES | {'diagnostic.json'}


def timestamp(value):
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None or parsed.utcoffset().total_seconds():
        raise ValueError('UTC timestamps required')
    return parsed


def load_stage(folder, replay_dir=None, checks=None):
    info = json.loads((folder / 'stage.json').read_bytes())
    name = info['stage']
    validate_connection(name, info['connection'])
    directories = [f'run-{i:03d}' for i in range(1, 6)]
    if (info['planned_repeats'] != 5 or [r['repetition'] for r in info['runs']] != list(range(1, 6)) or
            [r['directory'] for r in info['runs']] != directories or
            sorted(p.name for p in folder.glob('run-*')) != directories or
            info.get('interrupted') is not False or 'completed_utc' not in info):
        raise ValueError('Require five distinct completed attempts in each stage')
    if json.loads((folder / 'connection.json').read_bytes()) != info['connection']:
        raise ValueError('Inconsistent stage connection')
    previous = timestamp(info['started_utc'])
    records = []
    hashes = {f'{name}/stage.json': sha256(folder / 'stage.json')}
    for run in info['runs']:
        directory = folder / run['directory']
        manifest = json.loads((directory / 'run.json').read_bytes())
        if (manifest['connection'] != info['connection'] or manifest['stage'] != name or
                manifest['status'] != run['status'] or manifest['repetition'] != run['repetition'] or
                manifest['provenance'] != info['provenance'] or manifest['evidence_level'] != 'TARGET' or
                manifest.get('capture_error') != run['capture_error']):
            raise ValueError('Run connection differs from stage metadata')
        started, ended = timestamp(manifest['started_utc']), timestamp(manifest['completed_utc'])
        if not previous <= started < ended <= timestamp(info['completed_utc']):
            raise ValueError('Inconsistent run chronology')
        previous = ended
        expected = manifest['artifact_sha256']
        if not NUMERIC_FILES | {'uart.ndjson'} <= expected.keys():
            raise ValueError('Incomplete run hash inventory')
        for filename, digest in expected.items():
            # Compact checkouts retain all hashes, but regenerate CSVs and omit most renders.
            if (replay_dir and filename in CSV_FILES | {f'{c}.png' for c in CASES}
                    and not (directory / filename).exists()):
                continue
            if sha256(directory / filename) != digest:
                raise ValueError(f'Artifact hash mismatch: {name}/{run["directory"]}/{filename}')
        raw_path = directory / 'uart.ndjson'
        diagnostic = json.loads((directory / 'diagnostic.json').read_bytes())
        if (diagnostic['evidence_level'] != 'TARGET' or diagnostic['extraction_issues'] or
                tuple(c['case'] for c in diagnostic['cases']) != CASES):
            raise ValueError('Incomplete or non-TARGET case diagnostics; no silent exclusion permitted')
        if sha256(raw_path) != manifest['raw_sha256'] or sha256(raw_path) != diagnostic['raw_sha256']:
            raise ValueError('Raw capture hash mismatch')
        status = 'FAIL' if run['capture_error'] else diagnostic['original_acceptance']['status']
        if status != run['status'] or status not in ('PASS', 'FAIL'):
            raise ValueError('Inconsistent original acceptance')
        source = directory
        if replay_dir:
            source = replay_dir / name / directory.name
            regenerated = diagnose(raw_path.read_bytes(), source)
            if (regenerated['original_acceptance']['status'] != diagnostic['original_acceptance']['status']
                    or regenerated['evidence_level'] != 'TARGET' or regenerated['extraction_issues']):
                raise ValueError('Replayed acceptance or evidence mismatch')
            files = {p.name for p in source.iterdir()}
            if files != NUMERIC_FILES:
                raise ValueError('Incomplete replay inventory')
            mismatches = sorted(f for f in files if sha256(source / f) != expected[f])
            if any(f != 'diagnostic.json' and '_spectrum_' not in f for f in mismatches):
                raise ValueError('Replayed time-domain data differ')
            checks.append(dict(stage=name, run=directory.name, files=len(files), mismatches=mismatches))
        for filename in ('run.json', 'diagnostic.json', 'uart.ndjson'):
            hashes[f'{name}/{run["directory"]}/{filename}'] = sha256(directory / filename)
        for case in diagnostic['cases']:
            rows = read_csv(source / f'{case["case"]}_residual.csv')
            if ([int(r['sample']) for r in rows] != list(range(4096)) or
                    any(r['residual_codes'] == '' for r in rows)):
                raise ValueError('Complete aligned residual records required')
            records.append(dict(stage=name, repetition=run['repetition'], case=case['case'],
                                status=run['status'], diagnostic=case, rows=rows, directory=directory))
    return info, records, hashes


def summarize_group(selected, window):
    values = [r[window] for r in selected]
    power = statistics.median(v['power_codes2'] for v in values)
    return dict(runs=len(values), median_power_codes2=power, power_equivalent_rms_codes=math.sqrt(power),
                median_rms_codes=statistics.median(v['rms_codes'] for v in values),
                minimum_rms_codes=min(v['rms_codes'] for v in values),
                maximum_rms_codes=max(v['rms_codes'] for v in values),
                minimum_power_codes2=min(v['power_codes2'] for v in values),
                maximum_power_codes2=max(v['power_codes2'] for v in values),
                median_abs_p95_codes=statistics.median(v['abs_p95_codes'] for v in values),
                median_abs_p99_codes=statistics.median(v['abs_p99_codes'] for v in values))


def finalize(inputs, output, plots=False, replay=False, regenerate=False):
    if [json.loads((p / 'stage.json').read_bytes())['stage'] for p in inputs] != list(STAGES):
        raise ValueError('Require all four stages in A/B/C/A2 order')
    output.mkdir(parents=True, exist_ok=False)
    all_records, stages, hashes = [], [], {}
    checks = []
    replay_dir = output / 'replay' if replay or regenerate else None
    for folder in inputs:
        info, records, source_hashes = load_stage(folder, replay_dir, checks)
        stages.append(info)
        all_records.extend(records)
        hashes.update(source_hashes)
    if any(timestamp(a['completed_utc']) > timestamp(b['started_utc']) for a, b in zip(stages, stages[1:])):
        raise ValueError('Stage timestamps do not follow capture order')
    runs, psds, histograms = [], {}, {}
    for record in all_records:
        name, repetition, case = record['stage'], record['repetition'], record['case']
        residual = [float(row['residual_codes']) for row in record['rows']]
        late = residual[1024:4096]
        density, psd_info = periodogram(late)
        key = (name, case)
        if repetition > 1:
            psds.setdefault(key, []).append(density)
            counts = {}
            for value in late:
                index = math.floor(value)
                counts[index] = counts.get(index, 0) + 1
            histograms.setdefault(key, []).append({k: v / len(late) for k, v in counts.items()})
        prefix = f'{ALIASES[name]}_run-{repetition:03d}_{case}'
        write_csv(output / f'{prefix}_psd.csv', ['frequency_hz_nominal', 'psd_codes2_per_hz'],
                  [(k * 48000 / 4096, value) for k, value in enumerate(density)])
        runs.append(dict(stage=name, alias=ALIASES[name], repetition=repetition, case=case,
                         original_status=record['status'], full=power_metrics(residual), late=power_metrics(late),
                         first_sample=record['diagnostic']['first_sample'], psd=psd_info,
                         numerical_fir=record['diagnostic']['numerical_fir'],
                         startup_adc=[int(row['adc_code']) for row in record['rows'][:64]]))
    groups, lookup = [], {}
    for name in STAGES:
        for case in CASES:
            for group in ('first', 'subsequent'):
                selected = [r for r in runs if r['stage'] == name and r['case'] == case and
                            (r['repetition'] == 1 if group == 'first' else r['repetition'] > 1)]
                result = dict(stage=name, alias=ALIASES[name], case=case, group=group,
                              full=summarize_group(selected, 'full'), late=summarize_group(selected, 'late'))
                groups.append(result)
                lookup[name, case, group] = result
    changes = []
    for to_name, from_name in ((STAGES[2], STAGES[0]), (STAGES[2], STAGES[1]), (STAGES[3], STAGES[2]),
                               (STAGES[3], STAGES[0]), (STAGES[3], STAGES[1])):
        for case in CASES:
            for window in ('full', 'late'):
                to_group = lookup[to_name, case, 'subsequent'][window]
                from_group = lookup[from_name, case, 'subsequent'][window]
                changes.append(dict(comparison=f'{ALIASES[to_name]}/{ALIASES[from_name]}', case=case, window=window,
                                    **power_change(to_group['median_power_codes2'], from_group['median_power_codes2'])))
    for case in CASES:
        mean_psds = {ALIASES[name]: [statistics.mean(values) for values in zip(*psds[name, case])]
                     for name in STAGES}
        write_csv(output / f'{case}_psd_mean.csv', ['frequency_hz_nominal', *mean_psds],
                  [(k * 48000 / 4096, *(curve[k] for curve in mean_psds.values())) for k in range(2049)])
        bins = [index for name in STAGES for hist in histograms[name, case] for index in hist]
        write_csv(output / f'{case}_histogram_mean.csv', ['lower_codes', 'upper_exclusive_codes', 'A', 'B', 'C', 'A2'],
                  [(k, k + 1, *(statistics.mean(hist.get(k, 0) for hist in histograms[name, case]) for name in STAGES))
                   for k in range(min(bins), max(bins) + 1)])
    write_csv(output / 'power_changes.csv', list(changes[0]), [list(row.values()) for row in changes])
    write_csv(output / 'run_power.csv', ['stage', 'alias', 'repetition', 'case', 'status', 'full_rms_codes', 'full_power_codes2',
                                        'late_rms_codes', 'late_power_codes2', 'first_adc', 'first_residual_codes'],
              [(r['stage'], r['alias'], r['repetition'], r['case'], r['original_status'], r['full']['rms_codes'],
                r['full']['power_codes2'], r['late']['rms_codes'], r['late']['power_codes2'],
                r['first_sample']['adc_code'], r['first_sample']['fitted_residual_codes']) for r in runs])
    result = dict(definitions='scope_analysis.md', stages=[dict(stage=s['stage'], started_utc=s['started_utc'],
                  completed_utc=s['completed_utc'], connection=s['connection']) for s in stages], runs=runs, groups=groups,
                  changes=changes, capture_runs=20, case_records=len(runs),
                  failed_runs={s['stage']: sum(r['status'] != 'PASS' for r in s['runs']) for s in stages},
                  max_parseval_relative_error=max(r['psd']['parseval_relative_error'] for r in runs),
                  limits='Nominal code units, no calibrated physical noise or causal mechanism; one ordered cycle; first runs separate')
    if replay_dir:
        report = dict(runs=len(checks), files=sum(c['files'] for c in checks),
                      passed=not any(c['mismatches'] for c in checks), checks=checks,
                      scope='Byte comparison of recomputed diagnostic JSON and CSV; rendered figure bytes are not required to match')
        write_json(replay_dir / 'reproduction.json', report)
        if not report['passed']:
            if replay:
                raise ValueError('Byte mismatch. See reproduction.json. Use --regenerate for cross-host analysis.')
            print('Byte mismatch in diagnostic JSON or amplitude spectra. See reproduction.json and run the numerical audit.')
        result['reproduction'] = report
    write_json(output / 'final_analysis.json', result)
    if plots:
        plot_publication(output, result)
    for name in ('finalize_scope_study.py', 'diagnose_scope.py', 'analyze_loopback.py', 'compare_scope_residuals.py', 'repeat_scope.py'):
        hashes[f'scripts/{name}'] = sha256(Path(__file__).with_name(name))
    hashes['contract.json'] = sha256(CONTRACT)
    for path in (CONTRACT.parent / 'scope_analysis.md', CONTRACT.parent / 'scope_analysis_RU.md'):
        hashes[path.name] = sha256(path)
    write_json(output / 'manifest.json', dict(created_utc=datetime.now(timezone.utc).isoformat(),
               python_version=platform.python_version(), source_sha256=hashes,
               artifact_sha256={p.relative_to(output).as_posix(): sha256(p) for p in sorted(output.rglob('*')) if p.is_file()}))
    return result


def plot_publication(output, result):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt

    colors = dict(A='#0072B2', B='#009E73', C='#D55E00', A2='#CC79A7')
    styles = dict(A='-', B='--', C='-', A2=':')
    def export(fig, name):
        for suffix in ('png', 'svg', 'pdf'):
            fig.savefig(output / f'{name}.{suffix}', dpi=300, metadata={'Creator': 'embedded-dsp'})
        plt.close(fig)

    with plt.rc_context({'font.size': 10, 'svg.fonttype': 'none', 'axes.spines.top': False,
                         'axes.spines.right': False, 'pdf.fonttype': 42}):
        fig, axes = plt.subplots(1, 2, figsize=(12, 4), constrained_layout=True)
        labels = dict(step='Step', tone_1k='1 kHz', two_tone='Two tones')
        for case, color, marker, shift in zip(CASES, ('#0072B2', '#D55E00', '#009E73'), ('o', 's', '^'), (-0.12, 0, 0.12)):
            records = [r for r in result['runs'] if r['case'] == case]
            x = [list(STAGES).index(r['stage']) * 5 + r['repetition'] for r in records]
            axes[0].plot(x, [r['full']['rms_codes'] for r in records], marker=marker, color=color, label=labels[case], markersize=4)
            for r, position in zip(records, x):
                if r['repetition'] == 1:
                    axes[0].scatter(position, r['full']['rms_codes'], s=80, facecolors='none', edgecolors='black', zorder=5)
            base = next(g for g in result['groups'] if g['alias'] == 'A' and g['case'] == case and g['group'] == 'subsequent')['late']['median_power_codes2']
            selected = [g for g in result['groups'] if g['case'] == case and g['group'] == 'subsequent']
            y = [10 * math.log10(g['late']['median_power_codes2'] / base) for g in selected]
            lower = [v - 10 * math.log10(g['late']['minimum_power_codes2'] / base) for g, v in zip(selected, y)]
            upper = [10 * math.log10(g['late']['maximum_power_codes2'] / base) - v for g, v in zip(selected, y)]
            axes[1].errorbar([i + shift for i in range(4)], y, linestyle='none', yerr=[lower, upper], color=color, marker=marker, label=labels[case], capsize=3)
        for boundary in (5.5, 10.5, 15.5):
            axes[0].axvline(boundary, color='0.7', linewidth=0.7)
        axes[0].axhline(32, color='0.3', linestyle='--', linewidth=0.8, label='Frozen RMS limit')
        axes[0].set(xlabel='Capture order (circled: first after power-up)', ylabel='Full-record residual RMS, codes',
                    xticks=[3, 8, 13, 18], xticklabels=['A: 1..5', 'B: 1..5', 'C: 1..5', 'A2: 1..5'])
        axes[1].axhline(0, color='0.7', linewidth=0.7)
        axes[1].set(xlabel='Stage, repetitions 2..5 (bars: observed min/max)', ylabel='Late residual power relative to A, dB',
                    xticks=range(4), xticklabels=['A', 'B', 'C', 'A2'])
        for ax in axes:
            ax.legend(fontsize=8)
        export(fig, 'rms_power')

        fig, axes = plt.subplots(3, 2, figsize=(12, 10), constrained_layout=True)
        for row, case in enumerate(CASES):
            hist = read_csv(output / f'{case}_histogram_mean.csv')
            psd = read_csv(output / f'{case}_psd_mean.csv')
            for alias in ('A', 'B', 'C', 'A2'):
                edges = [int(r['lower_codes']) for r in hist] + [int(hist[-1]['upper_exclusive_codes'])]
                axes[row, 0].stairs([float(r[alias]) for r in hist], edges, baseline=None,
                                    color=colors[alias], linestyle=styles[alias], label=alias, linewidth=1)
                # Average linear density for display only. Keep every FFT bin in the CSV.
                bands = [psd[i:i + 32] for i in range(0, len(psd) - 1, 32)]
                bands[-1].append(psd[-1])
                axes[row, 1].plot([statistics.mean(float(r['frequency_hz_nominal']) for r in b) / 1000 for b in bands],
                                  [10 * math.log10(max(statistics.mean(float(r[alias]) for r in b), 1e-15)) for b in bands],
                                  color=colors[alias], linestyle=styles[alias], label=alias, linewidth=1.2)
            axes[row, 0].set(title=labels[case], xlabel='Late residual bin, codes', ylabel='Mean empirical bin fraction')
            axes[row, 1].set(title=labels[case], xlabel='Nominal frequency, kHz', ylabel='Mean PSD, dB re 1 code²/Hz')
            axes[row, 0].legend(ncol=4, fontsize=8)
            axes[row, 1].legend(ncol=4, fontsize=8)
        export(fig, 'distributions_psd')

        fig, axes = plt.subplots(2, 2, figsize=(11, 6), constrained_layout=True, sharex=True, sharey=True)
        for name, ax in zip(STAGES, axes.flat):
            selected = [r for r in result['runs'] if r['stage'] == name and r['case'] == 'step']
            for r in selected[1:]:
                ax.plot(range(32), r['startup_adc'][:32], color='0.65', linewidth=0.8, alpha=0.6)
            first = selected[0]
            ax.plot(range(32), first['startup_adc'][:32], '.-', color=colors[ALIASES[name]], label='First after power-up')
            ax.axhline(1024, color='black', linestyle='--', linewidth=0.8, label='DAC command 1024')
            ax.set(title=f"{ALIASES[name]}: ADC[0]={first['first_sample']['adc_code']}", xlabel='Sample index', ylabel='ADC code')
            ax.legend(fontsize=8)
        export(fig, 'startup')
    write_json(output / 'plot_versions.json', dict(matplotlib=matplotlib.__version__,
               psd_display_floor_codes2_per_hz=1e-15, display_bins_per_band='32, last 33', formats=['PNG 300 dpi', 'SVG', 'PDF'],
               ranges='Observed min/max of four run powers, not confidence intervals'))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--stages', type=Path, nargs=4, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--plots', action='store_true')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--replay', action='store_true', help='Require byte-identical replay of all 320 files')
    mode.add_argument('--regenerate', action='store_true', help='Rebuild from UART and report host math differences')
    args = parser.parse_args()
    result = finalize(args.stages, args.output, args.plots, args.replay, args.regenerate)
    print(f"Analyzed {result['capture_runs']} captures / {result['case_records']} cases; original failures: {result['failed_runs']}")


if __name__ == '__main__':
    main()
