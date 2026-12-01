# CCTO Journal Manuscript Draft Skeleton

**Status: B-Zero local-only manuscript skeleton. NOT SUBMISSION-READY.**

> **B-Zero scope:** local-only, $0-AWS. No CloudWatch comparator/cost headline claims. CPU-only aggregate quality proxy is NOT VALIDATED; redesigned scheduled signal G2 validation is reported separately. Do not submit with placeholders, `NOT VERIFIED` items, unresolved citations, or unreported CloudWatch limitations.

**Target:** Q1-target journal strategy from `ccto-research/documentation/publication_plan.md` (venue and current quartile to be rechecked at submission time).

## Working title

Cost-Constrained and Quality-Aware Telemetry Optimization for Local Cloud Infrastructure Monitoring: B-Zero Open-Source Evaluation with Node Exporter, OpenTelemetry Collector, VictoriaMetrics, and Grafana

## Author placeholders

- `[Algorithm and control-policy design lead]`
- `[Implementation, configuration, and reproducibility lead]`
- `[Experiment design, EC2 event ground truth, and measurement lead]`
- `[Storage, query, historical CloudWatch observation (excluded, non-evidential), and statistical analysis lead]`
- Corresponding author: `[Corresponding author, affiliation, email, ORCID]`

Do not add names, affiliations, funding numbers, ORCIDs, or acknowledgements until verified.

## Abstract

`[Context placeholder: Cloud infrastructure monitoring creates collection, storage, query, and compute costs; coarse intervals can degrade monitoring quality.]`

`[Problem placeholder: Fixed scrape intervals do not adapt to changing metric dynamics or explicit cost budgets.]`

`[Gap placeholder: Prior work adapts scrape frequency and studies cost-quality trade-offs, but a reproducible, auditable, cost-constrained and quality-aware telemetry interval controller with event-grounded validation remains needed.]`

We present Cost-Constrained and Quality-Aware Telemetry Optimization (CCTO), a controller that selects metric scrape intervals under an explicit sample budget and quality constraints using hysteresis, dwell time, rollback, and decision audit records. The implementation vehicle uses Node Exporter, the OpenTelemetry Collector `prometheus` receiver, `prometheusremotewrite` export to VictoriaMetrics, and Grafana. Two targets are configured. In Phase 0, effective 15-second timestamp spacing was verified from raw VictoriaMetrics export for both configured targets; no cost, quality, query, storage, or overhead benefit has been measured.

`[Evaluation design placeholder: Controlled fixed-interval and CCTO runs, EC2 event ground truth, repeated workloads, raw cadence verification, storage/query/overhead measurement, and a bounded historical CloudWatch observation (excluded, non-evidential) under explicitly recorded resolution and pricing caveats.]`

`[measured cost result]`, `[measured quality result]`, `[measured overhead result]`, and `[statistical summary]` must be inserted only after analysis of measured files under `ccto-research/results/`.

The CCTO quality proxy is unvalidated. A read-only CloudWatch observation measured AWS CLI query latency and 300-second `AWS/EC2 CPUUtilization` return cadence under `EXP-CW-20261128` / `RUN-CW-BASIC-5M-002`; it is explicitly excluded from comparison results because no controlled workload, paired event ground truth, custom publication, or verified pricing source was available. `[Impact placeholder: state what the artifact enables for reproducible monitoring optimization and what remains limited.]`

## Keywords

`[keyword]`; cost-constrained monitoring; quality-aware telemetry optimization; scrape interval control; OpenTelemetry Collector; VictoriaMetrics; Grafana; AWS CloudWatch; reproducible systems evaluation

## 1. Introduction

`[Motivation: state the collection, transport, storage, query, and monitoring-overhead tension using measured citations or clearly labeled background claims only.]`

`[Concrete monitoring scenario: two Node Exporter targets, the collector scrape configuration as the control point, and the need to keep local and remote target results separate unless pooling is explicitly declared.]`

`[Problem statement: fixed intervals do not adapt to observed metric dynamics or an explicit budget; interval adaptation alone is established prior art and is not the novelty claim.]`

Contributions must be limited to what the final measured evidence supports:

