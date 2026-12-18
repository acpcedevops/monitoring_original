import argparse
import csv
import json
import math
import random
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKSPACE = ROOT.parent
sys.path.insert(0, str(ROOT / "experiment"))
sys.path.insert(0, str(ROOT / "scripts"))

from utils import ensure_dir, read_json, utc_iso, write_json

DEFAULT_EVIDENCE_ROOT = WORKSPACE / "research" / "evidence" / "new_wato_live_experiments"
METRICS = [
    "effective_interval_s",
    "event_recall",
    "event_detection_delay_s",
    "monitoring_cpu_mean_percent",
    "monitoring_rss_peak_bytes",
    "observed_samples",
    "duplicate_samples",
]


def number(value):
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(parsed) or math.isinf(parsed):
        return None
    return parsed


def percentile(values, percent):
    data = sorted(values)
    if not data:
        return ""
    if len(data) == 1:
        return round(data[0], 6)
    position = (len(data) - 1) * percent / 100.0
    lower = int(position)
    upper = min(lower + 1, len(data) - 1)
    weight = position - lower
    return round(data[lower] * (1 - weight) + data[upper] * weight, 6)


def bootstrap_ci(values, iterations=2000, seed=20261201):
    if len(values) < 2:
        return {"low": "", "high": ""}
    rng = random.Random(seed)
    means = []
    for _ in range(iterations):
        sample = [values[rng.randrange(len(values))] for _ in range(len(values))]
        means.append(statistics.fmean(sample))
    return {"low": percentile(means, 2.5), "high": percentile(means, 97.5)}


def parse_notes(summary):
    notes = summary.get("notes", "")
    if isinstance(notes, dict):
        return notes
    try:
        return json.loads(notes) if notes else {}
    except (TypeError, ValueError):
        return {}


def repeat_from_run_id(run_id):
    marker = run_id.rsplit("-R", 1)
    if len(marker) == 2:
        try:
            return int(marker[1])
        except ValueError:
            return None
    return None


def load_runs(evidence_root, experiment_id):
    root = Path(evidence_root).resolve() / experiment_id
    runs = []
    for summary_path in sorted(root.glob("RUN-*/run_summary.json")):
        summary = read_json(summary_path)
        run_dir = summary_path.parent
        manifest_path = run_dir / "run_manifest.json"
        manifest = read_json(manifest_path) if manifest_path.exists() else {}
        notes = parse_notes(summary)
        quality = notes.get("quality", {}) if isinstance(notes.get("quality"), dict) else {}
        runs.append(
            {
                "run_id": summary.get("run_id", run_dir.name),
                "run_dir": str(run_dir),
                "experiment_id": summary.get("experiment_id", experiment_id),
                "baseline_id": summary.get("baseline_id", ""),
                "workload_type": summary.get("workload_type", ""),
                "repeat_index": repeat_from_run_id(summary.get("run_id", run_dir.name)),
                "inclusion_status": summary.get("inclusion_status", ""),
                "exclusion_reason": summary.get("exclusion_reason", ""),
                "summary": summary,
                "manifest": manifest,
                "notes": notes,
                "quality": quality,
            }
        )
    return runs


def summarize_group(runs):
    result = {"runs": len(runs), "metrics": {}}
    for metric in METRICS:
        values = [number(run["summary"].get(metric)) for run in runs]
        values = [value for value in values if value is not None]
        if not values:
            result["metrics"][metric] = {"n": 0, "mean": "", "median": "", "ci95_low": "", "ci95_high": ""}
            continue
        ci = bootstrap_ci(values)
        result["metrics"][metric] = {
            "n": len(values),
            "mean": round(statistics.fmean(values), 6),
            "median": round(statistics.median(values), 6),
            "ci95_low": ci["low"],
            "ci95_high": ci["high"],
        }
    result["quality_signal_validated_runs"] = sum(1 for run in runs if run["notes"].get("quality_signal_validated"))
    result["included_runs"] = sum(1 for run in runs if run["inclusion_status"] == "INCLUDED")
    result["failed_runs"] = sum(1 for run in runs if run["inclusion_status"] != "INCLUDED")
    return result


