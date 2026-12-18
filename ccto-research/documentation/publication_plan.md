# CCTO Publication Plan

## Target venues

Current quartiles and scope should be rechecked at submission time. The journal strategy should prioritize a defensible systems contribution over breadth of tool description.

| Target journal | Rationale | Risk and mitigation |
|---|---|---|
| Future Generation Computer Systems | Strong fit for cloud infrastructure monitoring, cost-aware systems, edge-cloud operations, reproducible architectures, and applied evaluation with both open-source and managed-cloud components | High expectation for a general method rather than a stack report. Lead with the CCTO control policy, quality model, hysteresis/dwell/rollback, and measured cost-quality results; keep the stack implementation as the evaluation vehicle. |
| IEEE Transactions on Cloud Computing | Strong fit for cloud resource management, monitoring cost, performance modeling, and rigorous systems evaluation | Highest novelty and rigor bar among the listed targets. Requires a formal model, controlled experiments, statistical treatment, clear differentiation from AdaMC, CloudCom 2025 pace scheduling, HotNets cost-quality sampling, and trace/observability sampling work. |
| IEEE Transactions on Network and Service Management | Fits management-plane control, telemetry optimization, service monitoring, event detection, and operational cost-quality trade-offs | Requires a management-system framing: controller, policies, auditability, rollback, and operational validation. A tool-chain narrative alone is weak; include event ground truth and service-level quality metrics. |
| Journal of Cloud Computing | Open cloud-systems venue with fit for applied cloud monitoring, open-source implementations, reproducibility, and deployment experience | Risk of being treated as a descriptive case study. Mitigate by stating hypotheses, baselines, measured trade-offs, and reusable artifacts; avoid tutorial-style tool descriptions. |
| Cluster Computing | Fits infrastructure monitoring, cloud/cluster performance, storage/query benchmarking, and resource-overhead evaluation | Reviewers may expect broader cluster scale or deeper systems evaluation. Strengthen with multiple workloads, repeated runs, confidence intervals, and explicit discussion of single-target versus multi-target scalability. |

Recommended ordering: IEEE TCC or IEEE TNSM if the controller and empirical evidence are strong; FGCS if the reproducible full-stack contribution is strongest; Journal of Cloud Computing or Cluster Computing if the work remains applied and deployment-centric.

## Working title

Cost-Constrained and Quality-Aware Telemetry Optimization for Cloud Infrastructure Monitoring: An Open-Source Implementation Using Node Exporter, OpenTelemetry Collector, VictoriaMetrics and Grafana with AWS CloudWatch Benchmarking

Use a shorter title only if journal style or reviewer feedback requires it. Any shortened title must retain cost-constrained, quality-aware, telemetry interval control, and reproducibility.

## Authorship placeholder guidance

- Author 1 placeholder: `[Algorithm and control-policy design lead]`.
- Author 2 placeholder: `[Implementation, configuration, and reproducibility lead]`.
- Author 3 placeholder: `[Experiment design, EC2 event ground truth, and measurement lead]`.
- Author 4 placeholder: `[Storage, query, CloudWatch comparator, and statistical analysis lead]`.
- Corresponding author: `[Corresponding author, affiliation, email, ORCID]`.
- Assign authorship by measurable contribution to design, implementation, experiments, data curation, analysis, and writing.
- Do not include names, affiliations, funding numbers, ORCIDs, or acknowledgements until verified.
- Include conflict-of-interest, funding, and data-availability statements in the final manuscript.
- Avoid gift authorship and do not list contributors who have not approved the final manuscript.

## Abstract structure

Use unnumbered structured prose or a single paragraph according to target-journal style. Do not insert numeric results until they are measured.

