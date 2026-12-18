import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from analyze_wato_v4_science import (  # noqa: E402
    add_bootstrap,
    contrast_family,
    fault_summary,
    paired_differences,
)


def make_run(baseline, workload, repeat, samples, cpu):
    return {
        "baseline_id": baseline,
        "workload_type": workload,
        "repeat_index": repeat,
        "observed_samples": samples,
        "monitoring_cpu_mean_percent": cpu,
    }


class PairedDifferenceTests(unittest.TestCase):
    """Stage 5: pairs must be matched on workload and repeat before a difference is taken."""

    def test_differences_pair_on_workload_and_repeat(self):
        control = [make_run("WATO-ADAPTIVE", "low", 1, 700, 2.0), make_run("WATO-ADAPTIVE", "low", 2, 640, 2.5)]
        treatment = [make_run("A1_NO_WORKLOAD_AWARENESS", "low", 1, 350, 5.0), make_run("A1_NO_WORKLOAD_AWARENESS", "low", 2, 320, 6.0)]
        differences = paired_differences(control, treatment, ["workload_type", "repeat_index"], "observed_samples")
        self.assertEqual(sorted(differences), sorted([-350.0, -320.0]))

    def test_unpaired_runs_are_not_compared(self):
        control = [make_run("WATO-ADAPTIVE", "low", 1, 700, 2.0)]
        treatment = [make_run("A1_NO_WORKLOAD_AWARENESS", "medium", 1, 350, 5.0)]
        differences = paired_differences(control, treatment, ["workload_type", "repeat_index"], "observed_samples")
        self.assertEqual(differences, [])

    def test_missing_metric_values_are_skipped(self):
        control = [make_run("WATO-ADAPTIVE", "low", 1, None, 2.0)]
        treatment = [make_run("A1_NO_WORKLOAD_AWARENESS", "low", 1, 350, 5.0)]
        differences = paired_differences(control, treatment, ["workload_type", "repeat_index"], "observed_samples")
        self.assertEqual(differences, [])


class BootstrapAttachmentTests(unittest.TestCase):
    """Stage 5: bootstrap CIs are additional evidence, never a replacement."""

    def test_bootstrap_columns_are_added_to_comparison_rows(self):
        control = [make_run("WATO-ADAPTIVE", "low", 1, 700, 2.0), make_run("WATO-ADAPTIVE", "low", 2, 640, 2.5)]
        treatment = [make_run("A1_NO_WORKLOAD_AWARENESS", "low", 1, 350, 5.0), make_run("A1_NO_WORKLOAD_AWARENESS", "low", 2, 320, 6.0)]
        rows = [{"metric": "observed_samples"}]
        add_bootstrap(rows, control, treatment, ["workload_type", "repeat_index"], ["observed_samples"])
        self.assertEqual(rows[0]["bootstrap_n_pairs"], 2)
        self.assertLessEqual(rows[0]["bootstrap_ci95_low"], rows[0]["bootstrap_ci95_high"])

    def test_rows_for_other_metrics_are_untouched(self):
        rows = [{"metric": "query_latency_p50_ms"}]
        add_bootstrap(rows, [], [], ["workload_type", "repeat_index"], ["observed_samples"])
        self.assertNotIn("bootstrap_ci95_low", rows[0])


class ContrastFamilyTests(unittest.TestCase):
    """Stage 5: every treatment baseline is contrasted against the adaptive reference."""

    def test_family_contains_a_row_per_treatment_and_metric(self):
        runs = []
        for repeat in (1, 2):
            runs.append(make_run("WATO-ADAPTIVE", "low", repeat, 700, 2.0))
            runs.append(make_run("A1_NO_WORKLOAD_AWARENESS", "low", repeat, 350, 5.0))
        rows = contrast_family(runs, "WATO-ADAPTIVE", ["A1_NO_WORKLOAD_AWARENESS"],
                               ["observed_samples", "monitoring_cpu_mean_percent"], "overall",
                               "ablation_overall", ["workload_type", "repeat_index"])
        metrics = {row["metric"] for row in rows}
        self.assertEqual(metrics, {"observed_samples", "monitoring_cpu_mean_percent"})
        for row in rows:
            self.assertEqual(row["comparison"], "ablation_overall")
            self.assertEqual(row["n_pairs"], 2)

    def test_missing_treatment_baseline_produces_no_rows(self):
        runs = [make_run("WATO-ADAPTIVE", "low", 1, 700, 2.0)]
        rows = contrast_family(runs, "WATO-ADAPTIVE", ["A1_NO_WORKLOAD_AWARENESS"],
                               ["observed_samples"], "overall", "ablation_overall",
                               ["workload_type", "repeat_index"])
        self.assertEqual(rows, [])


class FaultSummaryTests(unittest.TestCase):
    """Stage 5: Stage 4 evidence must be summarised by rollback outcome."""

    def test_summary_counts_rolled_back_scenarios(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "EXP-WATO-FAULT-V4"
            for index, status in enumerate(("ROLLED_BACK", "ROLLED_BACK_MANUAL")):
                run_dir = root / f"RUN-WATO-FAULT-{index:02d}"
                run_dir.mkdir(parents=True)
                (run_dir / "fault_audit.json").write_text(json.dumps({
                    "run_id": f"RUN-WATO-FAULT-{index:02d}",
                    "fault_id": f"F{index}",
                    "fault_type": "invalid_yaml",
                    "rollback_status": status,
                    "inclusion_status": "INCLUDED" if status == "ROLLED_BACK" else "EXCLUDED",
                    "assertions": {"fault_was_visible": True, "live_config_restored": True,
                                   "targets_up_after_restore": True},
                }), encoding="utf-8")
            summary = fault_summary(tmp)
            self.assertEqual(summary["scenarios"], 2)
            self.assertEqual(summary["rolled_back"], 1)
            self.assertEqual(summary["included"], 1)

    def test_missing_fault_root_returns_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(fault_summary(tmp))


if __name__ == "__main__":
    unittest.main()
