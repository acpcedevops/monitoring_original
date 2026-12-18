import json
import math
import re
import statistics
from pathlib import Path

from ccto import features_from_samples, propose_collector_yaml as _propose_collector_yaml
from utils import ensure_dir, parse_iso, safe_float, sha256_text, utc_iso

EPSILON = 1e-9
DEFAULT_POLICY = {
    "policy_version": "wato-v1",
    "enabled": True,
    "candidate_intervals_s": [5.0, 10.0, 15.0, 30.0],
    "min_interval_s": 5.0,
    "max_interval_s": 30.0,
    "cost_budget_samples_per_hour": 720.0,
    "quality_min_proxy": 0.4,
    "max_missing_sample_rate": 0.25,
    "max_query_latency_p95_ms": 1500.0,
    "max_overhead_cpu_percent": 25.0,
    "hysteresis_margin": 0.05,
    "cooldown_s": 30.0,
    "min_observations": 2,
    "rollback_window_s": 120.0,
    "rollback_proxy_drop": 0.15,
    "event_active_max_interval_s": 10.0,
    "volatility_scale": 20.0,
    "quality_tau_s": 45.0,
    "quality_risk_sensitivity": 2.0,
    "weights": {
        "missing": 0.15,
        "volatility": 0.15,
        "spike": 0.2,
        "event": 0.3,
        "latency": 0.1,
        "overhead": 0.1,
    },
    "disable_workload_awareness": False,
    "disable_quality_constraints": False,
    "disable_hysteresis": False,
    "disable_cooldown": False,
    "disable_rollback": False,
}

# Extension keys added after the V3 evidence was recorded. They are merged into a policy
# only when the policy file explicitly contains them, so the canonical checksum of every
# pre-existing policy file is unchanged and the V3 evidence stays reproducible.
EXTENDED_POLICY_DEFAULTS = {
    "disable_quality_floor": False,
    "disable_missing_ceiling": False,
    "disable_event_guard": False,
    "hysteresis_mode": "quality_proxy",
}


def _clip(value, low=0.0, high=1.0):
    return max(low, min(high, float(value)))


def _number(value, default=None):
    parsed = safe_float(value, None)
    return float(parsed) if parsed is not None else default


def _timestamp_seconds(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value), utc_iso(float(value))
    parsed = parse_iso(value)
    if parsed is None:
        try:
            seconds = float(value)
        except (TypeError, ValueError) as exc:
            raise ValueError("timestamp must be RFC 3339 text or numeric epoch seconds") from exc
        return seconds, utc_iso(seconds)
    return parsed.timestamp(), utc_iso(parsed)


def _canonical_hash(payload):
    return sha256_text(json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True))


