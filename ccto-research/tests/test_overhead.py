import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiment"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from overhead import process_component
from runner import OverheadThread
from wato_live_run import OverheadMonitor


class ProcessComponentTests(unittest.TestCase):
    def test_matches_process_identity(self):
        names = ["node_exporter", "otelcol-contrib", "victoria-metrics-prod", "grafana"]
        self.assertEqual(process_component(names, "node_exporter", "/usr/local/bin/node_exporter"), "node_exporter")
        self.assertEqual(process_component(names, "otelcol-contrib", "/otelcol-contrib --config=/etc/otel.yaml"), "otelcol-contrib")
        self.assertEqual(process_component(names, "victoria-metric", "/usr/bin/victoria-metrics-prod"), "victoria-metrics-prod")
        self.assertEqual(process_component(names, "grafana", "/usr/share/grafana/bin/grafana server"), "grafana")

    def test_does_not_match_target_arguments(self):
        names = ["node_exporter"]
        self.assertIsNone(
            process_component(
                names,
                "python3",
                "python3 scripts/wato_live_run.py --target node_exporter:9100",
                "/usr/bin/python3",
            )
        )
        self.assertIsNone(
            process_component(
                names,
                "python3",
                "python3 experiment/workload.py --target node_exporter:9100",
                "/usr/bin/python3",
            )
        )

    def test_executable_basename_handles_truncated_comm(self):
        self.assertEqual(
            process_component(["victoria-metrics-prod"], "victoria-metric", "/opt/bin/victoria-metrics-prod"),
            "victoria-metrics-prod",
        )


class FirstSampleTimingTests(unittest.TestCase):
    def test_live_monitor_waits_before_first_sample(self):
        events = []
        monitor = OverheadMonitor(["node_exporter"], 5.0)
        monitor.sampler = FakeSampler(events)
        monitor.stop_event = FakeStopEvent(events)
        monitor._run()
        self.assertEqual(events, ["wait:5.0", "sample"])
        self.assertEqual(monitor.latest(), 12.5)

    def test_experiment_thread_waits_before_first_sample(self):
        events = []
        thread = OverheadThread(["node_exporter"], 5.0, "EXP-TEST", "RUN-TEST")
        thread.sampler = FakeSampler(events)
        thread.stop_event = FakeStopEvent(events)
        thread._run()
        self.assertEqual(events, ["wait:5.0", "sample"])


class FakeSampler:
    def __init__(self, events):
        self.events = events
        self.interval_seconds = 5.0
        self.rows = []

    def sample(self):
        self.events.append("sample")
        self.rows.append({"component": "monitoring_aggregate", "cpu_percent": 12.5})


class FakeStopEvent:
    def __init__(self, events):
        self.events = events
        self.finished = False

    def is_set(self):
        return self.finished

    def wait(self, timeout):
        self.events.append("wait:" + str(timeout))
        self.finished = True
        return False


if __name__ == "__main__":
    unittest.main()
