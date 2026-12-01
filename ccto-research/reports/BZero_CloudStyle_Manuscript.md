# An event-grounded framework for quality validation and scrape-interval evaluation in local cloud monitoring

**RESEARCH Open Access — journal-style draft**

**Author(s):** [to be completed by authors]  
**Affiliation(s):** [to be completed by authors]  
**Correspondence:** [to be completed by authors]

## Abstract

Monitoring interval selection determines the temporal fidelity of operational telemetry and the volume of data retained for analysis. This paper presents a B-Zero framework for validating a workload-grounded quality signal and evaluating fixed scrape intervals in a local open-source monitoring stack comprising Node Exporter, the OpenTelemetry Collector, VictoriaMetrics, and Grafana. The framework separates an event-quality signal from unvalidated resource proxies, applies an approval-gated local configuration workflow, and requires every reported metric to be traceable to a run artifact. A redesigned 180 s validation protocol was applied to the `ccto_workload_event_active` signal, with a 60 s positive window, a 60 s negative control window, and 1 s real-time capture. On the fresh holdout, the detector achieved recall 1.0 and false-positive rate 0.0. The validated workload was then used in a preregistered matrix of five fixed scrape intervals over 25 sequential, non-overlapping runs. All runs were included and all storage checks were verified. Sample completeness decreased monotonically with interval, from 70.8 observed samples at 5 s to 11.8 at 30 s. Quality-validated detection delay increased from 2.95 s and 2.37 s at 5 s to 10.82 s at 30 s. Query-latency differences were small relative to confidence intervals: p50 ranged from 1.22 ms to 1.32 ms, and p95 ranged from 5.26 ms to 5.83 ms. At the 30 s interval, three of five runs failed the false-positive criterion and were excluded from quality-aware interpretation. The results provide a reproducible basis for interval evaluation without CloudWatch comparison, monetary cost claims, or unvalidated CPU-proxy evidence.

**Keywords:** cloud monitoring; data quality; scrape interval; OpenTelemetry; VictoriaMetrics; event-grounded validation; reproducible evaluation

## 1 Introduction

Fixed scrape intervals are the default control knob in many pull-based monitoring systems. Shortening the interval raises sample density and may reduce event-detection latency, but increases collection and storage work. Lengthening the interval reduces telemetry volume but can misalign short-lived events with the sampling grid. This trade-off is especially important when monitoring claims are used to support quality-aware orchestration or self-healing decisions.

Existing research has studied adaptive monitoring pace, trace sampling, sketch-based metric processing, and cost-quality trade-offs. However, a monitoring report can still overstate what has been measured if the ground-truth signal is not validated, if run artifacts do not support the aggregate values, or if a coarse scrape interval creates false detections. A defensible evaluation therefore needs a validation layer between workload generation and reported monitoring quality.

This paper frames that problem as a B-Zero local monitoring study. B-Zero here denotes a scope in which no proprietary comparator, cloud billing endpoint, remote intervention, or monetary cost claim is used. The study does not introduce a new monitoring framework, sketching method, or adaptive scheduler. Its contributions are:

1. An event-grounded validation workflow that distinguishes a validated workload-event signal from an unvalidated resource proxy.
2. A preregistered fixed-interval evaluation in which all headline values are traceable to experiment and run artifacts.
3. A reproducible negative result showing that a 30 s scrape interval produced false positives in three of five runs under the adopted validation rule.
4. An evidence discipline that separates verified measurements, quality-validated runs, excluded interpretations, and unavailable evidence.

## 2 Background and related work

Monitoring management in cloud and edge systems often addresses three separate questions: what to collect, how frequently to collect it, and how to distinguish useful signals from telemetry noise. Table 1 summarizes representative work and the specific gap addressed here.

| Work | Primary focus | Relevance and boundary for this study |
|---|---|---|
| Fodor and Sonkoly [1] | Adaptive monitoring for cloud-native microservices | Motivates interval adaptation; does not provide the event-signal validation protocol used here |
| Marouf et al. [2] | Dynamic monitoring pace scheduling | Supports the importance of pace control; this study evaluates fixed intervals only |
| Cornacchia et al. [3] | Sketch-based fine-grained metric processing | Addresses metric processing cost; not evaluated in this local OpenTelemetry pipeline |
| Xie et al. [4] | Trace sampling optimization | Related telemetry-volume problem, but trace sampling is distinct from metric scrape cadence |
| Yaseen et al. [5] | Cost versus quality in monitoring networks | Motivates explicit quality boundaries; this paper makes no monetary cost claim |
| Grambow et al. [6] | Microbenchmark suites for performance change detection | Supports controlled workload design; this study validates a workload-event signal before interpretation |