def validate_policy(policy):
    errors = []
    warnings = []
    payload = dict(policy or {})
    if isinstance(payload.get("policy"), dict):
        payload = dict(payload["policy"])
    intervals = payload.get("candidate_intervals_s", DEFAULT_POLICY["candidate_intervals_s"])
    if not isinstance(intervals, list) or not intervals:
        errors.append("candidate_intervals_s must be a non-empty list")
        intervals = []
    parsed_intervals = []
    for item in intervals:
        value = _number(item)
        if value is None or value <= 0:
            errors.append("candidate_intervals_s values must be positive")
        else:
            parsed_intervals.append(value)
    if parsed_intervals:
        if len(set(parsed_intervals)) != len(parsed_intervals):
            errors.append("candidate_intervals_s must be unique")
        if parsed_intervals != sorted(parsed_intervals):
            errors.append("candidate_intervals_s must be sorted ascending")
        if 5.0 not in parsed_intervals or 10.0 not in parsed_intervals or 15.0 not in parsed_intervals or 30.0 not in parsed_intervals:
            warnings.append("WATO reference intervals 5/10/15/30s are not all present")
    for key in ("min_interval_s", "max_interval_s", "cost_budget_samples_per_hour", "quality_tau_s"):
        value = _number(payload.get(key, DEFAULT_POLICY[key]))
        if value is None or value <= 0:
            errors.append(key + " must be positive")
    min_interval = _number(payload.get("min_interval_s", DEFAULT_POLICY["min_interval_s"]))
    max_interval = _number(payload.get("max_interval_s", DEFAULT_POLICY["max_interval_s"]))
    if min_interval is not None and max_interval is not None and max_interval + EPSILON < min_interval:
        errors.append("max_interval_s must be greater than or equal to min_interval_s")
    for key in ("quality_min_proxy", "max_missing_sample_rate", "hysteresis_margin", "rollback_proxy_drop"):
        value = _number(payload.get(key, DEFAULT_POLICY[key]))
        if value is None or value < 0 or value > 1:
            errors.append(key + " must be between 0 and 1")
    for key in ("cooldown_s", "rollback_window_s", "max_query_latency_p95_ms", "max_overhead_cpu_percent",
                "volatility_scale", "quality_risk_sensitivity", "event_active_max_interval_s"):
        value = _number(payload.get(key, DEFAULT_POLICY[key]))
        if value is None or value < 0:
            errors.append(key + " must be non-negative")
    min_obs = payload.get("min_observations", DEFAULT_POLICY["min_observations"])
    try:
        if int(min_obs) != min_obs or int(min_obs) < 1:
            errors.append("min_observations must be a positive integer")
    except (TypeError, ValueError):
        errors.append("min_observations must be a positive integer")
    event_max = _number(payload.get("event_active_max_interval_s", DEFAULT_POLICY["event_active_max_interval_s"]))
    if event_max is not None and parsed_intervals and event_max not in parsed_intervals:
        warnings.append("event_active_max_interval_s is not a candidate interval")
    weights = payload.get("weights", DEFAULT_POLICY["weights"])
    if not isinstance(weights, dict):
        errors.append("weights must be an object")
    else:
        for key in DEFAULT_POLICY["weights"]:
            value = _number(weights.get(key, DEFAULT_POLICY["weights"][key]))
            if value is None or value < 0:
                errors.append("weights." + key + " must be non-negative")
    for key in ("disable_workload_awareness", "disable_quality_constraints", "disable_quality_floor",
                "disable_missing_ceiling", "disable_event_guard", "disable_hysteresis", "disable_cooldown",
                "disable_rollback"):
        if key in payload and not isinstance(payload[key], bool):
            errors.append(key + " must be a boolean")
    hysteresis_mode = payload.get("hysteresis_mode", EXTENDED_POLICY_DEFAULTS["hysteresis_mode"])
    if hysteresis_mode not in ("quality_proxy", "interval_log_ratio"):
        errors.append("hysteresis_mode must be 'quality_proxy' or 'interval_log_ratio'")
    return {"valid": not errors, "errors": errors, "warnings": warnings, "validated_at_utc": utc_iso()}


