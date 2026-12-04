"""Capture and independently validate the ADC/DMA streaming experiment."""

import argparse
import hashlib
import json
import math
from pathlib import Path
import struct
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'experiments/001_fir/scripts'))
from analyze import build_evidence, clock_check  # noqa: E402

VECTORS = ROOT / 'tests/vectors/001_fir/vectors.json'
ERRORS = ('dma_errors', 'adc_overruns', 'coalesced', 'irq_late', 'order_errors',
          'copy_rejects', 'finite_errors', 'range_errors', 'deadline_misses', 'telemetry_drops')


def f32(value):
    return struct.unpack('<f', struct.pack('<f', value))[0]


def sample_error(record, coefficients):
    prefix, adc, words = (record[key] for key in ('prefix', 'adc', 'output_hex'))
    if (len(prefix), len(adc), len(words)) != (30, 64, 64):
        raise ValueError('Wrong sample/prefix length')
    if any(type(v) is not int or not 0 <= v <= 4095 for v in prefix + adc):
        raise ValueError('ADC code outside 12-bit range')
    scaled = [f32(v * f32(1.0 / 4095.0)) for v in prefix + adc]
    expected = [math.fsum(coefficients[k] * scaled[n - k] for k in range(31)) for n in range(30, 94)]
    actual = [struct.unpack('<f', struct.pack('<I', int(word, 16)))[0] for word in words]
    errors = [abs(a - e) for a, e in zip(actual, expected)]
    if any(not math.isfinite(a) or d > 2e-6 + 2e-5 * abs(e) for a, e, d in zip(actual, expected, errors)):
        raise ValueError('Independent streaming FIR comparison failed')
    return max(errors)


def validate_configuration(begin):
    if (begin.get('experiment'), begin.get('protocol'), begin.get('board')) != (2, 1, 'NUCLEO-F767ZI'):
        raise ValueError('Unexpected experiment/protocol/board')
    if begin['core_hz'] != 216_000_000:
        raise ValueError('Streaming configuration requires 216 MHz')
    clock_check(begin)
    if begin['fixture_sha256'] != hashlib.sha256(VECTORS.read_bytes()).hexdigest():
        raise ValueError('Coefficient fixture mismatch')
    expected = dict(sample_rate_hz=48000, block=64, adc_channel=17, adc_ccr=0x810000,
                    adc_cr1=1 << 26, adc_cr2=0x1B000301, adc_smpr1=7 << 21, adc_sqr3=17,
                    tim_psc=0, tim_arr=2249, tim_cr2=0x20, dma_par=0x4001204C,
                    dma_cr=0x22D1F)
    if any(begin.get(key) != value for key, value in expected.items()):
        raise ValueError('ADC/timer/DMA register mismatch')
    address = begin['dma_address']
    if address & 31 or not 0x20020000 <= address <= 0x2007C000 - 256:
        raise ValueError('DMA buffer not aligned/in SRAM1')
    if not 1 <= begin['dma_ndtr'] <= 128:
        raise ValueError('Invalid DMA transfer count')