1. Context: cloud infrastructure monitoring creates collection, storage, query, and compute costs, while coarse intervals can degrade quality.
2. Problem: fixed scrape intervals do not adapt to changing metric dynamics or explicit cost budgets.
3. Gap: prior work adapts scrape frequency and studies cost-quality trade-offs, but a reproducible, auditable, cost-constrained and quality-aware telemetry interval controller with event-grounded validation remains needed.
4. Method: describe CCTO, including budget constraints, quality constraints, hysteresis, dwell time, rollback, and decision audit logs.
5. Implementation: Node Exporter, OpenTelemetry Collector prometheus receiver, VictoriaMetrics remote write, Grafana, with two configured targets and a verified 15-second baseline.
6. Evaluation design: controlled fixed-interval and CCTO runs, EC2 event ground truth, storage/query/overhead measurements, and a bounded CloudWatch comparator.
7. Findings: insert `[measured cost result]`, `[measured quality result]`, `[measured overhead result]`, and `[statistical summary]` only after analysis.
8. Impact: state what the artifact enables for reproducible monitoring optimization and what remains limited.

## Section outline

1. Introduction
   - Motivation and cost-quality tension.
   - Concrete monitoring scenario and target architectures.
   - Contributions framed as controller, auditability, event-grounded evaluation, measurements, and reproducible artifacts.
2. Background and system context
   - Node Exporter, OpenTelemetry Collector prometheus receiver, remote write, VictoriaMetrics, Grafana.
   - Remote EC2 target and local target, with separate labels.
   - Verified 15-second baseline from raw VictoriaMetrics export.
   - CloudWatch metric resolution background: basic 5-minute, detailed 1-minute, `CPUUtilization10Sec` where available, custom high-resolution sub-minute metrics, and no native 15-second period.
3. Related work
   - Adaptive scrape frequency.
   - Cost-quality monitoring and sampling theory.
   - Trace sampling and sketch-based observability.
   - Time-series storage and query optimization.
   - Explicit distinction from framework integration.
4. CCTO design
   - Threat model and control boundary.
   - Cost model and quality model.
   - Interval decision policy.
   - Hysteresis, dwell time, and rollback.
   - Decision audit log schema.
5. Implementation
   - Controller-to-collector configuration path.
   - Staging, validation, reload, and rollback mechanics.
   - Version pinning and sanitized configuration management.
   - Dashboard and query provisioning.
6. Evaluation methodology
   - Hypotheses and success thresholds fixed before analysis.
   - Fixed-interval baselines and CCTO policies.
   - Workload generation and EC2 event ground truth.
   - Metrics, run counts, seeds, and statistical tests.
   - CloudWatch comparator protocol and resolution caveats.
7. Results
   - Cadence verification.
   - Cost, quality, overhead, storage, and query results.
   - Controller dynamics and rollback cases.
   - CloudWatch comparison.
8. Discussion
   - Cost-quality envelope and operational interpretation.
   - When CCTO helps and when fixed intervals remain preferable.
   - Relation to prior adaptive monitoring systems.
9. Threats to validity
   - Internal, external, construct, and conclusion threats.
10. Ethics, data availability, and reproducibility
   - Authorization, sanitization, artifact availability, and limitations.
11. Conclusion

## Required experiments

| Experiment | Purpose | Required evidence |
|---|---|---|
| Baseline verification | Establish the real fixed-interval starting point | Raw VictoriaMetrics exports proving timestamp spacing for both targets; no reliance on interpolated query steps |
| Fixed-interval sweep | Characterize cost-quality behavior without CCTO | Verified 15-second baseline plus pre-registered slower and faster intervals, each under controlled workloads |
| CCTO controlled runs | Evaluate interval control under cost and quality constraints | Repeated trials, fixed seeds, identical workloads, decision logs, and raw cadence verification |
| EC2 event study | Validate quality with ground truth | Injected or naturally recorded EC2 events with timestamps, event type, duration, detection latency, missed events, and false alarms |
| Stability study | Validate hysteresis, dwell, and rollback | Oscillating and step-change workloads; recorded state transitions; rollback events and their causes |
| Storage measurement | Quantify backend cost | VictoriaMetrics disk growth, retention settings, compaction behavior, and bytes per series or per interval where measurable |
| Query measurement | Quantify query-side cost | Predefined queries with latency percentiles, result correctness checks, cache-state documentation, and query concurrency |
| Monitoring overhead | Quantify collector and exporter cost | CPU, memory, network bytes, scrape duration, remote-write volume, and dropped-sample counters for each component |
| CloudWatch comparator | Compare with a proprietary managed service without false equivalence | Metric type, resolution, billing basis, API limits, access constraints, and normalized comparison only where resolution and semantics permit |
| Robustness and repeatability | Test reliability of conclusions | Multiple runs, confidence intervals or equivalent uncertainty reporting, and artifact-based reproduction by an independent environment |

