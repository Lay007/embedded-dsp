"""Validate complete DAC/ADC loopback records against the frozen engineering plan."""
import argparse
import cmath
import hashlib
import json
import math
from pathlib import Path
import re
import statistics
import struct
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'experiments/001_fir/scripts'))
from analyze import build_evidence, clock_check  # noqa: E402

CONTRACT = ROOT / 'experiments/003_dac_adc/contract.json'
STIMULI = ROOT / 'tests/vectors/003_dac_adc/stimuli.json'
FIR = ROOT / 'tests/vectors/001_fir/vectors.json'
ERRORS = ('adc_overruns', 'adc_dma_errors', 'dac_underruns', 'dac_dma_errors', 'coalesced',
          'irq_late', 'copy_rejects', 'stale_deferred', 'finite_errors', 'range_errors',
          'sequence_errors', 'deadline_misses', 'telemetry_drops', 'order_errors', 'overwritten', 'gaps')


def f32(value):
    return struct.unpack('<f', struct.pack('<f', value))[0]


def reference(adc, coefficients):
    x = [f32(code * f32(1 / 4095)) for code in adc]
    y = [math.fsum(b * x[n - k] for k, b in enumerate(coefficients) if k <= n) for n in range(len(x))]
    return x, y


def tone_amplitude(values, normalized_frequency):
    mean = statistics.mean(values)
    value = sum((v - mean) * cmath.exp(-2j * math.pi * normalized_frequency * n)
                for n, v in enumerate(values)) * (2 / len(values))
    return value


def fit_loopback(adc, source, candidates):
    results = []
    for lag in candidates:
        paired = [(float(source[n - lag]), float(adc[n])) for n in range(len(adc)) if 0 <= n - lag < len(source)]
        x_mean = statistics.mean(p[0] for p in paired)
        y_mean = statistics.mean(p[1] for p in paired)
        denominator = math.fsum((a - x_mean)**2 for a, _ in paired)
        if denominator == 0:
            continue
        gain = math.fsum((a - x_mean) * (b - y_mean) for a, b in paired) / denominator
        offset = y_mean - gain * x_mean
        rms = math.sqrt(math.fsum((b - (gain * a + offset))**2 for a, b in paired) / len(paired))
        results.append(dict(lag_samples=lag, gain=gain, offset_codes=offset, rms_codes=rms))
    if not results:
        raise ValueError('Source has no dynamic content')
    return min(results, key=lambda item: item['rms_codes'])


