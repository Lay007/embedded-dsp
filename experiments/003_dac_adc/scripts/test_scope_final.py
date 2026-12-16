import cmath
import json
import math
from pathlib import Path
import tempfile
import unittest

from finalize_scope_study import finalize, load_stage, periodogram, power_change, power_metrics, summarize_group


class FinalScopeTests(unittest.TestCase):
    def test_rms_and_power_db_agree_for_doubling_amplitude(self):
        result = power_change(100, 25)
        self.assertEqual(result['rms_ratio'], 2)
        self.assertEqual(result['power_ratio'], 4)
        self.assertAlmostEqual(result['rms_change_db'], 6.020599913279624)
        self.assertAlmostEqual(result['power_change_db'], result['rms_change_db'])
        self.assertAlmostEqual(power_change(25, 100)['power_change_db'], -6.020599913279624)
        with self.assertRaises(ValueError):
            power_change(0, 1)

    def test_median_power_rms_is_distinct_from_median_of_four_rms_values(self):
        selected = [dict(late=power_metrics([value, -value])) for value in (1, 2, 3, 4)]
        group = summarize_group(selected, 'late')
        self.assertEqual(group['median_power_codes2'], 6.5)
        self.assertAlmostEqual(group['power_equivalent_rms_codes'], math.sqrt(6.5))
        self.assertEqual(group['median_rms_codes'], 2.5)

    def test_psd_matches_independent_direct_dft_and_parseval(self):
        values = [3, 0, -2, 1, 4, -1, 0, 2]
        rate = 80
        density, info = periodogram(values, rate)
        mean = sum(values) / len(values)
        window = [0.5 - 0.5 * math.cos(2 * math.pi * n / 7) for n in range(8)]
        energy = sum(w * w for w in window)
        for k, value in enumerate(density):
            direct = sum((v - mean) * w * cmath.exp(-2j * math.pi * k * n / 8)
                         for n, (v, w) in enumerate(zip(values, window)))
            expected = abs(direct)**2 / (rate * energy) * (1 if k in (0, 4) else 2)
            self.assertAlmostEqual(value, expected, places=13)
        self.assertLess(info['parseval_relative_error'], 1e-12)
        self.assertAlmostEqual(sum(density) * 10, info['window_weighted_power_codes2'])

    def test_nyquist_is_not_doubled_and_constant_offset_is_removed(self):
        values = [7 + (-1)**n for n in range(64)]
        density, info = periodogram(values, 48000)
        self.assertAlmostEqual(info['integrated_power_codes2'], 1)
        self.assertAlmostEqual(info['mean_removed_codes'], 7)
        window_sum = sum(0.5 - 0.5 * math.cos(2 * math.pi * n / 63) for n in range(64))
        self.assertAlmostEqual(density[-1], window_sum**2 / (48000 * info['window_energy']))
        zero, zero_info = periodogram([9] * 64)
        self.assertEqual(zero, [0] * 33)
        self.assertEqual(zero_info['integrated_power_codes2'], 0)

    def test_zero_padding_preserves_integrated_windowed_power(self):
        density, info = periodogram([math.sin(2 * math.pi * n / 12) for n in range(96)])
        self.assertEqual(info['fft_samples'], 128)
        self.assertEqual(len(density), 65)
        self.assertLess(info['parseval_relative_error'], 1e-12)
        with self.assertRaises(ValueError):
            periodogram([1, 2])

    def test_reject_duplicate_directory_before_aggregating(self):
        source = Path(__file__).resolve().parents[1] / 'results/scope-study/no_probe_before'
        info = json.loads((source / 'stage.json').read_bytes())
        info['runs'][1]['directory'] = 'run-001'
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for i in range(1, 6):
                (root / f'run-{i:03d}').mkdir()
            (root / 'stage.json').write_text(json.dumps(info))
            with self.assertRaisesRegex(ValueError, 'distinct'):
                load_stage(root)

    def test_reject_wrong_repetition_time_or_missing_hash(self):
        source = Path(__file__).resolve().parents[1] / 'results/scope-study/no_probe_before'
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for i in range(1, 6):
                (root / f'run-{i:03d}').mkdir()
            for name in ('stage.json', 'connection.json'):
                (root / name).write_bytes((source / name).read_bytes())
            for field, value, message in [('repetition', 2, 'connection'), ('artifact_sha256', {}, 'inventory'),
                                          ('completed_utc', '2000-01-01T00:00:00+00:00', 'chronology')]:
                with self.subTest(field=field):
                    name = 'run-001/run.json'
                    run = json.loads((source / name).read_bytes())
                    run[field] = value
                    (root / name).write_text(json.dumps(run))
                    with self.assertRaisesRegex(ValueError, message):
                        load_stage(root)

    def test_missing_stages_are_rejected_before_output_creation(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / 'final'
            with self.assertRaisesRegex(ValueError, 'all four stages'):
                finalize([], output)
            self.assertFalse(output.exists())


if __name__ == '__main__':
    unittest.main()
