# Phase 2 Methodology

**NO RESULTS UNTIL MEASURED.** This document defines how Phase 2 runs must be performed and recorded. It does not contain experimental outcomes.

## Experiment identity

- Create one `experiment_id` per planned comparison study.
- Format: `EXP-<UTC_YYYYMMDDTHHMMSSZ>-<RANDOM6>`.
- Create one `run_id` per baseline, workload, target, and repeat.
- Format: `RUN-<experiment_id>-<NNN>`.
- Create one `event_id` per injected event.
- Format: `EVT-<run_id>-<NNN>`.
- Use UTC for every timestamp in RFC 3339 form ending in `Z`.
- Store Unix timestamps in milliseconds when numeric timestamps are needed.
- Never reuse an experiment ID, run ID, or event ID.

## Controlled variables

| Category | Control rule |
|---|---|
| Target | Record `node_exporter:9100` or `REMOTE_TARGET_HOST:9100` explicitly for every run |
| Collector image | Pin `otel/opentelemetry-collector-contrib:0.135.0`; do not use `latest` |
| Collector config | Record the staged config file path and checksum before the run |
| VictoriaMetrics | Record version, endpoint, raw-export support, and retention verification status |
| Grafana | Record version and authentication status; never use visual panels as measurement evidence |
| Node Exporter | Record version and reachable endpoint for each target |
| Workload | Fix type, duration, intensity, parameter set, and random seed before the run |
| Query set | Use the same PromQL or MetricsQL queries across compared runs |
| Run window | Use the same start, end, warmup, and cooldown structure across compared runs |
| Network | Record source host, path type, failures, and retries |
| Host state | Record CPU model, logical CPU count, memory, disk capacity, and load where available |
| Concurrent activity | Do not run overlapping experiments on the same host, target, or VM instance |

## Independent variables

- Baseline ID from B1 through B6.
- Configured scrape interval.
- Pipeline shape, including presence or absence of the batch processor.
- Verified VM-native aggregation or storage optimization only if it has been explicitly confirmed.
- CloudWatch period, resolution, region, and metric type for CloudWatch comparison runs.

## Workload types

| Workload type | Definition | Required recording |
|---|---|---|
| `idle` | Monitoring stack and target active with no injected application load | Duration, seed, host load |
| `normal` | Representative steady application load defined by a fixed parameter file | Parameter file checksum, duration, seed |
| `cpu_spike` | Short controlled CPU contention on the selected target | Start UTC, end UTC, intensity, threads, event ID |
| `memory_pressure` | Controlled memory allocation pressure on the selected target | Start UTC, end UTC, allocation pattern, event ID |
| `disk_write` | Controlled sequential or random write load on the selected target | Start UTC, end UTC, write size, concurrency, event ID |
| `network_get` | Controlled HTTP GET load through the selected target path | Start UTC, end UTC, URL scope, request rate, event ID |

Each workload definition must be stored as a versioned parameter file and referenced by the run manifest.

## Repeat counts and randomization

- Run at least 5 valid repeats for each unique combination of baseline, workload type, and target.
- Increase to 10 valid repeats when timestamp deltas, query latency, or overhead show high variance.
- Generate a seeded random permutation of all planned run IDs before execution.
- Record the random seed and the full run order.
- Do not change the order mid-study without starting a new experiment ID.
- Interleave baselines rather than running all repeats of one baseline consecutively.

## Warmup and cooldown

- The WATO live protocol (EXP-WATO-MAIN-V3, EXP-WATO-ABLATION-V3) executed with a **15 s warmup before the measured window and a 15 s cooldown after it** for every run, giving a measured window of 135.1-136.3 s. These are the values recorded in `warmup_s` and `cooldown_s` in all 95 `run_summary.json` files and in the `wato_live_run.py` defaults.
- The 120 s warmup and 60 s cooldown described in earlier drafts of this document were **never executed** in the WATO live campaigns and are superseded. Any future run that changes these values must use a new experiment ID and record the reason, as required below.
- Record actual warmup and cooldown start and end UTC values. The WATO live runner now writes `warmup_start_utc`, `warmup_end_utc`, `cooldown_start_utc`, and `cooldown_end_utc` into `run_summary.json`; the V3 runs predate that change and carry blank values, which is recorded as a reproducibility gap rather than inferred.
- Do not inject measured events during warmup or cooldown.
- If warmup or cooldown is changed, create a new experiment ID and document the reason.

