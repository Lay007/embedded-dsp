"""Capture one operator-confirmed DSO-TC3 stage repeatedly, without Flash writes."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import platform
import statistics
import subprocess
import time

from analyze_loopback import ROOT
from diagnose_scope import diagnose, plot_diagnostics, write_csv, write_json

STAGES = ('no_probe_before', 'ground_only', 'probe_battery', 'no_probe_after')
INSTRUCTIONS = {
    'no_probe_before': 'Disconnect board USB. Keep CN7-17 / D24 (PA4) -> CN10-29 / D32 (PA0). '
                       'Remove both DSO-TC3 tip and ground from the board; insulate the free tip. Reconnect ST-LINK CN1 USB.',
    'ground_only': 'Disconnect board USB. Keep D24 -> D32. Connect ONLY DSO-TC3 ground to CN10-27 / GND. '
                   'Leave the tip disconnected and insulated. Use instrument battery with no USB/charger. Reconnect ST-LINK CN1 USB.',
    'probe_battery': 'Disconnect board USB. Keep D24 -> D32 and DSO-TC3 ground at CN10-27 / GND. '
                     'Connect the tip to CN7-17 / D24. Confirm instrument battery with no USB/charger. Reconnect ST-LINK CN1 USB.',
    'no_probe_after': 'Disconnect board USB. Keep D24 -> D32. Remove the tip from D24 and ground from CN10-27. '
                      'Insulate the free tip. Keep the scope on battery, without USB/charger, in the same position '
                      'and with the same settings. Reconnect ST-LINK CN1 USB.',
}


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def provenance():
    patterns = ['experiments/003_dac_adc/scripts/*.py', 'experiments/003_dac_adc/src/*.[ch]',
                'experiments/003_dac_adc/contract.json', 'experiments/003_dac_adc/scope_plan*.md',
                'experiments/001_fir/scripts/analyze.py', 'tests/vectors/003_dac_adc/*',
                'tests/vectors/001_fir/*']
    hashes = {p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
              for pattern in patterns for p in sorted(ROOT.glob(pattern)) if p.is_file()}
    return dict(base_commit=subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
                dirty=bool(subprocess.check_output(['git', 'status', '--porcelain'], cwd=ROOT)),
                source_sha256=hashes, firmware_verification='Not read back; identity limited to existing UART reports',
                python_version=platform.python_version(),
                flash_modified=False)


def validate_connection(stage, connection):
    expected = dict(loopback='CN7-17/D24/PA4 -> CN10-29/D32/PA0', board_power='ST-LINK CN1 USB',
                    ground=('CN10-27/GND' if stage in ('ground_only', 'probe_battery') else 'disconnected'),
                    tip=('CN7-17/D24/PA4' if stage == 'probe_battery' else 'disconnected'))
    if connection.get('stage') != stage or connection.get('operator_confirmed') is not True:
        raise ValueError('Stage and explicit operator confirmation required')
    if any(connection.get(key) != value for key, value in expected.items()):
        raise ValueError(f'Connection must match {expected}')
    if connection.get('power_cycled_before_stage') is not True:
        raise ValueError('Record the required board power cycle before this stage')
    if stage != 'no_probe_before' and (connection.get('scope_power') != 'battery' or
                                       connection.get('scope_usb_connected') is not False):
        raise ValueError('Stages B, C and A2 require confirmed battery power without USB/charging')
    if not isinstance(connection.get('actual_scope_settings'), dict):
        raise ValueError('Record actual_scope_settings; use null values for unknown settings')
    if not connection.get('confirmation_note'):
        raise ValueError('Record the operator confirmation in confirmation_note')


def capture(port_name, destination, timeout=120):
    """Flush every serial read to disk, including bytes preceding a valid session."""
    import serial
    pending = bytearray()
    deadline = time.monotonic() + timeout
    with (destination / 'uart.ndjson').open('xb') as stream:
        with serial.Serial(port_name, 115200, timeout=0.5) as port:
            # Retain pre-existing bytes too: ambiguous/stale sessions must fail validation.
            port.write(b'R')
            port.flush()
            while time.monotonic() < deadline:
                chunk = port.read(port.in_waiting or 1)
                stream.write(chunk)
                stream.flush()
                pending.extend(chunk)
                while b'\n' in pending:
                    line, _, rest = pending.partition(b'\n')
                    pending = bytearray(rest)
                    try:
                        record = json.loads(line)
                    except (ValueError, UnicodeError):
                        continue
                    if isinstance(record, dict) and record.get('type') == 'end':
                        return
    raise ValueError('Capture timed out; all received bytes retained')


def run_stage(port, output, stage, connection, repeats=5, plots=False, delay=1):
    validate_connection(stage, connection)
    if repeats < 1 or delay < 0:
        raise ValueError('Positive repeat count and nonnegative delay required')
    output.mkdir(parents=True, exist_ok=False)
    write_json(output / 'connection.json', connection)
    stage_info = dict(stage=stage, started_utc=utc_now(), planned_repeats=repeats,
                      instruction=INSTRUCTIONS[stage], connection=connection, provenance=provenance(), runs=[])
    write_json(output / 'stage.json', stage_info)
    interrupted = False
    for index in range(1, repeats + 1):
        folder = output / f'run-{index:03d}'
        folder.mkdir(exist_ok=False)
        run = dict(repetition=index, stage=stage, started_utc=utc_now(), connection=connection,
                   provenance=stage_info['provenance'], status='IN_PROGRESS')
        write_json(folder / 'run.json', run)
        print(f'{stage} {index}/{repeats}: capturing existing UART R session', flush=True)
        try:
            capture(port, folder)
        except KeyboardInterrupt:
            run['capture_error'] = 'Operator interruption'
            interrupted = True
        except Exception as error:
            run['capture_error'] = f'{type(error).__name__}: {error}'
        raw_path = folder / 'uart.ndjson'
        raw = raw_path.read_bytes() if raw_path.exists() else b''
        if not raw_path.exists():
            raw_path.write_bytes(raw)
        try:
            diagnostic = diagnose(raw, folder)
            run['status'] = diagnostic['original_acceptance']['status']
            if run.get('capture_error'):
                run['status'] = 'FAIL'
            run['evidence_level'] = diagnostic['evidence_level']
            if diagnostic['evidence_level'] != 'TARGET':
                run.update(status='FAIL', evidence_error='Live series requires TARGET evidence')
            if plots:
                try:
                    plot_diagnostics(folder, diagnostic)
                except Exception as error:
                    run['plot_error'] = f'{type(error).__name__}: {error}'
        except Exception as error:
            run.update(status='FAIL', diagnostic_error=f'{type(error).__name__}: {error}')
        finally:
            run.update(completed_utc=utc_now(), raw_sha256=hashlib.sha256(raw).hexdigest())
            run['artifact_sha256'] = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                                      for p in sorted(folder.iterdir()) if p.is_file() and p.name != 'run.json'}
            write_json(folder / 'run.json', run)
            stage_info['runs'].append(dict(repetition=index, status=run['status'], directory=folder.name,
                                           capture_error=run.get('capture_error')))
            write_json(output / 'stage.json', stage_info)
        print(f"{stage} {index}/{repeats}: {run.get('evidence_level', 'UNKNOWN')} {run['status']}", flush=True)
        if interrupted:
            break
        if index < repeats:
            time.sleep(delay)
    stage_info.update(completed_utc=utc_now(), interrupted=interrupted)
    write_json(output / 'stage.json', stage_info)
    return stage_info


def compare(inputs, output):
    output.mkdir(parents=True, exist_ok=False)
    stages, rows, excluded = [], [], []
    for folder in inputs:
        info = json.loads((folder / 'stage.json').read_bytes())
        if info['stage'] in [s['stage'] for s in stages]:
            raise ValueError('Duplicate stages; compare one ordered A/B/C/A cycle at a time')
        if info['stage'] not in STAGES:
            raise ValueError('Unknown stage')
        validate_connection(info['stage'], info['connection'])
        data = []
        for run in info['runs']:
            run_folder = folder / run['directory']
            path = run_folder / 'diagnostic.json'
            if not path.exists():
                excluded.append(dict(stage=info['stage'], repetition=run['repetition'], reason='No diagnostic file'))
                continue
            result = json.loads(path.read_bytes())
            if result['evidence_level'] != 'TARGET':
                excluded.append(dict(stage=info['stage'], repetition=run['repetition'], reason='Not TARGET evidence'))
                continue
            if (result['extraction_issues'] or
                    [c['case'] for c in result['cases']] != ['step', 'tone_1k', 'two_tone']):
                excluded.append(dict(stage=info['stage'], repetition=run['repetition'], reason='Incomplete TARGET cases'))
                continue
            for case in result['cases']:
                entry = dict(stage=info['stage'], repetition=run['repetition'], status=run['status'],
                             case=case['case'], rms_codes=case['residual']['rms_codes'],
                             rms_without_first=case['rms_excluding_sample0']['rms_codes'],
                             analysis_rms_codes=next(w['metrics']['rms_codes'] for w in case['windows']
                                                     if w['start'] == 1024 and w['stop'] == 4096),
                             max_abs_codes=case['residual']['max_abs_codes'],
                             first_adc=case['first_sample']['adc_code'],
                             first_residual=case['first_sample']['fitted_residual_codes'],
                             first_square_fraction=case['first_sample']['fraction_squared_residual'])
                data.append(entry)
                rows.append(list(entry.values()))
        groups = []
        for name in ('step', 'tone_1k', 'two_tone'):
            for group, selected in [('all', data), ('first', [d for d in data if d['repetition'] == 1]),
                                     ('subsequent', [d for d in data if d['repetition'] > 1])]:
                values = [d for d in selected if d['case'] == name]
                if not values:
                    continue
                aggregate = {key: dict(minimum=min(v[key] for v in values),
                                       median=statistics.median([v[key] for v in values]),
                                       maximum=max(v[key] for v in values))
                             for key in ('rms_codes', 'rms_without_first', 'analysis_rms_codes',
                                         'max_abs_codes', 'first_adc', 'first_square_fraction')}
                groups.append(dict(case=name, group=group, count=len(values), metrics=aggregate))
        stages.append(dict(stage=info['stage'], started_utc=info['started_utc'], connection=info['connection'],
                           planned_repeats=info['planned_repeats'], completed_repeats=len(info['runs']),
                           complete=(info.get('interrupted') is False and 'completed_utc' in info and
                                     [r['repetition'] for r in info['runs']] == list(range(1, 6)) and
                                     [r['directory'] for r in info['runs']] == [f'run-{i:03d}' for i in range(1, 6)]),
                           failed_runs=sum(r['status'] != 'PASS' for r in info['runs']), groups=groups))
    observed = [s['stage'] for s in stages]
    ordered = (observed == list(STAGES) and
               [s['started_utc'] for s in stages] == sorted(s['started_utc'] for s in stages) and
               not excluded and all(s['complete'] and s['planned_repeats'] == 5 for s in stages))
    result = dict(stages=stages, complete_ordered_cycle=ordered,
                  pending_stages=[s for s in STAGES if s not in observed], excluded=excluded,
                  limits='Repeated finite bursts, not independent samples; assess power-cycle startup and drift; no causal or calibrated noise claim')
    write_json(output / 'comparison.json', result)
    write_csv(output / 'comparison.csv', ['stage', 'repetition', 'status', 'case', 'rms_codes', 'rms_without_first',
                                         'analysis_rms_codes', 'max_abs_codes', 'first_adc',
                                         'first_residual', 'first_square_fraction'], rows)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    stage = sub.add_parser('capture')
    stage.add_argument('--port', required=True)
    stage.add_argument('--stage', choices=STAGES, required=True)
    stage.add_argument('--connection', type=Path, required=True)
    stage.add_argument('--output', type=Path, required=True)
    stage.add_argument('--repeats', type=int, default=5)
    stage.add_argument('--plots', action='store_true')
    stage.add_argument('--confirmed-connection', choices=STAGES,
                       help='Use only after receiving explicit operator confirmation for this exact stage')
    comparison = sub.add_parser('compare')
    comparison.add_argument('--stages', nargs='+', type=Path, required=True)
    comparison.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.command == 'compare':
        compare(args.stages, args.output)
        return
    print(INSTRUCTIONS[args.stage], flush=True)
    if args.confirmed_connection != args.stage and input(f'Type {args.stage} after checking the physical connection: ').strip() != args.stage:
        raise SystemExit('Connection not confirmed; no acquisition started')
    connection = json.loads(args.connection.read_bytes())
    info = run_stage(args.port, args.output, args.stage, connection, args.repeats, args.plots)
    if any(run['status'] != 'PASS' for run in info['runs']) or info['interrupted']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
