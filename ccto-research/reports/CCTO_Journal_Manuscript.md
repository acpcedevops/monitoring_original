# Framework Implementation of an Open-Source Monitoring Stack Using Node Exporter, OpenTelemetry Collector, VictoriaMetrics, and Grafana with CCTO

**RESEARCH Open Access — journal-style draft**

**Sarin S. Deore and Dr. Dipak Raskar**

## Abstract

Monitoring frameworks for cloud systems must balance temporal fidelity, storage growth, query latency, and operational cost. This paper develops an open-source monitoring framework based on Node Exporter, the OpenTelemetry Collector, VictoriaMetrics, and Grafana, and extends it with Cost-Constrained and Quality-Aware Telemetry Optimization (CCTO). Existing studies have examined monitoring tools, adaptive pacing, edge-cloud telemetry, observability, anomaly detection, and cost-quality trade-offs [1-75]; however, many adaptive approaches assume an unvalidated quality proxy. CCTO addresses this gap by treating event-grounded quality validation as an admission condition before any budgeted scrape-interval decision. The framework includes a data plane for metric collection, storage, and visualization and a control plane that encodes sample-budget constraints, quality constraints, hysteresis, dwell time, rollback, and audit records. We validate the quality gate on a fresh holdout using the `ccto_workload_event_active` signal with recall 1.0 and false-positive rate 0.0. We then evaluate five fixed scrape intervals over 25 sequential, non-overlapping runs. All runs were included and storage was verified. Observed samples declined from 70.8 at 5 s to 11.8 at 30 s; quality-validated detection delay increased from 2.95 s to 10.82 s. Query latency differences were small relative to confidence intervals. A CCTO decision replay with a budget of 360 samples/hour selected the 10 s baseline, rejected 5 s baselines for budget, and rejected the 30 s baseline for false-positive failures. The contribution is an evidence-grounded CCTO framework and decision method; the benefit of live adaptive CCTO control was not evaluated in this study.

**Keywords:** cloud monitoring; observability; telemetry optimization; OpenTelemetry; VictoriaMetrics; data quality; scrape interval; cost-constrained monitoring

## 1 Introduction

### 1.1 First objective: develop the monitoring framework

The first objective of this work was to develop a monitoring framework using Node Exporter, OpenTelemetry Collector, VictoriaMetrics, and Grafana. Node Exporter exposes host and textfile metrics. The OpenTelemetry Collector receives Prometheus-format metrics through the prometheus receiver, batches them, and exports them through prometheusremotewrite. VictoriaMetrics stores the time series, and Grafana queries and visualizes the stored metrics. This objective is deliberately implementation-focused: the framework must be reproducible from open-source components and must expose enough run-level evidence for later quality and cost analysis.

### 1.2 Modified objective: add CCTO as the novelty

The modified objective was to extend this framework with Cost-Constrained and Quality-Aware Telemetry Optimization (CCTO), using existing research to define a new control-plane contribution. Prior work establishes the importance of cloud monitoring tools and taxonomies [1-10], adaptive and self-adaptive monitoring [11-14], cost/energy-aware control [19-30], edge-cloud continuum orchestration [31-45], data quality [46-53], anomaly detection [54-63], and microservice observability and root-cause analysis [64-75]. The gap addressed here is that budgeted scrape-interval adaptation is unsafe if the quality signal used to authorize adaptation has not itself passed a fresh-holdout validation gate.

CCTO is therefore introduced as a novel framework extension with four elements: (i) an explicit sample-budget model, (ii) a validated event-grounded quality gate, (iii) hysteresis, dwell time, and rollback guardrails for interval changes, and (iv) an audit record linking decisions to run artifacts. This study validates the quality-gate component and demonstrates a decision replay; it does not claim that the full live adaptive controller has been experimentally validated.

### 1.3 Contributions

1. A reproducible open-source monitoring framework built from Node Exporter, OpenTelemetry Collector, VictoriaMetrics, and Grafana.
2. A CCTO control-plane design that converts literature-derived cost-quality concerns into an auditable admission procedure.
3. A fresh-holdout validation of the event-grounded quality signal used by the CCTO gate.
4. A preregistered fixed-interval evaluation with 25 artifact-cited runs.
5. A CCTO decision replay showing how budget and quality constraints interact under measured outcomes.

## 2 Background and related work

### 2.1 Evidence map

| Reference range | Theme |
|---|---|
| 1-18 | Cloud monitoring frameworks, tools, and architectures |
| 19-30 | Adaptive monitoring, cost/energy awareness, and QoS control |
| 31-45 | Edge, fog, cloud-continuum orchestration and resource management |
| 46-53 | Data quality, telemetry, and observability foundations |
| 54-63 | Anomaly detection and time-series monitoring |
| 64-75 | Microservice observability, anomaly detection, and root-cause analysis |

*Table 1. Evidence map. The retained reference set contains 75 Q1/Q2 journal articles, and each range is cited in this section.*

### 2.2 Monitoring frameworks and tools

Cloud monitoring surveys and taxonomies identify collection, aggregation, analysis, and visualization as recurring framework responsibilities [1-5]. Tool-oriented studies examine monitoring architectures, IaaS monitoring, commercial tools, and adaptive architectures [6-10]. Earlier adaptive and elastically managed monitoring systems motivate control beyond static collection [11-14]. This paper builds on that line of work by implementing a local open-source data plane and adding a control plane whose decisions are conditioned on a validated quality signal.

### 2.3 Cost, energy, and QoS control

Cost and energy studies show that monitoring and resource management cannot be separated from operational constraints [19-30]. Work on QoS-driven monitoring, isolation-based anomaly detection, adaptive anomaly detection, energy-aware placement, and sustainability-aware scheduling provides the basis for an explicit budget term. CCTO operationalizes a simplified sample-rate budget, cost(I)=3600/I samples per hour, while refusing decisions that fail the quality gate.

### 2.4 Edge-cloud continuum and data quality

Continuum research emphasizes heterogeneity, orchestration, distributed storage, and cross-layer management [31-45]. Data-quality work highlights completeness, validity, timeliness, and sensor-data reliability [46-53]. The reference paper on predictive monitoring and data-quality assurance in the cloud continuum is directly related to the present objective because it separates monitoring levels and validates data before consumption [46]. Our approach adapts the quality-assurance idea to scrape-interval decisions in a local monitoring stack.

### 2.5 Observability, anomaly detection, and root cause analysis

Anomaly detection and observability studies show that telemetry value depends on representation, calibration, and cross-signal correlation [54-75]. These works also demonstrate that metrics, logs, and traces are complementary but that data quality and sampling choices affect conclusions. CCTO does not propose a new anomaly detector; it uses a validated workload-event signal as a narrow, auditable admission condition for telemetry optimization.

### 2.6 Research gap and novelty

The literature supports adaptive monitoring, observability, continuum orchestration, and quality-aware analytics, but it does not by itself justify a budgeted interval change from an unvalidated proxy. The CCTO novelty is the combination of: a budgeted interval model, a validated event-signal gate, guardrails, auditability, and a measured decision replay. The controller is a design contribution; only its quality gate and replay are evaluated here.

## 2.7 Evidence synthesis by theme

The retained corpus was organized into six themes so that the literature search directly supports the two objectives. The first objective is supported by framework, tool, and architecture studies; the second objective is supported by adaptive monitoring, cost-aware control, continuum orchestration, data quality, anomaly detection, and observability research. This organization avoids treating the reference list as a detached appendix and makes each design choice traceable to a literature strand.

### 2.7.1 Cloud monitoring frameworks, tools, and architectures

References 1-18 cover surveys, taxonomies, monitoring platforms, and monitoring architectures for cloud and distributed systems. These studies establish that a monitoring framework normally spans collection, transport, storage, analysis, and presentation layers, and that a practical implementation must make these layers explicit. The present framework follows that decomposition with Node Exporter as the metric source, the OpenTelemetry Collector as the transport and processing layer, VictoriaMetrics as the time-series store, and Grafana as the query and visualization layer. The contribution is not a new collector or database; it is a reproducible integration whose run-level artifacts can support later optimization decisions.

Tool-oriented work in this range also distinguishes infrastructure-level metrics from service-level and application-level telemetry. The B-Zero implementation intentionally begins with a narrow host-level signal path so that quality and cost claims can be tied to a controlled event source. This narrow scope is a validity boundary rather than a claim that host metrics are sufficient for all cloud-monitoring problems. The architecture is therefore evaluated as an evidence-producing monitoring framework, not as a complete observability platform for arbitrary microservices.

### 2.7.2 Adaptive monitoring, cost, energy, and QoS control

References 19-30 motivate the idea that monitoring frequency, resource use, and service objectives are coupled. Adaptive monitoring research shows that static collection intervals can be inefficient when workload conditions change, while cost- and energy-aware studies show that data volume and operational overhead are legitimate optimization variables. CCTO adopts a deliberately simple cost term, cost(I)=3600/I samples per hour, because it is directly measurable for a scrape interval and can be checked before a decision is applied. The simplified model does not include network bytes, query cost, or monetary price because those values were not measured in this study.

The QoS-related literature supports the second half of the admission rule: optimization should not proceed when evidence quality is unacceptable. CCTO therefore treats quality as a hard constraint rather than a weighted penalty. This choice makes decisions conservative and auditable. It also means that no interval is authorized solely because it reduces sample count; every candidate must first pass the validated event-signal gate. The replay result later illustrates why this matters for the cheapest baseline.

### 2.7.3 Edge, fog, and cloud-continuum orchestration

References 31-45 address heterogeneous orchestration, distributed resource management, and the movement of computation across edge, fog, and cloud environments. This literature is relevant because monitoring control planes are themselves distributed control systems: they observe state, evaluate constraints, and enact configuration changes. The CCTO controller is placed outside the collector process so that evidence evaluation and telemetry forwarding remain separable. That separation mirrors the orchestration boundary common in continuum systems and reduces the risk that a control decision corrupts the data path it is trying to optimize.

