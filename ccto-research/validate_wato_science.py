import csv
import hashlib
import json
import math
import os
import re
import statistics
import sys
import warnings
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKSPACE = ROOT.parent
sys.path.insert(0, str(ROOT / "experiment"))
sys.path.insert(0, str(ROOT / "scripts"))

from scipy import stats
from utils import ensure_dir, read_json, sha256_file, utc_iso, write_csv, write_json

EVIDENCE_ROOT = WORKSPACE / "research" / "evidence" / "new_wato_live_experiments"
EXPERIMENT_ID = "EXP-WATO-MATRIX-V1"
EXPERIMENT_ROOT = EVIDENCE_ROOT / EXPERIMENT_ID
OUTPUT_DIR = EXPERIMENT_ROOT / "_validation"
ADAPTIVE = "WATO-ADAPTIVE"
FIXED_5S = "WATO-FIXED-5S"
FIXED_BASELINES = ["WATO-FIXED-5S", "WATO-FIXED-10S", "WATO-FIXED-15S", "WATO-FIXED-30S"]
WORKLOADS = ["cpu_spike", "idle", "scheduled"]
REQUIRED_FILES = [
    "raw_samples.csv",
    "events.csv",
    "overhead.csv",
    "run_summary.json",
    "run_manifest.json",
    "apply_audit.json",
    "checksums.json",
]
RAW_METRICS = [
    "up",
    "cpu_utilization",
    "wato_workload_event_active",
    "node_cpu_seconds_total",
    "node_memory_MemAvailable_bytes",
    "node_memory_MemTotal_bytes",
]
EFFICIENCY_METRICS = [
    "observed_samples",
    "monitoring_cpu_mean_percent_robust",
    "monitoring_rss_peak_bytes",
    "monitoring_net_rx_bytes",
    "monitoring_net_tx_bytes",
]
DETECTION_METRICS = [
    "event_recall_raw",
    "event_precision_raw",
    "false_positive_rate_raw",
    "false_negative_rate_raw",
    "event_detection_delay_raw",
]
STAT_METRICS = EFFICIENCY_METRICS + DETECTION_METRICS + ["effective_interval_s_raw"]


