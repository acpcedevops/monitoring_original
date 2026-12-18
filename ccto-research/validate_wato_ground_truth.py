#!/usr/bin/env python3
import csv
import json
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKSPACE = ROOT.parent
sys.path.insert(0, str(ROOT / "experiment"))

from ground_truth import aggregate_metrics, attach_observed_peaks, evaluate_detections
from quality import detection_intervals
from utils import ensure_dir, read_json, utc_iso, write_csv, write_json

EXPERIMENT_ROOT = WORKSPACE / "research" / "evidence" / "new_wato_live_experiments" / "EXP-WATO-MATRIX-V1"
OUTPUT_DIR = EXPERIMENT_ROOT / "_validation" / "ground_truth"
PRIMARY_THRESHOLD = 80.0
PRIMARY_MATCH_WINDOW_S = 30.0
METRIC_FIELDS = [
    "tp_events",
    "fp_detection_intervals",
    "fn_events",
    "tn_negative_windows",
    "fp_negative_windows",
    "positive_events",
    "negative_windows",
    "detection_intervals",
    "duplicate_unmatched_detections_in_positive_windows",
    "recall",
    "precision",
    "false_positive_rate",
    "false_negative_rate",
    "detection_delay_mean_s",
    "detection_delay_median_s",
]


def read_csv_rows(path):
    with Path(path).open("r", newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def rounded(value):
    if isinstance(value, float):
        return round(value, 6)
    return value


def metric_row(result):
    return {field: rounded(result.get(field)) for field in METRIC_FIELDS}


def evaluate_run(run_dir, threshold=PRIMARY_THRESHOLD, match_window_s=PRIMARY_MATCH_WINDOW_S):
    events = read_csv_rows(run_dir / "events.csv")
    raw_rows = read_csv_rows(run_dir / "raw_samples.csv")
    cpu_rows = [row for row in raw_rows if row.get("metric_name") == "cpu_utilization"]
    enriched = attach_observed_peaks(
        events,
        cpu_rows,
        "workload-generator events.csv for start/end; observed peak from node_cpu_seconds_total-derived cpu_utilization",
    )
    intervals = detection_intervals(cpu_rows, ">=", threshold, 0.0)
    result = evaluate_detections(enriched, intervals, match_window_s)
    result["_delays"] = [record["delay_s"] for record in result["detection_records"] if record["classification"] == "TP"]
    return enriched, result


def add_identity(row, run, baseline, workload):
    return {
        "run_id": run,
        "baseline_id": baseline,
        "workload_type": workload,
        **row,
    }


def main():
    ensure_dir(OUTPUT_DIR)
    run_records = []
    internal_results = []
    event_output = []
    detection_output = []
    run_dirs = sorted(path for path in EXPERIMENT_ROOT.glob("RUN-*") if (path / "events.csv").exists())
    if len(run_dirs) != 75:
        raise SystemExit("Expected 75 runs; found " + str(len(run_dirs)))

    for run_dir in run_dirs:
        summary = read_json(run_dir / "run_summary.json")
        run_id = run_dir.name
        baseline = summary.get("baseline_id", "")
        workload = summary.get("workload_type", "")
        enriched, result = evaluate_run(run_dir)
        internal_results.append(result)
        run_record = add_identity(metric_row(result), run_id, baseline, workload)
        run_record["match_window_s"] = PRIMARY_MATCH_WINDOW_S
        run_record["cpu_threshold_percent"] = PRIMARY_THRESHOLD
        run_record["ground_truth_positive_peak_observations"] = sum(
            1 for event in enriched if event.get("quality_label") == "positive" and event.get("peak_observation_status") == "OBSERVED"
        )
        run_records.append(run_record)

        event_matches = {record["event_id"]: record for record in result["event_records"]}
        for event in enriched:
            match = event_matches.get(event.get("event_id", ""), {})
            row = add_identity(event, run_id, baseline, workload)
            row.update(
                {
                    "evaluation_classification": match.get("classification", ""),
                    "matched_detection_index": match.get("matched_detection_index", ""),
                    "detection_delay_s": rounded(match.get("detection_delay_s", "")),
                }
            )
            event_output.append(row)
        for detection in result["detection_records"]:
            row = add_identity(detection, run_id, baseline, workload)
            row["detection_start_utc"] = utc_iso(row.pop("detection_start_s"))
            row["detection_end_utc"] = utc_iso(row.pop("detection_end_s"))
            detection_output.append(row)

    grouped_internal = defaultdict(list)
    for run_dir, result in zip(run_dirs, internal_results):
        summary = read_json(run_dir / "run_summary.json")
        grouped_internal[(summary.get("baseline_id", ""), summary.get("workload_type", ""))].append(result)
    group_records = []
    for (baseline, workload), results in sorted(grouped_internal.items()):
        row = {"baseline_id": baseline, "workload_type": workload, "run_count": len(results)}
        row.update(metric_row(aggregate_metrics(results)))
        group_records.append(row)

    overall = aggregate_metrics(internal_results)
    sensitivity = []
    for threshold in [60.0, 70.0, 80.0, 90.0]:
        results = []
        by_baseline = defaultdict(list)
        for run_dir in run_dirs:
            summary = read_json(run_dir / "run_summary.json")
            _, result = evaluate_run(run_dir, threshold, PRIMARY_MATCH_WINDOW_S)
            results.append(result)
            by_baseline[summary.get("baseline_id", "")].append(result)
        row = {
            "analysis": "cpu_threshold",
            "cpu_threshold_percent": threshold,
            "match_window_s": PRIMARY_MATCH_WINDOW_S,
            "baseline_id": "ALL",
        }
        row.update(metric_row(aggregate_metrics(results)))
        sensitivity.append(row)
        for baseline, baseline_results in sorted(by_baseline.items()):
            row = {
                "analysis": "cpu_threshold",
                "cpu_threshold_percent": threshold,
                "match_window_s": PRIMARY_MATCH_WINDOW_S,
                "baseline_id": baseline,
            }
            row.update(metric_row(aggregate_metrics(baseline_results)))
            sensitivity.append(row)
    for match_window in [0.0, 15.0, 30.0, 60.0]:
        results = [evaluate_run(run_dir, PRIMARY_THRESHOLD, match_window)[1] for run_dir in run_dirs]
        row = {
            "analysis": "match_window",
            "cpu_threshold_percent": PRIMARY_THRESHOLD,
            "match_window_s": match_window,
            "baseline_id": "ALL",
        }
        row.update(metric_row(aggregate_metrics(results)))
        sensitivity.append(row)

    write_csv(OUTPUT_DIR / "ground_truth_run_metrics.csv", list(run_records[0]), run_records)
    write_csv(OUTPUT_DIR / "ground_truth_group_metrics.csv", list(group_records[0]), group_records)
    write_csv(OUTPUT_DIR / "ground_truth_events.csv", list(event_output[0]), event_output)
    if detection_output:
        write_csv(OUTPUT_DIR / "ground_truth_detection_intervals.csv", list(detection_output[0]), detection_output)
    write_csv(OUTPUT_DIR / "ground_truth_sensitivity.csv", list(sensitivity[0]), sensitivity)

    summary = {
        "artifact_type": "WATO_INDEPENDENT_GROUND_TRUTH",
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "run_count": len(run_dirs),
        "primary_detector": "cpu_utilization derived independently of WATO decisions from node_cpu_seconds_total rates",
        "primary_threshold_percent": PRIMARY_THRESHOLD,
        "event_matching": "Detection onset must be at or after actual event start and no later than event end plus 30 seconds; one-to-one matching",
        "negative_windows": "Only explicit quality_label=negative workload-generator event-log windows",
        "precision_definition": "TP matched events / (TP matched events + unmatched detection intervals)",
        "fpr_definition": "False-positive negative windows / all explicit negative windows",
        "delay_definition": "Matched detection onset minus actual workload event start",
        "peak_definition": "Maximum observed cpu_utilization timestamp inside the workload event window; observed telemetry peak, not an unobserved exact peak",
        "overall": metric_row(overall),
        "positive_peak_observations": sum(
            1 for event in event_output if event.get("quality_label") == "positive" and event.get("peak_observation_status") == "OBSERVED"
        ),
        "positive_events": sum(1 for event in event_output if event.get("quality_label") == "positive"),
        "negative_event_windows": sum(1 for event in event_output if event.get("quality_label") == "negative"),
        "historical_synthetic_marker_results_modified": False,
        "outputs": [
            "ground_truth_run_metrics.csv",
            "ground_truth_group_metrics.csv",
            "ground_truth_events.csv",
            "ground_truth_detection_intervals.csv",
            "ground_truth_sensitivity.csv",
        ],
    }
    write_json(OUTPUT_DIR / "ground_truth_summary.json", summary)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
