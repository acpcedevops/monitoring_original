import csv
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiment"))

from workload import STOP, run_cpu_spike, write_event


class WorkloadTests(unittest.TestCase):
    def setUp(self):
        STOP.clear()

    def tearDown(self):
        STOP.set()
        STOP.clear()

    def test_write_event(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "events" / "events.csv"
            write_event(path, "EXP-TEST", "RUN-TEST", "cpu_spike", "2026-01-01T00:00:00Z", "2026-01-01T00:00:05Z", "high", "node_exporter:9100", "{}")
            write_event(path, "EXP-TEST", "RUN-TEST", "cpu_spike", "2026-01-01T00:01:00Z", "2026-01-01T00:01:05Z", "high", "node_exporter:9100", "{}")
            with path.open("r", newline="", encoding="utf-8") as handle:
                rows = list(csv.DictReader(handle))
            self.assertEqual(len(rows), 2)
            self.assertEqual(rows[0]["experiment_id"], "EXP-TEST")
            self.assertEqual(rows[0]["run_id"], "RUN-TEST")
            self.assertEqual(rows[1]["event_type"], "cpu_spike")
            self.assertEqual(rows[1]["target"], "node_exporter:9100")
            self.assertTrue(rows[0]["event_id"].startswith("EVT-"))
            self.assertNotEqual(rows[0]["event_id"], rows[1]["event_id"])

    def test_run_cpu_spike(self):
        STOP.clear()
        started = time.monotonic()
        run_cpu_spike(0.05, 0.2, 1)
        elapsed = time.monotonic() - started
        self.assertGreaterEqual(elapsed, 0.05)
        self.assertTrue(STOP.is_set())


if __name__ == "__main__":
    unittest.main()
