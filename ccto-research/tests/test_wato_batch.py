import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiment"))

import wato_batch
from wato_batch import (
    build_tasks,
    dedupe_results,
    event_plan_file,
    manifest_matches,
    missing_event_plan_errors,
    order_blocks_contemporaneously,
    pending_tasks,
)


def task(run_id, order=1):
    return {"run_id": run_id, "run_order": order}


class WATOBatchResumeTests(unittest.TestCase):
    def test_pending_tasks_skips_completed_and_skipped_only(self):
        tasks = [task("RUN-A", 1), task("RUN-B", 2), task("RUN-C", 3)]
        results = [
            {"run_id": "RUN-A", "status": "COMPLETED"},
            {"run_id": "RUN-C", "status": "SKIPPED"},
        ]
        self.assertEqual([item["run_id"] for item in pending_tasks(tasks, results)], ["RUN-B"])

    def test_pending_tasks_retries_failed_runs(self):
        tasks = [task("RUN-A"), task("RUN-B")]
        results = [
            {"run_id": "RUN-A", "status": "FAILED"},
            {"run_id": "RUN-B", "status": "COMPLETED"},
        ]
        self.assertEqual([item["run_id"] for item in pending_tasks(tasks, results)], ["RUN-A"])

    def test_dedupe_results_keeps_latest_result(self):
        results = [
            {"run_id": "RUN-A", "status": "FAILED"},
            {"run_id": "RUN-B", "status": "COMPLETED"},
            {"run_id": "RUN-A", "status": "COMPLETED"},
        ]
        deduped = dedupe_results(results)
        self.assertEqual([item["run_id"] for item in deduped], ["RUN-A", "RUN-B"])
        self.assertEqual(deduped[0]["status"], "COMPLETED")

    def test_manifest_matches_requires_same_task_order(self):
        matrix = {"experiment_id": "EXP-TEST"}
        tasks = [task("RUN-A", 1), task("RUN-B", 2)]
        manifest = {
            "experiment_id": "EXP-TEST",
            "mode": "full",
            "tasks": [task("RUN-A", 1), task("RUN-B", 2)],
        }
        self.assertTrue(manifest_matches(manifest, matrix, "full", tasks))
        manifest["tasks"] = [task("RUN-B", 1), task("RUN-A", 2)]
        self.assertFalse(manifest_matches(manifest, matrix, "full", tasks))

    def test_build_tasks_preserves_workload_tier_settings(self):
        matrix = {
            "configs": [{"config_id": "A5", "mode": "adaptive", "interval_s": 5, "policy_path": "../configurations/wato_policy_a5_complete.json"}],
            "workloads": [
                {"workload_type": "low", "label": "Low", "intensity": 0.15, "threads": 1},
                {"workload_type": "high", "label": "High", "intensity": 0.95, "threads": 16},
            ],
            "repeats": 2,
        }
        tasks = build_tasks(matrix, "full", 7)
        self.assertEqual(len(tasks), 4)
        low = [task for task in tasks if task["workload_type"] == "low"]
        high = [task for task in tasks if task["workload_type"] == "high"]
        self.assertTrue(all(task["intensity"] == 0.15 and task["threads"] == 1 for task in low))
        self.assertTrue(all(task["intensity"] == 0.95 and task["threads"] == 16 for task in high))
        self.assertEqual(len({task["repeat_index"] for task in low}), 2)

    def test_manifest_matches_rejects_different_mode(self):
        matrix = {"experiment_id": "EXP-TEST"}
        tasks = [task("RUN-A")]
        manifest = {"experiment_id": "EXP-TEST", "mode": "pilot", "tasks": tasks}
        self.assertFalse(manifest_matches(manifest, matrix, "full", tasks))


