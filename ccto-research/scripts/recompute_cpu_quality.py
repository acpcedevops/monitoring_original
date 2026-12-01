import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "experiment"))

from quality import derive_cpu_utilization, detection_intervals, event_detection_summary, read_csv_rows
from runner import MASTER_FIELDS, RAW_FIELDS, SUMMARY_FIELDS, master_from_summary
from utils import percentile, read_json, safe_float, write_csv, write_json


def cpu_stats(rows):
    values = [safe_float(row.get("sample_value"), None) for row in rows if row.get("metric_name") == "cpu_utilization"]
    values = [value for value in values if value is not None]
    if not values:
        return {}
    return {
        "n": len(values),
        "min": round(min(values), 6),
        "p50": percentile(values, 50),
        "p95": percentile(values, 95),
        "p99": percentile(values, 99),
        "max": round(max(values), 6),
    }


def recompute_run(run_dir, threshold, experiment_id):
    raw_path = run_dir / "raw_samples.csv"
    summary_path = run_dir / "run_summary.json"
    config_path = run_dir / "config_snapshot.json"
    if not raw_path.exists() or not summary_path.exists():
        return None
    rows = read_csv_rows(raw_path)
    rows = [
        row
        for row in rows
        if not (row.get("metric_name") == "cpu_utilization" and str(row.get("source_endpoint", "")).startswith("derived from node_cpu_seconds_total"))
    ]
    config = read_json(config_path) if config_path.exists() else {}
    config.setdefault("quality", {})["event_threshold"] = threshold
    if config_path.exists():
        write_json(config_path, config)
    target = config.get("target") or read_json(summary_path).get("target", "")
    derived = derive_cpu_utilization(rows, target)
    for row in derived:
        row["experiment_id"] = experiment_id
        row["run_id"] = run_dir.name
        row["scrape_interval_s"] = config.get("configured_interval_s", "")
    rows.extend(derived)
    write_csv(raw_path, RAW_FIELDS, rows)
    summary = read_json(summary_path)
    quality = config.get("quality", {})
    events = []
    event_path = run_dir / "events.csv"
    if event_path.exists():
        events = read_csv_rows(event_path)
    detector_rows = [row for row in rows if row.get("metric_name") == quality.get("event_metric", "cpu_utilization")]
    event_summary = {}
    if detector_rows and events:
        intervals = detection_intervals(
            detector_rows,
            quality.get("event_operator", ">="),
            threshold,
            float(quality.get("min_event_duration_s", 0)),
        )
        event_summary = event_detection_summary(
            events,
            intervals,
            set(quality.get("event_types", ["cpu_spike"])),
            float(quality.get("event_match_window_s", 30)),
        )
        summary["event_recall"] = event_summary.get("event_recall", "")
        summary["event_detection_delay_s"] = event_summary.get("event_detection_delay_s", "")
    notes = summary.get("notes", "")
    if isinstance(notes, str):
        try:
            notes = json.loads(notes) if notes else {}
        except json.JSONDecodeError:
            notes = {}
    notes["event_detection"] = event_summary
    notes["cpu_quality_recomputed"] = True
    summary["notes"] = json.dumps(notes, sort_keys=True)
    write_json(summary_path, summary)
    write_csv(run_dir / "run_summary.csv", SUMMARY_FIELDS, [summary])
    return {
        "run_id": run_dir.name,
        "experiment_id": experiment_id,
        "baseline_id": summary.get("baseline_id", ""),
        "workload_type": summary.get("workload_type", ""),
        "interval_s": summary.get("effective_interval_s", ""),
        "inclusion_status": summary.get("inclusion_status", ""),
        "cpu": cpu_stats(rows),
        "event_detection": event_summary,
        "summary": summary,
        "config": config,
    }


def update_master(results):
    master_path = ROOT / "results" / "processed" / "master_results.csv"
    rows = read_csv_rows(master_path)
    replacement = {}
    for result in results:
        row = master_from_summary(result["summary"], result["config"])
        replacement[result["run_id"]] = row
    for index, row in enumerate(rows):
        if row.get("run_id") in replacement:
            rows[index] = replacement[row["run_id"]]
    write_csv(master_path, MASTER_FIELDS, rows)


def main():
    parser = argparse.ArgumentParser(description="Recompute derived CPU utilization and event detection")
    parser.add_argument("--experiment-id", action="append", required=True)
    parser.add_argument("--threshold", type=float, required=True)
    args = parser.parse_args()
    results = []
    for experiment_id in args.experiment_id:
        root = ROOT / "results" / "raw" / experiment_id
        if not root.exists():
            continue
        for run_dir in sorted(path for path in root.iterdir() if path.is_dir()):
            result = recompute_run(run_dir, args.threshold, experiment_id)
            if result:
                results.append(result)
    update_master(results)
    aggregate = defaultdict(list)
    for result in results:
        if result["inclusion_status"] != "INCLUDED" or not result["cpu"]:
            continue
        aggregate[result["workload_type"]].append(result["cpu"])
    summary = {
        "threshold": args.threshold,
        "run_count": len(results),
        "included_count": sum(1 for result in results if result["inclusion_status"] == "INCLUDED"),
        "by_workload": {},
    }
    for workload_type, stats_list in sorted(aggregate.items()):
        summary["by_workload"][workload_type] = {
            "run_count": len(stats_list),
            "min": min(stats["min"] for stats in stats_list),
            "p50": round(sum(stats["p50"] for stats in stats_list) / len(stats_list), 6),
            "p95_max": max(stats["p95"] for stats in stats_list),
            "p99_max": max(stats["p99"] for stats in stats_list),
            "max": max(stats["max"] for stats in stats_list),
        }
    write_json(ROOT / "results" / "processed" / "cpu_quality_recheck.json", summary)
    print(json.dumps(summary, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