The present study does not claim a multi-site continuum deployment. It uses the continuum literature to justify the control-plane boundary, the need for explicit state, and the importance of auditable transitions. A production extension would need to handle network partitions, multiple targets, and competing control loops. Those concerns are identified as future work and are not represented as validated outcomes.

### 2.7.4 Data quality, telemetry, and observability foundations

References 46-53 establish that data completeness, validity, timeliness, and provenance affect downstream analytics. In monitoring systems, a low scrape rate can reduce storage and query load while simultaneously weakening the ability to detect short events. This tension is central to CCTO. The quality gate proposed here is intentionally narrow: it validates a dedicated workload-event signal with a fresh holdout before the signal is allowed to influence interval admission.

This study does not use CPU utilization as a quality oracle. CPU-only inference was not used because CPU variation can arise from unrelated processes and does not provide an unambiguous event label. The dedicated signal is synthetic in origin, but it travels through the real textfile collection path, Node Exporter, the OpenTelemetry Collector, and VictoriaMetrics. The validation therefore tests the observability path for the signal rather than the realism of the application workload.

### 2.7.5 Anomaly detection and time-series monitoring

References 54-63 cover anomaly detection, time-series representation, alerting, and monitoring for cloud systems. CCTO does not introduce or evaluate a new anomaly detector. The detector used here is an event-matching rule over a binary signal, selected because it can be audited against explicit positive and negative windows. This keeps the quality decision interpretable and prevents the optimization study from depending on an unvalidated machine-learning component.

The anomaly-detection literature nevertheless informs the evaluation metrics. Recall, false-positive rate, and detection delay are reported separately because a single aggregate score would hide the failure mode observed at the 30 s interval. A controller that optimizes cost without explicit false-positive constraints could select an interval that appears economical but produces unacceptable false positives.

### 2.7.6 Microservice observability and root-cause analysis

References 64-75 address microservice observability, log-metric correlation, anomaly diagnosis, and root-cause analysis. These studies show that high-quality telemetry is a prerequisite for reliable diagnosis in complex systems. They also show that sampling and collection choices can change which signals are available for correlation. CCTO is positioned upstream of diagnosis: it decides whether a scrape interval is admissible before telemetry is consumed by diagnostic or AIOps methods.

The scope boundary is important. This paper does not evaluate root-cause localization accuracy, service dependency inference, or microservice fault diagnosis. It evaluates whether a validated quality signal can constrain a budgeted scrape-interval replay. The microservice literature is cited because it establishes why trustworthy telemetry collection matters, not because the present experiment implements those analyses.


## 3 Framework architecture

### 3.1 Data plane

Fig. 1 shows the developed framework. The data plane is the monitoring stack required by objective O1. The local workload generator writes `ccto_workload_event_active` through a textfile collector. Node Exporter exposes the signal and host metrics. The OpenTelemetry Collector scrapes the target and exports to VictoriaMetrics. Grafana queries VictoriaMetrics. Only `node_exporter:9100` was changed; the remote target remained unchanged.

### 3.2 CCTO control plane

CCTO is outside the collector process. It receives candidate intervals and cost budgets, checks sample-rate cost, checks quality evidence, applies hysteresis and dwell constraints, and records decisions. Rollback is specified for failed verification or failed quality checks. In this study, collector configuration changes for fixed baselines were applied through the approval-gated local control script, while the CCTO controller itself was not wired as a live adaptive loop.

### 3.3 Event-grounded admission rule

The admission rule uses the dedicated signal rather than CPU utilization. CPU utilization was not used as a quality oracle. The detector declares a positive event when `ccto_workload_event_active >= 0.5` for at least 1 s and matches the scheduled positive window within 30 s. Acceptance requires recall at least 0.8 and FPR exactly 0.0. Fig. 2 summarizes the 180 s validation design and the CCTO admission path.

## 3.4 Data-plane implementation details

The workload generator schedules positive and negative windows and writes the binary signal to the textfile directory mounted into Node Exporter. Node Exporter exposes both host metrics and the textfile metric. The OpenTelemetry Collector uses a prometheus receiver to scrape the configured target and a batch processor before remote writing to VictoriaMetrics. Grafana queries VictoriaMetrics for visualization. The measured evidence path therefore includes each open-source component named in the first objective.

The local-only boundary was preserved throughout. The control script applied changes to the local collector configuration and restarted the local stack after verification. The remote monitoring target remained unchanged at its existing interval. This boundary prevents the experiment from being confused with a multi-target field study and keeps all timed observations attributable to the local collection path.

The metric path was verified at two levels. Local real-time capture was used for the G2 holdout, and G3 run summaries confirmed that ccto_workload_event_active was ingested in the VM-side artifacts. This two-level check supports the claim that the signal is observable through the implemented framework. It does not convert the G2 local capture into a full VM-scraped holdout, and that limitation is retained explicitly.

## 3.5 Artifact chain and run execution

Each run used a named experiment and run identifier, a configuration file, a checksum, a start and end time, and a run summary. Warmup, measured duration, and cooldown were separated so that configuration effects did not contaminate the measured interval. Runs were sequential and non-overlapping. Inclusion required verification of the raw export, event windows, concurrency status, storage status, and checksum consistency.

The evidence model follows a simple rule: a derived table or figure may summarize only artifacts that exist under the results directory, and a claim that cannot be traced to an experiment and run identifier is excluded. This rule is applied to the manuscript itself. The paper generator writes a manifest containing hashes and byte counts for the manuscript, figures, and reference set.

## 3.6 Configuration governance and local-only boundary

Collector configuration changes were approval-gated and verified after application. A configuration was accepted only when the observed effective interval matched the intended baseline and the local stack remained healthy. The workflow also supported rollback, but rollback was a specified control capability rather than an evaluated live-controller outcome.

This governance choice separates fixed-baseline measurement from adaptive control. During G3, interval changes were experimental treatments applied by the runner, not autonomous decisions produced by CCTO. The later decision replay consumes the measured outcomes as evidence and applies the CCTO admission rule offline.


## 4 CCTO controller specification

CCTO is defined as a control-plane framework that selects a scrape interval only when both a cost constraint and an evidence-quality constraint are satisfied. Let I be a candidate scrape interval in seconds. The sample-rate cost is cost(I)=3600/I. Let B be the configured budget in samples per hour. A candidate is budget-admissible when cost(I) is at most B. Let Q(I) denote the quality-gate result derived from validated event evidence for that candidate. A candidate is quality-admissible when Q(I)=PASS.

### 4.1 Admission algorithm

The admission algorithm evaluates candidates in a deterministic sequence. It first rejects candidates that exceed the budget, then rejects candidates that fail the quality gate, then applies hysteresis and dwell checks, and finally records a decision with supporting artifact identifiers. The order is deliberate: quality is not traded against cost after a budget pass, because the observed 30 s failure mode shows that a cheap interval may still be inadmissible.

- Step 1: enumerate candidate intervals and identify the current active interval.

- Step 2: compute cost(I)=3600/I and discard candidates with cost(I)>B.

- Step 3: attach quality evidence from validated run artifacts and discard candidates with Q(I)=FAIL.

- Step 4: require the candidate improvement to exceed the hysteresis threshold.

- Step 5: require the current interval to have remained stable for the dwell period.

- Step 6: select the admissible candidate with the smallest validated detection delay.

- Step 7: write an audit record containing constraints, evidence, decision, and rollback status.

### 4.2 Hysteresis, dwell time, and rollback

Hysteresis prevents repeated switching caused by small differences between candidates. Dwell time prevents rapid oscillation after a change has been applied. Rollback specifies the action when verification fails after application or when later evidence invalidates the decision. These guardrails are part of the CCTO design because adaptive monitoring systems can become unstable when every small observation triggers a new configuration change.

In this study, hysteresis, dwell, and rollback are specified but not experimentally exercised as a live control loop. The replay applies the budget and quality gates to measured baselines and uses the minimum validated delay as the selection criterion. The replay therefore demonstrates the admission logic, not the temporal behavior of a deployed controller.

### 4.3 Auditability and decision evidence

Every CCTO decision is intended to be reconstructable. The audit record identifies the candidate interval, budget, derived cost, quality result, evidence run identifiers, hysteresis and dwell outcomes, rollback status, configuration checksum, and final decision. This design makes a decision reviewable without relying on informal operator memory.

Auditability also supports evidence integrity. If a later artifact is invalidated, the decision that depended on it can be identified and revisited. The manifest produced for this manuscript applies the same principle at the publication level by binding output files to checksums.

### 4.4 Validation boundary

Only the event-grounded quality gate and the offline decision replay are evaluated. The controller design is informed by the literature, but the manuscript does not claim a validated live adaptive benefit. Live adaptation, rollback behavior, multi-target operation, and production cost savings were not evaluated in this study.


## 5 Experimental design

### 5.1 Research questions

- RQ1: Does the implemented framework produce verifiable run-level telemetry under the open-source stack?
- RQ2: Does the event-grounded quality gate pass a fresh holdout?
- RQ3: How do fixed scrape intervals affect completeness, latency, storage, and detection delay?
- RQ4: What decision does CCTO replay produce when budget and quality constraints are applied to the measured baselines?

### 5.2 Signal validation

G2 used `EXP-BZERO-G2-LIVE-VALIDATION`. Dev repeats R01-R03 were used for design confirmation; holdout R04-R05 were not used for tuning. Runs were 180 s with positive window 15-75 s, negative window 90-150 s, and 1 s real-time signal capture.

### 5.3 Fixed-interval matrix

G3 used `EXP-BZERO-G3-180` with 25 randomized, sequential, non-overlapping runs. Each run had 120 s warmup, 180 s measured duration, and 60 s cooldown. Baselines were L1=5 s, L2=5 s, L3=10 s, L4=15 s, and L5=30 s. Storage was verified from the Docker volume data path. Fig. 3 shows an actual holdout trace.

