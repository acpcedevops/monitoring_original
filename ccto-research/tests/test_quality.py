import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiment"))

from quality import (
    derive_cpu_utilization,
    detection_intervals,
    evaluate_signal_quality,
    event_detection_summary,
    interval_stats,
    reconstruction_error,
)


class QualityTests(unittest.TestCase):
    def test_interval_stats(self):
        rows = [
            {"metric_name": "up", "timestamp_unix_ms": "1000", "sample_value": "1"},
            {"metric_name": "up", "timestamp_unix_ms": "3000", "sample_value": "1"},
            {"metric_name": "up", "timestamp_unix_ms": "3000", "sample_value": "1"},
            {"metric_name": "up", "timestamp_unix_ms": "7000", "sample_value": "1"},
        ]
        result = interval_stats(rows, "up")
        self.assertEqual(result["sample_count"], 4)
        self.assertEqual(result["duplicate_samples"], 1)
        self.assertEqual(result["effective_interval_s"], 3.0)
        self.assertEqual(result["interval_p50_s"], 3.0)
        self.assertEqual(result["interval_p95_s"], 3.9)

    def test_reconstruction_error(self):
        candidate = [
            {"timestamp_unix_ms": "1000", "sample_value": "11"},
            {"timestamp_unix_ms": "2000", "sample_value": "22"},
            {"timestamp_unix_ms": "3000", "sample_value": "30"},
        ]
        reference = [
            {"timestamp_unix_ms": "1000", "sample_value": "10"},
            {"timestamp_unix_ms": "2000", "sample_value": "20"},
            {"timestamp_unix_ms": "3000", "sample_value": "30"},
        ]
        result = reconstruction_error(candidate, reference, 100)
        self.assertEqual(result["pairs"], 3)
        self.assertEqual(result["mae"], 1.0)
        self.assertEqual(result["rmse"], 1.290994)

    def test_detection_intervals(self):
        rows = [
            {"timestamp_unix_ms": "1000", "sample_value": "10"},
            {"timestamp_unix_ms": "2000", "sample_value": "90"},
            {"timestamp_unix_ms": "3000", "sample_value": "95"},
            {"timestamp_unix_ms": "4000", "sample_value": "10"},
            {"timestamp_unix_ms": "5000", "sample_value": "88"},
            {"timestamp_unix_ms": "6000", "sample_value": "10"},
        ]
        intervals = detection_intervals(rows, ">=", 80, 1.0)
        self.assertEqual(intervals, [(2.0, 4.0), (5.0, 6.0)])

    def test_event_detection_summary(self):
        events = [
            {"event_type": "cpu_spike", "start_utc": "1970-01-01T00:00:02Z", "end_utc": "1970-01-01T00:00:03Z"},
            {"event_type": "cpu_spike", "start_utc": "1970-01-01T00:00:07Z", "end_utc": "1970-01-01T00:00:08Z"},
            {"event_type": "cpu_spike", "start_utc": "1970-01-01T00:00:20Z", "end_utc": "1970-01-01T00:00:21Z"},
            {"event_type": "memory_pressure", "start_utc": "1970-01-01T00:00:02Z", "end_utc": "1970-01-01T00:00:03Z"},
        ]
        intervals = [(2.0, 4.0), (6.0, 7.0)]
        result = event_detection_summary(events, intervals, {"cpu_spike"}, 30.0)
        # The alarm at 6-7 s starts before the event at 7 s, so it is not a detection
        # of that event (a pre-onset alarm would otherwise yield a negative delay).
        self.assertEqual(result["eligible_events"], 3)
        self.assertEqual(result["detected_events"], 1)
        self.assertEqual(result["event_recall"], 0.333333)
        self.assertEqual(result["event_detection_delay_s"], 0.0)

    def test_event_detection_summary_never_reports_a_negative_delay(self):
        events = [
            {"event_type": "cpu_spike", "start_utc": "1970-01-01T00:00:10Z", "end_utc": "1970-01-01T00:00:20Z"},
        ]
        intervals = [(0.0, 60.0)]
        result = event_detection_summary(events, intervals, {"cpu_spike"}, 30.0)
        self.assertEqual(result["detected_events"], 0)
        self.assertEqual(result["event_detection_delay_s"], "")

    def test_evaluate_signal_quality_pass(self):
        events = [
            {"event_type": "cpu_spike", "quality_label": "positive", "start_utc": "1970-01-01T00:00:10Z", "end_utc": "1970-01-01T00:00:20Z"},
            {"event_type": "normal", "quality_label": "negative", "start_utc": "1970-01-01T00:00:30Z", "end_utc": "1970-01-01T00:00:40Z"},
        ]
        samples = []
        for ts, val in [(5,0),(10,1),(15,1),(20,1),(25,0),(30,0),(35,0),(40,0),(45,0)]:
            samples.append({"metric_name":"ccto_workload_event_active","timestamp_unix_ms":str(ts*1000),"sample_value":str(val)})
        result = evaluate_signal_quality(events, samples, "ccto_workload_event_active", ">=", 0.5, {"cpu_spike"}, 2.0, 1.0)
        self.assertEqual(result["event_recall"], 1.0)
        self.assertEqual(result["false_positive_rate"], 0.0)
        self.assertGreaterEqual(result["event_detection_delay_s"], 0.0)
        self.assertTrue(result["validation_pass"])

    def test_evaluate_signal_quality_ignores_guard_windows(self):
        events = [
            {"event_type": "cpu_spike", "quality_label": "positive", "start_utc": "1970-01-01T00:00:10Z", "end_utc": "1970-01-01T00:00:20Z"},
            {"event_type": "normal", "quality_label": "guard", "start_utc": "1970-01-01T00:00:20Z", "end_utc": "1970-01-01T00:00:25Z"},
            {"event_type": "normal", "quality_label": "negative", "start_utc": "1970-01-01T00:00:30Z", "end_utc": "1970-01-01T00:00:40Z"},
        ]
        samples = []
        for ts, val in [(5,0),(10,1),(15,1),(20,1),(25,0),(30,0),(35,0),(40,0)]:
            samples.append({"metric_name":"ccto_workload_event_active","timestamp_unix_ms":str(ts*1000),"sample_value":str(val)})
        result = evaluate_signal_quality(events, samples, "ccto_workload_event_active", ">=", 0.5, {"cpu_spike"}, 2.0, 1.0)
        self.assertEqual(result["negative_windows"], 1, "guard window must not count as a negative")
        self.assertEqual(result["event_recall"], 1.0)
        self.assertEqual(result["false_positive_rate"], 0.0)

    def test_evaluate_signal_quality_does_not_credit_a_pre_existing_alarm(self):
        events = [
            {"event_type": "cpu_spike", "quality_label": "positive", "start_utc": "1970-01-01T00:00:10Z", "end_utc": "1970-01-01T00:00:20Z"},
        ]
        samples = []
        for ts, val in [(0,1),(5,1),(10,1),(15,1),(20,1),(25,1),(30,0)]:
            samples.append({"metric_name":"ccto_workload_event_active","timestamp_unix_ms":str(ts*1000),"sample_value":str(val)})
        result = evaluate_signal_quality(events, samples, "ccto_workload_event_active", ">=", 0.5, {"cpu_spike"}, 2.0, 1.0)
        self.assertEqual(result["event_recall"], 0.0)
        self.assertEqual(result["event_detection_delay_s"], "")

    def test_derive_cpu_utilization_counts_iowait_as_idle(self):
        """D2: iowait is idle time, as in /proc/stat and the independent ground truth."""
        target = "node_exporter:1"
        rows = []

        def counter_point(ts_ms, mode, value):
            return {
                "metric_name": "node_cpu_seconds_total",
                "labels_json": json.dumps({"instance": target, "cpu": "0", "mode": mode}),
                "timestamp_unix_ms": str(ts_ms),
                "sample_value": str(value),
            }

        # 10 s window: idle +5 s, iowait +4 s, user +1 s -> utilization 10 %.
        for mode, delta in (("idle", 5), ("iowait", 4), ("user", 1)):
            rows.append(counter_point(1000, mode, 0))
            rows.append(counter_point(11000, mode, delta))
        derived = derive_cpu_utilization(rows, target)
        self.assertEqual(len(derived), 1)
        self.assertAlmostEqual(derived[0]["sample_value"], 10.0, places=6)


if __name__ == "__main__":
    unittest.main()
