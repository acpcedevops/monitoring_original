import json
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from quality import parse_iso
from utils import utc_iso


def system_cpu_counters():
    fields = Path("/proc/stat").read_text(encoding="utf-8").splitlines()[0].split()[1:]
    values = [int(value) for value in fields]
    if len(values) < 5:
        raise ValueError("Invalid /proc/stat CPU counters")
    total = sum(values)
    idle = values[3] + values[4]
    return {"total": total, "idle": idle}


def cpu_utilization_delta(previous, current):
    total_delta = current["total"] - previous["total"]
    idle_delta = current["idle"] - previous["idle"]
    if total_delta <= 0:
        return None
    return max(0.0, min(100.0, 100.0 * (1.0 - idle_delta / total_delta)))


class SystemCPUMonitor:
    def __init__(self, interval_s=0.5):
        self.interval_s = max(0.1, float(interval_s))
        self.rows = []
        self.stop_event = threading.Event()
        self.thread = None

    def start(self):
        self._previous = system_cpu_counters()
        self._previous_time = time.monotonic()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self):
        while not self.stop_event.is_set():
            if self.stop_event.wait(self.interval_s):
                break
            now = time.monotonic()
            current = system_cpu_counters()
            utilization = cpu_utilization_delta(self._previous, current)
            observed = datetime.now(timezone.utc)
            if utilization is not None:
                self.rows.append(
                    {
                        "observed_at_utc": utc_iso(observed),
                        "observed_at_unix_ms": int(observed.timestamp() * 1000),
                        "elapsed_s": round(now - self._previous_time, 6),
                        "cpu_utilization_percent": round(utilization, 6),
                        "measurement_method": "/proc/stat aggregate CPU delta; idle includes iowait",
                        "verification_status": "VERIFIED",
                    }
                )
            self._previous = current
            self._previous_time = now

    def stop(self):
        self.stop_event.set()
        if self.thread:
            self.thread.join(timeout=max(2.0, self.interval_s * 2))
        return self.rows


def event_epoch(event, field):
    parsed = parse_iso(event.get(field))
    return parsed.timestamp() if parsed else None


def observation_epoch(observation):
    if observation.get("observed_at_unix_ms") not in (None, ""):
        return int(observation["observed_at_unix_ms"]) / 1000.0
    if observation.get("timestamp_unix_ms") not in (None, ""):
        return int(observation["timestamp_unix_ms"]) / 1000.0
    parsed = parse_iso(observation.get("observed_at_utc") or observation.get("timestamp_utc"))
    return parsed.timestamp() if parsed else None


def observation_value(observation):
    for field in ("cpu_utilization_percent", "sample_value"):
        if observation.get(field) not in (None, ""):
            return float(observation[field])
    return None


def attach_observed_peaks(events, observations, source_method):
    points = sorted(
        (observation_epoch(row), observation_value(row))
        for row in observations
        if observation_epoch(row) is not None and observation_value(row) is not None
    )
    result = []
    for event in events:
        item = dict(event)
        start = event_epoch(event, "start_utc")
        end = event_epoch(event, "end_utc")
        candidates = [(timestamp, value) for timestamp, value in points if start is not None and end is not None and start <= timestamp <= end]
        if candidates:
            peak_timestamp, peak_value = max(candidates, key=lambda point: (point[1], -point[0]))
            item["observed_peak_utc"] = utc_iso(peak_timestamp)
            item["observed_peak_unix_ms"] = int(round(peak_timestamp * 1000))
            item["observed_peak_cpu_percent"] = round(peak_value, 6)
            item["peak_observation_status"] = "OBSERVED"
        else:
            item["observed_peak_utc"] = ""
            item["observed_peak_unix_ms"] = ""
            item["observed_peak_cpu_percent"] = ""
            item["peak_observation_status"] = "NOT_OBSERVED"
        item["ground_truth_method"] = source_method
        result.append(item)
    return result