def evaluate_case(name, adc, output, contract=None):
    c = json.loads(CONTRACT.read_bytes()) if contract is None else contract
    spec = next(case for case in c['cases'] if case['name'] == name)
    table = next(case['codes'] for case in json.loads(STIMULI.read_bytes())['cases'] if case['name'] == name)
    coefficients = json.loads(FIR.read_bytes())['cases'][0]['coefficients']
    if len(adc) != c['samples'] or len(output) != c['samples']:
        raise ValueError('Wrong contiguous record length')
    if any(type(code) is not int or not c['input_min_code'] <= code <= c['input_max_code'] for code in adc):
        raise ValueError('ADC rail/range check failed')
    x, expected = reference(adc, coefficients)
    errors = [abs(a - e) for a, e in zip(output, expected)]
    if any(not math.isfinite(a) or d > c['atol'] + c['rtol'] * abs(e)
           for a, e, d in zip(output, expected, errors)):
        raise ValueError('Complete-record FIR oracle comparison failed')
    source = [table[n % len(table)] for n in range(c['samples'])]
    fit = fit_loopback(adc, source, c['loopback_lag_candidates'])
    if not (c['loopback_gain_min'] <= fit['gain'] <= c['loopback_gain_max'] and
            abs(fit['offset_codes']) <= c['loopback_offset_abs_max_codes'] and
            fit['rms_codes'] <= c['loopback_rms_max_codes']):
        raise ValueError('Physical loopback structure check failed')
    result = dict(case=name, samples=len(adc), max_abs_error=max(errors),
                  rms_error=math.sqrt(math.fsum(d*d for d in errors) / len(errors)), input_fit=fit,
                  adc_min=min(adc), adc_max=max(adc))
    if name == 'step':
        low = statistics.mean(x[256:768])
        high = statistics.mean(x[1536:2048])
        middle = (low + high) / 2
        input_edge = next((n for n in range(768, 1280) if x[n] >= middle), None)
        output_edge = next((n for n in range(768, 1312) if output[n] >= middle), None)
        if (input_edge is None or output_edge is None or
                abs(input_edge - spec['edge_sample']) > c['step_edge_tolerance_samples']):
            raise ValueError('Step input edge check failed')
        delay = output_edge - input_edge
        if abs(delay - c['expected_delay_samples']) > c['step_delay_tolerance_samples']:
            raise ValueError('Step delay check failed')
        result.update(input_edge=input_edge, output_edge=output_edge, delay_samples=delay)
    else:
        start, length = c['analysis_start'], c['analysis_samples']
        gains = []
        for tone in spec['tones']:
            frequency = tone['cycles_per_table'] / spec['table_samples']
            measured_input = tone_amplitude(x[start:start + length], frequency)
            measured_output = tone_amplitude(output[start:start + length], frequency)
            if abs(measured_input) < 0.03:
                raise ValueError('Tone input amplitude is insufficient')
            ratio = measured_output / measured_input
            model = sum(b * cmath.exp(-2j * math.pi * frequency * k) for k, b in enumerate(coefficients))
            gain = abs(ratio)
            entry = dict(frequency_hz_nominal=frequency * c['sample_rate_hz'], gain=gain,
                         gain_db=20 * math.log10(max(gain, 1e-30)), model_gain=abs(model),
                         input_amplitude=abs(measured_input), phase_rad=cmath.phase(ratio))
            if tone['cycles_per_table'] == 1:
                delay = -cmath.phase(ratio) / (2 * math.pi * frequency)
                if (not c['passband_gain_min'] <= gain <= c['passband_gain_max'] or
                        abs(delay - c['expected_delay_samples']) > c['tone_delay_tolerance_samples']):
                    raise ValueError('Passband gain/phase-delay check failed')
                entry['delay_samples'] = delay
            elif gain > c['stopband_gain_max']:
                raise ValueError('Stopband attenuation check failed')
            gains.append(entry)
        result['tones'] = gains
    return result


def validate_begin(begin):
    if (begin.get('experiment'), begin.get('protocol')) != (3, 1):
        raise ValueError('Unexpected experiment/protocol')
    if begin.get('platform') not in ('MODEL', 'NUCLEO-F767ZI'):
        raise ValueError('Unexpected evidence platform')
    if begin['core_hz'] != 216000000:
        raise ValueError('Expected 216 MHz profile')
    clock_check(begin)
    for key, path in [('contract_sha256', CONTRACT), ('stimuli_sha256', STIMULI), ('fixture_sha256', FIR)]:
        if begin[key] != hashlib.sha256(path.read_bytes()).hexdigest():
            raise ValueError(f'Frozen input hash mismatch: {key}')
    mask = 3 | (3 << 8)
    if (begin['gpio_moder'] & mask != mask or begin['gpio_pupdr'] & mask or
            (begin['gpio_moder'] ^ begin['gpio_moder_before']) & ~mask or
            (begin['gpio_pupdr'] ^ begin['gpio_pupdr_before']) & ~mask):
        raise ValueError('Analog GPIO or preservation check failed')


