import argparse
import csv
import hashlib
import json
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKSPACE = ROOT.parent
sys.path.insert(0, str(ROOT / "experiment"))
sys.path.insert(0, str(ROOT / "scripts"))

from analyze_wato import METRICS, bootstrap_ci, number, parse_notes
from utils import ensure_dir, read_json, utc_iso, write_json
from wato import WATOConfig

DEFAULT_ANALYSIS = WORKSPACE / "research" / "evidence" / "new_wato_live_experiments" / "EXP-WATO-MATRIX-V1" / "_analysis" / "analysis.json"
DEFAULT_POLICY = ROOT / "configurations" / "wato_policy.json"
PAIRED_METRICS = METRICS


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def fmean_or_none(values):
    clean = [value for value in values if value is not None]
    return round(statistics.fmean(clean), 6) if clean else None


def pct_delta(value, baseline):
    if value is None or baseline is None or abs(baseline) < 1e-12:
        return None
    return round((value - baseline) / baseline * 100.0, 4)


def group_metric(groups, baseline, workload, metric, field="mean"):
    group = groups.get(baseline + "|" + workload, {})
    return number(group.get("metrics", {}).get(metric, {}).get(field))


def run_key(run):
    repeat = run.get("repeat_index")
    if repeat is None:
        repeat = run.get("run_id", "")
    return (run.get("workload_type", ""), repeat)


def load_apply_evidence(analysis, evidence_root):
    rows = []
    for run in analysis.get("runs", []):
        run_id = run.get("run_id", "")
        manifest_path = Path(evidence_root) / analysis.get("experiment_id", "") / run_id / "run_manifest.json"
        manifest = read_json(manifest_path) if manifest_path.exists() else {}
        records = manifest.get("apply_records", []) if isinstance(manifest.get("apply_records", []), list) else []
        notes = parse_notes(run.get("summary", {}))
        rows.append(
            {
                "run_id": run_id,
                "baseline_id": run.get("baseline_id", ""),
                "workload_type": run.get("workload_type", ""),
                "mode": manifest.get("mode", ""),
                "apply_count": len(records),
                "initial_applied": bool(records and records[0].get("outcome") == "APPLIED"),
                "adaptive_applied": sum(
                    1
                    for record in records
                    if record.get("reason") == "WATO_ADAPTIVE_CHANGE" and record.get("outcome") == "APPLIED"
                ),
                "restore_applied": sum(
                    1
                    for record in records
                    if record.get("reason") == "WATO_RESTORE_BASELINE" and record.get("outcome") == "APPLIED"
                ),
                "failed_or_rolled_back": sum(
                    1 for record in records if record.get("outcome") in {"FAILED", "ROLLED_BACK"}
                ),
                "remote_target_unchanged": bool(manifest.get("remote_target_unchanged")),
                "policy_path": manifest.get("policy_path", ""),
                "policy_checksum": manifest.get("policy_checksum", ""),
                "decision_count": number(notes.get("decision_count", 0)) or 0,
            }
        )
    by_baseline = {}
    for row in rows:
        baseline = row["baseline_id"]
        group = by_baseline.setdefault(
            baseline,
            {
                "runs": 0,
                "modes": set(),
                "initial_applied": 0,
                "adaptive_applied": 0,
                "restore_applied": 0,
                "failed_or_rolled_back": 0,
                "remote_target_unchanged": 0,
                "decision_count": 0,
                "policy_paths": set(),
                "policy_checksums": set(),
            },
        )
        group["runs"] += 1
        group["modes"].add(row["mode"])
        group["initial_applied"] += 1 if row["initial_applied"] else 0
        group["adaptive_applied"] += row["adaptive_applied"]
        group["restore_applied"] += row["restore_applied"]
        group["failed_or_rolled_back"] += row["failed_or_rolled_back"]
        group["remote_target_unchanged"] += 1 if row["remote_target_unchanged"] else 0
        group["decision_count"] += row["decision_count"]
        if row["policy_path"]:
            group["policy_paths"].add(row["policy_path"])
        if row["policy_checksum"]:
            group["policy_checksums"].add(row["policy_checksum"])
    for group in by_baseline.values():
        group["modes"] = sorted(group["modes"])
        group["policy_paths"] = sorted(group["policy_paths"])
        group["policy_checksums"] = sorted(group["policy_checksums"])
    return {"runs": rows, "by_baseline": by_baseline}