class WATOConfig:
    def __init__(self, policy=None, config_path=None):
        payload = dict(policy or {})
        if isinstance(payload.get("policy"), dict):
            payload = dict(payload["policy"])
        merged = json.loads(json.dumps(DEFAULT_POLICY))
        for key, value in payload.items():
            if key == "weights" and isinstance(value, dict):
                merged["weights"].update(value)
            else:
                merged[key] = value
        # Extension keys are merged only when the policy file explicitly declares them.
        # A pre-existing policy file therefore produces exactly the same canonical payload
        # and the same checksum as the value recorded in the V3 evidence.
        for key in EXTENDED_POLICY_DEFAULTS:
            if key not in payload:
                merged.pop(key, None)
        self.policy = merged
        self.checksum = _canonical_hash(merged)
        self.config_path = str(Path(config_path).resolve()) if config_path else ""
        self.validation = validate_policy(merged)
        if not self.validation["valid"]:
            raise ValueError("invalid WATO policy: " + "; ".join(self.validation["errors"]))
        self.policy_version = str(merged.get("policy_version", DEFAULT_POLICY["policy_version"]))
        self.enabled = bool(merged.get("enabled", True))
        self.candidate_intervals_s = [float(value) for value in merged["candidate_intervals_s"]]
        self.min_interval_s = float(merged["min_interval_s"])
        self.max_interval_s = float(merged["max_interval_s"])
        self.budget = float(merged["cost_budget_samples_per_hour"])
        self.quality_min_proxy = float(merged["quality_min_proxy"])
        self.max_missing_sample_rate = float(merged["max_missing_sample_rate"])
        self.max_query_latency_p95_ms = float(merged["max_query_latency_p95_ms"])
        self.max_overhead_cpu_percent = float(merged["max_overhead_cpu_percent"])
        self.hysteresis_margin = float(merged["hysteresis_margin"])
        self.cooldown_s = float(merged["cooldown_s"])
        self.min_observations = int(merged["min_observations"])
        self.rollback_window_s = float(merged["rollback_window_s"])
        self.rollback_proxy_drop = float(merged["rollback_proxy_drop"])
        self.event_active_max_interval_s = float(merged["event_active_max_interval_s"])
        self.volatility_scale = float(merged["volatility_scale"])
        self.quality_tau_s = float(merged["quality_tau_s"])
        self.quality_risk_sensitivity = float(merged["quality_risk_sensitivity"])
        self.weights = {key: float(merged["weights"].get(key, DEFAULT_POLICY["weights"][key])) for key in DEFAULT_POLICY["weights"]}
        self.disable_workload_awareness = bool(merged.get("disable_workload_awareness", False))
        self.disable_quality_constraints = bool(merged.get("disable_quality_constraints", False))
        self.disable_quality_floor = bool(merged.get("disable_quality_floor", EXTENDED_POLICY_DEFAULTS["disable_quality_floor"]))
        self.disable_missing_ceiling = bool(merged.get("disable_missing_ceiling", EXTENDED_POLICY_DEFAULTS["disable_missing_ceiling"]))
        self.disable_event_guard = bool(merged.get("disable_event_guard", EXTENDED_POLICY_DEFAULTS["disable_event_guard"]))
        self.disable_hysteresis = bool(merged.get("disable_hysteresis", False))
        self.disable_cooldown = bool(merged.get("disable_cooldown", False))
        self.disable_rollback = bool(merged.get("disable_rollback", False))
        self.hysteresis_mode = str(merged.get("hysteresis_mode", EXTENDED_POLICY_DEFAULTS["hysteresis_mode"]))
        if self.hysteresis_mode not in ("quality_proxy", "interval_log_ratio"):
            raise ValueError("hysteresis_mode must be 'quality_proxy' or 'interval_log_ratio'")
        self.ablation_id = str(merged.get("ablation_id", "A5_COMPLETE"))

    def cost_samples_per_hour(self, interval_s):
        return 3600.0 / float(interval_s)

    def quality_floor_disabled(self):
        """Quality-floor constraint disabled by the legacy aggregate switch or the dedicated switch."""
        return self.disable_quality_constraints or self.disable_quality_floor

    def missing_ceiling_disabled(self):
        """Missing-sample ceiling disabled by the legacy aggregate switch or the dedicated switch."""
        return self.disable_quality_constraints or self.disable_missing_ceiling

    def event_guard_disabled(self):
        """Event-active guard disabled by the legacy aggregate switch or the dedicated switch."""
        return self.disable_quality_constraints or self.disable_event_guard

    def violation_checks_disabled(self):
        """Legacy aggregate switch also suppresses the latency, overhead and proxy-drop rollback checks.

        The dedicated switches (``disable_quality_floor``, ``disable_missing_ceiling``,
        ``disable_event_guard``) each suppress only their own constraint, so the legacy
        aggregate switch keeps exactly the behaviour recorded by the executed V3 evidence.
        """
        return self.disable_quality_constraints

    def hysteresis_blocked(self, target_candidate, current_candidate, previous_interval_s):
        """Return True when the hysteresis margin blocks the transition to the target interval.

        ``hysteresis_mode`` selects the rule:
          * ``quality_proxy`` (default, and the rule used by the executed V3 evidence):
            block when the quality-proxy difference between target and current is below the margin.
          * ``interval_log_ratio``:
            block when ``abs(log(target / previous))`` is below the margin. This is the rule
            described in the published algorithm pseudocode.
        """
        if self.hysteresis_mode == "interval_log_ratio":
            if previous_interval_s is None or previous_interval_s <= 0:
                return False
            ratio = abs(math.log(max(float(target_candidate["interval_s"]), EPSILON) / float(previous_interval_s)))
            return ratio + EPSILON < self.hysteresis_margin
        reference = current_candidate if current_candidate else target_candidate
        return abs(target_candidate["quality_proxy"] - reference["quality_proxy"]) + EPSILON < self.hysteresis_margin

    def risk_components(self, features, signals):
        missing = _clip(_number(features.get("missing_sample_rate"), 0.0) or 0.0)
        volatility = 0.0 if self.disable_workload_awareness else _clip((_number(features.get("cpu_utilization_volatility"), 0.0) or 0.0) / self.volatility_scale)
        spike = 0.0 if self.disable_workload_awareness else _clip(_number(features.get("spike_pressure"), 0.0) or 0.0)
        event = 0.0 if self.disable_workload_awareness else (1.0 if signals.get("event_active") else 0.0)
        latency = 0.0
        if self.max_query_latency_p95_ms > 0:
            latency = _clip((_number(signals.get("query_latency_p95_ms"), 0.0) or 0.0) / self.max_query_latency_p95_ms)
        overhead = 0.0
        if self.max_overhead_cpu_percent > 0:
            overhead = _clip((_number(signals.get("overhead_cpu_percent"), 0.0) or 0.0) / self.max_overhead_cpu_percent)
        components = {
            "missing": missing,
            "volatility": volatility,
            "spike": spike,
            "event": event,
            "latency": latency,
            "overhead": overhead,
        }
        risk = _clip(sum(self.weights[key] * components[key] for key in components))
        return risk, components

    def quality_proxy(self, risk, interval_s):
        tau = max(self.min_interval_s, self.quality_tau_s / (1.0 + self.quality_risk_sensitivity * risk))
        return _clip(math.exp(-float(interval_s) / tau))

    def evaluate(self, features, signals, interval_s):
        risk, components = self.risk_components(features, signals)
        proxy = self.quality_proxy(risk, interval_s)
        cost = self.cost_samples_per_hour(interval_s)
        budget_ok = cost <= self.budget + EPSILON
        quality_ok = True if self.quality_floor_disabled() else proxy + EPSILON >= self.quality_min_proxy
        event_active = bool(signals.get("event_active")) and not self.disable_workload_awareness
        event_guard_ok = True if self.event_guard_disabled() else (not event_active or interval_s <= self.event_active_max_interval_s + EPSILON)
        missing_rate = _number(features.get("missing_sample_rate"), 0.0) or 0.0
        missing_ok = True if self.missing_ceiling_disabled() else missing_rate <= self.max_missing_sample_rate + EPSILON
        return {
            "interval_s": round(float(interval_s), 6),
            "cost_samples_per_hour": round(cost, 6),
            "quality_proxy": round(proxy, 6),
            "risk_score": round(risk, 6),
            "risk_components": components,
            "budget_ok": bool(budget_ok),
            "quality_ok": bool(quality_ok),
            "event_guard_ok": bool(event_guard_ok),
            "missing_ok": bool(missing_ok),
            "feasible": bool(budget_ok and quality_ok and event_guard_ok),
        }


