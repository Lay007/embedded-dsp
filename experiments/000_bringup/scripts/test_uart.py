import unittest

from uart import WORKLOADS, log_lines, reports


def frame(tick=35):
    return [
        "DIAG,board=NUCLEO-F767ZI,mcu=STM32F767ZIT6,cpuid=0x411FC270,"
        "device=0x451,revision=0x1001,sysclk_hz=16000000,hclk_hz=16000000,core_hz=16000000,"
        "pclk1_hz=16000000,pclk2_hz=16000000,flash_kib=2048,"
        "fpu=1,icache=0,dcache=0,dwt_available=1,dwt_enabled=1,dwt_running=1,"
        "reset_flags=0x14000000,clock_ok=1",
        "DSP,f32_ok=1,f32_x8=104,f32_reference_x8=104,q15_ok=1,"
        "q15=33554432,q15_reference=33554432",
        *(
            f"TIMING,workload={name},min=17,median=17,p95=17,p99=17,max=17,"
            f"cycles={'|'.join(['17'] * 32)}" for name in WORKLOADS
        ),
        "CLOCK_CHECK,interval_ms=32,cycles=512000,expected_cycles=512000,"
        "elapsed_us=32000,within_2pct=1",
        f"BOOT_OK,hclk_hz=16000000,tick_ms={tick}",
    ]


class ReportsTest(unittest.TestCase):
    def test_decodes_reports_after_partial_frame(self):
        data = list(reports([*frame()[2:], *frame(), *frame(1035)], 16))
        self.assertEqual(len(data), 2)
        self.assertEqual(data[0]["DIAG"]["cpuid"], 0x411FC270)
        self.assertEqual(data[1]["TIMING"]["nop"]["cycles"], [17] * 32)

    def test_rejects_wrong_clock_profile(self):
        with self.assertRaisesRegex(ValueError, "216000000"):
            list(reports(frame(), 216))

    def test_rejects_missing_field(self):
        lines = frame()
        lines[0] = lines[0].replace(",fpu=1", "")
        with self.assertRaisesRegex(ValueError, "missing fpu"):
            list(reports(lines, 16))

    def test_rejects_inconsistent_measurement(self):
        lines = frame()
        lines[2] = lines[2].replace("min=17", "min=1")
        with self.assertRaisesRegex(ValueError, "timing summary"):
            list(reports(lines, 16))

    def test_rejects_dsp_reference_mismatch(self):
        lines = frame()
        lines[1] = lines[1].replace("q15_reference=33554432", "q15_reference=0")
        with self.assertRaisesRegex(ValueError, "CMSIS-DSP"):
            list(reports(lines, 16))

    def test_rejects_missing_heartbeat(self):
        with self.assertRaisesRegex(ValueError, "Consecutive heartbeats"):
            list(reports([*frame(), *frame(2035)], 16))

    def test_ignores_partial_final_serial_line(self):
        lines = [line + "\r\n" for line in frame()]
        lines.extend(["DIAG,protocol=2,board=NUCLEO"])
        self.assertEqual(len(list(reports(log_lines(lines), 16))), 1)
    def test_handles_tick_wraparound(self):
        data = list(reports([*frame(2**32 - 500), *frame(500)], 16))
        self.assertEqual(len(data), 2)


if __name__ == "__main__":
    unittest.main()