def analyze(raw, capture):
    records = []
    for line in raw.splitlines(keepends=True):
        if not line.endswith(b'\n'):
            raise ValueError('Truncated final record')
        try:
            record = json.loads(line)
        except ValueError as error:
            raise ValueError('Malformed UART record') from error
        if not isinstance(record, dict):
            raise ValueError('Expected JSON object')
        records.append(record)
    starts = [i for i, record in enumerate(records) if record.get('type') == 'begin']
    ends = [i for i, record in enumerate(records) if record.get('type') == 'end']
    if len(starts) != 1 or len(ends) != 1 or ends[0] < starts[0]:
        raise ValueError('Missing, duplicate or restarted session')
    records = records[starts[0]:ends[0] + 1]
    begin = records[0]
    validate_configuration(begin)
    coefficients = json.loads(VECTORS.read_bytes())['cases'][0]['coefficients']
    phases = {}
    active = None
    for record in records[1:-1]:
        kind = record.get('type')
        phase = record.get('phase')
        if phase not in ('normal', 'overload'):
            raise ValueError('Unknown phase')
        if kind == 'phase_begin':
            if active is not None or phase in phases or (phase == 'overload' and 'normal' not in phases):
                raise ValueError('Unexpected phase start')
            active = phase
            phases[phase] = dict(statuses=[], samples=[], injections=[], ended=False)
        elif active != phase:
            raise ValueError('Record outside active phase')
        bucket = phases[phase]
        if kind in ('phase_begin', 'status', 'phase_end'):
            if any(record.get(key, -1) != 0 for key in ERRORS) or record.get('guards') is not True:
                raise ValueError('Streaming error/guard counter failed')
            pending = (record['ready'] & 1) + ((record['ready'] >> 1) & 1)
            if (record['produced'] != record['claimed'] + record['overwritten'] + pending or
                    record['claimed'] != record['processed'] + record['inflight']):
                raise ValueError('Block accounting mismatch')
            if phase == 'normal' and any(record.get(key, 0) != 0 for key in
                                         ('overwritten', 'gaps', 'filter_resets', 'stale_deferred')):
                raise ValueError('Unexpected loss in normal phase')
            if bucket['statuses']:
                previous = bucket['statuses'][-1]
                for key in ('elapsed_ms', 'produced', 'claimed', 'processed', 'overwritten', 'gaps', 'sum_cycles'):
                    if record[key] < previous[key]:
                        raise ValueError('Counter reset/wrap inside phase')
                if record['elapsed_ms'] - previous['elapsed_ms'] > 2500:
                    raise ValueError('Missing periodic telemetry')
            bucket['statuses'].append(record)
            if kind == 'phase_end':
                if (record['ready'] or record['inflight'] or record['claimed'] != record['processed'] or
                        record['produced'] != record['processed'] + record['overwritten'] or
                        record['gaps'] != record['overwritten'] or record['last_sequence'] != record['produced']):
                    raise ValueError('Undrained phase or inconsistent loss counts')
                if abs(record['produced'] - record['elapsed_ms'] * 0.75) > 4:
                    raise ValueError('Block count inconsistent with timer/SysTick configuration')
                if not 0 < record['min_cycles'] <= record['max_cycles'] < 288000:
                    raise ValueError('Processing cycle range failed')
                if not 0 < record['max_service_cycles'] < 288000:
                    raise ValueError('Observed service deadline failed')
                if not 0 < record['max_copy_cycles'] < 288000:
                    raise ValueError('Copy critical section exceeded a block period')
                if not 0 < record['adc_min'] <= record['adc_max'] < 4095:
                    raise ValueError('ADC input is zero or saturated')
                bucket['ended'] = True
                active = None
        elif kind == 'sample':
            if bucket['samples'] and record['sequence'] <= bucket['samples'][-1]['sequence']:
                raise ValueError('Duplicate/out-of-order sample')
            bucket['samples'].append(dict(sequence=record['sequence'], max_abs_error=sample_error(record, coefficients)))
        elif kind == 'injection':
            if phase != 'overload' or record.get('delay_cycles') != 1080000:
                raise ValueError('Unexpected fault injection')
            bucket['injections'].append(record)
        else:
            raise ValueError('Unknown record type')
    if active is not None or set(phases) != {'normal', 'overload'} or records[-1].get('pass') is not True:
        raise ValueError('Session incomplete or firmware reported failure')
    normal = phases['normal']['statuses'][-1]
    overload = phases['overload']['statuses'][-1]
    if (len(phases['overload']['injections']) != 1 or overload['overwritten'] < 2 or overload['filter_resets'] < 1 or
            not 9900 <= overload['elapsed_ms'] <= 10100):
        raise ValueError('Overload control did not detect/recover from the deliberate stall')
    for phase, bucket in phases.items():
        if not bucket['ended'] or len(bucket['samples']) < 2:
            raise ValueError(f'Missing sample evidence: {phase}')
        if len(bucket['samples']) < max(2, bucket['statuses'][-1]['elapsed_ms'] // 6000):
            raise ValueError('Too few independently checked snapshots')
    wall = capture.get('finish_command_s', -1) - capture.get('normal_begin_s', 0)
    requested = capture.get('requested_normal_seconds', 0)
    if (requested < 1 or wall < requested or normal['elapsed_ms'] < requested * 1000 or
            capture.get('normal_end_s', -1) < capture.get('finish_command_s', 0)):
        raise ValueError('Normal phase did not cover requested host/device duration')
    stable = requested >= 600 and wall >= 600 and normal['elapsed_ms'] >= 600000
    result = dict(status='PASS', evidence_level='TARGET', run_kind='STABILITY' if stable else 'SMOKE',
                  configuration=begin, normal_wall_seconds=wall, phases={},
                  limits='Internal VREFINT DC source; sampled FIR oracle checks, not every block; '
                         'no external input, ADC calibration, absolute rate, cache coherency or hard WCET proof')
    for phase, bucket in phases.items():
        end = bucket['statuses'][-1]
        result['phases'][phase] = dict(final=end, status_count=len(bucket['statuses']),
            oracle_blocks=len(bucket['samples']), max_abs_error=max(s['max_abs_error'] for s in bucket['samples']),
            mean_processing_cycles=end['sum_cycles'] / end['processed'],
            max_processing_us_nominal=end['max_cycles'] / 216,
            max_service_us_nominal=end['max_service_cycles'] / 216)
    return result


def capture_live(port_name, duration, destination):
    import serial
    raw = bytearray()
    buffer = bytearray()
    events = dict(requested_normal_seconds=duration)
    started = time.monotonic()
    normal_started = None
    finish_sent = False
    ended = False
    last_progress = 0
    error = None
    try:
        with serial.Serial(port_name, 115200, timeout=0.5) as port:
            port.reset_input_buffer()
            port.write(b'R')
            while time.monotonic() - started < duration + 100:
                chunk = port.read(port.in_waiting or 1)
                raw.extend(chunk)
                buffer.extend(chunk)
                while b'\n' in buffer:
                    line, _, remainder = buffer.partition(b'\n')
                    buffer = bytearray(remainder)
                    try:
                        record = json.loads(line)
                    except ValueError:
                        continue
                    if not isinstance(record, dict):
                        continue
                    now = time.monotonic()
                    if record.get('type') == 'ready' and record.get('setup') is False:
                        raise ValueError('Target reported setup failure')
                    if record.get('type') == 'phase_begin' and record.get('phase') == 'normal':
                        normal_started = now
                        events['normal_begin_s'] = now - started
                    if record.get('type') == 'status' and record.get('phase') == 'normal':
                        if record.get('elapsed_ms', 0) - last_progress >= 30000:
                            print(f"normal {record['elapsed_ms'] / 1000:.1f}s: blocks={record['processed']} "
                                  f"overwritten={record['overwritten']} errors={sum(record.get(k, 0) for k in ERRORS)}", flush=True)
                            last_progress = record['elapsed_ms']
                        if (normal_started is not None and not finish_sent and
                                now - normal_started >= duration and record['elapsed_ms'] >= duration * 1000):
                            port.write(b'F')
                            events['finish_command_s'] = now - started
                            finish_sent = True
                    if record.get('type') == 'phase_end' and record.get('phase') == 'normal':
                        events['normal_end_s'] = now - started
                    if record.get('type') == 'end':
                        ended = True
                if ended:
                    break
                if normal_started is None and time.monotonic() - started > 15:
                    raise ValueError('No Experiment 002 session; verify firmware and VCP port')
            if not ended:
                raise ValueError('Capture timed out before complete session')
    except (OSError, ValueError) as failure:
        error = failure
    finally:
        destination.mkdir(parents=True, exist_ok=True)
        (destination / 'uart.ndjson').write_bytes(raw)
        (destination / 'capture.json').write_text(json.dumps(events, indent=2) + '\n', encoding='utf-8', newline='\n')
    if error:
        raise error
    return bytes(raw), events


def save(raw, capture, destination, executable=None):
    summary = analyze(raw, capture)
    destination.mkdir(parents=True, exist_ok=True)
    (destination / 'uart.ndjson').write_bytes(raw)
    (destination / 'capture.json').write_text(json.dumps(capture, indent=2) + '\n', encoding='utf-8', newline='\n')
    (destination / 'summary.json').write_text(json.dumps(summary, indent=2) + '\n', encoding='utf-8', newline='\n')
    patterns = ['experiments/002_adc_dma/src/*.[ch]', 'experiments/002_adc_dma/scripts/*.py',
                'experiments/002_adc_dma/CMakeLists.txt', 'experiments/002_adc_dma/memory.ld',
                'experiments/001_fir/scripts/analyze.py', 'tests/vectors/001_fir/*']
    hashes = {p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
              for pattern in patterns for p in sorted(ROOT.glob(pattern)) if p.is_file()}
    manifest = dict(base_commit=subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
                    dirty=bool(subprocess.check_output(['git', 'status', '--porcelain'], cwd=ROOT)),
                    source_sha256=hashes, raw_sha256=hashlib.sha256(raw).hexdigest(),
                    capture_sha256=hashlib.sha256((destination / 'capture.json').read_bytes()).hexdigest())
    if executable:
        manifest['executable_sha256'] = hashlib.sha256(executable.read_bytes()).hexdigest()
        manifest['compiled_sources'] = build_evidence(executable)
    (destination / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8', newline='\n')
    print(f"{summary['run_kind']} PASS: host normal {summary['normal_wall_seconds']:.3f}s; "
          f"blocks={summary['phases']['normal']['final']['processed']}; "
          f"overload drops={summary['phases']['overload']['final']['overwritten']}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--port')
    source.add_argument('--input', type=Path, help='Existing directory with uart.ndjson and capture.json')
    parser.add_argument('--normal-seconds', type=int, default=600)
    parser.add_argument('--smoke', action='store_true', help='Explicitly permit a short diagnostic run')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--elf', type=Path)
    args = parser.parse_args()
    if args.normal_seconds < 1 or (args.normal_seconds < 600 and not args.smoke):
        parser.error('Use --smoke for runs shorter than 600 seconds')
    if args.port:
        raw, capture = capture_live(args.port, args.normal_seconds, args.output)
    else:
        raw = (args.input / 'uart.ndjson').read_bytes()
        capture = json.loads((args.input / 'capture.json').read_bytes())
    save(raw, capture, args.output, args.elf)


if __name__ == '__main__':
    main()
