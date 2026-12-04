import copy
import hashlib
import json
import math
import struct
import unittest

from analyze_stream import analyze, f32, sample_error, ROOT, VECTORS, validate_configuration


def configuration():
    return dict(type='begin', experiment=2, protocol=1, board='NUCLEO-F767ZI',
                fixture_sha256=hashlib.sha256(VECTORS.read_bytes()).hexdigest(),
                core_hz=216000000, clock_ok=True, rcc_cr=0x3000003,
                rcc_pllcfgr=16 | (432 << 6) | (9 << 24),
                rcc_cfgr=2 | (2 << 2) | (5 << 10) | (4 << 13),
                pwr_cr1=0x3C000, pwr_csr1=0x34000, flash_acr=7, scb_ccr=0,
                scb_cpacr=0xF00000, primask=0, systick_ctrl=7, systick_load=215999, dwt_ctrl=1,
                sample_rate_hz=48000, block=64, adc_channel=17, adc_ccr=0x810000,
                adc_cr1=1 << 26, adc_cr2=0x1B000301, adc_smpr1=7 << 21, adc_sqr3=17,
                tim_psc=0, tim_arr=2249, tim_cr2=0x20, dma_par=0x4001204C,
                dma_cr=0x22D1F, dma_address=0x20023400, dma_ndtr=127)


def sample(phase, sequence):
    coeff = json.loads(VECTORS.read_bytes())['cases'][0]['coefficients']
    prefix, adc = [0] * 30, [1500] * 64
    x = [f32(value * f32(1 / 4095)) for value in prefix + adc]
    y = [math.fsum(coeff[k] * x[n - k] for k in range(31)) for n in range(30, 94)]
    return dict(type='sample', phase=phase, sequence=sequence, prefix=prefix, adc=adc,
                output_hex=[f'{struct.unpack("<I", struct.pack("<f", v))[0]:08x}' for v in y])


def record(phase, elapsed, kind='status'):
    produced = int(elapsed * 0.75)
    lost = 3 if phase == 'overload' and elapsed >= 3000 else 0
    return dict(type=kind, phase=phase, elapsed_ms=elapsed, produced=produced,
                claimed=produced - lost, processed=produced - lost, overwritten=lost,
                gaps=lost, ready=0, inflight=0, order_errors=0, dma_errors=0, adc_overruns=0,
                coalesced=0, irq_late=0, copy_rejects=0, max_copy_cycles=3000, max_irq_delta=288100,
                filter_resets=int(lost > 0), finite_errors=0, range_errors=0, deadline_misses=0,
                min_cycles=18000, max_cycles=22000, sum_cycles=(produced - lost) * 20000,
                max_service_cycles=25000, adc_min=1498, adc_max=1502,
                adc_sum=(produced - lost) * 64 * 1500, last_sequence=produced,
                telemetry_drops=0, stale_deferred=int(lost > 0), guards=True)


def session():
    records = [configuration()]
    for phase in ('normal', 'overload'):
        records.append(record(phase, 0, 'phase_begin'))
        records.append(sample(phase, 1))
        for elapsed in range(1000, 10000, 1000):
            records.append(record(phase, elapsed))
            if phase == 'overload' and elapsed == 2000:
                records.append(dict(type='injection', phase=phase, delay_cycles=1080000))
        records.append(sample(phase, 7000))
        records.append(record(phase, 10000, 'phase_end'))
    records.append(dict(type='end', **{'pass': True}))
    return records


def encoded(records):
    return ('\n'.join(json.dumps(r) for r in records) + '\n').encode()


class StreamTests(unittest.TestCase):
    def test_replay_retained_hardware_failures(self):
        for name in ('smoke', 'stop-check'):
            directory = ROOT / 'experiments/002_adc_dma/results' / name
            with self.subTest(run=name), self.assertRaisesRegex(ValueError, 'Streaming error'):
                analyze((directory / 'uart.ndjson').read_bytes(),
                        json.loads((directory / 'capture.json').read_bytes()))

    def test_replay_verified_hardware_smoke(self):
        directory = ROOT / 'experiments/002_adc_dma/results/smoke-verified'
        result = analyze((directory / 'uart.ndjson').read_bytes(),
                         json.loads((directory / 'capture.json').read_bytes()))
        self.assertEqual(result['run_kind'], 'SMOKE')
        self.assertEqual(result['phases']['normal']['final']['overwritten'], 0)
        self.assertEqual(result['phases']['overload']['final']['gaps'], 4)

    def test_hardware_mapping(self):
        good = configuration()
        validate_configuration(good)
        for key, bad in [('dma_address', 0x20000000), ('dma_address', 0x20023402),
                         ('adc_cr2', 0x16000301), ('tim_arr', 2248),
                         ('adc_smpr1', 0), ('scb_ccr', 0x10000)]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate_configuration(dict(good, **{key: bad}))

    def test_numerical_snapshot_and_rejections(self):
        coeff = json.loads(VECTORS.read_bytes())['cases'][0]['coefficients']
        good = sample('normal', 1)
        self.assertLess(sample_error(good, coeff), 2e-6)
        for word in ('7fc00000', '3f800000'):
            broken = copy.deepcopy(good)
            broken['output_hex'][0] = word
            with self.assertRaises(ValueError):
                sample_error(broken, coeff)
        broken = copy.deepcopy(good)
        broken['adc'][0] = 4096
        with self.assertRaises(ValueError):
            sample_error(broken, coeff)

    def test_smoke_is_not_stability(self):
        capture = dict(requested_normal_seconds=10, normal_begin_s=0.1, finish_command_s=10.1, normal_end_s=10.2)
        result = analyze(encoded(session()), capture)
        self.assertEqual(result['run_kind'], 'SMOKE')
        self.assertEqual(result['phases']['overload']['final']['overwritten'], 3)
        with self.assertRaises(ValueError):
            analyze(encoded(session()), dict(capture, requested_normal_seconds=600))

    def test_rejects_loss_missing_statuses_and_failed_control(self):
        capture = dict(requested_normal_seconds=10, normal_begin_s=0.1, finish_command_s=10.1, normal_end_s=10.2)
        for mutation in ('normal_loss', 'normal_deferral', 'dma_error', 'missing_status', 'bad_accounting',
                         'no_injection', 'no_drop', 'no_end', 'restart', 'duplicate_sample'):
            broken = session()
            if mutation == 'normal_loss':
                broken[3]['overwritten'] = 1
            elif mutation == 'normal_deferral':
                broken[3]['stale_deferred'] = 1
            elif mutation == 'dma_error':
                broken[3]['dma_errors'] = 1
            elif mutation == 'missing_status':
                del broken[3:6]
            elif mutation == 'bad_accounting':
                broken[3]['produced'] += 1
            elif mutation == 'no_injection':
                broken = [r for r in broken if r['type'] != 'injection']
            elif mutation == 'no_drop':
                for r in broken:
                    if r.get('phase') == 'overload' and 'overwritten' in r:
                        r.update(overwritten=0, gaps=0, filter_resets=0)
                        r['claimed'] = r['processed'] = r['produced']
            elif mutation == 'no_end':
                broken.pop()
            elif mutation == 'restart':
                broken.insert(6, configuration())
            else:
                broken.insert(3, copy.deepcopy(broken[2]))
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                analyze(encoded(broken), capture)


if __name__ == '__main__':
    unittest.main()