def paired_comparison(runs, adaptive_baseline, fixed_baseline):
    adaptive = {
        (run["workload_type"], run["repeat_index"]): run
        for run in runs
        if run["baseline_id"] == adaptive_baseline and run["inclusion_status"] == "INCLUDED"
    }
    fixed = {
        (run["workload_type"], run["repeat_index"]): run
        for run in runs
        if run["baseline_id"] == fixed_baseline and run["inclusion_status"] == "INCLUDED"
    }
    pairs = []
    for key in sorted(set(adaptive) & set(fixed)):
        a = number(adaptive[key]["summary"].get("effective_interval_s"))
        b = number(fixed[key]["summary"].get("effective_interval_s"))
        if a is None or b is None:
            continue
        pairs.append({"workload_type": key[0], "repeat_index": key[1], "adaptive": a, "fixed": b, "delta": a - b})
    if not pairs:
        return {"pairs": 0}
    deltas = [pair["delta"] for pair in pairs]
    ci = bootstrap_ci(deltas)
    return {
        "pairs": len(pairs),
        "mean_delta_s": round(statistics.fmean(deltas), 6),
        "median_delta_s": round(statistics.median(deltas), 6),
        "ci95_low": ci["low"],
        "ci95_high": ci["high"],
        "details": pairs,
    }


def validity_checks(runs):
    checks = []
    legacy = [run for run in runs if "legacy_ccto_offline" in run["run_dir"]]
    checks.append({"check": "no_legacy_path", "pass": len(legacy) == 0, "detail": str(len(legacy))})
    missing_summary = [run for run in runs if not (Path(run["run_dir"]) / "run_summary.json").exists()]
    checks.append({"check": "summary_present", "pass": len(missing_summary) == 0, "detail": str(len(missing_summary))})
    missing_raw = [run for run in runs if not (Path(run["run_dir"]) / "raw_samples.csv").exists()]
    checks.append({"check": "raw_samples_present", "pass": len(missing_raw) == 0, "detail": str(len(missing_raw))})
    missing_events = [run for run in runs if not (Path(run["run_dir"]) / "events.csv").exists()]
    checks.append({"check": "events_present", "pass": len(missing_events) == 0, "detail": str(len(missing_events))})
    remote_changed = [run for run in runs if run["manifest"].get("remote_target_unchanged") is False]
    checks.append({"check": "remote_target_unchanged", "pass": len(remote_changed) == 0, "detail": str(len(remote_changed))})
    initial_not_applied = []
    for run in runs:
        applies = run["manifest"].get("apply_records", [])
        if not applies or applies[0].get("outcome") != "APPLIED":
            initial_not_applied.append(run["run_id"])
    checks.append({"check": "initial_interval_applied", "pass": len(initial_not_applied) == 0, "detail": ",".join(initial_not_applied[:10])})
    adaptive = [run for run in runs if run["manifest"].get("mode") == "adaptive"]
    missing_decisions = [run for run in adaptive if not (Path(run["run_dir"]) / "decision_log.jsonl").exists()]
    checks.append({"check": "adaptive_decisions_present", "pass": len(missing_decisions) == 0, "detail": str(len(missing_decisions))})
    proxy_claims = [run for run in runs if run["notes"].get("controller_quality_proxy_validated")]
    checks.append({"check": "unvalidated_proxy_not_claimed", "pass": len(proxy_claims) == 0, "detail": str(len(proxy_claims))})
    return checks