class WATOBlockOrderingTests(unittest.TestCase):
    """G2: compared arms must run back-to-back inside a randomized block."""

    def _matrix(self):
        return {
            "configs": [
                {"config_id": "FIXED-5S", "baseline_id": "WATO-FIXED-5S", "mode": "fixed", "interval_s": 5},
                {"config_id": "FIXED-30S", "baseline_id": "WATO-FIXED-30S", "mode": "fixed", "interval_s": 30},
                {"config_id": "ADAPTIVE", "baseline_id": "WATO-ADAPTIVE", "mode": "adaptive", "interval_s": 5, "policy_path": "../configurations/wato_policy_a5_complete.json"},
            ],
            "workloads": [
                {"workload_type": "low", "label": "Low", "intensity": 0.15, "threads": 1},
                {"workload_type": "high", "label": "High", "intensity": 0.95, "threads": 16},
            ],
            "repeats": 2,
        }

    def test_each_block_contains_all_arms_of_one_workload_repeat(self):
        tasks = build_tasks(self._matrix(), "full", 11)
        blocks = {}
        for task in tasks:
            blocks.setdefault((task["workload_type"], task["repeat_index"]), []).append(task)
        self.assertEqual(len(blocks), 4)
        for key, block in blocks.items():
            self.assertEqual(len(block), 3, key)
            self.assertEqual(len({task["config_id"] for task in block}), 3, key)

    def test_arms_of_a_block_are_adjacent_in_the_run_order(self):
        tasks = build_tasks(self._matrix(), "full", 11)
        by_block = {}
        for task in tasks:
            by_block.setdefault(task["block_index"], []).append(task["run_order"])
        for orders in by_block.values():
            self.assertEqual(orders, list(range(min(orders), min(orders) + len(orders))), orders)

    def test_block_order_is_deterministic_for_a_fixed_seed(self):
        first = [task["run_id"] for task in build_tasks(self._matrix(), "full", 5)]
        second = [task["run_id"] for task in build_tasks(self._matrix(), "full", 5)]
        self.assertEqual(first, second)

    def test_block_order_changes_with_a_different_seed(self):
        first = [task["run_id"] for task in build_tasks(self._matrix(), "full", 5)]
        second = [task["run_id"] for task in build_tasks(self._matrix(), "full", 6)]
        self.assertNotEqual(first, second)

    def test_legacy_global_shuffle_remains_available(self):
        matrix = self._matrix()
        matrix["ordering"] = "global_shuffle"
        tasks = build_tasks(matrix, "full", 3)
        self.assertNotIn("block_index", tasks[0])
        self.assertEqual(len(tasks), 12)

    def test_ordering_helper_preserves_every_task(self):
        tasks = build_tasks(self._matrix(), "full", 13)
        ordered = order_blocks_contemporaneously(list(tasks), 13)
        self.assertEqual(sorted(t["run_id"] for t in ordered), sorted(t["run_id"] for t in tasks))


class WATOEventPlanResolutionTests(unittest.TestCase):
    """Option A.1: --v4-plan must resolve to an existing file, never to a CWD-relative guess."""

    MATRIX = {
        "experiment_id": "EXP-TEST",
        "duration_s": 200,
        "configs": [
            {
                "config_id": "ADAPTIVE",
                "baseline_id": "WATO-ADAPTIVE",
                "mode": "adaptive",
                "interval_s": 5,
                "policy_path": "../configurations/wato_policy_a5_complete.json",
            }
        ],
        "workloads": [
            {
                "workload_type": "low",
                "generator_type": "v4_windowed",
                "label": "Low",
                "intensity": 0.3,
                "threads": 4,
                "event_plan_path": "../datasets/v4_event_plans/v4_events_low.json",
            }
        ],
        "repeats": 1,
    }
    PLAN = Path(__file__).resolve().parents[1] / "datasets" / "v4_event_plans" / "v4_events_low.json"

    def _tasks(self):
        return build_tasks(self.MATRIX, "full", 1)

    def test_plan_resolves_relative_to_datasets_root_and_exists(self):
        plan = event_plan_file(self._tasks()[0])
        self.assertIsNotNone(plan)
        self.assertTrue(plan.is_file(), plan)
        self.assertEqual(plan, self.PLAN.resolve())

    def test_command_passes_resolved_absolute_plan_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            args = SimpleNamespace(
                evidence_root=tmp, force=False, approval_id="TEST", operator="test", seed=1, run_timeout=60
            )
            with mock.patch.object(wato_batch.subprocess, "run") as run:
                run.return_value = SimpleNamespace(returncode=0, stdout="", stderr="")
                wato_batch.run_task(self._tasks()[0], self.MATRIX, args)
            command = run.call_args[0][0]
            kwargs = run.call_args[1]
        plan_argument = Path(command[command.index("--v4-plan") + 1])
        self.assertEqual(plan_argument, self.PLAN.resolve())
        self.assertTrue(plan_argument.is_file())
        self.assertEqual(command[command.index("--policy") + 1], str(
            (wato_batch.ROOT / "datasets" / "../configurations/wato_policy_a5_complete.json").resolve()
        ))
        self.assertEqual(kwargs.get("cwd"), str(wato_batch.ROOT))

    def test_missing_plan_is_reported_before_any_run(self):
        task = self._tasks()[0]
        task = dict(task, event_plan_path="../datasets/v4_event_plans/does_not_exist.json")
        errors = missing_event_plan_errors([task])
        self.assertEqual(len(errors), 1)
        self.assertIn("event plan not found", errors[0])

    def test_plan_path_required_for_windowed_generator(self):
        task = dict(self._tasks()[0], event_plan_path="")
        self.assertEqual(missing_event_plan_errors([task])[0].split(": ")[1],
                         "generator v4_windowed requires event_plan_path")

    def test_fixed_workload_needs_no_plan(self):
        task = {"run_id": "RUN-X", "workload_type": "low", "generator_type": "low", "event_plan_path": ""}
        self.assertIsNone(event_plan_file(task))
        self.assertEqual(missing_event_plan_errors([task]), [])

    def test_real_v4_matrices_resolve_all_plan_paths(self):
        matrix_dir = wato_batch.ROOT / "datasets"
        for name in ("wato_main_v4_matrix.json", "wato_ablation_v4_matrix.json", "wato_ramp_v4_matrix.json"):
            matrix = json.loads((matrix_dir / name).read_text(encoding="utf-8"))
            tasks = build_tasks(matrix, "full", 1)
            self.assertEqual(missing_event_plan_errors(tasks), [], name)


if __name__ == "__main__":
    unittest.main()
