# Reliability of Event-Grounded Quality Validation for Local Open-Source Monitoring under Fixed Scrape Intervals

**Status:** Q1-target manuscript draft generated from measured B-Zero artifacts.  
**Scope:** local-only, $0-AWS evidence. No CloudWatch comparator or cost claim is made. CPU-only quality proxy remains NOT VALIDATED.  
**Primary experiment:** `EXP-BZERO-G2-LIVE-VALIDATION`, `EXP-BZERO-G3-180`.  
**Preregistration:** `ccto-research/documentation/preregistration_bzero_v1.md`.

## Abstract

Monitoring interval selection trades collection volume against the ability to observe short-lived operational events. This paper presents a B-Zero, local-only evaluation of an event-grounded quality signal and fixed scrape intervals in an open-source monitoring stack comprising Node Exporter, the OpenTelemetry Collector, VictoriaMetrics, and Grafana. We first validate a dedicated workload-event signal, `ccto_workload_event_active`, using a redesigned 180-second window with a 60-second positive event and a 60-second negative control window. On a fresh holdout, the signal achieved recall 1.0 and false-positive rate 0.0. We then applied the validated signal in a preregistered fixed-interval matrix of five scrape intervals over 25 randomized, non-overlapping runs with 120-second warmup, 180-second measurement, and 60-second cooldown. All runs were included and all storage measurements were verified. Lower intervals yielded higher sample completeness and lower median detection delay, while query-latency differences were small relative to confidence intervals: p50 ranged from 1.22 ms at 5 s to 1.24 ms at 30 s, and p95 ranged from 5.26 ms to 5.83 ms. Detection delay increased with interval, from 2.95 s at 5 s to 10.82 s at 30 s for quality-validated runs. At 30 s, three of five runs failed the false-positive criterion and were excluded from quality-aware interpretation. The study provides a reproducible, artifact-cited basis for event-grounded validation of monitoring quality without proprietary comparator or cost claims.

**Keywords:** monitoring, scrape interval, OpenTelemetry Collector, VictoriaMetrics, Node Exporter, event-grounded validation, quality-aware telemetry, reproducible systems evaluation.

## 1. Introduction

Fixed scrape intervals are a common default in infrastructure monitoring, but they impose a direct trade-off between telemetry volume and temporal fidelity. Short intervals increase sample density and may reduce event-detection delay; long intervals reduce collection and storage pressure but can miss or misalign short-lived events. Prior work has studied adaptive monitoring and cost-quality trade-offs, yet reproducible evidence that separates a validated quality signal from an unvalidated control proxy remains limited.

This paper makes three bounded contributions. First, we document a controlled local validation of a dedicated event signal that is distinct from an unvalidated CPU-derived proxy. Second, we report a preregistered fixed-interval evaluation in which every headline value is traceable to an experiment and run artifact. Third, we provide a negative result: a 30-second scrape interval produced false positives in three of five runs under the adopted validation rule, despite retaining all samples and verified storage measurements.

We do not claim novelty for adaptive scrape pacing, trace sampling, sketching, framework assembly, or visualization. We do not make CloudWatch comparison or monetary cost claims. The earlier CPU-only quality proxy is explicitly excluded from headline results because holdout validation failed.

## 2. System and experimental boundary

The monitored path was:

```text
local Node Exporter target
  -> OpenTelemetry Collector contrib prometheus receiver
  -> batch processor
  -> prometheusremotewrite exporter
  -> VictoriaMetrics
  -> Grafana queries and dashboards
```

All headline experiments targeted `node_exporter:9100` only. The remote target `198.51.100.9:9100` remained outside the intervention and was not modified. The collector configuration was changed only through an approval-gated local control script that recorded candidate and backup checksums, applied changes by container restart, and verified VM health and target availability.

A dedicated textfile metric, `ccto_workload_event_active`, was mounted into the local Node Exporter container. The workload generator set this metric to 1 during positive `cpu_spike` windows and to 0 during negative `normal` windows. This separates the quality ground-truth signal from the CPU utilization values used for workload generation.

## 3. Pre-registration and methods

### 3.1 G2 quality-signal validation

The preregistered signal acceptance criteria were recall at least 0.8 and false-positive rate exactly 0.0 on a fresh holdout. The detector used `ccto_workload_event_active >= 0.5`, minimum duration 1 s, and a 30 s match window.

The initial short-window design was rejected because 20–30 s windows were too short relative to 15–30 s scrape cadence. The final Q1 design used 180 s runs with:

- positive window: 15–75 s (`cpu_spike`, signal 1),
- negative window: 90–150 s (`normal/idle`, signal 0),
- trailing idle period,
- 1 s real-time signal capture.

Dev repeats R01–R03 were used for design confirmation. Holdout repeats R04–R05 were not used for tuning.

