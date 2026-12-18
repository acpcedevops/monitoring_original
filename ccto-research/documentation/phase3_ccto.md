# Phase 3 CCTO Specification

**STATUS: SPECIFICATION ONLY. NO RESULT IS VALID UNTIL REPLAY AND EXPERIMENTS ARE RUN.**

This document defines the Phase 3 Cost-Constrained and Quality-Aware Telemetry Optimization (CCTO) controller. It contains staged policy definitions, not experimental outcomes. Replay output must be labeled `REPLAY` and must not be presented as a measurement. The quality proxy defined below is an explicit engineering heuristic; it is **not experimentally validated** and is not a substitute for event recall, MAE, RMSE, storage, query latency, or overhead measurements.

## Scope and artifact map

| Artifact | Purpose |
|---|---|
| `experiment/ccto.py` | Deterministic controller, policy loading, feature extraction, decision log, YAML staging helper |
| `scripts/replay_ccto.py` | Offline replay of `raw_samples.csv` into auditable decision artifacts labeled `REPLAY` |
| `tests/test_ccto.py` | Synthetic unit tests for budget selection, hysteresis, dwell, and rollback |
| `configurations/ccto_ablation_*.json` | Staged ablation policies extending `configurations/ccto_default.json` |
| `configurations/ccto_sensitivity_grid.json` | Staged one-parameter-at-a-time sweep definitions |

The controller consumes rows with the `raw_samples.csv` schema produced by `experiment/runner.py`. It does not query a live stack, does not apply collector changes, and does not modify the monitored system.

## Cost model

Let the candidate interval set be:

`C = { I_min + k * step | k >= 0, I_min + k * step <= I_max }`, with `I_max` appended if it is not already present.

Defaults in `configurations/ccto_default.json` are `I_min = 5 s`, `I_max = 30 s`, and `step = 5 s`, giving `C = {5, 10, 15, 20, 25, 30}` seconds.

For a candidate interval `I`, the per-cadence-series sample cost is:

`cost(I) = 3600 / I` samples per hour.

The explicit sample-budget constraint is:

`budget_ok(I) = cost(I) <= B`,

where `B = cost_budget_samples_per_hour`. The default staged value is `B = 720` samples/hour for one cadence series. Because `raw_samples.csv` contains several metric series, any experiment-level cost claim must multiply the logged per-series cost by a verified series count and report the multiplication rule. No cost claim is valid from replay alone.

The controller minimizes per-series cost by choosing the largest interval in the feasible set, subject to the quality proxy constraint defined next.

## Rolling input features

For a window `W = volatility_window_s` seconds ending at the latest valid row timestamp, `experiment/ccto.py` computes:

| Feature | Definition |
|---|---|
| `sample_count` | Number of rows with parseable timestamps in the inclusive window |
| `cadence_sample_count` | Count of `up` rows in the window, or all rows if `up` is absent |
| `expected_samples` | `floor(W / observed_interval_s) + 1`, with inclusive boundary |
| `missing_samples` | `max(0, expected_samples - cadence_sample_count)` |
| `missing_sample_rate` | `missing_samples / expected_samples` |
| `observed_interval_s` | Median positive timestamp delta of cadence rows; falls back to median `scrape_interval_s`, then to `W` |
| `cpu_utilization_volatility` | Population standard deviation of `cpu_utilization` sample values in the window |
| `spike_pressure` | `clip(spike_fraction + mean_excess / 20, 0, 1)` using the staged threshold of `80` percent |
| `cpu_sample_count` | Number of numeric `cpu_utilization` values in the window |

Rows are sorted by timestamp, series ID, and metric name before feature computation so replay is deterministic. A window with no parseable timestamps returns zeroed features.

## Quality proxy model

The quality proxy is an unvalidated control signal. It is not event recall, MAE, RMSE, detection delay, or a measured quality result.

Let:

