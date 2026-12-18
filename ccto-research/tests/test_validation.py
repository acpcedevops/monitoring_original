import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiment"))

from validation import validate_config


class ValidationTests(unittest.TestCase):
    def test_valid_minimal_config(self):
        config = {
            "experiment_id": "EXP-TEST",
            "baseline_id": "B1",
            "target": "node_exporter:9100",
            "vm": {"base_url": "http://localhost:8428"},
            "configured_interval_s": 15,
            "workload": {"type": "idle", "duration_s": 1, "execution": "local"},
            "raw_metrics": ["up{instance=\"node_exporter:9100\"}"],
        }
        result = validate_config(config)
        self.assertTrue(result["valid"])
        self.assertEqual(result["errors"], [])

    def test_invalid_config(self):
        config = {
            "experiment_id": "EXP-TEST",
            "baseline_id": "B1",
            "target": "node_exporter:9100",
            "vm": {},
            "configured_interval_s": 0,
            "workload": {"type": "unknown", "duration_s": 0, "execution": "bad"},
            "raw_metrics": [],
        }
        result = validate_config(config)
        self.assertFalse(result["valid"])
        expected_errors = [
            "missing field: vm.base_url",
            "configured_interval_s must be positive",
            "workload.duration_s must be positive",
            "workload.execution must be local or external_command",
            "raw_metrics must be a non-empty list",
        ]
        for error in expected_errors:
            self.assertIn(error, result["errors"])
        self.assertTrue(any("workload.type must be one of" in error for error in result["errors"]))


if __name__ == "__main__":
    unittest.main()
