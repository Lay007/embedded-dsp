import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from clock_reports import decode
from external_measurement import analyze
from uart import reports

RESULTS = Path(__file__).resolve().parents[1] / "results"


class ClockReportsTest(unittest.TestCase):
    def capture(self):
        with (RESULTS / "clock-216-fixed" / "uart.txt").open(encoding="ascii") as stream:
            return next(reports(stream, 216))

    def test_timpre_and_bus_dividers(self):
        raw = dict(rcc_cfgr=0x940A, rcc_pllcfgr=0x29006C10, rcc_cr=0x03008183,
                   rcc_dckcfgr1=0, rcc_dckcfgr2=0, pwr_cr1=0x3C000,
                   pwr_csr1=0x34000, flash_acr=7, systick_ctrl=7, systick_load=215999)
        c, timer = decode(raw)
        self.assertEqual((c["hclk_hz"], c["pclk1_hz"], timer), (216000000, 54000000, 108000000))
        raw["rcc_dckcfgr1"] = 1 << 24
        self.assertEqual(decode(raw)[1], 216000000)
        raw["rcc_cfgr"] = (raw["rcc_cfgr"] & ~(7 << 10)) | (6 << 10)
        self.assertEqual(decode(raw)[1], 108000000)

    def test_cli_keeps_different_acquisitions_separate(self):
        script = Path(__file__).with_name("external_measurement.py")
        common = [sys.executable, str(script), "--reports",
                  str(RESULTS / "clock-216-fixed/reports.json"),
                  "--measurements", str(RESULTS / "external-measurements.csv"),
                  "--instrument", "FNIRSI-DSO-TC3"]
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "analysis.json"
            mixed = subprocess.run([*common, "--output", str(output)],
                                   capture_output=True, text=True)
            self.assertNotEqual(mixed.returncode, 0)
            self.assertIn("Acquisition settings differ", mixed.stderr)
            self.assertFalse(output.exists())
            single = subprocess.run([*common, "--observation", "A", "--output", str(output)],
                                    capture_output=True, text=True)
            self.assertEqual(single.returncode, 0, single.stderr)
            result = json.loads(output.read_text())
            self.assertEqual(result["estimated_sysclk_hz"], 219168000)
            self.assertIsNone(result["standard_deviation_hz"])
    def test_external_conversion_and_statistics(self):
        # Synthetic measurements verify the calculation only.
        report = {"CLOCK": {"sysclk_hz": 216000000},
                  "PWM": {"psc": 15, "arr": 999, "timer_hz": 108000000}}
        result = analyze(report, [6750, 6751, 6749])
        self.assertEqual(result["estimated_sysclk_hz"], 216000000)
        self.assertEqual(result["standard_deviation_hz"], 1)
        self.assertIsNone(result["timebase_sysclk_bound_hz"])
        with self.assertRaises(ValueError):
            analyze(report, [float("nan")])

    @unittest.skipUnless((RESULTS / "clock-216-fixed" / "uart.txt").exists(), "hardware capture pending")
    def test_v2_capture_and_register_corruption(self):
        report = self.capture()
        from clock_reports import validate_clock_report
        validate_clock_report(report, 216)
        altered = copy.deepcopy(report)
        altered["REGISTERS"]["rcc_cfgr"] &= ~(3 << 2)
        with self.assertRaisesRegex(ValueError, "decode"):
            validate_clock_report(altered, 216)

    @unittest.skipUnless((RESULTS / "clock-216-fixed" / "uart.txt").exists(), "hardware capture pending")
    def test_rejects_real_counter_test_failure(self):
        report = self.capture()
        from clock_reports import validate_clock_report
        report["HEALTH"]["rollover_ok"] = 0
        with self.assertRaisesRegex(ValueError, "rollover"):
            validate_clock_report(report, 216)


    @unittest.skipUnless((RESULTS / "clock-216-fixed" / "uart.txt").exists(), "hardware capture pending")
    def test_rejects_sequence_gaps_and_resets(self):
        def lines(report):
            output = []
            for kind, value in report.items():
                rows = value.values() if kind == "TIMING" else [value]
                for row in rows:
                    tokens = [kind]
                    for key, field in row.items():
                        text = "|".join(map(str, field)) if isinstance(field, list) else str(field)
                        tokens.append(f"{key}={text}")
                    output.append(",".join(tokens))
            return output

        first = self.capture()
        second = copy.deepcopy(first)
        second["HEALTH"]["sequence"] += 2
        second["HEALTH"]["uptime_ms"] += 2000
        second["BOOT_OK"]["tick_ms"] += 2000
        with self.assertRaisesRegex(ValueError, "sequence"):
            list(reports([*lines(first), *lines(second)], 216))
        second["HEALTH"]["uptime_ms"] = 0
        second["HEALTH"]["sequence"] = 0
        with self.assertRaisesRegex(ValueError, "reset"):
            list(reports([*lines(first), *lines(second)], 216))

if __name__ == "__main__":
    unittest.main()