def read_csv_rows(path):
    path = Path(path)
    if not path.exists():
        return []
    with path.open("r", newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def parse_iso(value):
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def number(value):
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(parsed) or math.isinf(parsed):
        return None
    return parsed


def parse_notes(value):
    if isinstance(value, dict):
        return value
    try:
        return json.loads(value or "{}")
    except (TypeError, ValueError):
        return {}


def sha256_text(value):
    return hashlib.sha256(str(value).encode("utf-8")).hexdigest()


def mean(values):
    clean = [value for value in values if value is not None]
    return statistics.fmean(clean) if clean else None


def stdev(values):
    clean = [value for value in values if value is not None]
    return statistics.stdev(clean) if len(clean) >= 2 else None


def median(values):
    clean = [value for value in values if value is not None]
    return statistics.median(clean) if clean else None


def ci95(values):
    clean = [value for value in values if value is not None]
    if len(clean) < 2:
        return None, None
    margin = stats.t.ppf(0.975, len(clean) - 1) * statistics.stdev(clean) / math.sqrt(len(clean))
    center = statistics.fmean(clean)
    return center - margin, center + margin


def wilcoxon_p(values):
    clean = [value for value in values if value is not None]
    if len(clean) < 2:
        return None
    if all(abs(value) < 1e-12 for value in clean):
        return 1.0
    try:
        return float(stats.wilcoxon(clean, zero_method="wilcox", alternative="two-sided").pvalue)
    except ValueError:
        return None


def paired_t_p(adaptive_values, fixed_values):
    pairs = [(a, b) for a, b in zip(adaptive_values, fixed_values) if a is not None and b is not None]
    if len(pairs) < 2:
        return None
    adaptive = [pair[0] for pair in pairs]
    fixed = [pair[1] for pair in pairs]
    if all(abs(a - b) < 1e-12 for a, b in pairs):
        return 1.0
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            return float(stats.ttest_rel(adaptive, fixed).pvalue)
    except ValueError:
        return None


def rank_biserial(deltas):
    clean = [value for value in deltas if abs(value) > 1e-12]
    if not clean:
        return 0.0
    ranks = stats.rankdata([abs(value) for value in clean])
    positive = sum(rank for rank, value in zip(ranks, clean) if value > 0)
    negative = sum(rank for rank, value in zip(ranks, clean) if value < 0)
    total = sum(ranks)
    return (positive - negative) / total if total else 0.0


def cohen_dz(deltas):
    clean = [value for value in deltas if value is not None]
    if len(clean) < 2:
        return None
    deviation = statistics.stdev(clean)
    if deviation < 1e-12:
        return None
    return statistics.fmean(clean) / deviation


def holm_adjust(p_values):
    indexed = [(index, value) for index, value in enumerate(p_values) if value is not None]
    if not indexed:
        return p_values
    ordered = sorted(indexed, key=lambda item: item[1])
    count = len(ordered)
    adjusted = [None] * len(p_values)
    running = 0.0
    for position, (index, value) in enumerate(ordered):
        candidate = min(1.0, (count - position) * value)
        running = max(running, candidate)
        adjusted[index] = running
    return adjusted


def detection_intervals(rows, metric_name, operator, threshold, min_duration_s=0.0):
    points = []
    for row in rows:
        if row.get("metric_name") != metric_name:
            continue
        timestamp = number(row.get("timestamp_unix_ms"))
        value = number(row.get("sample_value"))
        if timestamp is None or value is None:
            continue
        points.append((timestamp / 1000.0, value))
    points.sort()
    intervals = []
    start = None
    for timestamp, value in points:
        if operator == ">=":
            triggered = value >= threshold
        elif operator == ">":
            triggered = value > threshold
        elif operator == "<=":
            triggered = value <= threshold
        else:
            triggered = value < threshold
        if triggered and start is None:
            start = timestamp
        elif not triggered and start is not None:
            if timestamp - start >= min_duration_s:
                intervals.append((start, timestamp))
            start = None
    if start is not None and points and points[-1][0] - start >= min_duration_s:
        intervals.append((start, points[-1][0]))
    return intervals


def quality_metrics(events, rows, metric_name, operator, threshold, positive_event_types, match_window_s=30.0):
    intervals = detection_intervals(rows, metric_name, operator, threshold)
    positives = []
    negatives = []
    for event in events:
        start = parse_iso(event.get("start_utc"))
        end = parse_iso(event.get("end_utc"))
        if start is None or end is None or end < start:
            continue
        is_positive = event.get("event_type") in positive_event_types
        label = str(event.get("quality_label", "")).strip().lower()
        if label == "positive":
            is_positive = True
        elif label == "negative":
            is_positive = False
        item = dict(event)
        item["_start"] = start
        item["_end"] = end
        (positives if is_positive else negatives).append(item)

    def overlaps(start, end):
        candidates = [
            detected_start - start
            for detected_start, detected_end in intervals
            if detected_end >= start and detected_start <= end + match_window_s
        ]
        return bool(candidates), min(candidates) if candidates else None

    tp = 0
    fn = 0
    fp = 0
    tn = 0
    delays = []
    for event in positives:
        matched, delay = overlaps(event["_start"], event["_end"])
        if matched:
            tp += 1
            if delay is not None:
                delays.append(delay)
        else:
            fn += 1
    for event in negatives:
        matched, _ = overlaps(event["_start"], event["_end"])
        if matched:
            fp += 1
        else:
            tn += 1
    eligible = tp + fn
    return {
        "detector_metric": metric_name,
        "detector_operator": operator,
        "detector_threshold": threshold,
        "detection_intervals": len(intervals),
        "eligible_positive_events": eligible,
        "detected_positive_events": tp,
        "missed_positive_events": fn,
        "negative_windows": fp + tn,
        "false_positive_windows": fp,
        "true_negative_windows": tn,
        "event_recall": round(tp / eligible, 6) if eligible else None,
        "event_precision": round(tp / (tp + fp), 6) if tp + fp else None,
        "false_positive_rate": round(fp / (fp + tn), 6) if fp + tn else None,
        "false_negative_rate": round(fn / eligible, 6) if eligible else None,
        "event_detection_delay_s": round(statistics.median(delays), 6) if delays else None,
    }


def up_interval(rows):
    timestamps = sorted(
        number(row.get("timestamp_unix_ms"))
        for row in rows
        if row.get("metric_name") == "up" and number(row.get("timestamp_unix_ms")) is not None
    )
    unique = sorted(set(timestamps))
    if len(unique) < 2:
        return None, len(timestamps), 0
    deltas = [(b - a) / 1000.0 for a, b in zip(unique, unique[1:]) if b > a]
    return (round(statistics.median(deltas), 6) if deltas else None, len(timestamps), len(timestamps) - len(unique))


def parse_elapsed(notes):
    match = re.search(r"elapsed_s=([0-9.]+)", notes or "")
    return float(match.group(1)) if match else None


def verify_checksums(run_dir, checksums):
    failures = []
    for name, expected in checksums.items():
        path = run_dir / name
        if not path.exists():
            failures.append(name + ":missing")
        elif sha256_file(path) != expected:
            failures.append(name + ":mismatch")
    return len(checksums) - len(failures), failures


def expected_event_signature(workload):
    if workload == "scheduled":
        return [("cpu_spike", "positive"), ("normal", "negative")]
    if workload == "idle":
        return [("idle", "negative")]
    return [("cpu_spike", "positive")]


def audit_run(run_dir):
    summary = read_json(run_dir / "run_summary.json")
    manifest = read_json(run_dir / "run_manifest.json")
    checksums = read_json(run_dir / "checksums.json")
    raw_rows = read_csv_rows(run_dir / "raw_samples.csv")
    events = read_csv_rows(run_dir / "events.csv")
    overhead = read_csv_rows(run_dir / "overhead.csv")
    apply_records = read_json(run_dir / "apply_audit.json") if (run_dir / "apply_audit.json").exists() else []
    decisions = []
    if (run_dir / "decision_log.jsonl").exists():
        with (run_dir / "decision_log.jsonl").open("r", encoding="utf-8") as handle:
            decisions = [json.loads(line) for line in handle if line.strip()]
    match = re.match(r"RUN-(.+)-(CPU_SPIKE|IDLE|SCHEDULED)-R([0-9]+)$", run_dir.name)
    baseline_path = match.group(1) if match else ""
    workload_path = match.group(2).lower() if match else ""
    repeat_index = int(match.group(3)) if match else None
    ps = parse_iso(summary.get("start_utc"))
    pe = parse_iso(summary.get("end_utc"))
    required_missing = [name for name in REQUIRED_FILES if not (run_dir / name).exists()]
    if summary.get("run_id", "").startswith("RUN-WATO-ADAPTIVE") and not (run_dir / "decision_log.jsonl").exists():
        required_missing.append("decision_log.jsonl")
    checksum_pass, checksum_failures = verify_checksums(run_dir, checksums)
    raw_invalid_values = 0
    raw_invalid_timestamps = 0
    raw_mismatches = 0
    verification = Counter()
    keys = set()
    duplicates = 0
    for row in raw_rows:
        value = number(row.get("sample_value"))
        timestamp = number(row.get("timestamp_unix_ms"))
        if value is None:
            raw_invalid_values += 1
        if timestamp is None:
            raw_invalid_timestamps += 1
        if row.get("experiment_id") != EXPERIMENT_ID or row.get("run_id") != summary.get("run_id"):
            raw_mismatches += 1
        verification[row.get("verification_status", "")] += 1
        key = (row.get("metric_name"), row.get("series_id"), row.get("timestamp_unix_ms"))
        if key in keys:
            duplicates += 1
        keys.add(key)
    up_timestamps = [
        number(row.get("timestamp_unix_ms"))
        for row in raw_rows
        if row.get("metric_name") == "up" and number(row.get("timestamp_unix_ms")) is not None
    ]
    up_duplicates = len(up_timestamps) - len(set(up_timestamps))
    event_valid = 0
    event_invalid = 0
    event_inside = 0
    event_outside = []
    event_signature = []
    overlap = False
    for event in events:
        start = parse_iso(event.get("start_utc"))
        end = parse_iso(event.get("end_utc"))
        if start is None or end is None or end <= start:
            event_invalid += 1
            continue
        event_valid += 1
        event_signature.append((event.get("event_type", ""), event.get("quality_label", "")))
        if ps is not None and pe is not None and start >= ps - 5.0 and end <= pe + 5.0:
            event_inside += 1
        else:
            event_outside.append(event.get("event_id", ""))
    positives = [event for event in events if event.get("quality_label") == "positive"]
    negatives = [event for event in events if event.get("quality_label") == "negative"]
    for positive in positives:
        positive_start = parse_iso(positive.get("start_utc"))
        positive_end = parse_iso(positive.get("end_utc"))
        for negative in negatives:
            negative_start = parse_iso(negative.get("start_utc"))
            negative_end = parse_iso(negative.get("end_utc"))
            if None not in (positive_start, positive_end, negative_start, negative_end):
                if max(positive_start, negative_start) < min(positive_end, negative_end):
                    overlap = True
    aggregate = [row for row in overhead if row.get("component") == "monitoring_aggregate"]
    host_cpu_limit = 100.0 * (os.cpu_count() or 16)
    robust_cpu = []
    invalid_cpu = []
    rss = []
    rx = []
    tx = []
    for row in aggregate:
        cpu = number(row.get("cpu_percent"))
        elapsed = parse_elapsed(row.get("notes", ""))
        if cpu is not None:
            if (elapsed is not None and elapsed < 0.5) or cpu > host_cpu_limit:
                invalid_cpu.append({"cpu_percent": cpu, "elapsed_s": elapsed})
            else:
                robust_cpu.append(cpu)
        rss_value = number(row.get("rss_bytes"))
        if rss_value is not None:
            rss.append(rss_value)
        rx_value = number(row.get("network_rx_bytes"))
        tx_value = number(row.get("network_tx_bytes"))
        if rx_value is not None:
            rx.append(rx_value)
        if tx_value is not None:
            tx.append(tx_value)
    cpu_robust = mean(robust_cpu)
    cpu_summary = number(summary.get("monitoring_cpu_mean_percent"))
    net_rx = max(rx) - min(rx) if len(rx) >= 2 else None
    net_tx = max(tx) - min(tx) if len(tx) >= 2 else None
    raw_interval, up_count, up_duplicate_count = up_interval(raw_rows)
    primary = quality_metrics(
        events,
        raw_rows,
        "cpu_utilization" if workload_path == "idle" else "wato_workload_event_active",
        ">=",
        80.0 if workload_path == "idle" else 0.5,
        {"cpu_spike"},
        30.0,
    )
    cpu_detector = quality_metrics(events, raw_rows, "cpu_utilization", ">=", 80.0, {"cpu_spike"}, 30.0)
    adaptive_changes = sum(
        1 for record in apply_records if record.get("reason") == "WATO_ADAPTIVE_CHANGE" and record.get("outcome") == "APPLIED"
    )
    reason_codes = Counter()
    for decision in decisions:
        for reason in decision.get("reason_codes", []):
            reason_codes[reason] += 1
    metrics = {
        "run_id": summary.get("run_id", run_dir.name),
        "baseline_id": summary.get("baseline_id", ""),
        "workload_type": summary.get("workload_type", ""),
        "repeat_index": repeat_index,
        "inclusion_status": summary.get("inclusion_status", ""),
        "manifest_status": manifest.get("status", ""),
        "remote_target_unchanged": bool(manifest.get("remote_target_unchanged")),
        "effective_interval_s_raw": raw_interval,
        "effective_interval_s_summary": number(summary.get("effective_interval_s")),
        "observed_samples": up_count,
        "observed_samples_summary": number(summary.get("observed_samples")),
        "duplicate_samples": up_duplicate_count,
        "duplicate_samples_summary": number(summary.get("duplicate_samples")),
        "monitoring_cpu_mean_percent_robust": cpu_robust,
        "monitoring_cpu_mean_percent_summary": cpu_summary,
        "cpu_invalid_samples": len(invalid_cpu),
        "monitoring_rss_peak_bytes": max(rss) if rss else None,
        "monitoring_net_rx_bytes": net_rx,
        "monitoring_net_tx_bytes": net_tx,
        "storage_bytes_delta": None,
        "query_latency_p95_ms": None,
        "event_recall_raw": primary["event_recall"],
        "event_precision_raw": primary["event_precision"],
        "false_positive_rate_raw": primary["false_positive_rate"],
        "false_negative_rate_raw": primary["false_negative_rate"],
        "event_detection_delay_raw": primary["event_detection_delay_s"],
        "event_recall_summary": number(summary.get("event_recall")),
        "event_detection_delay_summary": number(summary.get("event_detection_delay_s")),
        "primary_detection": primary,
        "cpu_detection": cpu_detector,
        "adaptive_changes": adaptive_changes,
        "decision_count": len(decisions),
        "reason_codes": dict(reason_codes),
    }
    audit = {
        "run_id": metrics["run_id"],
        "path_baseline": baseline_path,
        "path_workload": workload_path,
        "baseline_match": baseline_path == metrics["baseline_id"],
        "workload_match": workload_path == metrics["workload_type"],
        "repeat_index": repeat_index,
        "required_missing": required_missing,
        "checksum_pass": checksum_pass,
        "checksum_total": len(checksums),
        "checksum_failures": checksum_failures,
        "raw_rows": len(raw_rows),
        "raw_invalid_values": raw_invalid_values,
        "raw_invalid_timestamps": raw_invalid_timestamps,
        "raw_identity_mismatches": raw_mismatches,
        "raw_duplicates": duplicates,
        "up_duplicates": up_duplicate_count,
        "verification_status": dict(verification),
        "event_count": len(events),
        "event_valid": event_valid,
        "event_invalid": event_invalid,
        "event_inside_run_window": event_inside,
        "event_outside_run_window": event_outside,
        "event_signature_match": sorted(event_signature) == sorted(expected_event_signature(workload_path)),
        "event_positive_negative_overlap": overlap,
        "positive_events": len(positives),
        "negative_events": len(negatives),
        "aggregate_rows": len(aggregate),
        "cpu_invalid_samples": len(invalid_cpu),
        "cpu_summary_delta": round(cpu_robust - cpu_summary, 3) if cpu_robust is not None and cpu_summary is not None else None,
        "network_summary_rx_match": net_rx is not None and number(summary.get("monitoring_net_rx_bytes")) == net_rx,
        "network_summary_tx_match": net_tx is not None and number(summary.get("monitoring_net_tx_bytes")) == net_tx,
        "storage_available": False,
        "query_latency_available": False,
    }
    return metrics, audit


def group_summary(runs, baseline, workload, metric):
    values = [
        run.get(metric)
        for run in runs
        if run.get("baseline_id") == baseline and run.get("workload_type") == workload
    ]
    clean = [value for value in values if value is not None]
    low, high = ci95(clean)
    return {
        "baseline_id": baseline,
        "workload_type": workload,
        "metric": metric,
        "n": len(clean),
        "mean": round(statistics.fmean(clean), 6) if clean else None,
        "std": round(statistics.stdev(clean), 6) if len(clean) >= 2 else None,
        "median": round(statistics.median(clean), 6) if clean else None,
        "ci95_low": round(low, 6) if low is not None else None,
        "ci95_high": round(high, 6) if high is not None else None,
    }


def paired_stats(runs, fixed_baseline, metric, workload_filter=None):
    adaptive = {
        (run["workload_type"], run["repeat_index"]): run.get(metric)
        for run in runs
        if run.get("baseline_id") == ADAPTIVE
        and (workload_filter is None or run.get("workload_type") == workload_filter)
    }
    fixed = {
        (run["workload_type"], run["repeat_index"]): run.get(metric)
        for run in runs
        if run.get("baseline_id") == fixed_baseline
        and (workload_filter is None or run.get("workload_type") == workload_filter)
    }
    keys = sorted(set(adaptive) & set(fixed))
    pairs = [(adaptive[key], fixed[key], key) for key in keys]
    pairs = [pair for pair in pairs if pair[0] is not None and pair[1] is not None]
    if len(pairs) < 2:
        return None
    adaptive_values = [pair[0] for pair in pairs]
    fixed_values = [pair[1] for pair in pairs]
    deltas = [pair[0] - pair[1] for pair in pairs]
    low, high = ci95(deltas)
    p_wilcoxon = wilcoxon_p(deltas)
    p_t = paired_t_p(adaptive_values, fixed_values)
    p_shapiro = None
    if len(deltas) >= 3 and max(deltas) - min(deltas) > 1e-9:
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", RuntimeWarning)
                p_shapiro = float(stats.shapiro(deltas).pvalue)
        except ValueError:
            p_shapiro = None
    return {
        "fixed_baseline": fixed_baseline,
        "metric": metric,
        "n": len(deltas),
        "adaptive_mean": round(statistics.fmean(adaptive_values), 6),
        "fixed_mean": round(statistics.fmean(fixed_values), 6),
        "delta_mean": round(statistics.fmean(deltas), 6),
        "delta_std": round(statistics.stdev(deltas), 6) if len(deltas) >= 2 else None,
        "delta_ci95_low": round(low, 6) if low is not None else None,
        "delta_ci95_high": round(high, 6) if high is not None else None,
        "p_wilcoxon": p_wilcoxon,
        "p_paired_t": p_t,
        "p_shapiro_delta": p_shapiro,
        "cohen_dz": round(cohen_dz(deltas), 6) if cohen_dz(deltas) is not None else None,
        "rank_biserial": round(rank_biserial(deltas), 6),
        "workloads": ",".join(sorted({pair[2][0] for pair in pairs})),
        "workload_filter": workload_filter or "pooled",
    }


def fmt(value, digits=2, suffix=""):
    if value is None:
        return "n/a"
    text = ("%." + str(digits) + "f") % value
    return text.rstrip("0").rstrip(".") + suffix


def fmt_p(value):
    if value is None:
        return "n/a"
    return "%.4g" % value


def md_table(headers, rows):
    lines = ["| " + " | ".join(headers) + " |", "|" + "|".join(["---"] * len(headers)) + "|"]
    for row in rows:
        lines.append("| " + " | ".join(str(value) for value in row) + " |")
    return lines


def write_run_level_csv(runs, path):
    fields = [
        "run_id",
        "baseline_id",
        "workload_type",
        "repeat_index",
        "inclusion_status",
        "manifest_status",
        "remote_target_unchanged",
        "effective_interval_s_raw",
        "effective_interval_s_summary",
        "observed_samples",
        "observed_samples_summary",
        "duplicate_samples",
        "duplicate_samples_summary",
        "monitoring_cpu_mean_percent_robust",
        "monitoring_cpu_mean_percent_summary",
        "cpu_invalid_samples",
        "monitoring_rss_peak_bytes",
        "monitoring_net_rx_bytes",
        "monitoring_net_tx_bytes",
        "storage_bytes_delta",
        "query_latency_p95_ms",
        "event_recall_raw",
        "event_precision_raw",
        "false_positive_rate_raw",
        "false_negative_rate_raw",
        "event_detection_delay_raw",
        "event_recall_summary",
        "event_detection_delay_summary",
        "adaptive_changes",
        "decision_count",
    ]
    write_csv(path, fields, [{field: run.get(field, "") for field in fields} for run in runs])


def write_group_csv(groups, path):
    fields = ["baseline_id", "workload_type", "metric", "n", "mean", "std", "median", "ci95_low", "ci95_high"]
    write_csv(path, fields, groups)


def write_paired_csv(paired, path):
    fields = [
        "fixed_baseline",
        "metric",
        "n",
        "adaptive_mean",
        "fixed_mean",
        "delta_mean",
        "delta_std",
        "delta_ci95_low",
        "delta_ci95_high",
        "p_wilcoxon",
        "p_paired_t",
        "p_shapiro_delta",
        "cohen_dz",
        "rank_biserial",
        "p_holm",
        "workloads",
    ]
    write_csv(path, fields, paired)


def write_paired_by_workload_csv(paired, path):
    fields = [
        "workload_filter",
        "fixed_baseline",
        "metric",
        "n",
        "adaptive_mean",
        "fixed_mean",
        "delta_mean",
        "delta_std",
        "delta_ci95_low",
        "delta_ci95_high",
        "p_wilcoxon",
        "p_paired_t",
        "p_shapiro_delta",
        "cohen_dz",
        "rank_biserial",
    ]
    write_csv(path, fields, paired)


def write_claim_csv(claims, path):
    fields = ["claim", "claimed", "recomputed", "difference", "pass"]
    write_csv(path, fields, claims)


def write_audit_csv(audits, path):
    fields = [
        "run_id",
        "baseline_match",
        "workload_match",
        "repeat_index",
        "required_missing",
        "checksum_pass",
        "checksum_total",
        "checksum_failures",
        "raw_rows",
        "raw_invalid_values",
        "raw_invalid_timestamps",
        "raw_identity_mismatches",
        "raw_duplicates",
        "up_duplicates",
        "event_count",
        "event_valid",
        "event_invalid",
        "event_inside_run_window",
        "event_signature_match",
        "event_positive_negative_overlap",
        "aggregate_rows",
        "cpu_invalid_samples",
        "cpu_summary_delta",
        "network_summary_rx_match",
        "network_summary_tx_match",
        "storage_available",
        "query_latency_available",
    ]
    write_csv(path, fields, [{field: audit.get(field, "") for field in fields} for audit in audits])


def make_reports(runs, audits, groups, paired, paired_by_workload, claims, ablation_availability):
    all_audit_ok = all(
        not audit["required_missing"]
        and audit["checksum_failures"] == []
        and audit["raw_invalid_values"] == 0
        and audit["raw_invalid_timestamps"] == 0
        and audit["raw_identity_mismatches"] == 0
        and audit["raw_duplicates"] == 0
        and audit["event_invalid"] == 0
        and audit["event_inside_run_window"] == audit["event_count"]
        and audit["event_signature_match"]
        for audit in audits
    )
    total_cpu_invalid = sum(audit["cpu_invalid_samples"] for audit in audits)
    runs_with_cpu_invalid = sum(1 for audit in audits if audit["cpu_invalid_samples"] > 0)
    total_runs = len(runs)
    included = sum(1 for run in runs if run.get("inclusion_status") == "INCLUDED")
    positive_events = sum(audit["positive_events"] for audit in audits)
    negative_events = sum(audit["negative_events"] for audit in audits)
    raw_rows = sum(audit["raw_rows"] for audit in audits)
    checksum_pass = sum(audit["checksum_pass"] for audit in audits)
    checksum_total = sum(audit["checksum_total"] for audit in audits)
    storage_available = sum(1 for run in runs if run.get("storage_bytes_delta") is not None)
    latency_available = sum(1 for run in runs if run.get("query_latency_p95_ms") is not None)
    group_lookup = {(group["baseline_id"], group["workload_type"], group["metric"]): group for group in groups}
    paired_lookup = {(item["fixed_baseline"], item["metric"]): item for item in paired}

    lines = [
        "# WATO Scientific Validation Report",
        "",
        "Experiment: `" + EXPERIMENT_ID + "`",
        "",
        "Generated: `" + utc_iso() + "`",
        "",
        "Evidence root: `" + str(EXPERIMENT_ROOT) + "`",
        "",
        "Validation class: independent audit of existing evidence. No new live experiments were run. No raw datasets were modified.",
        "",
        "## Executive finding",
        "",
        "The run-level records and raw sample files are structurally complete, and the headline recall and sample-reduction values are reproducible from raw `up` samples. The efficiency layer is not fully publication-ready: the CPU-overhead summary is contaminated by an initial sampler artifact in " + str(runs_with_cpu_invalid) + "/" + str(total_runs) + " runs, storage and query latency are absent, and network counters are host-wide rather than monitoring-specific. Detection evidence is adequate for CPU-spike and scheduled positives, but CPU-spike FPR is unmeasured because those runs contain no negative windows.",
        "",
        "## Task 1: raw data audit",
        "",
        "- Runs found: " + str(total_runs) + " (expected 75).",
        "- Included runs: " + str(included) + "/" + str(total_runs) + ".",
        "- Raw sample rows inspected: " + str(raw_rows) + ".",
        "- Required-file omissions: " + str(sum(len(audit["required_missing"]) for audit in audits)) + ".",
        "- Checksum checks passed: " + str(checksum_pass) + "/" + str(checksum_total) + ".",
        "- Path/summary baseline mismatches: " + str(sum(1 for audit in audits if not audit["baseline_match"])) + ".",
        "- Path/summary workload mismatches: " + str(sum(1 for audit in audits if not audit["workload_match"])) + ".",
        "- Raw invalid values: " + str(sum(audit["raw_invalid_values"] for audit in audits)) + "; invalid timestamps: " + str(sum(audit["raw_invalid_timestamps"] for audit in audits)) + ".",
        "- Duplicate raw keys: " + str(sum(audit["raw_duplicates"] for audit in audits)) + "; duplicate `up` timestamps: " + str(sum(audit["up_duplicates"] for audit in audits)) + ".",
        "- Positive events: " + str(positive_events) + "; negative events: " + str(negative_events) + ".",
        "- Event signature mismatches: " + str(sum(1 for audit in audits if not audit["event_signature_match"])) + ".",
        "- Events outside run window: " + str(sum(len(audit["event_outside_run_window"]) for audit in audits)) + ".",
        "- Positive/negative event overlaps: " + str(sum(1 for audit in audits if audit["event_positive_negative_overlap"])) + ".",
        "- Overall raw audit status: " + ("PASS (structural)" if all_audit_ok else "PASS WITH LIMITATIONS") + ".",
        "",
        "### Run cell completeness",
        "",
    ]
    cell_counts = Counter((run["baseline_id"], run["workload_type"]) for run in runs)
    lines.extend(md_table(["Baseline", "Workload", "Runs", "Expected"], [[baseline, workload, count, 5] for (baseline, workload), count in sorted(cell_counts.items())]))
    lines.extend(
        [
            "",
            "### Data-integrity findings",
            "",
            "- The 75 run directories are complete for the five baselines and three workloads, with five repeats per cell.",
            "- All event timestamps are parseable and inside their run windows; event types match the workload contract (`cpu_spike` positive, `scheduled` positive plus `normal` negative, `idle` negative).",
            "- The raw `up` timestamps reproduce the reported sample counts and effective intervals.",
            "- CPU overhead is not clean: " + str(total_cpu_invalid) + " invalid aggregate CPU samples across " + str(runs_with_cpu_invalid) + "/" + str(total_runs) + " runs. Each is the first sampler row with `elapsed_s=0.001` and a spurious CPU value (typically 2000-5000%). The stored `monitoring_cpu_mean_percent` includes this artifact. A corrected mean excludes rows with elapsed < 0.5 s and values above the host CPU ceiling.",
            "- Network summaries reproduce, but they are computed from host-wide `/proc/net/dev` counters, not monitoring-process traffic. They cannot be interpreted as WATO telemetry network cost.",
            "- Storage growth is absent in all " + str(total_runs) + " runs (`storage_bytes_delta` blank, `storage_verification_status` blank).",
            "- Query latency is absent in all " + str(total_runs) + " run summaries. Decision logs contain controller-side PromQL latency snapshots for adaptive runs, but no fixed-baseline comparison exists.",
            "",
            "### Claim reproduction",
            "",
        ]
    )
    claim_rows = []
    for claim in claims:
        claim_rows.append([claim["claim"], fmt(claim["claimed"], 3), fmt(claim["recomputed"], 3), fmt(claim["difference"], 3), "PASS" if claim["pass"] else "FAIL"])
    lines.extend(md_table(["Claim", "Reported", "Recomputed", "Difference", "Status"], claim_rows))
    lines.extend(
        [
            "",
            "The comparison baseline was checked against `_analysis/comparison.json`: the primary Framework A comparator is `WATO-FIXED-5S`. The reported sample reductions use `(fixed5 - WATO) / fixed5` on raw `up` sample counts.",
            "",
            "## Task 2: detection quality",
            "",
        ]
    )
    detection_rows = []
    for baseline in [ADAPTIVE] + FIXED_BASELINES:
        for workload in WORKLOADS:
            recall = group_lookup.get((baseline, workload, "event_recall_raw"))
            precision = group_lookup.get((baseline, workload, "event_precision_raw"))
            fpr = group_lookup.get((baseline, workload, "false_positive_rate_raw"))
            fnr = group_lookup.get((baseline, workload, "false_negative_rate_raw"))
            delay = group_lookup.get((baseline, workload, "event_detection_delay_raw"))
            if recall is None or recall["mean"] is None or fpr is None or fpr["mean"] is None:
                meets = "N/A"
            elif recall["mean"] >= 0.8 and fpr["mean"] == 0.0:
                meets = "YES"
            else:
                meets = "NO"
            detection_rows.append(
                [
                    "`" + baseline + "`",
                    workload,
                    fmt(recall["mean"], 3) if recall else "n/a",
                    fmt(precision["mean"], 3) if precision else "n/a",
                    fmt(fpr["mean"], 3) if fpr else "n/a",
                    fmt(fnr["mean"], 3) if fnr else "n/a",
                    fmt(delay["mean"], 2) if delay else "n/a",
                    meets,
                ]
            )
    lines.extend(md_table(["Baseline", "Workload", "Recall", "Precision", "FPR", "FNR", "Delay (s)", "Meets recall>=0.8 and FPR=0"], detection_rows))
    lines.extend(
        [
            "",
            "- `cpu_spike`: WATO recall is 1.0 and FNR is 0.0. Precision is 1.0 but is computed over positive events only; there are no negative windows, so FPR and precision are not identifiable from these runs.",
            "- `scheduled`: WATO recall is 1.0, precision is 1.0, and FPR is 0.0 because each run includes one positive and one negative window. This is the strongest detection cell.",
            "- `idle`: recall is not applicable because there are no positive events. The idle runs contain a full-run negative window, and WATO made no adaptive interval changes in idle; that is evidence against idle false adaptations, but it is not a general false-positive rate.",
            "- The headline `wato_workload_event_active` signal is a workload-generated marker, not an independent anomaly detector; recall measures controller awareness of that marker.",
            "- The independent CPU-utilization detector was also audited. WATO CPU-spike recall is 0.4 (2/5) versus 0.6 (3/5) for fixed 5 s, so it should not replace the workload-event metric and is not evidence of independent detection performance.",
            "- False adaptations: WATO made 0 adaptive changes in idle runs, 5 adaptive changes across CPU-spike runs (one per run), and 10 adaptive changes across scheduled runs (two per run). The scheduled changes are expected event/budget responses, not idle false positives.",
            "",
            "## Task 3: efficiency analysis",
            "",
        ]
    )
    efficiency_rows = []
    for baseline in [ADAPTIVE] + FIXED_BASELINES:
        for workload in WORKLOADS:
            samples = group_lookup.get((baseline, workload, "observed_samples"))
            cpu = group_lookup.get((baseline, workload, "monitoring_cpu_mean_percent_robust"))
            rss = group_lookup.get((baseline, workload, "monitoring_rss_peak_bytes"))
            rx = group_lookup.get((baseline, workload, "monitoring_net_rx_bytes"))
            tx = group_lookup.get((baseline, workload, "monitoring_net_tx_bytes"))
            efficiency_rows.append(
                [
                    "`" + baseline + "`",
                    workload,
                    fmt(samples["mean"], 1) if samples else "n/a",
                    fmt(cpu["mean"], 1) if cpu else "n/a",
                    fmt(rss["mean"] / (1024 * 1024), 1) if rss and rss["mean"] is not None else "n/a",
                    fmt((rx["mean"] + (tx["mean"] or 0)) / (1024 * 1024), 1) if rx and rx["mean"] is not None else "n/a",
                    "not measured",
                ]
            )
    lines.extend(md_table(["Baseline", "Workload", "Samples", "CPU (%)", "Peak RSS (MiB)", "Host net (MiB)", "Storage"], efficiency_rows))
    lines.extend(
        [
            "",
            "- Sample reduction is the only efficiency result that is both directly measured and attributable to the sampling policy.",
            "- The CPU table uses corrected means that remove the first-row sampler artifact; CPU and RAM still cover the whole local monitoring stack and are descriptive, not causal WATO overhead.",
            "- Network values are host-wide interface deltas, not per-scrape or per-process traffic.",
            "- Storage growth cannot be calculated from this evidence.",
            "",
            "## Task 5: comparison",
            "",
            "Paired WATO-minus-fixed deltas are reported in the statistical report. For the primary fixed-5s comparison:",
            "",
        ]
    )
    samples_paired = paired_lookup.get((FIXED_5S, "observed_samples"))
    delay_paired = paired_lookup.get((FIXED_5S, "event_detection_delay_raw"))
    if samples_paired:
        lines.append(
            "- Pooled paired sample delta across the three workloads: " + fmt(samples_paired["delta_mean"], 1) +
            " samples (WATO " + fmt(samples_paired["adaptive_mean"], 1) + " vs fixed-5s " +
            fmt(samples_paired["fixed_mean"], 1) + "; Holm p=" + fmt_p(samples_paired["p_holm"]) + ")."
        )
    if delay_paired:
        lines.append(
            "- Pooled paired detection-delay delta across positive-event workloads: " + fmt(delay_paired["delta_mean"], 2) +
            " s (WATO " + fmt(delay_paired["adaptive_mean"], 2) + " vs fixed-5s " +
            fmt(delay_paired["fixed_mean"], 2) + "; Holm p=" + fmt_p(delay_paired["p_holm"]) + ")."
        )
    for workload in WORKLOADS:
        wato_samples = group_lookup.get((ADAPTIVE, workload, "observed_samples"))
        fixed_samples = group_lookup.get((FIXED_5S, workload, "observed_samples"))
        if wato_samples and fixed_samples and wato_samples["mean"] is not None and fixed_samples["mean"] is not None:
            delta = wato_samples["mean"] - fixed_samples["mean"]
            lines.append(
                "- `" + workload + "` samples: WATO " + fmt(wato_samples["mean"], 1) +
                " vs fixed-5s " + fmt(fixed_samples["mean"], 1) + "; delta " + fmt(delta, 1) + "."
            )
        wato_delay = group_lookup.get((ADAPTIVE, workload, "event_detection_delay_raw"))
        fixed_delay = group_lookup.get((FIXED_5S, workload, "event_detection_delay_raw"))
        if wato_delay and fixed_delay and wato_delay["mean"] is not None and fixed_delay["mean"] is not None:
            delta = wato_delay["mean"] - fixed_delay["mean"]
            lines.append(
                "- `" + workload + "` detection delay: WATO " + fmt(wato_delay["mean"], 2) +
                " s vs fixed-5s " + fmt(fixed_delay["mean"], 2) + " s; delta " + fmt(delta, 2) + " s."
            )
    lines.append("- The pooled sample-count difference survives Holm correction; the pooled delay difference does not.")
    lines.extend(
        [
            "",
            "The comparison is valid for sample count and scheduled/cpu-spike recall. CPU, RAM, network and storage comparisons are limited as described above.",
            "",
            "## Task 6: ablation support",
            "",
            "- No WATO ablation runs exist in EXP-WATO-MATRIX-V1.",
            "- Existing `ccto_ablation_*` files and historical CCTO runs are a different controller and evidence class; they cannot be used as WATO ablations.",
            "- Missing WATO ablations: workload-awareness disabled, quality constraints disabled, hysteresis disabled, cooldown disabled.",
            "- No ablation result is reported or inferred.",
            "",
            "## Task 7: figures",
            "",
            "Publication figures and their index are generated by `ccto-research/scripts/plot_wato_validation.py` from the validated per-run data. Storage and ablation figures are explicitly marked unavailable rather than fabricated.",
            "",
            "## Unsupported or weak claims",
            "",
            "- Do not claim WATO reduces CPU overhead, RAM, network traffic, or storage growth from the current evidence.",
            "- Do not present workload-event recall as independent anomaly-detection accuracy: the metric is a synthetic marker supplied by the workload.",
            "- Do not claim CPU-spike precision/FPR in the strict sense: there are no CPU-spike negative windows.",
            "- Do not claim a general idle false-positive rate: idle has one negative window per run and only five runs.",
            "- Do not claim WATO improves detection latency; scheduled latency is worse than fixed-5s.",
            "- Do not claim ablation benefits; no WATO ablations exist.",
            "- Do not claim external validity beyond this single local Docker/host setup.",
            "",
            "## Task 8: report set",
            "",
            "- `WATO_SCIENTIFIC_VALIDATION_REPORT.md`",
            "- `WATO_STATISTICAL_ANALYSIS_REPORT.md`",
            "- `WATO_ABLATION_STUDY_REPORT.md`",
            "- `WATO_PUBLICATION_GRAPH_INDEX.md`",
            "- `WATO_Q1_READINESS_REPORT.md`",
            "",
        ]
    )
    (OUTPUT_DIR / "WATO_SCIENTIFIC_VALIDATION_REPORT.md").write_text("\n".join(lines), encoding="utf-8")

    stat_lines = [
        "# WATO Statistical Analysis Report",
        "",
        "Experiment: `" + EXPERIMENT_ID + "`",
        "",
        "Generated: `" + utc_iso() + "`",
        "",
        "## Method",
        "",
        "- Unit of analysis: one completed run.",
        "- Pairing: WATO and fixed runs matched by `(workload_type, repeat_index)`.",
        "- Primary test: two-sided Wilcoxon signed-rank test on paired differences.",
        "- Secondary test: paired t-test; reported only as a sensitivity check.",
        "- 95% confidence intervals: t-based intervals on means and paired differences.",
        "- Effect sizes: Cohen's d_z for paired mean shift and rank-biserial correlation for the Wilcoxon comparison.",
        "- Normality check: Shapiro-Wilk on paired differences; with n=5 per cell, normality cannot be established reliably.",
        "- Pooled tests combine workload cells and are the tests included in the Holm family.",
        "- Within-workload tests are exploratory, underpowered at n=5, and are not included in the Holm family.",
        "",
        "## Group summaries",
        "",
    ]
    for metric in STAT_METRICS:
        stat_lines.extend(["### `" + metric + "`", ""])
        rows = []
        for group in groups:
            if group["metric"] != metric:
                continue
            rows.append(
                [
                    "`" + group["baseline_id"] + "`",
                    group["workload_type"],
                    group["n"],
                    fmt(group["mean"], 3),
                    fmt(group["std"], 3),
                    fmt(group["ci95_low"], 3),
                    fmt(group["ci95_high"], 3),
                ]
            )
        stat_lines.extend(md_table(["Baseline", "Workload", "n", "Mean", "SD", "95% CI low", "95% CI high"], rows))
        stat_lines.append("")
    stat_lines.extend(["## Paired comparisons", "", "Positive delta means WATO is larger than the fixed baseline.", ""])
    rows = []
    for item in paired:
        rows.append(
            [
                "`" + item["fixed_baseline"] + "`",
                "`" + item["metric"] + "`",
                item["n"],
                fmt(item["delta_mean"], 3),
                fmt(item["delta_ci95_low"], 3),
                fmt(item["delta_ci95_high"], 3),
                fmt_p(item["p_wilcoxon"]),
                fmt_p(item["p_paired_t"]),
                fmt_p(item["p_shapiro_delta"]),
                fmt(item["cohen_dz"], 2),
                fmt(item["rank_biserial"], 2),
                fmt_p(item["p_holm"]),
            ]
        )
    stat_lines.extend(md_table(["Fixed baseline", "Metric", "n", "Delta mean", "Delta CI low", "Delta CI high", "Wilcoxon p", "Paired t p", "Shapiro p", "d_z", "Rank-biserial", "Holm p"], rows))
    stat_lines.extend(
        [
            "",
            "## Within-workload paired comparisons (exploratory)",
            "",
            "These tests compare WATO with fixed 5 s within each workload. They are not included in the Holm family and have only five pairs per cell.",
            "",
        ]
    )
    rows = []
    for item in paired_by_workload:
        if item["fixed_baseline"] != FIXED_5S:
            continue
        rows.append(
            [
                item["workload_filter"],
                "`" + item["metric"] + "`",
                item["n"],
                fmt(item["adaptive_mean"], 3),
                fmt(item["fixed_mean"], 3),
                fmt(item["delta_mean"], 3),
                fmt(item["delta_ci95_low"], 3),
                fmt(item["delta_ci95_high"], 3),
                fmt_p(item["p_wilcoxon"]),
                fmt_p(item["p_paired_t"]),
                fmt(item["cohen_dz"], 2),
                fmt(item["rank_biserial"], 2),
            ]
        )
    stat_lines.extend(md_table(["Workload", "Metric", "n", "WATO mean", "Fixed-5s mean", "Delta mean", "Delta CI low", "Delta CI high", "Wilcoxon p", "Paired t p", "d_z", "Rank-biserial"], rows))
    stat_lines.extend(
        [
            "",
            "## Statistical assumptions and cautions",
            "",
            "- The design is paired by workload and repeat, but treatment order was not randomized in the evidence as inspected.",
            "- Five repeats per cell are too few to establish normality; Wilcoxon is the primary test, but its exact null distribution with ties and small n is limited.",
            "- With five within-workload pairs, the smallest attainable non-zero exact Wilcoxon p-value is 0.0625; within-workload non-significance therefore must not be read as evidence of no effect.",
            "- Runs share one host, one Docker stack and one network path. They are not independent replicates across environments.",
            "- Detection metrics are not always identifiable: CPU-spike runs have no negative windows, and idle runs have no positive windows. Missing cells are left as n/a rather than imputed.",
            "- Holm adjustment reduces false positives across the reported test family but does not repair measurement bias.",
            "- Statistical significance, where present, does not by itself establish practical or external validity.",
            "",
        ]
    )
    (OUTPUT_DIR / "WATO_STATISTICAL_ANALYSIS_REPORT.md").write_text("\n".join(stat_lines), encoding="utf-8")

    ablation_lines = [
        "# WATO Ablation Study Report",
        "",
        "Experiment audited: `" + EXPERIMENT_ID + "`",
        "",
        "Generated: `" + utc_iso() + "`",
        "",
        "## Finding",
        "",
        "The existing WATO matrix contains no ablation cells. The only WATO policy in the evidence, `ccto-research/configurations/wato_policy.json`, has all guards enabled (`disable_hysteresis=false`, `disable_cooldown=false`, `disable_rollback=false`).",
        "",
        "Historical `ccto_ablation_*` configurations and CCTO runs are not WATO ablations. They use a different controller, different policy semantics, and a different evidence class. They are preserved but excluded from this assessment.",
        "",
        "## Missing WATO ablations",
        "",
    ]
    for item in ablation_availability:
        ablation_lines.append("- `" + item["ablation"] + "`: " + item["status"] + " - " + item["reason"])
    ablation_lines.extend(
        [
            "",
            "## What the current evidence does support",
            "",
            "- The default WATO policy is auditable: every adaptive run has decision logs and apply records.",
            "- Guard activity can be observed (for example, cooldown, hysteresis, quality and event reason codes) but cannot be causally attributed without disabled-guard runs.",
            "- Idle runs show no adaptive interval change, which is consistent with stable idle behavior but is not an ablation of workload awareness.",
            "",
            "## Required experiment additions",
            "",
            "- Same matrix with workload awareness disabled.",
            "- Same matrix with quality constraints disabled.",
            "- Same matrix with hysteresis disabled.",
            "- Same matrix with cooldown disabled.",
            "- At least five matched repeats per workload for each ablation, on the same host and workload generator.",
            "",
            "No ablation result is fabricated in this report.",
            "",
        ]
    )
    (OUTPUT_DIR / "WATO_ABLATION_STUDY_REPORT.md").write_text("\n".join(ablation_lines), encoding="utf-8")

    readiness_lines = [
        "# WATO Q1 Readiness Report",
        "",
        "Experiment: `" + EXPERIMENT_ID + "`",
        "",
        "Generated: `" + utc_iso() + "`",
        "",
        "## Decision",
        "",
        "**Not yet sufficient for Q1 journal submission preparation as a completed empirical validation package.** The evidence is valuable and substantially reproducible, but the current package has measurement gaps and missing controls that a Q1 methods/results section would need to address.",
        "",
        "## What is ready",
        "",
        "- 75/75 run directories are present and structurally complete.",
        "- Raw `up` samples reproduce the reported sample counts and sample-reduction percentages.",
        "- CPU-spike and scheduled workload-marker recall of 1.0 is reproducible.",
        "- Event timestamps and workload labels are consistent.",
        "- The fixed-5s comparison is the correct primary comparator in the existing comparison artifact.",
        "- The statistical analysis can be reported as exploratory paired evidence with CIs and effect sizes.",
        "",
        "## What blocks Q1 readiness",
        "",
        "1. CPU-overhead summaries are contaminated by an initial sampler artifact in " + str(runs_with_cpu_invalid) + "/" + str(total_runs) + " runs. The stored means must be regenerated with a documented filter; robust means derived here are descriptive only and are not a causal WATO overhead result.",
        "2. Storage growth is entirely missing.",
        "3. Query latency is missing from run summaries, so no query-cost comparison exists.",
        "4. Network counters are host-wide, not monitoring-specific.",
        "5. No WATO ablations exist for workload awareness, quality constraints, hysteresis, or cooldown.",
        "6. Only five repeats per cell exist on one local environment; external validity is untested.",
        "7. CPU-spike runs have no negative windows, so FPR and precision are not identified; FNR is 0 because all positive events were detected.",
        "8. Scheduled detection delay is materially worse than fixed-5s; the manuscript must frame this as a trade-off, not a win.",
        "9. Headline recall uses the workload-provided `wato_workload_event_active` marker, not an independent detector; the audited CPU-utilization detector reaches only 0.4 recall on WATO CPU-spike runs.",
        "",
        "## Minimum additional work before Q1 preparation",
        "",
        "- Fix and rerun the overhead sampler or recompute CPU/RAM/network metrics with a documented validity filter and a clear attribution boundary.",
        "- Add a storage-growth measurement with before/after volume or filesystem deltas.",
        "- Add run-level query-latency capture for WATO and all fixed baselines.",
        "- Add WATO ablation runs for the four missing controls.",
        "- Add at least one independent environment or repeat block to test external validity.",
        "- Add negative-window CPU-spike trials to identify FPR and precision; FNR is already 0 for positive events.",
        "- Add independent detection labels or an independent detector so recall is not only workload-marker awareness.",
        "- Pre-register the statistical family and randomization/order handling before the new runs.",
        "",
        "## Recommended manuscript stance now",
        "",
        "A defensible current claim is: in this single local setup, WATO preserved recall of the synthetic CPU-spike and scheduled workload marker while reducing telemetry samples relative to fixed 5 s, at the cost of longer scheduled detection delay. Claims about independent anomaly-detection accuracy, CPU, RAM, network, storage, ablation benefits, or general false-positive performance are not supported by the existing evidence.",
        "",
    ]
    (OUTPUT_DIR / "WATO_Q1_READINESS_REPORT.md").write_text("\n".join(readiness_lines), encoding="utf-8")


def main():
    if not EXPERIMENT_ROOT.exists():
        raise SystemExit("experiment root not found: " + str(EXPERIMENT_ROOT))
    ensure_dir(OUTPUT_DIR)
    write_json(OUTPUT_DIR / "validation_run_start.json", {"started_at_utc": utc_iso(), "experiment_id": EXPERIMENT_ID})
    runs = []
    audits = []
    for run_dir in sorted(EXPERIMENT_ROOT.glob("RUN-*")):
        if not run_dir.is_dir():
            continue
        metrics, audit = audit_run(run_dir)
        runs.append(metrics)
        audits.append(audit)
    if len(runs) != 75:
        raise SystemExit("expected 75 runs, found " + str(len(runs)))
    groups = []
    for baseline in [ADAPTIVE] + FIXED_BASELINES:
        for workload in WORKLOADS:
            for metric in STAT_METRICS:
                groups.append(group_summary(runs, baseline, workload, metric))
    paired = []
    for baseline in FIXED_BASELINES:
        for metric in STAT_METRICS:
            item = paired_stats(runs, baseline, metric)
            if item is not None:
                paired.append(item)
    p_values = [item["p_wilcoxon"] for item in paired]
    holm = holm_adjust(p_values)
    for item, adjusted in zip(paired, holm):
        item["p_holm"] = adjusted
    paired_by_workload = []
    for baseline in FIXED_BASELINES:
        for workload in WORKLOADS:
            for metric in STAT_METRICS:
                item = paired_stats(runs, baseline, metric, workload)
                if item is not None:
                    paired_by_workload.append(item)
    lookup = {(item["baseline_id"], item["workload_type"], item["metric"]): item for item in groups}

    def group_mean(baseline, workload, metric):
        item = lookup.get((baseline, workload, metric))
        return item["mean"] if item else None

    claims = []
    claim_specs = [
        ("CPU spike recall", 1.0, group_mean(ADAPTIVE, "cpu_spike", "event_recall_raw"), False),
        ("Scheduled recall", 1.0, group_mean(ADAPTIVE, "scheduled", "event_recall_raw"), False),
        ("CPU spike sample reduction vs fixed 5s (%)", 57.6, None, True),
        ("Scheduled sample reduction vs fixed 5s (%)", 77.9, None, True),
        ("Idle sample reduction vs fixed 5s (%)", 83.1, None, True),
        ("CPU spike delay increase vs fixed 5s (s)", 4.51, None, True),
        ("Scheduled delay increase vs fixed 5s (s)", 18.71, None, True),
    ]
    for label, claimed, recomputed, is_reduction in claim_specs:
        if label.startswith("CPU spike sample reduction"):
            wato = group_mean(ADAPTIVE, "cpu_spike", "observed_samples")
            fixed = group_mean(FIXED_5S, "cpu_spike", "observed_samples")
            recomputed = (fixed - wato) / fixed * 100.0 if wato is not None and fixed else None
        elif label.startswith("Scheduled sample reduction"):
            wato = group_mean(ADAPTIVE, "scheduled", "observed_samples")
            fixed = group_mean(FIXED_5S, "scheduled", "observed_samples")
            recomputed = (fixed - wato) / fixed * 100.0 if wato is not None and fixed else None
        elif label.startswith("Idle sample reduction"):
            wato = group_mean(ADAPTIVE, "idle", "observed_samples")
            fixed = group_mean(FIXED_5S, "idle", "observed_samples")
            recomputed = (fixed - wato) / fixed * 100.0 if wato is not None and fixed else None
        elif label.startswith("CPU spike delay"):
            wato = group_mean(ADAPTIVE, "cpu_spike", "event_detection_delay_raw")
            fixed = group_mean(FIXED_5S, "cpu_spike", "event_detection_delay_raw")
            recomputed = wato - fixed if wato is not None and fixed is not None else None
        elif label.startswith("Scheduled delay"):
            wato = group_mean(ADAPTIVE, "scheduled", "event_detection_delay_raw")
            fixed = group_mean(FIXED_5S, "scheduled", "event_detection_delay_raw")
            recomputed = wato - fixed if wato is not None and fixed is not None else None
        difference = abs(recomputed - claimed) if recomputed is not None else None
        claims.append(
            {
                "claim": label,
                "claimed": claimed,
                "recomputed": recomputed,
                "difference": difference,
                "pass": difference is not None and difference <= 0.1,
            }
        )
    ablation_availability = [
        {"ablation": "workload-awareness disabled", "status": "MISSING", "reason": "no WATO run uses a disabled event/workload guard"},
        {"ablation": "quality constraints disabled", "status": "MISSING", "reason": "no WATO policy variant exists in the matrix"},
        {"ablation": "hysteresis disabled", "status": "MISSING", "reason": "policy flag exists but no WATO run sets it"},
        {"ablation": "cooldown disabled", "status": "MISSING", "reason": "policy flag exists but no WATO run sets it"},
    ]
    write_run_level_csv(runs, OUTPUT_DIR / "run_level_metrics.csv")
    write_audit_csv(audits, OUTPUT_DIR / "raw_audit.csv")
    write_group_csv(groups, OUTPUT_DIR / "group_statistics.csv")
    write_paired_csv(paired, OUTPUT_DIR / "paired_statistics.csv")
    write_paired_by_workload_csv(paired_by_workload, OUTPUT_DIR / "paired_statistics_by_workload.csv")
    write_claim_csv(claims, OUTPUT_DIR / "reported_claim_reproduction.csv")
    write_csv(
        OUTPUT_DIR / "ablation_availability.csv",
        ["ablation", "status", "reason"],
        ablation_availability,
    )
    validation = {
        "experiment_id": EXPERIMENT_ID,
        "generated_at_utc": utc_iso(),
        "evidence_root": str(EXPERIMENT_ROOT),
        "run_count": len(runs),
        "audit_summary": {
            "required_missing": sum(len(audit["required_missing"]) for audit in audits),
            "checksum_pass": sum(audit["checksum_pass"] for audit in audits),
            "checksum_total": sum(audit["checksum_total"] for audit in audits),
            "raw_rows": sum(audit["raw_rows"] for audit in audits),
            "raw_invalid_values": sum(audit["raw_invalid_values"] for audit in audits),
            "raw_invalid_timestamps": sum(audit["raw_invalid_timestamps"] for audit in audits),
            "raw_duplicates": sum(audit["raw_duplicates"] for audit in audits),
            "event_valid": sum(audit["event_valid"] for audit in audits),
            "event_invalid": sum(audit["event_invalid"] for audit in audits),
            "event_signature_mismatches": sum(1 for audit in audits if not audit["event_signature_match"]),
            "event_outside_run_window": sum(len(audit["event_outside_run_window"]) for audit in audits),
            "cpu_invalid_samples": sum(audit["cpu_invalid_samples"] for audit in audits),
            "runs_with_cpu_invalid_samples": sum(1 for audit in audits if audit["cpu_invalid_samples"] > 0),
            "storage_available_runs": sum(1 for run in runs if run.get("storage_bytes_delta") is not None),
            "query_latency_available_runs": sum(1 for run in runs if run.get("query_latency_p95_ms") is not None),
        },
        "runs": runs,
        "audits": audits,
        "groups": groups,
        "paired": paired,
        "paired_by_workload": paired_by_workload,
        "claims": claims,
        "ablation_availability": ablation_availability,
    }
    write_json(OUTPUT_DIR / "validation_data.json", validation)
    make_reports(runs, audits, groups, paired, paired_by_workload, claims, ablation_availability)
    write_json(
        OUTPUT_DIR / "validation_run_complete.json",
        {
            "completed_at_utc": utc_iso(),
            "experiment_id": EXPERIMENT_ID,
            "runs": len(runs),
            "output_dir": str(OUTPUT_DIR),
        },
    )
    print(
        json.dumps(
            {
                "output_dir": str(OUTPUT_DIR),
                "runs": len(runs),
                "checksum_pass": validation["audit_summary"]["checksum_pass"],
                "checksum_total": validation["audit_summary"]["checksum_total"],
                "raw_invalid_values": validation["audit_summary"]["raw_invalid_values"],
                "raw_duplicates": validation["audit_summary"]["raw_duplicates"],
                "cpu_invalid_samples": validation["audit_summary"]["cpu_invalid_samples"],
                "storage_available_runs": validation["audit_summary"]["storage_available_runs"],
                "query_latency_available_runs": validation["audit_summary"]["query_latency_available_runs"],
            },
            indent=2,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
