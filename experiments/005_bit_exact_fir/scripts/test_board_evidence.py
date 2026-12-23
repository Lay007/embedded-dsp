"""Check that board_evidence.py notices changed evidence, and the event logic of capture_on_event.py."""

import json
from pathlib import Path
import shutil
import tempfile
import unittest

import board_evidence
import capture_on_event


class EvidenceTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        # Another place on the disk: nothing may depend on the original one.
        self.results = Path(temporary.name) / "copy"
        shutil.copytree(board_evidence.RESULTS, self.results)

    def problems(self):
        return "\n".join(board_evidence.check(self.results))

    def list_again(self):
        """What somebody would do who changes a file and hides it in the manifest."""
        path = self.results / "manifest.json"
        path.write_bytes(board_evidence.encode({**json.loads(path.read_bytes()), "files": board_evidence.published(self.results)}))

    def change(self, name, old, new):
        path = self.results / name
        content = path.read_bytes()
        self.assertIn(old, content)
        path.write_bytes(content.replace(old, new, 1))

    def test_copy_in_another_place(self):
        self.assertEqual(self.problems(), "")

    def test_changed_cycle(self):
        self.change("exp005-02/raw.ndjson", b"34433", b"34432")
        self.assertIn("exp005-02/raw.ndjson: size or SHA-256", self.problems())
        self.list_again()
        self.assertIn("report.json does not follow", self.problems())

    def test_changed_conclusions(self):
        self.change("report.json", b'"largest_percent_between_runs": 0.0081', b'"largest_percent_between_runs": 0.0001')
        self.change("derived.json", b"132", b"131")
        self.list_again()
        found = self.problems()
        self.assertIn("report.json does not follow", found)
        self.assertIn("derived.json does not follow", found)

    def test_files_and_conditions(self):
        (self.results / "flash.txt").write_text("saved in C:" + "\\somewhere")
        (self.results / "exp001-01/summary.json").unlink()
        self.change("manifest.json", b'"flash_acr": 7', b'"flash_acr": 775')
        found = self.problems()
        for text in ("flash.txt: size", "flash.txt: holds a local path", "exp001-01/summary.json: size", "registers ['flash_acr']"):
            self.assertIn(text, found)


class EventTest(unittest.TestCase):
    def feed(self, *steps):
        watch = capture_on_event.Watch()
        return [watch.feed(now, data) for now, data in steps]

    def test_silence_of_a_running_board_is_no_reset(self):
        end = b'{"type":"end","pass":true}\n'
        self.assertEqual(self.feed((0, b""), (100, b"")), [None] * 2)
        self.assertEqual(self.feed((0, b"[1,2"), (0.3, b""), (0.35, b",3]}\n"), (1.6, b""), (1.7, end), (4.7, b""), (4.8, b"{")), [None] * 7)

    def test_break_inside_a_frame(self):
        self.assertEqual(self.feed((0, b"[1,2"), (0.5, b"")), [None, "reset"])
        self.assertEqual(self.feed((0, b"[1,2]}\n"), (1.4, b""), (1.6, b"")), [None, None, "reset"])

    def test_break_between_two_frames(self):
        self.assertEqual(self.feed((0, b'{"type":"end","pass":true}\n'), (3.5, b""), (3.7, b"")), [None, None, "unclear"])

    def test_supply(self):
        ports = iter(["COM1", "COM1", None, None, "COM2", "COM2"])
        self.assertEqual(capture_on_event.wait_for_power(5, lambda: next(ports), lambda _: None), "COM2")


if __name__ == "__main__":
    unittest.main()
