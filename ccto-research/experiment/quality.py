import json
import math
import statistics
from pathlib import Path

from utils import parse_iso, percentile, safe_float, sha256_file, to_unix_ms, utc_iso


def read_csv_rows(path):
    import csv

    path = Path(path)
    if not path.exists():
        return []
    with path.open("r", newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def export_rows_to_samples(rows, experiment_id, run_id, target, scrape_interval_s, source_endpoint, notes=""):
    result = []
    for block in rows:
        metric = block.get("metric", {})
        labels = json.dumps(metric, sort_keys=True)
        series_id = sha256_text(labels)
        timestamps = block.get("timestamps", [])
        values = block.get("values", [])
        for timestamp, value in zip(timestamps, values):
            if value == "" or value is None:
                continue
            try:
                timestamp_ms = int(timestamp)
            except (TypeError, ValueError):
                continue
            result.append(
                {
                    "experiment_id": experiment_id,
                    "run_id": run_id,
                    "target": target,
                    "metric_name": metric.get("__name__", ""),
                    "series_id": series_id,
                    "labels_json": labels,
                    "timestamp_utc": utc_iso(timestamp_ms / 1000.0),
                    "timestamp_unix_ms": timestamp_ms,
                    "sample_value": value,
                    "scrape_interval_s": scrape_interval_s,
                    "source_endpoint": source_endpoint,
                    "verification_status": "VERIFIED",
                    "notes": notes,
                }
            )
    return result


def sha256_text(text):
    import hashlib

    return hashlib.sha256(str(text).encode("utf-8")).hexdigest()


def derive_cpu_utilization(samples, target):
    grouped = {}
    for row in samples:
        if row.get("metric_name") != "node_cpu_seconds_total":
            continue
        labels = json.loads(row.get("labels_json", "{}"))
        if labels.get("instance") != target:
            continue
        timestamp_ms = int(row.get("timestamp_unix_ms", 0))
        if timestamp_ms <= 0:
            continue
        try:
            value = float(row.get("sample_value"))
        except (TypeError, ValueError):
            continue
        cpu = labels.get("cpu", row.get("series_id", ""))
        mode = labels.get("mode", "")
        grouped.setdefault((cpu, mode), []).append((timestamp_ms, value))
    rates = {}
    for (cpu, mode), points in grouped.items():
        points.sort()
        for (previous_ts, previous_value), (timestamp_ms, value) in zip(points, points[1:]):
            delta_s = (timestamp_ms - previous_ts) / 1000.0
            delta_value = value - previous_value
            if delta_s <= 0 or delta_value < 0:
                continue
            bucket = rates.setdefault(timestamp_ms, {"idle": 0.0, "total": 0.0})
            rate = delta_value / delta_s
            bucket["total"] += rate
            # Linux and the independent /proc/stat ground truth both treat iowait as
            # idle time. Counting it as busy time biases the derived series upward by
            # the host's iowait share (observed above 50% in the V4 pilot), which made
            # the detector fire during genuinely quiescent windows (pilot defect D2).
            if mode in ("idle", "iowait"):
                bucket["idle"] += rate
    derived = []
    labels = {"__name__": "cpu_utilization", "instance": target, "job": "node_exporter"}
    labels_json = json.dumps(labels, sort_keys=True)
    series_id = sha256_text(labels_json)
    for timestamp_ms in sorted(rates):
        values = rates[timestamp_ms]
        if values["total"] <= 0:
            continue
        utilization = 100.0 * (1.0 - values["idle"] / values["total"])
        derived.append(
            {
                "experiment_id": "",
                "run_id": "",
                "target": target,
                "metric_name": "cpu_utilization",
                "series_id": series_id,
                "labels_json": labels_json,
                "timestamp_utc": utc_iso(timestamp_ms / 1000.0),
                "timestamp_unix_ms": timestamp_ms,
                "sample_value": round(max(0.0, min(100.0, utilization)), 6),
                "scrape_interval_s": "",
                "source_endpoint": "derived from node_cpu_seconds_total rate",
                "verification_status": "VERIFIED",
                "notes": "derived_cpu_utilization_rate",
            }
        )
    return derived


def interval_stats(samples, metric_name="up"):
    timestamps = sorted(
        int(row["timestamp_unix_ms"])
        for row in samples
        if row.get("metric_name") == metric_name and str(row.get("timestamp_unix_ms", "")).isdigit()
    )
    if len(timestamps) < 2:
        return {"effective_interval_s": "", "sample_count": len(timestamps), "duplicate_samples": 0, "interval_p50_s": "", "interval_p95_s": ""}
    deltas = [(b - a) / 1000.0 for a, b in zip(timestamps, timestamps[1:]) if b > a]
    return {
        "effective_interval_s": round(statistics.median(deltas), 6) if deltas else "",
        "sample_count": len(timestamps),
        "duplicate_samples": len(timestamps) - len(set(timestamps)),
        "interval_p50_s": percentile(deltas, 50),
        "interval_p95_s": percentile(deltas, 95),
    }


def sample_stats(samples, start_utc, end_utc, configured_interval_s, metric_name="up"):
    start_ms = to_unix_ms(start_utc)
    end_ms = to_unix_ms(end_utc)
    filtered = [
        row
        for row in samples
        if row.get("metric_name") == metric_name
        and str(row.get("timestamp_unix_ms", "")).isdigit()
        and start_ms <= int(row["timestamp_unix_ms"]) <= end_ms
    ]
    stats = interval_stats(filtered, metric_name)
    duration_s = (end_ms - start_ms) / 1000.0 if start_ms and end_ms else 0.0
    expected = int(math.floor(duration_s / configured_interval_s)) + 1 if configured_interval_s and duration_s >= 0 else ""
    observed = stats["sample_count"]
    missing = max(0, expected - observed) if isinstance(expected, int) else ""
    stats.update({"expected_samples": expected, "observed_samples": observed, "missing_samples": missing})
    return stats


def percentile_summary(values):
    return {
        "p50": percentile(values, 50),
        "p95": percentile(values, 95),
        "p99": percentile(values, 99),
    }


def series_by_labels(samples):
    grouped = {}
    for row in samples:
        key = (row.get("metric_name", ""), row.get("series_id", ""))
        grouped.setdefault(key, []).append(row)
    return grouped


def align_on_reference(candidate_rows, reference_rows, tolerance_ms):
    candidate = sorted(
        (int(row["timestamp_unix_ms"]), safe_float(row.get("sample_value"), None))
        for row in candidate_rows
        if str(row.get("timestamp_unix_ms", "")).isdigit() and safe_float(row.get("sample_value"), None) is not None
    )
    reference = sorted(
        (int(row["timestamp_unix_ms"]), safe_float(row.get("sample_value"), None))
        for row in reference_rows
        if str(row.get("timestamp_unix_ms", "")).isdigit() and safe_float(row.get("sample_value"), None) is not None
    )
    pairs = []
    index = 0
    for ref_ts, ref_value in reference:
        while index < len(candidate) - 1 and abs(candidate[index + 1][0] - ref_ts) < abs(candidate[index][0] - ref_ts):
            index += 1
        if index < len(candidate) and abs(candidate[index][0] - ref_ts) <= tolerance_ms:
            pairs.append((ref_value, candidate[index][1]))
    return pairs


def reconstruction_error(candidate_rows, reference_rows, tolerance_ms):
    pairs = align_on_reference(candidate_rows, reference_rows, tolerance_ms)
    if not pairs:
        return {"pairs": 0, "mae": "", "rmse": ""}
    errors = [candidate - reference for reference, candidate in pairs]
    mae = sum(abs(value) for value in errors) / len(errors)
    rmse = math.sqrt(sum(value * value for value in errors) / len(errors))
    return {"pairs": len(pairs), "mae": round(mae, 6), "rmse": round(rmse, 6)}


def detection_intervals(rows, operator, threshold, min_duration_s=0.0):
    points = sorted(
        (int(row["timestamp_unix_ms"]) / 1000.0, safe_float(row.get("sample_value"), None))
        for row in rows
        if str(row.get("timestamp_unix_ms", "")).isdigit() and safe_float(row.get("sample_value"), None) is not None
    )
    intervals = []
    active_start = None
    for timestamp, value in points:
        triggered = value >= threshold if operator == ">=" else value > threshold if operator == ">" else value <= threshold if operator == "<=" else value < threshold
        if triggered and active_start is None:
            active_start = timestamp
        elif not triggered and active_start is not None:
            if timestamp - active_start >= min_duration_s:
                intervals.append((active_start, timestamp))
            active_start = None
    if active_start is not None and points:
        if points[-1][0] - active_start >= min_duration_s:
            intervals.append((active_start, points[-1][0]))
    return intervals


def event_detection_summary(events, intervals, event_types, match_window_s=30.0):
    eligible = [event for event in events if event.get("event_type", "") in event_types]
    matched = []
    delays = []
    for event in eligible:
        start = parse_iso(event.get("start_utc"))
        end = parse_iso(event.get("end_utc")) or start
        if not start:
            continue
        # A detection only counts for an event when the alarm was raised at or after
        # the event onset, so the reported delay is always >= 0. An alarm that was
        # already active before the onset is not a detection of this event; it is
        # penalised through the negative windows instead (pilot defect D3).
        candidates = [
            detected_start - start.timestamp()
            for detected_start, _detected_end in intervals
            if detected_start >= start.timestamp() and detected_start <= (end.timestamp() + match_window_s)
        ]
        if candidates:
            delay = min(candidates)
            matched.append(event)
            delays.append(delay)
    recall = round(len(matched) / len(eligible), 6) if eligible else ""
    return {
        "eligible_events": len(eligible),
        "detected_events": len(matched),
        "event_recall": recall,
        "event_detection_delay_s": round(statistics.median(delays), 6) if delays else "",
    }


def _to_epoch(value):
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    text = str(value).strip()
    if text.isdigit():
        raw = int(text)
        return raw / 1000.0 if raw > 10**11 else float(raw)
    parsed = parse_iso(text)
    return parsed.timestamp() if parsed else None


def evaluate_signal_quality(events, samples, metric_name, operator=">=", threshold=1.0,
                            positive_event_types=None, match_window_s=30.0, min_duration_s=0.0):
    positive_event_types = set(positive_event_types or ["cpu_spike"])
    detector_rows = [row for row in samples if row.get("metric_name") == metric_name]
    intervals = detection_intervals(detector_rows, operator, threshold, min_duration_s)
    positives = []
    negatives = []
    for event in events or []:
        start = _to_epoch(event.get("start_utc"))
        end = _to_epoch(event.get("end_utc"))
        if start is None or end is None or end < start:
            continue
        item = dict(event)
        item["_start_s"] = start
        item["_end_s"] = end
        event_type = str(event.get("event_type", ""))
        is_positive = event_type in positive_event_types
        label = str(event.get("quality_label", "")).strip().lower()
        if label == "guard":
            # Guard windows are neither positives nor negatives: they only separate
            # an incident from the negative window that follows it.
            continue
        if label == "positive":
            is_positive = True
        elif label == "negative":
            is_positive = False
        (positives if is_positive else negatives).append(item)

    def overlaps(start, end):
        for ds, de in intervals:
            if de >= start and ds <= end + match_window_s:
                return True, min((ds - start) for ds, de in intervals if de >= start and ds <= end + match_window_s)
        return False, None

    def detection_delay(start, end):
        # Positive windows only match detections raised at or after the event onset,
        # so a reported delay is never negative (pilot defect D3). An alarm that was
        # already active before the onset does not detect this event; it is charged
        # to the negative windows instead.
        candidates = [ds - start for ds, _de in intervals if ds >= start and ds <= end + match_window_s]
        if candidates:
            return True, min(candidates)
        return False, None

    tp = fp_events = fn = tn = 0
    delays = []
    for event in positives:
        matched, delay = detection_delay(event["_start_s"], event["_end_s"])
        if matched:
            tp += 1
            if delay is not None:
                delays.append(delay)
        else:
            fn += 1
    for event in negatives:
        matched, _ = overlaps(event["_start_s"], event["_end_s"])
        if matched:
            fp_events += 1
        else:
            tn += 1

    eligible = tp + fn
    recall = round(tp / eligible, 6) if eligible else ""
    precision = round(tp / (tp + fp_events), 6) if (tp + fp_events) else ""
    fpr = round(fp_events / (fp_events + tn), 6) if (fp_events + tn) else ""
    return {
        "metric_name": metric_name,
        "operator": operator,
        "threshold": threshold,
        "eligible_positive_events": eligible,
        "detected_positive_events": tp,
        "missed_positive_events": fn,
        "negative_windows": fp_events + tn,
        "false_positive_windows": fp_events,
        "true_negative_windows": tn,
        "event_recall": recall,
        "event_precision": precision,
        "false_positive_rate": fpr,
        "event_detection_delay_s": round(statistics.median(delays), 6) if delays else "",
        "detection_intervals": len(intervals),
        "validation_pass": bool(eligible > 0 and recall != "" and recall >= 0.8 and fpr == 0.0),
    }