- `[Controller contribution: cost-constrained interval selection with quality constraints and stability controls.]`
- `[Auditability contribution: decision records binding inputs, reason codes, predicted effects, configuration version, and rollback outcome.]`
- `[Evaluation contribution: event-grounded quality evaluation using controlled EC2 event ground truth.]`
- `[Measurement contribution: ingestion cadence, sample completeness, network bytes, collector/exporter CPU and memory, VictoriaMetrics disk growth, query latency, and detection behavior under fixed and CCTO policies.]`
- `[Artifact contribution: pinned versions, collector and backend configurations, dashboards, event-generation scripts, analysis pipelines, sanitized data, and an artifact manifest.]`

Do not claim priority for dynamic scrape pacing, the general monitoring cost-quality trade-off, trace sampling, sketch-based observability, framework assembly, or visualization.

## 2. Related work

Prior work is summarized from `ccto-research/documentation/literature_gap.md`. Positioning must avoid claiming novelty for adaptive scrape frequency or general cost-quality trade-offs.

### 2.1 Adaptive scrape frequency and dynamic pacing

Fodor and Sonkoly study adaptive monitoring for cloud-native microservices with AdaMC and compare with Prometheus [R1]. Marouf et al. study configurable dynamic monitoring pace scheduling and report reductions in bandwidth and storage in the verified abstract [R2]. CCTO must be differentiated as budget- and quality-constrained control with hysteresis, dwell time, rollback, audit records, event-grounded validation, and end-to-end measurements; interval adaptation alone is not novel.

### 2.2 Cost-quality monitoring and sampling theory

Yaseen et al. frame monitoring cost versus quality using sampled time-series analysis, Nyquist/FFT reasoning, and aliasing detection [R5]. CCTO must not claim first cost-quality monitoring or first dynamic sampling. `[Placeholder: explain the narrower deployed controller contribution.]`

### 2.3 Trace sampling and sketch-based observability

TracePicker addresses online trace sampling with anomaly detection, quota allocation, and group sampling formulated as optimization problems [R4]. µView uses IPU-hosted sketches and a specialized observability data plane [R3]. These works are relevant to quality-aware sampling language and the cost/quality tension but operate on different telemetry signals and control points. CCTO does not claim sketching, SLO prediction, hardware data-plane novelty, or trace-selection novelty.

### 2.4 Time-series storage, query, and backend measurement

Grambow et al. compare microbenchmark and application-benchmark suites across software commits, including VictoriaMetrics [R6]. This is adjacent evidence for version pinning and reproducible backend benchmarking, not prior art for CCTO interval control. No dedicated peer-reviewed VictoriaMetrics or VictoriaLogs paper was verified on 2026-11-28 [R7 UNVERIFIED].

### 2.5 Explicit distinction from framework integration

Integrating Node Exporter, the OpenTelemetry Collector `prometheus` receiver, VictoriaMetrics remote write, and Grafana dashboards is not novel. Novelty, if supported by results, must rest on the controller, stability controls, auditability, event-grounded quality evaluation, measured cost-quality behavior, and reproducible artifacts.

## 3. Background and system model

### 3.1 Measured deployment path

The observed data path is:

```text
Node Exporter targets
  -> OpenTelemetry Collector contrib prometheus receiver
  -> batch processor
  -> prometheusremotewrite exporter
  -> VictoriaMetrics
  -> Grafana queries and dashboard panels
```

The collector scrape configuration is the proposed control point. It is outside the data path and does not itself change Node Exporter, VictoriaMetrics, or Grafana behavior. The two configured targets are `node_exporter:9100` and `198.51.100.9:9100`, and results must keep them separate unless a pooled result is explicitly declared. `[Placeholder: formal system model, control boundary, target definitions, and measured-window definitions.]`

### 3.2 Verified Phase 0 facts

Only the following observed facts are included in this Phase 0 subsection:

- Ubuntu 22.04.5 LTS.
- Docker 29.10.0.
- Compose v5.7.2.
- OpenTelemetry Collector configured 0.135.0; runtime version NOT VERIFIED.
- VictoriaMetrics v1.126.0.
- Grafana 12.2.0.
- Node Exporter 1.9.1.
- Effective 15s cadence from raw export.
- AWS credentials verified on 2026-11-28 through the local `research` SSO profile; full account and ARN were redacted from persisted artifacts.
- CloudWatch read-only observation verified `AWS/EC2 CPUUtilization` at 300s returned cadence for `i-0123456789abcdef0`; no controlled comparison result.

