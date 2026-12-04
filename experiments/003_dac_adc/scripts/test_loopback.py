import copy
import hashlib
import json
import math
import unittest

from analyze_loopback import (CONTRACT, FIR, ROOT, STIMULI, analyze, encode,
                              evaluate_case, f32, model_records, reference)


class LoopbackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.records = model_records()
        cls.contract = json.loads(CONTRACT.read_bytes())
        cls.sources = {r['name']: r['codes'] for r in json.loads(STIMULI.read_bytes())['cases']}
        cls.coefficients = json.loads(FIR.read_bytes())['cases'][0]['coefficients']

    def test_frozen_generation_provenance(self):
        manifest = json.loads((STIMULI.parent / 'manifest.json').read_bytes())
        for name, expected in manifest['sha256'].items():
            self.assertEqual(hashlib.sha256((ROOT / name).read_bytes()).hexdigest(), expected)
        self.assertEqual(self.sources['step'][:1024], [1024] * 1024)
        self.assertEqual(self.sources['step'][1024:], [3072] * 3072)
        self.assertEqual(len(self.sources['tone_1k']), 48)

    def test_complete_model_and_response(self):
        result = analyze(encode(self.records))
        self.assertEqual(result['evidence_level'], 'MODEL')
        self.assertEqual(result['cases'][0]['delay_samples'], 15)
        self.assertAlmostEqual(result['cases'][1]['tones'][0]['delay_samples'], 15, places=5)
        self.assertLess(result['cases'][2]['tones'][1]['gain'], 0.01)
        self.assertAlmostEqual(result['cases'][2]['tones'][1]['gain_db'], -59.2516, places=3)

    def test_oracle_uses_recorded_input_with_an_allowed_source_lag(self):
        source = self.sources['tone_1k']
        original = [source[n % 48] for n in range(4096)]
        adc = [original[0]] + original[:-1]
        _, expected = reference(adc, self.coefficients)
        result = evaluate_case('tone_1k', adc, [f32(v) for v in expected])
        self.assertEqual(result['input_fit']['lag_samples'], 1)
        self.assertAlmostEqual(result['tones'][0]['delay_samples'], 15, places=5)

    def test_disconnected_input_fails_even_with_numerically_correct_fir(self):
        adc = [1500] * 4096
        _, expected = reference(adc, self.coefficients)
        with self.assertRaisesRegex(ValueError, 'Physical loopback'):
            evaluate_case('tone_1k', adc, [f32(v) for v in expected])

    def test_independent_delay_gate(self):
        adc = [self.sources['tone_1k'][n % 48] for n in range(4096)]
        _, expected = reference(adc, self.coefficients)
        changed_expectation = dict(self.contract, expected_delay_samples=14)
        with self.assertRaisesRegex(ValueError, 'phase-delay'):
            evaluate_case('tone_1k', adc, [f32(v) for v in expected], changed_expectation)

    def test_protocol_and_numerical_corruption_rejected(self):
        for mutation in ('missing', 'duplicate', 'reordered_adc', 'wrong_output', 'nan',
                         'wrong_gpio', 'wrong_dma', 'underrun', 'truncated', 'restart'):
            broken = copy.deepcopy(self.records)
            first = 2
            if mutation == 'missing':
                del broken[first]
            elif mutation == 'duplicate':
                broken.insert(first, copy.deepcopy(broken[first]))
            elif mutation == 'reordered_adc':
                # Swap measured data across the real step edge but retain its output.
                a, b = broken[2 + 15]['adc'], broken[2 + 16]['adc']
                broken[2 + 15]['adc'], broken[2 + 16]['adc'] = b, a
            elif mutation == 'wrong_output':
                broken[first]['output_hex'][0] = '3f800000'
            elif mutation == 'nan':
                broken[first]['output_hex'][0] = '7fc00000'
            elif mutation == 'wrong_gpio':
                broken[0]['gpio_moder'] ^= 1 << 26
            elif mutation == 'wrong_dma':
                broken[1]['dac_dma_address'] = 0x20000000
            elif mutation == 'underrun':
                next(r for r in broken if r['type'] == 'case_end')['dac_underruns'] = 1
            elif mutation == 'restart':
                broken.insert(10, copy.deepcopy(broken[0]))
            payload = encode(broken)
            if mutation == 'truncated':
                payload = payload[:-1]
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                analyze(payload)

    def test_analytical_oracle_and_float_conversion(self):
        x, y = reference([4095, 0, 0], [0.5, -0.25])
        self.assertEqual(x[0], f32(4095 * f32(1 / 4095)))
        self.assertEqual(y, [x[0] * 0.5, x[0] * -0.25, 0])
        self.assertTrue(math.isfinite(x[0]))


if __name__ == '__main__':
    unittest.main()
