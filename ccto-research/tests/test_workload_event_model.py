import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiment"))

from workload import (
    estimated_cpu_percent,
    load_event_plan,
    validate_event_plan,
)

PLAN_DIR = Path(__file__).resolve().parents[1] / "datasets" / "v4_event_plans"
LEVELS = ["low", "medium", "high"]
DURATION_S = 200


def plan_for(level):
    return load_event_plan(PLAN_DIR / f"v4_events_{level}.json")


class EventModelPlanTests(unittest.TestCase):
    """G1: every workload must make all five detection metrics identifiable."""

    def test_every_level_plan_is_valid(self):
        for level in LEVELS:
            report = validate_event_plan(plan_for(level), DURATION_S)
            self.assertTrue(report["valid"], (level, report["errors"]))
            self.assertEqual(report["errors"], [])

    def test_every_level_has_both_positive_and_negative_windows(self):
        for level in LEVELS:
            summary = validate_event_plan(plan_for(level), DURATION_S)["summary"]
            self.assertGreater(summary["positive_windows"], 0, level)
            self.assertGreater(summary["negative_windows"], 0, level)

    def test_window_seconds_sum_matches_the_run_duration(self):
        for level in LEVELS:
            plan = plan_for(level)
            total = sum(float(w["seconds"]) for w in plan["windows"])
            self.assertAlmostEqual(total, DURATION_S, places=3, msg=level)

    def test_negative_windows_stay_below_the_detector_threshold(self):
        """A negative window above the detector threshold would not be a true negative."""
        for level in LEVELS:
            plan = plan_for(level)
            report = validate_event_plan(plan, DURATION_S)
            baseline = report["summary"]["load_estimates_percent"]["baseline"]
            self.assertLess(baseline, plan["detector_threshold_percent"], level)

    def test_incident_reaches_the_controller_event_threshold(self):
        """The adaptive controller must be able to react to the incident."""
        for level in LEVELS:
            plan = plan_for(level)
            report = validate_event_plan(plan, DURATION_S)
            incident = report["summary"]["load_estimates_percent"]["incident"]
            self.assertGreaterEqual(incident, plan["controller_threshold_percent"], level)

    def test_near_threshold_class_sits_between_the_two_thresholds(self):
        for level in LEVELS:
            plan = plan_for(level)
            report = validate_event_plan(plan, DURATION_S)
            near = report["summary"]["load_estimates_percent"]["near_threshold"]
            self.assertGreaterEqual(near, plan["detector_threshold_percent"], level)
            self.assertLess(near, plan["controller_threshold_percent"], level)

    def test_short_class_is_shorter_than_the_longest_candidate_interval(self):
        """The short class is what exposes scrape-interval aliasing."""
        for level in LEVELS:
            plan = plan_for(level)
            report = validate_event_plan(plan, DURATION_S)
            shorts = [
                float(w["seconds"])
                for w in plan["windows"]
                if w.get("class") == "short"
            ]
            self.assertTrue(shorts, level)
            for seconds in shorts:
                self.assertLess(seconds, plan["max_candidate_interval_s"], level)

    def test_all_window_classes_are_present(self):
        for level in LEVELS:
            summary = validate_event_plan(plan_for(level), DURATION_S)["summary"]
            self.assertEqual(
                sorted(summary["window_classes"]),
                ["guard", "near_threshold", "quiet", "short", "sustained"],
                level,
            )

    def test_every_positive_to_negative_transition_has_a_guard_window(self):
        """D1: a negative window must never directly follow a positive window."""
        for level in LEVELS + ["low_ramp", "medium_ramp", "high_ramp"]:
            name = "v4_events_{}.json".format(level)
            plan = load_event_plan(PLAN_DIR / name)
            labels = [str(w.get("label", "")).lower() for w in plan["windows"]]
            self.assertFalse(
                any(a == "positive" and b == "negative" for a, b in zip(labels, labels[1:])),
                (name, labels),
            )
            self.assertEqual(labels.count("guard"), 2, name)
            for index, label in enumerate(labels):
                if label == "guard":
                    self.assertEqual(labels[index - 1], "positive", (name, index))
                    self.assertEqual(labels[index + 1], "negative", (name, index))
                    self.assertEqual(
                        plan["windows"][index]["load"], plan["baseline_load"], (name, index)
                    )
            report = validate_event_plan(plan, DURATION_S)
            self.assertTrue(report["valid"], (name, report["errors"]))
            self.assertEqual(report["summary"]["guard_windows"], 2, name)

    def test_guard_windows_keep_the_total_duration_at_200_seconds(self):
        for level in LEVELS:
            plan = plan_for(level)
            total = sum(float(w["seconds"]) for w in plan["windows"])
            self.assertAlmostEqual(total, DURATION_S, places=3, msg=level)
            guards = [w for w in plan["windows"] if w.get("class") == "guard"]
            self.assertEqual([w["seconds"] for w in guards], [5, 5], level)

    def test_workload_levels_have_distinct_background_loads(self):
        estimates = {
            level: validate_event_plan(plan_for(level), DURATION_S)["summary"]["load_estimates_percent"]["baseline"]
            for level in LEVELS
        }
        self.assertLess(estimates["low"], estimates["medium"])
        self.assertLess(estimates["medium"], estimates["high"])

    def test_incident_amplitude_is_held_constant_across_levels(self):
        """Holding the incident constant makes detection differences attributable to load."""
        incidents = {
            level: validate_event_plan(plan_for(level), DURATION_S)["summary"]["load_estimates_percent"]["incident"]
            for level in LEVELS
        }
        self.assertEqual(len(set(incidents.values())), 1, incidents)

    def test_cpu_estimate_formula(self):
        self.assertAlmostEqual(estimated_cpu_percent(0.95, 16, 16), 95.0, places=3)
        self.assertAlmostEqual(estimated_cpu_percent(0.55, 8, 16), 27.5, places=3)
        self.assertAlmostEqual(estimated_cpu_percent(0.30, 4, 16), 7.5, places=3)


