import json
import math
import re
import statistics
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from utils import ensure_dir, parse_iso, safe_float, sha256_text, utc_iso


EPSILON = 1e-9
CPU_SPIKE_THRESHOLD = 80.0

POLICY_DEFAULTS = {
    "config_version": "ccto-default",
    "enabled": True,
    "min_interval_s": 5.0,
    "max_interval_s": 30.0,
    "interval_step_s": 5.0,
    "cost_budget_samples_per_hour": 720.0,
    "quality_min_event_recall": None,
    "quality_min_mae": None,
    "quality_min_proxy": 0.6,
    "hysteresis_margin": 0.1,
    "dwell_s": 300.0,
    "rollback_window_s": 600.0,
    "rollback_proxy_drop": 0.1,
    "volatility_window_s": 60.0,
    "volatility_scale": 20.0,
    "volatility_weight": 0.4,
    "spike_weight": 0.4,
    "missing_weight": 0.2,
    "quality_tau_s": 45.0,
    "quality_risk_sensitivity": 2.0,
    "disable_hysteresis": False,
    "disable_dwell": False,
    "disable_rollback": False,
}


def _round(value):
    return round(float(value), 6)


def _clip(value, low=0.0, high=1.0):
    return max(low, min(high, float(value)))


def _float_or(value, default=None):
    parsed = safe_float(value, None)
    return float(parsed) if parsed is not None else default


def _canonical_hash(payload):
    text = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return sha256_text(text)