def attach_negative_window_validation(events, observations, quiescence_percent):
    """Verify that every negative window was genuinely quiescent.

    A negative window is only a valid true-negative opportunity if the independent
    /proc/stat observations inside it never exceeded the quiescence ceiling. If the
    window was not actually quiet, the run's FPR is not trustworthy and must be
    reported as invalid rather than as a zero false-positive rate.
    """
    points = sorted(
        (observation_epoch(row), observation_value(row))
        for row in observations
        if observation_epoch(row) is not None and observation_value(row) is not None
    )
    ceiling = float(quiescence_percent)
    result = []
    for event in events:
        item = dict(event)
        start = event_epoch(event, "start_utc")
        end = event_epoch(event, "end_utc")
        candidates = [
            (timestamp, value)
            for timestamp, value in points
            if start is not None and end is not None and start <= timestamp <= end
        ]
        if not candidates:
            item["negative_window_peak_utc"] = ""
            item["negative_window_peak_cpu_percent"] = ""
            item["negative_window_observations"] = 0
            item["negative_window_status"] = "NO_OBSERVATION"
        else:
            peak_timestamp, peak_value = max(candidates, key=lambda point: (point[1], -point[0]))
            item["negative_window_peak_utc"] = utc_iso(peak_timestamp)
            item["negative_window_peak_cpu_percent"] = round(peak_value, 6)
            item["negative_window_observations"] = len(candidates)
            item["negative_window_status"] = "QUIESCENT" if peak_value < ceiling else "NOT_QUIESCENT"
        item["quiescence_ceiling_percent"] = ceiling
        result.append(item)
    return result


def validate_ground_truth(events):
    """Validate the independent ground truth for every event window.

    Positive windows must show an observed CPU peak; negative windows must be
    quiescent. Returns a validation record with per-class counts and an overall
    validity flag. A run whose ground truth is not fully validated must not be used
    for detection-quality claims.
    """
    positives = []
    negatives = []
    for event in events:
        label = str(event.get("quality_label", "")).lower()
        if label == "positive":
            positives.append(event)
        elif label == "negative":
            negatives.append(event)
    positive_observed = sum(1 for event in positives if event.get("peak_observation_status") == "OBSERVED")
    positive_unobserved = len(positives) - positive_observed
    negative_quiescent = sum(1 for event in negatives if event.get("negative_window_status") == "QUIESCENT")
    negative_not_quiescent = sum(1 for event in negatives if event.get("negative_window_status") == "NOT_QUIESCENT")
    negative_unobserved = sum(1 for event in negatives if event.get("negative_window_status") == "NO_OBSERVATION")
    reasons = []
    if not positives:
        reasons.append("no positive window with independent ground truth")
    if positive_unobserved:
        reasons.append("{} positive window(s) without an observed independent CPU peak".format(positive_unobserved))
    if not negatives:
        reasons.append("no negative window, so the false-positive rate is not identifiable")
    if negative_not_quiescent:
        reasons.append("{} negative window(s) were not quiescent and cannot be used as true negatives".format(negative_not_quiescent))
    if negative_unobserved:
        reasons.append("{} negative window(s) had no independent observation".format(negative_unobserved))
    return {
        "positive_windows": len(positives),
        "positive_windows_observed": positive_observed,
        "positive_windows_unobserved": positive_unobserved,
        "negative_windows": len(negatives),
        "negative_windows_quiescent": negative_quiescent,
        "negative_windows_not_quiescent": negative_not_quiescent,
        "negative_windows_unobserved": negative_unobserved,
        "ground_truth_valid": not reasons,
        "ground_truth_invalid_reasons": reasons,
        "ground_truth_method": "independent /proc/stat CPU observations attached to workload-labelled windows",
    }