def main():
    parser = argparse.ArgumentParser(description="Aggregate and validate WATO live evidence")
    parser.add_argument("--evidence-root", default=str(DEFAULT_EVIDENCE_ROOT))
    parser.add_argument("--experiment-id", required=True)
    parser.add_argument("--adaptive-baseline", default="WATO-ADAPTIVE")
    args = parser.parse_args()
    evidence_root = Path(args.evidence_root).resolve()
    runs = load_runs(evidence_root, args.experiment_id)
    if not runs:
        raise SystemExit("no WATO runs found under " + str(evidence_root / args.experiment_id))
    groups = {}
    for run in runs:
        key = run["baseline_id"] + "|" + run["workload_type"]
        groups.setdefault(key, []).append(run)
    aggregate = {
        "experiment_id": args.experiment_id,
        "generated_at_utc": utc_iso(),
        "evidence_root": str(evidence_root),
        "run_count": len(runs),
        "groups": {key: summarize_group(value) for key, value in sorted(groups.items())},
        "validity_checks": validity_checks(runs),
        "runs": [
            {
                "run_id": run["run_id"],
                "baseline_id": run["baseline_id"],
                "workload_type": run["workload_type"],
                "repeat_index": run["repeat_index"],
                "inclusion_status": run["inclusion_status"],
                "exclusion_reason": run["exclusion_reason"],
                "summary": run["summary"],
            }
            for run in runs
        ],
    }
    fixed_baselines = sorted({run["baseline_id"] for run in runs if run["baseline_id"] != args.adaptive_baseline})
    aggregate["paired_comparisons"] = {
        baseline: paired_comparison(runs, args.adaptive_baseline, baseline) for baseline in fixed_baselines
    }
    output_dir = ensure_dir(evidence_root / args.experiment_id / "_analysis")
    write_json(output_dir / "analysis.json", aggregate)

    csv_path = output_dir / "aggregate.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["baseline_id", "workload_type", "runs", "included_runs", "failed_runs", "metric", "n", "mean", "median", "ci95_low", "ci95_high"])
        for key, group in sorted(aggregate["groups"].items()):
            baseline_id, workload_type = key.split("|", 1)
            for metric, values in group["metrics"].items():
                writer.writerow([
                    baseline_id,
                    workload_type,
                    group["runs"],
                    group["included_runs"],
                    group["failed_runs"],
                    metric,
                    values.get("n", ""),
                    values.get("mean", ""),
                    values.get("median", ""),
                    values.get("ci95_low", ""),
                    values.get("ci95_high", ""),
                ])
    lines = [
        "# WATO Validity Report",
        "",
        "Experiment: `" + args.experiment_id + "`",
        "",
        "Generated: `" + aggregate["generated_at_utc"] + "`",
        "",
        "## Runs",
        "",
        "- Total runs: " + str(len(runs)),
        "- Included: " + str(sum(1 for run in runs if run["inclusion_status"] == "INCLUDED")),
        "- Excluded/failed: " + str(sum(1 for run in runs if run["inclusion_status"] != "INCLUDED")),
        "",
        "## Validity checks",
        "",
        "| Check | Result | Detail |",
        "|---|---|---|",
    ]
    for check in aggregate["validity_checks"]:
        lines.append("| `" + check["check"] + "` | " + ("PASS" if check["pass"] else "FAIL") + " | " + str(check["detail"]) + " |")
    lines.extend(["", "## Group summary", "", "| Config | Workload | Runs | Effective interval mean | Recall mean |", "|---|---|---:|---:|---:|"])
    for key, group in sorted(aggregate["groups"].items()):
        baseline_id, workload_type = key.split("|", 1)
        interval = group["metrics"].get("effective_interval_s", {})
        recall = group["metrics"].get("event_recall", {})
        lines.append("| " + baseline_id + " | " + workload_type + " | " + str(group["runs"]) + " | " + str(interval.get("mean", "")) + " | " + str(recall.get("mean", "")) + " |")
    (output_dir / "validity_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({"analysis": str(output_dir / "analysis.json"), "aggregate": str(csv_path), "validity": str(output_dir / "validity_report.md"), "runs": len(runs)}, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