### 5.4 Metrics and evidence rules

For each run, the system recorded observed and expected samples, missing and duplicate samples, query latency percentiles, storage delta, monitoring overhead, recall, detection delay, and FPR. A run was included only if verification, raw export, checksums, event windows, concurrency checks, and storage verification passed. No value was estimated or imputed.

## 5.5 Hypotheses and estimands

RQ1 is answered by implementation evidence: the stack was assembled, the signal was exposed, and run artifacts were produced. RQ2 is answered by the G2 holdout result using recall and false-positive rate against pre-specified positive and negative windows. RQ3 is answered by descriptive estimates of sample completeness, query latency, storage delta, and detection delay under five fixed intervals. RQ4 is answered by applying the CCTO admission rule to those measured estimates.

The estimands are means with 95% confidence intervals computed from five runs per baseline. These intervals are descriptive and are not powered hypothesis tests. The analysis does not claim causal generality beyond the tested host, target, workload pattern, and stack configuration. The two 5 s baselines are retained as separate randomized repeats because they test whether repeated configuration of the same nominal interval produces comparable measurements.

## 5.6 Evidence rule application

A run was included only when it had a complete run summary, a verified configuration, non-overlapping timing, storage verification, and a valid event window structure. Duplicate samples were checked but did not invalidate a run when absent. FPR failure did not remove a run from volume or latency summaries; it removed the run from quality-aware delay interpretation. This distinction preserves measurable cost evidence while preventing unreliable quality claims.

The exclusion rule is conservative for CCTO. The three 30 s runs with FPR failures remain visible in the artifact inventory and are explicitly named in the results. No value was repaired, imputed, or replaced. The quality gate uses the observed outcome, including failures, rather than a sanitized subset.

## 5.7 Measurement definitions

Observed samples count scraped values in the measured window. Expected samples are derived from the configured interval and measured duration. Missing samples are the difference between expected and observed samples. Query latency is reported as p50 and p95 over the measurement queries executed by the runner. Storage delta is the verified difference in the Docker volume data path before and after the run.

Detection delay is the elapsed time from the start of a positive window to the first matching signal observation. Recall is the fraction of eligible positive events detected. FPR is the fraction of negative windows incorrectly classified as positive. The quality gate accepts a signal only when recall is at least 0.8 and FPR is exactly 0.0.


## 6 Results

### 6.1 Framework development outcome

The framework was implemented end to end. Node Exporter exposed host and textfile metrics, the OpenTelemetry Collector scraped and exported them, VictoriaMetrics stored them, and Grafana queried them. The local textfile collector path was mounted into Node Exporter, and the metric `ccto_workload_event_active` was observed through the local capture path and confirmed in the VM-ingested G3 artifacts. The CCTO control-plane specification and audit-gated configuration workflow were implemented as a decision layer, but live adaptive interval control was outside the experimental scope; therefore, its benefit was not evaluated here.

### 6.2 Quality-gate validation

| Split | Runs | Positive events | Detected | Recall | Negative windows | False positives | FPR | Result |
|---|---|---|---|---|---|---|---|---|
| dev | 3 | 3 | 3 | 1.0 | 3 | 0 | 0.0 | PASS |
| holdout | 2 | 2 | 2 | 1.0 | 2 | 0 | 0.0 | PASS |

*Table 2. G2 validation result from `g2_validation_live.json`.*

The holdout achieved recall 1.0 and FPR 0.0, satisfying the admission criterion. Fig. 3 shows that the signal transitioned after the positive window began and stayed low during the negative control window.

### 6.3 Fixed-interval outcomes

All 25 G3 runs were INCLUDED, all storage checks were VERIFIED, and all runs achieved recall 1.0. Twenty-two runs had FPR 0.0 and were quality-validated. Three L5 runs failed the FPR criterion: RUN-BZERO-G3-L5-SCHEDULED-R01, RUN-BZERO-G3-L5-SCHEDULED-R03, RUN-BZERO-G3-L5-SCHEDULED-R04. These runs remain in volume and latency summaries but are excluded from quality-aware delay interpretation.

| Baseline | Interval | n | Quality n | Observed samples | Missing samples | Query p50 (ms) | Query p95 (ms) | Storage delta (bytes) | Delay (s) |
|---|---|---|---|---|---|---|---|---|---|
| L1 | 5 s | 5 | 5 | 70.80 [70.07, 71.53] | 2.20 [1.47, 2.93] | 1.22 [1.14, 1.31] | 5.83 [5.57, 6.09] | 116372 [-24842, 257586] | 2.95 [1.75, 4.15] |
| L2 | 5 s | 5 | 5 | 70.60 [70.12, 71.08] | 2.40 [1.92, 2.88] | 1.30 [1.23, 1.37] | 5.79 [5.43, 6.15] | 84523 [-1103, 170149] | 2.37 [0.65, 4.09] |
| L3 | 10 s | 5 | 5 | 35.00 [35.00, 35.00] | 2.00 [2.00, 2.00] | 1.32 [1.20, 1.45] | 5.27 [5.10, 5.44] | -132572 [-419095, 153952] | 5.19 [2.83, 7.55] |
| L4 | 15 s | 5 | 5 | 23.40 [22.92, 23.88] | 1.60 [1.12, 2.08] | 1.31 [1.12, 1.50] | 5.44 [4.88, 6.00] | -32746 [-171973, 106480] | 9.41 [4.49, 14.33] |
| L5 | 30 s | 5 | 2 | 11.80 [11.41, 12.19] | 1.20 [0.81, 1.59] | 1.24 [1.08, 1.40] | 5.26 [4.57, 5.95] | 100867 [20135, 181599] | 10.82 [7.82, 13.82] |

*Table 3. Mean values with 95% confidence intervals from the 25 G3 run summaries.*

Observed samples declined monotonically with interval. Query latency differences were small relative to confidence intervals, and storage deltas had wide intervals. Detection delay increased with interval for quality-validated runs. The 30 s interval revealed a failure mode: it was cheap in samples but failed the zero-FPR gate in three of five runs.

### 6.4 CCTO decision replay

With budget B=360 samples/hour, the CCTO replay table shows how cost and quality constraints interact.

| Baseline | Interval | Samples/hour | Budget gate | Quality gate | Mean delay (s) | Replay decision |
|---|---|---|---|---|---|---|
| L1 | 5 s | 720 | FAIL | PASS | 2.95 | BUDGET REJECT |
| L2 | 5 s | 720 | FAIL | PASS | 2.37 | BUDGET REJECT |
| L3 | 10 s | 360 | PASS | PASS | 5.19 | SELECT |
| L4 | 15 s | 240 | PASS | PASS | 9.41 | FEASIBLE |
| L5 | 30 s | 120 | PASS | FAIL | 10.82 | QUALITY REJECT |

*Table 4. CCTO decision replay using measured fixed-interval outcomes. This is not a live adaptive-controller experiment.*

The replay selected L3 at 10 s because it satisfied the budget and quality gates with lower delay than L4. L1 and L2 were rejected by budget. L5 passed the budget gate but failed the quality gate because of the three FPR failures. Fig. 8 visualizes this admission outcome.

## 6.5 Per-baseline interpretation

### 6.5.1 L1: 5 s repeat one

L1 produced 70.8 observed samples on average and a mean quality-validated detection delay of 2.95 s. Its sample rate exceeded the replay budget, so it is informative as a high-fidelity reference point but not admissible at B=360. The result supports the expected trade-off: shorter intervals improve temporal fidelity at the cost of higher sample volume.

### 6.5.2 L2: 5 s repeat two

L2 produced 70.6 observed samples and a mean delay of 2.37 s. The similarity to L1 indicates that repeated configuration of the same nominal interval produced comparable collection behavior. Like L1, L2 was rejected by the replay budget.

### 6.5.3 L3: 10 s

L3 produced 35.0 observed samples, passed both gates, and had a mean delay of 5.19 s. Under B=360, it was the selected replay baseline because it satisfied the budget and quality constraints with lower delay than the admissible 15 s baseline. This selection is a decision replay outcome, not evidence that a live adaptive controller improved the system.

### 6.5.4 L4: 15 s

L4 produced 23.4 observed samples and a mean delay of 9.41 s. It passed the replay gates but was not selected because L3 provided lower validated delay within the same budget. L4 illustrates an admissible but dominated candidate under the observed measurements.

### 6.5.5 L5: 30 s

L5 produced the lowest sample count, 11.8 on average, but three of five runs failed the zero-FPR criterion. The quality-validated subset had a mean delay of 10.82 s, yet the gate result is FAIL for replay because failures are not ignored. L5 demonstrates why the proposed controller treats quality as a hard admission constraint.

## 6.6 Cross-baseline synthesis

Across baselines, sample count decreased as interval length increased. This relationship is mechanically expected from the scrape interval, but the measured values confirm that the implemented stack realized the intended pacing. Missing-sample counts remained modest, and all run summaries reported storage verification. The result supports the framework objective: the stack produced auditable measurements under controlled interval changes.

Detection delay increased with interval length for quality-validated runs. Query latency percentiles did not show a monotonic increase and were small relative to confidence intervals, so the study does not claim a strong latency effect. Storage deltas were noisy, so the study also does not claim a precise storage saving coefficient. These boundaries prevent the results from being overstated.

The replay outcome is driven by the interaction of two constraints. A budget-only rule would prefer longer intervals; a quality-only rule might prefer the shortest interval; CCTO applies quality first within the budget and selects the admissible candidate with the lowest validated delay. At B={budget}, that intersection is L3.


## 7 Discussion

### 7.1 Principal findings

The principal finding is that quality validation should precede cost-constrained telemetry optimization. The CCTO replay would have rejected the lowest-cost baseline L5 because the measured evidence failed the FPR criterion. A cost-only controller could choose L5 incorrectly. A quality-only controller might choose 5 s and exceed the budget. CCTO makes the trade-off explicit and auditable.

