#!/usr/bin/env python3
"""Offline validation of the V4 positive-negative event model (Option A, step 3).

Checks, without touching the live stack, that:
  * every event plan referenced by the V4 matrices exists and parses;
  * every plan passes ``validate_event_plan`` at the matrix duration;
  * every workload level (Low, Medium, High) has both positive and negative
    windows, so recall, precision, FPR, FNR and delay are identifiable;
  * every positive-to-negative transition is separated by a guard window, so the
    quiescence check of a negative window cannot see the tail of the incident;
  * ramp plans declare at least two distinct background loads.

Exit code 0 = all checks passed; 1 = at least one failure.
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiment"))

from workload import load_event_plan, validate_event_plan  # noqa: E402

LEVELS = ("low", "medium", "high")
MATRIX_FILES = (
    "wato_main_v4_matrix.json",
    "wato_ablation_v4_matrix.json",
    "wato_ramp_v4_matrix.json",
)


def resolve_plan(relative):
    path = Path(relative)
    if not path.is_absolute():
        path = ROOT / "datasets" / relative
    return path.resolve()


def check_plan(plan_path, duration_s, is_ramp=False):
    entry = {"plan_file": str(plan_path), "exists": plan_path.is_file()}
    if not entry["exists"]:
        entry["errors"] = ["plan file not found"]
        return entry
    plan = load_event_plan(plan_path)
    report = validate_event_plan(plan, duration_s)
    summary = report.get("summary", {})
    windows = plan.get("windows", [])
    entry.update(
        {
            "plan_version": plan.get("plan_version", ""),
            "workload_level": plan.get("workload_level", ""),
            "valid": report["valid"],
            "errors": report["errors"],
            "warnings": report["warnings"],
            "positive_windows": summary.get("positive_windows", 0),
            "negative_windows": summary.get("negative_windows", 0),
            "window_seconds_total": round(sum(float(w.get("seconds", 0)) for w in windows), 3),
            "duration_s": duration_s,
            "load_estimates_percent": summary.get("load_estimates_percent", {}),
            "window_classes": summary.get("window_classes", []),
            "guard_windows": summary.get("guard_windows", 0),
        }
    )
    labels = [str(w.get("label", "")).lower() for w in windows]
    unguarded = [
        index
        for index in range(1, len(labels))
        if labels[index] == "negative" and labels[index - 1] == "positive"
    ]
    if unguarded:
        entry.setdefault("errors", []).append(
            "negative windows {} directly follow a positive window without a guard".format(unguarded)
        )
        entry["valid"] = False
    if entry.get("guard_windows", 0) < 1 and entry.get("positive_windows", 0) and entry.get("negative_windows", 0):
        entry.setdefault("errors", []).append("plan has no guard window between its positive and negative windows")
        entry["valid"] = False
    if is_ramp:
        sequence = plan.get("ramp_load_sequence", [])
        entry["ramp_load_sequence"] = sequence
        if len(sequence) < 2:
            entry.setdefault("errors", []).append("ramp plan needs >= 2 ramp_load_sequence entries")
            entry["valid"] = False
    return entry


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--matrix-dir", default=str(ROOT / "datasets"))
    args = parser.parse_args()

    results = {"matrices": {}, "plans": {}, "failures": []}
    seen = {}
    for name in MATRIX_FILES:
        matrix_path = Path(args.matrix_dir) / name
        matrix = json.loads(matrix_path.read_text(encoding="utf-8"))
        duration_s = float(matrix.get("duration_s", 240))
        refs = []
        for workload in matrix.get("workloads", []):
            relative = workload.get("event_plan_path", "")
            if not relative:
                results["failures"].append("{}: workload {} has no event_plan_path".format(name, workload.get("workload_type")))
                continue
            plan_path = resolve_plan(relative)
            is_ramp = workload.get("generator_type") == "v4_ramp"
            key = (str(plan_path), duration_s, is_ramp)
            if key not in seen:
                seen[key] = check_plan(plan_path, duration_s, is_ramp)
                results["plans"][plan_path.name] = seen[key]
                entry = seen[key]
                if not entry.get("exists") or not entry.get("valid"):
                    results["failures"].append("{}: {}".format(plan_path.name, entry.get("errors")))
                elif entry["positive_windows"] < 1 or entry["negative_windows"] < 1:
                    results["failures"].append("{}: needs >=1 positive and >=1 negative window".format(plan_path.name))
            refs.append(
                {
                    "workload_type": workload.get("workload_type"),
                    "generator_type": workload.get("generator_type"),
                    "event_plan_path": relative,
                    "resolved_exists": plan_path.is_file(),
                }
            )
        results["matrices"][name] = {"experiment_id": matrix.get("experiment_id"), "duration_s": duration_s, "references": refs}

    for level in LEVELS:
        name = "v4_events_{}.json".format(level)
        entry = results["plans"].get(name)
        if entry is None:
            plan_path = resolve_plan("../datasets/v4_event_plans/" + name)
            entry = check_plan(plan_path, 200.0)
            results["plans"][name] = entry
        if not entry.get("valid") or entry["positive_windows"] < 1 or entry["negative_windows"] < 1:
            results["failures"].append("{}: {}".format(name, entry.get("errors") or "missing positive/negative windows"))

    results["status"] = "PASS" if not results["failures"] else "FAIL"
    print(json.dumps(results, indent=2, sort_keys=True))
    return 0 if not results["failures"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
