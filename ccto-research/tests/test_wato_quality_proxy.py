import json
import math
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from validate_wato_quality_proxy import (  # noqa: E402
    ALPHA,
    BOOTSTRAP_ITERATIONS,
    bootstrap_spearman_ci,
    build_verdict,
    cell_validity,
    collect_replication_arm,
    collect_runs,
    holm_adjust,
    kruskal_wallis,
    lack_of_fit_f_test,
    pinned_interval_for,
    run_outcome,
    run_proxy_values,
    spearman_rho,
    usable_rows,
)

INTERVALS = (5, 10, 15, 30)
WORKLOADS = ("low", "medium", "high")


def synthetic_rows(proxy_trend=True, repeats=15):
    rows = []
    for workload in WORKLOADS:
        for interval in INTERVALS:
            for repeat in range(1, repeats + 1):
                if proxy_trend:
                    proxy = 0.90 - 0.01 * interval + 0.001 * (repeat % 3)
                    recall = 0.90 - 0.01 * interval + 0.01 * (repeat % 3)
                else:
                    proxy = 0.50 + 0.01 * (repeat % 5)
                    recall = 0.50 + 0.01 * ((repeat + 2) % 5)
                rows.append({
                    "run_id": f"RUN-WATO-P3-{interval}S-{workload.upper()}-R{repeat:02d}",
                    "workload": workload,
                    "interval_s": float(interval),
                    "proxy_median": proxy,
                    "recall": min(max(recall, 0.0), 1.0),
                    "ground_truth_valid": True,
                    "detection_metrics_valid": True,
                    "inclusion_status": "INCLUDED",
                    "positive_windows": 3,
                })
    return rows


def write_run(run_dir, run_id, interval, proxy_values, recall, gt_valid=True, workload="high"):
    run_dir.mkdir(parents=True, exist_ok=True)
    decisions = [{
        "decision_index": index,
        "chosen_interval_s": interval,
        "candidates": [{
            "interval_s": float(interval),
            "quality_proxy": value,
            "risk_score": 0.01,
            "feasible": True,
        }],
    } for index, value in enumerate(proxy_values)]
    (run_dir / "decision_log.jsonl").write_text(
        "\n".join(json.dumps(record) for record in decisions) + "\n", encoding="utf-8")
    (run_dir / "ground_truth_metrics.json").write_text(json.dumps({"results": {
        "recall": recall,
        "precision": 1.0,
        "detection_delay_mean_s": 10.0,
        "false_negative_rate": 0.3,
        "false_positive_rate": 0.2,
        "tp_events": 2,
        "fn_events": 1,
        "positive_windows": 3,
        "event_records": [
            {"quality_label": "positive", "classification": "TP"},
            {"quality_label": "positive", "classification": "TP"},
            {"quality_label": "positive", "classification": "FN"},
            {"quality_label": "negative", "classification": "TN"},
        ],
        "detection_metrics_valid": True,
        "ground_truth_validation": {
            "ground_truth_valid": gt_valid,
            "negative_windows": 3,
            "negative_windows_quiescent": 3 if gt_valid else 1,
        },
    }}), encoding="utf-8")
    (run_dir / "run_summary.json").write_text(json.dumps({
        "inclusion_status": "INCLUDED",
        "effective_interval_s": float(interval),
        "applied_interval_s": float(interval),
    }), encoding="utf-8")
    return run_dir


