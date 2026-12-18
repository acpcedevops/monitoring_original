import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "experiment"))

from compare_wato import build_comparison, write_comparison_csv, write_markdown_report


def run_record(run_id, baseline, workload, interval, samples, decision_count):
    return {
        "run_id": run_id,
        "baseline_id": baseline,
        "workload_type": workload,
        "repeat_index": 1,
        "inclusion_status": "INCLUDED",
        "summary": {
            "effective_interval_s": interval,
            "observed_samples": samples,
            "event_recall": 1.0,
            "event_detection_delay_s": 10.0,
            "monitoring_cpu_mean_percent": 100.0,
            "monitoring_rss_peak_bytes": 1000.0,
            "duplicate_samples": 0,
            "notes": json.dumps({"decision_count": decision_count}),
        },
    }


def write_manifest(root, experiment_id, run_id, mode, adaptive_change):
    path = root / experiment_id / run_id / "run_manifest.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    records = [
        {"reason": "WATO_INITIAL_INTERVAL", "outcome": "APPLIED"},
    ]
    if adaptive_change:
        records.append({"reason": "WATO_ADAPTIVE_CHANGE", "outcome": "APPLIED"})
    records.append({"reason": "WATO_RESTORE_BASELINE", "outcome": "APPLIED"})
    path.write_text(
        json.dumps(
            {
                "mode": mode,
                "remote_target_unchanged": True,
                "policy_path": "policy.json",
                "policy_checksum": "checksum",
                "apply_records": records,
            }
        ),
        encoding="utf-8",
    )


class CompareWatoTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.policy = self.root / "policy.json"
        self.policy.write_text(json.dumps({"policy_version": "wato-test"}), encoding="utf-8")
        self.analysis = {
            "experiment_id": "EXP-TEST",
            "evidence_root": str(self.root),
            "run_count": 2,
            "validity_checks": [{"check": "summary_present", "pass": True, "detail": "0"}],
            "groups": {
                "WATO-ADAPTIVE|idle": {
                    "metrics": {
                        "effective_interval_s": {"mean": 30.0},
                        "observed_samples": {"mean": 8.0},
                        "event_recall": {"mean": ""},
                        "event_detection_delay_s": {"mean": ""},
                        "monitoring_cpu_mean_percent": {"mean": 50.0},
                        "monitoring_rss_peak_bytes": {"mean": 1000.0},
                        "duplicate_samples": {"mean": 0.0},
                    }
                },
                "WATO-FIXED-5S|idle": {
                    "metrics": {
                        "effective_interval_s": {"mean": 5.0},
                        "observed_samples": {"mean": 52.0},
                        "event_recall": {"mean": ""},
                        "event_detection_delay_s": {"mean": ""},
                        "monitoring_cpu_mean_percent": {"mean": 70.0},
                        "monitoring_rss_peak_bytes": {"mean": 1200.0},
                        "duplicate_samples": {"mean": 0.0},
                    }
                },
            },
            "runs": [
                run_record("RUN-ADAPTIVE", "WATO-ADAPTIVE", "idle", 30.0, 8.0, 2),
                run_record("RUN-FIXED", "WATO-FIXED-5S", "idle", 5.0, 52.0, 0),
            ],
        }
        write_manifest(self.root, "EXP-TEST", "RUN-ADAPTIVE", "adaptive", True)
        write_manifest(self.root, "EXP-TEST", "RUN-FIXED", "fixed", False)

    def tearDown(self):
        self.temp.cleanup()

    def test_build_comparison_uses_framework_a_default(self):
        comparison = build_comparison(
            self.analysis, self.root, self.policy, "WATO-ADAPTIVE", "WATO-FIXED-5S"
        )
        self.assertEqual(comparison["framework_a_primary_baseline"], "WATO-FIXED-5S")
        samples = comparison["paired_comparisons"]["WATO-FIXED-5S"]["metrics"]["observed_samples"]
        self.assertEqual(samples["delta_mean"], -44.0)
        self.assertAlmostEqual(samples["pct_delta_mean"], -84.6154, places=3)

    def test_apply_summary_counts_adaptive_applies(self):
        comparison = build_comparison(
            self.analysis, self.root, self.policy, "WATO-ADAPTIVE", "WATO-FIXED-5S"
        )
        adaptive = comparison["apply_summary"]["by_baseline"]["WATO-ADAPTIVE"]
        self.assertEqual(adaptive["adaptive_applied"], 1)
        self.assertEqual(adaptive["restore_applied"], 1)
        self.assertEqual(adaptive["remote_target_unchanged"], 1)

    def test_report_and_csv_are_written(self):
        comparison = build_comparison(
            self.analysis, self.root, self.policy, "WATO-ADAPTIVE", "WATO-FIXED-5S"
        )
        report_path = self.root / "report.md"
        csv_path = self.root / "comparison.csv"
        write_markdown_report(comparison, self.analysis, report_path)
        write_comparison_csv(comparison, csv_path)
        report = report_path.read_text(encoding="utf-8")
        self.assertIn("Framework A", report)
        self.assertIn("No new live apply", report)
        self.assertIn("Expected vs observed WATO changes", report)
        self.assertIn("WATO-ADAPTIVE", report)
        self.assertIn("workload_effect", csv_path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