*Table 1. Related work and the boundary of the present study.*

Unlike scheduler- or sketch-centric studies, this work treats the quality signal itself as an object of validation. The central question is not whether a monitoring system can collect more data, but whether a reported quality outcome is supported by a signal whose sampling window is compatible with the scrape cadence under test.

## 3 B-Zero framework

### 3.1 Architecture

The local evidence pipeline is shown in Fig. 1. A workload generator emits scheduled positive and negative windows and writes `ccto_workload_event_active` through a textfile collector. Node Exporter exposes the signal together with host metrics. The OpenTelemetry Collector receives Prometheus-format metrics, applies batching, and exports to VictoriaMetrics through remote write. Grafana queries the stored series. Configuration changes are made only through an approval-gated local control path that records checksums and container restarts.

### 3.2 Event-grounded quality signal

The quality signal is distinct from CPU utilization. CPU values are generated by the workload and measured by the monitoring stack, but CPU-only quality inference remains NOT VALIDATED in this study. The dedicated event signal is set to 1 only during positive `cpu_spike` windows and to 0 during negative `normal` or idle windows. A detector declares a positive event when the signal is at least 0.5 for at least 1 s and matches the scheduled positive window within 30 s. Acceptance requires recall at least 0.8 and false-positive rate exactly 0.0 on a fresh holdout.

### 3.3 Measurement and validation workflow

Fig. 2 shows the redesigned 180 s validation window. The positive window occupies 15-75 s, the negative window occupies 90-150 s, and a guard interval separates them. This design was chosen after shorter 20-30 s windows proved too short relative to 15-30 s scrape cadence. The detector delay is measured from the start of the positive window to the first qualifying signal sample. A false positive is any qualifying signal during the negative window.

Fig. 3 shows the real-time capture for holdout R04. The signal transitions from 0 to 1 shortly after the positive window begins, remains high through the positive window, returns to 0, and stays low through the negative control window. The first detected sample is marked.

### 3.4 Evidence discipline

Every headline result is tied to an `experiment_id` and `run_id`. A run may be INCLUDED only if verification passes, raw exports are present, checksums are consistent, event windows are valid, there is no concurrent activity, and storage verification succeeds. Values that cannot be verified remain `NOT VERIFIED`, `NOT VALIDATED`, or `EXCLUDED`; no value is estimated or imputed.

## 4 Experimental design

### 4.1 Research questions

- RQ1: Does the redesigned event signal satisfy the preregistered acceptance criteria on a fresh holdout?
- RQ2: Do all configured runs complete with included status and verified storage?
- RQ3: How do fixed scrape intervals affect sample completeness, query latency, storage delta, and detection delay?
- RQ4: Does a coarse scrape interval introduce a quality-validation failure mode?

### 4.2 Environment and baselines

The experiment used `experiment_id=EXP-BZERO-G2-LIVE-VALIDATION` for signal validation and `EXP-BZERO-G3-180` for the interval matrix. The G3 matrix used seeded randomized run order with 25 sequential, non-overlapping runs. Each run had 120 s warmup, 180 s measured duration, and 60 s cooldown. Table 2 lists the baselines.

| Baseline | Configured interval | Workload | Repeats | Measured duration |
|---|---|---|---|---|
| L1 | 5 s | scheduled | 5 | 180 s |
| L2 | 5 s | scheduled | 5 | 180 s |
| L3 | 10 s | scheduled | 5 | 180 s |
| L4 | 15 s | scheduled | 5 | 180 s |
| L5 | 30 s | scheduled | 5 | 180 s |

*Table 2. Fixed-interval experimental baselines. The matrix does not include CCTO default or ablation cells.*

### 4.3 Metrics

For each run, the runner recorded expected and observed samples, missing and duplicate samples, VictoriaMetrics query latency percentiles, Docker volume storage delta, monitoring process overhead, event recall, event detection delay, and false-positive rate. Quality-validated runs are those whose run notes report `quality_proxy_validated=true`, corresponding to recall 1.0 and FPR 0.0 for the scheduled signal. Confidence intervals are normal-approximation 95% intervals over repeats within a baseline.