def validate_case_begin(record, spec):
    expected = dict(samples=4096, block=64, sample_rate_hz=48000, table_samples=spec['table_samples'],
                    adc_ccr=0x10000, adc_cr1=1 << 26, adc_cr2=0x13000301, adc_smpr2=4,
                    adc_sqr3=0, dac_cr=0x3025, tim_psc=0, tim_arr=2249, tim_ccr2=864,
                    tim_cr2=0x20, tim_ccmr1=0x6000, tim_ccer=0x10, adc_dma_cr=0x22D1F,
                    adc_dma_ndtr=128, adc_dma_par=0x4001204C, dac_dma_cr=0xE032D47,
                    dac_dma_ndtr=spec['table_samples'], dac_dma_par=0x40007408)
    if any(record.get(key) != value for key, value in expected.items()):
        raise ValueError('Loopback peripheral/DMA configuration mismatch')
    for key, length in [('adc_dma_address', 256), ('dac_dma_address', 8192)]:
        address = record[key]
        if address & 31 or not 0x20020000 <= address <= 0x2007c000 - length:
            raise ValueError('DMA source/destination outside aligned SRAM1')


def timing(values):
    if len(values) != 64 or any(type(v) is not int or not 0 < v < 288000 for v in values):
        raise ValueError('Timing count/value check failed')
    ordered = sorted(values)
    return dict(count=len(values), minimum=min(values), median=statistics.median(values),
                p95=ordered[math.ceil(0.95 * len(values)) - 1], p99=ordered[math.ceil(0.99 * len(values)) - 1],
                maximum=max(values), mean=statistics.mean(values))


def analyze(raw):
    if not raw.endswith(b'\n'):
        raise ValueError('Incomplete final UART line')
    records = [json.loads(line) for line in raw.splitlines()]
    if any(not isinstance(r, dict) for r in records):
        raise ValueError('Expected JSON objects')
    begins = [n for n, r in enumerate(records) if r.get('type') == 'begin']
    ends = [n for n, r in enumerate(records) if r.get('type') == 'end']
    if len(begins) != 1 or len(ends) != 1 or begins[0] >= ends[0]:
        raise ValueError('Missing, duplicate or restarted session')
    records = records[begins[0]:ends[0] + 1]
    validate_begin(records[0])
    c = json.loads(CONTRACT.read_bytes())
    specs = c['cases']
    results = []
    active = None
    for r in records[1:-1]:
        kind, name = r.get('type'), r.get('case')
        if kind == 'case_begin':
            if active is not None or len(results) >= len(specs) or name != specs[len(results)]['name']:
                raise ValueError('Case order/duplication check failed')
            validate_case_begin(r, specs[len(results)])
            active = dict(name=name, adc=[], output=[], cycles=[], service=[], configuration=r)
        elif active is None or name != active['name']:
            raise ValueError('Record outside active case')
        elif kind == 'chunk':
            index = len(active['cycles'])
            if r['block'] != index or r['first_sample'] != index * 64 or len(r['adc']) != 64 or len(r['output_hex']) != 64:
                raise ValueError('Missing/duplicate/noncontiguous block')
            if any(not isinstance(v, str) or re.fullmatch(r'[0-9a-fA-F]{8}', v) is None for v in r['output_hex']):
                raise ValueError('Malformed binary32 output word')
            active['adc'].extend(r['adc'])
            active['output'].extend(struct.unpack('<f', struct.pack('<I', int(v, 16)))[0] for v in r['output_hex'])
            active['cycles'].append(r['processing_cycles'])
            active['service'].append(r['service_cycles'])
        elif kind == 'case_end':
            if (r.get('pass') is not True or r.get('guards') is not True or
                    any(r.get(key, -1) != 0 for key in ERRORS) or r['ready'] or r['inflight'] or
                    any(r[key] != 64 for key in ('captured_blocks', 'produced', 'claimed', 'processed'))):
                raise ValueError('Target acquisition/accounting/error check failed')
            if r['adc_stop_ndtr'] != 128:
                raise ValueError('ADC acquired beyond the terminal block')
            result = evaluate_case(name, active['adc'], active['output'], c)
            result.update(processing_cycles=timing(active['cycles']), service_cycles=timing(active['service']),
                          counters=r, configuration=active['configuration'])
            results.append(result)
            active = None
        else:
            raise ValueError('Unexpected record type')
    if active is not None or len(results) != 3 or records[-1].get('pass') is not True:
        raise ValueError('Incomplete or failed session')
    return dict(status='PASS', evidence_level='MODEL' if records[0]['platform'] == 'MODEL' else 'TARGET',
                configuration=records[0], cases=results,
                limits='Finite wired loopback; common clock/reference; no amplitude/frequency calibration, '
                       'ENOB/THD/SNR, full analog mask, enabled-cache or hard-WCET validation')