def _timestamp_to_seconds(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        seconds = float(value)
        return seconds, utc_iso(seconds)
    parsed = parse_iso(value)
    if parsed is not None:
        return parsed.timestamp(), utc_iso(parsed)
    try:
        seconds = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("timestamp must be RFC 3339 text or numeric epoch seconds") from exc
    return seconds, utc_iso(seconds)


def _row_timestamp_ms(row):
    raw = row.get("timestamp_unix_ms", "")
    text = str(raw).strip()
    if text.isdigit():
        return int(text)
    parsed = parse_iso(row.get("timestamp_utc"))
    return int(parsed.timestamp() * 1000) if parsed is not None else None


def features_from_samples(rows, window_s):
    window = max(float(window_s), 0.0)
    parsed = []
    for row in rows or []:
        timestamp_ms = _row_timestamp_ms(row)
        if timestamp_ms is not None:
            parsed.append((timestamp_ms, row))
    empty = {
        "window_s": _round(window),
        "window_start_ms": "",
        "window_end_ms": "",
        "sample_count": 0,
        "cadence_sample_count": 0,
        "series_count": 0,
        "expected_samples": 0,
        "missing_samples": 0,
        "missing_sample_rate": 0.0,
        "observed_interval_s": "",
        "cpu_sample_count": 0,
        "cpu_utilization_mean": 0.0,
        "cpu_utilization_volatility": 0.0,
        "spike_pressure": 0.0,
    }
    if not parsed:
        return empty
    parsed.sort(key=lambda item: (item[0], str(item[1].get("series_id", "")), str(item[1].get("metric_name", ""))))
    end_ms = parsed[-1][0]
    start_ms = end_ms - int(round(window * 1000.0)) if window > 0 else parsed[0][0]
    window_rows = [(timestamp_ms, row) for timestamp_ms, row in parsed if start_ms <= timestamp_ms <= end_ms]
    if not window_rows:
        return empty
    cadence_rows = [(timestamp_ms, row) for timestamp_ms, row in window_rows if row.get("metric_name") == "up"]
    if not cadence_rows:
        cadence_rows = window_rows
    cadence_timestamps = sorted(timestamp_ms for timestamp_ms, _ in cadence_rows)
    deltas = [(later - earlier) / 1000.0 for earlier, later in zip(cadence_timestamps, cadence_timestamps[1:]) if later > earlier]
    configured_intervals = []
    for _, row in cadence_rows:
        value = _float_or(row.get("scrape_interval_s"))
        if value is not None and value > 0:
            configured_intervals.append(value)
    if deltas:
        observed_interval = statistics.median(deltas)
    elif configured_intervals:
        observed_interval = statistics.median(configured_intervals)
    else:
        observed_interval = window if window > 0 else 1.0
    observed_interval = max(observed_interval, EPSILON)
    expected = int(math.floor(window / observed_interval)) + 1 if window > 0 else len(cadence_rows)
    observed = len(cadence_rows)
    missing = max(0, expected - observed)
    missing_rate = missing / expected if expected > 0 else 0.0
    cpu_values = []
    for _, row in window_rows:
        if row.get("metric_name") != "cpu_utilization":
            continue
        value = _float_or(row.get("sample_value"))
        if value is not None:
            cpu_values.append(value)
    volatility = statistics.pstdev(cpu_values) if len(cpu_values) > 1 else 0.0
    cpu_mean = statistics.fmean(cpu_values) if cpu_values else 0.0
    excess = [value - CPU_SPIKE_THRESHOLD for value in cpu_values if value >= CPU_SPIKE_THRESHOLD]
    spike_pressure = 0.0
    if cpu_values:
        fraction = len(excess) / len(cpu_values)
        severity = min(1.0, sum(excess) / (len(cpu_values) * 20.0)) if excess else 0.0
        spike_pressure = _clip(fraction + severity)
    series = set()
    for _, row in window_rows:
        series.add((str(row.get("metric_name", "")), str(row.get("series_id", ""))))
    return {
        "window_s": _round(window),
        "window_start_ms": int(start_ms),
        "window_end_ms": int(end_ms),
        "sample_count": len(window_rows),
        "cadence_sample_count": observed,
        "series_count": len(series),
        "expected_samples": expected,
        "missing_samples": missing,
        "missing_sample_rate": _round(missing_rate),
        "observed_interval_s": _round(observed_interval),
        "cpu_sample_count": len(cpu_values),
        "cpu_utilization_mean": _round(cpu_mean),
        "cpu_utilization_volatility": _round(volatility),
        "spike_pressure": _round(spike_pressure),
    }


@dataclass
class CandidateEvaluation:
    interval_s: float
    cost_samples_per_hour: float
    quality_proxy: float
    budget_ok: bool
    quality_ok: bool
    feasible: bool

    def to_dict(self):
        return {
            "interval_s": _round(self.interval_s),
            "cost_samples_per_hour": _round(self.cost_samples_per_hour),
            "quality_proxy": _round(self.quality_proxy),
            "budget_ok": bool(self.budget_ok),
            "quality_ok": bool(self.quality_ok),
            "feasible": bool(self.feasible),
        }


@dataclass
class DecisionRecord:
    timestamp: str
    decision_index: int
    input_features: Dict[str, Any]
    candidates: List[Dict[str, Any]]
    chosen_interval_s: Optional[float]
    previous_interval_s: Optional[float]
    chosen_cost_samples_per_hour: Optional[float]
    chosen_quality_proxy: Optional[float]
    current_interval_cost_samples_per_hour: Optional[float]
    current_interval_quality_proxy: Optional[float]
    reason_codes: List[str]
    policy_checksum: str
    config_version: str
    rollback_status: str
    result_label: str
    quality_proxy_validated: bool
    budget_samples_per_hour: float
    quality_min_proxy: float
    hysteresis_margin: float
    dwell_s: float

    def to_dict(self):
        return asdict(self)


class CCTOConfig:
    def __init__(self, policy=None, config_path=None):
        payload = dict(policy or {})
        if isinstance(payload.get("policy"), dict):
            payload = dict(payload["policy"])
        version = payload.get("config_version", POLICY_DEFAULTS["config_version"])
        payload["config_version"] = str(version)
        self.config_path = str(Path(config_path).resolve()) if config_path else ""
        self.policy = payload
        self.checksum = _canonical_hash(payload)
        self.config_version = str(payload.get("config_version", POLICY_DEFAULTS["config_version"]))
        self.enabled = bool(payload.get("enabled", POLICY_DEFAULTS["enabled"]))
        self.min_interval_s = self._positive(payload, "min_interval_s", POLICY_DEFAULTS["min_interval_s"])
        self.max_interval_s = self._positive(payload, "max_interval_s", POLICY_DEFAULTS["max_interval_s"])
        self.interval_step_s = self._positive(payload, "interval_step_s", POLICY_DEFAULTS["interval_step_s"])
        self.budget = self._positive(payload, "cost_budget_samples_per_hour", POLICY_DEFAULTS["cost_budget_samples_per_hour"])
        self.quality_min_event_recall = payload.get("quality_min_event_recall", POLICY_DEFAULTS["quality_min_event_recall"])
        self.quality_min_mae = payload.get("quality_min_mae", POLICY_DEFAULTS["quality_min_mae"])
        self.quality_min_proxy = self._unit(payload, "quality_min_proxy", POLICY_DEFAULTS["quality_min_proxy"])
        self.hysteresis_margin = self._unit(payload, "hysteresis_margin", POLICY_DEFAULTS["hysteresis_margin"], high=1.0)
        self.dwell_s = self._nonnegative(payload, "dwell_s", POLICY_DEFAULTS["dwell_s"])
        self.rollback_window_s = self._nonnegative(payload, "rollback_window_s", POLICY_DEFAULTS["rollback_window_s"])
        self.rollback_proxy_drop = self._unit(payload, "rollback_proxy_drop", POLICY_DEFAULTS["rollback_proxy_drop"])
        self.volatility_window_s = self._nonnegative(payload, "volatility_window_s", POLICY_DEFAULTS["volatility_window_s"])
        self.volatility_scale = self._positive(payload, "volatility_scale", POLICY_DEFAULTS["volatility_scale"])
        self.volatility_weight = self._nonnegative(payload, "volatility_weight", POLICY_DEFAULTS["volatility_weight"])
        self.spike_weight = self._nonnegative(payload, "spike_weight", POLICY_DEFAULTS["spike_weight"])
        self.missing_weight = self._nonnegative(payload, "missing_weight", POLICY_DEFAULTS["missing_weight"])
        self.quality_tau_s = self._positive(payload, "quality_tau_s", POLICY_DEFAULTS["quality_tau_s"])
        self.quality_risk_sensitivity = self._nonnegative(payload, "quality_risk_sensitivity", POLICY_DEFAULTS["quality_risk_sensitivity"])
        self.disable_hysteresis = bool(payload.get("disable_hysteresis", POLICY_DEFAULTS["disable_hysteresis"]))
        self.disable_dwell = bool(payload.get("disable_dwell", POLICY_DEFAULTS["disable_dwell"]))
        self.disable_rollback = bool(payload.get("disable_rollback", POLICY_DEFAULTS["disable_rollback"]))
        if self.max_interval_s + EPSILON < self.min_interval_s:
            raise ValueError("max_interval_s must be greater than or equal to min_interval_s")

    @staticmethod
    def _number(payload, key, default):
        value = _float_or(payload.get(key), default)
        if value is None:
            raise ValueError(key + " must be numeric")
        return float(value)

    @classmethod
    def _positive(cls, payload, key, default):
        value = cls._number(payload, key, default)
        if value <= 0:
            raise ValueError(key + " must be positive")
        return value

    @classmethod
    def _nonnegative(cls, payload, key, default):
        value = cls._number(payload, key, default)
        if value < 0:
            raise ValueError(key + " must be non-negative")
        return value

    @classmethod
    def _unit(cls, payload, key, default, high=1.0):
        value = cls._number(payload, key, default)
        if value < 0 or value > high:
            raise ValueError(key + " must be between 0 and " + str(high))
        return value

    def candidate_intervals(self):
        values = []
        interval = self.min_interval_s
        while interval <= self.max_interval_s + EPSILON:
            values.append(_round(interval))
            interval += self.interval_step_s
        if not values or abs(values[-1] - self.max_interval_s) > EPSILON:
            values.append(_round(self.max_interval_s))
        return values

    def cost_samples_per_hour(self, interval_s):
        return 3600.0 / float(interval_s)

    def quality_proxy(self, features, interval_s):
        volatility = _float_or(features.get("cpu_utilization_volatility"), 0.0) or 0.0
        spike_pressure = _float_or(features.get("spike_pressure"), 0.0) or 0.0
        missing_rate = _float_or(features.get("missing_sample_rate"), 0.0) or 0.0
        normalized_volatility = _clip(volatility / self.volatility_scale)
        risk = _clip(
            self.volatility_weight * normalized_volatility
            + self.spike_weight * spike_pressure
            + self.missing_weight * missing_rate
        )
        tau = max(self.min_interval_s, self.quality_tau_s / (1.0 + self.quality_risk_sensitivity * risk))
        return _clip(math.exp(-float(interval_s) / tau))

    def evaluate(self, features, interval_s):
        cost = self.cost_samples_per_hour(interval_s)
        proxy = self.quality_proxy(features, interval_s)
        budget_ok = cost <= self.budget + EPSILON
        quality_ok = proxy + EPSILON >= self.quality_min_proxy
        return CandidateEvaluation(interval_s, cost, proxy, budget_ok, quality_ok, budget_ok and quality_ok)


class CCTOController:
    def __init__(self, config, initial_interval_s=None):
        self.config = config if isinstance(config, CCTOConfig) else CCTOConfig(config)
        self._interval_s = None
        if initial_interval_s is not None:
            value = _float_or(initial_interval_s)
            if value is None or value <= 0:
                raise ValueError("initial_interval_s must be positive")
            self._interval_s = value
        self._observations = []
        self._decisions = []
        self._last_change_ts = None
        self._last_change_proxy = None
        self._last_rollback_ts = None

    def observe(self, timestamp, features):
        timestamp_s, timestamp_iso = _timestamp_to_seconds(timestamp)
        self._observations.append(
            {
                "timestamp": timestamp_iso,
                "timestamp_s": timestamp_s,
                "features": dict(features or {}),
            }
        )
        return self.state()

    def decide(self):
        if not self._observations:
            raise ValueError("observe must be called before decide")
        observation = self._observations[-1]
        timestamp_s = observation["timestamp_s"]
        features = observation["features"]
        candidates = [self.config.evaluate(features, interval) for interval in self.config.candidate_intervals()]
        if not candidates:
            raise ValueError("policy produced no candidate intervals")
        reason_codes = []
        budget_candidates = [candidate for candidate in candidates if candidate.budget_ok]
        feasible_candidates = [candidate for candidate in candidates if candidate.feasible]
        if feasible_candidates:
            target = max(feasible_candidates, key=lambda candidate: (candidate.interval_s, candidate.quality_proxy))
        elif budget_candidates:
            target = min(budget_candidates, key=lambda candidate: (candidate.interval_s, -candidate.quality_proxy))
            reason_codes.append("QUALITY_PROXY_CONSTRAINT_UNMET")
        else:
            target = min(candidates, key=lambda candidate: candidate.interval_s)
            reason_codes.extend(["BUDGET_CONSTRAINT_UNMET", "QUALITY_PROXY_CONSTRAINT_UNMET"])
        if any(not candidate.budget_ok for candidate in candidates):
            reason_codes.append("BUDGET_CONSTRAINT_ACTIVE")
        if any(not candidate.quality_ok for candidate in candidates):
            reason_codes.append("QUALITY_PROXY_CONSTRAINT_ACTIVE")
        previous = self._interval_s
        current_proxy = self.config.quality_proxy(features, previous) if previous is not None else None
        current_cost = self.config.cost_samples_per_hour(previous) if previous is not None else None
        rollback_status = "NONE"
        violations = []
        if previous is not None and current_cost > self.config.budget + EPSILON:
            violations.append("BUDGET_VIOLATION")
        if previous is not None and current_proxy + EPSILON < self.config.quality_min_proxy:
            violations.append("QUALITY_PROXY_VIOLATION")
        if (
            previous is not None
            and self._last_change_ts is not None
            and self._last_change_proxy is not None
            and 0 <= timestamp_s - self._last_change_ts <= self.config.rollback_window_s
            and current_proxy + self.config.rollback_proxy_drop < self._last_change_proxy
        ):
            violations.append("QUALITY_PROXY_DROP")
        if violations and self.config.disable_rollback:
            rollback_status = "ROLLBACK_DISABLED"
            reason_codes.append("ROLLBACK_DISABLED")
        if violations and not self.config.disable_rollback:
            rollback_target = self._rollback_target(candidates, budget_candidates, feasible_candidates)
            rollback_status = "ROLLED_BACK"
            reason_codes.extend("ROLLBACK_" + code for code in violations)
            reason_codes.append("ROLLBACK_TARGET_SELECTED")
            chosen = rollback_target.interval_s
            if abs(chosen - previous) <= EPSILON:
                reason_codes.append("ROLLBACK_ALREADY_AT_SAFE_INTERVAL")
            self._interval_s = chosen
            self._last_change_ts = timestamp_s
            self._last_change_proxy = rollback_target.quality_proxy
            self._last_rollback_ts = timestamp_s
            self._append_record(
                observation,
                candidates,
                chosen,
                previous,
                reason_codes,
                rollback_status,
                current_cost,
                current_proxy,
            )
            return self.state()
        if previous is None:
            chosen = target.interval_s
            reason_codes.insert(0, "INITIAL_SELECTION")
        else:
            chosen = target.interval_s
            blocked = False
            if abs(chosen - previous) <= EPSILON:
                reason_codes.append("NO_CHANGE")
            elif not self.config.enabled:
                chosen = previous
                blocked = True
                reason_codes.append("POLICY_DISABLED")
            elif (
                not self.config.disable_hysteresis
                and current_proxy is not None
                and abs(target.quality_proxy - current_proxy) + EPSILON < self.config.hysteresis_margin
            ):
                chosen = previous
                blocked = True
                reason_codes.append("HYSTERESIS_BLOCKED")
            elif (
                not self.config.disable_dwell
                and self._last_change_ts is not None
                and timestamp_s - self._last_change_ts < self.config.dwell_s
            ):
                chosen = previous
                blocked = True
                reason_codes.append("DWELL_BLOCKED")
            if not blocked and abs(chosen - previous) > EPSILON:
                reason_codes.append("INTERVAL_CHANGED")
        chosen_proxy = self.config.quality_proxy(features, chosen)
        if previous is None or abs(chosen - previous) > EPSILON:
            self._last_change_ts = timestamp_s
            self._last_change_proxy = chosen_proxy
        self._interval_s = chosen
        self._append_record(
            observation,
            candidates,
            chosen,
            previous,
            reason_codes,
            rollback_status,
            current_cost,
            current_proxy,
        )
        return self.state()

    @staticmethod
    def _rollback_target(candidates, budget_candidates, feasible_candidates):
        if feasible_candidates:
            return max(feasible_candidates, key=lambda candidate: (candidate.interval_s, candidate.quality_proxy))
        if budget_candidates:
            return min(budget_candidates, key=lambda candidate: (candidate.interval_s, -candidate.quality_proxy))
        return min(candidates, key=lambda candidate: candidate.interval_s)

    def _append_record(self, observation, candidates, chosen, previous, reason_codes, rollback_status, current_cost, current_proxy):
        chosen_proxy = self.config.quality_proxy(observation["features"], chosen)
        record = DecisionRecord(
            timestamp=observation["timestamp"],
            decision_index=len(self._decisions),
            input_features=dict(observation["features"]),
            candidates=[candidate.to_dict() for candidate in candidates],
            chosen_interval_s=_round(chosen) if chosen is not None else None,
            previous_interval_s=_round(previous) if previous is not None else None,
            chosen_cost_samples_per_hour=_round(self.config.cost_samples_per_hour(chosen)),
            chosen_quality_proxy=_round(chosen_proxy),
            current_interval_cost_samples_per_hour=_round(current_cost) if current_cost is not None else None,
            current_interval_quality_proxy=_round(current_proxy) if current_proxy is not None else None,
            reason_codes=list(reason_codes),
            policy_checksum=self.config.checksum,
            config_version=self.config.config_version,
            rollback_status=rollback_status,
            result_label="CCTO_DECISION",
            quality_proxy_validated=False,
            budget_samples_per_hour=_round(self.config.budget),
            quality_min_proxy=_round(self.config.quality_min_proxy),
            hysteresis_margin=_round(self.config.hysteresis_margin),
            dwell_s=_round(self.config.dwell_s),
        )
        self._decisions.append(record)

    def state(self):
        last = self._decisions[-1].to_dict() if self._decisions else {}
        return {
            "interval_s": _round(self._interval_s) if self._interval_s is not None else None,
            "previous_interval_s": last.get("previous_interval_s"),
            "last_change_timestamp": utc_iso(self._last_change_ts) if self._last_change_ts is not None else "",
            "last_change_proxy": _round(self._last_change_proxy) if self._last_change_proxy is not None else None,
            "last_rollback_timestamp": utc_iso(self._last_rollback_ts) if self._last_rollback_ts is not None else "",
            "observation_count": len(self._observations),
            "decision_count": len(self._decisions),
            "config_version": self.config.config_version,
            "policy_checksum": self.config.checksum,
            "rollback_status": last.get("rollback_status", "NONE"),
            "quality_proxy_validated": False,
        }

    def decision_log(self):
        return [record.to_dict() for record in self._decisions]

    def write_decision_log(self, path):
        return write_decision_log(path, self.decision_log())


def write_decision_log(path, records=None):
    destination = Path(path)
    ensure_dir(destination.parent)
    with destination.open("w", encoding="utf-8") as handle:
        for record in records or []:
            payload = record.to_dict() if hasattr(record, "to_dict") else record
            handle.write(json.dumps(payload, sort_keys=True, separators=(",", ":")) + "\n")
    return destination


def propose_collector_yaml(current_yaml_text, interval_s, job_name="node_exporter"):
    interval = _float_or(interval_s)
    if interval is None or interval <= 0:
        raise ValueError("interval_s must be positive")
    rendered = ("%g" % interval) + "s"
    lines = str(current_yaml_text).splitlines()
    target = str(job_name)
    in_job = False
    job_indent = None
    replaced = 0
    for i, line in enumerate(lines):
        m = re.match(r'^(\s*)-\s*job_name:\s*[\'"]?([^\'"\s#]+)[\'"]?\s*$', line)
        if m:
            indent = len(m.group(1))
            if in_job and indent <= (job_indent or 0):
                in_job = False
            if m.group(2) == target:
                in_job = True
                job_indent = indent
                continue
        if in_job:
            m2 = re.match(r'^(\s*)[A-Za-z0-9_-]+\s*:', line)
            if m2 and len(m2.group(1)) <= (job_indent or 0):
                in_job = False
            im = re.match(r'^(\s*scrape_interval\s*:\s*)([\'\"]?)([^\'\"#\s]+)\2(\s*(?:#.*)?)$', line)
            if im:
                lines[i] = im.group(1) + im.group(2) + rendered + im.group(2) + im.group(4)
                replaced += 1
                in_job = False
    if replaced == 0:
        pattern = re.compile(r"^(\s*scrape_interval\s*:\s*)(['\"]?)([^'\"#\s]+)\2(\s*(?:#.*)?)$")
        for i, line in enumerate(lines):
            match = pattern.match(line)
            if match:
                lines[i] = match.group(1) + match.group(2) + rendered + match.group(2) + match.group(4)
                replaced += 1
                break
    if replaced == 0:
        raise ValueError("no scrape_interval found for job " + target)
    header = "# CCTO STAGED PROPOSAL - NOT APPLIED\n# Apply requires human review.\n"
    return header + "\n".join(lines) + "\n"
