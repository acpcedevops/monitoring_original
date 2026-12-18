import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "experiment"))

import wato_fault_injection as fault  # noqa: E402

LIVE_CONFIG = """receivers:
  prometheus:
    config:
      scrape_configs:
        - job_name: node_exporter
          scrape_interval: 10s
          static_configs:
            - targets: ["node_exporter:9100"]
        - job_name: node_exporter_remote
          scrape_interval: 15s
          static_configs:
            - targets: ["REMOTE_TARGET_HOST:9100"]

processors:
  batch:
    send_batch_size: 8192

exporters:
  prometheusremotewrite:
    endpoint: "http://victoriametrics:8428/api/v1/write"

service:
  pipelines:
    metrics:
      receivers: [prometheus]
      processors: [batch]
      exporters: [prometheusremotewrite]
"""


class BrokenCandidateTests(unittest.TestCase):
    """Stage 4: the injected fault must be visible in the collector configuration."""

    def test_invalid_yaml_candidate_is_not_parseable_as_original(self):
        candidate, description = fault.build_broken_candidate(LIVE_CONFIG, "invalid_yaml", 10.0)
        self.assertNotEqual(candidate, LIVE_CONFIG)
        self.assertIn("unterminated", description)
        self.assertIn("exporters: [ {", candidate)

    def test_invalid_interval_candidate_uses_negative_scrape_interval(self):
        candidate, _ = fault.build_broken_candidate(LIVE_CONFIG, "invalid_interval", 10.0)
        self.assertIn("scrape_interval: -5s", candidate)
        self.assertNotIn("scrape_interval: 30s", candidate.split("node_exporter_remote")[0])

    def test_unreachable_endpoint_candidate_only_changes_the_local_exporter(self):
        candidate, _ = fault.build_broken_candidate(LIVE_CONFIG, "unreachable_endpoint", 10.0)
        self.assertIn("203.0.113.7:9100", candidate)
        self.assertIn("REMOTE_TARGET_HOST:9100", candidate)

    def test_unsupported_fault_type_is_rejected(self):
        with self.assertRaises(ValueError):
            fault.build_broken_candidate(LIVE_CONFIG, "nonsense", 10.0)


class FaultVisibilityTests(unittest.TestCase):
    """Stage 4: the fault must be observable, otherwise the scenario proves nothing."""

    def test_unhealthy_collector_counts_as_visible_fault(self):
        self.assertTrue(fault.fault_is_visible({"vm_health": "NOT VERIFIED", "local_up": ["1"]}))

    def test_missing_local_target_counts_as_visible_fault(self):
        self.assertTrue(fault.fault_is_visible({"vm_health": "VERIFIED", "local_up": []}))

    def test_healthy_collector_is_not_a_visible_fault(self):
        self.assertFalse(fault.fault_is_visible({"vm_health": "VERIFIED", "local_up": ["1"]}))