- `sigma = cpu_utilization_volatility`
- `pi = spike_pressure`
- `m = missing_sample_rate`
- `sigma_hat = clip(sigma / volatility_scale, 0, 1)`
- `r = clip(volatility_weight * sigma_hat + spike_weight * pi + missing_weight * m, 0, 1)`
- `tau = max(I_min, quality_tau_s / (1 + quality_risk_sensitivity * r))`

Staged defaults are `volatility_scale = 20`, `volatility_weight = 0.4`, `spike_weight = 0.4`, `missing_weight = 0.2`, `quality_tau_s = 45 s`, and `quality_risk_sensitivity = 2`.

The candidate quality proxy is:

`quality_proxy(I) = exp(-I / tau)`, clipped to `[0, 1]`.

The quality proxy constraint is:

`quality_ok(I) = quality_proxy(I) >= quality_min_proxy`.

The staged value is `quality_min_proxy = 0.6`. `quality_min_event_recall` and `quality_min_mae` remain post-run evaluation thresholds; they are not used as experimental outcomes and are not produced by the proxy.

A candidate is feasible when both `budget_ok(I)` and `quality_ok(I)` are true. If no candidate is feasible, the controller selects the shortest budget-feasible candidate to maximize the proxy, logs `QUALITY_PROXY_CONSTRAINT_UNMET`, and continues to mark the proxy as unvalidated. If no candidate is budget-feasible, it selects the shortest candidate and logs both `BUDGET_CONSTRAINT_UNMET` and `QUALITY_PROXY_CONSTRAINT_UNMET`.

## State machine

| State | Meaning |
|---|---|
| `INIT` | Controller constructed, no observation evaluated |
| `OBSERVED` | `observe()` stored a timestamp and feature vector |
| `EVALUATED` | `decide()` evaluated all candidate intervals |
| `HELD_HYSTERESIS` | Switch blocked because proxy change was smaller than the margin |
| `HELD_DWELL` | Switch blocked because dwell time had not elapsed |
| `CHANGED` | New interval selected and recorded |
| `STABLE` | Interval deliberately unchanged |
| `ROLLBACK` | Safety rollback selected a target interval and bypassed hysteresis and dwell |
| `DISABLED` | Policy or ablation flag prevented a normal guard action |

Transitions:

1. `INIT -> OBSERVED` on `observe(timestamp, features)`.
2. `OBSERVED -> EVALUATED` on `decide()`.
3. `EVALUATED -> ROLLBACK` when a budget violation, quality-proxy violation, or proxy drop is detected and rollback is enabled.
4. `EVALUATED -> HELD_HYSTERESIS` when a non-rollback switch has `abs(quality_proxy(target) - quality_proxy(current)) < hysteresis_margin` and hysteresis is enabled.
5. `EVALUATED -> HELD_DWELL` when a non-rollback switch occurs before `dwell_s` has elapsed since the last change and dwell is enabled.
6. `EVALUATED -> CHANGED` or `STABLE` otherwise.
7. `ROLLBACK`, `HELD_HYSTERESIS`, and `HELD_DWELL` emit a decision record and return to `OBSERVED` on the next `observe()`.

Rollback triggers are evaluated before hysteresis and dwell:

- `BUDGET_VIOLATION`: `cost(current) > B`.
- `QUALITY_PROXY_VIOLATION`: `quality_proxy(current) < quality_min_proxy`.
- `QUALITY_PROXY_DROP`: within `rollback_window_s`, `quality_proxy(current) < quality_proxy(last_change) - rollback_proxy_drop`.

When a trigger fires and `disable_rollback` is false, the target is recomputed from the current feature vector using the same feasibility rule. The event is logged with `rollback_status = "ROLLED_BACK"` and a `ROLLBACK_` reason code. When `disable_rollback` is true, the trigger is logged as `ROLLBACK_DISABLED`; normal selection still proceeds under the remaining guards.

## Controller pseudocode