### 3.3 CloudWatch background and resolution caveat

`[Placeholder: describe CloudWatch as a bounded proprietary comparator.]` The documented cadence options are basic monitoring at 5 minutes, detailed monitoring at 1 minute, `CPUUtilization10Sec` where available, and custom high-resolution sub-minute metrics where supported. There is no native CloudWatch 15-second period. The read-only observation verified basic 5-minute cadence, no `CPUUtilization10Sec` metric for the target instance, and detailed monitoring disabled. Custom high-resolution publication was not attempted, and pricing API access was denied. A 15-second comparison must explicitly state its interpolation, aggregation, custom-publication, or approximate-alignment rule and must not be described as native CloudWatch 15-second collection.

## 4. CCTO design

### 4.1 Control boundary

CCTO is a control-plane component outside the collector process. It reads evidence from VictoriaMetrics raw export and result files, evaluates candidate intervals, writes staged YAML proposals, and requires explicit approval before any live change. The library controller does not query a live stack, apply collector changes, or modify the monitored system. Replay output is labeled `REPLAY` and `NOT_AN_EXPERIMENTAL_MEASUREMENT` and must not be presented as a measurement.

### 4.2 State model

The staged controller states are `INIT`, `OBSERVED`, `EVALUATED`, `HELD_HYSTERESIS`, `HELD_DWELL`, `CHANGED`, `STABLE`, `ROLLBACK`, and `DISABLED`. Rollback triggers are evaluated before hysteresis and dwell. `[Placeholder: present the full transition diagram once source artifacts are available.]`

### 4.3 Stability controls and rollback

Hysteresis blocks a switch when the quality-proxy change is smaller than the margin. Dwell blocks a switch before the configured minimum time since the last change. Rollback is triggered by a budget violation, quality-proxy violation, or proxy drop and bypasses hysteresis and dwell when enabled. `[Placeholder: report measured transition counts, blocks, and rollback outcomes only from audit records.]`

### 4.4 Decision audit records

Each decision record must include the normalized UTC timestamp, decision index, input features, candidate evaluations, chosen and previous intervals, chosen cost and unvalidated proxy value, reason codes, policy checksum, configuration version, rollback status, result label, budget, proxy threshold, hysteresis margin, and dwell setting. Integration-stage audit records additionally require experiment, run, and decision IDs, approval identity, staged and backup checksums, reload method, outcome, and verification status.

## 5. Cost and quality models

### 5.1 Cost model

The staged candidate interval set is `C = { I_min + k * step | k >= 0, I_min + k * step <= I_max }`, with `I_max` appended if absent. Staged defaults in `configurations/ccto_default.json` are `I_min = 5 s`, `I_max = 30 s`, and `step = 5 s`, giving `C = {5, 10, 15, 20, 25, 30}` seconds.

For candidate interval `I`, per-cadence-series sample cost is `cost(I) = 3600 / I` samples per hour, and `budget_ok(I) = cost(I) <= B`, where `B = cost_budget_samples_per_hour`. The staged default is `B = 720` samples/hour for one cadence series. Because `raw_samples.csv` contains several metric series, any experiment-level cost claim must multiply the logged per-series cost by a verified series count and report the multiplication rule. No cost claim is valid from replay alone.

### 5.2 Quality proxy model

The quality proxy is an unvalidated control signal. It is not event recall, MAE, RMSE, detection delay, or a measured quality result.

For volatility `sigma`, spike pressure `pi`, missing-sample rate `m`, normalized volatility `sigma_hat = clip(sigma / volatility_scale, 0, 1)`, and risk `r = clip(volatility_weight * sigma_hat + spike_weight * pi + missing_weight * m, 0, 1)`:

`tau = max(I_min, quality_tau_s / (1 + quality_risk_sensitivity * r))`

`quality_proxy(I) = exp(-I / tau)`, clipped to `[0, 1]`.

`quality_ok(I) = quality_proxy(I) >= quality_min_proxy`.