def model_records():
    """Synthetic protocol fixture, explicitly tagged MODEL, never target evidence."""
    c = json.loads(CONTRACT.read_bytes())
    sources = json.loads(STIMULI.read_bytes())['cases']
    coeff = json.loads(FIR.read_bytes())['cases'][0]['coefficients']
    begin = dict(type='begin', experiment=3, protocol=1, platform='MODEL', core_hz=216000000, clock_ok=True,
                 rcc_cr=0x3000003, rcc_pllcfgr=16 | (432 << 6) | (9 << 24),
                 rcc_cfgr=2 | (2 << 2) | (5 << 10) | (4 << 13), pwr_cr1=0x3c000, pwr_csr1=0x34000,
                 flash_acr=7, scb_ccr=0, scb_cpacr=0xf00000, primask=0, systick_ctrl=7, systick_load=215999,
                 dwt_ctrl=1, gpio_moder_before=0xa8000000, gpio_moder=0xa8000303,
                 gpio_pupdr_before=0x64000000, gpio_pupdr=0x64000000)
    for key, path in [('contract_sha256', CONTRACT), ('stimuli_sha256', STIMULI), ('fixture_sha256', FIR)]:
        begin[key] = hashlib.sha256(path.read_bytes()).hexdigest()
    records = [begin]
    for spec, source in zip(c['cases'], sources):
        name = spec['name']
        records.append(dict(type='case_begin', case=name, samples=4096, block=64, sample_rate_hz=48000,
            table_samples=spec['table_samples'], adc_ccr=0x10000, adc_cr1=1 << 26, adc_cr2=0x13000301,
            adc_smpr2=4, adc_sqr3=0, dac_cr=0x3025, tim_psc=0, tim_arr=2249, tim_ccr2=864, tim_cr2=0x20,
            tim_ccmr1=0x6000, tim_ccer=0x10, adc_dma_cr=0x22d1f, adc_dma_address=0x20030000,
            adc_dma_ndtr=128, adc_dma_par=0x4001204c, dac_dma_cr=0xe032d47,
            dac_dma_address=0x20030200, dac_dma_ndtr=spec['table_samples'], dac_dma_par=0x40007408))
        adc = [source['codes'][n % len(source['codes'])] for n in range(4096)]
        _, y = reference(adc, coeff)
        for block in range(64):
            words = [f'{struct.unpack("<I", struct.pack("<f", value))[0]:08x}' for value in y[block*64:(block+1)*64]]
            records.append(dict(type='chunk', case=name, block=block, first_sample=block*64,
                                adc=adc[block*64:(block+1)*64], output_hex=words,
                                processing_cycles=22000, service_cycles=24000))
        end = dict(type='case_end', case=name, **{'pass': True}, guards=True,
                   captured_blocks=64, produced=64, claimed=64, processed=64, ready=0, inflight=0, adc_stop_ndtr=128)
        end.update({key: 0 for key in ERRORS})
        records.append(end)
    records.append(dict(type='end', **{'pass': True}))
    return records


def encode(records):
    return ('\n'.join(json.dumps(r, separators=(',', ':')) for r in records) + '\n').encode()


