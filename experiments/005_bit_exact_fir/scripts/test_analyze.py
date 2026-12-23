"""The analyzer must reject altered evidence, not only accept a good record."""

import contextlib
import hashlib
import importlib.util
import io
import itertools
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

import analyze
import baseline
import session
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


def remove(raw, match):
    lines = raw.splitlines(keepends=True)
    kept = [line for line in lines if not match.items() <= json.loads(line).items()]
    if len(kept) != len(lines) - 1:
        raise AssertionError("expected exactly one record")
    return b"".join(kept)


def dump(records):
    return b"".join(json.dumps(r, separators=(",", ":")).encode() + b"\n" for r in records)


def board_cycles(implementation, block, call=0):
    """Made-up but ordinary times: every 97th call contains a SysTick."""
    per_sample = {"empty": 0, "c_f32": 300, "cmsis_f32": 200, "c_q15": 280, "dual_q15": 250, "cmsis_q15": 110}
    return 100 + per_sample[implementation] * block + 90 * (call % 97 == 0)


def timing_record(data, implementation, block):
    return {"type": "timing", "data": data, "implementation": implementation, "block": block, "warmup": 8, "taps": 31,
            "output_fnv1a": analyze.timed_hash(data, implementation, block)[0],
            "cycles": [board_cycles(implementation, block, r) for r in range(1000)]}


IMAGE = "0" * 64


def trace_record(data, implementation, block, series, image=IMAGE):
    """What trace_m7.py writes for a series in which every call did its work."""
    idle, kernel = implementation == "empty", analyze.KERNELS[implementation]
    size = 0 if idle else block * (2 if implementation in analyze.PROFILE else 4)
    products = 0 if idle else (32 if implementation == "cmsis_q15" else 31) * block
    call = {"instructions": 10 + 2 * products, "multiplies": products, "products": products,
            "output_bytes_written_by": {kernel: size} if size else {},
            "reads_of_flash_taps": 31 * block if (data, implementation) == ("exp001", "c_f32") else 0}
    return {"type": "trace", "series": series, "intervals": [[1008, ["read", kernel, "read"]]], "after_last_interval": [],
            "arguments": [[1008, ["context", "input", "output", block]]],
            "elapsed": timing_record(data, implementation, block)["cycles"],
            "output_changes": [[1000, [0, size] if size else []]],
            "sampled_calls": [{"call": c, **call} for c in analyze.expected_calls(image, series)]}


def benchmark_record(change=lambda key, trace: None, image=IMAGE):
    """An emulator frame without the numeric checks."""
    begin = {"type": "begin", "experiment": 5, "protocol": 3, "platform": "unicorn-cortex-m7", "mode": "benchmark",
             "compiler": "none", "fixture_sha256": vectors.digest(vectors.SNAPSHOT / "manifest.json"), "trace": 2,
             "elf_sha256": image}
    records = [begin]
    for series, key in enumerate(sorted(analyze.timing_keys())):
        records += [timing_record(*key), trace_record(*key, series, image)]
        change(key, records[-1])
    return dump([*records, {"type": "end", "pass": True}])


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


class TimingTest(unittest.TestCase):
    """Benchmark records come from Arm images; these run on any host."""

    def test_hash_matches_a_plain_simulation(self):
        # Every call is filtered separately, without the settled-output shortcut.
        # Agreement does not show sensitivity; the next test and firmware_mutation.py do.
        case = vectors.load()[1]["random_lowpass"]
        acc = vectors.convolve(case["taps"], case["x"][:32] * 1008)
        value = 0x811C9DC5
        for r in range(1008):
            outputs = [vectors.ROUND["floor"](a) & 0xFFFF for a in acc[32 * r:32 * r + 32]]
            for word in (r & 0xFFFF, r >> 16, *outputs):
                for byte in (word & 0xFF, word >> 8):
                    value = (value ^ byte) * 0x01000193 % 2**32
        self.assertEqual(analyze.timed_hash("q15_taps", "cmsis_q15", 32)[0], f"{value:08x}")

    def test_hash_depends_on_the_timed_calls(self):
        """D6: the old checksum ignored them. firmware_mutation.py repeats this on real images."""
        def extend(value, first, calls):
            for r, block in enumerate(calls, first):
                value = analyze.fnv1a_update(analyze.fnv1a_update(value, r.to_bytes(4, "little")), block)
            return value

        for implementation in ("c_q15", "c_f32"):
            for block in analyze.TIMED_BLOCKS:
                key = "q15_taps", implementation, block
                blocks, _ = analyze.timed_blocks(*key)
                good, wanted = blocks[-1], int(analyze.timed_hash(*key)[0], 16)
                warm = extend(2166136261, 0, [blocks[min(r, len(blocks) - 1)] for r in range(8)])
                almost = extend(warm, 8, [good] * 999)
                self.assertEqual(extend(almost, 1007, [good]), wanted, key)
                self.assertNotEqual(extend(warm, 8, [bytes(len(good))] * 1000), wanted, key)
                self.assertNotEqual(almost, wanted, key)
                self.assertNotEqual(extend(almost, 1008, [good]), wanted, key)
                for bad in (bytes([good[0] ^ 1]) + good[1:], bytes(b ^ 0xFF for b in good), blocks[0]):
                    self.assertNotEqual(extend(almost, 1007, [bad]), wanted, key)

    def test_accepts_valid_and_rejects_altered_records(self):
        for data, implementation, block in (("q15_taps", "c_q15", 16), ("q15_taps", "cmsis_f32", 32),
                                            ("exp001", "c_f32", 64), ("exp001_ram", "c_f32", 16), ("exp001", "empty", 16)):
            good = timing_record(data, implementation, block)
            analyze.check_timing(good)
            for change in ({"output_fnv1a": "00000000"}, {"output_fnv1a": int(good["output_fnv1a"], 16)},
                           {"cycles": good["cycles"][1:]}, {"warmup": 7},
                           {"cycles": [0] + good["cycles"][1:]}, {"cycles": [1.5] + good["cycles"][1:]},
                           {"taps": 32}, {"block": 17}, {"data": "other"}, {"block": float(block)}, {"note": 1},
                           {"cycles": [True] + good["cycles"][1:]}, {"cycles": [-5] + good["cycles"][1:]},
                           {"cycles": [2**32] + good["cycles"][1:]}, {"cycles": good["cycles"] + [100]}):
                with self.assertRaises(ValueError, msg=str(change)[:40]):
                    analyze.check_timing({**good, **change})

    def test_records_of_the_linear_checksum_are_refused(self):
        begin = {"type": "begin", "experiment": 5, "protocol": 2, "platform": "host"}
        raw = b"".join(json.dumps(r).encode() + b"\n" for r in (begin, {"type": "end", "pass": True}))
        with self.assertRaisesRegex(analyze.EvidenceError, "protocol"):
            analyze.analyze(raw)

    def test_statistics_and_deadline_budget(self):
        stats = analyze.timing_statistics(list(range(1000, 0, -1)), 16, 216_000_000)
        self.assertEqual(stats["cycles"], {"min": 1, "median": 500.5, "p95": 950, "p99": 990, "max_observed": 1000})
        self.assertEqual(stats["median_of_first_101"], 950)
        self.assertEqual(stats["budget_cycles_at_48_khz"], 72_000)
        self.assertAlmostEqual(stats["observed_deadline_margin"], 1 - 1000 / 72_000)