```text
observe(timestamp, features):
    normalize timestamp to UTC
    append timestamp and feature vector to observation state

decide():
    require an observation
    candidates = evaluate cost, quality_proxy, budget_ok, quality_ok for every interval
    target = largest feasible candidate
    if no feasible candidate:
        target = shortest budget-feasible candidate and log constraint unmet
    if no budget-feasible candidate:
        target = shortest candidate and log both constraints unmet

    compute current cost and current quality_proxy

    if rollback trigger and rollback enabled:
        target = rollback target from current candidates
        apply target without hysteresis or dwell
        emit decision with rollback_status ROLLED_BACK
        stop

    if no current interval:
        apply target and emit INITIAL_SELECTION
        stop

    if target equals current:
        emit NO_CHANGE
        stop

    if hysteresis enabled and proxy delta is smaller than margin:
        keep current and emit HYSTERESIS_BLOCKED
        stop

    if dwell enabled and elapsed time since last change is smaller than dwell_s:
        keep current and emit DWELL_BLOCKED
        stop

    apply target and emit INTERVAL_CHANGED
```

## Decision log schema

`decision_log.jsonl` contains one JSON object per decision. The same records are available from `CCTOController.decision_log()`. `write_decision_log(path, records)` writes the JSONL file; the controller also exposes `write_decision_log(path)` as a convenience method.

| Field | Meaning |
|---|---|
| `timestamp` | Normalized UTC ISO timestamp of the evaluated window end |
| `decision_index` | Deterministic zero-based decision sequence number |
| `input_features` | Full rolling feature vector defined above |
| `candidates` | Array of `{interval_s, cost_samples_per_hour, quality_proxy, budget_ok, quality_ok, feasible}` |
| `chosen_interval_s` | Interval applied by this decision |
| `previous_interval_s` | Interval before this decision, or `null` for the first decision |
| `chosen_cost_samples_per_hour` | Per-series cost of the chosen interval |
| `chosen_quality_proxy` | Unvalidated proxy value of the chosen interval |
| `current_interval_cost_samples_per_hour` | Cost of the previous interval under the current state |
| `current_interval_quality_proxy` | Proxy value of the previous interval under the current features |
| `reason_codes` | Ordered deterministic reason codes |
| `policy_checksum` | SHA-256 of the canonical loaded policy dictionary |
| `config_version` | Policy `config_version` string |
| `rollback_status` | `NONE`, `ROLLED_BACK`, or `ROLLBACK_DISABLED` |
| `result_label` | `CCTO_DECISION` in the library; rewritten to `REPLAY` by the replay script |
| `quality_proxy_validated` | Always `false` |
| `budget_samples_per_hour` | Budget used for the decision |
| `quality_min_proxy` | Proxy threshold used for the decision |
| `hysteresis_margin` | Margin used for the decision |
| `dwell_s` | Dwell interval used for the decision |

Reason codes include `INITIAL_SELECTION`, `BUDGET_CONSTRAINT_ACTIVE`, `QUALITY_PROXY_CONSTRAINT_ACTIVE`, `BUDGET_CONSTRAINT_UNMET`, `QUALITY_PROXY_CONSTRAINT_UNMET`, `NO_CHANGE`, `INTERVAL_CHANGED`, `HYSTERESIS_BLOCKED`, `DWELL_BLOCKED`, `POLICY_DISABLED`, `ROLLBACK_DISABLED`, `ROLLBACK_BUDGET_VIOLATION`, `ROLLBACK_QUALITY_PROXY_VIOLATION`, `ROLLBACK_QUALITY_PROXY_DROP`, `ROLLBACK_TARGET_SELECTED`, and `ROLLBACK_ALREADY_AT_SAFE_INTERVAL`.

## Replay procedure

Run `scripts/replay_ccto.py` with `--input`, `--policy`, and `--output-dir`. The script:

1. Reads `raw_samples.csv` with `csv.DictReader`.
2. Uses a fixed `window_s`, defaulting to `policy.volatility_window_s`, over non-overlapping windows anchored at the first valid timestamp.
3. Calls `features_from_samples(rows, window_s)` for each non-empty window.
4. Calls `observe()` and `decide()` for each window.
5. Writes `decision_log.jsonl`, `decisions.csv`, `summary.json`, and optionally `proposed_collector.yaml`.
6. Labels every artifact `REPLAY` and `NOT_AN_EXPERIMENTAL_MEASUREMENT`.
7. Refuses to write into a non-empty output directory unless `--force` is supplied.

