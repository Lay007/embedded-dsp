"""Offline regression checks for the host FIR adapter and portable kernels."""

import importlib.util
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
SPEC = importlib.util.spec_from_file_location("shared", ROOT / "tests/check_shared_fir.py")
shared = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(shared)


class SharedFirTests(unittest.TestCase):
    def test_causal_tail_and_reset(self):
        with tempfile.TemporaryDirectory() as tmp:
            exe = shared.build(Path(tmp))
            # The half-LSB ties straddle the first two-sample boundary.
            h = [16384, -16384]
            x = [1, 0, -1, 0]
            half = 1 / 65536
            expected = [(1, half), (-1, -half), (-1, -half), (1, half)]
            for block in shared.BLOCKS:
                with self.subTest(block=block):
                    rows = shared.execute(exe, h, x, block)
                    shared.check("ties", rows, expected * 2)
            rows = shared.execute(exe, [-32768] * 3, [-32768] * 3 + [0, 0], 2)
            shared.check("wide", rows, [(32767, v) for v in (1, 2, 3, 2, 1)] * 2)

    def test_corrupt_reference_or_output_fails(self):
        for actual in ([], [(1, 0.0)], [(0, 2e-6)], [(0, float("nan"))]):
            with self.subTest(actual=actual), self.assertRaises(ValueError):
                shared.check("corrupt", actual, [(0, 0.0)])
        with self.assertRaises(ValueError):
            shared.check("partition", [(0, 1e-8)], [(0, 0.0)], [(0, 0.0)])
