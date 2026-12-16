import json
from pathlib import Path
import tempfile
import unittest

from startup import ROOT, Journal, Observer, connection_ok, prepare, summarize


class FakeTime:
    def __init__(self):
        self.value = 0.

    def now(self):
        return self.value

    def sleep(self, seconds):
        self.value += seconds


class Port:
    def __init__(self):
        self.data = b''
        self.writes = []

    @property
    def in_waiting(self):
        return len(self.data)

    def read(self, count):
        data, self.data = self.data[:count], self.data[count:]
        return data

    def write(self, value):
        self.writes.append(value)
        return len(value)

    def flush(self):
        pass

    def close(self):
        pass


def connection():
    return dict(operator_confirmed=True, loopback='CN7-17/D24/PA4 -> CN10-29/D32/PA0',
                ground='disconnected', tip='disconnected', board_power='ST-LINK CN1 USB',
                other_board_power=False, confirmation_note='MODEL operator')


class StartupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.folder = Path(self.temp.name)
        self.clock, self.port = FakeTime(), Port()
        self.present = True
        self.j = Journal(self.folder, lambda: int(self.clock.now() * 1e9))

    def tearDown(self):
        self.j.close()
        self.temp.cleanup()

    def observer(self, kind):
        return Observer(self.j, 'MODEL', kind, lambda: ['MODEL'] if self.present else [],
                        lambda _: self.port, self.clock.now, self.clock.sleep)

    def marker(self):
        path = self.folder / 'done.json'
        path.write_text('{"action":"done"}')
        return path

    def test_stale_ready_is_retained_but_never_unlocks_command(self):
        o = self.observer('reset')
        self.port.data = b'{"type":"ready","experiment":3,"setup":true}\n'
        o.arm()
        self.assertFalse(o.ready)
        with self.assertRaisesRegex(ValueError, 'Fresh ready'):
            o.wait_ready(self.marker(), ready_timeout=.2)
        self.assertEqual(self.port.writes, [])
        self.assertIn(b'ready', (self.folder / 'uart.bin').read_bytes())
        with self.assertRaisesRegex(ValueError, 'gate'):
            o.command(self.folder / 'run-001', delay=0)

    def test_split_fresh_ready_after_reset_and_monotonic_byte_log(self):
        o = self.observer('reset')
        o.arm()
        self.port.data = b'{"type":"ready",'
        o.poll()
        self.port.data = b'"experiment":3,"setup":true}\n'
        o.poll()
        o.wait_ready(self.marker())
        self.assertTrue(o.ready)
        events = [json.loads(x) for x in (self.folder / 'events.ndjson').read_bytes().splitlines()]
        reads = [x for x in events if x['event'] == 'rx']
        self.assertEqual(reads[1]['offset'], reads[0]['length'])
        self.assertEqual([x['monotonic_ns'] for x in events], sorted(x['monotonic_ns'] for x in events))
        self.assertEqual(self.port.writes, [])

    def test_power_requires_disappearance_and_preserves_missed_ready(self):
        o = self.observer('power')
        o.arm()
        self.present = False
        o.poll()
        self.clock.sleep(5)
        self.present = True
        o.poll()
        with self.assertRaisesRegex(ValueError, 'Fresh ready'):
            o.wait_ready(self.marker(), ready_timeout=.2)
        self.assertEqual(self.port.writes, [])

    def test_power_ready_requires_five_second_absence(self):
        o = self.observer('power')
        o.arm()
        self.present = False
        o.poll()
        self.clock.sleep(1)
        self.present = True
        self.port.data = b'{"type":"ready","experiment":3,"setup":true}\n'
        o.poll()
        with self.assertRaisesRegex(ValueError, 'shorter'):
            o.wait_ready(self.marker())

    def test_setup_failure_duplicate_ready_and_reset_disconnect_stop(self):
        for data in (b'{"type":"ready","experiment":3,"setup":false}\n',
                     b'{"type":"ready","experiment":3,"setup":true}\n' * 2):
            o = self.observer('reset')
            o.arm()
            self.port.data = data
            with self.assertRaisesRegex(ValueError, 'ready'):
                o.poll()
        o = self.observer('reset')
        o.arm()
        self.present = False
        with self.assertRaisesRegex(ValueError, 'disappeared'):
            o.poll()

    def test_schedule_is_separate_and_never_overwrites(self):
        path = self.folder / 'main'
        prepare(path, connection())
        s = json.loads((path / 'schedule.json').read_bytes())
        self.assertEqual(s['event_order'], ['power', 'reset'] * 10)
        self.assertEqual(s['captures'], 60)
        with self.assertRaises(FileExistsError):
            prepare(path, connection())
        c = connection()
        c['other_board_power'] = True
        with self.assertRaises(ValueError):
            connection_ok(c)

    def test_failed_event_is_present_in_analysis(self):
        event = self.folder / 'event'
        event.mkdir()
        (event / 'manifest.json').write_text(json.dumps(dict(kind='power', status='FAIL', artifact_sha256={})))
        r = summarize([event])
        self.assertEqual(r['events'][0]['status'], 'FAIL')
        self.assertIsNone(r['events'][0]['contrast'])
        self.assertEqual(r['groups']['power']['events'], 0)

    def test_one_r_reuses_open_port_and_preserves_full_target_record(self):
        raw = (ROOT / 'experiments/003_dac_adc/results/hardware/uart.ndjson').read_bytes()
        o = self.observer('reset')
        o.arm()
        self.port.data = b'{"type":"ready","experiment":3,"setup":true}\n'
        o.poll()
        o.wait_ready(self.marker())
        def write(value):
            self.port.writes.append(value)
            self.port.data = raw
            return len(value)
        self.port.write = write
        o.command(self.folder / 'run-001', delay=0)
        self.assertEqual(self.port.writes, [b'R'])
        self.assertEqual((self.folder / 'run-001/uart.ndjson').read_bytes(), raw)

    def test_unexpected_reset_during_command_fails(self):
        o = self.observer('reset')
        o.arm()
        self.port.data = b'{"type":"ready","experiment":3,"setup":true}\n'
        o.poll()
        o.wait_ready(self.marker())
        def write(value):
            self.port.data = b'{"type":"ready","experiment":3,"setup":true}\n'
            return len(value)
        self.port.write = write
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            o.command(self.folder / 'run-001', delay=0)

    def test_three_run_contrast_uses_event_as_replication_unit(self):
        event = self.folder / 'event'
        event.mkdir()
        for i in range(1, 4):
            target = event / f'run-{i:03d}'
            target.mkdir()
            raw = ROOT / f'experiments/003_dac_adc/results/scope-study/no_probe_before/run-{i:03d}/uart.ndjson'
            (target / 'uart.ndjson').write_bytes(raw.read_bytes())
        (event / 'manifest.json').write_text(json.dumps(dict(kind='power', status='PASS', artifact_sha256={})))
        result = summarize([event])
        self.assertEqual(result['events'][0]['deltas'], [603, -25, 17])
        self.assertEqual(result['events'][0]['contrast'], 607)
        self.assertEqual(result['groups']['power']['events'], 1)
        self.assertEqual(result['groups']['power']['median'], 607)
        with self.assertRaisesRegex(ValueError, 'Duplicate'):
            summarize([event, event])


if __name__ == '__main__':
    unittest.main()