### 7.2 Relation to prior work

The framework aligns with monitoring taxonomies [1-10] and adaptive monitoring research [11-14], while the cost term follows cost/energy-aware studies [19-30]. The CCTO quality gate extends data-quality and continuum-monitoring ideas [31-53]. The decision replay is deliberately narrower than anomaly-detection and AIOps systems [54-75], because the goal is trustworthy interval admission rather than anomaly classification.

### 7.3 Limitations

The quality signal is synthetic but emitted through a real textfile collector path and stored in VictoriaMetrics. G2 used real-time local capture rather than a full VM-scraped holdout, although G3 confirms VM ingestion. One host, one target, one stack, and one event pattern were evaluated. Five repeats per baseline provide descriptive intervals only. Live CCTO adaptation, rollback behavior, and multi-target operation remain future work.

## 7.4 Operational implications

For operators, the main implication is to validate the signal used for adaptation before allowing it to control collection frequency. A metric that appears correlated with workload events may still fail on a holdout or produce false positives under a longer interval. The observed L5 failures show why a holdout gate is a necessary admission condition rather than a decorative validation step.

The framework also suggests a conservative deployment sequence: implement the open-source data plane, establish artifact-backed baselines, validate the quality signal, replay decisions offline, and only then consider a live controller. This sequence limits the risk that adaptive changes are justified by unvalidated evidence.

## 7.5 Relation to controller guardrails

Hysteresis and dwell time address temporal stability, while rollback addresses recovery after invalid decisions. Although these mechanisms were not exercised live, their need follows from the measured variability. Storage deltas had wide intervals and query latency did not change monotonically, so a controller reacting to small fluctuations could switch intervals without a reliable benefit.

The replay intentionally avoids a learned policy. The decision table is small, traceable, and reproducible from the run summaries. This design is less expressive than reinforcement learning or adaptive forecasting approaches in the literature, but it is appropriate for an evidence-integrity-focused study.

## 7.6 Reproducibility and evidence integrity

Reproducibility is supported by named experiment identifiers, run identifiers, configuration checksums, raw artifacts, processed summaries, generated figures, and a manuscript manifest. The paper generator does not introduce experimental values; it reads the processed and raw artifacts and formats them. This separation makes it possible to regenerate the manuscript after correcting an artifact while preserving a checksum trail.

The limitation is that the artifacts remain local and contain environment-specific paths. A public release requires sanitization, removal of secrets, and a reviewed data-availability statement. Until that sanitization is complete, the correct status is local artifact availability rather than public reproducibility.


## 8 Conclusions and future work

This paper developed the required open-source monitoring framework and introduced CCTO as a literature-informed novelty that adds budgeted, quality-gated, auditable telemetry optimization. The event-grounded quality gate passed a fresh holdout. A 25-run fixed-interval study showed monotonic sample-completeness decline, increasing detection delay, small query-latency differences, and noisy storage deltas. A CCTO decision replay selected the 10 s baseline and rejected the cheapest 30 s baseline on quality grounds. Future work should implement the live controller, validate VM-scraped holdouts, evaluate multiple targets, and test hysteresis, dwell, and rollback under production-like workloads.

## Appendix A: Purpose and organization of the appendices

The appendices are included to hold verification material that is necessary for reproducibility and claim auditing but too detailed for the main narrative. They do not introduce new experiments or new claims. Instead, they show the run-level evidence, the intended decision schema, the reference mapping, the status of each claim, the artifact paths, the replay sensitivity, the validity boundaries, and the protocol constants. This organization lets a reader audit the paper without interrupting the argument in Sections 1-8.

## Appendix B: Run-level artifact inventory

Table 5 lists the 25 G3 runs in execution order. Run labels abbreviate identifiers of the form RUN-BZERO-G3-<baseline>-SCHEDULED-Rnn. Obs, Exp, Miss, and Dup denote observed, expected, missing, and duplicate samples. Delay is the event-detection delay in seconds, and QV indicates whether the run passed the quality gate. Rows marked NO remain included for volume and latency summaries but are excluded from quality-aware delay interpretation.

## Appendix C: CCTO audit record schema

Table 6 defines the fields intended for each CCTO decision record. The schema is a design artifact. It is not evidence that the full controller was deployed, and no live audit records are claimed in this manuscript.

## Appendix D: Reference evidence index

Table 7 maps each retained Q1/Q2 journal reference to its evidence theme code and quartile. Theme codes correspond to T1 cloud monitoring frameworks, T2 adaptive and cost-aware monitoring, T3 edge-cloud continuum orchestration, T4 data quality and observability, T5 anomaly detection and time-series monitoring, and T6 microservice observability and root-cause analysis. Full bibliographic entries and DOI links follow in the reference list.


| Run | Base | I (s) | Obs | Exp | Miss | Dup | p50 ms | p95 ms | Storage B | Delay s | FPR | QV |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| R03 | L3 | 10 | 35 | 37 | 2 | 0 | 1.45 | 5.18 | 78576 | 2.807 | 0.0 | YES |
| R03 | L2 | 5 | 70 | 73 | 3 | 0 | 1.36 | 5.33 | 213375 | 2.880 | 0.0 | YES |
| R01 | L4 | 15 | 23 | 25 | 2 | 0 | 1.31 | 5.47 | 59123 | 13.237 | 0.0 | YES |
| R04 | L2 | 5 | 71 | 73 | 2 | 0 | 1.21 | 5.59 | 3780 | 0.114 | 0.0 | YES |
| R04 | L5 | 30 | 12 | 13 | 1 | 0 | 1.42 | 6.43 | 181572 | 20.179 | 1.0 | NO |
| R04 | L3 | 10 | 35 | 37 | 2 | 0 | 1.44 | 5.60 | -398736 | 9.224 | 0.0 | YES |
| R03 | L4 | 15 | 24 | 25 | 1 | 0 | 1.09 | 4.78 | 110245 | 7.691 | 0.0 | YES |
| R02 | L2 | 5 | 71 | 73 | 2 | 0 | 1.39 | 6.09 | 134978 | 4.796 | 0.0 | YES |
| R02 | L4 | 15 | 24 | 25 | 1 | 0 | 1.14 | 4.98 | 33007 | 5.127 | 0.0 | YES |
| R05 | L4 | 15 | 23 | 25 | 2 | 0 | 1.38 | 5.54 | -289172 | 3.867 | 0.0 | YES |
| R02 | L5 | 30 | 11 | 13 | 2 | 0 | 1.13 | 4.97 | 126614 | 12.348 | 0.0 | YES |
| R04 | L1 | 5 | 72 | 73 | 1 | 0 | 1.26 | 5.47 | -105068 | 4.674 | 0.0 | YES |
| R01 | L5 | 30 | 12 | 13 | 1 | 0 | 1.11 | 4.51 | 147648 | 24.728 | 1.0 | NO |
| R01 | L1 | 5 | 71 | 73 | 2 | 0 | 1.36 | 5.99 | -1891 | 2.105 | 0.0 | YES |
| R05 | L3 | 10 | 35 | 37 | 2 | 0 | 1.10 | 5.24 | 100792 | 2.746 | 0.0 | YES |
| R03 | L5 | 30 | 12 | 13 | 1 | 0 | 1.10 | 4.72 | -55834 | 21.082 | 1.0 | NO |
| R01 | L2 | 5 | 70 | 73 | 3 | 0 | 1.34 | 6.32 | 97070 | 3.426 | 0.0 | YES |
| R03 | L1 | 5 | 70 | 73 | 3 | 0 | 1.09 | 5.89 | 226755 | 2.010 | 0.0 | YES |
| R05 | L2 | 5 | 71 | 73 | 2 | 0 | 1.22 | 5.62 | -26588 | 0.625 | 0.0 | YES |
| R02 | L3 | 10 | 35 | 37 | 2 | 0 | 1.32 | 5.20 | -569318 | 6.209 | 0.0 | YES |
| R01 | L3 | 10 | 35 | 37 | 2 | 0 | 1.32 | 5.12 | 125828 | 4.979 | 0.0 | YES |
| R02 | L1 | 5 | 71 | 73 | 2 | 0 | 1.19 | 5.61 | 196983 | 1.761 | 0.0 | YES |
| R04 | L4 | 15 | 23 | 25 | 2 | 0 | 1.64 | 6.44 | -76935 | 17.113 | 0.0 | YES |
| R05 | L1 | 5 | 70 | 73 | 3 | 0 | 1.24 | 6.20 | 265079 | 4.194 | 0.0 | YES |
| R05 | L5 | 30 | 12 | 13 | 1 | 0 | 1.45 | 5.69 | 104335 | 9.286 | 0.0 | YES |

*Table 5. Run-level artifact inventory for all 25 G3 runs in execution order.*

| Field | Meaning |
|---|---|
| decision_id | Stable identifier for one interval-admission decision. |
| timestamp_utc | UTC time at which the decision was produced. |
| current_interval_s | Active scrape interval before the decision. |
| candidate_interval_s | Proposed scrape interval under evaluation. |
| budget_samples_per_hour | Configured maximum sample rate. |
| cost_samples_per_hour | Derived cost 3600 divided by candidate interval. |
| quality_gate_status | PASS or FAIL from the validated event-signal gate. |
| evidence_run_ids | Run artifacts used to support the quality decision. |
| hysteresis_pass | Whether the proposed change exceeds the minimum material improvement. |
| dwell_pass | Whether the current interval has remained stable for the dwell period. |
| rollback_status | NOT_TRIGGERED, TRIGGERED, or VERIFIED after rollback. |
| config_sha256 | Checksum of the collector configuration associated with the decision. |
| final_decision | KEEP, APPLY, or ROLLBACK with a human-readable reason. |

*Table 6. CCTO audit record schema. This is a design artifact, not a claim of live controller deployment.*

