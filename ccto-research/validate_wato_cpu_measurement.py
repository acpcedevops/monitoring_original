#!/usr/bin/env python3
import csv
import hashlib
import json
import os
import resource
import statistics
import subprocess
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKSPACE = ROOT.parent
sys.path.insert(0, str(ROOT / "experiment"))
sys.path.insert(0, str(ROOT / "scripts"))

from utils import ensure_dir, read_json, write_csv, write_json
from wato_live_run import OverheadMonitor

EXPERIMENT_ROOT = WORKSPACE / "research" / "evidence" / "new_wato_live_experiments" / "EXP-WATO-MATRIX-V1"
OUTPUT_DIR = EXPERIMENT_ROOT / "_validation" / "cpu_measurement_final_review"
COMPONENTS = ["otelcol-contrib", "victoria-metrics-prod", "grafana", "node_exporter"]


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


def elapsed(row):
    for item in row.get("notes", "").split(";"):
        if item.startswith("elapsed_s="):
            return number(item.split("=", 1)[1])
    return None


def epoch(iso):
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp()


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def rounded(value):
    return round(value, 9) if isinstance(value, float) else value


def historical_audit():
    runs = []
    for run_dir in sorted(EXPERIMENT_ROOT.glob("RUN-*")):
        if not (run_dir / "overhead.csv").exists():
            continue
        rows = read_csv_rows(run_dir / "overhead.csv")
        aggregate = [row for row in rows if row.get("component") == "monitoring_aggregate"]
        runs.append(
            {
                "run_dir": run_dir,
                "run_id": run_dir.name,
                "rows": rows,
                "aggregate": aggregate,
                "summary": read_json(run_dir / "run_summary.json"),
                "manifest": read_json(run_dir / "run_manifest.json"),
            }
        )
    if len(runs) != 75:
        raise SystemExit("Expected 75 runs; found " + str(len(runs)))

    process_runs = defaultdict(set)
    for run in runs:
        for row in run["rows"]:
            if row.get("component") != "monitoring_aggregate":
                process_runs[(row["component"], row["process_id"])].add(run["run_id"])

    original_means = []
    first_only_means = []
    corrected_means = []
    complete_case_means = []
    component_run_means = defaultdict(list)
    controller_candidate_means = []
    workload_candidate_means = []
    windows = []
    checksum_rows = []
    host_ceiling = 100.0 * (os.cpu_count() or 1)
    total_missing_selected = 0
    missing_by_component = defaultdict(int)
    included_counts = defaultdict(int)

    for run in runs:
        run_id = run["run_id"]
        rows = run["rows"]
        aggregate = run["aggregate"]
        summary = run["summary"]
        manifest = run["manifest"]
        groups = {}
        for row in rows:
            groups.setdefault(row["observed_at_unix_ms"], []).append(row)
        keys = [row["observed_at_unix_ms"] for row in aggregate]
        original = [number(row["cpu_percent"]) for row in aggregate if number(row["cpu_percent"]) is not None]
        first_only = [
            number(row["cpu_percent"])
            for index, row in enumerate(aggregate)
            if index > 0
            and number(row["cpu_percent"]) is not None
            and number(row["cpu_percent"]) <= host_ceiling
            and not (elapsed(row) is not None and elapsed(row) < 0.5)
        ]
        corrected = []
        complete_case = []
        component_values = defaultdict(list)
        role_values = defaultdict(list)
        missing_selected = 0
        false_pid_counts = Counter(
            row["process_id"]
            for row in rows
            if row.get("component") == "node_exporter"
            and len(process_runs[("node_exporter", row["process_id"])]) == 1
        )
        controller_candidate = max(false_pid_counts, key=false_pid_counts.get) if false_pid_counts else ""
        for index, key in enumerate(keys):
            if index == 0:
                continue
            values = []
            sample_missing = 0
            for row in groups[key]:
                component = row.get("component", "")
                pid = row.get("process_id", "")
                if component == "monitoring_aggregate":
                    continue
                false_node = component == "node_exporter" and len(process_runs[(component, pid)]) == 1
                cpu = number(row.get("cpu_percent"))
                if false_node:
                    if cpu is not None:
                        role = "controller_candidate" if pid == controller_candidate else "workload_candidate"
                        role_values[role].append(cpu)
                    continue
                if cpu is None:
                    missing_selected += 1
                    sample_missing += 1
                    missing_by_component[component] += 1
                else:
                    values.append(cpu)
                    component_values[component].append(cpu)
                    included_counts[component] += 1
            if values:
                corrected.append(sum(values))
                if sample_missing == 0:
                    complete_case.append(sum(values))
        total_missing_selected += missing_selected
        original_mean = statistics.mean(original)
        first_only_mean = statistics.mean(first_only)
        corrected_mean = statistics.mean(corrected)
        complete_case_mean = statistics.mean(complete_case)
        original_means.append(original_mean)
        first_only_means.append(first_only_mean)
        corrected_means.append(corrected_mean)
        complete_case_means.append(complete_case_mean)
        for component, values in component_values.items():
            component_run_means[component].append(statistics.mean(values))
        if role_values["controller_candidate"]:
            controller_candidate_means.append(statistics.mean(role_values["controller_candidate"]))
        if role_values["workload_candidate"]:
            workload_candidate_means.append(statistics.mean(role_values["workload_candidate"]))
        intervals = [elapsed(row) for row in aggregate[1:]]
        start = epoch(summary["start_utc"])
        end = epoch(summary["end_utc"])
        timestamps = [int(row["observed_at_unix_ms"]) / 1000.0 for row in aggregate]
        windows.append(
            {
                "run_id": run_id,
                "baseline_id": summary.get("baseline_id", ""),
                "workload_type": summary.get("workload_type", ""),
                "mode": manifest.get("mode", ""),
                "duration_s_manifest": manifest.get("duration_s", ""),
                "warmup_s": manifest.get("warmup_s", ""),
                "cooldown_s": manifest.get("cooldown_s", ""),
                "aggregate_samples": len(aggregate),
                "corrected_samples": len(corrected),
                "complete_case_corrected_samples": len(complete_case),
                "timestamps_strictly_increasing": all(b > a for a, b in zip(timestamps, timestamps[1:])),
                "first_minus_run_start_s": rounded(timestamps[0] - start),
                "last_minus_run_start_s": rounded(timestamps[-1] - start),
                "run_end_minus_last_s": rounded(end - timestamps[-1]),
                "run_duration_s": rounded(end - start),
                "post_first_elapsed_min_s": rounded(min(intervals)),
                "post_first_elapsed_max_s": rounded(max(intervals)),
                "post_first_intervals_valid": all(4.5 <= value <= 6.5 for value in intervals),
                "missing_selected_process_cpu_rows_after_first": missing_selected,
                "original_raw_mean_percent": rounded(original_mean),
                "first_only_mean_percent": rounded(first_only_mean),
                "corrected_mean_percent": rounded(corrected_mean),
                "complete_case_corrected_mean_percent": rounded(complete_case_mean),
                "available_process_minus_complete_case_pp": rounded(corrected_mean - complete_case_mean),
            }
        )
        checksums = read_json(run["run_dir"] / "checksums.json")
        for filename, expected in sorted(checksums.items()):
            path = run["run_dir"] / filename
            actual = sha256_file(path) if path.exists() else "MISSING"
            checksum_rows.append(
                {
                    "run_id": run_id,
                    "filename": filename,
                    "expected_sha256": expected,
                    "actual_sha256": actual,
                    "match": actual == expected,
                }
            )

    result = {
        "run_count": len(runs),
        "modes": sorted({run["manifest"].get("mode", "") for run in runs}),
        "duration_warmup_cooldown_configurations": sorted(
            {
                (
                    run["manifest"].get("duration_s"),
                    run["manifest"].get("warmup_s"),
                    run["manifest"].get("cooldown_s"),
                )
                for run in runs
            }
        ),
        "aggregate_samples_per_run": sorted({len(run["aggregate"]) for run in runs}),
        "all_timestamps_strictly_increasing": all(row["timestamps_strictly_increasing"] for row in windows),
        "all_post_first_intervals_valid": all(row["post_first_intervals_valid"] for row in windows),
        "post_first_elapsed_min_s": min(row["post_first_elapsed_min_s"] for row in windows),
        "post_first_elapsed_max_s": max(row["post_first_elapsed_max_s"] for row in windows),
        "original_mean_of_run_means_percent": rounded(statistics.mean(original_means)),
        "first_only_mean_of_run_means_percent": rounded(statistics.mean(first_only_means)),
        "corrected_mean_of_run_means_percent": rounded(statistics.mean(corrected_means)),
        "complete_case_corrected_mean_of_run_means_percent": rounded(statistics.mean(complete_case_means)),
        "complete_case_minus_available_process_pp": rounded(statistics.mean(complete_case_means) - statistics.mean(corrected_means)),
        "selected_component_mean_of_available_run_means_percent": {
            component: rounded(statistics.mean(values)) for component, values in sorted(component_run_means.items())
        },
        "controller_candidate_mean_of_run_means_percent": rounded(statistics.mean(controller_candidate_means)),
        "workload_candidate_mean_of_run_means_percent": rounded(statistics.mean(workload_candidate_means)),
        "original_checksum_entries": len(checksum_rows),
        "original_checksum_matches": sum(1 for row in checksum_rows if row["match"]),
        "all_original_checksums_match": all(row["match"] for row in checksum_rows),
        "missing_selected_process_cpu_rows_after_first": total_missing_selected,
        "missing_selected_process_cpu_rows_by_component": dict(sorted(missing_by_component.items())),
        "selected_process_cpu_observations_by_component": dict(sorted(included_counts.items())),
        "stable_node_exporter_pids": sorted(
            pid for (component, pid), run_ids in process_runs.items() if component == "node_exporter" and len(run_ids) > 1
        ),
        "single_run_node_exporter_pid_count": sum(
            1 for (component, pid), run_ids in process_runs.items() if component == "node_exporter" and len(run_ids) == 1
        ),
    }
    return result, windows, checksum_rows