class EventPlanRejectionTests(unittest.TestCase):
    """The validator must reject plans that would break identifiability."""

    def _plan(self):
        return plan_for("low")

    def test_plan_without_positive_window_is_rejected(self):
        plan = self._plan()
        plan["windows"] = [w for w in plan["windows"] if w["label"] != "positive"]
        report = validate_event_plan(plan, DURATION_S)
        self.assertFalse(report["valid"])
        self.assertTrue(any("positive window" in error for error in report["errors"]))

    def test_plan_without_negative_window_is_rejected(self):
        plan = self._plan()
        plan["windows"] = [w for w in plan["windows"] if w["label"] != "negative"]
        report = validate_event_plan(plan, DURATION_S)
        self.assertFalse(report["valid"])
        self.assertTrue(any("negative window" in error for error in report["errors"]))

    def test_plan_whose_duration_does_not_match_is_rejected(self):
        plan = self._plan()
        report = validate_event_plan(plan, 240)
        self.assertFalse(report["valid"])
        self.assertTrue(any("does not match duration" in error for error in report["errors"]))

    def test_baseline_above_the_detector_threshold_is_rejected(self):
        plan = self._plan()
        plan["loads"]["baseline"] = {"intensity": 0.95, "threads": 16}
        report = validate_event_plan(plan, DURATION_S)
        self.assertFalse(report["valid"])
        self.assertTrue(any("not below the detector threshold" in error for error in report["errors"]))

    def test_incident_below_the_controller_threshold_is_rejected(self):
        plan = self._plan()
        plan["loads"]["incident"] = {"intensity": 0.40, "threads": 8}
        report = validate_event_plan(plan, DURATION_S)
        self.assertFalse(report["valid"])
        self.assertTrue(any("would not react to the incident" in error for error in report["errors"]))

    def test_short_class_longer_than_the_candidate_interval_is_warned(self):
        plan = self._plan()
        for window in plan["windows"]:
            if window.get("class") == "short":
                window["seconds"] = 45
        plan["windows"][0]["seconds"] = 22
        report = validate_event_plan(plan, DURATION_S)
        self.assertTrue(any("aliasing" in warning for warning in report["warnings"]))

    def test_unknown_load_is_rejected(self):
        plan = self._plan()
        plan["windows"][0]["load"] = "does-not-exist"
        report = validate_event_plan(plan, DURATION_S)
        self.assertFalse(report["valid"])
        self.assertTrue(any("unknown load" in error for error in report["errors"]))

    def test_missing_guard_between_positive_and_negative_is_rejected(self):
        plan = self._plan()
        plan["windows"] = [w for w in plan["windows"] if w.get("class") != "guard"]
        # remove the guards but keep the duration consistent
        for window in plan["windows"]:
            if window.get("class") == "sustained":
                window["seconds"] = 60
            if window.get("class") == "near_threshold":
                window["seconds"] = 30
        report = validate_event_plan(plan, DURATION_S)
        self.assertFalse(report["valid"])
        self.assertTrue(any("guard window is required" in error for error in report["errors"]))

    def test_guard_window_with_non_baseline_load_is_rejected(self):
        plan = self._plan()
        for window in plan["windows"]:
            if window.get("class") == "guard":
                window["load"] = "incident"
                break
        report = validate_event_plan(plan, DURATION_S)
        self.assertFalse(report["valid"])
        self.assertTrue(any("guard window must use the baseline load" in error for error in report["errors"]))

    def test_guard_window_not_followed_by_a_negative_is_rejected(self):
        plan = self._plan()
        guards = [i for i, w in enumerate(plan["windows"]) if w.get("class") == "guard"]
        # move the first guard to the end of the plan (no negative window after it)
        index = guards[0]
        guard = plan["windows"].pop(index)
        plan["windows"].append(guard)
        report = validate_event_plan(plan, DURATION_S)
        self.assertFalse(report["valid"])
        self.assertTrue(
            any("immediately followed by a negative" in error for error in report["errors"]),
            report["errors"],
        )