| Ref | Q | Theme | Journal | DOI |
|---|---|---|---|---|
| 1 | Q1 | T1 | Computer Networks | doi:10.1016/j.comnet.2013.04.001 |
| 2 | Q1 | T1 | Future Generation Computer Systems | doi:10.1016/j.future.2013.02.011 |
| 3 | Q1 | T1 | Journal of Cloud Computing Advances Systems and Applications | doi:10.1186/s13677-014-0024-2 |
| 4 | Q1 | T1 | Journal of Parallel and Distributed Computing | doi:10.1016/j.jpdc.2014.06.007 |
| 5 | Q1 | T1 | Journal of Network and Computer Applications | doi:10.1016/j.jnca.2017.08.021 |
| 6 | Q1 | T1 | IEEE Access | doi:10.1109/access.2018.2864573 |
| 7 | Q2 | T1 | Cluster Computing | doi:10.1007/s10586-017-1657-y |
| 8 | Q2 | T1 | Computing | doi:10.1007/s00607-014-0398-5 |
| 9 | Q2 | T1 | Software Quality Journal | doi:10.1007/s11219-020-09524-z |
| 10 | Q1 | T1 | IEEE Access | doi:10.1109/access.2023.3281860 |
| 11 | Q1 | T1 | IEEE Transactions on Cloud Computing | doi:10.1109/tcc.2015.2511760 |
| 12 | Q1 | T1 | Future Generation Computer Systems | doi:10.1016/j.future.2017.09.067 |
| 13 | Q1 | T1 | IEEE Transactions on Services Computing | doi:10.1109/tsc.2014.2302810 |
| 14 | Q1 | T1 | Journal of Parallel and Distributed Computing | doi:10.1016/j.jpdc.2014.08.007 |
| 15 | Q1 | T1 | IEEE Access | doi:10.1109/access.2022.3231622 |
| 16 | Q1 | T1 | Future Generation Computer Systems | doi:10.1016/j.future.2014.12.008 |
| 17 | Q2 | T1 | Journal of Grid Computing | doi:10.1007/s10723-015-9357-4 |
| 18 | Q2 | T1 | Concurrency and Computation Practice and Experience | doi:10.1002/cpe.4694 |
| 19 | Q2 | T2 | Journal of Ambient Intelligence and Humanized Computing | doi:10.1007/s12652-016-0434-8 |
| 20 | Q2 | T2 | Concurrency and Computation Practice and Experience | doi:10.1002/cpe.4169 |
| 21 | Q2 | T2 | Concurrency and Computation Practice and Experience | doi:10.1002/cpe.4193 |
| 22 | Q1 | T2 | IEEE Transactions on Cloud Computing | doi:10.1109/tcc.2015.2453988 |
| 23 | Q1 | T2 | IEEE Access | doi:10.1109/access.2018.2813541 |
| 24 | Q1 | T2 | Future Generation Computer Systems | doi:10.1016/j.future.2016.06.029 |
| 25 | Q1 | T2 | Future Generation Computer Systems | doi:10.1016/j.future.2017.07.044 |
| 26 | Q1 | T2 | IEEE Internet of Things Journal | doi:10.1109/jiot.2021.3064986 |
| 27 | Q2 | T2 | Cluster Computing | doi:10.1007/s10586-024-04308-7 |
| 28 | Q1 | T2 | Future Generation Computer Systems | doi:10.1016/j.future.2026.108414 |
| 29 | Q1 | T2 | IEEE Access | doi:10.1109/access.2025.3596118 |
| 30 | Q1 | T2 | IEEE Transactions on Services Computing | doi:10.1109/tsc.2020.2995937 |
| 31 | Q1 | T3 | Computer Networks | doi:10.1016/j.comnet.2022.109189 |
| 32 | Q1 | T3 | IEEE Transactions on Services Computing | doi:10.1109/tsc.2019.2962682 |
| 33 | Q1 | T3 | IEEE Transactions on Services Computing | doi:10.1109/tsc.2022.3206770 |
| 34 | Q1 | T3 | IEEE Access | doi:10.1109/access.2019.2939614 |
| 35 | Q1 | T3 | IEEE Transactions on Industrial Informatics | doi:10.1109/tii.2021.3102158 |
| 36 | Q1 | T3 | Journal of Systems and Software | doi:10.1016/j.jss.2017.10.033 |
| 37 | Q1 | T3 | Internet of Things | doi:10.1016/j.iot.2024.101272 |
| 38 | Q2 | T3 | The International Journal of High Performance Computing Applications | doi:10.1177/1094342019877383 |
| 39 | Q1 | T3 | Future Generation Computer Systems | doi:10.1016/j.future.2025.107931 |
| 40 | Q1 | T3 | Future Generation Computer Systems | doi:10.1016/j.future.2024.05.056 |
| 41 | Q1 | T3 | Computer Science Review | doi:10.1016/j.cosrev.2025.100782 |
| 42 | Q1 | T3 | IEEE Internet Computing | doi:10.1109/mic.2023.3284693 |
| 43 | Q1 | T3 | Future Generation Computer Systems | doi:10.1016/j.future.2023.12.032 |
| 44 | Q1 | T3 | IEEE Internet Computing | doi:10.1109/mic.2026.3662064 |
| 45 | Q1 | T3 | Future Generation Computer Systems | doi:10.1016/j.future.2024.06.043 |
| 46 | Q1 | T4 | Journal of Cloud Computing Advances Systems and Applications | doi:10.1186/s13677-026-00881-x |
| 47 | Q1 | T4 | IEEE Internet of Things Journal | doi:10.1109/jiot.2024.3454241 |
| 48 | Q1 | T4 | Journal of Network and Computer Applications | doi:10.1016/j.jnca.2025.104116 |
| 49 | Q1 | T4 | Internet of Things | doi:10.1016/j.iot.2023.100769 |
| 50 | Q1 | T4 | Information Systems | doi:10.1016/j.is.2016.02.003 |
| 51 | Q1 | T4 | Internet of Things | doi:10.1016/j.iot.2020.100346 |
| 52 | Q1 | T4 | Computer Networks | doi:10.1016/j.comnet.2020.107386 |
| 53 | Q1 | T4 | IEEE Access | doi:10.1109/access.2023.3281480 |
| 54 | Q1 | T5 | ACM Computing Surveys | doi:10.1145/3691338 |
| 55 | Q1 | T5 | IEEE Access | doi:10.1109/access.2021.3107975 |
| 56 | Q1 | T5 | IEEE Transactions on Cloud Computing | doi:10.1109/tcc.2024.3466174 |
| 57 | Q1 | T5 | IEEE Transactions on Network and Service Management | doi:10.1109/tnsm.2022.3225753 |
| 58 | Q2 | T5 | Journal of Grid Computing | doi:10.1007/s10723-023-09727-1 |
| 59 | Q1 | T5 | Journal of Cloud Computing Advances Systems and Applications | doi:10.1186/s13677-023-00491-x |
| 60 | Q1 | T5 | IEEE Transactions on Services Computing | doi:10.1109/tsc.2025.3610402 |
| 61 | Q2 | T5 | Journal of Grid Computing | doi:10.1007/s10723-026-09846-5 |
| 62 | Q1 | T5 | IEEE Transactions on Services Computing | doi:10.1109/tsc.2026.3667576 |
| 63 | Q1 | T5 | IEEE Access | doi:10.1109/access.2024.3481676 |
| 64 | Q1 | T6 | IEEE Transactions on Services Computing | doi:10.1109/tsc.2026.3701934 |
| 65 | Q1 | T6 | IEEE Transactions on Network and Service Management | doi:10.1109/tnsm.2025.3634590 |
| 66 | Q1 | T6 | Journal of Systems and Software | doi:10.1016/j.jss.2023.111917 |
| 67 | Q1 | T6 | IEEE Access | doi:10.1109/access.2020.3044610 |
| 68 | Q2 | T6 | Cluster Computing | doi:10.1007/s10586-026-06095-9 |
| 69 | Q1 | T6 | Software Practice and Experience | doi:10.1002/spe.3208 |
| 70 | Q2 | T6 | Computer Communications | doi:10.1016/j.comcom.2023.03.028 |
| 71 | Q1 | T6 | Journal of Network and Computer Applications | doi:10.1016/j.jnca.2022.103515 |
| 72 | Q1 | T6 | IEEE Transactions on Services Computing | doi:10.1109/tsc.2019.2940009 |
| 73 | Q1 | T6 | Journal of Systems and Software | doi:10.1016/j.jss.2019.110432 |
| 74 | Q1 | T6 | IEEE Transactions on Services Computing | doi:10.1109/tsc.2024.3478759 |
| 75 | Q1 | T6 | ACM Computing Surveys | doi:10.1145/3736755 |

*Table 7. Q1/Q2 reference evidence index. Full entries and DOI links follow in the reference list.*

## Appendix E: Evidence-to-claim ledger

Table 8 separates verified outcomes, descriptive interpretations, replay-only decisions, exclusions, and pending conditions. The purpose is to prevent a reader from treating a design artifact or an offline replay as a live experimental result. Every claim category is tied to the artifact type that supports it.

## Appendix F: Artifact and checksum map

Table 9 identifies the principal artifacts used by the manuscript. The CCTO paper manifest records hashes and byte counts for the generated manuscript files, figures, and reference set. The underlying experimental artifacts remain under ccto-research/results/.

## Appendix G: Budget sensitivity of CCTO replay

Table 10 varies the replay budget while holding the measured baseline outcomes fixed. The selected candidate is the feasible baseline with the smallest quality-validated mean detection delay. A result of NO ADMISSIBLE BASELINE means that no measured baseline satisfied both the budget and quality gates under that budget. This table is a sensitivity analysis of the stated replay rule and is not a new experiment.

At the primary budget of 360 samples/hour, L3 is selected. At 720 samples/hour, the 5 s baselines become budget-feasible and L2 has the lowest validated delay. At 240 samples/hour, only L4 remains admissible. At 120 samples/hour or below, L5 passes the budget check but fails the quality gate, leaving no admissible baseline. This behavior reflects the conservative CCTO design.

