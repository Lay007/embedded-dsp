"""Replay the five retained attempts without opening a port."""
import hashlib
import json
from pathlib import Path
import unittest
import zipfile

from startup import digest, summarize


HERE = Path(__file__).resolve().parent
PILOT = HERE / 'results/pilot'
ATTEMPTS = [PILOT / name for name in ('power-001', 'power-002', 'power-003', 'reset-001', 'reset-002')]


class PilotEvidence(unittest.TestCase):
    def test_frozen_artifacts_and_acquisition_sources(self):
        audit = json.loads((HERE / 'audit.json').read_bytes())
        for name, expected in audit['artifact_sha256'].items():
            self.assertEqual(digest(HERE / name), expected, name)
        for folder in ATTEMPTS:
            hashes = json.loads((folder / 'manifest.json').read_bytes())['source_sha256']
            archive = folder / 'sources.zip'
            if not archive.exists():
                key = hashes['experiments/004_dac_adc_startup/startup.py']
                archive = HERE / 'results/sources' / f'{key}.zip'
            with zipfile.ZipFile(archive) as snapshot:
                for name, expected in hashes.items():
                    self.assertEqual(hashlib.sha256(snapshot.read(name)).hexdigest(), expected, name)

    def test_replay_and_event_boundaries(self):
        report = summarize(ATTEMPTS)
        self.assertEqual(report, json.loads((PILOT / 'summary-002/summary.json').read_bytes()))
        for folder, row in zip(ATTEMPTS, report['events'], strict=True):
            events = [json.loads(line)['event'] for line in (folder / 'events.ndjson').read_bytes().splitlines()]
            stream = (folder / 'uart.bin').read_bytes()
            if row['kind'] == 'power':
                self.assertEqual(stream, b'')
                self.assertNotIn('r_write_begin', events)
                self.assertEqual('port_absent' in events, folder.name != 'power-001')
                continue
            self.assertNotIn('port_absent', events)
            self.assertEqual(events.count('ready'), 1)
            self.assertEqual(events.count('r_write_begin'), 1)
            for prerequisite in ('ready', 'operator_done_received'):
                self.assertLess(events.index(prerequisite), events.index('r_write_begin'))
            raw = (folder / 'run-001/uart.ndjson').read_bytes()
            self.assertEqual(stream, b'{"type":"ready","experiment":3,"setup":true}\n' + raw)
            begin, step, chunk = map(json.loads, raw.splitlines()[:3])
            self.assertEqual(begin['reset_flags'], 0x04000000)
            self.assertEqual((step['case'], step['dac_dhr']), ('step', 1024))
            self.assertEqual((chunk['first_sample'], chunk['adc'][0]), (0, 1630))
            self.assertEqual(row['deltas'], [606])
            self.assertIsNone(row['contrast'])
