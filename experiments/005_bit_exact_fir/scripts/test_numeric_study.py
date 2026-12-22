"""Rounding and saturation at the edges of the Q1.15 range (needs NumPy)."""

from fractions import Fraction
import unittest

import numpy as np

import numeric_study
import vectors

LSB = 1 << 15


def reference(profile, acc):
    """Round an exact fraction by definition, without the shift formulas."""
    value = Fraction(acc, LSB)
    below = value.numerator // value.denominator
    rest = value - below
    if profile == "floor" or rest < Fraction(1, 2):
        return below
    if rest > Fraction(1, 2) or profile == "half_up":
        return below + 1
    if profile == "half_even":
        return below + below % 2
    return below + 1 if value > 0 else below


class SaturationTest(unittest.TestCase):
    def test_every_profile_around_both_limits(self):
        points = (-32769, -32768.5, -32768, -32767.5, 32766.5, 32767, 32767.5, 32768)
        acc = np.array([int(p * LSB) + d for p in points for d in (-1, 0, 1)], dtype=np.int64)
        for profile, rounded in numeric_study.round_only(acc).items():
            expected = [reference(profile, int(a)) for a in acc]
            self.assertEqual(rounded.tolist(), expected, profile)
            self.assertEqual([vectors.UNCLIPPED[profile](int(a)) for a in acc], expected, profile)
            y, counts = numeric_study.saturate(rounded)
            self.assertEqual(y.tolist(), [min(32767, max(-32768, e)) for e in expected], profile)
            self.assertEqual(counts, {"positive": sum(e > 32767 for e in expected),
                                      "negative": sum(e < -32768 for e in expected),
                                      "max_error_lsb": max(abs(min(32767, max(-32768, e)) - e) for e in expected)})

    def test_first_saturated_accumulator_of_each_profile(self):
        # Written out by hand: the first accumulators that clip upwards and downwards.
        limits = {"half_away": (32767 * LSB + 16384, -32768 * LSB - 16384),
                  "half_even": (32767 * LSB + 16384, -32768 * LSB - 16385),
                  "half_up": (32767 * LSB + 16384, -32768 * LSB - 16385),
                  "floor": (32768 * LSB, -32768 * LSB - 1)}
        for profile, (upper, lower) in limits.items():
            for acc, positive, negative in ((upper - 1, 0, 0), (upper, 1, 0), (lower + 1, 0, 0), (lower, 0, 1)):
                counts = numeric_study.saturate(numeric_study.round_only(np.array([acc]))[profile])[1]
                self.assertEqual((counts["positive"], counts["negative"]), (positive, negative), (profile, acc))

    def test_exact_limits_are_not_saturation(self):
        for value in (32767, -32768):
            for profile, rounded in numeric_study.round_only(np.array([value * LSB])).items():
                y, counts = numeric_study.saturate(rounded)
                self.assertEqual((y[0], counts["positive"], counts["negative"]), (value, 0, 0), profile)

    def test_statistics_exclude_only_clipped_outputs(self):
        acc = np.array([32767 * LSB, 32767 * LSB + 100, 32768 * LSB + 5, -32768 * LSB], dtype=np.int64)
        result = numeric_study.rounding_statistics(acc)
        self.assertEqual(result["half_away"]["saturation"], {"positive": 1, "negative": 0, "max_error_lsb": 1})
        self.assertAlmostEqual(result["half_away"]["max_abs_lsb"], 100 / LSB)


if __name__ == "__main__":
    unittest.main()