## Appendix H: Validity threats and mitigations

Table 11 summarizes the main validity threats and the mitigations or boundaries applied in this study. Several rows record a boundary rather than a mitigation because the concern was not experimentally resolved. These boundaries are part of the contribution: they define what CCTO does and does not establish.

## Appendix I: Protocol alignment

Table 12 records the protocol constants used in the signal validation and fixed-interval experiment. The constants are repeated here so that the decision replay can be interpreted without cross-referencing multiple documentation files. Values that were not validated are not added to this table.


| Claim | Status | Supporting evidence |
|---|---|---|
| Open-source framework implemented | VERIFIED | G3 run summaries show collection, export, storage, and query artifacts. |
| Dedicated signal observed locally | VERIFIED | G2 raw capture and processed holdout result. |
| Dedicated signal ingested in VM artifacts | VERIFIED | G3 run summary notes include the metric and storage verification. |
| Fresh-holdout quality gate passed | VERIFIED | g2_validation_live.json with recall 1.0 and FPR 0.0. |
| All G3 runs included | VERIFIED | 25 run summaries with inclusion status INCLUDED. |
| All G3 storage checks verified | VERIFIED | 25 run summaries with storage verification VERIFIED. |
| All G3 recalls equal to 1.0 | VERIFIED | event_recall field in each G3 run summary. |
| Sample-count decline with interval | DESCRIPTIVE | Mean observed samples from the five fixed baselines. |
| Detection-delay increase with interval | DESCRIPTIVE | Quality-validated delay means and confidence intervals. |
| Query latency differences small | DESCRIPTIVE | p50 and p95 confidence intervals overlap substantially. |
| Storage deltas noisy | DESCRIPTIVE | Wide confidence intervals for storage delta per baseline. |
| CCTO replay selects L3 | REPLAY ONLY | Budget and quality gates applied to measured baselines. |
| Live adaptive CCTO benefit | NOT VALIDATED | The controller was not wired as a live adaptive loop. |
| CPU-only quality inference | NOT VALIDATED | CPU utilization was not accepted as a quality oracle. |
| Monetary cost savings | EXCLUDED | No pricing or billing API evidence was collected. |
| AWS comparator | EXCLUDED | No CloudWatch, cost comparator, or AWS API claim is made. |
| Public reproducibility | PENDING | Artifacts are local and require sanitization before release. |

*Table 8. Evidence-to-claim ledger.*

| Artifact | Path | Purpose |
|---|---|---|
| G2 processed result | ccto-research/results/processed/g2_validation_live.json | Holdout pass result. |
| G2 checksum manifest | ccto-research/results/processed/g2_live_validation_manifest.json | Raw artifact checksums. |
| G2 raw artifacts | ccto-research/results/raw/EXP-BZERO-G2-LIVE-VALIDATION/ | Dev and holdout captures. |
| G3 experiment plan | ccto-research/datasets/bzero_g3_scheduled_180_plan.json | 25-run randomized plan. |
| G3 raw artifacts | ccto-research/results/raw/EXP-BZERO-G3-180/ | Run summaries and raw exports. |
| Reference set | ccto-research/results/processed/q1_q2_reference_set.json | 75 Q1/Q2 journal references. |
| Framework paper manifest | ccto-research/results/processed/bzero_cloud_style_paper_manifest.json | Prior style-reference manuscript checksums. |
| CCTO paper manifest | ccto-research/results/processed/ccto_journal_paper_manifest.json | This manuscript and figure checksums. |
| Protocol | ccto-research/documentation/quality_validation_protocol.md | Signal validation protocol. |
| Preregistration | ccto-research/documentation/preregistration_bzero_v1.md | Study plan and window design. |
| CCTO design notes | ccto-research/documentation/phase3_ccto.md | Controller policy definitions. |
| Integration design | ccto-research/documentation/integration_design.md | Control-plane boundary. |

*Table 9. Principal artifacts used by the manuscript.*

| Budget samples/h | Feasible count | Feasible baselines | Selected | Status |
|---|---|---|---|---|
| 720 | 4 | L1, L2, L3, L4 | L2 (5 s) | REPLAY ONLY |
| 360 | 2 | L3, L4 | L3 (10 s) | REPLAY ONLY |
| 240 | 1 | L4 | L4 (15 s) | REPLAY ONLY |
| 120 | 0 | none | NO ADMISSIBLE BASELINE | REPLAY ONLY |
| 60 | 0 | none | NO ADMISSIBLE BASELINE | REPLAY ONLY |

*Table 10. Budget sensitivity of the CCTO decision replay.*

| Threat | Concern | Mitigation or boundary |
|---|---|---|
| Internal validity | Configuration order and warmup effects | Sequential non-overlapping runs with warmup and cooldown. |
| Construct validity | Signal may not represent realistic application load | Signal is synthetic but travels through the real collection path. |
| Metric validity | CPU utilization is ambiguous | CPU-only inference excluded; dedicated event signal used. |
| Statistical validity | Five repeats per baseline | Descriptive confidence intervals only; no strong causal claims. |
| External validity | One host, target, stack, and event pattern | Findings are bounded to the tested environment. |
| Measurement validity | Storage path and interval verification | Storage status VERIFIED for all included runs. |
| Control validity | Live adaptation not exercised | CCTO replay is offline and explicitly labeled REPLAY ONLY. |
| Publication validity | Local artifacts contain environment paths and secrets risk | Public release requires sanitization and checksum review. |

*Table 11. Validity threats and mitigations or boundaries.*

| Protocol item | Value | Role |
|---|---|---|
| Positive window | 15-75 s | Used in G2 and G3 scheduled workload design. |
| Negative window | 90-150 s | Used to measure false positives. |
| Run duration | 180 s | Warmup 120 s, measured 180 s, cooldown 60 s in G3. |
| Signal threshold | >= 0.5 | Binary event signal detection rule. |
| Minimum duration | 1 s | Required signal persistence for a detected event. |
| Match window | 30 s | Allowed matching between detection and scheduled event. |
| Recall criterion | >= 0.8 | Quality gate acceptance condition. |
| FPR criterion | 0.0 | Quality gate acceptance condition. |
| Storage criterion | VERIFIED | Required for inclusion in quantitative summaries. |
| Concurrency criterion | non-overlapping | Required for inclusion in quantitative summaries. |

*Table 12. Protocol alignment for signal validation and fixed-interval evaluation.*

## Declarations

**Authors:** Sarin S. Deore; Dr. Dipak Raskar.  
**Author contributions:** [to be completed by authors].  
**Funding:** [to be completed by authors].  
**Data availability:** all cited artifacts are local under `ccto-research/results/`; a public repository and DOI must be added after sanitization.  
**Code availability:** framework, controller, runner, validation, and paper-generation scripts are local under `ccto-research/`.  
**Competing interests:** [to be declared by authors].  
**Ethics approval and consent to participate:** Not applicable.

## References