class RampPlanTests(unittest.TestCase):
    """Stage 3 requires a ramp plan with at least two distinct background loads."""

    def test_ramp_plans_exist_and_validate(self):
        for level in LEVELS:
            plan = load_event_plan(PLAN_DIR / f"v4_events_{level}_ramp.json")
            report = validate_event_plan(plan, DURATION_S)
            self.assertTrue(report["valid"], (level, report["errors"]))
            self.assertGreaterEqual(len(plan["ramp_load_sequence"]), 2)

    def test_ramp_sequence_entries_reference_defined_loads(self):
        for level in LEVELS:
            plan = load_event_plan(PLAN_DIR / f"v4_events_{level}_ramp.json")
            for name in plan["ramp_load_sequence"]:
                self.assertIn(name, plan["loads"], (level, name))


class V4WindowedExecutorTests(unittest.TestCase):
    """The executor must run guard windows and record them with quality_label guard."""

    def test_guard_windows_execute_and_are_recorded(self):
        import csv as csv_module
        import tempfile
        from argparse import Namespace

        from workload import run_v4_windowed

        tiny = {
            "loads": {
                "baseline": {"intensity": 0.0, "threads": 1},
                "incident": {"intensity": 0.9, "threads": 1},
            },
            "windows": [
                {"class": "quiet", "label": "negative", "load": "baseline", "seconds": 0.3},
                {"class": "sustained", "label": "positive", "load": "incident", "seconds": 0.4},
                {"class": "guard", "label": "guard", "load": "baseline", "seconds": 0.3},
                {"class": "quiet", "label": "negative", "load": "baseline", "seconds": 0.4},
            ],
        }
        with tempfile.TemporaryDirectory() as tmp:
            events_path = Path(tmp) / "events.csv"
            args = Namespace(
                signal_file=str(Path(tmp) / "signal.prom"),
                signal_name="ccto_workload_event_active",
                experiment_id="EXP-TEST",
                run_id="RUN-TEST",
                target="localhost:9100",
                duration=1.4,
                events_file=str(events_path),
            )
            result = run_v4_windowed(args, tiny)
            with events_path.open(newline="", encoding="utf-8") as handle:
                rows = list(csv_module.DictReader(handle))
        self.assertEqual([row["quality_label"] for row in rows], ["negative", "positive", "guard", "negative"])
        self.assertEqual(result["events"][2]["event_class"], "guard")
        self.assertEqual(rows[2]["event_type"], "normal")


class RampGuardTests(unittest.TestCase):
    """Guard windows must not shift the ramp background-load sequence."""

    def test_guard_windows_do_not_advance_the_ramp(self):
        import tempfile
        from argparse import Namespace

        from workload import run_v4_ramp

        plan = {
            "baseline_load": "baseline",
            "loads": {
                "baseline": {"intensity": 0.0, "threads": 1},
                "incident": {"intensity": 0.9, "threads": 1},
            },
            "ramp_load_sequence": ["baseline", "incident"],
            "windows": [
                {"class": "quiet", "label": "negative", "load": "baseline", "seconds": 0.3},
                {"class": "sustained", "label": "positive", "load": "incident", "seconds": 0.3},
                {"class": "guard", "label": "guard", "load": "baseline", "seconds": 0.2},
                {"class": "quiet", "label": "negative", "load": "baseline", "seconds": 0.3},
                {"class": "quiet", "label": "negative", "load": "baseline", "seconds": 0.3},
            ],
        }
        with tempfile.TemporaryDirectory() as tmp:
            args = Namespace(
                signal_file=str(Path(tmp) / "signal.prom"),
                signal_name="ccto_workload_event_active",
                experiment_id="EXP-TEST",
                run_id="RUN-RAMP-TEST",
                target="localhost:9100",
                duration=1.4,
                events_file=str(Path(tmp) / "events.csv"),
            )
            result = run_v4_ramp(args, plan)
        guard_event = next(e for e in result["events"] if e["quality_label"] == "guard")
        self.assertEqual(guard_event["load"], "baseline")
        # non-guard windows keep their original ramp positions: baseline, incident, baseline, incident
        non_guard = [e for e in result["events"] if e["quality_label"] != "guard"]
        self.assertEqual(
            [e["load"] for e in non_guard],
            ["baseline", "incident", "baseline", "incident"],
        )


if __name__ == "__main__":
    unittest.main()
