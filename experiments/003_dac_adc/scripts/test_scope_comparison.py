import csv
import hashlib
from pathlib import Path
import shutil
import tempfile
import unittest

from analyze_loopback import ROOT
from compare_scope_residuals import compare_residuals, quantile
from diagnose_scope import diagnose, write_json


class ResidualComparisonTests(unittest.TestCase):
    def test_quantile_uses_linear_interpolation_without_rounding_bins(self):
        self.assertEqual(quantile([-3, 1, 9, 5], 0.5), 3)
        self.assertEqual(quantile([-3, 1, 9, 5], 0.25), 0)
        self.assertEqual(quantile([7], 0.99), 7)

    def make_stage(self, root):
        stage = root / 'stage'
        first = stage / 'run-001'
        first.mkdir(parents=True)
        raw = (ROOT / 'experiments/003_dac_adc/results/hardware/uart.ndjson').read_bytes()
        diagnose(raw, first)
        write_json(first / 'run.json', dict(artifact_sha256={p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                                                            for p in first.iterdir() if p.is_file()}))
        shutil.copytree(first, stage / 'run-002')
        shutil.copytree(first, stage / 'run-003')
        write_json(stage / 'stage.json', dict(stage='no_probe_before', runs=[
            dict(repetition=index, directory=f'run-{index:03d}', status='PASS' if index != 3 else 'FAIL')
            for index in (1, 2, 3)]))
        return stage

    def test_comparison_keeps_failed_runs_and_separates_first_from_subsequent(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            stage = self.make_stage(root)
            output = root / 'comparison'
            result = compare_residuals([stage], output)
            self.assertEqual(len(result['runs']), 9)
            self.assertEqual(sum(r['original_run_status'] == 'FAIL' for r in result['runs']), 3)
            first = next(g for g in result['groups'] if g['case'] == 'step' and g['group'] == 'first')
            subsequent = next(g for g in result['groups'] if g['case'] == 'step' and g['group'] == 'subsequent')
            self.assertEqual(first['runs'], 1)
            self.assertEqual(subsequent['runs'], 2)
            self.assertAlmostEqual(first['metrics']['rms_codes']['median'], 16.694597758038594)
            self.assertEqual(first['metrics'], subsequent['metrics'])
            with (output / 'step_histogram_median.csv').open(encoding='utf-8') as stream:
                rows = list(csv.DictReader(stream))
            self.assertAlmostEqual(sum(float(r['no_probe_before']) for r in rows), 1)
            self.assertTrue((output / 'manifest.json').is_file())
            with self.assertRaises(FileExistsError):
                compare_residuals([stage], output)

    def test_changed_source_artifact_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            stage = self.make_stage(root)
            (stage / 'run-001/step_residual.csv').write_text('changed', encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'Artifact hash mismatch'):
                compare_residuals([stage], root / 'comparison')


if __name__ == '__main__':
    unittest.main()