### 3.2 G3 fixed-interval matrix

The G3 experiment used `experiment_id=EXP-BZERO-G3-180` and a seeded randomized run order (`seed=20261130`). Five fixed baselines were evaluated:

| Baseline | Configured interval |
|---|---:|
| L1 | 5 s |
| L2 | 5 s |
| L3 | 10 s |
| L4 | 15 s |
| L5 | 30 s |

Each baseline had five repeats using the validated scheduled workload. Every run used 120 s warmup, 180 s measured duration, and 60 s cooldown. Runs were sequential and non-overlapping. Storage was measured from the Docker volume data path using verified `sudo -S du -sb` provenance.

### 3.3 Metrics

For each run, we extracted raw VictoriaMetrics export timestamps and values, expected and observed sample counts, missing and duplicate samples, query latency percentiles, storage byte delta, monitoring CPU/RSS/network overhead, and event-detection outcomes. Quality-validated runs were those where `quality_proxy_validated=true` in the run notes, corresponding to recall 1.0 and FPR 0.0 for the scheduled signal.

Confidence intervals are normal-approximation 95% intervals computed from the five repeats per baseline. They are descriptive of the measured runs and are not pooled across workloads or targets.

### 3.4 Exclusion rules

Runs were to be excluded for failed verification, missing raw export, checksum mismatch, invalid event windows, concurrent activity, or unverified storage. All 25 G3 runs were included and had verified storage. Three L5 runs failed the quality criterion and are retained as measured runs but excluded from quality-validated delay interpretation. No value was estimated or imputed.

## 4. Results

### 4.1 G2 event-signal validation

The G2 rerun produced `g2_pass=true`.

| Split | Runs | Positive events | Detected | Recall | Negative windows | False positives | FPR | Result |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| Dev | 3 | 3 | 3 | 1.0 | 3 | 0 | 0.0 | PASS |
| Holdout | 2 | 2 | 2 | 1.0 | 2 | 0 | 0.0 | PASS |

Evidence: `ccto-research/results/processed/g2_validation_live.json`; raw artifacts under `ccto-research/results/raw/EXP-BZERO-G2-LIVE-VALIDATION/`; checksums in `ccto-research/results/processed/g2_live_validation_manifest.json`.

### 4.2 G3 run integrity

All 25 runs under `EXP-BZERO-G3-180` were `INCLUDED`, had `storage_verification_status=VERIFIED`, and achieved event recall 1.0. Twenty-two runs had FPR 0.0 and passed quality validation. Three L5 runs (`RUN-BZERO-G3-L5-SCHEDULED-R01`, `R03`, `R04`) had FPR 1.0 and are not used for quality-aware conclusions.

### 4.3 Fixed-interval outcomes

Values are mean [95% CI]. Query latency is in milliseconds. Storage delta is bytes. Detection delay is computed only from quality-validated runs.

| Baseline | Interval | n | Quality-validated n | Observed samples | Missing samples | Query p50 | Query p95 | Storage delta | Detection delay (s) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| L1 | 5 s | 5 | 5 | 70.8 [70.07, 71.53] | 2.2 [1.47, 2.93] | 1.22 [1.14, 1.31] | 5.83 [5.57, 6.09] | 116371.6 [-24842.37, 257585.57] | 2.95 [1.75, 4.15] |
| L2 | 5 s | 5 | 5 | 70.6 [70.12, 71.08] | 2.4 [1.92, 2.88] | 1.30 [1.23, 1.37] | 5.79 [5.43, 6.15] | 84523.0 [-1103.50, 170149.50] | 2.37 [0.65, 4.09] |
| L3 | 10 s | 5 | 5 | 35.0 [35.00, 35.00] | 2.0 [2.00, 2.00] | 1.32 [1.20, 1.45] | 5.27 [5.10, 5.44] | -132571.6 [-419094.89, 153951.69] | 5.19 [2.83, 7.55] |
| L4 | 15 s | 5 | 5 | 23.4 [22.92, 23.88] | 1.6 [1.12, 2.08] | 1.31 [1.12, 1.50] | 5.44 [4.88, 6.00] | -32746.4 [-171973.16, 106480.36] | 9.41 [4.49, 14.33] |
| L5 | 30 s | 5 | 2 | 11.8 [11.41, 12.19] | 1.2 [0.81, 1.59] | 1.24 [1.08, 1.40] | 5.26 [4.57, 5.95] | 100867.0 [20135.11, 181598.89] | 10.82 [7.82, 13.82] |

Evidence: `ccto-research/results/raw/EXP-BZERO-G3-180/<run_id>/run_summary.json`; aggregate table generated in `ccto-research/results/processed/bzero_g3_aggregates.json`.

## 5. Discussion