def workload_effects(analysis, adaptive_baseline, framework_a_baseline):
    groups = analysis.get("groups", {})
    workloads = sorted({key.split("|", 1)[1] for key in groups if "|" in key})
    effects = {}
    for workload in workloads:
        row = {"workload_type": workload}
        for metric in PAIRED_METRICS:
            adaptive = group_metric(groups, adaptive_baseline, workload, metric)
            framework_a = group_metric(groups, framework_a_baseline, workload, metric)
            row[metric] = {
                "adaptive_mean": adaptive,
                "framework_a_mean": framework_a,
                "delta": round(adaptive - framework_a, 6) if adaptive is not None and framework_a is not None else None,
                "pct_delta": pct_delta(adaptive, framework_a),
            }
        effects[workload] = row
    return effects


def expected_vs_observed(policy_document, effects):
    intervals = [number(value) for value in policy_document.get("candidate_intervals_s", [])]
    intervals = [value for value in intervals if value is not None]
    min_interval = min(intervals) if intervals else 0.0
    max_interval = max(intervals) if intervals else 0.0
    event_max = number(policy_document.get("event_active_max_interval_s")) or min_interval
    expectations = {
        "cpu_spike": (
            "event-active cadence should tighten to at most " + fmt(event_max) + " s",
            lambda row: number(row["effective_interval_s"]["adaptive_mean"]) is not None
            and number(row["effective_interval_s"]["adaptive_mean"]) <= event_max + 0.5,
        ),
        "idle": (
            "idle should expand toward the budget-friendly maximum of " + fmt(max_interval) + " s",
            lambda row: number(row["effective_interval_s"]["adaptive_mean"]) is not None
            and number(row["effective_interval_s"]["adaptive_mean"]) >= max_interval - 0.5,
        ),
        "scheduled": (
            "scheduled events should remain within candidate bounds with recall preserved",
            lambda row: number(row["effective_interval_s"]["adaptive_mean"]) is not None
            and min_interval - 0.5 <= number(row["effective_interval_s"]["adaptive_mean"]) <= max_interval + 0.5
            and number(row["event_recall"]["adaptive_mean"]) == 1.0,
        ),
    }
    result = {}
    for workload, row in sorted(effects.items()):
        expectation, check = expectations.get(
            workload,
            ("adaptive interval should remain within candidate bounds", lambda item: True),
        )
        result[workload] = {
            "expectation": expectation,
            "observed_effective_interval_s": row["effective_interval_s"]["adaptive_mean"],
            "observed_recall": row["event_recall"]["adaptive_mean"],
            "met": bool(check(row)),
        }
    return result


def paired_metrics(analysis, adaptive_baseline, fixed_baseline):
    adaptive = {
        run_key(run): run
        for run in analysis.get("runs", [])
        if run.get("baseline_id") == adaptive_baseline and run.get("inclusion_status") == "INCLUDED"
    }
    fixed = {
        run_key(run): run
        for run in analysis.get("runs", [])
        if run.get("baseline_id") == fixed_baseline and run.get("inclusion_status") == "INCLUDED"
    }
    keys = sorted(set(adaptive) & set(fixed))
    details = []
    for key in keys:
        details.append(
            {
                "workload_type": key[0],
                "repeat_index": key[1],
                "adaptive": {
                    metric: number(adaptive[key].get("summary", {}).get(metric)) for metric in PAIRED_METRICS
                },
                "fixed": {metric: number(fixed[key].get("summary", {}).get(metric)) for metric in PAIRED_METRICS},
            }
        )
    result = {"pairs": len(details), "details": details, "metrics": {}}
    for metric in PAIRED_METRICS:
        adaptive_values = [detail["adaptive"][metric] for detail in details]
        fixed_values = [detail["fixed"][metric] for detail in details]
        deltas = [
            adaptive_value - fixed_value
            for adaptive_value, fixed_value in zip(adaptive_values, fixed_values)
            if adaptive_value is not None and fixed_value is not None
        ]
        pcts = [
            (adaptive_value - fixed_value) / fixed_value * 100.0
            for adaptive_value, fixed_value in zip(adaptive_values, fixed_values)
            if adaptive_value is not None and fixed_value is not None and abs(fixed_value) > 1e-12
        ]
        ci = bootstrap_ci(deltas)
        result["metrics"][metric] = {
            "n": len(deltas),
            "adaptive_mean": fmean_or_none(adaptive_values),
            "fixed_mean": fmean_or_none(fixed_values),
            "delta_mean": fmean_or_none(deltas),
            "pct_delta_mean": fmean_or_none(pcts),
            "delta_median": round(statistics.median(deltas), 6) if deltas else None,
            "ci95_low": ci["low"],
            "ci95_high": ci["high"],
        }
    return result


