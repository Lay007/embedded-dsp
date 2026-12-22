"""The analyzer must reject altered evidence, not only accept a good record."""

import json
import os
from pathlib import Path
import unittest

import analyze
import vectors


def edit(raw, match, change):
    """Apply change() to the first record that contains match."""
    lines = raw.splitlines(keepends=True)
    for i, line in enumerate(lines):
        record = json.loads(line)
        if match.items() <= record.items():
            change(record)
            lines[i] = json.dumps(record).encode() + b"\n"
            return b"".join(lines)
    raise AssertionError("record not found")


class VectorTest(unittest.TestCase):
    def test_lock_and_independent_recomputation(self):
        vectors.check()
        self.assertEqual(vectors.verify(), (40, 5196))

    def test_random_full_scale_cases_cannot_separate_nearest_rules(self):
        manifest, _ = vectors.load()
        for case in manifest["cases"]:
            if case["name"].startswith("random_"):
                self.assertEqual(case["differs_from_half_away"]["half_even"], 0)
                self.assertEqual(case["differs_from_half_away"]["half_up"], 0)

    def test_accumulator_width_is_sufficient_and_necessary(self):
        for taps in (1, 4, 9, 31, 63, 127, 65536):
            width = 32 + taps.bit_length() - 1
            peak = taps << 30
            self.assertLess(peak + 16384, 1 << (width - 1))
            self.assertGreaterEqual(peak, 1 << (width - 2))


@unittest.skipUnless(os.environ.get("EXP005_RAW"), "set EXP005_RAW to a kernel record")
class EvidenceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = Path(os.environ["EXP005_RAW"]).read_bytes()

    def rejects(self, match, change):
        with self.assertRaises((ValueError, KeyError)):
            analyze.analyze(edit(self.raw, match, change))

    def test_accepts_original(self):
        self.assertEqual(analyze.analyze(self.raw)["status"], "PASS")

    def test_rejects_output_hash_even_when_device_reports_success(self):
        self.rejects({"type": "check", "implementation": "c_q15"},
                     lambda r: r.update(fnv1a=["00000000", "00000000"]))

    def test_rejects_reset_dependence_and_guard_damage(self):
        self.rejects({"type": "check"}, lambda r: r.update(fnv1a=[r["fnv1a"][0], "0"]))
        self.rejects({"type": "check"}, lambda r: r.update(guards=False))

    def test_rejects_float_word_outside_bound(self):
        self.rejects({"implementation": "c_f32", "block": 64, "case": "tone"},
                     lambda r: r.update(output_hex="3f800000" + r["output_hex"][8:]))

    def test_rejects_missing_check_and_wrong_fixture(self):
        lines = self.raw.splitlines(keepends=True)
        with self.assertRaises(ValueError):
            analyze.analyze(b"".join(lines[:1] + lines[2:]))
        self.rejects({"type": "begin"}, lambda r: r.update(fixture_sha256="0"))


if __name__ == "__main__":
    unittest.main()