Staged defaults are `volatility_scale = 20`, `volatility_weight = 0.4`, `spike_weight = 0.4`, `missing_weight = 0.2`, `quality_tau_s = 45 s`, `quality_risk_sensitivity = 2`, and `quality_min_proxy = 0.6`. `quality_min_event_recall` and `quality_min_mae` are post-run evaluation thresholds, not proxy outputs or results. `[Placeholder: state pre-registered post-run thresholds before analysis.]`

**Explicit statement:** The CCTO quality proxy is unvalidated.

## 6. Implementation

- `experiment/ccto.py`: deterministic controller, policy loading, feature extraction, decision log, and YAML staging helper.
- `scripts/replay_ccto.py`: offline replay of `raw_samples.csv` into auditable `REPLAY` artifacts.
- `tests/test_ccto.py`: synthetic unit tests for budget selection, hysteresis, dwell, and rollback; not results.
- `configurations/ccto_default.json`, `configurations/ccto_ablation_*.json`, and `configurations/ccto_sensitivity_grid.json`: staged policies and sweeps.
- `experiment/runner.py`, `experiment/validation.py`, `experiment/vm_client.py`, `experiment/workload.py`, `experiment/overhead.py`, and `experiment/quality.py`: stage-only measurement harness.
- `scripts/validate_config.py`, `scripts/validate_environment.py`, `scripts/prepare_run_plan.py`, and `scripts/build_report.py`: validation, run planning, and measured-row reporting.
- `scripts/generate_graphs.py`: figure generation from raw sample CSV files.

The runner does not apply configurations to the live stack; `apply_command` is not executed. Staged collector YAML requires validation, checksums, approval, and post-change verification before any approved reload. `latest` must not be used for staged runs. `[Placeholder: report actual integration status and approval history only if verified.]`

## 7. Methodology

### 7.1 Hypotheses and pre-registration

`[H1 placeholder: cost reduction under a stated budget and quality constraint.]`

`[H2 placeholder: quality behavior relative to fixed-interval baselines under event ground truth.]`

`[H3 placeholder: stability benefit from hysteresis, dwell, and rollback.]`

`[Success thresholds, alpha level, test selection, run counts, seeds, and analysis window must be fixed before analysis.]`

### 7.2 Experimental design

Use one `experiment_id` per comparison study, one `run_id` per baseline/workload/target/repeat, and one `event_id` per injected event. Use UTC RFC 3339 timestamps ending in `Z`.

Baselines and policies: `[fixed-interval sweep IDs]` and `[CCTO policy IDs]`; targets: `node_exporter:9100` and `198.51.100.9:9100`; workload types: `idle`, `normal`, `cpu_spike`, `memory_pressure`, `disk_write`, and `network_get`. At least 5 valid repeats per unique combination, increasing to 10 where variance requires it; seeded random permutation of run IDs; 120 s warmup and 60 s cooldown; no events during warmup or cooldown. Interleave baselines. Do not overlap experiments on the same host, target, VM, or query endpoint.

### 7.3 Metrics and sources

Collection interval, sample count, expected samples, missing samples, duplicate samples, and event detection are derived from VictoriaMetrics raw export timestamps. Query latency p50/p95/p99 comes from measured query durations. CPU, RSS, network bytes, and load come from overhead sampling. Storage bytes come from attributed data-directory deltas or verified API-equivalent measures. MAE and RMSE require reference values. Event recall and detection delay require declared event ground truth. `query_range` step values and CloudWatch period values are not proof of collection cadence.

### 7.4 Exclusion and reporting rules

Exclude runs with failed CloudWatch preconditions, unverified credentials/region/authentication, `up != 1`, checksum mismatch, missing or truncated raw export, unexplained timestamp gaps, ambiguous series, missing workload parameters or seeds, invalid event windows, concurrent experiments, query failures, missing overhead samples, unattributable storage measurements, or unrecorded config drift. Retain excluded records with reasons. Mark unavailable values `NOT VERIFIED`; do not replace missing values with estimates.

### 7.5 historical CloudWatch observation (excluded, non-evidential) protocol

Verify credentials, account identity, region, instance IDs, IAM permissions, metric namespace/dimensions, period, resolution, and pricing source before collection. Record raw responses, publish intervals, failed publishes, API request counts, response bytes, throttling, errors, retries, cost inputs, and quality comparisons against the same event ground truth. Compare only where metric semantics and resolution permit.

