import argparse
import csv
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiment"))

from ccto import CCTOConfig, CCTOController, features_from_samples, propose_collector_yaml, write_decision_log
from utils import ensure_dir, read_json, sha256_file, utc_iso, write_csv, write_json


DECISION_FIELDS = [
    "result_label",
    "measurement_status",
    "timestamp",
    "decision_index",
    "window_s",
    "sample_count",
    "missing_samples",
    "missing_sample_rate",
    "cpu_utilization_volatility",
    "spike_pressure",
    "chosen_interval_s",
    "previous_interval_s",
    "chosen_cost_samples_per_hour",
    "chosen_quality_proxy",
    "current_interval_cost_samples_per_hour",
    "current_interval_quality_proxy",
    "candidate_count",
    "reason_codes",
    "policy_checksum",
    "config_version",
    "rollback_status",
    "quality_proxy_validated",
]


def timestamp_ms(row):
    value = str(row.get("timestamp_unix_ms", "")).strip()
    if value.isdigit():
        return int(value)
    return None


def ordered_rows(rows):
    indexed = []
    for row in rows:
        timestamp = timestamp_ms(row)
        if timestamp is not None:
            indexed.append((timestamp, row))
    indexed.sort(key=lambda item: (item[0], str(item[1].get("series_id", "")), str(item[1].get("metric_name", ""))))
    return indexed


def fixed_windows(indexed_rows, window_s):
    if not indexed_rows:
        return []
    step_ms = int(round(float(window_s) * 1000.0))
    if step_ms <= 0:
        raise ValueError("window_s must be positive")
    start_ms = indexed_rows[0][0]
    end_ms = indexed_rows[-1][0]
    windows = []
    cursor = start_ms
    while cursor <= end_ms:
        window_rows = [row for timestamp, row in indexed_rows if cursor <= timestamp < cursor + step_ms]
        if window_rows:
            windows.append(window_rows)
        cursor += step_ms
    return windows


def flattened_decision(record, window_s):
    features = record.get("input_features", {})
    flat = dict(record)
    flat.pop("input_features", None)
    flat.pop("candidates", None)
    flat["measurement_status"] = "NOT_AN_EXPERIMENTAL_MEASUREMENT"
    flat["window_s"] = window_s
    flat["sample_count"] = features.get("sample_count", "")
    flat["missing_samples"] = features.get("missing_samples", "")
    flat["missing_sample_rate"] = features.get("missing_sample_rate", "")
    flat["cpu_utilization_volatility"] = features.get("cpu_utilization_volatility", "")
    flat["spike_pressure"] = features.get("spike_pressure", "")
    flat["candidate_count"] = len(record.get("candidates", []))
    flat["reason_codes"] = "|".join(record.get("reason_codes", []))
    return flat


def main():
    parser = argparse.ArgumentParser(description="REPLAY CCTO over raw_samples.csv; output is not an experimental measurement")
    parser.add_argument("--input", required=True)
    parser.add_argument("--policy", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--collector-config")
    parser.add_argument("--window-s", type=float)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    output_dir = Path(args.output_dir).resolve()
    if output_dir.exists() and any(output_dir.iterdir()) and not args.force:
        raise SystemExit("output directory is not empty: " + str(output_dir) + " (use --force to overwrite)")
    if output_dir.exists() and args.force:
        shutil.rmtree(output_dir)
    ensure_dir(output_dir)

    input_path = Path(args.input).resolve()
    policy_path = Path(args.policy).resolve()
    with input_path.open("r", newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    if not rows:
        raise SystemExit("input contains no rows: " + str(input_path))
    indexed = ordered_rows(rows)
    if not indexed:
        raise SystemExit("input contains no parseable timestamp_unix_ms rows: " + str(input_path))

    policy_payload = read_json(policy_path)
    config = CCTOConfig(policy_payload, config_path=policy_path)
    window_s = float(args.window_s) if args.window_s is not None else config.volatility_window_s
    if window_s <= 0:
        raise SystemExit("window_s must be positive")

    controller = CCTOController(config, initial_interval_s=policy_payload.get("configured_interval_s"))
    windows = fixed_windows(indexed, window_s)
    for window_rows in windows:
        features = features_from_samples(window_rows, window_s)
        timestamp = utc_iso(features["window_end_ms"] / 1000.0) if features["window_end_ms"] != "" else utc_iso()
        controller.observe(timestamp, features)
        controller.decide()

    decisions = controller.decision_log()
    for record in decisions:
        record["result_label"] = "REPLAY"
        record["measurement_status"] = "NOT_AN_EXPERIMENTAL_MEASUREMENT"

    write_decision_log(output_dir / "decision_log.jsonl", decisions)
    write_csv(
        output_dir / "decisions.csv",
        DECISION_FIELDS,
        [flattened_decision(record, window_s) for record in decisions],
    )

    summary = {
        "result_label": "REPLAY",
        "measurement_status": "NOT_AN_EXPERIMENTAL_MEASUREMENT",
        "quality_proxy_validated": False,
        "input_path": str(input_path),
        "input_sha256": sha256_file(input_path),
        "policy_path": str(policy_path),
        "policy_sha256": sha256_file(policy_path),
        "policy_checksum": config.checksum,
        "config_version": config.config_version,
        "window_s": window_s,
        "input_row_count": len(rows),
        "window_count": len(windows),
        "decision_count": len(decisions),
        "final_state": controller.state(),
        "notes": [
            "REPLAY output is a deterministic policy trace, not an experimental measurement.",
            "The quality proxy is not experimentally validated.",
            "Collector changes are staged proposals only and require human application.",
        ],
    }
    write_json(output_dir / "summary.json", summary)

    if args.collector_config:
        collector_path = Path(args.collector_config).resolve()
        proposed = propose_collector_yaml(collector_path.read_text(encoding="utf-8"), controller.state()["interval_s"])
        (output_dir / "proposed_collector.yaml").write_text(proposed, encoding="utf-8")
        summary["collector_config_path"] = str(collector_path)
        summary["collector_config_sha256"] = sha256_file(collector_path)
        summary["proposed_collector_path"] = str(output_dir / "proposed_collector.yaml")
        write_json(output_dir / "summary.json", summary)

    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
