# CloudWatch Comparison Plan

**NO COMPARISON RESULTS UNTIL MEASURED.** Phase 0 had no AWS credentials. On 2026-11-28, a read-only CloudWatch observation was completed under `EXP-CW-20261128` / `RUN-CW-BASIC-5M-002` using the local `research` AWS SSO profile. It measured query latency and returned datapoint cadence only. It did not include a controlled workload, paired event ground truth, custom metric publication, or pricing access. Every CloudWatch comparison claim remains `NOT VERIFIED` until those preconditions are met.

## Preconditions

| Item | Required value | Status |
|---|---|---|
| AWS credentials | Valid credentials for the target account | VERIFIED via `research` SSO profile; no secret values persisted |
| AWS region | Explicit region for every metric and price query | VERIFIED as `us-east-1` for the observation |
| AWS account identity | Verified via `sts get-caller-identity` | VERIFIED with redacted identity artifact; full account and ARN not persisted |
| EC2 instance identifiers | Explicit instance IDs for `AWS/EC2` metrics | VERIFIED as `i-0d9cf244e2cee2f95` for `REMOTE_TARGET_HOST` |
| IAM permissions | CloudWatch read, custom metric write, and pricing access as needed | PARTIALLY VERIFIED: CloudWatch read and EC2 describe succeeded; `pricing:GetProducts` denied; custom metric write not attempted |
| Pricing source | Named tariff or price list with retrieval timestamp | NOT VERIFIED; `pricing:GetProducts` returned `AccessDeniedException` |
| Metric namespace and dimensions | Recorded per metric query | VERIFIED as `AWS/EC2` / `CPUUtilization` / `InstanceId` |
| Query period and resolution | Recorded per metric and per comparison | VERIFIED for read-only observation; comparison resolution NOT VERIFIED |

No CloudWatch comparison result may be reported from Phase 0 evidence. The read-only observation under `EXP-CW-20261128` / `RUN-CW-BASIC-5M-002` may be reported only as an observation, with its exclusion reason and CLI-wall-clock measurement method stated.

## CloudWatch cadence options

| Option | Period or resolution | Applicability | Status |
|---|---:|---|---|
| Basic monitoring | 5m | Standard EC2 metrics | VERIFIED observation: 24 datapoints, 300s median return interval |
| Detailed monitoring | 1m | EC2 metrics when detailed monitoring is enabled | NOT APPLICABLE: instance reports `Monitoring: disabled` |
| `CPUUtilization10Sec` | 10s | Only where the metric and dimensions are available | NOT AVAILABLE for the target instance; `list-metrics` returned 0 |
| Custom high-resolution metrics | Sub-minute, including 1s where supported | Custom namespace metrics published by the workload harness | NOT VERIFIED; custom publication not attempted |
| Native 15s period | Not available | There is no native CloudWatch 15s period to match the existing VM baseline | CONFIRMED BY PLANNING CONSTRAINT; no native 15s comparison claimed |

A 15s comparison must be defined explicitly as interpolation, aggregation, custom publication at another supported resolution, or an approximate comparison. It must not be described as a native CloudWatch 15s collection cadence.

## Measurement plan

1. Verify credentials and region before any collection.
2. Record the exact metric name, namespace, dimensions, instance ID, period, resolution, start UTC, and end UTC for every request.
3. Capture raw CloudWatch `GetMetricData` or `GetMetricStatistics` responses to evidence files under `ccto-research/results/`.
4. For custom high-resolution runs, record the publish interval, published timestamp, storage resolution, and any failed publishes.
5. Record API request count, response bytes, throttling, errors, and retry count.
6. Record cost inputs separately from measured performance inputs.
7. Generate comparison rows only from files with matching experiment IDs and run IDs.

## Comparison assumptions

| Assumption | Placeholder | Status |
|---|---|---|
| Region | `us-east-1` | VERIFIED for observation |
| Account ID | Redacted; SHA-256 recorded in `run_summary.json` | VERIFIED with redaction |
| Instance ID | `i-0d9cf244e2cee2f95` | VERIFIED |
| Metric period | `300` s requested and returned | VERIFIED for observation |
| Storage resolution | Not published by standard `AWS/EC2` metric response | NOT VERIFIED |
| Price source | `pricing:GetProducts` denied | NOT VERIFIED |
| Price retrieval UTC | `2026-11-28T07:48:02Z` observation window end; no price retrieved | NOT VERIFIED |
| Metric price | `{{METRIC_PRICE_USD}}` | NOT VERIFIED |
| API price | `{{API_PRICE_USD}}` | NOT VERIFIED |
| Storage price | `{{STORAGE_PRICE_USD}}` | NOT VERIFIED |
| Currency and rounding rule | `{{PRICING_RULE}}` | NOT VERIFIED |

## Required comparison fields

- Baseline ID and CloudWatch option being compared.
- Explicit period, resolution, region, namespace, dimensions, and instance ID.
- Effective sample count and timestamp spacing from raw returned data.
- Query latency p50, p95, and p99 from measured query calls.
- Ingestion or publication delay where custom high-resolution metrics are used.
- Missing samples, duplicate samples, and interpolation method.
- Monitoring overhead attributed to the publisher or query harness.
- Storage bytes or billed metric-month estimate with formula shown.
- Cost estimate with price source and timestamp shown.
- Event recall and event detection delay against the same event ground truth used for Phase 2.
- Verification status and reason for exclusion if the run is invalid.

## Integrity rules

- Do not align CloudWatch and VictoriaMetrics by visual similarity in Grafana.
- Do not treat `GetMetricData` period values as proof of collection cadence.
- Do not mix basic, detailed, and high-resolution periods in one headline result.
- Do not compare regions or prices without stating both.
- Do not publish cost claims without a recorded pricing source.
- Do not replace a missing CloudWatch value with an estimate and label it measured.
- Until runs are executed, all CloudWatch claims remain `NOT VERIFIED`.