class TraceTest(unittest.TestCase):
    """D11: the emulator has to have seen the right kernel inside every timed interval."""

    def refuses(self, reason, change, where=("q15_taps", "c_q15", 32)):
        raw = benchmark_record(lambda key, trace: change(trace) if key == where else None)
        with self.assertRaisesRegex(analyze.EvidenceError, reason):
            analyze.analyze(raw, "benchmark")

    def test_accepts_a_complete_trace(self):
        result = analyze.analyze(benchmark_record(), "benchmark")
        self.assertEqual({k: v for k, v in result["execution"].items() if k != "series"},
                         {"measured_kernel_calls": 34_000, "warm_up_kernel_calls": 272, "empty_calls": 8_064,
                          "counter_reads": 84_672, "calls_observed_by_instruction": 168})
        self.assertEqual((result["evidence_level"], result["evidence"]["performance"]), ("HOST", "not measured"))
        with self.assertRaises(analyze.EvidenceError):
            analyze.analyze(benchmark_record())  # never a substitute for the numeric checks

    def test_refuses_other_calls(self):
        good, other = ["read", "fir_q15_process", "read"], ["read", "fir_q15_process_dual", "read"]
        for intervals in ([[8, good], [1000, ["read", "read"]]], [[1008, other]], [[1007, good]], [[1009, good]],
                          [[500, good], [1, other], [507, good]], [[1007, good], [1, ["read", "read"]]], [], None,
                          [[1008, ["read", "fir_q15_process", "fir_q15_process", "read"]]],
                          [[1008, ["fir_q15_process", "read", "read"]]], [[1008, ["read", "fir_q15_process"]]]):
            with self.subTest(intervals):
                self.refuses("." if intervals is None else "exactly one call of fir_q15_process", lambda t: t.update(intervals=intervals))
        self.refuses("after the last", lambda t: t.update(after_last_interval=["fir_q15_process"]))
        self.refuses("exactly one call of empty_process", lambda t: t.update(intervals=[[1008, good]]), ("exp001", "empty", 16))

    def test_refuses_other_arguments_times_and_outputs(self):
        self.refuses("another length", lambda t: t.update(arguments=[[1008, ["context", "input", "output", 16]]]))
        self.refuses("other buffers", lambda t: t.update(arguments=[[1008, ["context", "input", "0x20000100", 32]]]))
        self.refuses("does not belong", lambda t: t["elapsed"].__setitem__(999, 1))
        self.refuses("does not belong", lambda t: t["elapsed"].reverse())
        for changes in ([[1000, []]], [[999, [0, 64]], [1, []]], [[1000, [0, 62]]], [[1000, [0, 128]]]):
            self.refuses("exactly its output block", lambda t: t.update(output_changes=changes))
        for change in ({"products": 31 * 32 - 1}, {"products": 31 * 32 + 1}, {"instructions": 0}, {"instructions": 900},
                       {"multiplies": 0}, {"multiplies": 495}, {"multiplies": 993}, {"multiplies": "x"}, {"output_bytes_written_by": {"memcpy": 64}},
                       {"output_bytes_written_by": {"fir_q15_process": 62, "memcpy": 2}}, {"output_bytes_written_by": {}},
                       {"reads_of_flash_taps": 1}, {"call": True}, {"products": 1e4},
                       {"note": 1}):
            with self.subTest(change):
                self.refuses(".", lambda t: t["sampled_calls"][1].update(change))
        self.refuses("wrong memory", lambda t: t["sampled_calls"][0].update(reads_of_flash_taps=0), ("exp001", "c_f32", 16))
        self.refuses("wrong memory", lambda t: t["sampled_calls"][0].update(reads_of_flash_taps=9), ("exp001_ram", "c_f32", 16))

    def test_selected_calls(self):
        """D17: the values were computed with sha256sum and shell arithmetic, not with this code."""
        for image, series, calls in (
                (0, 0, [8, 466, 773, 1007]), (0, 41, [8, 486, 725, 1007]), (1, 7, [8, 359, 738, 1007]),
                (0x9418e84b26993bb195d6fe17b09a8f02f6049bca323bde2b394ed98d3dfca8d5, 5, [8, 147, 991, 1007]),
                (0, 24, [8, 211, 944, 1007]), (28, 11, [8, 257, 258, 1007])):
            with self.subTest((image, series)):
                self.assertEqual(analyze.expected_calls(f"{image:064x}", series), calls)
        # The first rule reduced both numbers modulo 998 and kept three calls here.
        for image in range(40):
            for series in range(42):
                calls = analyze.expected_calls(f"{image:064x}", series)
                self.assertEqual((len(set(calls)), calls[0], calls[-1]), (4, 8, 1007))
                self.assertTrue(8 < calls[1] < calls[2] < 1007)

    @unittest.skipUnless(importlib.util.find_spec("unicorn"), "needs requirements.txt")
    def test_both_programs_select_the_same_calls(self):
        import trace_m7
        for image in range(40):
            for series in range(42):
                self.assertEqual(sorted(trace_m7.choose(f"{image:064x}", series)), analyze.expected_calls(f"{image:064x}", series))

    def test_refuses_another_selection(self):
        """D17: 126 instead of 168 observed calls passed."""
        for change in (lambda c: c.pop(0), lambda c: c.pop(1), lambda c: c.pop(3), lambda c: c.clear(), lambda c: c.__delitem__(slice(1, 3)),
                       lambda c: c.__setitem__(2, c[1]), lambda c: c.append(c[1]), lambda c: c.append({**c[1], "call": 500}),
                       lambda c: c[1].update(call=c[1]["call"] + 1), lambda c: c[2].update(call=1008), lambda c: c[0].update(call=7),
                       lambda c: c.reverse()):
            self.refuses("not those that image and series select", lambda t: change(t["sampled_calls"]))
        with self.assertRaisesRegex(analyze.EvidenceError, "not those that image and series select"):
            analyze.analyze(benchmark_record(lambda key, trace: trace["sampled_calls"].pop(1)), "benchmark")

    def test_a_trace_belongs_to_one_series_and_one_image(self):
        lines = benchmark_record().splitlines(keepends=True)
        # The calls of another series, with and without its number.
        other = json.loads(lines[4])
        for number, reason in ((other["series"], "does not belong to series"), (0, "not those that image and series select")):
            def change(trace):
                trace.update(series=number, sampled_calls=[{**c, "call": o["call"]} for c, o in
                                                           zip(trace["sampled_calls"], other["sampled_calls"])])
            with self.assertRaisesRegex(analyze.EvidenceError, reason):
                analyze.analyze(benchmark_record(lambda key, trace: change(trace) if trace["series"] == 0 else None), "benchmark")
        # All traces of another image, or another image named in the first record.
        foreign = benchmark_record(image="1" * 64)
        analyze.analyze(foreign, "benchmark", image="1" * 64)
        for raw in (b"".join([lines[0], *foreign.splitlines(keepends=True)[1:]]), foreign.replace(b"1" * 64, b"2" * 64)):
            with self.assertRaisesRegex(analyze.EvidenceError, "not those that image and series select"):
                analyze.analyze(raw, "benchmark")
        with self.assertRaisesRegex(analyze.EvidenceError, "belongs to another image"):
            analyze.analyze(foreign, "benchmark", image=IMAGE)

    def test_every_series_needs_its_own_trace(self):
        lines = benchmark_record().splitlines(keepends=True)
        for altered in (lines[:2] + lines[3:], lines[:3] + lines[2:], lines[:1] + [lines[2], lines[1]] + lines[3:],
                        [line for line in lines if b'"type":"trace"' not in line],
                        [lines[0].replace(b'"trace":2', b'"trace":1')] + lines[1:],
                        [lines[0].replace(b'"trace":2,', b"")] + lines[1:]):
            with self.assertRaises(analyze.EvidenceError):
                analyze.analyze(b"".join(altered), "benchmark")
        # Two series of the same kernel and block cannot change places.
        with self.assertRaises(analyze.EvidenceError):
            analyze.analyze(b"".join(lines[:1] + [lines[1], lines[4]] + [lines[3], lines[2]] + lines[5:]), "benchmark")


class DurationTest(unittest.TestCase):
    """D12: impossible times fail, suspicious ones are listed, unusual ones stay valid."""

    def findings(self, change=lambda key, cycles: cycles):
        timings = {}
        for key in analyze.timing_keys():
            record = timing_record(*key)
            timings[key] = record, change(key, record["cycles"])
        return analyze.check_durations(timings, 216_000_000)

    def test_ordinary_and_unusual(self):
        self.assertEqual(self.findings(), [])
        # Ten times slower, an outlier and different SysTick costs are possible.
        self.assertEqual(self.findings(lambda k, c: [10 * v for v in c]), [])
        self.assertEqual(self.findings(lambda k, c: [c[0] + 100_000] + c[1:]), [])

    def test_impossible(self):
        for implementation, limit in (("c_f32", 496), ("cmsis_f32", 496), ("c_q15", 992), ("dual_q15", 512), ("cmsis_q15", 512)):
            where = "q15_taps", implementation, 32
            self.findings(lambda k, c: [limit] + c[1:] if k == where else c)
            with self.assertRaisesRegex(analyze.EvidenceError, "too short"):
                self.findings(lambda k, c: [limit - 1] + c[1:] if k == where else c)
        # The reviewed record: every call at the lower limit, the empty one too.
        with self.assertRaisesRegex(analyze.EvidenceError, "not longer than the empty call"):
            self.findings(lambda k, c: [31 * k[2]] * 1000)
        with self.assertRaisesRegex(analyze.EvidenceError, "not longer than the empty call"):
            self.findings(lambda k, c: [31 * 64] * 1000 if k[0] == "exp001" and k[1] == "empty" else [31 * 64] * 1000
                          if k == ("exp001_ram", "c_f32", 64) else c)

    def test_suspicious(self):
        where = "q15_taps", "cmsis_q15", 256
        for change, text in ((lambda k, c: [4096] * 1000 if k == where else c, "two instructions per cycle"),
                             (lambda k, c: [max(c) - 90] * 1000 if k == where else c, "none visible"),
                             (lambda k, c: [v + 90_000 for v in c] if k == ("q15_taps", "cmsis_q15", 128) else c, "not longer than block"),
                             (lambda k, c: [board_cycles("c_q15", 64, r) for r in range(1000)]
                              if k == ("q15_taps", "dual_q15", 64) else c, "same median")):
            self.assertTrue(any(text in f for f in self.findings(change)), text)