## Required tables

1. Related-work comparison aligned with `literature_gap.md`.
2. Verified component versions, configuration values, and artifact identifiers.
3. Cost model parameters, quality metrics, and pre-registered decision thresholds.
4. Fixed-interval and CCTO experiment matrix with run IDs and seeds.
5. EC2 event ground-truth table.
6. Raw cadence verification summary.
7. Storage, query, network, CPU, and memory results with uncertainty.
8. Decision audit log summary by reason code and rollback outcome.
9. CloudWatch metric resolution, pricing basis, limitations, and comparison eligibility.
10. Threats-to-validity summary and mitigation status.

## Required figures

1. End-to-end architecture and CCTO control boundary.
2. Controller state machine showing hysteresis, dwell, and rollback.
3. Raw sample-timestamp timeline for fixed and CCTO policies.
4. Cost-quality frontier under fixed intervals and CCTO.
5. EC2 event timeline with ground truth and detection latency.
6. Storage growth over time by policy.
7. Query latency distribution by policy and query type.
8. Collector, exporter, and backend overhead over time.
9. Audit-log decision sequence around representative transitions and rollbacks.
10. CloudWatch resolution caveat diagram or timeline.

## Ethics, data availability, and reproducibility checklist

- Confirm authorization for all EC2 workload changes, metric collection, and event injection.
- Avoid disruption of shared infrastructure and document rate limits or safety stops.
- Replace or justify the public EC2 endpoint in the artifact; do not expose credentials or unstable production endpoints.
- Remove `.env`, AWS credentials, account identifiers, billing identifiers, API keys, tokens, and private dashboard URLs.
- Aggregate or redact CloudWatch cost data if it reveals account-specific information.
- Pin container images, binary versions, collector configuration, dashboards, and analysis dependencies; record checksums where possible.
- Publish sanitized code, configs, dashboards, event labels, raw exports or documented samples, analysis scripts, and README instructions.
- Deposit the artifact in a persistent repository with a DOI or equivalent identifier.
- Include a machine-readable manifest mapping each result to run IDs and artifacts.
- State licenses for code, data, and figures.
- Document unverified items from the baseline audit, including runtime collector version, retention, Grafana live datasource/dashboard state, CloudWatch pricing, custom publication, and comparison eligibility. Verified AWS region and redacted identity artifacts are recorded separately.
- State that public Node Exporter exposure is a security issue and not a recommended deployment pattern.
- Do not publish fabricated, estimated, or vendor-claim results as measured findings.

## Go/no-go criteria

### Go

- Updated related-work search confirms that no verified prior work already combines cost-constrained interval control, quality constraints, hysteresis/dwell/rollback, decision audit logs, EC2 event ground truth, end-to-end cost/query/overhead measurement, and reproducible artifacts.
- All cited identifiers are verified, and every UNVERIFIED item is either resolved or removed.
- The 15-second baseline is reproducible from raw VictoriaMetrics export.
- EC2 event ground truth is complete enough to compute detection quality.
- Fixed and CCTO policies are compared under controlled, repeated workloads with pre-registered thresholds.
- Cost reductions and quality behavior are measurable and statistically defensible.
- Audit logs are complete enough to reconstruct every interval transition.
- CloudWatch comparison is documented with resolution and pricing caveats and no false 15-second equivalence.
- Artifacts are sanitized, pinned, licensed, and externally reproducible.
- The chosen journal's scope and current quartile status are rechecked before submission.

### No-go

- The contribution collapses to framework integration or dashboard demonstration.
- Adaptive scrape frequency itself is the only claimed novelty.
- Event ground truth, storage measurements, query measurements, or overhead measurements cannot be produced.
- CloudWatch evidence remains speculative because of missing access or unresolved resolution/cost semantics.
- Results cannot be reproduced from the released artifacts.
- Security or authorization constraints prevent responsible use of the EC2 endpoint.
- Unverified citations remain in the manuscript.
- Measured benefits are absent, unstable, or require quality degradation that violates the pre-registered constraints.
