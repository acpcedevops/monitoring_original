import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "experiment"))

import workload
import wato_batch
import wato_live_run
from wato_batch import build_tasks, event_plan_file

RAMP_MATRIX = ROOT / "datasets" / "wato_ramp_v4_matrix.json"
RAMP_PLANS = {
    "low": ROOT / "datasets" / "v4_event_plans" / "v4_events_low_ramp.json",
    "medium": ROOT / "datasets" / "v4_event_plans" / "v4_events_medium_ramp.json",
    "high": ROOT / "datasets" / "v4_event_plans" / "v4_events_high_ramp.json",
}


def live_run_args(workload_type, v4_plan=""):
    return SimpleNamespace(
        workload_type=workload_type,
        v4_plan=v4_plan,
        experiment_id="EXP-TEST",
        run_id="RUN-TEST",
        target="node_exporter:9100",
        duration=200,
        intensity=0.5,
        threads=4,
        seed=1,
    )


class V4RampArgparseTests(unittest.TestCase):
    def test_live_runner_accepts_v4_ramp(self):
        argv = [
            "wato_live_run.py",
            "--experiment-id", "EXP-TEST",
            "--run-id", "RUN-TEST",
            "--mode", "adaptive",
            "--interval-s", "5",
            "--workload-type", "v4_ramp",
            "--v4-plan", str(RAMP_PLANS["medium"]),
            "--policy", str(ROOT / "configurations" / "wato_policy_v4_a5_complete.json"),
        ]
        with mock.patch.object(sys, "argv", argv), mock.patch.object(wato_live_run, "run", return_value=0) as run_mock:
            self.assertEqual(wato_live_run.main(), 0)
        self.assertEqual(run_mock.call_count, 1)
        self.assertEqual(run_mock.call_args[0][0].workload_type, "v4_ramp")
        self.assertEqual(run_mock.call_args[0][0].v4_plan, str(RAMP_PLANS["medium"]))

    def test_live_runner_still_accepts_v4_windowed(self):
        argv = [
            "wato_live_run.py",
            "--experiment-id", "EXP-TEST",
            "--run-id", "RUN-TEST",
            "--mode", "adaptive",
            "--interval-s", "5",
            "--workload-type", "v4_windowed",
        ]
        with mock.patch.object(sys, "argv", argv), mock.patch.object(wato_live_run, "run", return_value=0) as run_mock:
            self.assertEqual(wato_live_run.main(), 0)
        self.assertEqual(run_mock.call_args[0][0].workload_type, "v4_windowed")

    def test_workload_generator_accepts_v4_ramp(self):
        with tempfile.TemporaryDirectory() as tmp:
            argv = [
                "workload.py",
                "--type", "v4_ramp",
                "--experiment-id", "EXP-TEST",
                "--run-id", "RUN-TEST",
                "--events-file", str(Path(tmp) / "events.csv"),
                "--v4-plan", str(RAMP_PLANS["medium"]),
                "--duration", "200",
                "--intensity", "0.55",
                "--threads", "8",
            ]
            with mock.patch.object(sys, "argv", argv), \
                    mock.patch.object(workload, "run_v4_ramp", return_value={"mode": "v4_ramp"}) as ramp_mock:
                workload.main()
        self.assertEqual(ramp_mock.call_count, 1)
        plan = ramp_mock.call_args[0][1]
        self.assertEqual(plan["workload_level"], "medium")


class V4RampWorkloadCommandTests(unittest.TestCase):
    def test_ramp_command_wires_type_plan_and_signal_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            signal_file = run_dir / "signal.prom"
            command = wato_live_run.workload_command(
                live_run_args("v4_ramp", str(RAMP_PLANS["high"])), run_dir, signal_file
            )
        self.assertIn("--type", command)
        self.assertEqual(command[command.index("--type") + 1], "v4_ramp")
        self.assertIn("--v4-plan", command)
        self.assertEqual(command[command.index("--v4-plan") + 1], str(RAMP_PLANS["high"]))
        self.assertIn("--signal-file", command)
        self.assertEqual(command[command.index("--signal-file") + 1], str(signal_file))
        self.assertIn("--signal-name", command)

    def test_windowed_command_wiring_is_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            signal_file = run_dir / "signal.prom"
            command = wato_live_run.workload_command(
                live_run_args("v4_windowed", str(ROOT / "datasets" / "v4_event_plans" / "v4_events_high.json")),
                run_dir,
                signal_file,
            )
        self.assertEqual(command[command.index("--type") + 1], "v4_windowed")
        self.assertEqual(command[command.index("--v4-plan") + 1], str(ROOT / "datasets" / "v4_event_plans" / "v4_events_high.json"))
        self.assertIn("--signal-file", command)

    def test_ramp_requires_a_plan(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(SystemExit):
                wato_live_run.workload_command(live_run_args("v4_ramp", ""), Path(tmp), Path(tmp) / "signal.prom")

    def test_ramp_rejects_a_missing_plan_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = str(Path(tmp) / "not-there.json")
            with self.assertRaises(SystemExit):
                wato_live_run.workload_command(live_run_args("v4_ramp", missing), Path(tmp), Path(tmp) / "signal.prom")


class V4RampPlanTests(unittest.TestCase):
    def test_ramp_plans_load_and_validate(self):
        for level, path in RAMP_PLANS.items():
            plan = workload.load_event_plan(str(path))
            validation = workload.validate_event_plan(plan, 200)
            self.assertTrue(validation["valid"], f"{level}: {validation['errors']}")
            self.assertGreaterEqual(len(plan.get("ramp_load_sequence", [])), 2)
            labels = [str(w.get("label", "")).lower() for w in plan.get("windows", [])]
            self.assertGreaterEqual(labels.count("guard"), 2)
            self.assertGreaterEqual(labels.count("negative"), 2)
            self.assertGreaterEqual(labels.count("positive"), 1)

    def test_ramp_matrix_expands_to_ninety_tasks(self):
        matrix = json.loads(RAMP_MATRIX.read_text())
        tasks = build_tasks(matrix, "full", matrix.get("seed", 20261210))
        self.assertEqual(len(tasks), 90)
        self.assertEqual(len({task["run_id"] for task in tasks}), 90)
        self.assertTrue(all(task["generator_type"] == "v4_ramp" for task in tasks))
        self.assertEqual(len({task["config_id"] for task in tasks}), 3)
        self.assertEqual(len({task["workload_type"] for task in tasks}), 3)
        for task in tasks:
            plan = event_plan_file(task)
            self.assertIsNotNone(plan, task["run_id"])
            self.assertTrue(Path(plan).is_file(), task["run_id"])

    def test_ramp_matrix_has_no_missing_event_plans(self):
        matrix = json.loads(RAMP_MATRIX.read_text())
        tasks = build_tasks(matrix, "full", matrix.get("seed", 20261210))
        self.assertEqual(wato_batch.missing_event_plan_errors(tasks), [])


if __name__ == "__main__":
    unittest.main()