## Event ground truth

- Every injected anomaly must have an event row before analysis begins.
- Event rows must include experiment ID, run ID, event ID, event type, start UTC, end UTC, severity, target, and notes.
- Event windows must not overlap for the same target unless the overlap is explicitly declared.
- Detection is evaluated only against raw stored metric timestamps within the measured window.
- Event recall is the fraction of declared events with at least one qualifying detection.
- Event detection delay is the difference between detection timestamp and event start UTC.
- Detection thresholds must be fixed before the run and recorded in the run manifest.

## Metrics to compute

| Metric | Definition | Source |
|---|---|---|
| Collection interval | Median and distribution of deltas between raw sample timestamps | VM raw export `/api/v1/export` |
| Sample count | Number of raw samples for a declared series and window | VM raw export |
| Expected samples | Window duration divided by configured interval, with boundary rule recorded | Planned protocol |
| Missing samples | Expected samples minus observed samples, excluding declared boundary cases | Raw export |
| Duplicate samples | Raw sample timestamps repeated for the same series | Raw export |
| Query latency p50/p95/p99 | Percentiles of measured query response durations | Query latency file |
| Monitoring CPU overhead | CPU percent of collector, VM, and scrape-related processes | Overhead file |
| Monitoring RSS overhead | Resident set size bytes of monitoring components | Overhead file |
| Monitoring network overhead | Received and transmitted bytes attributed to monitoring components | Overhead file |
| Storage bytes | Delta of VM data-directory bytes or verified API-equivalent measure over the window | Run manifest and storage measurement |
| MAE | Mean absolute error between reconstructed values and reference values | Raw sample and reference files |
| RMSE | Root mean squared error between reconstructed values and reference values | Raw sample and reference files |
| Event recall | Declared events detected divided by declared events | Event and raw sample files |
| Event detection delay | Detection UTC minus event start UTC, summarized by median and percentiles | Event and raw sample files |

## Query measurement rules

- Measure query latency from request start to complete response receipt.
- Record p50, p95, and p99 only from measured durations.
- Record query text, window, step, response status, and returned sample count.
- Do not use `query_range` with `step=1s` to infer collection interval.
- Use raw export timestamps for cadence and missing-sample calculations.

## Exclusion rules

Exclude a run from headline results, while retaining its record and reason, when any of the following occurs:

- AWS or CloudWatch preconditions fail for a CloudWatch run.
- Credentials, region, endpoint, or authentication are not verified.
- The target returns `up != 1` during the measured window.
- The staged config checksum does not match the run manifest.
- Raw export is missing, truncated, or returns no data for a declared series.
- Timestamp deltas show unexplained gaps beyond the declared tolerance.
- Duplicate or relabeled series prevent unambiguous matching.
- The workload parameter file, seed, or event ground truth is missing.
- Events overlap without declaration or fall outside the measured window.
- A concurrent experiment affects the same host, target, VM, or query endpoint.
- Query calls time out or return non-success responses during the measured window.
- Monitoring overhead sampling is missing for more than the declared tolerance.
- Storage measurement cannot be attributed to the run window.
- Unrecorded config drift occurs before the run ends.

## Reporting rules

- Generate all tables and figures from files under `ccto-research/results/`.
- Cite experiment ID and run ID for every reported value.
- Mark unavailable or unverified values as `NOT VERIFIED`.
- Do not fill placeholders with estimates and label them measured.
- Keep local and remote target results separate unless explicitly pooled.