Replay is a control-trace check. Replay output is not a cost, storage, query-latency, quality, or overhead measurement and must not be used as evidence of controller benefit.

## Collector staging

`propose_collector_yaml(current_yaml_text, interval_s)` returns a staged YAML proposal. It changes only `scrape_interval` values, preserving indentation, quoting, and trailing text on those lines. It prepends a human-readable staging banner stating that the proposal is not applied and requires human review. It does not restart a collector, write to the live stack, or validate the effect of the proposal.

Effective cadence must be verified from VictoriaMetrics raw export timestamps before any measurement claim. A staged YAML file is not evidence of an applied interval.

## Ablation definitions

All ablation files keep the `ccto_default.json` structure and vary only `baseline_id`, `config_version`, and the listed policy flags.

| Config | Policy flag | Staged intent | Status |
|---|---|---|---|
| `configurations/ccto_ablation_baseline.json` | `disable_hysteresis = false`, `disable_dwell = false`, `disable_rollback = false` | Full CCTO controller with all guards enabled | STAGED, NOT VERIFIED |
| `configurations/ccto_ablation_no_hysteresis.json` | `disable_hysteresis = true` | Remove the proxy-margin guard while keeping dwell and rollback | STAGED, NOT VERIFIED |
| `configurations/ccto_ablation_no_dwell.json` | `disable_dwell = true` | Remove the minimum time-between-changes guard while keeping hysteresis and rollback | STAGED, NOT VERIFIED |
| `configurations/ccto_ablation_no_rollback.json` | `disable_rollback = true` | Log rollback triggers but do not execute rollback; normal selection remains active | STAGED, NOT VERIFIED |

Ablation identifiers must be kept distinct in replay summaries and experiment manifests. No ablation result exists until the replay and controlled runs are executed.

## Sensitivity grid

`configurations/ccto_sensitivity_grid.json` defines one-parameter-at-a-time sweeps from `configurations/ccto_default.json`.

| Parameter | Candidate values |
|---|---|
| `cost_budget_samples_per_hour` | `180`, `360`, `720`, `1440` |
| `hysteresis_margin` | `0.0`, `0.05`, `0.1`, `0.2` |
| `dwell_s` | `0`, `60`, `300`, `900` |
| `volatility_window_s` | `15`, `30`, `60`, `120` |
| `quality_min_proxy` | `0.5`, `0.6`, `0.7`, `0.8` |
| `quality_min_event_recall` | `0.8`, `0.85`, `0.9`, `0.95` |
| `quality_min_mae` | `null`, `0.5`, `1.0`, `2.0` |

Fixed sweep parameters are recorded in the grid file. `quality_min_event_recall` and `quality_min_mae` are post-run evaluation thresholds, not proxy parameters and not results. Every sweep cell must be replayed before any experimental run.

## Safety and reporting rules

- Do not present replay artifacts as experimental measurements.
- Do not claim the quality proxy is validated, predictive of event recall, or equivalent to measured MAE.
- Do not report a controller benefit, cost saving, quality gain, or overhead difference until replay and controlled experiments are run.
- Do not modify the live stack. YAML output is staged only and requires human application.
- Do not overwrite an existing replay output directory without `--force`.
- Do not mix synthetic unit-test data with results or reports.
- Record policy checksums and config versions with every decision and run.
- Use raw VictoriaMetrics export, not `query_range`, to verify cadence.
- Keep local and remote target results separate unless a pooled result is explicitly declared.
- Preserve the Phase 2 exclusion rules, warmup, cooldown, event ground truth, and repeat requirements for any Phase 3 experiment.
- Re-run the literature check before submission and do not claim novelty for dynamic pacing, cost-quality framing, or framework assembly alone.
