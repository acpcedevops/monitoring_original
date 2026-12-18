#!/usr/bin/env python3
import csv
import hashlib
import json
import os
import statistics
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKSPACE = ROOT.parent
sys.path.insert(0, str(ROOT / "experiment"))

from utils import ensure_dir, percentile, read_json, write_csv, write_json

EXPERIMENT_ROOT = WORKSPACE / "research" / "evidence" / "new_wato_live_experiments" / "EXP-WATO-MATRIX-V1"
OUTPUT_DIR = EXPERIMENT_ROOT / "_validation" / "cpu_artifact_reprocessing"


def read_csv_rows(path):
    with Path(path).open("r", newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def number(value):
    try:
        if value in (None, ""):
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def parse_elapsed(notes):
    for field in str(notes or "").split(";"):
        if field.startswith("elapsed_s="):
            return number(field.split("=", 1)[1])
    return None


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def rounded(value):
    return round(value, 6) if value is not None else ""


def mean(values):
    return statistics.mean(values) if values else None


def load_runs():
    runs = []
    for run_dir in sorted(EXPERIMENT_ROOT.glob("RUN-*")):
        overhead_path = run_dir / "overhead.csv"
        summary_path = run_dir / "run_summary.json"
        if not run_dir.is_dir() or not overhead_path.exists() or not summary_path.exists():
            continue
        rows = read_csv_rows(overhead_path)
        aggregate = [row for row in rows if row.get("component") == "monitoring_aggregate"]
        if not aggregate:
            continue
        runs.append(
            {
                "run_dir": run_dir,
                "run_id": run_dir.name,
                "summary": read_json(summary_path),
                "checksums": read_json(run_dir / "checksums.json"),
                "overhead_path": overhead_path,
                "rows": rows,
                "aggregate": aggregate,
            }
        )
    return runs


def main():
    ensure_dir(OUTPUT_DIR)
    runs = load_runs()
    if len(runs) != 75:
        raise SystemExit("Expected 75 runs with overhead data; found " + str(len(runs)))

    raw_before = {run["run_id"]: sha256_file(run["overhead_path"]) for run in runs}
    process_runs = defaultdict(set)
    process_samples = Counter()
    process_first = {}
    process_last = {}
    for run in runs:
        for row in run["rows"]:
            component = row.get("component", "")
            pid = row.get("process_id", "")
            if component == "monitoring_aggregate":
                continue
            key = (component, pid)
            process_runs[key].add(run["run_id"])
            process_samples[key] += 1
            observed = row.get("observed_at_utc", "")
            process_first[key] = min(process_first.get(key, observed), observed)
            process_last[key] = max(process_last.get(key, observed), observed)

    process_audit = []
    excluded_identity_count = 0
    for component, pid in sorted(process_runs, key=lambda item: (item[0], int(item[1]))):
        run_count = len(process_runs[(component, pid)])
        if component == "node_exporter" and run_count == 1:
            classification = "excluded_single_run_node_exporter_match"
            included = False
            excluded_identity_count += 1
        elif component == "node_exporter":
            classification = "retained_cross_run_node_exporter_process"
            included = True
        else:
            classification = "retained_component_process"
            included = True
        process_audit.append(
            {
                "component": component,
                "process_id": pid,
                "runs_observed": run_count,
                "samples_observed": process_samples[(component, pid)],
                "first_seen_utc": process_first[(component, pid)],
                "last_seen_utc": process_last[(component, pid)],
                "classification": classification,
                "included_in_corrected_cpu": included,
            }
        )

    run_corrections = []
    first_audit = []
    corrected_samples = []
    group_values = defaultdict(list)
    host_cpu_limit = 100.0 * (os.cpu_count() or 1)

    for run in runs:
        run_id = run["run_id"]
        summary = run["summary"]
        rows = run["rows"]
        aggregate = run["aggregate"]
        sample_groups = {}
        for row in rows:
            sample_groups.setdefault(row["observed_at_unix_ms"], []).append(row)
        aggregate_by_key = {row["observed_at_unix_ms"]: row for row in aggregate}
        sample_keys = [row["observed_at_unix_ms"] for row in aggregate]
        first_key = sample_keys[0]
        false_node_pids = sorted(
            {
                row["process_id"]
                for row in rows
                if row.get("component") == "node_exporter"
                and len(process_runs[("node_exporter", row["process_id"])]) == 1
            },
            key=int,
        )
        false_node_set = set(false_node_pids)

        original_values = []
        initialization_only_values = []
        corrected_values = []
        first_sums = {"true_node": 0.0, "false_node": 0.0, "otelcol": 0.0, "other": 0.0}
        second_false_node = None

        for sample_index, key in enumerate(sample_keys):
            original_row = aggregate_by_key[key]
            original_cpu = number(original_row.get("cpu_percent"))
            if original_cpu is not None:
                original_values.append(original_cpu)
            elapsed = parse_elapsed(original_row.get("notes"))
            if original_cpu is not None and sample_index > 0 and original_cpu <= host_cpu_limit and not (elapsed is not None and elapsed < 0.5):
                initialization_only_values.append(original_cpu)

            corrected_cpu = None
            included_count = 0
            excluded_for_sample = []
            sample_false_sum = 0.0
            if sample_index > 0:
                total = 0.0
                has_value = False
                for row in sample_groups[key]:
                    component = row.get("component", "")
                    pid = row.get("process_id", "")
                    if component == "monitoring_aggregate":
                        continue
                    if component == "node_exporter" and pid in false_node_set:
                        excluded_for_sample.append(pid)
                        cpu = number(row.get("cpu_percent"))
                        if cpu is not None:
                            sample_false_sum += cpu
                        continue
                    cpu = number(row.get("cpu_percent"))
                    if cpu is None:
                        continue
                    total += cpu
                    included_count += 1
                    has_value = True
                if has_value:
                    corrected_cpu = total
                    corrected_values.append(total)
            if sample_index == 1:
                second_false_node = sample_false_sum

            corrected_samples.append(
                {
                    "run_id": run_id,
                    "baseline_id": summary.get("baseline_id", ""),
                    "workload_type": summary.get("workload_type", ""),
                    "sample_index": sample_index,
                    "observed_at_utc": original_row.get("observed_at_utc", ""),
                    "observed_at_unix_ms": key,
                    "original_aggregate_cpu_percent": rounded(original_cpu),
                    "corrected_cpu_percent": rounded(corrected_cpu),
                    "elapsed_s": rounded(elapsed),
                    "included_process_count": included_count,
                    "excluded_false_node_exporter_pids": ",".join(sorted(set(excluded_for_sample), key=int)),
                    "exclusion_reason": "sampler_initialization" if sample_index == 0 else "",
                }
            )

            if sample_index == 0:
                for row in sample_groups[key]:
                    component = row.get("component", "")
                    pid = row.get("process_id", "")
                    cpu = number(row.get("cpu_percent"))
                    if cpu is None:
                        continue
                    if component == "node_exporter" and pid in false_node_set:
                        first_sums["false_node"] += cpu
                    elif component == "node_exporter":
                        first_sums["true_node"] += cpu
                    elif component == "otelcol-contrib":
                        first_sums["otelcol"] += cpu
                    elif component != "monitoring_aggregate":
                        first_sums["other"] += cpu

        original_mean = mean(original_values)
        initialization_only_mean = mean(initialization_only_values)
        corrected_mean = mean(corrected_values)
        summary_mean = number(summary.get("monitoring_cpu_mean_percent"))
        correction = {
            "run_id": run_id,
            "baseline_id": summary.get("baseline_id", ""),
            "workload_type": summary.get("workload_type", ""),
            "repeat_index": int(run_id.rsplit("R", 1)[1]),
            "original_summary_cpu_mean_percent": rounded(summary_mean),
            "original_raw_aggregate_cpu_mean_percent": rounded(original_mean),
            "initialization_only_filtered_cpu_mean_percent": rounded(initialization_only_mean),
            "corrected_cpu_mean_percent": rounded(corrected_mean),
            "corrected_cpu_p95_percent": rounded(percentile(corrected_values, 95)),
            "summary_minus_corrected_pp": rounded(summary_mean - corrected_mean),
            "initialization_only_minus_corrected_pp": rounded(initialization_only_mean - corrected_mean),
            "original_aggregate_samples": len(original_values),
            "corrected_aggregate_samples": len(corrected_values),
            "excluded_initialization_samples": 1,
            "excluded_false_node_exporter_pids": ",".join(false_node_pids),
            "excluded_false_node_exporter_pid_count": len(false_node_pids),
            "raw_overhead_sha256_before": raw_before[run_id],
        }
        run_corrections.append(correction)
        group_values[(summary.get("baseline_id", ""), summary.get("workload_type", ""))].append(correction)

        second_cpu = number(aggregate[1].get("cpu_percent")) if len(aggregate) > 1 else None
        first_audit.append(
            {
                "run_id": run_id,
                "baseline_id": summary.get("baseline_id", ""),
                "workload_type": summary.get("workload_type", ""),
                "first_observed_at_utc": aggregate[0].get("observed_at_utc", ""),
                "run_start_utc": summary.get("start_utc", ""),
                "first_elapsed_s": rounded(parse_elapsed(aggregate[0].get("notes"))),
                "first_aggregate_cpu_percent": rounded(number(aggregate[0].get("cpu_percent"))),
                "first_retained_node_exporter_cpu_percent": rounded(first_sums["true_node"]),
                "first_excluded_node_exporter_cpu_percent": rounded(first_sums["false_node"]),
                "first_otelcol_cpu_percent": rounded(first_sums["otelcol"]),
                "first_other_component_cpu_percent": rounded(first_sums["other"]),
                "second_aggregate_cpu_percent": rounded(second_cpu),
                "second_excluded_node_exporter_cpu_percent": rounded(second_false_node),
                "excluded_false_node_exporter_pids": ",".join(false_node_pids),
            }
        )

    raw_after = {run["run_id"]: sha256_file(run["overhead_path"]) for run in runs}
    preservation = []
    for run in runs:
        run_id = run["run_id"]
        expected = run["checksums"].get("overhead.csv", "")
        preservation.append(
            {
                "run_id": run_id,
                "expected_sha256": expected,
                "sha256_before": raw_before[run_id],
                "sha256_after": raw_after[run_id],
                "matches_original_checksum": expected == raw_before[run_id],
                "unchanged_by_reprocessing": raw_before[run_id] == raw_after[run_id],
            }
        )
    if not all(row["matches_original_checksum"] and row["unchanged_by_reprocessing"] for row in preservation):
        raise SystemExit("Raw overhead checksum verification failed")

    group_statistics = []
    for (baseline, workload), corrections in sorted(group_values.items()):
        group_statistics.append(
            {
                "baseline_id": baseline,
                "workload_type": workload,
                "n": len(corrections),
                "original_summary_cpu_mean_percent": rounded(mean([number(row["original_summary_cpu_mean_percent"]) for row in corrections])),
                "initialization_only_filtered_cpu_mean_percent": rounded(mean([number(row["initialization_only_filtered_cpu_mean_percent"]) for row in corrections])),
                "corrected_cpu_mean_percent": rounded(mean([number(row["corrected_cpu_mean_percent"]) for row in corrections])),
                "corrected_cpu_median_percent": rounded(statistics.median([number(row["corrected_cpu_mean_percent"]) for row in corrections])),
                "first_sample_cpu_mean_percent": rounded(mean([number(row["first_aggregate_cpu_percent"]) for row in first_audit if row["baseline_id"] == baseline and row["workload_type"] == workload])),
            }
        )

    write_csv(OUTPUT_DIR / "run_cpu_correction.csv", list(run_corrections[0]), run_corrections)
    write_csv(OUTPUT_DIR / "first_sample_audit.csv", list(first_audit[0]), first_audit)
    write_csv(OUTPUT_DIR / "process_identity_audit.csv", list(process_audit[0]), process_audit)
    write_csv(OUTPUT_DIR / "corrected_aggregate_cpu.csv", list(corrected_samples[0]), corrected_samples)
    write_csv(OUTPUT_DIR / "group_cpu_statistics.csv", list(group_statistics[0]), group_statistics)
    write_csv(OUTPUT_DIR / "raw_preservation_audit.csv", list(preservation[0]), preservation)

    summary_means = [number(row["original_summary_cpu_mean_percent"]) for row in run_corrections]
    initialization_means = [number(row["initialization_only_filtered_cpu_mean_percent"]) for row in run_corrections]
    corrected_means = [number(row["corrected_cpu_mean_percent"]) for row in run_corrections]
    first_cpu = [number(row["first_aggregate_cpu_percent"]) for row in first_audit]
    summary = {
        "run_count": len(runs),
        "aggregate_sample_count": len(corrected_samples),
        "excluded_initialization_sample_count": len(runs),
        "excluded_single_run_node_exporter_identity_count": excluded_identity_count,
        "raw_checksums_preserved": True,
        "original_summary_cpu_mean_percent": {
            "mean": rounded(mean(summary_means)),
            "median": rounded(statistics.median(summary_means)),
            "min": rounded(min(summary_means)),
            "max": rounded(max(summary_means)),
        },
        "initialization_only_filtered_cpu_mean_percent": {
            "mean": rounded(mean(initialization_means)),
            "median": rounded(statistics.median(initialization_means)),
            "min": rounded(min(initialization_means)),
            "max": rounded(max(initialization_means)),
        },
        "corrected_cpu_mean_percent": {
            "mean": rounded(mean(corrected_means)),
            "median": rounded(statistics.median(corrected_means)),
            "min": rounded(min(corrected_means)),
            "max": rounded(max(corrected_means)),
        },
        "first_sample_cpu_percent": {
            "mean": rounded(mean(first_cpu)),
            "median": rounded(statistics.median(first_cpu)),
            "min": rounded(min(first_cpu)),
            "max": rounded(max(first_cpu)),
        },
        "first_sample_component_mean_cpu_percent": {
            "excluded_node_exporter_matches": rounded(mean([number(row["first_excluded_node_exporter_cpu_percent"]) for row in first_audit])),
            "retained_node_exporter": rounded(mean([number(row["first_retained_node_exporter_cpu_percent"]) for row in first_audit])),
            "otelcol_contrib": rounded(mean([number(row["first_otelcol_cpu_percent"]) for row in first_audit])),
            "other_components": rounded(mean([number(row["first_other_component_cpu_percent"]) for row in first_audit])),
        },
        "mean_summary_inflation_pp": rounded(mean([a - b for a, b in zip(summary_means, corrected_means)])),
        "mean_initialization_only_inflation_pp": rounded(mean([a - b for a, b in zip(initialization_means, corrected_means)])),
    }
    write_json(OUTPUT_DIR / "correction_summary.json", summary)
    manifest = {
        "artifact_type": "WATO_PHASE1_CPU_REPROCESSING",
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "experiment_root": str(EXPERIMENT_ROOT),
        "output_dir": str(OUTPUT_DIR),
        "run_count": len(runs),
        "source_script": str(Path(__file__).resolve()),
        "source_script_sha256": sha256_file(__file__),
        "source_code_sha256": {
            "experiment/overhead.py": sha256_file(ROOT / "experiment" / "overhead.py"),
            "experiment/runner.py": sha256_file(ROOT / "experiment" / "runner.py"),
            "scripts/wato_live_run.py": sha256_file(ROOT / "scripts" / "wato_live_run.py"),
        },
        "correction_rule": [
            "Exclude the first aggregate sample in every run because it was taken immediately after baseline initialization with a sub-millisecond denominator.",
            "For this historical matrix, exclude node_exporter rows whose PID occurs in only one run; these are the per-run orchestrator/workload processes falsely matched through --target node_exporter:9100.",
            "Retain cross-run node_exporter PIDs and all grafana, victoria-metrics-prod, and otelcol-contrib rows.",
            "Recompute aggregate CPU from retained per-process rows for each remaining timestamp; do not edit the original overhead.csv or run_summary files.",
        ],
        "limitations": [
            "Historical overhead.csv does not contain executable identity or cmdline evidence, so historical false-match classification uses cross-run PID persistence plus the known process invocation and lifetime evidence.",
            "Corrected values are derived estimates from existing raw measurements, not new independent measurements.",
            "Network counters remain host-wide and are not corrected by this artifact.",
        ],
        "outputs": [
            "run_cpu_correction.csv",
            "first_sample_audit.csv",
            "process_identity_audit.csv",
            "corrected_aggregate_cpu.csv",
            "group_cpu_statistics.csv",
            "raw_preservation_audit.csv",
            "correction_summary.json",
        ],
    }
    write_json(OUTPUT_DIR / "reprocessing_manifest.json", manifest)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