def validate_detection_metrics(result):
    """Check internal consistency of a detection result set.

    Returns a list of error strings; an empty list means the precision, recall,
    false-positive-rate, false-negative-rate and delay values are internally
    consistent with the underlying counts.
    """
    errors = []
    positives = int(result.get("positive_events", 0) or 0)
    negatives = int(result.get("negative_windows", 0) or 0)
    tp = int(result.get("tp_events", 0) or 0)
    fn = int(result.get("fn_events", 0) or 0)
    fp = int(result.get("fp_detection_intervals", 0) or 0)
    tn = int(result.get("tn_negative_windows", 0) or 0)
    fp_negative = int(result.get("fp_negative_windows", 0) or 0)
    detection_intervals = int(result.get("detection_intervals", 0) or 0)
    if tp + fn != positives:
        errors.append("tp+fn ({}+{}) does not equal positive_events ({})".format(tp, fn, positives))
    if tn + fp_negative != negatives:
        errors.append("tn+fp_negative ({}+{}) does not equal negative_windows ({})".format(tn, fp_negative, negatives))
    # One detection interval may legitimately cover several negative windows, so the
    # number of FP intervals can be smaller than the number of FP negative windows
    # (observed in the V4 pilot at High load); only the total-interval bound applies.
    if detection_intervals and fp > detection_intervals:
        errors.append("fp_detection_intervals ({}) exceeds detection_intervals ({})".format(fp, detection_intervals))
    if tp > positives:
        errors.append("tp ({}) exceeds positive_events ({})".format(tp, positives))
    recall = result.get("recall")
    precision = result.get("precision")
    fpr = result.get("false_positive_rate")
    fnr = result.get("false_negative_rate")
    if positives == 0 and recall is not None:
        errors.append("recall must be undefined when there are no positive events")
    if positives > 0:
        if recall is None or abs(recall - tp / positives) > 1e-9:
            errors.append("recall {} is inconsistent with tp/positive_events".format(recall))
    if (tp + fp) == 0 and precision is not None:
        errors.append("precision must be undefined when there are no detections")
    if (tp + fp) > 0:
        if precision is None or abs(precision - tp / (tp + fp)) > 1e-9:
            errors.append("precision {} is inconsistent with tp/(tp+fp)".format(precision))
    if negatives > 0:
        if fpr is None or abs(fpr - fp_negative / negatives) > 1e-9:
            errors.append("false_positive_rate {} is inconsistent with fp_negative/negative_windows".format(fpr))
    else:
        if fpr is not None:
            errors.append("false_positive_rate must be undefined when there are no negative windows")
    if positives > 0:
        if fnr is None or abs(fnr - fn / positives) > 1e-9:
            errors.append("false_negative_rate {} is inconsistent with fn/positive_events".format(fnr))
    delay = result.get("detection_delay_mean_s")
    if delay is not None and delay < 0:
        errors.append("detection_delay_mean_s must not be negative")
    return errors


def normalized_events(events):
    positives = []
    negatives = []
    for index, event in enumerate(events):
        start = event_epoch(event, "start_utc")
        end = event_epoch(event, "end_utc")
        if start is None or end is None or end < start:
            continue
        item = dict(event)
        item["_ground_truth_index"] = index
        item["_start_s"] = start
        item["_end_s"] = end
        label = str(event.get("quality_label", "")).lower()
        if label == "positive" or (not label and event.get("event_type") == "cpu_spike"):
            positives.append(item)
        elif label == "negative":
            negatives.append(item)
    return sorted(positives, key=lambda event: event["_start_s"]), sorted(negatives, key=lambda event: event["_start_s"])


def safe_ratio(numerator, denominator):
    return numerator / denominator if denominator else None