class FlashTest(unittest.TestCase):
    def test_dump_has_to_hold_every_loaded_byte(self):
        header = b"\x7fELF\x01\x01\x01" + bytes(9) + struct.pack("<HHIIIIIHHHHHH", 2, 40, 1, 0x08000201, 52, 0, 0, 52, 32, 1, 40, 0, 0)
        code = bytes(range(1, 65))
        segment = struct.pack("<8I", 1, 84, 0x08000200, 0x08000200, len(code), len(code), 5, 4)
        with tempfile.TemporaryDirectory() as temporary:
            image, flash = Path(temporary) / "image.elf", Path(temporary) / "flash.bin"
            image.write_bytes(header + segment + code)
            good = b"\xff" * 512 + code + b"\xff" * 100
            for content, same in ((good, True), (good[:512 + 63], False), (good[1:], False), (b"", False),
                                  (good.replace(b"\x40", b"\x41"), False)):
                flash.write_bytes(content)
                self.assertEqual(session.matches_flash(image, flash), same)


class SessionTest(unittest.TestCase):
    """D10: stage A is derived from registered raw logs. The board and its clock are simulated here."""

    @classmethod
    def setUpClass(cls):
        raw = (session.RECORDED / "uart.ndjson").read_bytes()
        cls.recorded = raw[raw.rindex(b'{"type":"begin"'):]
        cls.image = json.loads((session.RECORDED / "manifest.json").read_bytes())["executable_sha256"]

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root, self.now, self.calendar = Path(directory.name), 100_000.0, 1_800_000_000.0

    def frame(self, sequence=0, flags=session.PIN_RESET, factor=1, record=None):
        """The first frame after a start: the recorded one with another counter, reset cause and speed of one series."""
        records = [json.loads(line) for line in (record or self.recorded).splitlines()]
        records[0].update(sequence=sequence, reset_flags=flags)
        for r in records:
            if (r["type"], r.get("implementation"), r.get("block")) == ("timing", "cmsis", 64):
                r["cycles"] = [round(c * factor) for c in r["cycles"]]
        return dump(records)

    def capture(self, name, action="reset", frames=None, lead=b"", tail=b"", gap=30.0, experiment=1, image=None, flash=True,
                speed=1.0, problem=None, clock_change=0.0):
        """Let session.register store what a board would have sent. clock_change moves only the calendar."""
        frames = frames or [self.frame()]
        self.now += gap
        self.calendar += clock_change

        def obtain():
            marks = []
            for content in frames:
                self.now += 3
                size = len(content) - content.index(b"\n") - 1
                begin, self.now = self.now, self.now + size / session.UART_BYTES_PER_SECOND / speed
                marks.append({"sequence": json.loads(content.split(b"\n")[0])["sequence"], "begin": begin, "end": self.now,
                              "bytes": size})
            return analyze.Attempt(lead + b"".join(frames) + tail, problem=problem, interrupted=problem is not None, frames=marks)

        directory = self.root / name
        real = vectors.digest
        with mock.patch.object(session, "matches_flash", lambda *_: flash), \
                mock.patch.object(session.time, "monotonic", lambda: self.now), \
                mock.patch.object(session.time, "time", lambda: self.calendar + self.now), \
                mock.patch.object(vectors, "digest", lambda p: real(p) if isinstance(p, Path) else image or self.image):
            session.register(directory, experiment, action, "image", "dump", obtain)
        return directory

    def three(self, *factors, **options):
        actions = ["program", "reset", "power-cycle"] + ["reset"] * len(factors)
        flags = {"power-cycle": session.PIN_RESET | session.POWER_ON_RESET}
        return [self.capture(f"run{n}", action, [self.frame(flags=flags.get(action, session.PIN_RESET), factor=factor)], **options)
                for n, (action, factor) in enumerate(zip(actions, factors))]

    def judge(self, directories, *options):
        """Exit code and printed text of baseline.py."""
        text = io.StringIO()
        with mock.patch.object(sys, "argv", ["baseline.py", *map(str, directories), *map(str, options)]), \
                contextlib.redirect_stdout(text), self.assertRaises(SystemExit) as stopped:
            baseline.main()
        return stopped.exception.code, text.getvalue()

    def expect(self, status, directories, pattern=".", *options):
        code, text = self.judge(directories, *options)
        self.assertEqual(code, baseline.EXIT_CODE[status], text)
        self.assertRegex(text, pattern)
        return text

    def change(self, directory, name, edit_json):
        path = directory / name
        content = json.loads(path.read_bytes())
        edit_json(content)
        path.write_text(json.dumps(content))

    def test_recorded_run_and_limits(self):
        self.assertEqual({k: v[0] for k, v in baseline.rows_001(session.recorded_001()[0])[0].items() if k[0] != "empty"},
                         {("c", 16): 18205, ("c", 64): 70739, ("c", 128): 140840,
                          ("cmsis", 16): 3559, ("cmsis", 64): 12641, ("cmsis", 128): 24745})
        for value, runs, status in (("0", 3, "PASS"), ("0.1", 3, "PASS"), ("1", 3, "PASS"), ("1.0001", 3, "REPEAT"),
                                    ("3", 3, "REPEAT"), ("3.0001", 3, "STOP"), ("0", 2, "INCOMPLETE"), ("4", 1, "STOP")):
            self.assertEqual(baseline.verdict(baseline.Fraction(value), runs), status, (value, runs))
        for number, (factors, status, pattern) in enumerate((
                ((1, 1, 1), "PASS", "(?s)^((?!explanation).)*$|same frame"), ((1, 1.005, 0.995), "PASS", "needs an explanation.*block=64"),
                ((1, 1, 1.02), "REPEAT", "."), ((1, 0.96, 1), "STOP", "."), ((1, 1), "INCOMPLETE", "."))):
            with self.subTest(factors):
                self.root = self.root.parent / f"{self.root.name}-{number}" if number else self.root
                self.root.mkdir(exist_ok=True)
                self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
                self.expect(status, self.three(*factors), pattern)

    def test_replays_without_a_registered_session(self):
        """Both reviewed scenarios: old summary beside damaged logs, and one frame in three files."""
        for name, contents in (("cut", [self.recorded[:15 + n] for n in range(3)]),
                               ("copied", [b"x" * (1 + n) + b"\n" + self.recorded for n in range(3)])):
            directories = [self.root / f"{name}{n}" for n in range(3)]
            for directory, content in zip(directories, contents):
                directory.mkdir()
                (directory / "uart.ndjson").write_bytes(content)
                (directory / "raw.ndjson").write_bytes(content)
                (directory / "summary.json").write_bytes((session.RECORDED / "summary.json").read_bytes())
            self.expect("INCOMPLETE", directories, "session.json is missing")

    def test_equal_frames_of_registered_runs_are_accepted(self):
        """After a reset the first frame may repeat byte for byte, so equality alone proves nothing."""
        runs = self.three(1, 1, 1, 1)
        text = self.expect("PASS", runs, "same frame byte for byte")
        self.assertEqual(text.count("the board started again"), 3)
        self.assertIn("4 independent runs in 4 captures", text)

    def test_one_capture_is_not_several_runs(self):
        first, second, third = self.three(1, 1, 1)
        self.expect("INCOMPLETE", [first, second, second, third], "given twice")
        # A copy under another id keeps its number.
        self.change(second, "session.json", lambda s: s.update(capture_id="0" * 32))
        copy = self.root / "copy"
        copy.mkdir()
        for path in second.iterdir():
            (copy / path.name).write_bytes(path.read_bytes())
        self.change(copy, "session.json", lambda s: s.update(capture_id="1" * 32))
        self.expect("INCOMPLETE", [first, second, copy, third], "do not form one series")
        self.change(copy, "session.json", lambda s: s.update(order=9))
        self.expect("INCOMPLETE", [first, second, copy, third], "overlap in time")

    BOTH = session.PIN_RESET | session.POWER_ON_RESET
    PERIOD = 36.0  # seconds from one Experiment 001 frame to the next, rounded

    def after(self, name, periods, **options):
        """A capture whose first frame begins this many frame periods after the first frame of the last one."""
        return self.capture(name, gap=(periods - 1) * self.period(), **options)

    def period(self):
        return 3 + (len(self.frame()) - self.frame().index(b"\n") - 1) / session.UART_BYTES_PER_SECOND

    def test_a_board_that_ran_on(self):
        """D16: neither the calendar nor the time between two captures proves a reset."""
        self.assertAlmostEqual(self.period(), self.PERIOD, delta=1)
        for number, (sequence, periods, change, text) in enumerate((
                (2, 1, 0, "followed the clock, the board probably ran on, although 'reset' was stated"),
                (3, 2, 0, "followed the clock"), (2, 1, 30, "calendar moved \\+30 s"), (2, 1, -25, "calendar moved -25 s"),
                (5, 5, 0, "1.0 frames fewer than a running board"), (2, 10, 0, "8.9|9.0 frames fewer"),
                (9, 2, 0, "higher than the time in between allows"))):
            with self.subTest((sequence, periods, change)):
                self.root = self.root.parent / f"{self.root.name.split('-')[0]}-{number}"
                self.root.mkdir()
                self.addCleanup(shutil.rmtree, self.root)
                runs = [self.capture("a", "program", [self.frame(1)], gap=60),
                        self.after("b", periods, action="reset", frames=[self.frame(sequence)], clock_change=change),
                        self.capture("c", "power-cycle", [self.frame(0, self.BOTH)])]
                self.assertRegex(self.expect("INCOMPLETE", runs, text), "a and b: nothing proves a reset")
                # It is no lost session: another reset and capture completes it.
                if sequence != 9:
                    self.expect("PASS", [*runs, self.capture("d")], "3 independent runs in 4 captures")

    def test_clocks_of_the_pc_do_not_decide(self):
        """D16: a changed calendar, a restart of the PC and a long sleep leave a proven reset proven."""
        def session_of(change, back=0.0, wait=30.0):
            self.root = self.root.parent / f"{self.root.name.split('-')[0]}-{change}-{back}-{wait}"
            self.root.mkdir()
            self.addCleanup(shutil.rmtree, self.root)
            first = [self.capture("a", "program"), self.capture("b", "reset", clock_change=change, gap=wait)]
            self.now -= back  # the monotonic clock starts again with the PC
            self.calendar += back
            return [*first, self.capture("c", "power-cycle", [self.frame(3, self.BOTH)], gap=150)]

        self.assertNotIn("calendar moved", self.expect("PASS", session_of(0), "3 independent runs"))
        for change in (-25, 30, 3600, -86400):
            self.expect("PASS", session_of(change), "the times support no conclusion")
        self.expect("PASS", session_of(0, back=99_000.0), "b and c: the calendar moved")
        self.assertNotIn("calendar moved", self.expect("PASS", session_of(0, wait=40_000.0), "3 independent runs"))

    def test_monotonic_clock_is_shared_by_processes(self):
        """Two captures are two processes; the session files compare their times."""
        times = [time.monotonic()]
        times += [float(subprocess.run([sys.executable, "-c", "import time; print(repr(time.monotonic()))"], capture_output=True,
                                       check=True).stdout) for _ in range(2)]
        times.append(time.monotonic())
        self.assertEqual(times, sorted(times))
        self.assertLess(times[-1] - times[0], 60)

    def test_power_cycle_needs_the_flag(self):
        """D16: without PORRSTF a stated power cycle was accepted with a note."""
        runs = [self.capture("a", "program"), self.capture("b"), self.capture("c", "power-cycle")]
        self.expect("INCOMPLETE", runs, "c: a power cycle was stated, but the reset flags do not show it")
        self.expect("INCOMPLETE", runs[:2] + [self.capture("d", "reset", [self.frame(flags=self.BOTH)])], "supply was interrupted, although")
        self.expect("PASS", [*runs, self.capture("e", "power-cycle", [self.frame(flags=1 << 27)])], "e: the reset flags show a power-on")
        self.expect("INCOMPLETE", [self.capture(f"r{n}") for n in range(3)], "no run after the first one follows a power cycle")
        # A power cycle before the first capture is no change between two runs.
        self.expect("INCOMPLETE", [self.capture("p", "power-cycle", [self.frame(flags=self.BOTH)]), *(self.capture(f"q{n}") for n in range(2))],
                    "no run after the first one")

    def test_port_opened_late(self):
        # The counter is higher than before, but the flags differ, which only a start can cause.
        runs = [self.capture("a", "program", [self.frame(0)]), self.capture("b", "power-cycle", [self.frame(4, self.BOTH)], gap=200),
                self.capture("c", "reset", [self.frame(0)])]
        self.expect("PASS", runs, "a and b: the board started again: the reset flags differ")
        late = self.capture("d", "reset", [self.frame(2)], gap=200)
        self.assertIn("d: nothing proves a reset", self.expect("PASS", [*runs, late], "3 independent runs in 4 captures"))

    def test_counter_overflow(self):
        last = 2**32 - 1
        self.assertEqual(session.load(self.capture("wrap", frames=[self.frame(last), self.frame(0)]), 1)["result"]["complete_frames"], 2)
        runs = [self.capture("a", "program", [self.frame(last)]), self.capture("b"), self.capture("c", "power-cycle", [self.frame(0, self.BOTH)])]
        self.expect("INCOMPLETE", runs, f"nothing proves a reset .*counter {last} to 0")

    def test_order_comes_from_the_series(self):
        runs = self.three(1, 1, 1)
        self.expect("PASS", runs[::-1])
        self.assertEqual([json.loads((d / "session.json").read_bytes())["order"] for d in runs], [1, 2, 3])
        root, self.root = self.root, self.root / "other"
        self.expect("INCOMPLETE", [*runs, self.capture("x")], "do not form one series")
        self.root = root
        (runs[0] / "session.json").write_bytes(b"{")
        with self.assertRaisesRegex(SystemExit, "unreadable"):
            self.capture("y")

    def test_every_complete_frame_counts(self):
        runs = self.three(1, 1, 1)
        slow = self.capture("slow", frames=[self.frame(1), self.frame(2, factor=1.05)])
        self.expect("STOP", [*runs, slow], "slow: cmsis/block=64")
        wrong = self.frame(2).replace(b'"failures":0', b'"failures":1', 1)
        for name, frames in (("failed", [self.frame(1), wrong]), ("gap", [self.frame(1), self.frame(3)]),
                             ("restart", [self.frame(1), self.frame(1)])):
            self.expect("FAIL", [*runs, self.capture(name, frames=frames)])

    def test_fragments_at_the_borders_are_no_difference(self):
        both = session.PIN_RESET | session.POWER_ON_RESET
        self.expect("PASS", [self.capture(f"run{n}", action, [self.frame(0, flags)], b'0,17]}\n'[n:], self.frame(1, flags)[:900 + n])
                             for n, (action, flags) in enumerate((("program", 1 << 26), ("reset", 1 << 26), ("power-cycle", both)))])

    def test_damaged_or_foreign_content(self):
        runs = self.three(1, 1, 1)
        middle = len(self.recorded) // 2
        for name, status, options in (
                ("cut", "INCOMPLETE", {"frames": [self.recorded[:-200]]}),
                ("empty", "INCOMPLETE", {"frames": [b'{"type":"begin","sequence":1}\n']}),
                ("damaged", "FAIL", {"frames": [self.frame()[:middle] + b"\n" + self.frame()[middle:]]}),
                ("firmware", "FAIL", {"frames": [self.frame().replace(b'"compiler":"', b'"compiler":"other ', 1)]}),
                ("clock", "FAIL", {"frames": [self.frame().replace(b'"core_hz":216000000', b'"core_hz":200000000')]}),
                ("caches", "FAIL", {"frames": [edit(self.frame(), {"type": "begin"}, lambda r: r.update(scb_ccr=0x30200))]}),
                ("type", "FAIL", {"frames": [edit(self.frame(), {"type": "begin"}, lambda r: r.update(reset_flags="bad"))]}),
                ("flash", "FAIL", {"flash": False}), ("image", "FAIL", {"image": "0" * 64}),
                ("fast", "FAIL", {"speed": 2.0}), ("interrupted", "FAIL", {"problem": "capture interrupted"}),
                ("experiment", "FAIL", {"experiment": 5})):
            with self.subTest(name):
                self.expect(status, [*runs, self.capture(name, **options)])

    def test_stored_files_have_to_agree(self):
        runs = self.three(1, 1, 1)
        for number, (name, change) in enumerate((
                ("summary.json", lambda s: s["timings"][0][2].update(median=3560)),
                ("summary.json", lambda s: s.update(status="FAIL")), ("summary.json", lambda s: s.update(raw_sha256="0" * 64)),
                ("session.json", lambda s: s.update(raw_sha256="0" * 64)), ("session.json", lambda s: s.update(experiment=5)),
                ("session.json", lambda s: s.update(frames=[])), ("session.json", lambda s: s["frames"][0].update(sequence=2)),
                ("session.json", lambda s: s["frames"][0].update(end=s["frames"][0]["begin"])),
                ("session.json", lambda s: s["frames"][0].update(bytes=1)),
                ("session.json", lambda s: s.update(started=s["finished"] + 1)), ("session.json", lambda s: s.update(order=0)),
                ("session.json", lambda s: s.update(series="x")), ("session.json", lambda s: s.update(schema=1)), ("session.json", lambda s: s.pop("operator_action")),
                ("session.json", lambda s: s.update(operator_action="none")), ("session.json", lambda s: s.update(capture_id="1")),
                ("session.json", lambda s: s.update(flash_matches_image=1)), ("session.json", lambda s: s.update(started=None)),
                ("session.json", lambda s: s.update(type="other")))):
            with self.subTest(number):
                stored = (runs[1] / name).read_bytes()
                self.change(runs[1], name, change)
                self.expect("FAIL", runs)
                (runs[1] / name).write_bytes(stored)
        self.expect("PASS", runs)
        for name, content in (("session.json", b"[]"), ("session.json", b"{"), ("summary.json", b"[]"), ("raw.ndjson", b"")):
            stored = (runs[1] / name).read_bytes()
            (runs[1] / name).write_bytes(content)
            self.expect("FAIL", runs)
            (runs[1] / name).write_bytes(stored)

    def test_no_old_verdict_and_no_overwriting(self):
        runs, report = self.three(1, 1, 1), self.root / "report.json"
        self.expect("PASS", runs, ".", "--output", report)
        self.assertEqual(json.loads(report.read_bytes())[0]["status"], "PASS")
        self.expect("INCOMPLETE", [self.root / "missing"], ".", "--output", report)
        self.assertFalse(report.exists())
        with self.assertRaisesRegex(SystemExit, "not empty"):
            self.capture("run0")

        def interrupted():
            raise KeyboardInterrupt

        with mock.patch.object(session, "matches_flash", lambda *_: True), \
                mock.patch.object(vectors, "digest", lambda _: "0" * 64), self.assertRaises(KeyboardInterrupt):
            session.register(self.root / "late", 1, "reset", "image", "dump", interrupted)
        self.expect("INCOMPLETE", [*runs, self.root / "late"])


