#!/usr/bin/env python3
"""Stage 5 analysis for the WATO V4 evidence roots.

Thin wrapper over the tested V3 engine (`analyze_wato_v3_science.py`): the statistics
(paired Wilcoxon/paired t, Holm adjustment, group summaries, detection pooling, evidence
audit) are reused unchanged; only the experiment roots, baseline sets and contrast families
are V4 specific. Bootstrap confidence intervals are added for the paired differences using
the tested `bootstrap_ci` helper from `analyze_wato.py`.

No V3 number is reused: every metric is re-derived from the V4 raw evidence.

Usage:
  python3 ccto-research/scripts/analyze_wato_v4_science.py \
      --evidence-root research/evidence/new_wato_live_experiments \
      --output-root   research/evidence/new_wato_live_experiments/EXP-WATO-V4-ANALYSIS
"""
import argparse
import csv
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKSPACE = ROOT.parent
sys.path.insert(0, str(ROOT / "scripts"))

from analyze_wato import bootstrap_ci  # noqa: E402
from analyze_wato_v3_science import (  # noqa: E402
    aggregate_detection,
    compare_pairs,
    holm_adjust,
    metric_summary,
    number,
    paired_test,
    read_json,
    summarize_groups,
    write_csv,
    write_json,
)

DEFAULT_EVIDENCE = WORKSPACE / "research" / "evidence" / "new_wato_live_experiments"
DEFAULT_OUTPUT = DEFAULT_EVIDENCE / "EXP-WATO-V4-ANALYSIS"

MAIN_EXP = "EXP-WATO-MAIN-V4"
ABLATION_EXP = "EXP-WATO-ABLATION-V4"
RAMP_EXP = "EXP-WATO-RAMP-V4"
FAULT_EXP = "EXP-WATO-FAULT-V4"

FIXED_BASELINES = ["WATO-FIXED-5S", "WATO-FIXED-10S", "WATO-FIXED-15S", "WATO-FIXED-30S"]
MAIN_BASELINES = ["WATO-ADAPTIVE"] + FIXED_BASELINES
ABLATION_BASELINES = [
    "WATO-ADAPTIVE",
    "A1_NO_WORKLOAD_AWARENESS",
    "A2_NO_QUALITY_FLOOR",
    "A3_NO_HYSTERESIS",
    "A4_NO_COOLDOWN",
    "A6_NO_MISSING_CEILING",
    "A7_NO_EVENT_GUARD",
]
RAMP_BASELINES = ["WATO-ADAPTIVE", "A3_NO_HYSTERESIS", "A4_NO_COOLDOWN"]
WORKLOADS = ["low", "medium", "high"]

PRIMARY_METRICS = [
    "monitoring_cpu_mean_percent",
    "monitoring_ram_peak_bytes",
    "vm_network_rx_mb_per_hour",
    "storage_delta_mb_per_hour",
    "observed_samples",
    "query_latency_p50_ms",
    "query_latency_p95_ms",
]


def load_v4_runs(evidence_root, experiment):
    """Load one V4 experiment with the tested V3 loader."""
    from analyze_wato_v3_science import load_runs

    return load_runs(evidence_root, experiment)


def paired_differences(control_runs, treatment_runs, pair_fields, metric):
    """Pair control/treatment runs and return the raw paired differences."""
    control_index = {tuple(run[field] for field in pair_fields): run for run in control_runs}
    treatment_index = {tuple(run[field] for field in pair_fields): run for run in treatment_runs}
    differences = []
    for key, treatment in treatment_index.items():
        control = control_index.get(key)
        if control is None:
            continue
        control_value = number(control.get(metric))
        treatment_value = number(treatment.get(metric))
        if control_value is None or treatment_value is None:
            continue
        differences.append(treatment_value - control_value)
    return differences