class RollbackScenarioTests(unittest.TestCase):
    """Stage 4: a rolled-back scenario is INCLUDED; a manual rescue is not."""

    def _args(self, tmp, **overrides):
        args = fault.argparse.Namespace(
            experiment_id="EXP-WATO-FAULT-V4",
            run_id="RUN-WATO-FAULT-TEST",
            fault_id="TEST",
            fault_type="invalid_interval",
            duration_s=60.0,
            expected_interval_s=30.0,
            approval_id="APPROVED-WATO-V4-FAULT",
            operator="sarin",
            seed=20261210,
            evidence_root=str(tmp),
            force=True,
        )
        for key, value in overrides.items():
            setattr(args, key, value)
        return args

    def test_successful_rollback_is_included(self):
        with tempfile.TemporaryDirectory() as tmp:
            live = Path(tmp) / "otel-config.yaml"
            live.write_text(LIVE_CONFIG, encoding="utf-8")
            state = {"broken": False}

            def fake_apply(namespace):
                candidate = Path(namespace.candidate)
                live.write_text(candidate.read_text(encoding="utf-8"), encoding="utf-8")
                state["broken"] = True
                verification = fault.control.verify(namespace.interval_s, attempts=1, delay_s=0)
                staging = (Path(tmp) / namespace.experiment_id / namespace.run_id / "staging"
                         / namespace.experiment_id / (namespace.run_id + "-" + namespace.decision_id))
                (staging / "backup").mkdir(parents=True, exist_ok=True)
                (staging / "backup" / "otel-config.yaml").write_text(LIVE_CONFIG, encoding="utf-8")
                (staging / "manifest.json").write_text(json.dumps({
                    "outcome": "ROLLED_BACK",
                    "verification": {"status": verification.get("status", "NOT VERIFIED")},
                    "rollback": {"sha256_match": True, "reason": "TEST"},
                }), encoding="utf-8")
                live.write_text(LIVE_CONFIG, encoding="utf-8")
                state["broken"] = False
                raise SystemExit(1)

            def fake_verify(expected_interval_s, attempts=8, delay_s=15, since_epoch=None, min_cadence_samples=2):
                return {
                    "status": "NOT VERIFIED",
                    "details": [{"vm_health": "NOT VERIFIED", "local_up": [], "remote_up": ["1"],
                                 "cadence_ok": False, "up_ok": False}],
                }

            with patch.object(fault.control, "LIVE_CONFIG", live), \
                 patch.object(fault.control, "command_apply", side_effect=fake_apply), \
                 patch.object(fault.control, "verify", side_effect=fake_verify), \
                 patch.object(fault.control, "http_text", return_value="ok"), \
                 patch.object(fault.control, "vm_query", return_value=["1"]), \
                 patch.object(fault.control, "restart_collector", return_value={"status": "VERIFIED"}):
                result = fault.run_scenario(self._args(tmp))

            self.assertEqual(result["rollback_status"], "ROLLED_BACK")
            self.assertEqual(result["inclusion_status"], "INCLUDED")
            self.assertTrue(result["assertions"]["fault_was_visible"])
            audit = json.loads((Path(tmp) / "EXP-WATO-FAULT-V4" / "RUN-WATO-FAULT-TEST" / "fault_audit.json").read_text(encoding="utf-8"))
            self.assertEqual(audit["rollback_status"], "ROLLED_BACK")
            self.assertTrue(audit["assertions"]["live_config_restored"])
            checksums = json.loads((Path(tmp) / "EXP-WATO-FAULT-V4" / "RUN-WATO-FAULT-TEST" / "checksums.json").read_text(encoding="utf-8"))
            self.assertIn("fault_audit.json", checksums)

    def test_failed_automatic_rollback_is_excluded_but_system_is_restored(self):
        with tempfile.TemporaryDirectory() as tmp:
            live = Path(tmp) / "otel-config.yaml"
            live.write_text(LIVE_CONFIG, encoding="utf-8")

            def fake_apply(namespace):
                live.write_text(Path(namespace.candidate).read_text(encoding="utf-8"), encoding="utf-8")
                staging = (Path(tmp) / namespace.experiment_id / namespace.run_id / "staging"
                         / namespace.experiment_id / (namespace.run_id + "-" + namespace.decision_id))
                (staging / "backup").mkdir(parents=True, exist_ok=True)
                (staging / "backup" / "otel-config.yaml").write_text(LIVE_CONFIG, encoding="utf-8")
                (staging / "manifest.json").write_text(json.dumps({
                    "outcome": "ROLLED_BACK",
                    "verification": {"status": "NOT VERIFIED"},
                    "rollback": {"sha256_match": False},
                }), encoding="utf-8")
                raise SystemExit(1)

            with patch.object(fault.control, "LIVE_CONFIG", live), \
                 patch.object(fault.control, "command_apply", side_effect=fake_apply), \
                 patch.object(fault.control, "verify", return_value={"status": "NOT VERIFIED", "details": []}), \
                 patch.object(fault.control, "http_text", return_value="ok"), \
                 patch.object(fault.control, "vm_query", return_value=["1"]), \
                 patch.object(fault.control, "restart_collector", return_value={"status": "VERIFIED"}):
                result = fault.run_scenario(self._args(tmp))

            self.assertEqual(result["rollback_status"], "ROLLED_BACK_MANUAL")
            self.assertEqual(result["inclusion_status"], "EXCLUDED")
            self.assertTrue(result["assertions"]["live_config_restored"])
            self.assertEqual(live.read_text(encoding="utf-8"), LIVE_CONFIG)