def evaluate_detections(events, intervals, match_window_s=30.0):
    positives, negatives = normalized_events(events)
    detections = sorted((float(start), float(end)) for start, end in intervals)
    matched_positive = set()
    matched_detections = {}
    detection_records = []
    delays = []
    for detection_index, (start, end) in enumerate(detections):
        candidates = [
            event
            for index, event in enumerate(positives)
            if index not in matched_positive and event["_start_s"] <= start <= event["_end_s"] + match_window_s
        ]
        if candidates:
            event = min(candidates, key=lambda item: (item["_start_s"], item["_end_s"]))
            positive_index = positives.index(event)
            matched_positive.add(positive_index)
            delay = start - event["_start_s"]
            delays.append(delay)
            matched_detections[detection_index] = positive_index
            detection_records.append(
                {
                    "detection_index": detection_index,
                    "detection_start_s": start,
                    "detection_end_s": end,
                    "classification": "TP",
                    "matched_event_id": event.get("event_id", ""),
                    "matched_positive_index": positive_index,
                    "delay_s": delay,
                }
            )
        else:
            detection_records.append(
                {
                    "detection_index": detection_index,
                    "detection_start_s": start,
                    "detection_end_s": end,
                    "classification": "FP",
                    "matched_event_id": "",
                    "matched_positive_index": "",
                    "delay_s": "",
                }
            )

    event_records = []
    for index, event in enumerate(positives):
        matching = [record for record in detection_records if record["matched_positive_index"] == index]
        matched = bool(matching)
        event_records.append(
            {
                "event_id": event.get("event_id", ""),
                "event_type": event.get("event_type", ""),
                "quality_label": "positive",
                "event_start_s": event["_start_s"],
                "event_end_s": event["_end_s"],
                "observed_peak_utc": event.get("observed_peak_utc", ""),
                "observed_peak_cpu_percent": event.get("observed_peak_cpu_percent", ""),
                "classification": "TP" if matched else "FN",
                "matched_detection_index": matching[0]["detection_index"] if matching else "",
                "detection_delay_s": matching[0]["delay_s"] if matching else "",
            }
        )

    fp_negative_windows = 0
    tn = 0
    for event in negatives:
        overlapping = [
            detection
            for detection in detections
            if detection[1] >= event["_start_s"] and detection[0] <= event["_end_s"]
        ]
        classification = "FP" if overlapping else "TN"
        if overlapping:
            fp_negative_windows += 1
        else:
            tn += 1
        event_records.append(
            {
                "event_id": event.get("event_id", ""),
                "event_type": event.get("event_type", ""),
                "quality_label": "negative",
                "event_start_s": event["_start_s"],
                "event_end_s": event["_end_s"],
                "observed_peak_utc": event.get("observed_peak_utc", ""),
                "observed_peak_cpu_percent": event.get("observed_peak_cpu_percent", ""),
                "classification": classification,
                "matched_detection_index": "",
                "detection_delay_s": "",
            }
        )

    tp = len(matched_positive)
    fn = len(positives) - tp
    fp = sum(1 for record in detection_records if record["classification"] == "FP")
    duplicate_unmatched = 0
    for record in detection_records:
        if record["classification"] != "FP":
            continue
        if any(event["_start_s"] <= record["detection_start_s"] <= event["_end_s"] + match_window_s for event in positives):
            duplicate_unmatched += 1
    negative_total = fp_negative_windows + tn
    return {
        "tp_events": tp,
        "fp_detection_intervals": fp,
        "fn_events": fn,
        "tn_negative_windows": tn,
        "fp_negative_windows": fp_negative_windows,
        "positive_events": len(positives),
        "negative_windows": negative_total,
        "detection_intervals": len(detections),
        "duplicate_unmatched_detections_in_positive_windows": duplicate_unmatched,
        "recall": safe_ratio(tp, tp + fn),
        "precision": safe_ratio(tp, tp + fp),
        "false_positive_rate": safe_ratio(fp_negative_windows, negative_total),
        "false_negative_rate": safe_ratio(fn, tp + fn),
        "detection_delay_mean_s": sum(delays) / len(delays) if delays else None,
        "detection_delay_median_s": sorted(delays)[len(delays) // 2] if delays and len(delays) % 2 else ((sorted(delays)[len(delays) // 2 - 1] + sorted(delays)[len(delays) // 2]) / 2 if delays else None),
        "event_records": event_records,
        "detection_records": detection_records,
    }


def aggregate_metrics(records):
    tp = sum(record["tp_events"] for record in records)
    fp = sum(record["fp_detection_intervals"] for record in records)
    fn = sum(record["fn_events"] for record in records)
    tn = sum(record["tn_negative_windows"] for record in records)
    fp_negative = sum(record["fp_negative_windows"] for record in records)
    delays = [delay for record in records for delay in record.get("_delays", [])]
    return {
        "tp_events": tp,
        "fp_detection_intervals": fp,
        "fn_events": fn,
        "tn_negative_windows": tn,
        "fp_negative_windows": fp_negative,
        "positive_events": tp + fn,
        "negative_windows": tn + fp_negative,
        "detection_intervals": sum(record["detection_intervals"] for record in records),
        "duplicate_unmatched_detections_in_positive_windows": sum(record["duplicate_unmatched_detections_in_positive_windows"] for record in records),
        "recall": safe_ratio(tp, tp + fn),
        "precision": safe_ratio(tp, tp + fp),
        "false_positive_rate": safe_ratio(fp_negative, fp_negative + tn),
        "false_negative_rate": safe_ratio(fn, tp + fn),
        "detection_delay_mean_s": sum(delays) / len(delays) if delays else None,
        "detection_delay_median_s": sorted(delays)[len(delays) // 2] if delays and len(delays) % 2 else ((sorted(delays)[len(delays) // 2 - 1] + sorted(delays)[len(delays) // 2]) / 2 if delays else None),
    }