**Explicit statement:** CloudWatch is out of B-Zero headline scope. Prior CW observations remain excluded/non-evidential; no CloudWatch comparator or cost claim is made.

## 8. Results presentation plan

This section reports only measured or verified evidence under `ccto-research/results/`. Values without a cited experiment ID and run ID remain placeholders and must not be submitted.

### 8.0 Exploratory local-only evidence

Applied local-only experiments are complete for screening, not for headline Q1 claims.

| Evidence | Status | Source |
|---|---|---|
| 33 included fixed-interval local baseline runs | VERIFIED, PARTIAL MATRIX | `ccto-research/results/processed/master_results.csv`; `ccto-research/results/raw/EXP-20261128T090000Z-LOCAL01/` |
| 4 included applied CCTO and ablation runs | VERIFIED OPERATIONALLY, EXPLORATORY | `ccto-research/results/raw/EXP-20261128T100000Z-CCTOLOCAL01/`; `ccto-research/results/processed/ccto_experiment_log.jsonl` |
| Applied interval decisions | VERIFIED | `ccto-research/staging/EXP-20261128T100000Z-CCTOLOCAL01/`; `ccto-research/results/processed/decision_audit.jsonl` |
| Corrected CPU-rate quality check | FAILED VALIDATION | `ccto-research/documentation/quality_validation_protocol.md`; `ccto-research/results/processed/cpu_quality_recheck.json` |

CCTO default selected `15s` with policy checksum `7513432bfd291adee6aafb5550832a3009709fe790013e9674ea130ead205d05`. The no-hysteresis ablation selected `20s`; no-dwell and no-rollback selected `15s`. All four runs are labeled `EXPLORATORY_CCTO_DECISION` in `ccto-research/results/processed/ccto_experiment_log.jsonl`.

The CPU utilization derivation bug was corrected from cumulative counter ratios to counter rates and all local raw samples were recomputed. At threshold `80.0`, corrected holdout event recall was `0.1667`, idle holdout had 2 of 4 runs with qualifying detections, and normal holdout had 1 of 2 runs with qualifying detections. The CCTO quality proxy remains `NOT VALIDATED`; CCTO results must not be presented as quality-aware benefit.

- Cadence verification: raw timestamp distributions and completeness, not `query_range`.
- Cost and quality: measured cost denominator, verified series count, MAE/RMSE, event recall, and detection delay; no proxy-as-result substitution.
- Overhead: CPU, RSS, network bytes, scrape duration, remote-write volume, dropped-sample counters where available.
- Storage and query: disk growth, retention state, query latency percentiles, query text, window, step, status, and cache-state documentation.
- Controller dynamics: interval transitions, hysteresis blocks, dwell blocks, rollback events, reason codes, and constraint-unmet records.
- CloudWatch: observation-only values from `EXP-CW-20261128` / `RUN-CW-BASIC-5M-002`; no comparison result until controlled workload, paired ground truth, custom publication where needed, and verified pricing exist.

### 8.1 Verified observation-only CloudWatch values

From `ccto-research/results/raw/EXP-CW-20261128/RUN-CW-BASIC-5M-002/run_summary.json` and `query_latency.csv`, the read-only observation returned 24 `AWS/EC2 CPUUtilization` datapoints with a 300.0s median timestamp interval over `2026-11-28T05:48:02Z` to `2026-11-28T07:48:02Z`. `GetMetricStatistics` CLI-wall-clock latency was p50 `1397.703158` ms, p95 `1441.750818` ms, and p99 `1446.82332` ms; `GetMetricData` was p50 `1417.813379` ms, p95 `1619.717087` ms, and p99 `1727.228949` ms. These values must not be presented as SDK-only latency, cost results, or controlled comparison results.

`[Findings placeholder: measured findings only.]`

## 9. Tables and figures: captions, source paths, and status

Do not populate any table or figure until the named source files exist and contain measured or verified values. Every reported value must cite its experiment ID and run ID. Replay artifacts are labeled `REPLAY` and are not experimental measurements.

### 9.1 Table placeholders