class BatchGuardTests(unittest.TestCase):
    """The live-batch guard must detect a real batch and must never match itself."""

    def test_guard_reports_no_batch_when_none_is_running(self):
        result = subprocess.run(
            ["pgrep", "-f", "wato_batch[.]py --matrix"], capture_output=True, text=True
        )
        self.assertEqual(result.stdout.strip(), "")

    def test_guard_detects_a_running_batch_process(self):
        sleeper = subprocess.Popen(
            ["sleep", "30"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        try:
            argv = ["wato_fault_injection.py", "--duration-s", "1", "--expected-interval-s", "30"]
            with patch.object(fault.subprocess, "run") as run_mock:
                run_mock.return_value = subprocess.CompletedProcess(
                    args=[], returncode=0, stdout="12345\n", stderr=""
                )
                with patch.object(sys, "argv", argv):
                    with self.assertRaises(SystemExit) as raised:
                        fault.main()
            self.assertIn("refusing to inject faults", str(raised.exception))
            self.assertIn("12345", str(raised.exception))
        finally:
            sleeper.terminate()
            sleeper.wait(timeout=10)


if __name__ == "__main__":
    unittest.main()


class ChainManifestLayoutTests(unittest.TestCase):
    """The harness must read the apply manifest from the chain's real staging layout."""

    def test_chain_staging_layout_is_the_one_the_harness_reads(self):
        import local_config_control as control
        namespace = fault._apply_namespace(
            fault.argparse.Namespace(
                experiment_id="EXP-WATO-FAULT-V4",
                run_id="RUN-WATO-FAULT-TEST",
                fault_type="invalid_interval",
                expected_interval_s=30.0,
                approval_id="APPROVED-WATO-V4-FAULT",
                operator="sarin",
            ),
            Path("/tmp/candidate.yaml"),
        )
        chain_path = (
            Path("/staging") / namespace.experiment_id
            / (namespace.run_id + "-" + namespace.decision_id) / "manifest.json"
        )
        decision_id = "FAULT-" + namespace.run_id
        harness_path = (
            Path("/staging") / namespace.experiment_id
            / (namespace.run_id + "-" + decision_id) / "manifest.json"
        )
        self.assertEqual(chain_path, harness_path)
        self.assertTrue(hasattr(control, "command_apply"))


class ContainerStateTests(unittest.TestCase):
    """A successful docker restart is not proof that the collector came up."""

    def test_restart_reports_not_verified_when_the_container_is_not_running(self):
        import local_config_control as control

        def fake_run(cmd, **kwargs):
            if "ps" in cmd:
                return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
            return subprocess.CompletedProcess(cmd, 0, stdout="otel-collector", stderr="")

        with patch.object(control.subprocess, "run", side_effect=fake_run), \
             patch.object(control.time, "sleep", lambda _s: None):
            result = control.restart_collector()
        self.assertEqual(result["status"], "NOT VERIFIED")
        self.assertIn("container_status", result)

    def test_restart_reports_verified_when_the_container_is_running(self):
        import local_config_control as control

        def fake_run(cmd, **kwargs):
            if "ps" in cmd:
                return subprocess.CompletedProcess(cmd, 0, stdout="otel-collector Up 2 minutes\n", stderr="")
            return subprocess.CompletedProcess(cmd, 0, stdout="otel-collector", stderr="")

        with patch.object(control.subprocess, "run", side_effect=fake_run):
            result = control.restart_collector()
        self.assertEqual(result["status"], "VERIFIED")
        self.assertIn("Up", result["container_status"])

    def test_fault_is_visible_when_the_collector_container_is_down(self):
        self.assertTrue(fault.fault_is_visible({
            "collector_running": False, "vm_health": "VERIFIED", "local_up": ["1"],
        }))

    def test_fault_is_not_visible_when_the_collector_serves_the_local_target(self):
        self.assertFalse(fault.fault_is_visible({
            "collector_running": True, "vm_health": "VERIFIED", "local_up": ["1"],
        }))


class ApplyDecisionTests(unittest.TestCase):
    """The apply chain must reject a configuration that left the collector dead."""

    def test_command_apply_rolls_back_when_the_container_is_not_running_after_verify(self):
        import local_config_control as control

        with tempfile.TemporaryDirectory() as tmp:
            live = Path(tmp) / "otel-config.yaml"
            live.write_text(LIVE_CONFIG, encoding="utf-8")
            staging = Path(tmp) / "staging"
            candidate = Path(tmp) / "candidate.yaml"
            candidate.write_text(LIVE_CONFIG, encoding="utf-8")
            namespace = fault._apply_namespace(
                fault.argparse.Namespace(
                    experiment_id="EXP-WATO-FAULT-V4",
                    run_id="RUN-WATO-FAULT-DECISION",
                    fault_type="invalid_interval",
                    expected_interval_s=30.0,
                    approval_id="APPROVED-WATO-V4-FAULT",
                    operator="sarin",
                ),
                candidate,
            )
            with patch.object(control, "LIVE_CONFIG", live), \
                 patch.object(control, "STAGING_ROOT", staging), \
                 patch.object(control, "AUDIT_PATH", Path(tmp) / "audit.jsonl"), \
                 patch.object(control, "restart_collector", return_value={"status": "VERIFIED", "returncode": 0}), \
                 patch.object(control, "verify", return_value={"status": "VERIFIED_WITH_CADENCE_WARNING", "details": []}), \
                 patch.object(control, "container_running_status", return_value=("container not running", False)):
                with self.assertRaises(SystemExit):
                    control.command_apply(namespace)
            manifest = json.loads(
                (staging / namespace.experiment_id / (namespace.run_id + "-" + namespace.decision_id) / "manifest.json")
                .read_text(encoding="utf-8")
            )
        self.assertEqual(manifest["outcome"], "ROLLED_BACK")
        self.assertEqual(manifest["rollback"]["reason"], "COLLECTOR_CONTAINER_NOT_RUNNING")
        self.assertTrue(manifest["rollback"]["sha256_match"])


class VerificationStrictnessTests(unittest.TestCase):
    """An apply that produced no new scrape samples must not be accepted as a warning."""

    def _verify_with_cadence(self, delta_count, median="10.0"):
        import local_config_control as control

        def fake_vm_query(query):
            return ["1"]

        def fake_export(metric, since_epoch=None):
            return {"delta_count": delta_count, "median_delta_s": median, "unique_deltas_s": [], "timestamp_count": delta_count}

        with patch.object(control, "vm_query", side_effect=fake_vm_query), \
             patch.object(control, "vm_export_intervals", side_effect=fake_export), \
             patch.object(control, "http_text", return_value="OK"), \
             patch.object(control.time, "sleep", lambda _s: None):
            return control.verify(10.0, attempts=2, delay_s=0)

    def test_no_new_samples_is_not_verified(self):
        result = self._verify_with_cadence(0)
        self.assertEqual(result["status"], "NOT VERIFIED")

    def test_samples_without_a_confirmed_cadence_remain_a_warning(self):
        result = self._verify_with_cadence(1, median="10.0")
        self.assertEqual(result["status"], "VERIFIED_WITH_CADENCE_WARNING")


class SilentFaultVisibilityTests(unittest.TestCase):
    """A collector that stays alive but stops scraping the local target is still a visible fault."""

    def test_no_new_samples_makes_the_silent_fault_visible(self):
        self.assertTrue(fault.fault_is_visible({
            "collector_running": True, "vm_health": "VERIFIED", "local_up": ["1"],
            "local_cadence_delta_count": 0,
        }))

    def test_samples_in_the_window_keep_the_fault_invisible(self):
        self.assertFalse(fault.fault_is_visible({
            "collector_running": True, "vm_health": "VERIFIED", "local_up": ["1"],
            "local_cadence_delta_count": 3,
        }))

    def test_unknown_sample_count_does_not_invent_a_fault(self):
        self.assertFalse(fault.fault_is_visible({
            "collector_running": True, "vm_health": "VERIFIED", "local_up": ["1"],
        }))