def runtime_probe():
    monitor = OverheadMonitor(COMPONENTS, 1.0)
    code = "import os,sys,time\nend=time.monotonic()+float(sys.argv[1])\nx=0\nwhile time.monotonic()<end:\n x=(x+1)%1000000\nprint(os.times().user+os.times().system)\n"
    child_cpu_before = resource.getrusage(resource.RUSAGE_CHILDREN)
    monitor.start()
    started = time.monotonic()
    child = subprocess.Popen(
        ["python3", "-c", code, "3", "--target", "node_exporter:9100"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    stdout, stderr = child.communicate(timeout=10)
    time.sleep(max(0.0, 3.25 - (time.monotonic() - started)))
    rows = monitor.stop()
    child_cpu_after = resource.getrusage(resource.RUSAGE_CHILDREN)
    aggregate = [row for row in rows if row.get("component") == "monitoring_aggregate"]
    process_rows = [row for row in rows if row.get("component") != "monitoring_aggregate"]
    matched_pids = {int(row["process_id"]) for row in process_rows}
    intervals = [elapsed(row) for row in aggregate]
    child_cpu_seconds = (
        child_cpu_after.ru_utime
        + child_cpu_after.ru_stime
        - child_cpu_before.ru_utime
        - child_cpu_before.ru_stime
    )
    result = {
        "probe_type": "non_experimental_sampler_validation",
        "probe_started_utc": datetime.fromtimestamp(time.time() - (time.monotonic() - started), timezone.utc).isoformat(),
        "interval_s": 1.0,
        "aggregate_sample_count": len(aggregate),
        "first_sample_elapsed_s": rounded(intervals[0]) if intervals else None,
        "all_sample_intervals_at_least_0_5_s": bool(intervals) and all(value >= 0.5 for value in intervals),
        "first_sample_aggregate_cpu_percent": number(aggregate[0]["cpu_percent"]) if aggregate else None,
        "child_pid": child.pid,
        "validator_pid": os.getpid(),
        "child_returncode": child.returncode,
        "child_stdout": stdout.strip(),
        "child_stderr": stderr.strip(),
        "child_cpu_seconds_measured_from_rusage": rounded(child_cpu_seconds),
        "child_pid_absent_from_monitoring_processes": child.pid not in matched_pids,
        "validator_pid_absent_from_monitoring_processes": os.getpid() not in matched_pids,
        "observed_components": sorted({row["component"] for row in process_rows}),
        "observed_process_identities": sorted(
            {row["component"] + ":" + row["process_id"] for row in process_rows}
        ),
    }
    result["status"] = "PASS" if all(
        [
            result["aggregate_sample_count"] >= 2,
            result["all_sample_intervals_at_least_0_5_s"],
            result["child_cpu_seconds_measured_from_rusage"] >= 0.5,
            result["child_pid_absent_from_monitoring_processes"],
            result["validator_pid_absent_from_monitoring_processes"],
            result["child_returncode"] == 0,
        ]
    ) else "FAIL"
    return result, rows


def main():
    ensure_dir(OUTPUT_DIR)
    historical, windows, checksums = historical_audit()
    write_csv(OUTPUT_DIR / "timestamp_window_audit.csv", list(windows[0]), windows)
    write_csv(OUTPUT_DIR / "original_checksum_audit.csv", list(checksums[0]), checksums)
    write_json(OUTPUT_DIR / "historical_independent_check.json", historical)
    probe, probe_rows = runtime_probe()
    if probe_rows:
        write_csv(OUTPUT_DIR / "runtime_sampler_probe.csv", list(probe_rows[0]), probe_rows)
    write_json(OUTPUT_DIR / "runtime_sampler_probe.json", probe)
    expected = {
        "original_mean_of_run_means_percent": 117.711475,
        "first_only_mean_of_run_means_percent": 40.184018,
        "corrected_mean_of_run_means_percent": 1.447389,
    }
    historical["reproduction_tolerances"] = {
        key: abs(historical[key] - value) for key, value in expected.items()
    }
    historical["reproduction_pass"] = all(value < 0.00002 for value in historical["reproduction_tolerances"].values())
    historical["status"] = "PASS" if all(
        [
            historical["run_count"] == 75,
            historical["all_timestamps_strictly_increasing"],
            historical["all_post_first_intervals_valid"],
            historical["all_original_checksums_match"],
            historical["reproduction_pass"],
        ]
    ) else "FAIL"
    write_json(OUTPUT_DIR / "historical_independent_check.json", historical)
    combined = {
        "historical_status": historical["status"],
        "runtime_probe_status": probe["status"],
        "historical": historical,
        "runtime_probe": probe,
    }
    write_json(OUTPUT_DIR / "validation_summary.json", combined)
    print(json.dumps(combined, indent=2))
    if historical["status"] != "PASS" or probe["status"] != "PASS":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
