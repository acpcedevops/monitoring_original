import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiment"))

from wato import (
    WATOConfig,
    WATOController,
    ensure_remote_job_unchanged,
    propose_collector_yaml,
    validate_policy,
    write_decision_log,
)

START_S = 1764300000.0


def features(**overrides):
    base = {
        "window_s": 60.0,
        "sample_count": 12,
        "cadence_sample_count": 4,
        "expected_samples": 4,
        "missing_samples": 0,
        "missing_sample_rate": 0.0,
        "observed_interval_s": 15.0,
        "cpu_utilization_volatility": 1.0,
        "spike_pressure": 0.0,
    }
    base.update(overrides)
    return base


def make_config(**overrides):
    policy = {
        "policy_version": "wato-test-v1",
        "candidate_intervals_s": [5, 10, 15, 30],
        "min_interval_s": 5,
        "max_interval_s": 30,
        "cost_budget_samples_per_hour": 720,
        "quality_min_proxy": 0.4,
        "max_missing_sample_rate": 0.25,
        "max_query_latency_p95_ms": 1500,
        "max_overhead_cpu_percent": 25,
        "hysteresis_margin": 0.05,
        "cooldown_s": 0,
        "min_observations": 1,
        "rollback_window_s": 120,
        "rollback_proxy_drop": 0.15,
        "event_active_max_interval_s": 10,
        "volatility_scale": 20,
        "quality_tau_s": 45,
        "quality_risk_sensitivity": 2,
        "disable_hysteresis": False,
        "disable_cooldown": False,
        "disable_rollback": False,
    }
    policy.update(overrides)
    return WATOConfig(policy)


def decide(controller, timestamp, feature_payload=None, signals=None):
    controller.observe(timestamp, feature_payload or features(), signals or {})
    controller.decide()
    return controller.decision_log()[-1]


class WATOConfigTests(unittest.TestCase):
    def test_default_policy_is_valid(self):
        self.assertTrue(validate_policy({})["valid"])
        config = WATOConfig({})
        self.assertEqual(config.candidate_intervals_s, [5.0, 10.0, 15.0, 30.0])

    def test_invalid_interval_order_is_rejected(self):
        report = validate_policy({"candidate_intervals_s": [30, 5, 10, 15]})
        self.assertFalse(report["valid"])
        with self.assertRaises(ValueError):
            WATOConfig({"candidate_intervals_s": [30, 5, 10, 15]})

    def test_out_of_range_thresholds_are_rejected(self):
        report = validate_policy(
            {
                "quality_min_proxy": 1.5,
                "max_missing_sample_rate": -0.1,
                "min_observations": 0,
            }
        )
        self.assertFalse(report["valid"])
        self.assertTrue(any("quality_min_proxy" in error for error in report["errors"]))
        self.assertTrue(any("max_missing_sample_rate" in error for error in report["errors"]))
        self.assertTrue(any("min_observations" in error for error in report["errors"]))

    def test_remote_job_is_preserved_by_proposal(self):
        before = """receivers:
  prometheus:
    config:
      scrape_configs:
        - job_name: node_exporter
          scrape_interval: 30s
          static_configs:
            - targets: ["node_exporter:9100"]
        - job_name: node_exporter_remote
          scrape_interval: 15s
          static_configs:
            - targets: ["REMOTE_TARGET_HOST:9100"]
"""
        after = propose_collector_yaml(before, 5)
        self.assertIn("scrape_interval: 5s", after)
        self.assertIn("scrape_interval: 15s", after)
        self.assertTrue(ensure_remote_job_unchanged(before, after))


