# CCTO Literature Gap Analysis

## Scope and date

Literature check performed on 2026-11-28. Verification used DOI resolution, Crossref records, ACM, IEEE, USENIX, institutional repositories, and author/project pages where available. Claims below are limited to verified titles, venues, abstracts, metadata, and project pages. `UNVERIFIED` means the supplied identifier or item could not be confirmed on this date; no replacement DOI or title was guessed.

The target paper is a Q1-journal submission on Cost-Constrained and Quality-Aware Telemetry Optimization (CCTO), with the working title: "Cost-Constrained and Quality-Aware Telemetry Optimization for Cloud Infrastructure Monitoring: An Open-Source Implementation Using Node Exporter, OpenTelemetry Collector, VictoriaMetrics and Grafana with AWS CloudWatch Benchmarking".

The existing measured baseline is a two-target Node Exporter to OpenTelemetry Collector prometheus receiver to VictoriaMetrics to Grafana pipeline, with remote EC2 target `REMOTE_TARGET_HOST:9100` and local target `node_exporter:9100`. Raw VictoriaMetrics export verified a 15-second scrape cadence for both targets. No CCTO result, CloudWatch result, cost result, or quality result is assumed.

## Gap table

| Work | Verification | Venue/year | Optimization target | Method | Gap vs CCTO |
|---|---|---|---|---|---|
| Fodor and Sonkoly, "Adaptive Monitoring for Cloud-Native Microservices", DOI `10.1109/noms57970.2025.11073663` | Verified DOI and abstract/institutional record | IEEE/IFIP NOMS 2025 | Scrape-frequency adaptation and monitoring resource cost in dynamic cloud-native microservices and edge-cloud settings | AdaMC adaptively adjusts scrape frequency; evaluated with real-world cloud scaling patterns and compared with Prometheus | Closest conceptual prior art on adaptive scrape frequency. CCTO must not claim first adaptive sampling. Differentiator must be an explicit cost-constrained and quality-aware controller with hysteresis/dwell/rollback, decision audit logs, EC2 event ground truth, storage/query/overhead measurement, and reproducible code/configs. |
| Marouf et al., "Towards a Generic and Configurable Approach to Dynamic Monitoring Pace Scheduling", DOI `10.1109/cloudcom67567.2025.11331575` | Verified DOI, abstract, venue record, and project repository | IEEE CloudCom 2025 | Dynamic scrape pacing for compute and energy metrics; reduction of bandwidth, storage, and resource footprint | Configurable Prometheus/Node Exporter pace scheduler shortens intervals during high activity and lengthens them during stable phases; reported reductions in bandwidth and storage in the abstract | Very close prior art on dynamic monitoring intervals. CCTO must position itself as budget- and quality-constrained control with stability mechanisms, auditable decisions, event-based quality validation, end-to-end cost measurements, and a documented proprietary comparator, not as dynamic pacing alone. |
| Cornacchia et al., "Observability Is Eating Your Cores: Fine-Grained Analysis of Microservice Metrics with IPU-Hosted Sketches" (µView), URL `https://www.usenix.org/conference/nsdi26/presentation/cornacchia` | Verified USENIX NSDI 2026 presentation page and abstract | USENIX NSDI 2026 | Observability bloat, fine-grained metric analysis, event coverage, and application overhead | IPU-hosted observability data plane using streaming sketches to analyze microservice metrics at fine time resolution and signal SLO violations | Different layer and mechanism: specialized IPU data plane and sketching rather than software scrape-interval control. CCTO can align on cost/quality tension but must not claim sketching, SLO prediction, or hardware data-plane novelty. |
| Xie et al., "TracePicker: Optimization-Based Trace Sampling for Microservice-Based Systems", DOI `10.1145/3729351` | Verified DOI and ACM abstract/full-text metadata | FSE 2025 / Proceedings of the ACM on Software Engineering | Trace sampling quality versus storage and analysis burden | Online tail-based sampling with anomaly detection, quota allocation, and group sampling formulated as optimization problems | Different telemetry signal and control point. CCTO targets metric scrape intervals in infrastructure monitoring, not trace selection. TracePicker is relevant for quality-aware sampling language and multi-objective framing, but not for scrape cadence, Node Exporter, VictoriaMetrics storage, Grafana querying, or CloudWatch comparison. |
| Yaseen et al., "Towards a Cost vs. Quality Sweet Spot for Monitoring Networks", DOI `10.1145/3484266.3487390` | Verified DOI and ACM/MSR full text | ACM HotNets 2021 | Collection, storage, and analysis cost versus monitoring signal quality in datacenter networks | Treats monitored signals as sampled time series, uses Nyquist/FFT analysis, discusses aliasing detection and dynamic sampling | Foundational cost-quality framing. CCTO must not claim first cost-quality monitoring or first dynamic sampling. Its contribution must be a deployed, reproducible, quality-constrained interval controller with hysteresis/dwell/rollback, auditability, EC2 event ground truth, and end-to-end measurements. |
| Grambow et al., "Using Microbenchmark Suites to Detect Application Performance Changes", DOI `10.1109/TCC.2022.3217947` | Verified DOI and author-copy metadata | IEEE Transactions on Cloud Computing 2022 | Performance-change detection in time-series database systems, including VictoriaMetrics | Compares microbenchmark and application-benchmark suites across software commits | Verified adjacent VictoriaMetrics study, not a dedicated VictoriaMetrics/VictoriaLogs paper and not telemetry interval control. Useful motivation for pinned versions and reproducible backend benchmarking; not prior art for CCTO control logic. |
| Dedicated VictoriaMetrics or VictoriaLogs paper | UNVERIFIED: no peer-reviewed paper located on 2026-11-28 | UNVERIFIED | UNVERIFIED | UNVERIFIED | Use official documentation only for implementation facts. Do not treat vendor benchmarks as peer-reviewed prior art or as evidence of CCTO novelty. |
| OpenTelemetry paper with supplied DOI `10.1109/CLOUDCOM-OPT.2022.00013` | UNVERIFIED: DOI did not resolve through doi.org or Crossref on 2026-11-28; title and bibliographic record not confirmed | UNVERIFIED | UNVERIFIED | UNVERIFIED | Do not cite as verified prior art. Verify from an authoritative source before submission or omit. CCTO does not depend on this citation for novelty. |
| Grafana paper with supplied DOI `10.1109/SRDS56900.2022.00013` | UNVERIFIED: DOI did not resolve through doi.org or Crossref on 2026-11-28; title and bibliographic record not confirmed | UNVERIFIED | UNVERIFIED | UNVERIFIED | Do not cite as verified prior art. Verify from an authoritative source before submission or omit. CCTO does not depend on this citation for novelty. |

