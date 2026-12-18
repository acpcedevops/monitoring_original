import csv
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from analyze_wato_v3_science import (  # noqa: E402
    aggregate_detection,
    compare_pairs,
    holm_adjust,
    paired_test,
    write_csv,
)


class AnalysisUtilityTests(unittest.TestCase):
    def test_zero_differences_are_not_evidence_of_effect(self):
        result = paired_test([0.0] * 5)
        self.assertEqual(result["wilcoxon_p"], 1.0)
        self.assertEqual(result["paired_t_p"], 1.0)
        self.assertEqual(result["cohen_dz"], 0.0)
        self.assertEqual(result["rank_biserial"], 0.0)
        self.assertEqual(result["n_nonzero"], 0)

    def test_holm_adjustment_is_monotonic(self):
        rows = [{"wilcoxon_p": 0.01}, {"wilcoxon_p": 0.04}, {"wilcoxon_p": 0.02}]
        adjusted = holm_adjust(rows)
        self.assertEqual([row["holm_p"] for row in adjusted], [0.03, 0.04, 0.04])

    def test_csv_writer_preserves_union_of_fields(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "rows.csv"
            write_csv(path, [{"a": 1}, {"a": 2, "b": 3}])
            with path.open(newline="", encoding="utf-8") as handle:
                rows = list(csv.DictReader(handle))
            self.assertEqual(rows[1]["b"], "3")

    def test_sample_reduction_is_control_minus_treatment(self):
        control = [{"baseline_id": "FIXED", "workload_type": "high", "repeat_index": 1, "observed_samples": 20}]
        treatment = [{"baseline_id": "ADAPTIVE", "workload_type": "high", "repeat_index": 1, "observed_samples": 10}]
        rows = compare_pairs(control, treatment, ["repeat_index"], ["observed_samples"], "test", "ADAPTIVE_minus_FIXED", "high")
        self.assertEqual(rows[0]["sample_reduction_percent_mean"], 50.0)

    def test_detection_pooling_preserves_undefined_fpr(self):
        run = {
            "baseline_id": "WATO-ADAPTIVE",
            "workload_type": "high",
            "tp_events": 1,
            "fp_detection_intervals": 0,
            "fn_events": 0,
            "tn_negative_windows": 0,
            "fp_negative_windows": 0,
            "detection_intervals": 1,
            "_delays": [12.0],
            "event_derivation": "RECORDED_VERIFIED",
        }
        result = aggregate_detection([run], "main", "WATO-ADAPTIVE", "high")
        self.assertEqual(result["recall"], 1.0)
        self.assertEqual(result["precision"], 1.0)
        self.assertIsNone(result["false_positive_rate"])
        self.assertEqual(result["detection_delay_mean_s"], 12.0)


if __name__ == "__main__":
    unittest.main()