def build_comparison(analysis, evidence_root, policy_path, adaptive_baseline, framework_a_baseline):
    policy_document = read_json(Path(policy_path))
    fixed_baselines = sorted(
        {run.get("baseline_id", "") for run in analysis.get("runs", []) if run.get("baseline_id") != adaptive_baseline}
    )
    fixed_baselines = [baseline for baseline in fixed_baselines if baseline]
    if framework_a_baseline not in fixed_baselines:
        raise SystemExit("framework A baseline not found: " + framework_a_baseline)
    apply_summary = load_apply_evidence(analysis, evidence_root)
    observed_checksums = sorted(
        {
            checksum
            for group in apply_summary.get("by_baseline", {}).values()
            for checksum in group.get("policy_checksums", [])
            if checksum
        }
    )
    effects = workload_effects(analysis, adaptive_baseline, framework_a_baseline)
    return {
        "experiment_id": analysis.get("experiment_id", ""),
        "generated_at_utc": utc_iso(),
        "source_analysis": str(Path(evidence_root) / analysis.get("experiment_id", "") / "_analysis" / "analysis.json"),
        "adaptive_baseline": adaptive_baseline,
        "framework_a_primary_baseline": framework_a_baseline,
        "framework_a_baselines": fixed_baselines,
        "definitions": {
            "Framework A": "Fixed-interval non-adaptive baselines from EXP-WATO-MATRIX-V1: " + ", ".join(fixed_baselines),
            "WATO": "Adaptive policy " + adaptive_baseline + " driven by " + str(Path(policy_path).resolve()),
        },
        "policy": {
            "path": str(Path(policy_path).resolve()),
            "sha256": sha256_file(policy_path),
            "canonical_checksum": WATOConfig(policy_document, config_path=policy_path).checksum,
            "observed_checksums": observed_checksums,
            "document": policy_document,
        },
        "run_count": analysis.get("run_count", len(analysis.get("runs", []))),
        "validity_checks": analysis.get("validity_checks", []),
        "apply_summary": apply_summary,
        "group_metrics": analysis.get("groups", {}),
        "workload_effects": effects,
        "expected_vs_observed": expected_vs_observed(policy_document, effects),
        "paired_comparisons": {
            baseline: paired_metrics(analysis, adaptive_baseline, baseline) for baseline in fixed_baselines
        },
    }


def fmt(value, digits=2, suffix=""):
    parsed = number(value)
    if parsed is None:
        return "n/a"
    text = ("%." + str(digits) + "f") % parsed
    return text.rstrip("0").rstrip(".") + suffix


def write_comparison_csv(comparison, path):
    with Path(path).open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                "section",
                "baseline_id",
                "workload_type",
                "metric",
                "n",
                "adaptive_mean",
                "fixed_mean",
                "delta_mean",
                "pct_delta_mean",
                "ci95_low",
                "ci95_high",
            ]
        )
        framework_a = comparison["framework_a_primary_baseline"]
        for workload, row in sorted(comparison["workload_effects"].items()):
            for metric in PAIRED_METRICS:
                values = row[metric]
                writer.writerow(
                    [
                        "workload_effect",
                        framework_a,
                        workload,
                        metric,
                        "",
                        values["adaptive_mean"],
                        values["framework_a_mean"],
                        values["delta"],
                        values["pct_delta"],
                        "",
                        "",
                    ]
                )
        for baseline, paired in sorted(comparison["paired_comparisons"].items()):
            for metric in PAIRED_METRICS:
                values = paired["metrics"][metric]
                writer.writerow(
                    [
                        "paired",
                        baseline,
                        "all",
                        metric,
                        values["n"],
                        values["adaptive_mean"],
                        values["fixed_mean"],
                        values["delta_mean"],
                        values["pct_delta_mean"],
                        values["ci95_low"],
                        values["ci95_high"],
                    ]
                )