| # | Exact caption | Required source file path(s) | Status |
|---:|---|---|---|
| 1 | Related-work comparison aligned with `literature_gap.md`. | `ccto-research/documentation/literature_gap.md` | NO RESULTS UNTIL MEASURED |
| 2 | Verified component versions, configuration values, and artifact identifiers. | `ccto-research/documentation/environment_inventory.md`; `ccto-research/results/raw/<experiment_id>/<run_id>/config_snapshot.json`; `ccto-research/results/raw/<experiment_id>/<run_id>/config_validation.json`; `ccto-research/results/raw/<experiment_id>/<run_id>/environment_validation.json`; `ccto-research/results/processed/master_results.csv` | NO RESULTS UNTIL MEASURED |
| 3 | Cost model parameters, quality metrics, and pre-registered decision thresholds. | `ccto-research/configurations/ccto_default.json`; `ccto-research/configurations/ccto_sensitivity_grid.json`; `ccto-research/documentation/phase3_ccto.md`; `ccto-research/results/raw/<experiment_id>/<run_id>/config_snapshot.json` | NO RESULTS UNTIL MEASURED |
| 4 | Fixed-interval and CCTO experiment matrix with run IDs and seeds. | `ccto-research/datasets/run_plan.json`; `ccto-research/results/raw/<experiment_id>/<run_id>/run_summary.csv`; `ccto-research/results/processed/master_results.csv` | NO RESULTS UNTIL MEASURED |
| 5 | EC2 event ground-truth table. | `ccto-research/results/raw/<experiment_id>/<run_id>/events.csv`; `ccto-research/datasets/ground_truth_template.csv` | NO RESULTS UNTIL MEASURED |
| 6 | Raw cadence verification summary. | `ccto-research/results/raw/<experiment_id>/<run_id>/raw_samples.csv`; `ccto-research/results/raw/<experiment_id>/<run_id>/export_manifest.json`; `ccto-research/results/raw/<experiment_id>/<run_id>/run_summary.csv` | NO RESULTS UNTIL MEASURED |
| 7 | Storage, query, network, CPU, and memory results with uncertainty. | `ccto-research/results/raw/<experiment_id>/<run_id>/overhead.csv`; `ccto-research/results/raw/<experiment_id>/<run_id>/query_latency.csv`; `ccto-research/results/raw/<experiment_id>/<run_id>/run_summary.csv`; `ccto-research/results/processed/master_results.csv` | NO RESULTS UNTIL MEASURED |
| 8 | Decision audit log summary by reason code and rollback outcome. | `ccto-research/results/processed/decision_audit.jsonl`; replay `decision_log.jsonl`, `decisions.csv`, and `summary.json` under an approved replay output directory; label replay rows `REPLAY` | NO RESULTS UNTIL MEASURED |
| 9 | CloudWatch metric resolution, pricing basis, limitations, and comparison eligibility. | `ccto-research/documentation/cloudwatch_plan.md`; `ccto-research/reports/cloudwatch_observation_report.md`; `ccto-research/results/raw/EXP-CW-20261128/RUN-CW-BASIC-5M-002/run_summary.json`; `ccto-research/results/processed/cloudwatch_results.csv` | OBSERVATION VERIFIED; COMPARISON NO RESULTS UNTIL MEASURED |
| 10 | Threats-to-validity summary and mitigation status. | `ccto-research/documentation/methodology.md`; `ccto-research/documentation/integration_design.md`; `ccto-research/results/raw/<experiment_id>/<run_id>/runner.log`; `ccto-research/results/raw/<experiment_id>/<run_id>/run_summary.csv` | NO RESULTS UNTIL MEASURED |

### 9.2 Figure placeholders