def capture_live(port_name, destination, after_reset=False):
    import serial
    raw, buffer = bytearray(), bytearray()
    started = time.monotonic()
    ended = False
    command_sent = not after_reset
    try:
        with serial.Serial(port_name, 115200, timeout=0.5) as port:
            port.reset_input_buffer()
            if after_reset:
                print('Waiting for a fresh Experiment 003 ready frame; arm Single, then press RESET.', flush=True)
            else:
                port.write(b'R')
            while time.monotonic() - started < 120:
                chunk = port.read(port.in_waiting or 1)
                raw.extend(chunk)
                buffer.extend(chunk)
                while b'\n' in buffer:
                    line, _, rest = buffer.partition(b'\n')
                    buffer = bytearray(rest)
                    try:
                        record = json.loads(line)
                    except ValueError:
                        continue
                    if not isinstance(record, dict):
                        continue
                    if not command_sent and record.get('type') == 'ready' and record.get('experiment') == 3:
                        if record.get('setup') is not True:
                            raise ValueError('Target setup failed after RESET; acquisition was not started')
                        # Keep this fresh frame and bytes following it, excluding an older run.
                        raw = bytearray(line + b'\n' + buffer)
                        port.write(b'R')
                        command_sent = True
                        started = time.monotonic()
                        print('RESET ready received; sent R and started one three-case capture.', flush=True)
                    if command_sent and record.get('type') == 'end':
                        ended = True
                if ended:
                    break
            if not ended:
                raise ValueError('Capture timed out; retain partial data and check firmware/wiring')
    finally:
        destination.mkdir(parents=True, exist_ok=True)
        (destination / 'uart.ndjson').write_bytes(raw)
    return bytes(raw)


def save(raw, destination, executable=None):
    summary = analyze(raw)
    destination.mkdir(parents=True, exist_ok=True)
    (destination / 'uart.ndjson').write_bytes(raw)
    (destination / 'summary.json').write_text(json.dumps(summary, indent=2) + '\n', encoding='utf-8', newline='\n')
    patterns = ['experiments/003_dac_adc/src/*.[ch]', 'experiments/003_dac_adc/scripts/*.py',
                'experiments/003_dac_adc/CMakeLists.txt', 'experiments/003_dac_adc/contract.json',
                'experiments/002_adc_dma/src/ownership.[ch]', 'experiments/002_adc_dma/src/telemetry.[ch]',
                'experiments/002_adc_dma/memory.ld', 'experiments/001_fir/scripts/analyze.py',
                'tests/vectors/001_fir/*', 'tests/vectors/003_dac_adc/*']
    hashes = {p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
              for pattern in patterns for p in sorted(ROOT.glob(pattern)) if p.is_file()}
    manifest = dict(base_commit=subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
                    dirty=bool(subprocess.check_output(['git', 'status', '--porcelain'], cwd=ROOT)),
                    source_sha256=hashes, raw_sha256=hashlib.sha256(raw).hexdigest(), evidence_level=summary['evidence_level'])
    if executable:
        manifest['executable_sha256'] = hashlib.sha256(executable.read_bytes()).hexdigest()
        manifest['compiled_sources'] = build_evidence(executable)
    (destination / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8', newline='\n')
    print(f"{summary['evidence_level']} PASS: 3 cases, 12288 sample pairs; "
          f"max absolute error {max(c['max_abs_error'] for c in summary['cases']):.3g}")
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--port')
    source.add_argument('--input', type=Path, help='Existing raw JSON-lines capture')
    source.add_argument('--model', action='store_true', help='Generate explicitly synthetic protocol data')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--elf', type=Path)
    parser.add_argument('--after-reset', action='store_true', help='Wait for fresh target ready before sending R; requires --port')
    args = parser.parse_args()
    if args.after_reset and not args.port:
        parser.error('--after-reset requires --port')
    raw = capture_live(args.port, args.output, args.after_reset) if args.port else (args.input.read_bytes() if args.input else encode(model_records()))
    save(raw, args.output, args.elf)


if __name__ == '__main__':
    main()
