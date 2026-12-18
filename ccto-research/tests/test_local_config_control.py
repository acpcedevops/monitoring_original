import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiment"))

import local_config_control as control


class LocalConfigControlTests(unittest.TestCase):
    def test_current_interval_uses_local_job_not_remote(self):
        text = """receivers:
  prometheus:
    config:
      scrape_configs:
        - job_name: node_exporter_remote
          scrape_interval: 15s
        - job_name: node_exporter
          scrape_interval: 30s
"""
        self.assertEqual(control.current_interval_from_yaml(text), 30.0)

    def test_append_audit_writes_jsonl(self):
        with tempfile.TemporaryDirectory() as tmp:
            audit_path = Path(tmp) / "audit.jsonl"
            with patch.object(control, "AUDIT_PATH", audit_path):
                control.append_audit({"run_id": "RUN-A", "outcome": "APPLIED"})
                control.append_audit({"run_id": "RUN-B", "outcome": "ROLLED_BACK"})
            rows = [json.loads(line) for line in audit_path.read_text(encoding="utf-8").splitlines()]
            self.assertEqual([row["run_id"] for row in rows], ["RUN-A", "RUN-B"])
            self.assertEqual(rows[1]["outcome"], "ROLLED_BACK")

    def test_verify_requires_health_and_local_and_remote_up(self):
        with patch.object(control, "http_text", return_value="ok"), patch.object(
            control, "vm_query", side_effect=[["1"], ["1"]]
        ), patch.object(control, "vm_export_intervals", return_value={"median_delta_s": 30.0, "delta_count": 3}):
            result = control.verify(30, attempts=1, delay_s=0)
        self.assertEqual(result["status"], "VERIFIED")

    def test_verify_warns_when_cadence_does_not_match(self):
        with patch.object(control, "http_text", return_value="ok"), patch.object(
            control, "vm_query", side_effect=[["1"], ["1"]]
        ), patch.object(control, "vm_export_intervals", return_value={"median_delta_s": 5.0, "delta_count": 3}):
            result = control.verify(30, attempts=1, delay_s=0)
        self.assertEqual(result["status"], "VERIFIED_WITH_CADENCE_WARNING")

    def test_verify_warns_when_too_few_post_change_samples(self):
        with patch.object(control, "http_text", return_value="ok"), patch.object(
            control, "vm_query", side_effect=[["1"], ["1"]]
        ), patch.object(control, "vm_export_intervals", return_value={"median_delta_s": 30.0, "delta_count": 1}):
            result = control.verify(30, attempts=1, delay_s=0)
        self.assertEqual(result["status"], "VERIFIED_WITH_CADENCE_WARNING")

    def test_verify_fails_when_local_target_is_down(self):
        with patch.object(control, "http_text", return_value="ok"), patch.object(
            control, "vm_query", side_effect=[["0"], ["1"]]
        ), patch.object(control, "vm_export_intervals", return_value={"median_delta_s": 30.0, "delta_count": 3}):
            result = control.verify(30, attempts=1, delay_s=0)
        self.assertEqual(result["status"], "NOT VERIFIED")

    def test_export_intervals_rejects_future_window(self):
        with patch.object(control, "http_json_lines", return_value=[]) as exporter:
            result = control.vm_export_intervals('up{instance="node_exporter:9100"}', since_epoch=10 ** 12)
        self.assertEqual(result["error"], "empty_window")
        exporter.assert_not_called()

    def test_rollback_restores_backup_and_writes_audit(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            live = root / "otel-config.yaml"
            live.write_text("scrape_interval: 5s\n", encoding="utf-8")
            backup = root / "backup.yaml"
            backup.write_text("scrape_interval: 30s\n", encoding="utf-8")
            staging = root / "staging"
            staging.mkdir()
            audit_path = root / "audit.jsonl"
            manifest = {
                "experiment_id": "EXP-TEST",
                "run_id": "RUN-TEST",
                "decision_id": "DEC-TEST",
                "backup_path": str(backup),
                "backup_sha256": control.sha256_file(backup),
                "expected_interval_s": 30.0,
            }
            with patch.object(control, "LIVE_CONFIG", live), patch.object(
                control, "AUDIT_PATH", audit_path
            ), patch.object(
                control, "restart_collector", return_value={"status": "VERIFIED"}
            ), patch.object(control, "verify", return_value={"status": "VERIFIED"}):
                control.command_rollback_from_manifest(manifest, staging, "TEST_ROLLBACK")

            self.assertEqual(live.read_text(encoding="utf-8"), "scrape_interval: 30s\n")
            written = json.loads((staging / "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(written["outcome"], "ROLLED_BACK")
            self.assertTrue(written["rollback"]["sha256_match"])
            audit = [json.loads(line) for line in audit_path.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(audit[-1]["outcome"], "ROLLED_BACK")
            self.assertEqual(audit[-1]["reason_code"], "TEST_ROLLBACK")


if __name__ == "__main__":
    unittest.main()