| # | Exact caption | Required source file path(s) | Status |
|---:|---|---|---|
| 1 | End-to-end architecture and CCTO control boundary. | `ccto-research/documentation/current_architecture.md`; `ccto-research/documentation/integration_design.md` | NO RESULTS UNTIL MEASURED |
| 2 | Controller state machine showing hysteresis, dwell, and rollback. | `ccto-research/documentation/phase3_ccto.md`; replay `decisions.csv` under an approved replay output directory | NO RESULTS UNTIL MEASURED |
| 3 | Raw sample-timestamp timeline for fixed and CCTO policies. | `ccto-research/results/raw/<experiment_id>/<run_id>/raw_samples.csv` | NO RESULTS UNTIL MEASURED |
| 4 | Cost-quality frontier under fixed intervals and CCTO. | `ccto-research/results/processed/master_results.csv` | NO RESULTS UNTIL MEASURED |
| 5 | EC2 event timeline with ground truth and detection latency. | `ccto-research/results/raw/<experiment_id>/<run_id>/events.csv`; `ccto-research/results/raw/<experiment_id>/<run_id>/raw_samples.csv` | NO RESULTS UNTIL MEASURED |
| 6 | Storage growth over time by policy. | `ccto-research/results/raw/<experiment_id>/<run_id>/run_summary.csv`; `ccto-research/results/processed/master_results.csv` | NO RESULTS UNTIL MEASURED |
| 7 | Query latency distribution by policy and query type. | `ccto-research/results/raw/<experiment_id>/<run_id>/query_latency.csv` | NO RESULTS UNTIL MEASURED |
| 8 | Collector, exporter, and backend overhead over time. | `ccto-research/results/raw/<experiment_id>/<run_id>/overhead.csv` | NO RESULTS UNTIL MEASURED |
| 9 | Audit-log decision sequence around representative transitions and rollbacks. | `ccto-research/results/processed/decision_audit.jsonl`; replay `decision_log.jsonl` under an approved replay output directory | NO RESULTS UNTIL MEASURED |
| 10 | CloudWatch resolution caveat diagram or timeline. | `ccto-research/documentation/cloudwatch_plan.md`; `ccto-research/reports/figures/cloudwatch_basic_5m_001/index.md`; `ccto-research/reports/figures/cloudwatch_basic_5m_001/interval_histogram.svg` | OBSERVATION FIGURE GENERATED; COMPARISON NO RESULTS UNTIL MEASURED |

## 10. Discussion

`[Cost-quality envelope placeholder: report only measured trade-offs under the pre-registered constraints.]`

`[Operational interpretation placeholder: state when CCTO helps and when fixed intervals remain preferable, with measured evidence.]`

`[Relation to prior work placeholder: compare measured controller behavior with AdaMC, CloudCom 2025 pace scheduling, HotNets cost-quality sampling, TracePicker, and µView without overclaiming.]`

`[CloudWatch discussion: bounded proprietary comparator only; read-only CLI latency and 300s return cadence were observed, but no controlled comparison, cost result, or false 15-second equivalence is supported.]`

`[Quality-proxy discussion: unvalidated control signal only; do not infer event recall, MAE, RMSE, or detection delay from it.]`

## 11. Threats to validity

- Internal: `[configuration drift, workload contention, checksum mismatch, raw-export gaps, query failures]`; mitigation: preflight, exclusion rules, checksums, no concurrent experiments.
- External: `[single EC2 endpoint and one local target; provided research endpoint, not a stable public production artifact]`; mitigation: keep targets separate, bound claims, reproduce in an independent environment.
- Construct: `[unvalidated quality proxy, metric-semantics mismatch, event-threshold definition]`; mitigation: event ground truth, raw cadence, MAE/RMSE where reference series exist, explicit proxy limitation.
- Conclusion: `[repeat count, variance, uncertainty, price-source assumptions]`; mitigation: pre-registered tests, repeated runs, confidence intervals or equivalent uncertainty, verified pricing sources.
- Novelty: `[adaptive pacing and cost-quality framing already exist]`; mitigation: narrow contribution to validated controller behavior and reproducible artifacts.
- Security: `[publicly reachable Node Exporter endpoint is a security issue and not a recommended deployment pattern]`; mitigation: sanitization and authorization before publication.
- CloudWatch: `[AWS CLI wall-clock latency includes startup, opaque billing, no controlled workload, resolution differences, API limits]`; mitigation: label observations, redact account identity, report only verified fields, and mark all comparison and pricing fields `NOT VERIFIED`.

`[Threats-to-validity status table to be generated from measured records only.]`

## 12. Ethics, data availability, and reproducibility