1. Giuseppe Aceto, Alessio Botta, Walter de Donato and Antonio Pescapè (2013) Cloud monitoring: A survey. Computer Networks [Q1]. https://doi.org/10.1016/j.comnet.2013.04.001
2. Jesús Montes, Alberto Sánchez, Bunjamin Memishi, María S. Pérez and Gabriel Antoniu (2013) GMonE: A complete approach to cloud monitoring. Future Generation Computer Systems [Q1]. https://doi.org/10.1016/j.future.2013.02.011
3. Jonathan Stuart Ward and Adam Barker (2014) Observing the clouds: a survey and taxonomy of cloud monitoring. Journal of Cloud Computing Advances Systems and Applications [Q1]. https://doi.org/10.1186/s13677-014-0024-2
4. Kaniz Fatema, Vincent Chimaobi Emeakaroha, Philip D. Healy, John P. Morrison and Theo Lynn (2014) A survey of Cloud monitoring tools: Taxonomy, capabilities and objectives. Journal of Parallel and Distributed Computing [Q1]. https://doi.org/10.1016/j.jpdc.2014.06.007
5. Hassan Jamil Syed, Abdullah Gani, Raja Wasim Ahmad, Muhammad Khurram Khan and Abdelmuttlib Ibrahim Abdalla Ahmed (2017) Cloud monitoring: A review, taxonomy, and open research issues. Journal of Network and Computer Applications [Q1]. https://doi.org/10.1016/j.jnca.2017.08.021
6. Hassan Jamil Syed, Abdullah Gani, Fariza Hanum Nasaruddin, Anjum Naveed, Abdelmuttlib Ibrahim Abdalla Ahmed and Muhammad Khurram Khan (2018) CloudProcMon: A Non-Intrusive Cloud Monitoring Framework. IEEE Access [Q1]. https://doi.org/10.1109/access.2018.2864573
7. Absa Stephen, Shajulin Benedict and R. P. Anto Kumar (2018) Monitoring IaaS using various cloud monitors. Cluster Computing [Q2]. https://doi.org/10.1007/s10586-017-1657-y
8. Khalid Twarish Alhamazani, Rajiv Kumar Ranjan, Karan Mitra, Fethi Rabhi, Prem Prakash Jayaraman, Samee U. Khan et al. (2014) An overview of the commercial cloud monitoring tools: research dimensions, design issues, and state-of-the-art. Computing [Q2]. https://doi.org/10.1007/s00607-014-0398-5
9. Rui Wang, Shi Ying, Meiyan Li and Shun Jia (2020) HSACMA: a hierarchical scalable adaptive cloud monitoring architecture. Software Quality Journal [Q2]. https://doi.org/10.1007/s11219-020-09524-z
10. Joanna Kosińska, Bartosz Baliś, Marek Konieczny, Maciej Malawski and Sławomir Zieliński (2023) Toward the Observability of Cloud-Native Applications: The Overview of the State-of-the-Art. IEEE Access [Q1]. https://doi.org/10.1109/access.2023.3281860
11. Demetris Trihinas, George Pallis and Marios D. Dikaiakos (2015) Monitoring Elastically Adaptive Multi-Cloud Services. IEEE Transactions on Cloud Computing [Q1]. https://doi.org/10.1109/tcc.2015.2511760
12. Tao Wang, Jiwei Xu, Wenbo Zhang, Zeyu Gu and Hua Zhong (2017) Self-adaptive cloud monitoring with online anomaly detection. Future Generation Computer Systems [Q1]. https://doi.org/10.1016/j.future.2017.09.067
13. José M. Alcaraz Calero and J. Aguado (2014) MonPaaS: An Adaptive Monitoring Platformas a Service for Cloud Computing Infrastructures and Services. IEEE Transactions on Services Computing [Q1]. https://doi.org/10.1109/tsc.2014.2302810
14. Mauro Andreolini, Michele Colajanni, Marcello Pietri and Stefania Tosi (2014) Adaptive, scalable and reliable monitoring of big data on clouds. Journal of Parallel and Distributed Computing [Q1]. https://doi.org/10.1016/j.jpdc.2014.08.007
15. Vingi Patrick Nzanzu, Emmanuel Adetiba, Joke A. Badejo, Mbasa Joaquim Molo, Matthew Boladele Akanle, Daniella Mughole Kalimumbalo et al. (2022) FEDARGOS-V1: A Monitoring Architecture for Federated Cloud Computing Infrastructures. IEEE Access [Q1]. https://doi.org/10.1109/access.2022.3231622
16. José M. Alcaraz Calero and J. Aguado (2015) Comparative analysis of architectures for monitoring cloud computing infrastructures. Future Generation Computer Systems [Q1]. https://doi.org/10.1016/j.future.2014.12.008
17. J. Aguado, José M. Alcaraz Calero and Wladimiro Díaz-Villanueva (2016) IaaSMon: Monitoring Architecture for Public Cloud Computing Data Centers. Journal of Grid Computing [Q2]. https://doi.org/10.1007/s10723-015-9357-4
18. Mehmet S. Aktaş (2018) Hybrid cloud computing monitoring software architecture. Concurrency and Computation Practice and Experience [Q2]. https://doi.org/10.1002/cpe.4694
19. Fernando De la Prieta, Javier Bajo, Sara Rodríguez and Juan M. Corchado (2016) MAS-based self-adaptive architecture for controlling and monitoring Cloud platforms. Journal of Ambient Intelligence and Humanized Computing [Q2]. https://doi.org/10.1007/s12652-016-0434-8
20. Rodrigo Neves Calheiros, Kotagiri Ramamohanarao, Rajkumar Buyya, Christopher A. Leckie and Steve Versteeg (2017) On the effectiveness of isolation‐based anomaly detection in cloud data centers. Concurrency and Computation Practice and Experience [Q2]. https://doi.org/10.1002/cpe.4169
21. Bikash Agrawal, Tomasz Wiktorski and Chunming Rong (2017) Adaptive real‐time anomaly detection in cloud infrastructures. Concurrency and Computation Practice and Experience [Q2]. https://doi.org/10.1002/cpe.4193
22. Usman Wajid, Cinzia Cappiello, Pierluigi Plebani, Barbara Pernici, Nikolay Mehandjiev, Monica Vitali et al. (2015) On Achieving Energy Efficiency and Reducing CO2Footprint in Cloud Computing. IEEE Transactions on Cloud Computing [Q1]. https://doi.org/10.1109/tcc.2015.2453988
23. Hui Wang and Huaglory Tianfield (2018) Energy-Aware Dynamic Virtual Machine Consolidation for Cloud Datacenters. IEEE Access [Q1]. https://doi.org/10.1109/access.2018.2813541
24. Fredy Juárez-Pérez, Jorge Ejarque and Rosa M. Badia (2016) Dynamic energy-aware scheduling for parallel task-based application in cloud computing. Future Generation Computer Systems [Q1]. https://doi.org/10.1016/j.future.2016.06.029
25. Xiang Li, Xiaohong Jiang, Peter Garraghan and Zhaohui Wu (2017) Holistic energy and failure aware workload scheduling in Cloud datacenters. Future Generation Computer Systems [Q1]. https://doi.org/10.1016/j.future.2017.07.044
26. Nguyen Huu Thanh, Nguyễn Trung Kiên, Ngo Van Hoa, Trương Thu Hương, Florian Wamser and Tobias Hoßfeld (2021) Energy-Aware Service Function Chain Embedding in Edge–Cloud Environments for IoT Applications. IEEE Internet of Things Journal [Q1]. https://doi.org/10.1109/jiot.2021.3064986
27. Hadeer S. Hossam, Hala Abdel-Galil and Mohamed Belal (2024) An energy-aware module placement strategy in fog-based healthcare monitoring systems. Cluster Computing [Q2]. https://doi.org/10.1007/s10586-024-04308-7
28. Andreas Kouloumpris, Georgios L. Stavrinides, Maria K. Michael and Theocharis Theocharides (2026) A reliability- and latency-driven task allocation framework for workflow applications in the edge-hub-cloud continuum. Future Generation Computer Systems [Q1]. https://doi.org/10.1016/j.future.2026.108414
29. Hiroki Hanada and Keisuke Ishibashi (2025) Service-Level Objective-Aware Load-Adaptive Timeout: Balancing Failure Rate and Latency in Microservices Communication. IEEE Access [Q1]. https://doi.org/10.1109/access.2025.3596118
30. Muhammad Abdullah, Waheed Iqbal, Josep Ll. Berral, Jordà Polo and David Carrera (2020) Burst-Aware Predictive Autoscaling for Containerized Microservices. IEEE Transactions on Services Computing [Q1]. https://doi.org/10.1109/tsc.2020.2995937
31. Breno Costa, João Bachiega, Leonardo Rebouças de Carvalho, Michel Junio Ferreira Rosa and Aletéia Araújo (2022) Monitoring fog computing: A review, taxonomy and open challenges. Computer Networks [Q1]. https://doi.org/10.1016/j.comnet.2022.109189
32. Sudheer Kumar Battula, Saurabh Garg, James Montgomery and Byeong Ho Kang (2019) An Efficient Resource Monitoring Service for Fog Computing Environments. IEEE Transactions on Services Computing [Q1]. https://doi.org/10.1109/tsc.2019.2962682
33. Moirangthem Biken Singh, Navneet Taunk, Naveen Kumar Mall and Ajay Pratap (2022) Criticality and Utility-Aware Fog Computing System for Remote Health Monitoring. IEEE Transactions on Services Computing [Q1]. https://doi.org/10.1109/tsc.2022.3206770
34. Congfeng Jiang, Yeliang Qiu, Honghao Gao, Tiantian Fan, Kangkang Li and Jian Wan (2019) An Edge Computing Platform for Intelligent Operational Monitoring in Internet Data Centers. IEEE Access [Q1]. https://doi.org/10.1109/access.2019.2939614
35. Atonu Ghosh, Anandarup Mukherjee and Sudip Misra (2021) SEGA: Secured Edge Gateway Microservices Architecture for IIoT-Based Machine Monitoring. IEEE Transactions on Industrial Informatics [Q1]. https://doi.org/10.1109/tii.2021.3102158
36. Salman Taherizadeh, Andrew Jones, Ian Taylor, Zhiming Zhao and Vlado Stankovski (2017) Monitoring self-adaptive applications within edge computing frameworks: A state-of-the-art review. Journal of Systems and Software [Q1]. https://doi.org/10.1016/j.jss.2017.10.033
37. Auday Al-Dulaimy, Matthijs F. Jansen, Bjarne Johansson, Animesh Trivedi, Alexandru Iosup, Mohammad Ashjaei et al. (2024) The computing continuum: From IoT to the cloud. Internet of Things [Q1]. https://doi.org/10.1016/j.iot.2024.101272
38. Daniel Balouek‐Thomert, Eduard Gibert Renart, Ali Reza Zamani, Anthony Simonet and Manish Parashar (2019) Towards a computing continuum: Enabling edge-to-cloud integration for data-driven workflows. The International Journal of High Performance Computing Applications [Q2]. https://doi.org/10.1177/1094342019877383
39. Elías Del-Pozo-Puñal, Félix García-Carballeira, Diego Camarmas-Alonso and Alejandro Calderón (2025) Hierarchical and distributed data storage for computing continuum. Future Generation Computer Systems [Q1]. https://doi.org/10.1016/j.future.2025.107931
40. Boris Sedlak, Víctor Casamayor Pujol, Praveen Kumar Donta and Schahram Dustdar (2024) Equilibrium in the Computing Continuum through Active Inference. Future Generation Computer Systems [Q1]. https://doi.org/10.1016/j.future.2024.05.056
41. Luiz F. Bittencourt, Roberto Rodrigues Filho, Josef Spillner, Filip De Turck, José Santos, Nelson L. S. da Fonseca et al. (2025) The computing continuum: Past, present, and future. Computer Science Review [Q1]. https://doi.org/10.1016/j.cosrev.2025.100782
42. Víctor Casamayor Pujol, Praveen Kumar Donta, Andrea Morichetta, Ilir Murturi and Schahram Dustdar (2023) Edge Intelligence—Research Opportunities for Distributed Computing Continuum Systems. IEEE Internet Computing [Q1]. https://doi.org/10.1109/mic.2023.3284693
43. Nikos Filinis, Ioannis Tzanettis, Dimitrios Spatharakis, Eleni Fotopoulou, Ioannis Dimolitsas, Anastasios Zafeiropoulos et al. (2024) Intent-driven orchestration of serverless applications in the computing continuum. Future Generation Computer Systems [Q1]. https://doi.org/10.1016/j.future.2023.12.032
44. Boris Sedlak, Víctor Casamayor Pujol, I. Magrans, Praveen Kumar Donta, Adel N. Toosi and Schahram Dustdar (2026) Service Orchestration in the Computing Continuum: Structural Challenges and Vision. IEEE Internet Computing [Q1]. https://doi.org/10.1109/mic.2026.3662064
45. Cédric Prigent, Alexandru Costan, Gabriel Antoniu and Loïc Cudennec (2024) Enabling federated learning across the computing continuum: Systems, challenges and future directions. Future Generation Computer Systems [Q1]. https://doi.org/10.1016/j.future.2024.06.043
46. Lander Bonilla, Josu Díaz-de-Arcaya, Juan López-de-Armentia and Aitor Almeida (2026) A framework for the predictive monitoring and data quality assurance in the cloud continuum. Journal of Cloud Computing Advances Systems and Applications [Q1]. https://doi.org/10.1186/s13677-026-00881-x
47. Nwamaka U. Okafor, Ruchita Ingle, Ugochukwu Okwudili Matthew, Matthew Saunders and Declan T. Delaney (2024) Assessing and Improving IoT Sensor Data Quality in Environmental Monitoring Networks: A Focus on Peatlands. IEEE Internet of Things Journal [Q1]. https://doi.org/10.1109/jiot.2024.3454241
48. Pau Ferrer-Cid, José M. Barceló-Ordinas and Jorge García-Vidal (2025) A review of graph-powered data quality applications for IoT monitoring sensor networks. Journal of Network and Computer Applications [Q1]. https://doi.org/10.1016/j.jnca.2025.104116
49. Julio H. Buelvas, Danny Múnera and Natalia Gaviria (2023) DQ-MAN: A tool for multi-dimensional data quality analysis in IoT-based air quality monitoring systems. Internet of Things [Q1]. https://doi.org/10.1016/j.iot.2023.100769
50. Sabrina Sicari, Alessandra Rizzardi, Daniele Miorandi, Cinzia Cappiello and Alberto Coen‐Porisini (2016) A secure and quality-aware prototypical architecture for the Internet of Things. Information Systems [Q1]. https://doi.org/10.1016/j.is.2016.02.003
51. Majid Ashouri, Paul Davidsson and Romina Spalazzese (2020) Quality attributes in edge computing for the Internet of Things: A systematic mapping study. Internet of Things [Q1]. https://doi.org/10.1016/j.iot.2020.100346
52. Yunsenxiao Lin, Yu Zhou, Zhengzheng Liu, Ke Liu, Yangyang Wang, Ming Xu et al. (2020) NetView: Towards on-demand network-wide telemetry in the data center. Computer Networks [Q1]. https://doi.org/10.1016/j.comnet.2020.107386
53. David Soldani, Petrit Nahi, Hamideh Bour, Saber Jafarizadeh, Mohammed F. Soliman, Leonardo Di Giovanna et al. (2023) eBPF: A New Approach to Cloud-Native Observability, Networking and Security for Current (5G) and Future Mobile Networks (6G and Beyond). IEEE Access [Q1]. https://doi.org/10.1109/access.2023.3281480
54. Zahra Zamanzadeh Darban, Geoffrey I. Webb, Shirui Pan, Charų C. Aggarwal and Mahsa Salehi (2024) Deep Learning for Time Series Anomaly Detection: A Survey. ACM Computing Surveys [Q1]. https://doi.org/10.1145/3691338
55. Kukjin Choi, Jihun Yi, Changhwa Park and Sungroh Yoon (2021) Deep Learning for Anomaly Detection in Time-Series Data: Review, Analysis, and Guidelines. IEEE Access [Q1]. https://doi.org/10.1109/access.2021.3107975
56. Won Sakong, Jongyeop Kwon, Kyungha Min, Suyeon Wang and Wooju Kim (2024) Anomaly Transformer Ensemble Model for Cloud Data Anomaly Detection. IEEE Transactions on Cloud Computing [Q1]. https://doi.org/10.1109/tcc.2024.3466174
57. Pratyush Kr. Deka, Yash Verma, Adil Bin Bhutto, Erik Elmroth and Monowar H. Bhuyan (2022) Semi-Supervised Range-Based Anomaly Detection for Cloud Systems. IEEE Transactions on Network and Service Management [Q1]. https://doi.org/10.1109/tnsm.2022.3225753
58. Katerina Mitropoulou, Panagiotis C. Kokkinos, Polyzois Soumplis and Emmanouel Varvarigos (2023) Anomaly Detection in Cloud Computing using Knowledge Graph Embedding and Machine Learning Mechanisms. Journal of Grid Computing [Q2]. https://doi.org/10.1007/s10723-023-09727-1
59. Abdel-Rahman Al-Ghuwairi, Yousef O. Sharrab, Dimah Al-Fraihat, Majed AlElaimat, Ayoub Alsarhan and Abdulmohsen Algarni (2023) Intrusion detection in cloud computing based on time series anomalies utilizing machine learning. Journal of Cloud Computing Advances Systems and Applications [Q1]. https://doi.org/10.1186/s13677-023-00491-x
60. Shenglin Zhang, Jiacheng Zhang, Guohua Liu, Shiqi Chen, Chenyu Zhao, Minghua Ma et al. (2025) Bridging Edge and Cloud: A Knowledge-Enhanced Framework for Efficient Time Series Anomaly Detection. IEEE Transactions on Services Computing [Q1]. https://doi.org/10.1109/tsc.2025.3610402
61. Mateusz Smendowski, Roberto Corizzo, Nathalie Japkowicz and Piotr Nawrocki (2026) Bridging Continual Learning and Green Cloud Computing: Foundations for Sustainable Time Series Anomaly Detection. Journal of Grid Computing [Q2]. https://doi.org/10.1007/s10723-026-09846-5
62. Ningning Han, Siyang Lu, Zaichao Lin, Boyang Li, Nan Wang and Xin Luo (2026) TraceHG: An Unsupervised Dual-View Framework for Microservice Anomaly Detection. IEEE Transactions on Services Computing [Q1]. https://doi.org/10.1109/tsc.2026.3667576
63. Xu Liu, Yuewen Liu, Miaomiao Wei and Peng Xu (2024) LMGD: Log-Metric Combined Microservice Anomaly Detection Through Graph-Based Deep Learning. IEEE Access [Q1]. https://doi.org/10.1109/access.2024.3481676
64. Wei Tang, Congfeng Jiang, Guangming Wang and J J Liu (2026) Microservices Anomaly Detection Based on Adaptive Wavelet Convolutional Networks and Transformer. IEEE Transactions on Services Computing [Q1]. https://doi.org/10.1109/tsc.2026.3701934
65. Yanshang Yin, Tiantian Zhu, Tieming Chen and Mingqi Lv (2025) MADGuard: A High-Performance Microservice Anomaly Detection System With Multidimensional Data Fusion and Temporal Causal Analysis. IEEE Transactions on Network and Service Management [Q1]. https://doi.org/10.1109/tnsm.2025.3634590
66. Mahsa Panahandeh, Abdelwahab Hamou‐Lhadj, Mohammad Hamdaqa and James Miller (2023) ServiceAnomaly: An anomaly detection approach in microservices using distributed traces and profiling metrics. Journal of Systems and Software [Q1]. https://doi.org/10.1016/j.jss.2023.111917
67. Mingxu Jin, Aoran Lv, Yuanpeng Zhu, Zijiang Wen, Yu-Bin Zhong, Zexin Zhao et al. (2020) An Anomaly Detection Algorithm for Microservice Architecture Based on Robust Principal Component Analysis. IEEE Access [Q1]. https://doi.org/10.1109/access.2020.3044610
68. Luís Barata, Sérgio Sequeira, Eurico Lopes, Pedro R. M. Inácio and Mário M. Freire (2026) Anomaly detection and root-cause identification in microservices: a survey. Cluster Computing [Q2]. https://doi.org/10.1007/s10586-026-06095-9
69. Mohammad Khanahmadi, Alireza Shameli‐Sendi, Masoume Jabbarifar, Quentin Fournier and Michel Dagenais (2023) Detection of microservice‐based software anomalies based on OpenTracing in cloud. Software Practice and Experience [Q1]. https://doi.org/10.1002/spe.3208
70. Jian Chen, Fagui Liu, Jun Jiang, Guoxiang Zhong, Dishi Xu, Zhuanglun Tan et al. (2022) TraceGra: A trace-based anomaly detection for microservice using graph deep learning. Computer Communications [Q2]. https://doi.org/10.1016/j.comcom.2023.03.028
71. Marcello Cinque, Raffaele Della Corte and Antonio Pecchia (2022) Micro2vec: Anomaly detection in microservices systems by mining numeric representations of computer logs. Journal of Network and Computer Applications [Q1]. https://doi.org/10.1016/j.jnca.2022.103515
72. Marcello Cinque, Raffaele Della Corte and Antonio Pecchia (2019) Microservices Monitoring with Event Logs and Black Box Execution Tracing. IEEE Transactions on Services Computing [Q1]. https://doi.org/10.1109/tsc.2019.2940009
73. Álvaro Brandón, Marc Solé, Alberto Huélamo, David Solans, María S. Pérez and Víctor Muntés-Mulero (2019) Graph-based root cause analysis for service-oriented and microservice architectures. Journal of Systems and Software [Q1]. https://doi.org/10.1016/j.jss.2019.110432
74. Yongqi Han, Qingfeng Du, Ying Huang, Pengsheng Li, Xiaonan Shi, Jiaqi Wu et al. (2024) Holistic Root Cause Analysis for Failures in Cloud-Native Systems Through Observability Data. IEEE Transactions on Services Computing [Q1]. https://doi.org/10.1109/tsc.2024.3478759
75. Nan Fu, Guang Cheng, Yue Teng, Guangye Dai, Shui Yu and Zihan Chen (2025) Intelligent Root Cause Localization in MicroService Systems: A Survey and New Perspectives. ACM Computing Surveys [Q1]. https://doi.org/10.1145/3736755