def add_bootstrap(rows, control_runs, treatment_runs, pair_fields, metrics):
    """Attach bootstrap CIs for the paired differences to the comparison rows."""
    for row in rows:
        metric = row.get("metric")
        if metric not in metrics:
            continue
        differences = paired_differences(control_runs, treatment_runs, pair_fields, metric)
        ci = bootstrap_ci(differences) if len(differences) >= 2 else {"low": "", "high": ""}
        row["bootstrap_ci95_low"] = ci.get("low", "")
        row["bootstrap_ci95_high"] = ci.get("high", "")
        row["bootstrap_n_pairs"] = len(differences)
    return rows


def contrast_family(runs, control_baseline, treatment_baselines, metrics, scope, comparison, pair_fields, workload="ALL"):
    """Build one Holm-adjusted contrast family (control vs each treatment baseline)."""
    rows = []
    for treatment_baseline in treatment_baselines:
        control_runs = [run for run in runs if run.get("baseline_id") == control_baseline]
        treatment_runs = [run for run in runs if run.get("baseline_id") == treatment_baseline]
        if not control_runs or not treatment_runs:
            continue
        family = compare_pairs(control_runs, treatment_runs, pair_fields, metrics, scope, comparison, workload=workload)
        add_bootstrap(family, control_runs, treatment_runs, pair_fields, metrics)
        rows.extend(family)
    return rows


def fault_summary(evidence_root):
    """Summarise the Stage 4 fault-injection evidence."""
    root = Path(evidence_root) / FAULT_EXP
    if not root.exists():
        return None
    audits = []
    # Superseded attempts are preserved evidence, not analysis inputs. The archive suffix is
    # matched precisely: the scenario names themselves contain "INVALID" (INVALID_YAML /
    # INVALID_INTERVAL), so a plain "-INVALID" marker would discard the real scenarios.
    archive_pattern = re.compile(r"-(ATTEMPT\d+|INVALID|ORPHAN|PARTIAL|FAILED)-\d{8}$")
    for path in sorted(root.glob("RUN-WATO-FAULT-*/fault_audit.json")):
        if archive_pattern.search(path.parent.name):
            continue
        audit = json.loads(path.read_text(encoding="utf-8"))
        audits.append({
            "run_id": audit.get("run_id"),
            "fault_id": audit.get("fault_id"),
            "fault_type": audit.get("fault_type"),
            "rollback_status": audit.get("rollback_status"),
            "inclusion_status": audit.get("inclusion_status"),
            "fault_was_visible": (audit.get("assertions") or {}).get("fault_was_visible"),
            "live_config_restored": (audit.get("assertions") or {}).get("live_config_restored"),
            "targets_up_after_restore": (audit.get("assertions") or {}).get("targets_up_after_restore"),
        })
    if not audits:
        return None
    rolled = sum(1 for item in audits if item["rollback_status"] == "ROLLED_BACK")
    included = sum(1 for item in audits if item["inclusion_status"] == "INCLUDED")
    return {
        "scenarios": len(audits),
        "rolled_back": rolled,
        "included": included,
        "rows": audits,
    }