class WATOController:
    def __init__(self, config, initial_interval_s=None):
        self.config = config if isinstance(config, WATOConfig) else WATOConfig(config)
        self._interval_s = None
        if initial_interval_s is not None:
            value = _number(initial_interval_s)
            if value is None or value <= 0:
                raise ValueError("initial_interval_s must be positive")
            self._interval_s = float(value)
        self._observations = []
        self._decisions = []
        self._last_change_ts = None
        self._last_change_proxy = None
        self._last_rollback_ts = None

    def observe(self, timestamp, features, signals=None):
        timestamp_s, timestamp_iso = _timestamp_seconds(timestamp)
        self._observations.append(
            {
                "timestamp": timestamp_iso,
                "timestamp_s": timestamp_s,
                "features": dict(features or {}),
                "signals": dict(signals or {}),
            }
        )
        return self.state()

    def decide(self):
        if not self._observations:
            raise ValueError("observe must be called before decide")
        observation = self._observations[-1]
        timestamp_s = observation["timestamp_s"]
        features = observation["features"]
        signals = observation["signals"]
        candidates = [
            self.config.evaluate(features, signals, interval)
            for interval in self.config.candidate_intervals_s
        ]
        if not candidates:
            raise ValueError("policy produced no candidate intervals")
        feasible = [candidate for candidate in candidates if candidate["feasible"]]
        budget_candidates = [candidate for candidate in candidates if candidate["budget_ok"]]
        reason_codes = []
        if feasible:
            target = max(feasible, key=lambda candidate: candidate["interval_s"])
        elif budget_candidates:
            target = min(budget_candidates, key=lambda candidate: candidate["interval_s"])
            reason_codes.append("QUALITY_CONSTRAINT_UNMET")
        else:
            target = min(candidates, key=lambda candidate: candidate["interval_s"])
            reason_codes.extend(["BUDGET_CONSTRAINT_UNMET", "QUALITY_CONSTRAINT_UNMET"])
        if any(not candidate["budget_ok"] for candidate in candidates):
            reason_codes.append("BUDGET_CONSTRAINT_ACTIVE")
        if not self.config.quality_floor_disabled() and any(not candidate["quality_ok"] for candidate in candidates):
            reason_codes.append("QUALITY_CONSTRAINT_ACTIVE")
        if self.config.disable_workload_awareness:
            reason_codes.append("WORKLOAD_AWARENESS_DISABLED")
        elif signals.get("event_active"):
            reason_codes.append("EVENT_ACTIVE")
        if self.config.disable_quality_constraints:
            reason_codes.append("QUALITY_CONSTRAINTS_DISABLED")
        elif self.config.quality_floor_disabled():
            reason_codes.append("QUALITY_FLOOR_DISABLED")
        elif self.config.missing_ceiling_disabled():
            reason_codes.append("MISSING_CEILING_DISABLED")
        elif self.config.event_guard_disabled():
            reason_codes.append("EVENT_GUARD_DISABLED")
        if not self.config.missing_ceiling_disabled() and any(not candidate["missing_ok"] for candidate in candidates):
            reason_codes.append("MISSING_SAMPLE_CONSTRAINT_ACTIVE")

        previous = self._interval_s
        current_candidate = None
        if previous is not None:
            current_candidate = self.config.evaluate(features, signals, previous)
        violations = []
        if current_candidate is not None:
            if not current_candidate["budget_ok"]:
                violations.append("BUDGET_VIOLATION")
            if not self.config.quality_floor_disabled():
                event_aware = bool(signals.get("event_active")) and not self.config.disable_workload_awareness
                if not current_candidate["quality_ok"] and not event_aware:
                    violations.append("QUALITY_VIOLATION")
            if not self.config.missing_ceiling_disabled() and not current_candidate["missing_ok"]:
                violations.append("MISSING_SAMPLE_VIOLATION")
            if not self.config.violation_checks_disabled():
                latency = _number(signals.get("query_latency_p95_ms"), 0.0) or 0.0
                if latency > self.config.max_query_latency_p95_ms + EPSILON:
                    violations.append("QUERY_LATENCY_VIOLATION")
                overhead = _number(signals.get("overhead_cpu_percent"), 0.0) or 0.0
                if overhead > self.config.max_overhead_cpu_percent + EPSILON:
                    violations.append("OVERHEAD_VIOLATION")
                if (
                    self._last_change_ts is not None
                    and self._last_change_proxy is not None
                    and 0 <= timestamp_s - self._last_change_ts <= self.config.rollback_window_s
                    and current_candidate["quality_proxy"] + self.config.rollback_proxy_drop < self._last_change_proxy
                ):
                    violations.append("QUALITY_PROXY_DROP")

        rollback_status = "NONE"
        if violations and self.config.disable_rollback:
            rollback_status = "ROLLBACK_DISABLED"
            reason_codes.append("ROLLBACK_DISABLED")
        if violations and not self.config.disable_rollback:
            rollback_candidates = feasible or budget_candidates or candidates
            rollback_target = min(rollback_candidates, key=lambda candidate: candidate["interval_s"])
            chosen = rollback_target["interval_s"]
            rollback_status = "ROLLED_BACK"
            reason_codes.extend("ROLLBACK_" + code for code in violations)
            reason_codes.append("ROLLBACK_TARGET_SELECTED")
            if abs(chosen - previous) <= EPSILON:
                reason_codes.append("ROLLBACK_ALREADY_AT_SAFE_INTERVAL")
            self._interval_s = chosen
            self._last_change_ts = timestamp_s
            self._last_change_proxy = rollback_target["quality_proxy"]
            self._last_rollback_ts = timestamp_s
            self._append_record(observation, candidates, current_candidate, chosen, previous, reason_codes, rollback_status)
            return self.state()

        if previous is None:
            chosen = target["interval_s"]
            reason_codes.insert(0, "INITIAL_SELECTION")
        else:
            chosen = target["interval_s"]
            blocked = False
            if abs(chosen - previous) <= EPSILON:
                reason_codes.append("NO_CHANGE")
            elif not self.config.enabled:
                chosen = previous
                blocked = True
                reason_codes.append("POLICY_DISABLED")
            elif len(self._observations) < self.config.min_observations:
                chosen = previous
                blocked = True
                reason_codes.append("MIN_OBSERVATION_BLOCKED")
            elif (
                not self.config.disable_hysteresis
                and self.config.hysteresis_blocked(target, current_candidate or target, previous)
            ):
                chosen = previous
                blocked = True
                reason_codes.append("HYSTERESIS_BLOCKED")
            elif (
                not self.config.disable_cooldown
                and self._last_change_ts is not None
                and timestamp_s - self._last_change_ts < self.config.cooldown_s
            ):
                chosen = previous
                blocked = True
                reason_codes.append("COOLDOWN_BLOCKED")
            if not blocked and abs(chosen - previous) > EPSILON:
                reason_codes.append("INTERVAL_CHANGED")
        chosen_proxy = self.config.quality_proxy(
            self.config.risk_components(features, signals)[0], chosen
        )
        if previous is None or abs(chosen - previous) > EPSILON:
            self._last_change_ts = timestamp_s
            self._last_change_proxy = chosen_proxy
        self._interval_s = chosen
        self._append_record(observation, candidates, current_candidate, chosen, previous, reason_codes, rollback_status)
        return self.state()

    def _append_record(self, observation, candidates, current_candidate, chosen, previous, reason_codes, rollback_status):
        features = observation["features"]
        signals = observation["signals"]
        chosen_candidate = next(
            (candidate for candidate in candidates if abs(candidate["interval_s"] - chosen) <= EPSILON),
            None,
        )
        if chosen_candidate is None:
            chosen_candidate = self.config.evaluate(features, signals, chosen)
        record = {
            "timestamp": observation["timestamp"],
            "decision_index": len(self._decisions),
            "input_features": dict(features),
            "signals": dict(signals),
            "candidates": [dict(candidate) for candidate in candidates],
            "chosen_interval_s": round(float(chosen), 6),
            "previous_interval_s": round(float(previous), 6) if previous is not None else None,
            "chosen_cost_samples_per_hour": chosen_candidate["cost_samples_per_hour"],
            "chosen_quality_proxy": chosen_candidate["quality_proxy"],
            "chosen_risk_score": chosen_candidate["risk_score"],
            "current_interval_cost_samples_per_hour": current_candidate["cost_samples_per_hour"] if current_candidate else None,
            "current_interval_quality_proxy": current_candidate["quality_proxy"] if current_candidate else None,
            "current_interval_effective_s": signals.get("effective_interval_s"),
            "current_interval_verification_status": signals.get("effective_interval_status", ""),
            "reason_codes": list(reason_codes),
            "policy_checksum": self.config.checksum,
            "policy_version": self.config.policy_version,
            "ablation_id": self.config.ablation_id,
            "ablation_flags": {
                "disable_workload_awareness": self.config.disable_workload_awareness,
                "disable_quality_constraints": self.config.disable_quality_constraints,
                "disable_quality_floor": self.config.disable_quality_floor,
                "disable_missing_ceiling": self.config.disable_missing_ceiling,
                "disable_event_guard": self.config.disable_event_guard,
                "disable_hysteresis": self.config.disable_hysteresis,
                "disable_cooldown": self.config.disable_cooldown,
                "disable_rollback": self.config.disable_rollback,
            },
            "hysteresis_mode": self.config.hysteresis_mode,
            "rollback_status": rollback_status,
            "result_label": "WATO_DECISION",
            "quality_proxy_validated": False,
            "budget_samples_per_hour": round(self.config.budget, 6),
            "quality_min_proxy": round(self.config.quality_min_proxy, 6),
            "hysteresis_margin": round(self.config.hysteresis_margin, 6),
            "cooldown_s": round(self.config.cooldown_s, 6),
        }
        self._decisions.append(record)

    def state(self):
        last = dict(self._decisions[-1]) if self._decisions else {}
        return {
            "interval_s": round(self._interval_s, 6) if self._interval_s is not None else None,
            "previous_interval_s": last.get("previous_interval_s"),
            "last_change_timestamp": utc_iso(self._last_change_ts) if self._last_change_ts is not None else "",
            "last_change_proxy": round(self._last_change_proxy, 6) if self._last_change_proxy is not None else None,
            "last_rollback_timestamp": utc_iso(self._last_rollback_ts) if self._last_rollback_ts is not None else "",
            "observation_count": len(self._observations),
            "decision_count": len(self._decisions),
            "policy_version": self.config.policy_version,
            "policy_checksum": self.config.checksum,
            "rollback_status": last.get("rollback_status", "NONE"),
            "quality_proxy_validated": False,
        }

    def decision_log(self):
        return [dict(record) for record in self._decisions]

    def write_decision_log(self, path):
        return write_decision_log(path, self.decision_log())