The validated event signal passed on a fresh holdout after the window design was corrected. This is the central reliability result: quality validation must use a signal whose sampling window is long enough for the scrape cadence under test. Short windows produced misleading detections in earlier pilot runs.

In the fixed-interval matrix, sample completeness decreased monotonically with interval, and quality-validated detection delay increased from approximately 2–3 s at 5 s intervals to approximately 10 s at 30 s intervals. Query latency differences were small relative to their confidence intervals, so the evidence does not support a strong query-latency ordering among these baselines. Storage deltas had wide intervals and are not sufficient to claim a storage advantage for any baseline.

The 30 s baseline merits caution. Although it had the lowest missing-sample count, three of five runs failed the false-positive criterion. This negative result is consistent with coarse sampling causing the detector to overlap the adjacent negative window. It supports conservative interpretation of 30 s collection for short-lived events rather than a general statement that 30 s is unusable.

The CPU-only aggregate proxy remains excluded. The corrected CPU-rate holdout check failed, and the redesigned signal result must not be generalized to the old proxy.

## 6. Threats to validity

- **Internal validity:** The validation uses a synthetic workload signal emitted through a real textfile collector path and stored in VictoriaMetrics; it does not prove detection of arbitrary production anomalies.
- **Construct validity:** The event signal validates workload-window detection, not semantic anomaly classification or user-visible incident impact.
- **External validity:** One local host, one target, one monitoring stack, and one event pattern were evaluated; results should not be generalized to multi-host production systems.
- **Statistical conclusion validity:** Five repeats per baseline provide descriptive confidence intervals but limited power for formal equivalence or superiority tests.
- **Storage validity:** Storage deltas were verified but affected by backend background activity; wide intervals preclude strong storage claims.
- **Scrape alignment:** The 30 s FPR failures show that window length and phase alignment can dominate conclusions for coarse intervals.

## 7. Reproducibility and data availability

All headline artifacts are local and traceable:

- G2 validation: `ccto-research/results/processed/g2_validation_live.json`, `ccto-research/results/processed/g2_live_validation_manifest.json`, and `ccto-research/results/raw/EXP-BZERO-G2-LIVE-VALIDATION/`.
- G3 matrix: `ccto-research/datasets/bzero_g3_scheduled_180_plan.json`, `ccto-research/results/raw/EXP-BZERO-G3-180/`, and `ccto-research/results/processed/bzero_g3_aggregates.json`.
- Preregistration: `ccto-research/documentation/preregistration_bzero_v1.md`.
- Protocol: `ccto-research/documentation/quality_validation_protocol.md`.
- Storage method: `du_size()` in `ccto-research/experiment/runner.py`.
- Collector control: `ccto-research/scripts/local_config_control.py` and `ccto-research/results/processed/decision_audit.jsonl`.

No secrets, tokens, account identifiers, or remote-target configuration changes are part of the headline evidence. A public repository and DOI must be added only after sanitization and author approval.

## 8. Conclusion

A redesigned workload-event signal passed fresh-holdout validation in a local open-source monitoring stack. Applying that signal in a preregistered fixed-interval matrix showed predictable sample-completeness and detection-delay trade-offs, small query-latency differences, noisy storage deltas, and a clear false-positive failure mode at 30 s in three of five runs. These findings support event-grounded validation as a prerequisite for quality-aware telemetry claims and provide a reproducible B-Zero evidence package without CloudWatch, pricing, or CPU-proxy claims.

## References

- [R1] Fodor and Sonkoly, “Adaptive Monitoring for Cloud-Native Microservices,” IEEE/IFIP NOMS 2025. DOI: `10.1109/noms57970.2025.11073663`.
- [R2] Marouf et al., “Towards a Generic and Configurable Approach to Dynamic Monitoring Pace Scheduling,” IEEE CloudCom 2025. DOI: `10.1109/cloudcom67567.2025.11331575`.
- [R3] Cornacchia et al., “Observability Is Eating Your Cores: Fine-Grained Analysis of Microservice Metrics with IPU-Hosted Sketches,” USENIX NSDI 2026. URL: `https://www.usenix.org/conference/nsdi26/presentation/cornacchia`.
- [R4] Xie et al., “TracePicker: Optimization-Based Trace Sampling for Microservice-Based Systems,” FSE 2025 / PACMSE. DOI: `10.1145/3729351`.
- [R5] Yaseen et al., “Towards a Cost vs. Quality Sweet Spot for Monitoring Networks,” ACM HotNets 2021. DOI: `10.1145/3484266.3487390`.
- [R6] Grambow et al., “Using Microbenchmark Suites to Detect Application Performance Changes,” IEEE Transactions on Cloud Computing 2022. DOI: `10.1109/TCC.2022.3217947`.

Unverified OpenTelemetry, Grafana, and dedicated VictoriaMetrics references were omitted rather than cited without verification.