@unittest.skipUnless(os.environ.get("EXP005_RAW"), "set EXP005_RAW to a kernel record")
class EvidenceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = Path(os.environ["EXP005_RAW"]).read_bytes()

    def rejects(self, match, change):
        self.refuses(edit(self.raw, match, change))

    def refuses(self, raw, kind=analyze.EvidenceError):
        with self.assertRaises(kind) as caught:
            analyze.analyze(raw)
        return caught.exception

    def test_accepts_original(self):
        result = analyze.analyze(self.raw)
        self.assertEqual(result["status"], "PASS")
        self.assertEqual((result["passes"], result["streams"]), (2, 2 * 5 * 40 * 11))

    def test_rejects_output_hash_even_when_device_reports_success(self):
        self.rejects({"type": "check", "implementation": "c_q15"},
                     lambda r: r.update(fnv1a=["00000000", "00000000"]))

    def test_requires_exactly_two_equal_well_formed_hashes(self):
        def replaced(make):
            return lambda r: r.update(fnv1a=make(r["fnv1a"][0]))

        for make in (lambda h: [], lambda h: [h], lambda h: [h, h, h], lambda h: h, lambda h: None,
                     lambda h: [h, f"{int(h, 16) ^ 1:08x}"], lambda h: [h[:7], h[:7]], lambda h: [h + "0", h + "0"],
                     lambda h: ["0x" + h[2:]] * 2, lambda h: [h.upper() + "\n"] * 2, lambda h: [int(h, 16)] * 2,
                     lambda h: [h, None], lambda h: {h: h}):
            for implementation in ("c_q15", "c_f32"):
                self.rejects({"type": "check", "implementation": implementation}, replaced(make))
        self.rejects({"type": "check"}, lambda r: r.pop("fnv1a"))

    def test_rejects_failed_or_untyped_flags(self):
        for name in ("init", "guards"):
            for value in (False, "false", "true", 1, None):
                self.rejects({"type": "check"}, lambda r: r.update({name: value}))
            self.rejects({"type": "check"}, lambda r: r.pop(name))
        for value in (1, False, "0", 0.0, None):
            self.rejects({"type": "check"}, lambda r: r.update(mismatches=value))
        for value in (False, 1, "true", None):
            self.rejects({"type": "end"}, lambda r: r.update({"pass": value}))

    def test_rejects_float_word_outside_bound(self):
        self.rejects({"implementation": "c_f32", "block": 64, "case": "tone"},
                     lambda r: r.update(output_hex="3f800000" + r["output_hex"][8:]))

    def test_float_words_are_mandatory_at_one_partition(self):
        where = {"implementation": "cmsis_f32", "case": "tone"}
        self.rejects({**where, "block": 64}, lambda r: r.pop("output_hex"))
        self.rejects({**where, "block": 32}, lambda r: r.update(output_hex=""))

    def test_rejects_missing_duplicate_or_unknown_records(self):
        lines = self.raw.splitlines(keepends=True)
        self.refuses(b"".join(lines[:1] + lines[2:]))
        self.refuses(b"".join(lines[:2] + lines[1:]))
        self.refuses(b"".join(lines[:1] + [b'{"type":"note"}\n'] + lines[1:]))
        self.refuses(b"".join(lines[:1] + [b'{"note":1}\n'] + lines[1:]))
        self.rejects({"type": "begin"}, lambda r: r.update(fixture_sha256="0"))

    def test_rejects_data_outside_the_single_frame(self):
        lines = self.raw.splitlines(keepends=True)
        self.refuses(self.raw + b"".join(lines[:1]) + b'{"type":"end","pass":false}\n')
        self.refuses(self.raw + b"assertion failed\n")
        self.refuses(b"warning\n" + self.raw)

    def test_cmsis_probes_are_mandatory_and_bound_to_the_configuration(self):
        sanitized = json.loads(self.raw.splitlines()[0])["sanitizers"]
        self.refuses(remove(self.raw, {"type": "cmsis_odd_taps"}))
        for change in ({"samples": 0, "mismatches": 0, "equal_without_h0": 0}, {"taps": 30}, {"status": -1},
                       {"mismatches": 0}, {"mismatches": True}):
            self.rejects({"type": "cmsis_odd_taps"}, lambda r: r.update(change))
        # Either claim about sanitizers contradicts the probes actually present.
        self.rejects({"type": "begin"}, lambda r: r.update(sanitizers=not sanitized))
        self.rejects({"type": "begin"}, lambda r: r.pop("sanitizers"))
        if not sanitized:
            self.refuses(remove(self.raw, {"type": "cmsis_smlald"}))
            self.rejects({"type": "cmsis_smlald"}, lambda r: r.update(low=1))

    def test_probe_counters_must_equal_the_values_derived_from_the_vectors(self):
        """D7: impossible counters such as 331 mismatches of 330 samples were accepted."""
        probe = next(r for r in map(json.loads, self.raw.splitlines()) if r["type"] == "cmsis_odd_taps")
        # The reviewed count, here only to pin what the analyzer derives.
        self.assertEqual((probe["samples"], probe["mismatches"], probe["equal_without_h0"]), (330, 296, 330))
        for name in ("taps", "status", "samples", "mismatches", "equal_without_h0"):
            for value in (probe[name] - 1, probe[name] + 1, -1 if probe[name] != -1 else 0, 331, 999, 2**32,
                          float(probe[name]), str(probe[name]), None, bool(probe[name])):
                self.rejects({"type": "cmsis_odd_taps"}, lambda r: r.update({name: value}))
            self.rejects({"type": "cmsis_odd_taps"}, lambda r: r.pop(name))
        # The same rules for an Arm record, which must report the refusal.
        board = self.board_record()
        for change in ({"status": 0}, {"mismatches": 1}, {"equal_without_h0": 330}, {"samples": 329},
                       {"status": 0, "mismatches": 296, "equal_without_h0": 330}):
            self.refuses(edit(board, {"type": "cmsis_odd_taps"}, lambda r: r.update(change)))
        # Words outside 32 bits can add up to the correct 64-bit value.
        for high, low in ((-1, 2**32 + 2**31), (0, 2**31 + 1), (2**32 - 1, 2**31), (1, 2**31), (False, 2**31), (0, None)):
            self.refuses(edit(board, {"type": "cmsis_smlald"}, lambda r: r.update(high=high, low=low)))
        if not json.loads(self.raw.splitlines()[0])["sanitizers"]:
            for high, low in ((-1, 2**32 + 2**31), (-1, 2**31), (1, 2**31), (2**32, 2**31)):
                self.rejects({"type": "cmsis_smlald"}, lambda r: r.update(high=high, low=low))

    def test_emulator_record_needs_probes_and_timings(self):
        # A host record relabelled as Cortex-M7 lacks both.
        self.rejects({"type": "begin"}, lambda r: r.update(platform="unicorn-cortex-m7"))
        raw = edit(self.raw, {"type": "begin"}, lambda r: (r.update(platform="unicorn-cortex-m7", trace=2, elf_sha256=IMAGE),
                                                                r.pop("sanitizers")))
        raw = edit(raw, {"type": "cmsis_odd_taps"}, lambda r: r.update(status=-1, mismatches=0, equal_without_h0=0))
        if json.loads(self.raw.splitlines()[0])["sanitizers"]:
            self.assertIn("cmsis_smlald", str(self.refuses(raw)))
        else:
            raw = edit(raw, {"type": "cmsis_smlald"}, lambda r: r.update(high=0, low=2**31))
            self.assertIn("timing", str(self.refuses(raw)))
            self.assertIn("cmsis_smlald", str(self.refuses(remove(raw, {"type": "cmsis_smlald"}))))

    def board_record(self):
        """A synthetic board frame: this run's numbers with 216 MHz registers and made-up cycles."""
        lines = [json.loads(line) for line in self.raw.splitlines()]
        begin, checks, end = lines[0], [r for r in lines if r["type"] == "check"], lines[-1]
        begin.pop("sanitizers")
        begin.update(platform="NUCLEO-F767ZI", sequence=4, clock_ok=True, core_hz=216_000_000, rcc_cr=1 << 25 | 2,
                     rcc_pllcfgr=9 << 24 | 432 << 6 | 16, rcc_cfgr=4 << 13 | 5 << 10 | 2 << 2, flash_acr=7,
                     pwr_cr1=0x3C000, pwr_csr1=0x34000, scb_ccr=0, scb_cpacr=0xF00000, primask=0,
                     systick_ctrl=7, systick_load=215_999, dwt_ctrl=1, reset_flags=1 << 26, context_bytes=2072,
                     io_buffer_bytes=2048)
        probes = [{"type": "cmsis_odd_taps", "taps": 31, "status": -1, "samples": 330, "mismatches": 0,
                   "equal_without_h0": 0}, {"type": "cmsis_smlald", "high": 0, "low": 2**31}]
        return dump([begin, *checks, *probes, *(timing_record(*key) for key in sorted(analyze.timing_keys())), end])

    def emulator_record(self):
        """The same numbers as an emulator reports them, with traces."""
        records, series = [], itertools.count()
        for r in map(json.loads, self.board_record().splitlines()):
            if r["type"] == "begin":
                r = {**{k: r[k] for k in ("type", *analyze.BEGIN)}, "platform": analyze.EMULATOR, "trace": 2, "elf_sha256": IMAGE}
            records.append(r)
            if r["type"] == "timing":
                records.append(trace_record(r["data"], r["implementation"], r["block"], next(series)))
        return dump(records)

    def test_board_record_end_to_end(self):
        raw = self.board_record()
        result = analyze.analyze(raw, source="port")
        self.assertEqual((result["status"], result["evidence_level"]), ("PASS", "TARGET"))
        self.assertEqual(result["caches"], {"instruction": False, "data": False})
        self.assertEqual(result["plausibility"], {"status": "ORDINARY", "findings": []})
        self.assertEqual(baseline.rows_005(result)["exp001", "cmsis_f32", 64], {"median": 12900, "min": 12900, "first_101": 12900})
        self.assertEqual(len(result["timings"]), 42)
        self.assertAlmostEqual(result["timings"][0]["observed_deadline_margin"], 1 - 4990 / 72_000)
        cached = analyze.analyze(edit(raw, {"type": "begin"}, lambda r: r.update(scb_ccr=0x30000)))
        self.assertEqual(cached["caches"], {"instruction": True, "data": True})
        self.refuses(remove(raw, {"type": "timing", "data": "exp001", "implementation": "c_f32", "block": 64}))
        self.refuses(edit(raw, {"type": "timing"}, lambda r: r.update(output_fnv1a="00000000")))
        self.refuses(edit(raw, {"type": "begin"}, lambda r: r.update(core_hz=200_000_000)))
        self.refuses(raw[:-30], analyze.IncompleteEvidence)
        # One call too short for 31 * 64 products in pairs cannot have run the filter.
        short = {"type": "timing", "data": "q15_taps", "implementation": "dual_q15", "block": 64}
        self.assertIn("too short", str(self.refuses(edit(raw, short, lambda r: r["cycles"].__setitem__(500, 1023)))))
        analyze.analyze(edit(raw, short, lambda r: r["cycles"].__setitem__(500, 1024)))

    def test_frames_of_a_board_capture(self):
        """D8: the capture is judged by its records, not by their formatting."""
        raw = self.board_record()

        def frame(number, **change):
            return edit(edit(raw, {"type": "begin"}, lambda r: r.update(sequence=number)),
                        {"type": "end"}, lambda r: r.update(change))

        def ending(text):
            return raw[:raw.rindex(b"\n", 0, -1) + 1] + text

        partial = b"".join(raw.splitlines(keepends=True)[:50])
        good_end, bad_end = b'{"type":"end","pass":true}\n', b'{"type":"end","pass":false}\n'
        accepted = {
            "one frame": (raw, 1),
            "connected inside a line": (b'0,17]}\n' + raw, 1),
            "connected inside a frame": (b'0,17]}\n' + partial.split(b"\n", 1)[1] + good_end + raw, 1),
            "board reset during the leading fragment": (b'0,17]}\n' + partial.split(b"\n", 1)[1] + raw, 1),
            "three frames": (raw + frame(5) + frame(6), 3),
            "unfinished frame at the end": (raw + edit(partial, {"type": "begin"}, lambda r: r.update(sequence=5)), 1),
            "unfinished line at the end": (raw + b'{"type":"beg', 1),
            "CRLF": (raw.replace(b"\n", b"\r\n"), 1),
            "spaces": (raw.replace(b'":', b'" : ').replace(b'{"', b'{ "'), 1),
            "other field order": (ending(b'{"pass":true,"type":"end"}\n'), 1)}
        for name, (record, frames) in accepted.items():
            with self.subTest(name):
                self.assertEqual(analyze.analyze(record)["complete_frames"], frames)
        second = raw.replace(b'"sequence":4', b'"sequence":5')
        refused = {
            "second frame failed": second.replace(good_end, bad_end),
            "same with a space": second.replace(good_end, b'{ "type":"end","pass":false}\n'),
            "same with another order": second.replace(good_end, b'{"pass":false,"type":"end"}\n'),
            "same with an escaped name": second.replace(good_end, b'{"\\u0074ype":"end","pass":false}\n'),
            "verdict missing": second.replace(good_end, b'{"type":"end"}\n'),
            "verdict given twice": second.replace(good_end, b'{"type":"end","pass":false,"pass":true}\n'),
            "second frame claims success with a wrong hash":
                edit(second, {"type": "check"}, lambda r: r.update(fnv1a=["00000000"] * 2)),
            "second frame has a wrong timed hash": edit(second, {"type": "timing"}, lambda r: r.update(output_fnv1a="00000000")),
            "sequence repeated": raw,
            "sequence skipped": frame(6),
            "reset between the frames": edit(second, {"type": "begin"}, lambda r: r.update(reset_flags=1)),
            "end repeated": good_end,
            "record between frames": b'{"type":"note"}\n' + second,
            "text between frames": b"HardFault\n" + second,
            "blank line between frames": b"\n" + second,
            "not an object": b"17\n" + second,
            "damaged unfinished frame": second[:2000] + b"\n" + second[2000:4000],
            "unfinished frame with a mismatch": second.splitlines(keepends=True)[0] + b'{"type":"mismatch"}\n'}
        for name, rest in refused.items():
            with self.subTest(name):
                self.refuses(raw + rest)
        for name, start in {"failed frame before the capture": bad_end, "same with a space": b'{ "type": "end","pass": false}\n',
                            "mismatch before the capture": b'x\n{"type":"mismatch"}\n' + good_end,
                            "damaged line inside": b'x\ny\n', "two ends": b'x\n' + good_end * 2}.items():
            with self.subTest(name):
                self.refuses(start + raw)
        with self.subTest("restart inside a frame"):
            self.refuses(partial + raw)
        with self.subTest("damaged line inside the only frame"):
            self.refuses(partial + b"\xff\n" + raw[len(partial):])

    def test_board_capture_stops_at_the_first_complete_frame(self):
        raw = self.board_record()
        spaced = raw.replace(b'"type":', b'"type" : ')
        for stream, status in ((b'7]}\n' + raw + raw.replace(b'"sequence":4', b'"sequence":5'), "PASS"), (spaced + b"later", "PASS"),
                               (raw.replace(b'"pass":true', b'"pass": false'), "FAIL"), (raw[:-9], "INCOMPLETE")):
            port = mock.MagicMock()
            port.__enter__.return_value = port
            port.in_waiting = 4096
            source = io.BytesIO(stream)
            port.read.side_effect = source.read
            serial = mock.MagicMock(Serial=mock.Mock(return_value=port), SerialException=OSError)
            with mock.patch.dict(sys.modules, serial=serial):
                attempt = analyze.capture("COM0", 0.5 if status == "INCOMPLETE" else 30)
            self.assertLess(len(attempt.raw), len(raw) + 8192)
            self.assertEqual(analyze.judge(attempt, source="port")["status"], status)

    def test_only_existing_combinations_of_program_and_mode(self):
        """D9: a board record with mode negative_control passed without any timing."""
        board = self.board_record()
        emulator = self.emulator_record()
        self.assertEqual(analyze.analyze(emulator)["evidence_level"], "HOST")
        for raw in (board, emulator):
            other = edit(raw, {"type": "begin"}, lambda r: r.update(mode="negative_control"))
            lines = other.splitlines(keepends=True)
            for record in (other, lines[0] + lines[-1]):
                for mode in ("checks", "negative_control"):
                    with self.assertRaisesRegex(analyze.EvidenceError, "has no mode"):
                        analyze.analyze(record, mode)
            # Sanitizers exist only on the host.
            for value in (True, False):
                self.refuses(edit(raw, {"type": "begin"}, lambda r: r.update(sanitizers=value)))
            self.refuses(remove(raw, {"type": "timing", "data": "exp001", "implementation": "c_f32", "block": 64}))
        for change in ({"platform": "other"}, {"platform": None}, {"mode": "other"}, {"mode": None}, {"protocol": 2},
                       {"protocol": 3.0 + 1}, {"experiment": 1}):
            self.rejects({"type": "begin"}, lambda r: r.update(change))
        with self.assertRaisesRegex(analyze.EvidenceError, "mode is checks"):
            analyze.analyze(self.raw, "negative_control")
        allowed = {("run", self.raw), ("input", self.raw), ("input", emulator), ("port", board), ("input", board)}
        for source in ("run", "port", "input", None):
            for raw in (self.raw, emulator, board):
                if (source, raw) in allowed:
                    self.assertEqual(analyze.analyze(raw, source=source)["source"], source)
                else:
                    with self.assertRaisesRegex(analyze.EvidenceError, "cannot come from"):
                        analyze.analyze(raw, source=source)

    def test_values_that_the_firmware_cannot_print(self):
        """D12: a negative sequence, a text in a register and true instead of 1 were accepted."""
        raw = self.board_record()
        lines = [json.loads(line) for line in raw.splitlines()]
        for change in ({"sequence": -1}, {"reset_flags": "bad"}):
            with self.subTest(change):
                self.refuses(edit(raw, {"type": "begin"}, lambda r: r.update(change)))
        with self.subTest("block true"):
            self.refuses(b"".join(json.dumps({**r, "block": True} if r["type"] == "check" and r["block"] == 1 else r).encode()
                                  + b"\n" for r in lines))

    def test_every_field_is_checked(self):
        """D12: for each record type, each field may only hold what the program can print."""
        frames = [[json.loads(line) for line in raw.splitlines()] for raw in
                  (self.raw, self.board_record(), benchmark_record())]
        for frame in frames:
            analyze.check_begin(frame[0])
            for kind in sorted({r["type"] for r in frame}):
                index = next(i for i, r in enumerate(frame) if r["type"] == kind)
                good = frame[index]
                for name, value in good.items():
                    others = [None, [], {}, "bad", -1.5, float(value) if type(value) is int else 1]
                    if type(value) is int:
                        others += [str(value), 2**32, -2**31 - 1, True, False] + [-1] * (name != "status")
                    for other in others:
                        # split_frames() finds begin and end by their type; the compiler is free text.
                        if type(other) is type(value) and other == value or \
                                type(other) is str and (name == "compiler" or name == "type" and kind in ("begin", "end")):
                            continue
                        with self.subTest((frame[0]["platform"], kind, name, other)), self.assertRaises(analyze.EvidenceError):
                            self.check_altered(frame, index, {**good, name: other})
                    with self.subTest((kind, name, "missing")), self.assertRaises(analyze.EvidenceError):
                        self.check_altered(frame, index, {k: v for k, v in good.items() if k != name})
                with self.subTest((kind, "added")), self.assertRaises(analyze.EvidenceError):
                    self.check_altered(frame, index, {**good, "note": 1})

    def check_altered(self, frame, index, record):
        """The path of analyze() after parsing, for one replaced record."""
        try:
            if type(record.get("type")) is not str:
                raise analyze.EvidenceError("refused by parse()")
            if index == 0:
                return analyze.check_begin(record)
            analyze.examine([*frame[:index], record, *frame[index + 1:]])
        except (KeyError, TypeError, AttributeError, IndexError, ValueError) as error:
            raise analyze.EvidenceError(str(error)) from error

    def test_numbers_and_fields_that_json_would_accept(self):
        raw = self.board_record()
        for old, new in ((b'"block":1,', b'"block":true,'), (b'"block":1,', b'"block":1.0,'), (b'"sequence":4', b'"sequence":NaN'),
                         (b'"sequence":4', b'"sequence":Infinity'), (b'"sequence":4', b'"sequence":4,"sequence":4'),
                         (b'"sequence":4', b'"sequence":4e0'), (b'"cycles":[', b'"cycles":[-Infinity,')):
            with self.subTest(new):
                self.assertIn(old, raw)
                self.refuses(raw.replace(old, new))
                self.refuses(raw.replace(old, new, 1))

    def test_one_session_from_stage_a_to_e(self):
        """Stage A and the comparisons of the Experiment 005 image, both from registered logs."""
        helper = SessionTest()
        helper.setUpClass()
        self.addCleanup(helper.doCleanups)
        helper.setUp()
        runs = helper.three(1, 1, 1)
        flags = {"power-cycle": session.PIN_RESET | session.POWER_ON_RESET}

        def later(name, action, **change):
            raw = edit(self.board_record(), {"type": "begin"}, lambda r: r.update(
                sequence=0, reset_flags=flags.get(action, session.PIN_RESET), **change))
            return helper.capture(name, action, [raw], experiment=5, image="5" * 64)

        second = [later(f"b{n}", action) for n, action in enumerate(("program", "reset", "power-cycle"))]
        report = helper.root / "report.json"
        text = helper.expect("PASS", runs, "A2 to E: PASS", "--exp005", *second, "--output", report)
        self.assertRegex(text, r"q15_taps/cmsis_q15 +/ q15_taps/c_q15 +16: median +-59\.\d+ %")
        comparisons = json.loads(report.read_bytes())[1]["comparisons"]
        self.assertEqual({k: len(v) for k, v in comparisons.items()},
                         {"A2 layout and measurement code": 6, "A3 tap memory": 3, "B coefficients and input": 6,
                          "C number format": 5, "D library kernel": 10, "E two products per instruction": 5})
        helper.expect("INCOMPLETE", runs, "A2 to E: INCOMPLETE", "--exp005", *second[:2])
        helper.expect("INCOMPLETE", runs[:2], "not evaluated", "--exp005", *second)
        helper.expect("FAIL", runs, "separate series", "--exp005", *second, later("cache", "program", scb_ccr=0x30000))

    def test_truncated_record_is_incomplete_not_failed(self):
        for size in (0, 1, len(self.raw) // 2, len(self.raw) - 1):
            self.refuses(self.raw[:size], analyze.IncompleteEvidence)


@unittest.skipUnless(os.environ.get("EXP005_RAW"), "set EXP005_RAW to a kernel record")
class AttemptTest(unittest.TestCase):
    """The stored summary must always belong to the latest attempt."""

    @classmethod
    def setUpClass(cls):
        cls.good = Path(os.environ["EXP005_RAW"]).read_bytes()
        cls.bad = edit(cls.good, {"type": "check"}, lambda r: r.update(mismatches=1))

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.output = self.root / "out"

    def program(self, raw, code="", limit=60):
        """A real child process that prints raw and then executes code."""
        source = self.root / "source.ndjson"
        source.write_bytes(raw)
        script = ("import os, sys, time\n"
                  f"sys.stdout.buffer.write(open({str(source)!r}, 'rb').read()); sys.stdout.flush()\n"
                  f"sys.stderr.write('diagnostic'); sys.stderr.flush()\n{code}\n")
        run = analyze.run_program  # bound now: cli() patches the module attribute
        return lambda: run([sys.executable, "-c", script], limit)

    def attempt(self, status, *program, **options):
        """Run once through the API and check what is left on disk."""
        result = analyze.record(self.output, self.program(*program, **options), "checks")
        self.on_disk(status, program[0])
        self.assertEqual(result["status"], status)
        return result

    def on_disk(self, status, raw):
        stored = json.loads((self.output / "summary.json").read_bytes())
        self.assertEqual(stored["status"], status, stored.get("reason"))
        self.assertEqual((self.output / "raw.ndjson").read_bytes(), raw)
        self.assertEqual(stored["raw_sha256"], hashlib.sha256(raw).hexdigest())
        self.assertEqual(sorted(p.name for p in self.output.iterdir()), ["raw.ndjson", "stderr.txt", "summary.json"])
        if status == "PASS":
            analyze.verify(self.output)
        else:
            with self.assertRaises(analyze.EvidenceError):
                analyze.verify(self.output)
        return stored

    def test_valid_output_does_not_hide_a_nonzero_exit(self):
        result = self.attempt("FAIL", self.good, "sys.exit(7)")
        self.assertEqual((result["exit_code"], result["reason"]), (7, "exit code 7"))
        self.assertEqual((self.output / "stderr.txt").read_bytes(), b"diagnostic")

    def test_abnormal_termination_is_incomplete(self):
        code = "import signal; os.kill(os.getpid(), signal.SIGKILL)" if os.name == "posix" else \
            "import ctypes; ctypes.windll.kernel32.ExitProcess(0xC0000005)"
        self.assertIn("abnormal termination", self.attempt("INCOMPLETE", self.good, code)["reason"])

    def test_timeout_keeps_partial_output(self):
        half = self.good[:len(self.good) // 2]
        result = self.attempt("INCOMPLETE", half, "time.sleep(60)", limit=3)
        self.assertIn("timeout after 3 s", result["reason"])

    def test_missing_program_and_empty_output(self):
        result = analyze.record(self.output, lambda: analyze.run_program([str(self.root / "missing")]))
        self.assertEqual(result["status"], "INCOMPLETE")
        self.on_disk("INCOMPLETE", b"")
        self.attempt("INCOMPLETE", b"")

    def test_partial_output_before_an_error(self):
        result = self.attempt("INCOMPLETE", self.good[:len(self.good) // 2], "sys.exit(1)")
        self.assertIn("exit code 1", result["reason"])

    def test_no_stale_verdict_after_any_transition(self):
        half = self.good[:len(self.good) // 2]
        for status, program, options in (
                ("FAIL", (self.bad,), {}),                              # PASS -> FAIL
                ("INCOMPLETE", (half,), {}),                            # PASS -> incomplete capture
                ("FAIL", (self.good, "sys.exit(1)"), {}),               # PASS -> process error
                ("INCOMPLETE", (half, "time.sleep(60)"), {"limit": 3})):  # PASS -> timeout
            self.attempt("PASS", self.good)                             # also FAIL -> PASS
            self.attempt(status, *program, **options)

    def test_interrupted_attempt_leaves_no_verdict(self):
        self.attempt("PASS", self.good)

        def interrupted():
            raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            analyze.record(self.output, interrupted)
        self.assertEqual(json.loads((self.output / "summary.json").read_bytes())["status"], "INCOMPLETE")
        with self.assertRaises(analyze.EvidenceError):
            analyze.verify(self.output)

    def test_verify_detects_a_mixed_or_edited_pair(self):
        self.attempt("PASS", self.good)
        (self.output / "raw.ndjson").write_bytes(self.good + b"\n")
        with self.assertRaises(analyze.EvidenceError):
            analyze.verify(self.output)
        self.attempt("PASS", self.good)
        with self.assertRaises(analyze.EvidenceError):
            analyze.verify(self.output, "negative_control")
        summary = json.loads((self.output / "summary.json").read_bytes())
        for change in ({"streams": 1}, {"exit_code": 7}, {"source": "port"}, {"source": None}, {"mode": "negative_control"}):
            (self.output / "summary.json").write_text(json.dumps({**summary, **change}))
            with self.assertRaises(analyze.EvidenceError):
                analyze.verify(self.output)

    def cli(self, *arguments, program=None):
        real = analyze.run_program
        with mock.patch.object(sys, "argv", ["analyze.py", *map(str, arguments), "--output", str(self.output)]), \
                mock.patch.object(analyze, "run_program", lambda command, limit: program() if program else
                                  real(command, limit)), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as stopped:
                analyze.main()
        return stopped.exception.code

    def test_command_line_agrees_with_the_api(self):
        half = self.good[:len(self.good) // 2]
        for code, status, raw, extra in ((0, "PASS", self.good, ""), (1, "FAIL", self.bad, ""),
                                         (3, "INCOMPLETE", half, ""), (0, "PASS", self.good, ""),
                                         (1, "FAIL", self.good, "sys.exit(7)")):
            self.assertEqual(self.cli("--run", "program", program=self.program(raw, extra)), code)
            stored = self.on_disk(status, raw)
            self.assertEqual(stored, analyze.record(self.output, self.program(raw, extra), source="run"))
        saved = self.root / "saved.ndjson"
        for code, status, raw in ((0, "PASS", self.good), (1, "FAIL", self.bad), (3, "INCOMPLETE", half)):
            saved.write_bytes(raw)
            self.assertEqual(self.cli("--input", saved), code)
            self.on_disk(status, raw)

    def test_a_wrong_input_path_keeps_the_stored_result(self):
        self.attempt("PASS", self.good)
        script = Path(analyze.__file__)
        done = subprocess.run([sys.executable, str(script), "--input", str(self.root / "missing"),
                               "--output", str(self.output)], capture_output=True)
        self.assertNotEqual(done.returncode, 0)
        self.on_disk("PASS", self.good)

    def test_board_capture_never_overwrites_a_record(self):
        self.attempt("FAIL", self.bad)
        with mock.patch.object(analyze, "capture", side_effect=AssertionError("port opened")):
            self.assertEqual(self.cli("--port", "COM0"), 2)
        self.on_disk("FAIL", self.bad)


if __name__ == "__main__":
    unittest.main()