- Confirm authorization for EC2 workload changes, metric collection, and event injection before any run.
- Do not disrupt shared infrastructure; document rate limits and safety stops.
- Replace or justify the public EC2 endpoint in the released artifact; do not expose credentials, account identifiers, billing identifiers, API keys, tokens, `.env` contents, or private dashboard URLs.
- Aggregate or redact CloudWatch cost data that reveals account-specific information.
- Pin container images, component versions, collector configurations, dashboards, and analysis dependencies; record checksums where possible.
- Release sanitized code, configurations, dashboards, event labels, raw exports or documented samples, analysis scripts, version pins, checksums, and a machine-readable manifest mapping results to run IDs and artifacts.
- State licenses for code, data, and figures; deposit the artifact in a persistent repository with a DOI or equivalent identifier.
- Document unverified baseline items, including runtime collector version, VM retention, Grafana datasource/dashboard API state, custom CloudWatch publication, CloudWatch pricing, and comparison eligibility. Verified AWS region and redacted identity artifacts are recorded separately.
- State that public Node Exporter exposure is a security issue and not a recommended deployment pattern.
- Do not publish fabricated, estimated, or vendor-claim results as measured findings.

`[Data availability statement placeholder: repository, DOI, license, and access conditions once verified.]`

`[Funding and conflict-of-interest statements placeholder: insert only verified information.]`

## 13. Conclusion

`[Conclusion placeholder: summarize only measured controller cost/quality/overhead findings, measured limitations, reproducible artifact availability, and open problems.]`

Do not state that CCTO reduces cost, improves quality, or reduces overhead until those outcomes are measured and statistically summarized.

## References

### Verified references from `documentation/literature_gap.md`

- [R1] Fodor and Sonkoly, "Adaptive Monitoring for Cloud-Native Microservices," IEEE/IFIP NOMS 2025. DOI: `10.1109/noms57970.2025.11073663`. Verification: DOI and abstract/institutional record verified on 2026-11-28.
- [R2] Marouf et al., "Towards a Generic and Configurable Approach to Dynamic Monitoring Pace Scheduling," IEEE CloudCom 2025. DOI: `10.1109/cloudcom67567.2025.11331575`. Verification: DOI, abstract, venue record, and project repository verified on 2026-11-28.
- [R3] Cornacchia et al., "Observability Is Eating Your Cores: Fine-Grained Analysis of Microservice Metrics with IPU-Hosted Sketches" (µView), USENIX NSDI 2026. URL: `https://www.usenix.org/conference/nsdi26/presentation/cornacchia`. Verification: presentation page and abstract verified on 2026-11-28.
- [R4] Xie et al., "TracePicker: Optimization-Based Trace Sampling for Microservice-Based Systems," FSE 2025 / Proceedings of the ACM on Software Engineering. DOI: `10.1145/3729351`. Verification: DOI and ACM abstract/full-text metadata verified on 2026-11-28.
- [R5] Yaseen et al., "Towards a Cost vs. Quality Sweet Spot for Monitoring Networks," ACM HotNets 2021. DOI: `10.1145/3484266.3487390`. Verification: DOI and ACM/MSR full text verified on 2026-11-28.
- [R6] Grambow et al., "Using Microbenchmark Suites to Detect Application Performance Changes," IEEE Transactions on Cloud Computing 2022. DOI: `10.1109/TCC.2022.3217947`. Verification: DOI and author-copy metadata verified on 2026-11-28.

### UNVERIFIED reference placeholders

- [R7 UNVERIFIED] Dedicated VictoriaMetrics or VictoriaLogs paper. Title, authors, venue, year, and DOI: UNVERIFIED. No peer-reviewed paper located on 2026-11-28. Do not cite as verified prior art.
- [R8 UNVERIFIED] Supplied OpenTelemetry DOI `10.1109/CLOUDCOM-OPT.2022.00013`. Title, authors, venue, and year: UNVERIFIED. DOI did not resolve through doi.org or Crossref on 2026-11-28. Resolve from an authoritative source or omit before submission.
- [R9 UNVERIFIED] Supplied Grafana DOI `10.1109/SRDS56900.2022.00013`. Title, authors, venue, and year: UNVERIFIED. DOI did not resolve through doi.org or Crossref on 2026-11-28. Resolve from an authoritative source or omit before submission.

Resolve or remove every `UNVERIFIED` citation and re-run the literature search immediately before submission.
