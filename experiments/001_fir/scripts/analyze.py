"""Validate all FIR outputs independently and retain raw timing observations."""

import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import statistics
import struct
import subprocess
import time

ROOT = Path(__file__).resolve().parents[3]
VECTORS = ROOT / 'tests/vectors/001_fir/vectors.json'


def clock_check(begin):
    hz = begin['core_hz']
    if hz not in (16_000_000, 216_000_000) or begin['clock_ok'] is not True:
        raise ValueError('Unexpected clock profile or failed clock/DWT startup')
    cr, pll, cfgr = (begin[name] for name in ('rcc_cr', 'rcc_pllcfgr', 'rcc_cfgr'))
    sws = cfgr >> 2 & 3
    if not cr & 2 or cr & (1 << 16) or cfgr & 0xF0:
        raise ValueError('Expected ready HSI, disabled HSE and undivided HCLK')
    if hz == 216_000_000:
        if (sws != 2 or not cr & (1 << 25) or pll & (1 << 22) or
                (pll & 63, pll >> 6 & 511, pll >> 16 & 3, pll >> 24 & 15) != (16, 432, 0, 9) or
                (cfgr >> 10 & 7, cfgr >> 13 & 7) != (5, 4) or
                begin['flash_acr'] & 15 != 7 or begin['pwr_cr1'] & 0x3C000 != 0x3C000 or
                begin['pwr_csr1'] & 0x34000 != 0x34000):
            raise ValueError('216 MHz clock, voltage scaling or Flash configuration mismatch')
    elif (sws != 0 or cr & (1 << 25) or cfgr & 0xFC00 or begin['flash_acr'] & 15 or
          begin['pwr_cr1'] & 0x30000):
        raise ValueError('16 MHz clock configuration mismatch')
    if (begin['scb_ccr'] & 0x30000 or begin['scb_cpacr'] & 0xF00000 != 0xF00000 or
            begin['primask'] != 0 or begin['systick_ctrl'] & 7 != 7 or
            begin['systick_load'] != hz // 1000 - 1 or not begin['dwt_ctrl'] & 1):
        raise ValueError('Expected FPU on, caches off, SysTick/interrupts and DWT enabled')


def frames(raw):
    """Skip pre-capture fragments, then select the first complete begin/end frame."""
    active = None
    for line in raw.splitlines(keepends=True):
        if not line.endswith(b'\n'):
            continue
        try:
            item = json.loads(line)
        except (ValueError, UnicodeError):
            if active is not None:
                raise ValueError('Malformed record inside FIR frame') from None
            continue
        if not isinstance(item, dict):
            if active is None:
                continue
            raise ValueError('Expected JSON object')
        if item.get('type') == 'begin':
            if active is not None:
                raise ValueError('Restart before frame completion')
            active = [item]
        elif active is not None:
            active.append(item)
            if item.get('type') == 'end':
                return active
    raise ValueError('No complete FIR begin/end frame')


def analyze(raw, vectors=None):
    data_bytes = VECTORS.read_bytes()
    data = json.loads(data_bytes) if vectors is None else vectors
    records = frames(raw)
    begin = records[0]
    if (begin.get('experiment'), begin.get('protocol')) != (1, 1):
        raise ValueError('Unsupported experiment/protocol')
    if begin.get('fixture_sha256') != hashlib.sha256(data_bytes).hexdigest():
        raise ValueError('Fixture checksum mismatch')
    target = begin.get('platform') == 'NUCLEO-F767ZI'
    if not target and begin.get('platform') != 'host':
        raise ValueError('Unexpected platform')
    if target:
        clock_check(begin)
    cases = {c['name']: c for c in data['cases']}
    expected = {(impl, name, block) for impl in ('c', 'cmsis') for name in cases
                for block in (*data['blocks'], 0)}
    expected_timings = {(impl, block) for impl in ('empty', 'c', 'cmsis') for block in (16, 64, 128)} if target else set()
    checks, timings, outputs = {}, {}, {}
    api_count = 0
    for record in records[1:-1]:
        kind = record.get('type')
        if kind == 'api':
            api_count += 1
            if record.get('pass') is not True:
                raise ValueError('Portable API contract check failed')
        elif kind == 'check':
            key = (record['implementation'], record['case'], record['block'])
            if key not in expected or key in checks:
                raise ValueError(f'Unexpected or duplicate check: {key}')
            if record.get('failures') != 0 or record.get('guards') is not True:
                raise ValueError(f'Target numerical/canary failure: {key}')
            encoded = record['output_hex']
            if any(not isinstance(v, str) or len(v) != 8 for v in encoded):
                raise ValueError('Expected binary32 words as eight hex digits')
            actual = [struct.unpack('<f', struct.pack('<I', int(v, 16)))[0] for v in encoded]
            reference = cases[key[1]]['reference']
            if len(actual) != len(reference):
                raise ValueError(f'Sample count mismatch: {key}')
            errors = [abs(a - e) for a, e in zip(actual, reference)]
            if any(not math.isfinite(a) or error > data['atol'] + data['rtol'] * abs(e)
                   for a, e, error in zip(actual, reference, errors)):
                raise ValueError(f'Independent oracle comparison failed: {key}')
            outputs[key] = encoded
            checks[key] = dict(implementation=key[0], case=key[1], block=key[2],
                               samples=len(actual), max_abs_error=max(errors),
                               rms_error=math.sqrt(math.fsum(e * e for e in errors) / len(errors)))
        elif kind == 'timing':
            key = (record['implementation'], record['block'])
            if key not in expected_timings or key in timings or record.get('warmup') != 8:
                raise ValueError(f'Unexpected timing configuration: {key}')
            cycles = record['cycles']
            if len(cycles) != 101 or any(type(c) is not int or not 0 < c < 2**32 for c in cycles):
                raise ValueError('Invalid cycle sample count/value')
            ordered = sorted(cycles)
            stats = dict(min=min(cycles), median=statistics.median(cycles),
                         p95=ordered[math.ceil(0.95 * len(cycles)) - 1],
                         p99=ordered[math.ceil(0.99 * len(cycles)) - 1], max=max(cycles))
            timings[key] = dict(implementation=key[0], block=key[1], repetitions=len(cycles),
                                cycles=stats, cycles_per_sample=stats['median'] / key[1],
                                estimated_block_us=stats['median'] * 1e6 / begin['core_hz'],
                                estimated_utilization_percent=stats['median'] * data['sample_rate_hz'] / (key[1] * begin['core_hz']) * 100)
        else:
            raise ValueError(f'Unexpected record type: {kind}')
    if api_count != 1 or set(checks) != expected or set(timings) != expected_timings:
        raise ValueError('Incomplete or duplicate FIR evidence')
    for impl, name, block in expected:
        if outputs[impl, name, block] != outputs[impl, name, 1]:
            raise ValueError(f'Output depends on block partition: {impl}, {name}, {block}')
    if records[-1].get('pass') is not True:
        raise ValueError('Firmware reported failure')
    return dict(status='PASS', evidence_level='TARGET' if target else 'HOST', configuration=begin,
                atol=data['atol'], rtol=data['rtol'], checks=list(checks.values()), timings=list(timings.values()),
                max_abs_error=max(c['max_abs_error'] for c in checks.values()),
                timing_scope='Kernel call, state maintenance, barriers and DWT overhead; no subtraction',
                limits='No streaming/DMA, hard WCET, calibrated clock or stack high-water measurement')


def source_hashes():
    patterns = ['algorithms/fir/*.[ch]', 'experiments/001_fir/src/*.[ch]',
                'experiments/001_fir/scripts/*.py', 'experiments/001_fir/CMakeLists.txt',
                'tests/vectors/001_fir/*', 'experiments/000_bringup/exp000_bringup/cmake/*.cmake',
                'experiments/000_bringup/exp000_bringup/Src/board.c',
                'experiments/000_bringup/exp000_bringup/Src/cycle_counter.c',
                'experiments/000_bringup/exp000_bringup/Src/sys*.c',
                'experiments/000_bringup/exp000_bringup/Src/startup_stm32f767xx.S',
                'experiments/000_bringup/exp000_bringup/Inc/*.h',
                'experiments/000_bringup/exp000_bringup/stm32f767xi_flash.ld']
    return {path.relative_to(ROOT).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
            for pattern in patterns for path in sorted(ROOT.glob(pattern)) if path.is_file()}


def build_evidence(executable):
    commands = json.loads((executable.parent / 'compile_commands.json').read_text())
    records = []
    for entry in commands:
        name = entry['file'].replace('\\', '/')
        # Read a WSL build tree from Windows without publishing its absolute paths.
        if ROOT.drive and re.match(r'^/mnt/[a-z]/', name):
            name = name[5].upper() + ':/' + name[7:]
        source = Path(name)
        try:
            label = source.relative_to(ROOT).as_posix()
        except ValueError:
            label = 'dependency/' + source.name
        if '/build/' in label:
            label = 'dependency/' + source.name
        flags = re.findall(r'(?:^|\s)(-(?:O[0-3sg]|g[0-3]?|f[\w=,-]+|m[\w=-]+|D[\w=]+|std=[\w]+))(?=\s|$)', entry['command'])
        records.append(dict(source=label, sha256=hashlib.sha256(source.read_bytes()).hexdigest(), flags=flags))
    return records


def save(raw, destination, elf=None):
    summary = analyze(raw)
    destination.mkdir(parents=True, exist_ok=True)
    (destination / 'uart.ndjson').write_bytes(raw)
    (destination / 'summary.json').write_text(json.dumps(summary, indent=2) + '\n', encoding='utf-8', newline='\n')
    manifest = dict(base_commit=subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
                    dirty=bool(subprocess.check_output(['git', 'status', '--porcelain'], cwd=ROOT)),
                    source_sha256=source_hashes(), raw_sha256=hashlib.sha256(raw).hexdigest())
    if elf:
        manifest['executable_sha256'] = hashlib.sha256(elf.read_bytes()).hexdigest()
        manifest['compiled_sources'] = build_evidence(elf)
    (destination / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8', newline='\n')
    print(f"{summary['evidence_level']} PASS: {len(summary['checks'])} checks; "
          f"max absolute error {summary['max_abs_error']:.3g}; {len(summary['timings'])} timing sets")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--input', type=Path)
    source.add_argument('--port', help='Capture one complete frame at 115200 baud')
    parser.add_argument('--seconds', type=float, default=180)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--elf', type=Path)
    args = parser.parse_args()
    if args.input:
        raw = args.input.read_bytes()
    else:
        import serial
        captured = bytearray()
        line_buffer = bytearray()
        started = False
        deadline = time.monotonic() + args.seconds
        with serial.Serial(args.port, 115200, timeout=0.5) as port:
            while time.monotonic() < deadline:
                payload = port.read(port.in_waiting or 1)
                captured.extend(payload)
                line_buffer.extend(payload)
                while b'\n' in line_buffer:
                    line, _, remaining = line_buffer.partition(b'\n')
                    line_buffer = bytearray(remaining)
                    try:
                        record = json.loads(line)
                    except ValueError:
                        continue
                    if not isinstance(record, dict):
                        continue
                    if record.get('type') == 'begin':
                        started = True
                    if started and record.get('type') == 'end':
                        deadline = 0
                        break
        raw = bytes(captured)
        # Retain failed and partial captures before validation.
        args.output.mkdir(parents=True, exist_ok=True)
        (args.output / 'uart.ndjson').write_bytes(raw)
    save(raw, args.output, args.elf)


if __name__ == '__main__':
    main()