def main():
    parser = argparse.ArgumentParser(description="Re-derive the WATO V4 science from the V4 raw evidence")
    parser.add_argument("--evidence-root", default=str(DEFAULT_EVIDENCE))
    parser.add_argument("--output-root", default=str(DEFAULT_OUTPUT))
    args = parser.parse_args()

    evidence_root = Path(args.evidence_root).resolve()
    output_root = Path(args.output_root).resolve()
    for protected in (MAIN_EXP, ABLATION_EXP, RAMP_EXP, FAULT_EXP):
        if output_root == evidence_root / protected or protected in output_root.parts:
            raise SystemExit("output root must be a separate derived analysis root")
    analysis_dir = output_root / "_analysis"
    analysis_dir.mkdir(parents=True, exist_ok=True)

    summary = {"experiments": {}, "generated_at_utc": None}
    all_metric_rows = []

    plan = [
        (MAIN_EXP, MAIN_BASELINES, [baseline for baseline in FIXED_BASELINES], "main"),
        (ABLATION_EXP, ABLATION_BASELINES, [b for b in ABLATION_BASELINES if b != "WATO-ADAPTIVE"], "ablation"),
        (RAMP_EXP, RAMP_BASELINES, [b for b in RAMP_BASELINES if b != "WATO-ADAPTIVE"], "ramp"),
    ]

    for experiment, baselines, treatments, label in plan:
        if not (evidence_root / experiment).exists():
            summary["experiments"][experiment] = {"status": "ABSENT"}
            continue
        runs, batch, audit = load_v4_runs(evidence_root, experiment)
        metrics = [metric for metric in PRIMARY_METRICS if any(run.get(metric) is not None for run in runs)]
        for run in runs:
            row = {key: run.get(key) for key in (
                "experiment_id", "run_id", "baseline_id", "workload_type", "repeat_index",
                "run_order", "seed", "inclusion_status", "duration_s", "observed_samples",
                "effective_interval_s", "interval_change_count", "configuration_apply_success_rate",
            )}
            for metric in metrics:
                row[metric] = run.get(metric)
            row["event_recall"] = run.get("event_recall")
            row["event_precision"] = run.get("event_precision")
            row["event_fpr"] = run.get("event_fpr")
            row["event_fnr"] = run.get("event_fnr")
            row["detection_delay_s"] = run.get("detection_delay_s")
            all_metric_rows.append(row)

        overall_rows = contrast_family(runs, "WATO-ADAPTIVE", treatments, metrics,
                                       "overall", f"{label}_overall", ["workload_type", "repeat_index"])
        overall_rows = holm_adjust(overall_rows)
        within_rows = []
        for workload in WORKLOADS:
            workload_runs = [run for run in runs if run.get("workload_type") == workload]
            family = contrast_family(workload_runs, "WATO-ADAPTIVE", treatments, metrics,
                                      "within_workload", f"{label}_within_{workload}",
                                      ["repeat_index"], workload=workload)
            within_rows.extend(holm_adjust(family))

        detection_rows = []
        for baseline in baselines:
            for workload in WORKLOADS:
                pooled = aggregate_detection(runs, "overall", baseline, workload)
                if pooled:
                    pooled["baseline_id"] = baseline
                    pooled["workload_type"] = workload
                    pooled["experiment_id"] = experiment
                    detection_rows.append(pooled)

        name = experiment.replace("EXP-WATO-", "").replace("-V4", "").lower()
        write_csv(analysis_dir / f"{name}_paired_comparisons.csv", overall_rows + within_rows)
        write_csv(analysis_dir / f"{name}_detection_summary.csv", detection_rows)
        write_json(analysis_dir / f"{name}_evidence_audit.json", audit)

        summary["experiments"][experiment] = {
            "status": "ANALYZED",
            "runs": len(runs),
            "included_runs": sum(1 for run in runs if run.get("inclusion_status") == "INCLUDED"),
            "baseline_count": len(baselines),
            "overall_contrast_rows": len(overall_rows),
            "within_workload_contrast_rows": len(within_rows),
            "missing_artifacts": len((audit or {}).get("missing_artifacts", []) or []),
        }

    if all_metric_rows:
        write_csv(analysis_dir / "run_metrics.csv", all_metric_rows)
    faults = fault_summary(evidence_root)
    if faults:
        write_csv(analysis_dir / "fault_injection_summary.csv", faults["rows"])
        summary["experiments"][FAULT_EXP] = {
            "status": "ANALYZED",
            "scenarios": faults["scenarios"],
            "rolled_back": faults["rolled_back"],
            "included": faults["included"],
        }
    else:
        summary["experiments"][FAULT_EXP] = {"status": "ABSENT"}

    write_json(analysis_dir / "analysis_summary.json", summary)
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
