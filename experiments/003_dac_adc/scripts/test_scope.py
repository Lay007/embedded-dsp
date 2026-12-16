import copy
import json
import math
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from analyze_loopback import ROOT, encode, model_records
from diagnose_scope import diagnose, fft, spectrum
from repeat_scope import capture, compare, run_stage, validate_connection


def connection(stage='no_probe_before'):
    return dict(stage=stage, operator_confirmed=True,
                loopback='CN7-17/D24/PA4 -> CN10-29/D32/PA0',
                board_power='ST-LINK CN1 USB', ground='disconnected', tip='disconnected',
                power_cycled_before_stage=True, actual_scope_settings={},
                scope_power=None, scope_usb_connected=None, confirmation_note='Synthetic test configuration')


class ScopeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.records = model_records()

    def test_fft_and_spectrum_amplitude(self):
        self.assertEqual(fft([1, 0, 0, 0]), [1 + 0j] * 4)
        values = [7 + 3 * math.sin(2 * math.pi * 12 * n / 256) for n in range(256)]
        rows, info = spectrum(values, 48000)
        self.assertAlmostEqual(rows[12][2], 3, places=4)
        self.assertEqual(info['largest_bins'][0]['bin'], 12)
        self.assertAlmostEqual(info['mean_removed_codes'], 7)

    def test_baseline_first_sample_is_preserved_and_quantified(self):
        raw = (ROOT / 'experiments/003_dac_adc/results/hardware/uart.ndjson').read_bytes()
        with tempfile.TemporaryDirectory() as folder:
            result = diagnose(raw, Path(folder))
            step = result['cases'][0]
            self.assertEqual(result['original_acceptance']['status'], 'PASS')
            self.assertEqual(step['first_sample']['dac_command'], 1024)
            self.assertEqual(step['first_sample']['adc_code'], 1650)
            self.assertGreater(step['first_sample']['fraction_squared_residual'], 0.2)
            self.assertLess(step['rms_excluding_sample0']['rms_codes'], step['residual']['rms_codes'])
            self.assertTrue(step['numerical_fir']['passed'])
            self.assertTrue((Path(folder) / 'step_spectrum_analysis.csv').is_file())

    def test_rejected_capture_stays_failed_with_all_case_diagnostics(self):
        raw = (ROOT / 'experiments/003_dac_adc/results/scope-01-rejected/uart.ndjson').read_bytes()
        with tempfile.TemporaryDirectory() as folder:
            result = diagnose(raw, Path(folder))
            self.assertEqual(result['original_acceptance']['status'], 'FAIL')
            self.assertEqual(len(result['cases']), 3)
            self.assertTrue(all(c['residual']['rms_codes'] > 32 for c in result['cases']))
            self.assertTrue(all(c['numerical_fir']['passed'] for c in result['cases']))

    def test_malformed_duplicate_or_partial_cases_are_not_merged(self):
        for mutation in ('partial', 'duplicate', 'restart', 'bad_word'):
            records = copy.deepcopy(self.records)
            if mutation == 'partial':
                del records[2]
            elif mutation == 'duplicate':
                records[3]['first_sample'] = 0
            elif mutation == 'restart':
                records.insert(5, copy.deepcopy(records[0]))
            else:
                records[2]['output_hex'][0] = '7fc00000'
            with self.subTest(mutation=mutation), tempfile.TemporaryDirectory() as folder:
                result = diagnose(encode(records), Path(folder))
                self.assertEqual(result['original_acceptance']['status'], 'FAIL')
                self.assertNotIn('step', [case['case'] for case in result['cases']])
                self.assertTrue(result['extraction_issues'])

    def test_serial_bytes_survive_read_error_and_no_reset_or_flash_commands(self):
        writes = []
        class Port:
            in_waiting = 0
            def __enter__(self):
                return self
            def __exit__(self, *args):
                pass
            def write(self, data):
                writes.append(data)
            def flush(self):
                pass
            def read(self, size):
                if not hasattr(self, 'read_once'):
                    self.read_once = True
                    return b'{"partial":'
                raise OSError('disconnected')
        with tempfile.TemporaryDirectory() as folder, patch.dict(sys.modules, {'serial': SimpleNamespace(Serial=lambda *a, **k: Port())}):
            with self.assertRaises(OSError):
                capture('TEST', Path(folder))
            self.assertEqual((Path(folder) / 'uart.ndjson').read_bytes(), b'{"partial":')
            self.assertEqual(writes, [b'R'])

    def test_repetitions_continue_after_failure_and_refuse_overwrite(self):
        raw = (ROOT / 'experiments/003_dac_adc/results/hardware/uart.ndjson').read_bytes()
        attempts = []
        def fake_capture(port, folder):
            attempts.append(folder.name)
            (folder / 'uart.ndjson').write_bytes(b'{"partial":' if len(attempts) == 1 else raw)
            if len(attempts) == 1:
                raise ValueError('timeout')
        with tempfile.TemporaryDirectory() as folder, patch('repeat_scope.capture', fake_capture):
            output = Path(folder) / 'stage'
            info = run_stage('TEST', output, 'no_probe_before', connection(), repeats=2, delay=0)
            self.assertEqual([r['status'] for r in info['runs']], ['FAIL', 'PASS'])
            self.assertEqual((output / 'run-001/uart.ndjson').read_bytes(), b'{"partial":')
            run = json.loads((output / 'run-001/run.json').read_bytes())
            self.assertIn('capture_error', run)
            self.assertIn('uart.ndjson', run['artifact_sha256'])
            with self.assertRaises(FileExistsError):
                run_stage('TEST', output, 'no_probe_before', connection(), repeats=1)
            result = compare([output], Path(folder) / 'comparison')
            self.assertFalse(result['complete_ordered_cycle'])
            self.assertEqual(len(result['excluded']), 1)
            step = next(g for g in result['stages'][0]['groups'] if g['case'] == 'step' and g['group'] == 'subsequent')
            self.assertEqual(step['count'], 1)
            self.assertAlmostEqual(step['metrics']['rms_codes']['median'], 19.479605583780987)
            self.assertEqual(result['pending_stages'], ['ground_only', 'probe_battery', 'no_probe_after'])

    def test_model_cannot_pass_a_live_series_or_enter_target_comparison(self):
        def fake_capture(port, folder):
            (folder / 'uart.ndjson').write_bytes(encode(self.records))
        with tempfile.TemporaryDirectory() as folder, patch('repeat_scope.capture', fake_capture):
            output = Path(folder) / 'stage'
            info = run_stage('TEST', output, 'no_probe_before', connection(), repeats=1, delay=0)
            self.assertEqual(info['runs'][0]['status'], 'FAIL')
            result = compare([output], Path(folder) / 'comparison')
            self.assertEqual(len(result['excluded']), 1)
            self.assertEqual(result['stages'][0]['groups'], [])

    def test_operator_interruption_is_retained_and_stops_series(self):
        def interrupt(port, folder):
            (folder / 'uart.ndjson').write_bytes(b'partial')
            raise KeyboardInterrupt
        with tempfile.TemporaryDirectory() as folder, patch('repeat_scope.capture', interrupt):
            output = Path(folder) / 'stage'
            info = run_stage('TEST', output, 'no_probe_before', connection(), repeats=5, delay=0)
            self.assertTrue(info['interrupted'])
            self.assertEqual(len(info['runs']), 1)
            self.assertEqual(info['runs'][0]['status'], 'FAIL')

    def test_return_control_requires_battery_and_no_usb(self):
        data = connection('no_probe_after')
        with self.assertRaises(ValueError):
            validate_connection('no_probe_after', data)
        data.update(scope_power='battery', scope_usb_connected=False)
        validate_connection('no_probe_after', data)

    def test_connected_scope_requires_actual_battery_confirmation(self):
        data = connection('probe_battery')
        data.update(ground='CN10-27/GND', tip='CN7-17/D24/PA4')
        with self.assertRaises(ValueError):
            validate_connection('probe_battery', data)
        data.update(scope_power='battery', scope_usb_connected=False)
        validate_connection('probe_battery', data)


if __name__ == '__main__':
    unittest.main()