def write_decision_log(path, records=None):
    destination = Path(path)
    ensure_dir(destination.parent)
    with destination.open("w", encoding="utf-8") as handle:
        for record in records or []:
            handle.write(json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n")
    return destination


def propose_collector_yaml(current_yaml_text, interval_s, job_name="node_exporter"):
    proposed = _propose_collector_yaml(current_yaml_text, interval_s, job_name=job_name)
    return proposed.replace("# CCTO STAGED PROPOSAL", "# WATO STAGED PROPOSAL")


def ensure_remote_job_unchanged(before_yaml, after_yaml, job_name="node_exporter_remote"):
    before = _job_block(before_yaml, job_name)
    after = _job_block(after_yaml, job_name)
    return before == after


def _job_block(text, job_name):
    lines = str(text).splitlines()
    block = []
    in_job = False
    job_indent = None
    for line in lines:
        match = re.match(r'^(\s*)-\s*job_name:\s*[\'"]?([^\'"\s#]+)[\'"]?\s*$', line)
        if match:
            indent = len(match.group(1))
            if in_job and indent <= (job_indent or 0):
                in_job = False
            if match.group(2) == job_name:
                in_job = True
                job_indent = indent
                block = [line]
                continue
        if in_job:
            stripped = line.strip()
            if stripped and not stripped.startswith("#"):
                indent = len(line) - len(line.lstrip())
                if indent <= (job_indent or 0):
                    in_job = False
                    continue
            block.append(line)
    return "\n".join(block).strip()