class EvidenceLoadingTests(unittest.TestCase):
    def test_run_proxy_values_selects_only_the_pinned_interval(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "RUN-TEST"
            run_dir.mkdir()
            records = [
                {"candidates": [{"interval_s": 5.0, "quality_proxy": 0.9}]},
                {"candidates": [{"interval_s": 30.0, "quality_proxy": 0.1}]},
            ]
            (run_dir / "decision_log.jsonl").write_text(
                "\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")
            self.assertEqual(run_proxy_values(run_dir / "decision_log.jsonl", 30.0), [0.1])
            self.assertEqual(run_proxy_values(run_dir / "decision_log.jsonl", 5.0), [0.9])

    def test_run_outcome_computes_detection_coverage(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = write_run(Path(tmp) / "RUN-T", "RUN-T", 5, [0.9], 0.5)
            outcome = run_outcome(run_dir / "ground_truth_metrics.json")
        self.assertAlmostEqual(outcome["detection_coverage"], 2 / 3)
        self.assertEqual(outcome["positive_windows"], 3)
        self.assertTrue(outcome["ground_truth_valid"])
        self.assertTrue(outcome["detection_metrics_valid"])

    def test_collect_runs_reads_proxy_and_outcome(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "EXP-TEST"
            write_run(root / "RUN-WATO-P3-5S-HIGH-R01", "RUN-WATO-P3-5S-HIGH-R01", 5, [0.9, 0.8], 0.667)
            (root / "RUN-WATO-P3-5S-HIGH-R01-INVALID-20261212").mkdir()
            rows = collect_runs(Path(tmp), "EXP-TEST")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["interval_s"], 5.0)
        self.assertAlmostEqual(rows[0]["proxy_median"], 0.85)
        self.assertEqual(rows[0]["inclusion_status"], "INCLUDED")

    def test_pinned_interval_falls_back_to_the_run_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "RUN-T"
            run_dir.mkdir()
            (run_dir / "run_manifest.json").write_text(json.dumps({"candidate_intervals_s": [15]}), encoding="utf-8")
            self.assertEqual(pinned_interval_for({}, run_dir), 15.0)

    def test_collect_replication_arm_parses_fixed_runs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "EXP-WATO-MAIN-V4"
            run_dir = root / "RUN-WATO-FIXED-5S-HIGH-R01"
            run_dir.mkdir(parents=True)
            (run_dir / "ground_truth_metrics.json").write_text(json.dumps({"results": {
                "recall": 0.667,
                "precision": 1.0,
                "event_records": [],
                "detection_metrics_valid": True,
                "ground_truth_validation": {"ground_truth_valid": True},
            }}), encoding="utf-8")
            (run_dir / "run_summary.json").write_text(json.dumps({"inclusion_status": "INCLUDED"}), encoding="utf-8")
            rows = collect_replication_arm(Path(tmp))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["interval_s"], 5.0)
        self.assertEqual(rows[0]["workload"], "high")


class StatisticsTests(unittest.TestCase):
    def test_spearman_rho_detects_a_monotone_relationship(self):
        rho, pvalue = spearman_rho([1, 2, 3, 4, 5], [2, 4, 6, 8, 10])
        self.assertAlmostEqual(rho, 1.0)
        self.assertLess(pvalue, 0.05)

    def test_spearman_rho_detects_no_relationship(self):
        rho, _ = spearman_rho([1, 2, 3, 4, 5], [3, 1, 4, 1, 5])
        self.assertLess(abs(rho), 0.5)

    def test_bootstrap_ci_brackets_the_point_estimate(self):
        x = [float(v) for v in range(1, 31)]
        y = [v * 2 + 1 for v in x]
        rho, _ = spearman_rho(x, y)
        low, high = bootstrap_spearman_ci(x, y, iterations=2000, seed=7)
        self.assertIsNotNone(low)
        self.assertLessEqual(low, rho)
        self.assertGreaterEqual(high, rho)

    def test_bootstrap_is_deterministic_for_a_seed(self):
        x = [float(v) for v in range(1, 21)]
        y = [v % 7 for v in x]
        first = bootstrap_spearman_ci(x, y, iterations=500, seed=11)
        second = bootstrap_spearman_ci(x, y, iterations=500, seed=11)
        self.assertEqual(first, second)

    def test_holm_adjustment_is_monotone_and_bounded(self):
        adjusted = holm_adjust([0.01, 0.04, 0.03])
        self.assertEqual(len(adjusted), 3)
        for value in adjusted:
            self.assertGreaterEqual(value, 0.0)
            self.assertLessEqual(value, 1.0)
        ordered = [adjusted[i] for i in np.argsort([0.01, 0.04, 0.03])]
        self.assertEqual(ordered, sorted(ordered))

    def test_kruskal_wallis_detects_group_separation(self):
        h, pvalue = kruskal_wallis([[1, 2, 3], [10, 11, 12], [20, 21, 22]])
        self.assertLess(pvalue, ALPHA)
        h, pvalue = kruskal_wallis([[1, 2, 3], [1, 2, 3], [1, 2, 3]])
        self.assertGreater(pvalue, ALPHA)

    def test_lack_of_fit_accepts_an_exact_linear_relation(self):
        # 12 cell means, 4 workloads x 3 levels, each replicated 3 times inside its cell
        x = [1.0, 1.2, 1.4, 1.6, 1.8, 2.0, 2.2, 2.4, 2.6, 2.8, 3.0, 3.2]
        y = [math.log(0.9 - 0.1 * value) for value in x]
        groups = ["a", "a", "a", "a", "b", "b", "b", "b", "c", "c", "c", "c"]
        replicate_n = [3] * 12
        within_ss = [0.0009] * 12
        result = lack_of_fit_f_test(x, y, groups, replicate_n, within_ss)
        self.assertIsNotNone(result)
        self.assertGreater(result["p"], ALPHA)

    def test_lack_of_fit_flags_a_curved_relation(self):
        x = [1.0, 1.2, 1.4, 1.6, 1.8, 2.0, 2.2, 2.4, 2.6, 2.8, 3.0, 3.2]
        y = [math.log(0.2 + 0.6 * (value - 1.0) ** 2) for value in x]
        groups = ["a", "a", "a", "a", "b", "b", "b", "b", "c", "c", "c", "c"]
        replicate_n = [3] * 12
        within_ss = [0.0009] * 12
        result = lack_of_fit_f_test(x, y, groups, replicate_n, within_ss)
        self.assertIsNotNone(result)
        self.assertLess(result["p"], ALPHA)

    def test_lack_of_fit_needs_pure_error_information(self):
        x = [1.0, 1.2, 1.4, 1.6, 1.8, 2.0]
        y = [0.5, 0.4, 0.3, 0.2, 0.1, 0.05]
        self.assertIsNone(lack_of_fit_f_test(x, y, ["a", "a", "b", "b", "c", "c"]))


class ProtocolTests(unittest.TestCase):
    def test_cell_validity_requires_fifteen_repeats(self):
        rows = synthetic_rows(repeats=10)
        cells = cell_validity(rows)
        self.assertTrue(all(not cell["valid"] for cell in cells.values()))

    def test_cell_validity_rejects_ground_truth_invalid_heavy_cells(self):
        rows = synthetic_rows()
        for row in rows:
            if row["workload"] == "high" and row["interval_s"] == 30.0:
                row["ground_truth_valid"] = False
                if len([r for r in rows if r["workload"] == "high" and r["interval_s"] == 30.0 and r["ground_truth_valid"] is False]) > 3:
                    break
        cells = cell_validity(rows)
        self.assertFalse(cells[("high", 30.0)]["valid"])
        self.assertTrue(cells[("low", 5.0)]["valid"])

    def test_usable_rows_excludes_invalid_and_unincluded_runs(self):
        rows = synthetic_rows()
        rows[0]["ground_truth_valid"] = False
        rows[1]["inclusion_status"] = "EXCLUDED"
        rows[2]["detection_metrics_valid"] = False
        self.assertEqual(len(usable_rows(rows)), len(rows) - 3)

    def test_verdict_validates_a_consistent_proxy(self):
        rows = synthetic_rows(proxy_trend=True)
        verdict = build_verdict(rows, [], bootstrap_iterations=300)
        self.assertTrue(verdict["quality_proxy_validated"])
        for workload in WORKLOADS:
            self.assertTrue(verdict["workload_verdict"][workload]["quality_proxy_validated"])
        self.assertIn("may be interpreted", verdict["p35_consequence"])

    def test_verdict_withholds_validation_for_an_unrelated_proxy(self):
        rows = synthetic_rows(proxy_trend=False)
        verdict = build_verdict(rows, [], bootstrap_iterations=300)
        self.assertFalse(verdict["quality_proxy_validated"])
        for workload in WORKLOADS:
            self.assertFalse(verdict["workload_verdict"][workload]["quality_proxy_validated"])
        self.assertIn("withdrawn", verdict["p35_consequence"])

    def test_bootstrap_iteration_count_is_the_preregistered_value(self):
        self.assertEqual(BOOTSTRAP_ITERATIONS, 10000)

    def test_verdict_records_the_p35_exit_clause(self):
        rows = synthetic_rows(proxy_trend=False)
        verdict = build_verdict(rows, [], bootstrap_iterations=300)
        self.assertIn("quality floor is reported as a design constraint", verdict["p35_consequence"])


if __name__ == "__main__":
    import numpy as np  # noqa: E402  (used by one assertion helper)
    unittest.main()
