import copy
import hashlib
import json
from pathlib import Path
import struct
import unittest

from analyze import analyze, clock_check, frames, VECTORS
from generate_vectors import reference


class FirEvidenceTests(unittest.TestCase):
    def test_analytical_reference_and_coefficient_direction(self):
        self.assertEqual(reference([0.5, -0.25, 0.125], [1, 0, 0, 0]), [0.5, -0.25, 0.125, 0])
        self.assertEqual(reference([0.5, -0.25], [1, 1, 1]), [0.5, 0.25, 0.25])

    def test_frozen_oracle_and_full_tail(self):
        vectors = json.loads(VECTORS.read_bytes())
        for case in vectors['cases']:
            self.assertEqual(case['reference'], reference(case['coefficients'], case['input']))
            taps = len(case['coefficients'])
            self.assertEqual(case['input'][-(taps - 1):], [0.0] * (taps - 1))
        impulse = next(c for c in vectors['cases'] if c['name'] == 'impulse')
        self.assertEqual(impulse['reference'][:31], impulse['coefficients'])

    def test_frozen_file_hashes(self):
        root = Path(__file__).resolve().parents[3]
        manifest = json.loads((VECTORS.parent / 'manifest.json').read_text())
        for name, expected in manifest['sha256'].items():
            self.assertEqual(hashlib.sha256((root / name).read_bytes()).hexdigest(), expected)

    def test_complete_host_evidence_and_rejections(self):
        data = json.loads(VECTORS.read_bytes())
        records = [dict(type='begin', experiment=1, protocol=1, platform='host',
                        fixture_sha256=hashlib.sha256(VECTORS.read_bytes()).hexdigest()),
                   dict(type='api', **{'pass': True})]
        for impl in ('c', 'cmsis'):
            for case in data['cases']:
                for block in (*data['blocks'], 0):
                    encoded = [f'{struct.unpack("<I", struct.pack("<f", v))[0]:08x}' for v in case['reference']]
                    records.append(dict(type='check', implementation=impl, case=case['name'],
                                        block=block, failures=0, guards=True, output_hex=encoded))
        records.append(dict(type='end', **{'pass': True}))

        def encode(items):
            return ('\n'.join(json.dumps(item) for item in items) + '\n').encode()

        self.assertEqual(analyze(encode(records))['status'], 'PASS')
        for mutation in ('wrong_value', 'nan', 'missing', 'duplicate', 'guard', 'checksum', 'restart'):
            broken = copy.deepcopy(records)
            if mutation == 'wrong_value':
                broken[2]['output_hex'][0] = '3f800000'
            elif mutation == 'nan':
                broken[2]['output_hex'][0] = '7fc00000'
            elif mutation == 'missing':
                del broken[2]
            elif mutation == 'duplicate':
                broken.insert(2, copy.deepcopy(broken[2]))
            elif mutation == 'guard':
                broken[2]['guards'] = False
            elif mutation == 'checksum':
                broken[0]['fixture_sha256'] = '0' * 64
            else:
                broken.insert(4, copy.deepcopy(broken[0]))
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                analyze(encode(broken))

    def test_truncated_capture_and_malformed_record(self):
        with self.assertRaises(ValueError):
            frames(b'{"type":"begin"}\n{"type":"end"}')
        with self.assertRaises(ValueError):
            frames(b'{"type":"begin"}\ninvalid\n{"type":"end"}\n')
        self.assertEqual(len(frames(b'old fragment\n{"type":"begin"}\n{"type":"end"}\n')), 2)
        self.assertEqual(len(frames(b'123\n{"type":"begin"}\n{"type":"end"}\n')), 2)

    def test_clock_register_validation(self):
        begin = dict(core_hz=216_000_000, clock_ok=True, rcc_cr=0x3000003,
                     rcc_pllcfgr=16 | (432 << 6) | (9 << 24),
                     rcc_cfgr=2 | (2 << 2) | (5 << 10) | (4 << 13),
                     pwr_cr1=0x3C000, pwr_csr1=0x34000, flash_acr=7,
                     scb_ccr=0, scb_cpacr=0xF00000, primask=0,
                     systick_ctrl=7, systick_load=215999, dwt_ctrl=1)
        clock_check(begin)
        for field, value in [('rcc_pllcfgr', 0), ('pwr_cr1', 0), ('flash_acr', 0),
                             ('primask', 1), ('scb_ccr', 0x10000), ('scb_cpacr', 0),
                             ('systick_load', 15999), ('dwt_ctrl', 0)]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                clock_check(dict(begin, **{field: value}))
        begin.update(core_hz=16_000_000, rcc_cr=3, rcc_cfgr=0, flash_acr=0,
                     pwr_cr1=0, pwr_csr1=0, systick_load=15999)
        clock_check(begin)


if __name__ == '__main__':
    unittest.main()
