import sys
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiment"))

from ground_truth import (
    SystemCPUMonitor,
    attach_observed_peaks,
    cpu_utilization_delta,
    evaluate_detections,
    validate_detection_metrics,
    validate_ground_truth,
)


def event(event_id, label, start, end, event_type="cpu_spike"):
    return {
        "event_id": event_id,
        "event_type": event_type,
        "quality_label": label,
        "start_utc": datetime.fromtimestamp(start, timezone.utc).isoformat().replace("+00:00", "Z"),
        "end_utc": datetime.fromtimestamp(end, timezone.utc).isoformat().replace("+00:00", "Z"),
    }


class GroundTruthEvaluationTests(unittest.TestCase):
    def test_duplicate_detection_is_not_a_second_true_positive(self):
        events = [event("P1", "positive", 100, 160), event("N1", "negative", 200, 260, "normal")]
        result = evaluate_detections(events, [(105, 110), (120, 125)], 30)
        self.assertEqual(result["tp_events"], 1)
        self.assertEqual(result["fp_detection_intervals"], 1)
        self.assertEqual(result["fn_events"], 0)
        self.assertEqual(result["tn_negative_windows"], 1)
        self.assertEqual(result["duplicate_unmatched_detections_in_positive_windows"], 1)
        self.assertEqual(result["recall"], 1.0)
        self.assertEqual(result["precision"], 0.5)
        self.assertEqual(result["false_positive_rate"], 0.0)
        self.assertEqual(result["detection_delay_mean_s"], 5.0)

    def test_preexisting_detection_is_not_an_event_onset(self):
        result = evaluate_detections([event("P1", "positive", 100, 160)], [(90, 130)], 30)
        self.assertEqual(result["tp_events"], 0)
        self.assertEqual(result["fn_events"], 1)
        self.assertEqual(result["fp_detection_intervals"], 1)
        self.assertEqual(result["recall"], 0.0)
        self.assertEqual(result["false_negative_rate"], 1.0)

    def test_negative_window_overlap_controls_fpr_and_tn(self):
        negative = [event("N1", "negative", 200, 260, "normal")]
        false_positive = evaluate_detections(negative, [(195, 205)], 30)
        true_negative = evaluate_detections(negative, [], 30)
        self.assertEqual(false_positive["fp_negative_windows"], 1)
        self.assertEqual(false_positive["tn_negative_windows"], 0)
        self.assertEqual(false_positive["false_positive_rate"], 1.0)
        self.assertEqual(true_negative["tn_negative_windows"], 1)
        self.assertEqual(true_negative["false_positive_rate"], 0.0)

    def test_detection_is_matched_to_only_one_event(self):
        events = [event("P1", "positive", 100, 110), event("P2", "positive", 120, 130)]
        result = evaluate_detections(events, [(105, 106)], 30)
        self.assertEqual(result["tp_events"], 1)
        self.assertEqual(result["fn_events"], 1)
        self.assertEqual(result["recall"], 0.5)

    def test_guard_windows_are_excluded_from_positives_and_negatives(self):
        events = [
            event("P1", "positive", 100, 160),
            event("G1", "guard", 160, 165, "normal"),
            event("N1", "negative", 165, 225, "normal"),
        ]
        events[0]["peak_observation_status"] = "OBSERVED"
        events[2]["negative_window_status"] = "QUIESCENT"
        result = evaluate_detections(events, [(105, 110)], 30)
        self.assertEqual(result["positive_events"], 1)
        self.assertEqual(result["negative_windows"], 1)
        self.assertEqual(result["false_positive_rate"], 0.0)
        validation = validate_ground_truth(events)
        self.assertEqual(validation["negative_windows"], 1)
        self.assertTrue(validation["ground_truth_valid"], validation["ground_truth_invalid_reasons"])

    def test_one_detection_interval_may_cover_several_negative_windows(self):
        """D5: the validator must accept fp_detection_intervals < fp_negative_windows."""
        events = [
            event("P1", "positive", 100, 160),
            event("N1", "negative", 200, 260, "normal"),
            event("N2", "negative", 300, 360, "normal"),
            event("N3", "negative", 400, 460, "normal"),
        ]
        result = evaluate_detections(events, [(90, 500)], 30)
        self.assertEqual(result["fp_detection_intervals"], 1)
        self.assertEqual(result["fp_negative_windows"], 3)
        self.assertEqual(result["false_positive_rate"], 1.0)
        self.assertEqual(validate_detection_metrics(result), [])

    def test_observed_peak_is_inside_event_window(self):
        events = [event("P1", "positive", 100, 115)]
        observations = [
            {"timestamp_unix_ms": "95000", "sample_value": "99"},
            {"timestamp_unix_ms": "105000", "sample_value": "50"},
            {"timestamp_unix_ms": "110000", "sample_value": "90"},
            {"timestamp_unix_ms": "120000", "sample_value": "100"},
        ]
        result = attach_observed_peaks(events, observations, "test")
        self.assertEqual(result[0]["observed_peak_unix_ms"], 110000)
        self.assertEqual(result[0]["observed_peak_cpu_percent"], 90.0)
        self.assertEqual(result[0]["peak_observation_status"], "OBSERVED")

    def test_cpu_utilization_delta(self):
        self.assertEqual(cpu_utilization_delta({"total": 100, "idle": 40}, {"total": 200, "idle": 60}), 80.0)
        self.assertIsNone(cpu_utilization_delta({"total": 100, "idle": 40}, {"total": 100, "idle": 40}))

    def test_system_cpu_monitor_waits_and_records(self):
        monitor = SystemCPUMonitor(0.1)
        monitor.start()
        time.sleep(0.25)
        rows = monitor.stop()
        self.assertGreaterEqual(len(rows), 1)
        self.assertGreaterEqual(rows[0]["elapsed_s"], 0.05)
        self.assertEqual(rows[0]["verification_status"], "VERIFIED")


if __name__ == "__main__":
    unittest.main()