## What is not novel

- Integrating Node Exporter, OpenTelemetry Collector with the prometheus receiver, VictoriaMetrics remote write, and Grafana dashboards.
- Operating a 15-second scrape interval or other fixed scrape intervals.
- Dynamically shortening or lengthening scrape intervals based on observed metric dynamics.
- The general cost-quality trade-off in monitoring, including sampling theory or Nyquist-based rate selection.
- Trace sampling, sketch-based observability, backend compression, query caching, or dashboard visualization when presented as separate mechanisms.
- Releasing code and configuration files by itself.
- Treating AWS CloudWatch as a managed proprietary monitoring comparator.
- Reporting storage, query, or overhead reductions without a defensible quality model and controlled workload.

## Defensible novelty claims

- A CCTO controller that selects metric scrape intervals under an explicit cost constraint while enforcing quality constraints derived from observable signal behavior and operator-defined priorities.
- Stability controls combining hysteresis, dwell time, and rollback after detected quality degradation or budget violation.
- Decision audit records that bind each interval change to inputs, predicted cost and quality effects, reason codes, configuration version, and rollback outcome.
- Event-grounded quality evaluation using controlled EC2 events with known ground-truth timestamps, rather than trend preservation alone.
- End-to-end measurement of ingestion cadence, network bytes, collector/exporter CPU and memory, VictoriaMetrics disk growth, query latency, and alert/detection behavior under fixed and CCTO policies.
- A reproducible open-source artifact set containing pinned component versions, collector and backend configurations, dashboards, event-generation scripts, analysis pipelines, and sanitized data.
- A carefully bounded CloudWatch comparison that reports resolution and pricing caveats instead of assuming a native 15-second equivalent.

## Threats to novelty

- AdaMC and the CloudCom 2025 pace scheduler already address adaptive or dynamic scrape frequency; CCTO must show measurable advances beyond interval adaptation.
- HotNets 2021 already frames monitoring as a cost-quality sampling problem; CCTO must not claim priority for the trade-off itself.
- µView and TracePicker already optimize observability cost and quality through different mechanisms; CCTO must define its contribution narrowly as metric interval control with auditable closed-loop behavior.
- Framework assembly can be dismissed as integration work unless the control policy, quality model, and evidence are rigorous.
- CloudWatch comparison is vulnerable to non-equivalent metric semantics, resolution differences, opaque billing, and missing credentials; it must be reported as a bounded comparator, not a like-for-like microbenchmark.
- Results from one EC2 endpoint and one local target may not generalize; the remote target must be described as a provided research endpoint, not a stable public production artifact.
- Public exposure of Node Exporter on the EC2 host is a security concern and must be handled in the ethics and reproducibility sections.

## Required evidence to close the gap

- Re-run the literature search immediately before submission and resolve or remove every UNVERIFIED citation.
- Provide a formal cost model and quality model, including how intervals are constrained, how hysteresis and dwell are configured, and when rollback is triggered.
- Publish the controller state machine, decision schema, configuration staging procedure, and rollback behavior.
- Verify effective scrape cadence with raw VictoriaMetrics export rather than interpolated `query_range` results.
- Use controlled workloads with EC2 event ground truth and report detection latency, missed events, false alarms, and quality degradation under each policy.
- Measure collection, transport, storage, query, and monitoring-system overhead under repeated fixed-interval and CCTO runs.
- Pre-register success thresholds and report uncertainty, run counts, seeds, and workload parameters.
- Document CloudWatch metric type, resolution, retention, billing basis, and the absence of a native 15-second period; normalize comparisons only where defensible.
- Release sanitized configs, code, dashboards, event labels, analysis scripts, version pins, checksums, and a machine-readable artifact manifest.
- State all limitations explicitly and report no result that has not been measured.