class WATOControllerTests(unittest.TestCase):
    def test_budget_selects_largest_feasible_interval(self):
        controller = WATOController(make_config(cost_budget_samples_per_hour=200, quality_min_proxy=0.0))
        record = decide(controller, START_S)
        self.assertEqual(record["chosen_interval_s"], 30.0)
        self.assertLessEqual(record["chosen_cost_samples_per_hour"], 200.0)

    def test_event_signal_forces_shorter_interval(self):
        controller = WATOController(make_config(disable_hysteresis=True), initial_interval_s=30)
        record = decide(controller, START_S, signals={"event_active": True})
        self.assertEqual(record["chosen_interval_s"], 10.0)
        self.assertIn("EVENT_ACTIVE", record["reason_codes"])

    def test_cooldown_blocks_early_switch(self):
        controller = WATOController(
            make_config(cooldown_s=30, disable_hysteresis=True),
            initial_interval_s=30,
        )
        first = decide(controller, START_S, signals={"event_active": True})
        self.assertEqual(first["chosen_interval_s"], 10.0)
        second = decide(controller, START_S + 5, signals={"event_active": False})
        self.assertEqual(second["chosen_interval_s"], 10.0)
        self.assertIn("COOLDOWN_BLOCKED", second["reason_codes"])

    def test_min_observations_blocks_first_adaptive_change(self):
        controller = WATOController(
            make_config(min_observations=2, disable_hysteresis=True),
            initial_interval_s=30,
        )
        first = decide(controller, START_S, signals={"event_active": True})
        self.assertEqual(first["chosen_interval_s"], 30.0)
        self.assertIn("MIN_OBSERVATION_BLOCKED", first["reason_codes"])
        second = decide(controller, START_S + 15, signals={"event_active": True})
        self.assertEqual(second["chosen_interval_s"], 10.0)

    def test_hysteresis_blocks_small_proxy_change(self):
        controller = WATOController(
            make_config(hysteresis_margin=0.5),
            initial_interval_s=15,
        )
        record = decide(controller, START_S)
        self.assertEqual(record["chosen_interval_s"], 15.0)
        self.assertIn("HYSTERESIS_BLOCKED", record["reason_codes"])

    def test_missing_sample_violation_rolls_back(self):
        controller = WATOController(make_config(), initial_interval_s=30)
        record = decide(
            controller,
            START_S,
            feature_payload=features(missing_samples=8, missing_sample_rate=0.5),
        )
        self.assertEqual(record["rollback_status"], "ROLLED_BACK")
        self.assertEqual(record["chosen_interval_s"], 5.0)
        self.assertIn("ROLLBACK_MISSING_SAMPLE_VIOLATION", record["reason_codes"])

    def test_workload_awareness_ablation_ignores_event_pressure(self):
        controller = WATOController(
            make_config(disable_workload_awareness=True, disable_hysteresis=True),
            initial_interval_s=30,
        )
        record = decide(
            controller,
            START_S,
            feature_payload=features(cpu_utilization_volatility=100.0, spike_pressure=1.0),
            signals={"event_active": True},
        )
        self.assertEqual(record["chosen_interval_s"], 30.0)
        self.assertIn("WORKLOAD_AWARENESS_DISABLED", record["reason_codes"])
        self.assertNotIn("EVENT_ACTIVE", record["reason_codes"])
        self.assertEqual(record["candidates"][-1]["risk_components"]["event"], 0.0)
        self.assertEqual(record["candidates"][-1]["risk_components"]["spike"], 0.0)

    def test_quality_constraint_ablation_bypasses_quality_rollback(self):
        controller = WATOController(
            make_config(disable_quality_constraints=True, disable_hysteresis=True),
            initial_interval_s=30,
        )
        record = decide(
            controller,
            START_S,
            feature_payload=features(missing_samples=8, missing_sample_rate=0.5),
            signals={"query_latency_p95_ms": 2000.0, "overhead_cpu_percent": 50.0},
        )
        self.assertEqual(record["rollback_status"], "NONE")
        self.assertEqual(record["chosen_interval_s"], 30.0)
        self.assertIn("QUALITY_CONSTRAINTS_DISABLED", record["reason_codes"])

    def test_hysteresis_ablation_allows_small_proxy_change(self):
        controller = WATOController(
            make_config(hysteresis_margin=0.5, disable_hysteresis=True),
            initial_interval_s=15,
        )
        record = decide(controller, START_S)
        self.assertEqual(record["chosen_interval_s"], 30.0)
        self.assertNotIn("HYSTERESIS_BLOCKED", record["reason_codes"])

    def test_cooldown_ablation_allows_immediate_switch(self):
        controller = WATOController(
            make_config(cooldown_s=30, disable_hysteresis=True, disable_cooldown=True),
            initial_interval_s=30,
        )
        first = decide(controller, START_S, signals={"event_active": True})
        second = decide(controller, START_S + 5, signals={"event_active": False})
        self.assertEqual(first["chosen_interval_s"], 10.0)
        self.assertEqual(second["chosen_interval_s"], 30.0)
        self.assertNotIn("COOLDOWN_BLOCKED", second["reason_codes"])

    def test_decision_log_is_written_as_jsonl_audit(self):
        controller = WATOController(make_config(), initial_interval_s=30)
        decide(controller, START_S, feature_payload=features(missing_samples=8, missing_sample_rate=0.5))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "decision_log.jsonl"
            write_decision_log(path, controller.decision_log())
            rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["rollback_status"], "ROLLED_BACK")
        self.assertIn("ROLLBACK_MISSING_SAMPLE_VIOLATION", rows[0]["reason_codes"])
        self.assertEqual(rows[0]["result_label"], "WATO_DECISION")

    def test_decision_record_contains_measured_signals(self):
        controller = WATOController(make_config(), initial_interval_s=30)
        record = decide(
            controller,
            START_S,
            signals={
                "event_active": True,
                "effective_interval_s": 30.0,
                "effective_interval_status": "VERIFIED",
                "query_latency_p95_ms": 42.0,
                "overhead_cpu_percent": 1.5,
            },
        )
        self.assertEqual(record["current_interval_effective_s"], 30.0)
        self.assertEqual(record["current_interval_verification_status"], "VERIFIED")
        self.assertEqual(record["signals"]["query_latency_p95_ms"], 42.0)
        self.assertFalse(record["quality_proxy_validated"])

    def test_event_guard_can_be_disabled_independently(self):
        """G6: the event guard must be switchable without disabling the quality floor."""
        controller = WATOController(
            make_config(disable_event_guard=True, disable_hysteresis=True),
            initial_interval_s=5,
        )
        record = decide(controller, START_S, signals={"event_active": True})
        self.assertIn("EVENT_GUARD_DISABLED", record["reason_codes"])
        # The quality floor is still active, so the interval is limited by the proxy, not by
        # the event guard: 30 s is excluded because its proxy is below the 0.4 floor.
        self.assertEqual(record["chosen_interval_s"], 15.0)
        self.assertFalse(record["candidates"][-1]["quality_ok"])
        self.assertTrue(record["candidates"][-1]["event_guard_ok"])

    def test_quality_floor_can_be_disabled_independently(self):
        """G6: the quality floor must be switchable without disabling the event guard."""
        controller = WATOController(
            make_config(disable_quality_floor=True, disable_hysteresis=True),
            initial_interval_s=5,
        )
        record = decide(controller, START_S, signals={"event_active": True})
        self.assertIn("QUALITY_FLOOR_DISABLED", record["reason_codes"])
        # The event guard is still active, so 15 s and 30 s remain infeasible.
        self.assertEqual(record["chosen_interval_s"], 10.0)

    def test_missing_ceiling_can_be_disabled_independently(self):
        """G6: the missing-sample ceiling must be switchable on its own."""
        controller = WATOController(
            make_config(disable_missing_ceiling=True, disable_hysteresis=True),
            initial_interval_s=30,
        )
        record = decide(controller, START_S, feature_payload=features(missing_samples=8, missing_sample_rate=0.5))
        self.assertIn("MISSING_CEILING_DISABLED", record["reason_codes"])
        self.assertEqual(record["rollback_status"], "NONE")

    def test_legacy_aggregate_switch_keeps_v3_semantics(self):
        """G6: the legacy aggregate switch must retain the behaviour of the executed V3 evidence."""
        controller = WATOController(
            make_config(disable_quality_constraints=True, disable_hysteresis=True),
            initial_interval_s=30,
        )
        record = decide(
            controller,
            START_S,
            feature_payload=features(missing_samples=8, missing_sample_rate=0.5),
            signals={"query_latency_p95_ms": 2000.0, "overhead_cpu_percent": 50.0},
        )
        self.assertEqual(record["rollback_status"], "NONE")
        self.assertIn("QUALITY_CONSTRAINTS_DISABLED", record["reason_codes"])

    def test_interval_log_ratio_hysteresis_mode_allows_a_large_ratio_change(self):
        """G14: interval_log_ratio compares a log-ratio, so a 15 s -> 30 s change is not blocked."""
        controller = WATOController(
            make_config(hysteresis_margin=0.3, hysteresis_mode="interval_log_ratio"),
            initial_interval_s=15,
        )
        record = decide(controller, START_S)
        self.assertNotIn("HYSTERESIS_BLOCKED", record["reason_codes"])
        self.assertEqual(record["chosen_interval_s"], 30.0)
        self.assertEqual(record["hysteresis_mode"], "interval_log_ratio")

    def test_quality_proxy_hysteresis_blocks_the_same_change(self):
        """G14: the two modes must differ, proving the mode switch is effective."""
        controller = WATOController(
            make_config(hysteresis_margin=0.3, hysteresis_mode="quality_proxy"),
            initial_interval_s=15,
        )
        record = decide(controller, START_S)
        self.assertIn("HYSTERESIS_BLOCKED", record["reason_codes"])
        self.assertEqual(record["chosen_interval_s"], 15.0)

    def test_quality_proxy_hysteresis_remains_the_default(self):
        """G14: the default mode must stay the rule used by the executed V3 evidence."""
        config = make_config()
        self.assertEqual(config.hysteresis_mode, "quality_proxy")
        controller = WATOController(config, initial_interval_s=10)
        record = decide(controller, START_S, signals={"event_active": True})
        self.assertEqual(record["chosen_interval_s"], 10.0)
        self.assertEqual(record["hysteresis_mode"], "quality_proxy")

    def test_invalid_hysteresis_mode_is_rejected(self):
        report = validate_policy({"hysteresis_mode": "nonsense"})
        self.assertFalse(report["valid"])
        with self.assertRaises(ValueError):
            make_config(hysteresis_mode="nonsense")

    def test_decision_record_reports_all_ablation_flags(self):
        controller = WATOController(make_config(), initial_interval_s=30)
        record = decide(controller, START_S)
        for flag in (
            "disable_workload_awareness",
            "disable_quality_constraints",
            "disable_quality_floor",
            "disable_missing_ceiling",
            "disable_event_guard",
            "disable_hysteresis",
            "disable_cooldown",
            "disable_rollback",
        ):
            self.assertIn(flag, record["ablation_flags"])


if __name__ == "__main__":
    unittest.main()