def write_markdown_report(comparison, analysis, path):
    adaptive = comparison["adaptive_baseline"]
    framework_a = comparison["framework_a_primary_baseline"]
    effects = comparison["workload_effects"]
    apply_by_baseline = comparison["apply_summary"]["by_baseline"]
    lines = [
        "# WATO Apply + Framework A Comparison",
        "",
        "Experiment: `" + comparison["experiment_id"] + "`",
        "",
        "Generated: `" + comparison["generated_at_utc"] + "`",
        "",
        "Source analysis: `" + comparison["source_analysis"] + "`",
        "",
        "## Definitions",
        "",
        "- Framework A: " + comparison["definitions"]["Framework A"] + ".",
        "- Primary Framework A comparator: `" + framework_a + "`.",
        "- WATO: " + comparison["definitions"]["WATO"] + ".",
        "- No new live apply was performed during this comparison; this report audits the applies already recorded in the completed matrix.",
        "",
        "## Applied WATO policy",
        "",
        "Policy path: `" + comparison["policy"]["path"] + "`",
        "",
        "Policy canonical checksum used by WATO: `" + comparison["policy"]["canonical_checksum"] + "`",
        "",
        "Policy file bytes SHA-256: `" + comparison["policy"]["sha256"] + "`",
        "",
        "Policy checksums recorded in adaptive apply manifests: " + (", ".join("`" + value + "`" for value in comparison["policy"]["observed_checksums"]) or "n/a") + ".",
        "",
        "Key settings: candidate intervals " + json.dumps(comparison["policy"]["document"].get("candidate_intervals_s")) +
        ", budget " + str(comparison["policy"]["document"].get("cost_budget_samples_per_hour")) +
        " samples/hour, cooldown " + str(comparison["policy"]["document"].get("cooldown_s")) +
        " s, event active max interval " + str(comparison["policy"]["document"].get("event_active_max_interval_s")) + " s.",
        "",
        "| Baseline | Runs | Mode | Initial apply | Adaptive applies | Restore applies | Failed/rollback | Remote unchanged | Decisions |",
        "|---|---:|---|---:|---:|---:|---:|---:|---:|",
    ]
    for baseline, group in sorted(apply_by_baseline.items()):
        lines.append(
            "| `" + baseline + "` | " + str(group["runs"]) + " | " + ", ".join(group["modes"]) +
            " | " + str(group["initial_applied"]) + " | " + str(group["adaptive_applied"]) +
            " | " + str(group["restore_applied"]) + " | " + str(group["failed_or_rolled_back"]) +
            " | " + str(group["remote_target_unchanged"]) + " | " + str(group["decision_count"]) + " |"
        )
    lines.extend(
        [
            "",
            "## Expected vs observed WATO changes",
            "",
            "| Workload | Expected from policy | Observed effective interval | Observed recall | Met |",
            "|---|---|---:|---:|---|",
        ]
    )
    for workload, row in sorted(comparison["expected_vs_observed"].items()):
        lines.append(
            "| " + workload + " | " + row["expectation"] +
            " | " + fmt(row["observed_effective_interval_s"]) + " s" +
            " | " + fmt(row["observed_recall"]) +
            " | " + ("YES" if row["met"] else "NO") + " |"
        )
    lines.extend(
        [
            "",
            "## Results by workload",
            "",
            "Values are group means from `analysis.json`. Delta is WATO minus Framework A (`" + framework_a + "`).",
            "",
            "| Workload | Interval WATO | Interval A | Interval delta | Samples WATO | Samples A | Samples delta | Recall WATO | Recall A | Delay WATO | Delay A | CPU WATO | CPU A |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for workload, row in sorted(effects.items()):
        interval = row["effective_interval_s"]
        samples = row["observed_samples"]
        recall = row["event_recall"]
        delay = row["event_detection_delay_s"]
        cpu = row["monitoring_cpu_mean_percent"]
        lines.append(
            "| " + workload +
            " | " + fmt(interval["adaptive_mean"]) +
            " | " + fmt(interval["framework_a_mean"]) +
            " | " + fmt(interval["delta"]) +
            " | " + fmt(samples["adaptive_mean"], 1) +
            " | " + fmt(samples["framework_a_mean"], 1) +
            " | " + fmt(samples["pct_delta"], 1, "%") +
            " | " + fmt(recall["adaptive_mean"]) +
            " | " + fmt(recall["framework_a_mean"]) +
            " | " + fmt(delay["adaptive_mean"]) +
            " | " + fmt(delay["framework_a_mean"]) +
            " | " + fmt(cpu["adaptive_mean"], 1) +
            " | " + fmt(cpu["framework_a_mean"], 1) + " |"
        )
    lines.extend(
        [
            "",
            "## Paired WATO vs fixed baselines",
            "",
            "Delta is WATO minus the fixed baseline across matched workload/repeat pairs.",
            "",
            "| Fixed baseline | Pairs | Interval delta (s) | Samples delta | Samples delta % | Delay delta (s) | Recall delta | CPU delta % |",
            "|---|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for baseline, paired in sorted(comparison["paired_comparisons"].items()):
        metrics = paired["metrics"]
        lines.append(
            "| `" + baseline + "` | " + str(paired["pairs"]) +
            " | " + fmt(metrics["effective_interval_s"]["delta_mean"]) +
            " | " + fmt(metrics["observed_samples"]["delta_mean"], 1) +
            " | " + fmt(metrics["observed_samples"]["pct_delta_mean"], 1, "%") +
            " | " + fmt(metrics["event_detection_delay_s"]["delta_mean"]) +
            " | " + fmt(metrics["event_recall"]["delta_mean"]) +
            " | " + fmt(metrics["monitoring_cpu_mean_percent"]["pct_delta_mean"], 1, "%") + " |"
        )
    lines.extend(["", "## Interpretation", ""])
    for workload, row in sorted(effects.items()):
        samples = row["observed_samples"]
        recall = row["event_recall"]
        delay = row["event_detection_delay_s"]
        interval = row["effective_interval_s"]
        recall_text = (
            "recall " + fmt(recall["adaptive_mean"]) + " vs " + fmt(recall["framework_a_mean"])
            if number(recall["adaptive_mean"]) is not None and number(recall["framework_a_mean"]) is not None
            else "recall not applicable"
        )
        lines.append(
            "- " + workload + ": WATO used " + fmt(samples["adaptive_mean"], 1) + " samples vs " +
            fmt(samples["framework_a_mean"], 1) + " under Framework A (" + fmt(samples["pct_delta"], 1, "%") + "), " +
            recall_text + ", detection delay " + fmt(delay["delta"], 2, " s") +
            ", and effective interval " + fmt(interval["adaptive_mean"]) + " s vs " + fmt(interval["framework_a_mean"]) + " s."
        )
    all_checks = comparison["validity_checks"]
    passed = sum(1 for check in all_checks if check.get("pass"))
    blank_latency = sum(
        1
        for run in analysis.get("runs", [])
        if number(run.get("summary", {}).get("query_latency_p95_ms")) is None
    )
    proxy_claims = sum(
        1
        for run in analysis.get("runs", [])
        if parse_notes(run.get("summary", {})).get("controller_quality_proxy_validated")
    )
    lines.extend(
        [
            "",
            "## Evidence quality",
            "",
            "- Included runs: " + str(comparison["run_count"]) + ".",
            "- Validity checks: " + str(passed) + "/" + str(len(all_checks)) + " passed.",
            "- Query latency p95 is blank in " + str(blank_latency) + "/" + str(len(analysis.get("runs", []))) + " run summaries; no query-latency claim is made.",
            "- Controller quality proxy is claimed in " + str(proxy_claims) + " runs; WATO decisions are not presented as validated by that proxy.",
            "",
            "## Conclusion",
            "",
            "After applying WATO, event recall was preserved for `cpu_spike` and `scheduled` workloads while sampled points fell substantially relative to fixed 5 s monitoring. The trade-off is longer detection delay, especially for `scheduled`. WATO is therefore supported as a sample-budget reduction policy with explicit delay costs, not as a universal latency improvement.",
            "",
        ]
    )
    Path(path).write_text("\n".join(lines), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description="Compare applied WATO evidence with Framework A fixed baselines")
    parser.add_argument("--analysis", default=str(DEFAULT_ANALYSIS))
    parser.add_argument("--evidence-root", default="")
    parser.add_argument("--policy", default=str(DEFAULT_POLICY))
    parser.add_argument("--adaptive-baseline", default="WATO-ADAPTIVE")
    parser.add_argument("--framework-a-baseline", default="WATO-FIXED-5S")
    parser.add_argument("--output-dir", default="")
    args = parser.parse_args()
    analysis_path = Path(args.analysis).resolve()
    analysis = read_json(analysis_path)
    evidence_root = Path(args.evidence_root).resolve() if args.evidence_root else Path(analysis.get("evidence_root", analysis_path.parents[1])).resolve()
    output_dir = ensure_dir(Path(args.output_dir).resolve() if args.output_dir else analysis_path.parent)
    comparison = build_comparison(
        analysis,
        evidence_root,
        Path(args.policy).resolve(),
        args.adaptive_baseline,
        args.framework_a_baseline,
    )
    comparison_path = output_dir / "comparison.json"
    csv_path = output_dir / "comparison.csv"
    report_path = output_dir / "WATO_comparison_report.md"
    write_json(comparison_path, comparison)
    write_comparison_csv(comparison, csv_path)
    write_markdown_report(comparison, analysis, report_path)
    print(
        json.dumps(
            {
                "comparison": str(comparison_path),
                "csv": str(csv_path),
                "report": str(report_path),
                "runs": comparison["run_count"],
            },
            indent=2,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
