import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiment"))

from ccto import CCTOConfig, CCTOController, features_from_samples
from utils import utc_iso


START_MS = 1764300000000


def synthetic_rows(spiky=False):
    rows = []
    for index in range(13):
        timestamp = START_MS + index * 5000
        iso = utc_iso(timestamp / 1000.0)
        rows.append(
            {
                "metric_name": "up",
                "series_id": "up-series",
                "timestamp_unix_ms": str(timestamp),
                "timestamp_utc": iso,
                "sample_value": "1",
                "scrape_interval_s": "5",
            }
        )
        value = 95.0 if spiky and index % 2 == 0 else 50.0
        rows.append(
            {
                "metric_name": "cpu_utilization",
                "series_id": "cpu-series",
                "timestamp_unix_ms": str(timestamp),
                "timestamp_utc": iso,
                "sample_value": str(value),
                "scrape_interval_s": "5",
            }
        )
    return rows


def make_config(**overrides):
    policy = {
        "config_version": "ccto-test-v1",
        "enabled": True,
        "min_interval_s": 5,
        "max_interval_s": 30,
        "interval_step_s": 5,
        "cost_budget_samples_per_hour": 720,
        "quality_min_event_recall": None,
        "quality_min_mae": None,
        "quality_min_proxy": 0.6,
        "hysteresis_margin": 0.1,
        "dwell_s": 0,
        "rollback_window_s": 600,
        "rollback_proxy_drop": 0.1,
        "volatility_window_s": 60,
        "volatility_scale": 20,
        "volatility_weight": 0.4,
        "spike_weight": 0.4,
        "missing_weight": 0.2,
        "quality_tau_s": 45,
        "quality_risk_sensitivity": 2,
        "disable_hysteresis": False,
        "disable_dwell": False,
        "disable_rollback": False,
    }
    policy.update(overrides)
    return CCTOConfig(policy)


def observe_and_decide(controller, rows, timestamp):
    features = features_from_samples(rows, 60)
    controller.observe(timestamp, features)
    controller.decide()
    return controller.decision_log()[-1]


class CCTOTests(unittest.TestCase):
    def test_budget_selection(self):
        controller = CCTOController(make_config(cost_budget_samples_per_hour=360, quality_min_proxy=0.0))
        record = observe_and_decide(controller, synthetic_rows(), START_MS / 1000.0)
        self.assertEqual(record["chosen_interval_s"], 30.0)
        self.assertLessEqual(record["chosen_cost_samples_per_hour"], 360.0)
        self.assertIn("BUDGET_CONSTRAINT_ACTIVE", record["reason_codes"])

    def test_hysteresis_prevents_small_switch(self):
        controller = CCTOController(
            make_config(quality_min_proxy=0.75, hysteresis_margin=0.1, disable_rollback=True),
            initial_interval_s=15,
        )
        record = observe_and_decide(controller, synthetic_rows(), START_MS / 1000.0)
        self.assertEqual(record["chosen_interval_s"], 15.0)
        self.assertIn("HYSTERESIS_BLOCKED", record["reason_codes"])

    def test_dwell_blocks_early_switch(self):
        controller = CCTOController(
            make_config(hysteresis_margin=0.0, dwell_s=300, disable_rollback=True)
        )
        first = observe_and_decide(controller, synthetic_rows(), START_MS / 1000.0)
        self.assertEqual(first["chosen_interval_s"], 20.0)
        second = observe_and_decide(controller, synthetic_rows(spiky=True), START_MS / 1000.0 + 10)
        self.assertEqual(second["chosen_interval_s"], 20.0)
        self.assertIn("DWELL_BLOCKED", second["reason_codes"])

    def test_rollback_triggers_on_degraded_feature(self):
        controller = CCTOController(make_config(hysteresis_margin=0.0, dwell_s=0))
        first = observe_and_decide(controller, synthetic_rows(), START_MS / 1000.0)
        self.assertEqual(first["chosen_interval_s"], 20.0)
        second = observe_and_decide(controller, synthetic_rows(spiky=True), START_MS / 1000.0 + 10)
        self.assertEqual(second["rollback_status"], "ROLLED_BACK")
        self.assertLess(second["chosen_interval_s"], first["chosen_interval_s"])
        self.assertTrue(any(code.startswith("ROLLBACK_") for code in second["reason_codes"]))


if __name__ == "__main__":
    unittest.main()
