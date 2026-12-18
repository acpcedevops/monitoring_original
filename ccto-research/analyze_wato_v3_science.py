#!/usr/bin/env python3
"""Derived-only scientific analysis for the completed WATO V3 experiments.

This script never launches an experiment or modifies run evidence. It reads the
completed main and ablation batches, audits their artifacts, derives run-level
metrics, computes paired statistics, and writes tables and publication figures
under a separate analysis root.
"""

import argparse
import csv
import hashlib
import json
import math
import statistics
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import scipy
from scipy import stats

ROOT = Path(__file__).resolve().parents[1]
WORKSPACE = ROOT.parent
sys.path.insert(0, str(ROOT / "experiment"))
from ground_truth import evaluate_detections  # noqa: E402

DEFAULT_EVIDENCE = WORKSPACE / "research" / "evidence" / "new_wato_live_experiments"
MAIN_EXP = "EXP-WATO-MAIN-V3"
ABLATION_EXP = "EXP-WATO-ABLATION-V3"
FIXED_BASELINES = ["WATO-FIXED-5S", "WATO-FIXED-10S", "WATO-FIXED-15S", "WATO-FIXED-30S"]
MAIN_BASELINES = ["WATO-ADAPTIVE"] + FIXED_BASELINES
WORKLOADS = ["low", "medium", "high"]
ABLATIONS = ["A1_NO_WORKLOAD_AWARENESS", "A2_NO_QUALITY_CONSTRAINTS", "A3_NO_HYSTERESIS", "A4_NO_COOLDOWN"]
PRIMARY_METRICS = [
    "monitoring_cpu_mean_percent",
    "monitoring_ram_peak_bytes",
    "vm_network_rx_mb_per_hour",
    "storage_delta_mb_per_hour",
    "observed_samples",
    "query_latency_p50_ms",
    "query_latency_p95_ms",
]
GROUP_METRICS = PRIMARY_METRICS + [
    "monitoring_cpu_mean_percent_host",
    "controller_cpu_mean_percent",
    "system_cpu_mean_percent",
    "workload_cpu_mean_percent",
    "monitoring_ram_mean_bytes",
    "collector_network_tx_mb_per_hour",
    "storage_delta_mb",
    "effective_interval_s",
    "configured_interval_s",
    "interval_change_count",
    "configuration_apply_success_rate",
    "adaptive_decision_latency_mean_ms",
]
REQUIRED_ARTIFACTS = [
    "raw_samples.csv", "run_manifest.json", "run_summary.json", "run_summary.csv",
    "resource_samples.csv", "resource_summary.json", "ground_truth_cpu.csv",
    "ground_truth_events.csv", "ground_truth_metrics.json", "query_latency.csv",
    "decision_latency.csv", "storage_measurement.json", "checksums.json",
    "overhead.csv", "events.csv",
]


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def read_csv(path):
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def write_csv(path, rows, fieldnames=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    if fieldnames is None:
        fieldnames = []
        for row in rows:
            for key in row:
                if key not in fieldnames:
                    fieldnames.append(key)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def number(value):
    if value in (None, ""):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def parse_time(value):
    if not value:
        return None
    return datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()


def mean(values):
    return sum(values) / len(values) if values else None


def sd(values):
    return statistics.stdev(values) if len(values) > 1 else None


def percentile(values, q):
    if not values:
        return None
    ordered = sorted(values)
    position = (len(ordered) - 1) * q
    lower = int(math.floor(position))
    upper = int(math.ceil(position))
    if lower == upper:
        return ordered[lower]
    fraction = position - lower
    return ordered[lower] * (1 - fraction) + ordered[upper] * fraction


def ci95(values):
    if not values:
        return (None, None)
    avg = mean(values)
    if len(values) < 2:
        return (avg, avg)
    deviation = sd(values)
    if deviation is None or deviation == 0:
        return (avg, avg)
    margin = float(stats.t.ppf(0.975, len(values) - 1)) * deviation / math.sqrt(len(values))
    return (avg - margin, avg + margin)


def signed_rank_effect(differences):
    nonzero = [value for value in differences if value != 0]
    if not nonzero:
        return 0.0
    ranks = stats.rankdata([abs(value) for value in nonzero])
    positive = sum(rank for rank, value in zip(ranks, nonzero) if value > 0)
    negative = sum(rank for rank, value in zip(ranks, nonzero) if value < 0)
    return (positive - negative) / (positive + negative)


def paired_test(differences):
    result = {
        "n_pairs": len(differences),
        "n_nonzero": sum(value != 0 for value in differences),
        "difference_mean": mean(differences),
        "difference_sd": sd(differences),
        "difference_median": statistics.median(differences) if differences else None,
        "difference_ci95_low": None,
        "difference_ci95_high": None,
        "wilcoxon_p": None,
        "paired_t_p": None,
        "shapiro_p": None,
        "cohen_dz": None,
        "rank_biserial": None,
    }
    if not differences:
        return result
    low, high = ci95(differences)
    result["difference_ci95_low"] = low
    result["difference_ci95_high"] = high
    nonzero = [value for value in differences if value != 0]
    if not nonzero:
        result["wilcoxon_p"] = 1.0
        result["paired_t_p"] = 1.0
        result["cohen_dz"] = 0.0
        result["rank_biserial"] = 0.0
        return result
    result["rank_biserial"] = signed_rank_effect(differences)
    try:
        result["wilcoxon_p"] = float(stats.wilcoxon(differences, alternative="two-sided", zero_method="wilcox", method="auto").pvalue)
    except ValueError:
        result["wilcoxon_p"] = None
    deviation = sd(differences)
    if deviation and deviation > 0:
        result["cohen_dz"] = mean(differences) / deviation
        result["paired_t_p"] = float(stats.ttest_1samp(differences, 0.0).pvalue)
    elif mean(differences) == 0:
        result["cohen_dz"] = 0.0
        result["paired_t_p"] = 1.0
    if len(nonzero) >= 3 and len(set(nonzero)) > 1:
        result["shapiro_p"] = float(stats.shapiro(nonzero).pvalue)
    return result


def holm_adjust(rows, p_field="wilcoxon_p", output_field="holm_p"):
    indexed = [(index, row[p_field]) for index, row in enumerate(rows) if row.get(p_field) is not None]
    indexed.sort(key=lambda item: item[1])
    running = 0.0
    total = len(indexed)
    for rank, (index, p_value) in enumerate(indexed):
        adjusted = min(1.0, (total - rank) * p_value)
        running = max(running, adjusted)
        rows[index][output_field] = running
    for row in rows:
        row.setdefault(output_field, None)
    return rows


def metric_summary(values):
    numeric = [value for value in values if value is not None]
    low, high = ci95(numeric)
    return {
        "n": len(numeric),
        "mean": mean(numeric),
        "sd": sd(numeric),
        "median": statistics.median(numeric) if numeric else None,
        "ci95_low": low,
        "ci95_high": high,
    }


def summarize_groups(runs, scope):
    rows = []
    if scope == "main":
        keys = [(baseline, workload) for baseline in MAIN_BASELINES for workload in WORKLOADS]
    else:
        keys = [(baseline, "high") for baseline in ["WATO-ADAPTIVE"] + ABLATIONS]
    for baseline, workload in keys:
        selected = [run for run in runs if run["baseline_id"] == baseline and run["workload_type"] == workload]
        if not selected:
            continue
        row = {"scope": scope, "baseline_id": baseline, "workload_type": workload, "runs": len(selected)}
        for metric in GROUP_METRICS:
            summary = metric_summary([run.get(metric) for run in selected])
            for name, value in summary.items():
                row[f"{metric}_{name}"] = value
        rows.append(row)
    return rows


def compare_pairs(control, treatment, pair_fields, metrics, scope, comparison, workload="ALL"):
    rows = []
    control_map = {tuple(run[field] for field in pair_fields): run for run in control}
    treatment_map = {tuple(run[field] for field in pair_fields): run for run in treatment}
    keys = sorted(set(control_map) & set(treatment_map))
    for metric in metrics:
        pairs = [(control_map[key], treatment_map[key]) for key in keys if control_map[key].get(metric) is not None and treatment_map[key].get(metric) is not None]
        differences = [t[metric] - c[metric] for c, t in pairs]
        row = {
            "scope": scope,
            "comparison": comparison,
            "workload_type": workload,
            "metric": metric,
            "control_baseline": control[0]["baseline_id"] if control else "",
            "treatment_baseline": treatment[0]["baseline_id"] if treatment else "",
            "control_mean": mean([c[metric] for c, _ in pairs]),
            "treatment_mean": mean([t[metric] for _, t in pairs]),
        }
        row.update(paired_test(differences))
        percentages = [(t[metric] - c[metric]) / c[metric] * 100.0 for c, t in pairs if c[metric] != 0]
        row["paired_percent_change_mean"] = mean(percentages)
        low, high = ci95(percentages)
        row["paired_percent_change_ci95_low"] = low
        row["paired_percent_change_ci95_high"] = high
        if metric == "observed_samples":
            reductions = [(c[metric] - t[metric]) / c[metric] * 100.0 for c, t in pairs if c[metric] != 0]
            row["sample_reduction_percent_mean"] = mean(reductions)
            low, high = ci95(reductions)
            row["sample_reduction_percent_ci95_low"] = low
            row["sample_reduction_percent_ci95_high"] = high
        rows.append(row)
    return rows


def aggregate_detection(runs, scope, baseline, workload):
    selected = [run for run in runs if run["baseline_id"] == baseline and run["workload_type"] == workload]
    if not selected:
        return None
    tp = sum(run["tp_events"] for run in selected)
    fp = sum(run["fp_detection_intervals"] for run in selected)
    fn = sum(run["fn_events"] for run in selected)
    tn = sum(run["tn_negative_windows"] for run in selected)
    fp_negative = sum(run["fp_negative_windows"] for run in selected)
    delays = [delay for run in selected for delay in run["_delays"]]
    low, high = ci95(delays)
    return {
        "scope": scope,
        "baseline_id": baseline,
        "workload_type": workload,
        "runs": len(selected),
        "tp_events": tp,
        "fp_detection_intervals": fp,
        "fn_events": fn,
        "tn_negative_windows": tn,
        "fp_negative_windows": fp_negative,
        "positive_events": tp + fn,
        "negative_windows": tn + fp_negative,
        "detection_intervals": sum(run["detection_intervals"] for run in selected),
        "recall": tp / (tp + fn) if tp + fn else None,
        "precision": tp / (tp + fp) if tp + fp else None,
        "false_positive_rate": fp_negative / (fp_negative + tn) if fp_negative + tn else None,
        "false_negative_rate": fn / (tp + fn) if tp + fn else None,
        "detection_delay_mean_s": mean(delays),
        "detection_delay_median_s": statistics.median(delays) if delays else None,
        "detection_delay_ci95_low_s": low,
        "detection_delay_ci95_high_s": high,
        "current_attempt_derivations": sum(run["event_derivation"] == "CURRENT_ATTEMPT_DERIVED" for run in selected),
    }



def _repeat_index_from_run_id(run_id):
    """Repeat index parsed from a run id, tolerant of preserved archive suffixes."""
    token = str(run_id).rsplit("-R", 1)[-1]
    digits = ""
    for char in token:
        if char.isdigit():
            digits += char
        else:
            break
    return int(digits or 0)


def load_runs(evidence_root, experiment):
    root = evidence_root / experiment
    batch = read_json(root / "_batch" / "batch_manifest.json")
    tasks = {task["run_id"]: task for task in batch.get("tasks", [])}
    runs = []
    audit = {
        "experiment_id": experiment,
        "batch_status": batch.get("status"),
        "batch_task_count": batch.get("task_count"),
        "batch_result_counts": dict(Counter(result.get("status") for result in batch.get("results", []))),
        "run_directories": 0,
        "archived_run_directories": 0,
        "unique_run_ids": 0,
        "duplicate_run_ids": [],
        "included_runs": 0,
        "excluded_runs": [],
        "missing_artifacts": [],
        "checksum_entries": 0,
        "checksum_mismatches": [],
        "summary_manifest_mismatches": [],
        "duplicate_raw_samples": 0,
        "query_rows": 0,
        "query_failures": [],
        "query_recalculation_max_abs_ms": 0.0,
        "sample_count_mismatches": [],
        "stale_event_exclusions": [],
        "partial_collector_network_runs": [],
        "incomplete_cpu_rows": 0,
        "apply_records": 0,
        "apply_failures": [],
    }
    # Superseded attempts (archived invalid / partial / orphan attempts) are preserved evidence,
    # not analysis inputs: they are excluded from the analysed run set and counted explicitly in
    # the evidence audit so that they are accounted for rather than silently dropped. Roots without
    # archived attempts are unaffected.
    archive_markers = ("-INVALID", "-ORPHAN", "-PARTIAL", "-FAILED-")
    all_run_dirs = sorted(path for path in root.iterdir() if path.is_dir() and path.name.startswith("RUN-"))
    run_dirs = [path for path in all_run_dirs if not any(marker in path.name for marker in archive_markers)]
    audit["archived_run_directories"] = len(all_run_dirs) - len(run_dirs)
    audit["run_directories"] = len(run_dirs)
    audit["unique_run_ids"] = len({path.name for path in run_dirs})
    for run_dir in run_dirs:
        run_id = run_dir.name
        summary = read_json(run_dir / "run_summary.json")
        manifest = read_json(run_dir / "run_manifest.json")
        resource = read_json(run_dir / "resource_summary.json")
        storage = read_json(run_dir / "storage_measurement.json")
        ground_truth = read_json(run_dir / "ground_truth_metrics.json")
        notes = json.loads(summary.get("notes") or "{}")
        task = tasks.get(run_id, {})
        for artifact in REQUIRED_ARTIFACTS:
            if not (run_dir / artifact).exists():
                audit["missing_artifacts"].append({"run_id": run_id, "artifact": artifact})
        checksums = read_json(run_dir / "checksums.json")
        for name, expected in checksums.items():
            audit["checksum_entries"] += 1
            path = run_dir / name
            if not path.exists() or sha256(path) != expected:
                audit["checksum_mismatches"].append({"run_id": run_id, "artifact": name})
        if manifest.get("summary") != summary:
            audit["summary_manifest_mismatches"].append(run_id)
        if summary.get("inclusion_status") == "INCLUDED":
            audit["included_runs"] += 1
        else:
            audit["excluded_runs"].append(run_id)
        apply_records = manifest.get("apply_records") or []
        audit["apply_records"] += len(apply_records)
        for record in apply_records:
            if record.get("apply_status") != "APPLIED" or record.get("outcome") != "APPLIED" or (record.get("restart") or {}).get("returncode") != 0:
                audit["apply_failures"].append({"run_id": run_id, "decision_id": record.get("decision_id")})

        up_timestamps = set()
        raw_keys = set()
        raw_duplicate_count = 0
        raw_verification_failures = 0
        with (run_dir / "raw_samples.csv").open(newline="", encoding="utf-8") as handle:
            for raw in csv.DictReader(handle):
                key = (raw["series_id"], raw["timestamp_unix_ms"])
                if key in raw_keys:
                    raw_duplicate_count += 1
                raw_keys.add(key)
                if raw["metric_name"] == "up":
                    up_timestamps.add(int(raw["timestamp_unix_ms"]))
                if raw.get("verification_status") != "VERIFIED":
                    raw_verification_failures += 1
        audit["duplicate_raw_samples"] += raw_duplicate_count
        if raw_verification_failures:
            audit.setdefault("raw_verification_failures", []).append({"run_id": run_id, "count": raw_verification_failures})
        ordered_up = sorted(up_timestamps)
        up_deltas = [(later - earlier) / 1000.0 for earlier, later in zip(ordered_up, ordered_up[1:]) if later > earlier]
        recomputed_samples = len(ordered_up)
        if recomputed_samples != int(summary["observed_samples"]):
            audit["sample_count_mismatches"].append({"run_id": run_id, "recorded": summary["observed_samples"], "recomputed": recomputed_samples})

        query_rows = read_csv(run_dir / "query_latency.csv")
        query_durations = []
        for query in query_rows:
            audit["query_rows"] += 1
            if query.get("response_status") != "200" or query.get("verification_status") != "VERIFIED":
                audit["query_failures"].append({"run_id": run_id, "query_id": query.get("query_id")})
            duration = number(query.get("query_duration_ms"))
            if duration is not None:
                query_durations.append(duration)
        recomputed_p50 = percentile(query_durations, 0.50)
        recomputed_p95 = percentile(query_durations, 0.95)
        for field, recomputed in [("query_latency_p50_ms", recomputed_p50), ("query_latency_p95_ms", recomputed_p95)]:
            recorded = number(summary.get(field))
            if recorded is not None and recomputed is not None:
                audit["query_recalculation_max_abs_ms"] = max(audit["query_recalculation_max_abs_ms"], abs(recorded - recomputed))

        start_epoch = parse_time(summary.get("start_utc"))
        end_epoch = parse_time(summary.get("end_utc"))
        all_events = read_csv(run_dir / "ground_truth_events.csv")
        current_events = []
        stale_events = []
        for event in all_events:
            event_start = parse_time(event.get("start_utc"))
            if event_start is not None and start_epoch - 1.0 <= event_start <= end_epoch + 1.0:
                current_events.append(event)
            else:
                stale_events.append(event)
        detection = ground_truth["results"]
        event_derivation = "RECORDED_VERIFIED"
        if stale_events:
            intervals = [(row["detection_start_s"], row["detection_end_s"]) for row in detection.get("detection_records", [])]
            detection = evaluate_detections(current_events, intervals, match_window_s=30.0)
            event_derivation = "CURRENT_ATTEMPT_DERIVED"
            for event in stale_events:
                exclusion = {
                    "run_id": run_id,
                    "event_id": event.get("event_id"),
                    "event_start_utc": event.get("start_utc"),
                    "event_end_utc": event.get("end_utc"),
                    "reason": "outside current run_summary start/end window; retained raw file unchanged and excluded from derived detection metrics",
                }
                audit["stale_event_exclusions"].append(exclusion)
        delays = [float(row["delay_s"]) for row in detection.get("detection_records", []) if row.get("classification") == "TP" and row.get("delay_s") not in (None, "")]
        detection = dict(detection)
        detection["_delays"] = delays

        monitoring = resource.get("monitoring", {})
        controller = resource.get("controller", {})
        workload = resource.get("workload", {})
        vm_network = resource.get("victoria-metrics-prod_network", {})
        collector_network = resource.get("otelcol-contrib_network", {})
        if collector_network.get("status") != "VERIFIED":
            audit["partial_collector_network_runs"].append(run_id)
        audit["incomplete_cpu_rows"] += int(resource.get("incomplete_cpu_process_rows") or 0)
        run = {
            "experiment_id": experiment,
            "run_id": run_id,
            "baseline_id": summary.get("baseline_id"),
            "workload_type": task.get("workload_type") or summary.get("workload_type"),
            "repeat_index": int(task.get("repeat_index") or _repeat_index_from_run_id(run_id)),
            "run_order": int(summary.get("run_order") or task.get("run_order")),
            "seed": int(summary.get("seed")),
            "intensity": number(task.get("intensity")),
            "threads": int(task["threads"]) if task.get("threads") is not None else None,
            "start_utc": summary.get("start_utc"),
            "end_utc": summary.get("end_utc"),
            "duration_s": end_epoch - start_epoch,
            "inclusion_status": summary.get("inclusion_status"),
            "config_path": summary.get("config_path"),
            "config_sha256": summary.get("config_sha256"),
            "initial_interval_s": number(manifest.get("initial_interval_s")),
            "configured_interval_s": number(summary.get("configured_interval_s")),
            "effective_interval_s": number(summary.get("effective_interval_s")),
            "effective_interval_recomputed_s": statistics.median(up_deltas) if up_deltas else None,
            "observed_samples": int(summary["observed_samples"]),
            "duplicate_samples": int(summary.get("duplicate_samples") or 0),
            "monitoring_cpu_mean_percent": number(monitoring.get("cpu_mean_percent")),
            "monitoring_cpu_mean_percent_host": number(monitoring.get("cpu_mean_percent_host")),
            "controller_cpu_mean_percent": number(controller.get("cpu_mean_percent")),
            "workload_cpu_mean_percent": number(workload.get("cpu_mean_percent")),
            "system_cpu_mean_percent": number((notes.get("resource_measurement") or {}).get("system_cpu_mean_percent")),
            "monitoring_ram_mean_bytes": number(monitoring.get("ram_mean_bytes")),
            "monitoring_ram_peak_bytes": number(monitoring.get("ram_peak_bytes")),
            "vm_network_rx_mb_per_hour": number(vm_network.get("rx_mb_per_hour")),
            "vm_network_tx_mb_per_hour": number(vm_network.get("tx_mb_per_hour")),
            "vm_network_status": vm_network.get("status"),
            "collector_network_tx_mb_per_hour": number(collector_network.get("tx_mb_per_hour")),
            "collector_network_status": collector_network.get("status"),
            "storage_delta_bytes": number(storage.get("delta_bytes")),
            "storage_delta_mb": number(storage.get("delta_mb")),
            "storage_delta_mb_per_hour": number(storage.get("delta_mb_per_hour")),
            "storage_status": storage.get("status"),
            "query_latency_p50_ms": recomputed_p50,
            "query_latency_p95_ms": recomputed_p95,
            "query_latency_p99_ms": percentile(query_durations, 0.99),
            "interval_change_count": int(notes.get("interval_change_count") or 0),
            "decision_count": int(notes.get("decision_count") or 0),
            "configuration_apply_success_rate": number(notes.get("configuration_apply_success_rate")),
            "adaptive_decision_latency_mean_ms": number(notes.get("adaptive_decision_latency_mean_ms")),
            "event_derivation": event_derivation,
            "current_event_count": len(current_events),
            "excluded_stale_event_count": len(stale_events),
            "quality_signal_validated": bool(notes.get("quality_signal_validated")),
            "controller_quality_proxy_validated": bool(notes.get("controller_quality_proxy_validated")),
            "remote_target_unchanged": bool(notes.get("remote_target_unchanged")),
            "run_dir": str(run_dir),
        }
        for source, target in [
            ("tp_events", "tp_events"), ("fp_detection_intervals", "fp_detection_intervals"),
            ("fn_events", "fn_events"), ("tn_negative_windows", "tn_negative_windows"),
            ("fp_negative_windows", "fp_negative_windows"), ("detection_intervals", "detection_intervals"),
            ("recall", "event_recall"), ("precision", "event_precision"),
            ("false_positive_rate", "event_fpr"), ("false_negative_rate", "event_fnr"),
        ]:
            run[target] = number(detection.get(source))
        run["detection_delay_s"] = number(detection.get("detection_delay_mean_s"))
        run["_delays"] = delays
        run["_detection"] = detection
        runs.append(run)
    return runs, batch, audit


def grouped_figure(path, runs, metric, ylabel, title, scale=1.0, ablation=False):
    if ablation:
        baselines = ["WATO-ADAPTIVE"] + ABLATIONS
        labels = ["A5", "A1", "A2", "A3", "A4"]
        selected = [run for run in runs if run["workload_type"] == "high"]
        xlabels = ["High workload"]
    else:
        baselines = MAIN_BASELINES
        labels = ["Adaptive", "5 s", "10 s", "15 s", "30 s"]
        selected = runs
        xlabels = [workload.title() for workload in WORKLOADS]
    fig, ax = plt.subplots(figsize=(9.2, 5.4))
    x = np.arange(len(xlabels))
    width = 0.15 if not ablation else 0.15
    for index, (baseline, label) in enumerate(zip(baselines, labels)):
        values = []
        lows = []
        highs = []
        workloads = ["high"] if ablation else WORKLOADS
        for workload in workloads:
            group = [run[metric] * scale for run in selected if run["baseline_id"] == baseline and run["workload_type"] == workload and run.get(metric) is not None]
            summary = metric_summary(group)
            values.append(summary["mean"])
            lows.append(summary["mean"] - summary["ci95_low"] if summary["mean"] is not None else 0)
            highs.append(summary["ci95_high"] - summary["mean"] if summary["mean"] is not None else 0)
        positions = x + (index - (len(baselines) - 1) / 2) * width
        ax.bar(positions, values, width, label=label, yerr=[lows, highs], capsize=3, alpha=0.9)
    ax.set_xticks(x, xlabels)
    ax.set_ylabel(ylabel)
    ax.set_title(title)
    ax.legend(ncol=5, fontsize=8, loc="upper left")
    ax.grid(axis="y", alpha=0.25)
    ax.set_axisbelow(True)
    fig.tight_layout()
    fig.savefig(path.with_suffix(".png"), dpi=300, bbox_inches="tight")
    fig.savefig(path.with_suffix(".pdf"), bbox_inches="tight")
    plt.close(fig)


def generate_graphs(graph_dir, main_runs, ablation_runs, detection_rows):
    graph_dir.mkdir(parents=True, exist_ok=True)
    grouped_figure(graph_dir / "fig01_cpu_overhead", main_runs, "monitoring_cpu_mean_percent", "Monitoring CPU (% of one logical CPU)", "V3 monitoring CPU overhead (mean and 95% CI)")
    grouped_figure(graph_dir / "fig02_ram_peak", main_runs, "monitoring_ram_peak_bytes", "Peak monitoring RSS (MiB)", "V3 monitoring RAM peak (mean and 95% CI)", scale=1 / (1024 * 1024))

    fig, axes = plt.subplots(1, 2, figsize=(13, 5.2))
    for ax, metric, ylabel, title in [
        (axes[0], "vm_network_rx_mb_per_hour", "VictoriaMetrics RX (MiB/hour)", "Verified namespace network proxy"),
        (axes[1], "storage_delta_mb_per_hour", "Signed storage delta (MiB/hour)", "Apparent VictoriaMetrics volume growth"),
    ]:
        x = np.arange(len(WORKLOADS))
        width = 0.15
        for index, baseline in enumerate(MAIN_BASELINES):
            values, lows, highs = [], [], []
            for workload in WORKLOADS:
                group = [run[metric] for run in main_runs if run["baseline_id"] == baseline and run["workload_type"] == workload]
                summary = metric_summary(group)
                values.append(summary["mean"])
                lows.append(summary["mean"] - summary["ci95_low"])
                highs.append(summary["ci95_high"] - summary["mean"])
            ax.bar(x + (index - 2) * width, values, width, label=["Adaptive", "5 s", "10 s", "15 s", "30 s"][index], yerr=[lows, highs], capsize=2.5)
        ax.set_xticks(x, [w.title() for w in WORKLOADS])
        ax.set_ylabel(ylabel)
        ax.set_title(title)
        ax.grid(axis="y", alpha=0.25)
        ax.set_axisbelow(True)
    axes[0].legend(ncol=3, fontsize=8)
    fig.tight_layout()
    fig.savefig(graph_dir / "fig03_network_storage.png", dpi=300, bbox_inches="tight")
    fig.savefig(graph_dir / "fig03_network_storage.pdf", bbox_inches="tight")
    plt.close(fig)

    grouped_figure(graph_dir / "fig04_telemetry_samples", main_runs, "observed_samples", "Observed telemetry samples per run", "V3 telemetry sample count (mean and 95% CI)")

    fig, axes = plt.subplots(1, 2, figsize=(13, 5.2))
    high = [row for row in detection_rows if row["workload_type"] == "high"]
    names = ["Adaptive", "5 s", "10 s", "15 s", "30 s", "A1", "A2", "A3", "A4"]
    ordered = high
    x = np.arange(len(ordered))
    axes[0].bar(x, [row["recall"] for row in ordered], label="Recall", alpha=0.85)
    axes[0].bar(x, [row["precision"] for row in ordered], label="Precision", alpha=0.55)
    axes[0].set_xticks(x, names, rotation=35, ha="right")
    axes[0].set_ylim(0, 1.08)
    axes[0].set_ylabel("Pooled proportion")
    axes[0].set_title("High-workload detection (positive events)")
    axes[0].legend()
    negative = [row for row in detection_rows if row["scope"] == "main" and row["workload_type"] in ("low", "medium")]
    labels = [f"{row['baseline_id'].replace('WATO-', '')}\n{row['workload_type']}" for row in negative]
    axes[1].bar(np.arange(len(negative)), [row["false_positive_rate"] for row in negative])
    axes[1].set_xticks(np.arange(len(negative)), labels, rotation=55, ha="right", fontsize=7)
    axes[1].set_ylim(0, 1.08)
    axes[1].set_ylabel("False-positive rate")
    axes[1].set_title("Low/Medium negative-window FPR")
    for ax in axes:
        ax.grid(axis="y", alpha=0.25)
        ax.set_axisbelow(True)
    fig.tight_layout()
    fig.savefig(graph_dir / "fig05_detection_quality.png", dpi=300, bbox_inches="tight")
    fig.savefig(graph_dir / "fig05_detection_quality.pdf", bbox_inches="tight")
    plt.close(fig)

    fig, axes = plt.subplots(1, 2, figsize=(13, 5.2), sharey=False)
    for ax, metric, title in [(axes[0], "query_latency_p50_ms", "Query p50"), (axes[1], "query_latency_p95_ms", "Query p95")]:
        x = np.arange(len(WORKLOADS))
        width = 0.15
        for index, baseline in enumerate(MAIN_BASELINES):
            values, lows, highs = [], [], []
            for workload in WORKLOADS:
                group = [run[metric] for run in main_runs if run["baseline_id"] == baseline and run["workload_type"] == workload]
                summary = metric_summary(group)
                values.append(summary["mean"])
                lows.append(summary["mean"] - summary["ci95_low"])
                highs.append(summary["ci95_high"] - summary["mean"])
            ax.bar(x + (index - 2) * width, values, width, label=["Adaptive", "5 s", "10 s", "15 s", "30 s"][index], yerr=[lows, highs], capsize=2.5)
        ax.set_xticks(x, [w.title() for w in WORKLOADS])
        ax.set_ylabel("Latency (ms)")
        ax.set_title(title)
        ax.grid(axis="y", alpha=0.25)
        ax.set_axisbelow(True)
    axes[0].legend(ncol=3, fontsize=8)
    fig.tight_layout()
    fig.savefig(graph_dir / "fig06_query_latency.png", dpi=300, bbox_inches="tight")
    fig.savefig(graph_dir / "fig06_query_latency.pdf", bbox_inches="tight")
    plt.close(fig)

    combined = [run for run in main_runs if run["workload_type"] == "high" and run["baseline_id"] == "WATO-ADAPTIVE"] + ablation_runs
    fig, axes = plt.subplots(2, 3, figsize=(14, 8.5))
    panels = [
        ("monitoring_cpu_mean_percent", "Monitoring CPU", "% of one logical CPU", 1.0),
        ("monitoring_ram_peak_bytes", "Peak monitoring RSS", "MiB", 1 / (1024 * 1024)),
        ("observed_samples", "Telemetry samples", "samples/run", 1.0),
        ("detection_delay_s", "Detection delay", "seconds", 1.0),
        ("interval_change_count", "Adaptive interval changes", "changes/run", 1.0),
        ("configuration_apply_success_rate", "Apply success", "proportion", 1.0),
    ]
    for ax, (metric, title, ylabel, scale) in zip(axes.flat, panels):
        values, lows, highs = [], [], []
        for baseline in ["WATO-ADAPTIVE"] + ABLATIONS:
            group = [run[metric] * scale for run in combined if run["baseline_id"] == baseline and run.get(metric) is not None]
            summary = metric_summary(group)
            values.append(summary["mean"])
            lows.append(summary["mean"] - summary["ci95_low"] if summary["mean"] is not None else 0)
            highs.append(summary["ci95_high"] - summary["mean"] if summary["mean"] is not None else 0)
        ax.bar(["A5", "A1", "A2", "A3", "A4"], values, yerr=[lows, highs], capsize=3)
        ax.set_title(title)
        ax.set_ylabel(ylabel)
        ax.grid(axis="y", alpha=0.25)
        ax.set_axisbelow(True)
    fig.suptitle("High-workload ablation versus A5 control (mean and 95% CI)")
    fig.tight_layout()
    fig.savefig(graph_dir / "fig07_ablation_high.png", dpi=300, bbox_inches="tight")
    fig.savefig(graph_dir / "fig07_ablation_high.pdf", bbox_inches="tight")
    plt.close(fig)


def graph_source_rows(main_runs, ablation_runs, detection_rows):
    rows = []
    for run in main_runs + ablation_runs:
        rows.append({
            "experiment_id": run["experiment_id"], "run_id": run["run_id"], "baseline_id": run["baseline_id"],
            "workload_type": run["workload_type"], "repeat_index": run["repeat_index"], "seed": run["seed"],
            "monitoring_cpu_mean_percent": run["monitoring_cpu_mean_percent"],
            "monitoring_ram_peak_mib": run["monitoring_ram_peak_bytes"] / (1024 * 1024),
            "vm_network_rx_mb_per_hour": run["vm_network_rx_mb_per_hour"],
            "storage_delta_mb_per_hour": run["storage_delta_mb_per_hour"],
            "observed_samples": run["observed_samples"],
            "event_recall": run["event_recall"], "event_precision": run["event_precision"],
            "event_fpr": run["event_fpr"], "detection_delay_s": run["detection_delay_s"],
            "query_latency_p50_ms": run["query_latency_p50_ms"], "query_latency_p95_ms": run["query_latency_p95_ms"],
            "interval_change_count": run["interval_change_count"],
            "configuration_apply_success_rate": run["configuration_apply_success_rate"],
            "event_derivation": run["event_derivation"],
        })
    return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--evidence-root", type=Path, default=DEFAULT_EVIDENCE)
    parser.add_argument("--output-root", type=Path, default=DEFAULT_EVIDENCE / "EXP-WATO-V3-ANALYSIS")
    args = parser.parse_args()
    evidence_root = args.evidence_root.resolve()
    output_root = args.output_root.resolve()
    if output_root == evidence_root or evidence_root in output_root.parents and output_root.name in {MAIN_EXP, ABLATION_EXP}:
        raise ValueError("Output must be a separate derived analysis root")
    analysis_dir = output_root / "_analysis"
    validation_dir = output_root / "_validation"
    graph_dir = validation_dir / "graphs"
    analysis_dir.mkdir(parents=True, exist_ok=True)
    validation_dir.mkdir(parents=True, exist_ok=True)

    main_runs, main_batch, main_audit = load_runs(evidence_root, MAIN_EXP)
    ablation_runs, ablation_batch, ablation_audit = load_runs(evidence_root, ABLATION_EXP)
    combined = main_runs + ablation_runs
    all_run_rows = []
    internal_fields = {"_delays", "_detection"}
    for run in combined:
        all_run_rows.append({key: value for key, value in run.items() if key not in internal_fields})
    write_csv(analysis_dir / "run_metrics.csv", all_run_rows)

    main_groups = summarize_groups(main_runs, "main")
    ablation_groups = summarize_groups(
        [run for run in main_runs if run["baseline_id"] == "WATO-ADAPTIVE" and run["workload_type"] == "high"] + ablation_runs,
        "ablation",
    )
    write_csv(analysis_dir / "group_metrics.csv", main_groups + ablation_groups)

    main_comparisons = []
    adaptive = [run for run in main_runs if run["baseline_id"] == "WATO-ADAPTIVE"]
    for baseline in FIXED_BASELINES:
        fixed = [run for run in main_runs if run["baseline_id"] == baseline]
        main_comparisons.extend(compare_pairs(fixed, adaptive, ["workload_type", "repeat_index"], PRIMARY_METRICS, "main_overall", f"ADAPTIVE_minus_{baseline}", "ALL"))
        for workload in WORKLOADS:
            main_comparisons.extend(compare_pairs(
                [run for run in fixed if run["workload_type"] == workload],
                [run for run in adaptive if run["workload_type"] == workload],
                ["workload_type", "repeat_index"], PRIMARY_METRICS + ["detection_delay_s"],
                "main_within_workload", f"ADAPTIVE_minus_{baseline}", workload,
            ))
    holm_adjust([row for row in main_comparisons if row["scope"] == "main_overall"])
    for workload in WORKLOADS:
        holm_adjust([row for row in main_comparisons if row["scope"] == "main_within_workload" and row["workload_type"] == workload])
    write_csv(analysis_dir / "paired_comparisons.csv", main_comparisons)

    a5 = [run for run in main_runs if run["baseline_id"] == "WATO-ADAPTIVE" and run["workload_type"] == "high"]
    ablation_comparisons = []
    for baseline in ABLATIONS:
        treatment = [run for run in ablation_runs if run["baseline_id"] == baseline]
        ablation_comparisons.extend(compare_pairs(a5, treatment, ["repeat_index"], PRIMARY_METRICS + ["detection_delay_s"], "ablation_high", f"{baseline}_minus_A5", "high"))
    holm_adjust(ablation_comparisons)
    write_csv(analysis_dir / "ablation_comparisons.csv", ablation_comparisons)

    detection_rows = []
    for baseline in MAIN_BASELINES:
        for workload in WORKLOADS:
            detection_rows.append(aggregate_detection(main_runs, "main", baseline, workload))
    for baseline in ABLATIONS:
        detection_rows.append(aggregate_detection(ablation_runs, "ablation", baseline, "high"))
    detection_rows = [row for row in detection_rows if row]
    write_csv(analysis_dir / "detection_summary.csv", detection_rows)

    retry_audit = main_audit["stale_event_exclusions"] + ablation_audit["stale_event_exclusions"]
    write_csv(analysis_dir / "retry_event_audit.csv", retry_audit, ["run_id", "event_id", "event_start_utc", "event_end_utc", "reason"])

    ablation_comparability = []
    for baseline in ABLATIONS:
        treatment = {run["repeat_index"]: run for run in ablation_runs if run["baseline_id"] == baseline}
        for control in sorted(a5, key=lambda run: run["repeat_index"]):
            other = treatment[control["repeat_index"]]
            ablation_comparability.append({
                "baseline_id": baseline,
                "repeat_index": control["repeat_index"],
                "seed_control": control["seed"],
                "seed_ablation": other["seed"],
                "workload_control": control["workload_type"],
                "workload_ablation": other["workload_type"],
                "intensity_control": control["intensity"],
                "intensity_ablation": other["intensity"],
                "threads_control": control["threads"],
                "threads_ablation": other["threads"],
                "duration_s_control": control["duration_s"],
                "duration_s_ablation": other["duration_s"],
                "start_lag_s": parse_time(other["start_utc"]) - parse_time(control["start_utc"]),
                "comparable_design": control["seed"] == other["seed"] and control["workload_type"] == other["workload_type"] == "high" and control["intensity"] == other["intensity"] == 0.95 and control["threads"] == other["threads"] == 16,
            })
    write_csv(analysis_dir / "ablation_comparability.csv", ablation_comparability)

    generate_graphs(graph_dir, main_runs, ablation_runs, detection_rows)
    graph_rows = graph_source_rows(main_runs, ablation_runs, detection_rows)
    write_csv(graph_dir / "graph_source_data.csv", graph_rows)

    audit = {
        "main": main_audit,
        "ablation": ablation_audit,
        "combined_run_count": len(combined),
        "combined_unique_run_ids": len({run["run_id"] for run in combined}),
        "a5_high_control_runs": len(a5),
        "ablation_comparability_runs": len(ablation_comparability),
        "ablation_design_mismatches": [row for row in ablation_comparability if not row["comparable_design"]],
        "quality_signal_validated_true_runs": sum(run["quality_signal_validated"] for run in combined),
        "controller_quality_proxy_validated_true_runs": sum(run["controller_quality_proxy_validated"] for run in combined),
        "analysis_exclusions": {
            "continuous_metrics": "none; all 95 included runs retained",
            "detection_metrics": "no whole-run exclusions; stale events outside current run windows excluded only in derived detection recomputation",
        },
    }
    write_json(analysis_dir / "evidence_audit.json", audit)
    summary = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "input_root": str(evidence_root),
        "output_root": str(output_root),
        "main_experiment": MAIN_EXP,
        "ablation_experiment": ABLATION_EXP,
        "run_counts": {"main": len(main_runs), "ablation": len(ablation_runs), "total": len(combined)},
        "primary_metrics": PRIMARY_METRICS,
        "statistical_methods": {
            "unit": "one completed run",
            "main_pairing": "workload_type + repeat_index",
            "ablation_pairing": "repeat_index and seed; High only",
            "primary_test": "two-sided Wilcoxon signed-rank",
            "sensitivity_test": "paired t-test",
            "confidence_interval": "Student-t 95% CI for means and paired differences",
            "effect_sizes": "Cohen dz and matched rank-biserial correlation",
            "multiplicity": "Holm adjustment within declared comparison families",
            "ablation_note": "n=5 pairs; smallest nonzero exact two-sided Wilcoxon p-value is 0.0625; exploratory",
        },
        "detection_method": "independent /proc/stat event peaks and derived CPU detector at 80% with 30 s post-event matching window",
        "network_primary_proxy": "VictoriaMetrics container namespace RX MiB/hour; component traffic is not summed",
        "storage_method": "signed du -sb apparent-byte delta on shared VictoriaMetrics volume, normalized to MiB/hour",
        "cpu_units": "percent of one logical CPU unless field name ends in _host",
        "retry_anomaly": "RUN-WATO-FIXED-5S-MEDIUM-R01 stale event excluded only in derived detection metrics; original artifacts unchanged",
    }
    write_json(analysis_dir / "analysis_summary.json", summary)

    graph_manifest = {
        "generated_at_utc": summary["generated_at_utc"],
        "source_script": str(Path(__file__).resolve()),
        "source_script_sha256": sha256(Path(__file__).resolve()),
        "source_data": str(graph_dir / "graph_source_data.csv"),
        "source_data_sha256": sha256(graph_dir / "graph_source_data.csv"),
        "dependency_versions": {"python": sys.version.split()[0], "numpy": np.__version__, "scipy": scipy.__version__, "matplotlib": matplotlib.__version__},
        "figures": [
            {"id": "fig01_cpu_overhead", "caption": "Monitoring CPU overhead by baseline and workload; mean and Student-t 95% CI; percent of one logical CPU."},
            {"id": "fig02_ram_peak", "caption": "Peak monitoring RSS by baseline and workload; mean and Student-t 95% CI; MiB."},
            {"id": "fig03_network_storage", "caption": "Verified VictoriaMetrics namespace RX proxy and signed apparent storage growth; component traffic is not summed."},
            {"id": "fig04_telemetry_samples", "caption": "Observed telemetry samples per run by baseline and workload; mean and Student-t 95% CI."},
            {"id": "fig05_detection_quality", "caption": "Pooled High-workload recall/precision and Low/Medium negative-window FPR; undefined denominators are not plotted as zero."},
            {"id": "fig06_query_latency", "caption": "Verified standalone VictoriaMetrics query p50 and p95 latency; mean and Student-t 95% CI."},
            {"id": "fig07_ablation_high", "caption": "High-workload A1–A4 ablations versus A5 control; n=5 per cell; exploratory, non-contemporaneous repeat matching."},
        ],
        "caveats": [
            "Figures are derived from V3 evidence only; V1 and V2 are not mixed.",
            "Collector network is PARTIAL for adaptive runs; figures use verified VictoriaMetrics RX instead.",
            "RUN-WATO-FIXED-5S-MEDIUM-R01 detection uses current-attempt-only derived event filtering; raw evidence is unchanged.",
            "High-workload FPR is undefined because there are no negative windows; Low/Medium recall and delay are undefined because there are no positive events.",
        ],
    }
    write_json(graph_dir / "graph_manifest.json", graph_manifest)
    provenance = {
        "script": str(Path(__file__).resolve()),
        "script_sha256": sha256(Path(__file__).resolve()),
        "input_manifests": {
            MAIN_EXP: {"path": str(evidence_root / MAIN_EXP / "_batch" / "batch_manifest.json"), "sha256": sha256(evidence_root / MAIN_EXP / "_batch" / "batch_manifest.json")},
            ABLATION_EXP: {"path": str(evidence_root / ABLATION_EXP / "_batch" / "batch_manifest.json"), "sha256": sha256(evidence_root / ABLATION_EXP / "_batch" / "batch_manifest.json")},
        },
        "output_files": {},
    }
    for path in sorted(output_root.rglob("*")):
        if path.is_file() and path.name != "provenance.json":
            provenance["output_files"][str(path.relative_to(output_root))] = {"sha256": sha256(path), "bytes": path.stat().st_size}
    write_json(analysis_dir / "provenance.json", provenance)
    print(json.dumps({
        "status": "COMPLETED",
        "main_runs": len(main_runs),
        "ablation_runs": len(ablation_runs),
        "main_checksum_mismatches": len(main_audit["checksum_mismatches"]),
        "ablation_checksum_mismatches": len(ablation_audit["checksum_mismatches"]),
        "duplicate_raw_samples": main_audit["duplicate_raw_samples"] + ablation_audit["duplicate_raw_samples"],
        "stale_event_exclusions": len(retry_audit),
        "output_root": str(output_root),
    }, indent=2))


if __name__ == "__main__":
    main()