### 4.4 Artifacts and reproducibility

The primary artifacts are `g2_validation_live.json`, `g2_live_validation_manifest.json`, the raw G2 run directories, the G3 plan `bzero_g3_scheduled_180_plan.json`, the 25 G3 `run_summary.json` files, and the paper manifest generated with this document. The preregistration and protocol are stored under `ccto-research/documentation/`. Public repository and DOI fields must be added only after sanitization and author approval.

## 5 Results

### 5.1 G2 event-signal validation

The G2 rerun passed. Table 3 reports the dev and holdout aggregates. The fresh holdout achieved recall 1.0 and FPR 0.0 with two positive events and two negative windows.

| Split | Runs | Positive events | Detected | Recall | Negative windows | False positives | FPR | Result |
|---|---|---|---|---|---|---|---|---|
| dev | 3 | 3 | 3 | 1.0 | 3 | 0 | 0.0 | PASS |
| holdout | 2 | 2 | 2 | 1.0 | 2 | 0 | 0.0 | PASS |

*Table 3. Event-grounded signal validation from `g2_validation_live.json`.*

### 5.2 Run integrity

All 25 G3 runs were INCLUDED, all storage measurements were VERIFIED, and all runs achieved event recall 1.0. Twenty-two runs had FPR 0.0 and were quality-validated. Three L5 runs had FPR 1.0 and are retained as measured runs but excluded from quality-aware delay interpretation: RUN-BZERO-G3-L5-SCHEDULED-R01, RUN-BZERO-G3-L5-SCHEDULED-R03, RUN-BZERO-G3-L5-SCHEDULED-R04.

### 5.3 Sample completeness

Fig. 4 shows observed samples per 180 s run. Observed sample counts declined from 70.8 and 70.6 at 5 s to 35.0 at 10 s, 23.4 at 15 s, and 11.8 at 30 s. Missing samples were small in absolute terms and did not show a monotonic interval pattern.

### 5.4 Query latency and storage

Fig. 5 shows detection delay, Fig. 6 shows query latency, and Fig. 7 shows storage delta. Query p50 and p95 differences were small relative to their confidence intervals, so the evidence does not support a strong query-latency ordering. Storage deltas were verified but had wide intervals; no baseline can be claimed as storage-optimal from these runs.

### 5.5 Detection delay and failure modes

For quality-validated runs, detection delay increased with interval, from 2.95 s and 2.37 s at 5 s to 10.82 s at 30 s. The 30 s baseline also contained the three FPR failures. This supports a conservative interpretation: coarse intervals may retain scheduled event detection while still failing a zero-FPR validation rule when window phase and scrape alignment overlap adjacent conditions.

| Baseline | Interval | n | Quality n | Observed samples | Missing samples | Query p50 (ms) | Query p95 (ms) | Storage delta (bytes) | Delay (s) |
|---|---|---|---|---|---|---|---|---|---|
| L1 | 5 s | 5 | 5 | 70.80 [70.07, 71.53] | 2.20 [1.47, 2.93] | 1.22 [1.14, 1.31] | 5.83 [5.57, 6.09] | 116372 [-24842, 257586] | 2.95 [1.75, 4.15] |
| L2 | 5 s | 5 | 5 | 70.60 [70.12, 71.08] | 2.40 [1.92, 2.88] | 1.30 [1.23, 1.37] | 5.79 [5.43, 6.15] | 84523 [-1103, 170149] | 2.37 [0.65, 4.09] |
| L3 | 10 s | 5 | 5 | 35.00 [35.00, 35.00] | 2.00 [2.00, 2.00] | 1.32 [1.20, 1.45] | 5.27 [5.10, 5.44] | -132572 [-419095, 153952] | 5.19 [2.83, 7.55] |
| L4 | 15 s | 5 | 5 | 23.40 [22.92, 23.88] | 1.60 [1.12, 2.08] | 1.31 [1.12, 1.50] | 5.44 [4.88, 6.00] | -32746 [-171973, 106480] | 9.41 [4.49, 14.33] |
| L5 | 30 s | 5 | 2 | 11.80 [11.41, 12.19] | 1.20 [0.81, 1.59] | 1.24 [1.08, 1.40] | 5.26 [4.57, 5.95] | 100867 [20135, 181599] | 10.82 [7.82, 13.82] |

*Table 4. Mean values with 95% confidence intervals from the 25 G3 run summaries. Delay is computed only from quality-validated runs.*

