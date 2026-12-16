"""Record host-observed power/RESET events with the unchanged Experiment 003 firmware."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import platform
import statistics
import subprocess
import sys
import time
import zipfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'experiments/003_dac_adc/scripts'))
from diagnose_scope import diagnose, write_json  # noqa: E402

POLL = 0.05
SCHEDULE = [kind for _ in range(10) for kind in ('power', 'reset')]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sources():
    paths = [Path(__file__), *Path(__file__).parent.glob('plan*.md'),
             *ROOT.glob('experiments/003_dac_adc/src/*.[ch]'),
             *ROOT.glob('experiments/003_dac_adc/scripts/*.py'),
             ROOT / 'experiments/001_fir/scripts/analyze.py',
             ROOT / 'experiments/003_dac_adc/contract.json',
             ROOT / 'tests/vectors/003_dac_adc/stimuli.json',
             ROOT / 'tests/vectors/001_fir/vectors.json']
    return {p.relative_to(ROOT).as_posix(): digest(p) for p in sorted(set(paths))}


def connection_ok(data):
    expected = dict(operator_confirmed=True, loopback='CN7-17/D24/PA4 -> CN10-29/D32/PA0',
                    ground='disconnected', tip='disconnected', board_power='ST-LINK CN1 USB',
                    other_board_power=False)
    if any(data.get(k) != v for k, v in expected.items()) or not data.get('confirmation_note'):
        raise ValueError('Actual operator-confirmed connection and absence of other power required')


class Journal:
    def __init__(self, folder, clock=time.monotonic_ns):
        self.folder, self.clock = folder, clock
        self.start = clock()
        self.events = (folder / 'events.ndjson').open('x', encoding='utf8', newline='\n')
        self.raw = (folder / 'uart.bin').open('xb')
        self.offset = 0

    def log(self, event, **fields):
        entry = dict(event=event, utc=datetime.now(timezone.utc).isoformat(),
                     monotonic_ns=self.clock(), **fields)
        self.events.write(json.dumps(entry) + '\n')
        self.events.flush()
        return entry['monotonic_ns']

    def receive(self, data):
        offset = self.offset
        self.raw.write(data)
        self.raw.flush()
        self.offset += len(data)
        self.log('rx', offset=offset, length=len(data))
        return offset

    def close(self):
        self.raw.close()
        self.events.close()


class Observer:
    """A single open handle is retained through ready and all R commands."""
    def __init__(self, journal, port, kind, ports, opener, clock=time.monotonic, sleep=time.sleep):
        self.j, self.name, self.kind = journal, port, kind
        self.ports, self.opener, self.clock, self.sleep = ports, opener, clock, sleep
        self.handle = None
        self.visible = None
        self.absent = False
        self.absent_at = None
        self.absence_seconds = None
        self.armed = False
        self.ready = False
        self.ready_at = None
        self.gate = False
        self.pending = bytearray()
        self.line_offset = 0
        self.last_rx = clock()

    def poll(self):
        visible = self.name in self.ports()
        if visible != self.visible:
            self.j.log('port_present' if visible else 'port_absent', port=self.name)
            if self.armed and not visible:
                if self.kind == 'reset':
                    raise ValueError('Port disappeared during RESET condition')
                self.absent = True
                self.absent_at = self.clock()
            if self.armed and visible and self.absent_at is not None:
                self.absence_seconds = self.clock() - self.absent_at
                self.absent_at = None
            self.visible = visible
        if not visible:
            if self.handle:
                self.handle.close()
                self.handle = None
                self.pending.clear()
            return []
        if self.kind == 'power' and self.armed and not self.absent:
            return self.read()
        if self.handle is None:
            self.j.log('port_open_attempt', port=self.name)
            try:
                self.handle = self.opener(self.name)
                self.j.log('port_opened', port=self.name, dtr_requested=False, rts_requested=False)
                self.pending.clear()
                self.line_offset = self.j.offset
            except OSError as error:
                self.j.log('port_open_failed', error_type=type(error).__name__)
                return []
        return self.read()

    def read(self):
        if not self.handle:
            return []
        try:
            data = self.handle.read(self.handle.in_waiting or 1)
        except OSError as error:
            self.j.log('serial_error', error_type=type(error).__name__)
            self.handle.close()
            self.handle = None
            self.pending.clear()
            if self.armed and self.kind == 'reset':
                raise ValueError('Serial failure during RESET condition') from None
            return []
        if not data:
            return []
        self.last_rx = self.clock()
        offset = self.j.receive(data)
        if not self.pending:
            self.line_offset = offset
        self.pending.extend(data)
        frames = []
        while b'\n' in self.pending:
            line, _, rest = self.pending.partition(b'\n')
            first = self.line_offset
            self.line_offset += len(line) + 1
            self.pending = bytearray(rest)
            try:
                frame = json.loads(line)
            except (ValueError, UnicodeError):
                self.j.log('invalid_line', offset=first, length=len(line))
                continue
            if not isinstance(frame, dict):
                continue
            frames.append(frame)
            if frame.get('type') == 'ready':
                fresh = self.armed and (self.kind == 'reset' or self.absent)
                self.j.log('ready', offset=first, fresh=fresh, frame=frame)
                if fresh:
                    if frame != dict(type='ready', experiment=3, setup=True) or self.ready:
                        raise ValueError('Invalid or duplicate fresh ready')
                    self.ready, self.ready_at = True, self.clock()
            elif self.armed and frame.get('type') in ('begin', 'end') and not self.ready:
                raise ValueError('Unexpected acquisition before ready')
        return frames

    def arm(self, timeout=15):
        end = self.clock() + timeout
        while self.clock() < end:
            self.poll()
            if self.handle and self.clock() - self.last_rx >= 0.5:
                if self.pending:
                    raise ValueError('Incomplete pre-arm UART line')
                self.armed = True
                self.j.log('armed', kind=self.kind)
                return
            self.sleep(POLL)
        raise ValueError('Cannot arm with a quiet open port')

    def wait_ready(self, done, operator_timeout=600, ready_timeout=15):
        end = self.clock() + operator_timeout
        confirmed = None
        while self.clock() < end:
            self.poll()
            if done.exists() and confirmed is None:
                mark = json.loads(done.read_bytes())
                if mark.get('action') != 'done':
                    raise ValueError('Invalid operator marker')
                confirmed = self.clock()
                self.j.log('operator_done_received', marker=mark)
            if confirmed is not None and self.ready:
                if self.kind == 'power' and (self.absence_seconds is None or self.absence_seconds < 5):
                    raise ValueError('Observed port absence shorter than 5 seconds')
                self.j.log('ready_gate_passed')
                self.gate = True
                return
            if confirmed is not None and self.clock() - confirmed >= ready_timeout:
                raise ValueError('Fresh ready not observed after operator confirmation')
            self.sleep(POLL)
        raise ValueError('Operator action deadline exceeded')

    def command(self, folder, delay=1, timeout=120):
        if not self.gate:
            raise ValueError('Ready and operator gate required before R')
        folder.mkdir(exist_ok=False)
        end = self.clock() + delay
        while self.clock() < end:
            frames = self.poll()
            if frames:
                raise ValueError('Unexpected idle UART before R')
            self.sleep(POLL)
        if not self.handle or not self.visible:
            raise ValueError('No open port for R')
        start = self.j.offset
        self.j.log('r_write_begin', repetition=folder.name)
        if self.handle.write(b'R') != 1:
            raise ValueError('Short R write')
        self.handle.flush()
        self.j.log('r_write_complete', repetition=folder.name, stream_offset=start)
        end = self.clock() + timeout
        original_ready = self.ready_at
        while self.clock() < end:
            frames = self.poll()
            if self.ready_at != original_ready or not self.handle or not self.visible:
                raise ValueError('Connection or readiness changed during capture')
            if any(f.get('type') == 'end' for f in frames):
                self.j.raw.flush()
                raw = (self.j.folder / 'uart.bin').read_bytes()[start:self.j.offset]
                (folder / 'uart.ndjson').write_bytes(raw)
                result = diagnose(raw, folder)
                self.j.log('run_complete', repetition=folder.name,
                           status=result['original_acceptance']['status'])
                if result['evidence_level'] != 'TARGET' or result['original_acceptance']['status'] != 'PASS':
                    raise ValueError('Original TARGET acceptance failed')
                return
            self.sleep(POLL)
        raise ValueError('UART capture timeout')

    def close(self):
        if self.handle:
            self.handle.close()


def acquire(folder, kind, port, connection, runs=0):
    import serial
    from serial.tools import list_ports

    connection_ok(connection)
    folder.mkdir(parents=True, exist_ok=False)
    write_json(folder / 'connection.json', connection)
    journal = Journal(folder)
    manifest = dict(kind=kind, planned_runs=runs, status='IN_PROGRESS',
                    base_commit=subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
                    dirty=bool(subprocess.check_output(['git', 'status', '--porcelain'], cwd=ROOT)),
                    source_sha256=sources(), python=platform.python_version(), pyserial=serial.__version__,
                    poll_seconds=POLL, quiet_seconds=0.5, ready_timeout_seconds=15,
                    command_delay_seconds=1, off_seconds_min=5, connection=connection,
                    limits='Host observation only; no electrical edge or MCU-ready timestamp; no Flash readback')
    write_json(folder / 'manifest.json', manifest)
    with zipfile.ZipFile(folder / 'sources.zip', 'x', compression=zipfile.ZIP_DEFLATED) as archive:
        for name, expected in manifest['source_sha256'].items():
            if digest(ROOT / name) != expected:
                raise ValueError('Source changed during provenance recording')
            archive.write(ROOT / name, name)

    def ports():
        return [p.device for p in list_ports.comports() if (p.vid, p.pid) == (0x0483, 0x374b)]

    def opener(name):
        handle = serial.Serial(port=None, baudrate=115200, timeout=0, write_timeout=2)
        handle.dtr = False
        handle.rts = False
        handle.port = name
        handle.open()
        return handle

    observer = Observer(journal, port, kind, ports, opener)
    try:
        journal.log('started', kind=kind)
        observer.arm()
        prompt = ('Отключите USB ST-LINK CN1 минимум на 5 секунд, затем подключите CN1. '
                  'Сохраните D24/CN7-17 → D32/CN10-29, наконечник и землю DSO-TC3 отключёнными. '
                  'Не нажимайте RESET.' if kind == 'power' else
                  'USB CN1 и проводку оставьте на месте. Один раз нажмите и отпустите RESET на NUCLEO, '
                  'не пользовательскую кнопку. Не отключайте питание.')
        journal.log('operator_instruction', instruction=prompt)
        print(prompt, flush=True)
        print('ARMED. После действия сообщите о завершении. Ожидается отдельная отметка done.', flush=True)
        observer.wait_ready(folder / 'done.json')
        for i in range(1, runs + 1):
            target = folder / f'run-{i:03d}'
            try:
                observer.command(target)
            finally:
                # Preserve partial data even if diagnose was never reached.
                if target.exists() and not (target / 'uart.ndjson').exists():
                    data = (folder / 'uart.bin').read_bytes()
                    events = [json.loads(x) for x in (folder / 'events.ndjson').read_bytes().splitlines()]
                    starts = [x for x in events if x['event'] == 'r_write_complete' and x['repetition'] == target.name]
                    (target / 'uart.ndjson').write_bytes(data[starts[-1]['stream_offset']:] if starts else b'')
        manifest['status'] = 'PASS'
    except (Exception, KeyboardInterrupt) as error:
        manifest.update(status='FAIL', failure_type=type(error).__name__)
        # All generated error messages are fixed text. Serial exceptions may include identifiers.
        if type(error) is ValueError:
            manifest['reason'] = str(error)
        journal.log('failed', failure_type=type(error).__name__, reason=manifest.get('reason'))
    finally:
        observer.close()
        journal.log('finished', status=manifest['status'])
        journal.close()
        manifest['artifact_sha256'] = {p.relative_to(folder).as_posix(): digest(p)
                                       for p in sorted(folder.rglob('*')) if p.is_file() and p.name != 'manifest.json'}
        write_json(folder / 'manifest.json', manifest)
    return manifest


def prepare(folder, connection):
    connection_ok(connection)
    folder.mkdir(parents=True, exist_ok=False)
    write_json(folder / 'schedule.json', dict(status='PLANNED', connection=connection,
               event_order=SCHEDULE, runs_per_event=3, captures=60, source_sha256=sources(),
               requires='Pilot review and explicit operator authorization before main execution'))


def summarize(folders):
    if len({p.resolve() for p in folders}) != len(folders):
        raise ValueError('Duplicate event directories')
    rows = []
    for folder in folders:
        m = json.loads((folder / 'manifest.json').read_bytes())
        for name, h in m['artifact_sha256'].items():
            if digest(folder / name) != h:
                raise ValueError('Recorded artifact hash mismatch')
        first, run_results = [], []
        for run in sorted(folder.glob('run-*')):
            if not (run / 'uart.ndjson').exists():
                continue
            # Recompute diagnostics in a temporary location, never alter evidence.
            import tempfile
            with tempfile.TemporaryDirectory() as tmp:
                d = diagnose((run / 'uart.ndjson').read_bytes(), Path(tmp))
            run_results.append(dict(run=run.name, acceptance=d['original_acceptance']['status'],
                                    evidence=d['evidence_level']))
            if d['original_acceptance']['status'] != 'PASS' or d['evidence_level'] != 'TARGET':
                continue
            first.append(next(c['first_sample']['adc_code'] - 1024 for c in d['cases'] if c['case'] == 'step'))
        events = [json.loads(x) for x in (folder / 'events.ndjson').read_bytes().splitlines()] if (folder / 'events.ndjson').exists() else []
        def stamp(name):
            return next((e['monotonic_ns'] for e in events if e['event'] == name
                         and (name != 'ready' or e.get('fresh'))), None)
        def interval(a, b):
            x, y = stamp(a), stamp(b)
            return (y - x) / 1e9 if x is not None and y is not None else None
        reappearance = next((i for i, e in enumerate(events) if e['event'] == 'port_absent'), None)
        restored = events[reappearance + 1:] if reappearance is not None else []
        detected = next((e for e in restored if e['event'] == 'port_present'), None)
        opened = next((e for e in restored if e['event'] == 'port_opened'), None)
        rows.append(dict(directory=folder.name, kind=m['kind'], status=m['status'], deltas=first,
                         failure_type=m.get('failure_type'),
                         reason=m.get('reason'), runs=run_results,
                         ready_observed=any(e['event'] == 'ready' and e.get('fresh') for e in events),
                         timing=dict(ready_to_r_seconds=interval('ready', 'r_write_begin'),
                                     instruction_to_confirmation_seconds=interval('operator_instruction', 'operator_done_received'),
                                     return_detected_to_open_seconds=((opened['monotonic_ns'] - detected['monotonic_ns']) / 1e9
                                                                     if opened and detected else None)),
                         contrast=(first[0] - statistics.mean(first[1:]) if len(first) == 3 and m['status'] == 'PASS' else None)))
    groups = {}
    for kind in ('power', 'reset'):
        values = [r['contrast'] for r in rows if r['kind'] == kind and r['status'] == 'PASS' and r['contrast'] is not None]
        groups[kind] = dict(events=len(values), median=statistics.median(values) if values else None,
                            minimum=min(values) if values else None, maximum=max(values) if values else None)
    return dict(events=rows, groups=groups, limits='Events are replicates; no causal mechanism established')


def main():
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    run = sub.add_parser('pilot')
    run.add_argument('--kind', choices=('power', 'reset'), required=True)
    run.add_argument('--port', required=True)
    run.add_argument('--connection', type=Path, required=True)
    run.add_argument('--output', type=Path, required=True)
    run.add_argument('--capture', action='store_true', help='One R only after valid ready and operator marker')
    mark = sub.add_parser('mark')
    mark.add_argument('--folder', type=Path, required=True)
    prep = sub.add_parser('prepare')
    prep.add_argument('--connection', type=Path, required=True)
    prep.add_argument('--output', type=Path, required=True)
    event = sub.add_parser('event')
    event.add_argument('--series', type=Path, required=True)
    event.add_argument('--index', type=int, required=True)
    event.add_argument('--port', required=True)
    event.add_argument('--reviewed-pilots', action='store_true', required=True)
    summary = sub.add_parser('analyze')
    summary.add_argument('--events', type=Path, nargs='+', required=True)
    summary.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.action == 'mark':
        events = [json.loads(x) for x in (args.folder / 'events.ndjson').read_bytes().splitlines()]
        if not any(e['event'] == 'armed' for e in events) or any(e['event'] == 'finished' for e in events):
            raise ValueError('Mark only an armed active attempt')
        with (args.folder / 'done.json').open('x', encoding='utf8') as stream:
            json.dump(dict(action='done', utc=datetime.now(timezone.utc).isoformat(),
                           meaning='Operator reported action completed before this host mark'), stream)
    elif args.action == 'prepare':
        prepare(args.output, json.loads(args.connection.read_bytes()))
    elif args.action == 'analyze':
        args.output.mkdir(parents=True, exist_ok=False)
        write_json(args.output / 'summary.json', summarize(args.events))
    elif args.action == 'pilot':
        result = acquire(args.output, args.kind, args.port, json.loads(args.connection.read_bytes()), int(args.capture))
        if result['status'] != 'PASS':
            raise SystemExit(1)
    else:
        schedule = json.loads((args.series / 'schedule.json').read_bytes())
        if schedule['event_order'] != SCHEDULE or not 1 <= args.index <= 20:
            raise ValueError('Invalid schedule or event index')
        if schedule['source_sha256'] != sources():
            raise ValueError('Source changed since schedule preparation; review and prepare a new series')
        for i in range(1, args.index):
            m = json.loads((args.series / f'event-{i:03d}' / 'manifest.json').read_bytes())
            if m['status'] != 'PASS' or m['planned_runs'] != 3 or m['kind'] != SCHEDULE[i - 1]:
                raise ValueError('Earlier event incomplete or failed; stop for review')
        result = acquire(args.series / f'event-{args.index:03d}', SCHEDULE[args.index - 1],
                         args.port, schedule['connection'], 3)
        if result['status'] != 'PASS':
            raise SystemExit(1)


if __name__ == '__main__':
    main()