## 6 Discussion

### 6.1 Principal findings

The main finding is methodological. A quality signal can pass a validation gate on a fresh holdout when its window is long enough for the cadence under test, but the same validation rule can still fail at a coarse interval when guard time and scrape phase are insufficient. The 30 s result is therefore a reliability warning rather than a general claim that 30 s collection is unusable.

### 6.2 Implications for monitoring management

For teams using pull-based monitoring, interval selection should be coupled to event duration and an explicit false-positive criterion. Sample volume alone is an inadequate quality measure. Query latency and storage deltas may be relatively noisy or overlapping, while detection delay and false-positive behavior expose more decision-relevant differences.

### 6.3 Limitations

The validation uses a synthetic workload signal emitted through a real textfile collector path and stored in VictoriaMetrics. It does not prove detection of arbitrary production anomalies. The study uses one local host, one target, one stack, and one event pattern. Five repeats per baseline provide descriptive intervals but limited power for formal equivalence or superiority tests. G2 validation used real-time local capture rather than a full VM-scraped holdout, although G3 raw samples confirm VM ingestion of the metric. The CPU-only aggregate remains excluded because the corrected CPU-rate holdout check failed.

## 7 Conclusions and future work

This paper presented a B-Zero framework for event-grounded quality validation and scrape-interval evaluation. The redesigned signal passed fresh-holdout validation. A 25-run fixed-interval study showed predictable sample-completeness and detection-delay trade-offs, small query-latency differences, noisy storage deltas, and a clear false-positive failure mode at 30 s in three of five runs. Future work should extend the protocol to VM-scraped holdouts, multiple hosts and targets, longer event taxonomies, and adaptive schedulers whose decisions are gated by the same evidence discipline.

## Declarations

**Author contributions:** [to be completed by authors].  
**Funding:** [to be completed by authors].  
**Data availability:** All cited artifacts are currently local under `ccto-research/results/`; a public repository and DOI must be added after sanitization.  
**Code availability:** Runner, workload, validation, and paper-generation scripts are local under `ccto-research/scripts/` and `ccto-research/experiment/`.  
**Competing interests:** [to be declared by authors].  
**Ethics approval and consent to participate:** Not applicable.

## References

1. Fodor G, Sonkoly B (2025) Adaptive Monitoring for Cloud-Native Microservices. IEEE/IFIP NOMS 2025. DOI: 10.1109/noms57970.2025.11073663
2. Marouf M, et al. (2025) Towards a Generic and Configurable Approach to Dynamic Monitoring Pace Scheduling. IEEE CloudCom 2025. DOI: 10.1109/cloudcom67567.2025.11331575
3. Cornacchia G, et al. (2026) Observability Is Eating Your Cores: Fine-Grained Analysis of Microservice Metrics with IPU-Hosted Sketches. USENIX NSDI 2026. https://www.usenix.org/conference/nsdi26/presentation/cornacchia
4. Xie Y, et al. (2025) TracePicker: Optimization-Based Trace Sampling for Microservice-Based Systems. FSE 2025 / PACMSE. DOI: 10.1145/3729351
5. Yaseen A, et al. (2021) Towards a Cost vs. Quality Sweet Spot for Monitoring Networks. ACM HotNets 2021. DOI: 10.1145/3484266.3487390
6. Grambow M, et al. (2022) Using Microbenchmark Suites to Detect Application Performance Changes. IEEE Transactions on Cloud Computing 2022. DOI: 10.1109/TCC.2022.3217947

Unverified OpenTelemetry, Grafana, and dedicated VictoriaMetrics references were omitted rather than cited without verification.

## Figure captions

Fig. 1 Architecture of the local B-Zero monitoring and evidence pipeline. Solid arrows denote telemetry flow; dashed arrows denote control, configuration, and evidence flow.  
Fig. 2 Preregistered 180 s signal-validation window design and detector rule.  
Fig. 3 Signal trace for holdout R04 with event windows and the first detected positive sample.  
Fig. 4 Observed samples per 180 s run by baseline with 95% confidence intervals.  
Fig. 5 Event-detection delay by interval for quality-validated runs with 95% confidence intervals.  
Fig. 6 VictoriaMetrics query latency percentiles by baseline with 95% confidence intervals.  
Fig. 7 Docker volume storage delta per run by baseline with 95% confidence intervals.
