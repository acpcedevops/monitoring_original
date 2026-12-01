# CloudWatch Comparison Template

**NO RESULTS UNTIL MEASURED.** AWS credentials were unavailable during Phase 0. Every CloudWatch item remains `NOT VERIFIED` until a run with valid credentials produces evidence files. Replace every `{{PLACEHOLDER}}` only with measured or verified values.

## Verification status

| Item | Value | Status | Evidence |
|---|---|---|---|
| AWS account ID | `{{AWS_ACCOUNT_ID}}` | `{{VERIFICATION_STATUS}}` | `{{EVIDENCE}}` |
| AWS region | `{{AWS_REGION}}` | `{{VERIFICATION_STATUS}}` | `{{EVIDENCE}}` |
| EC2 instance ID | `{{EC2_INSTANCE_ID}}` | `{{VERIFICATION_STATUS}}` | `{{EVIDENCE}}` |
| IAM permissions | `{{IAM_PERMISSIONS}}` | `{{VERIFICATION_STATUS}}` | `{{EVIDENCE}}` |
| Pricing source | `{{PRICE_SOURCE}}` | `{{VERIFICATION_STATUS}}` | `{{EVIDENCE}}` |
| Price retrieval UTC | `{{PRICE_RETRIEVED_UTC}}` | `{{VERIFICATION_STATUS}}` | `{{EVIDENCE}}` |

## Assumption register

| Assumption ID | Description | Value | Status |
|---|---|---|---|
| `{{PRICING_ASSUMPTION_ID}}` | Metric price | `{{METRIC_PRICE_USD}}` | `{{VERIFICATION_STATUS}}` |
| `{{PRICING_ASSUMPTION_ID}}` | API request price | `{{API_PRICE_USD}}` | `{{VERIFICATION_STATUS}}` |
| `{{PRICING_ASSUMPTION_ID}}` | Storage price | `{{STORAGE_PRICE_USD}}` | `{{VERIFICATION_STATUS}}` |
| `{{PRICING_ASSUMPTION_ID}}` | Rounding rule | `{{PRICING_RULE}}` | `{{VERIFICATION_STATUS}}` |
| `{{COMPARISON_ASSUMPTION_ID}}` | Alignment rule | `{{ALIGNMENT_RULE}}` | `{{VERIFICATION_STATUS}}` |
| `{{COMPARISON_ASSUMPTION_ID}}` | Interpolation rule | `{{INTERPOLATION_RULE}}` | `{{VERIFICATION_STATUS}}` |

## Cadence options

| Option | Metric or namespace | Period s | Storage resolution s | Status |
|---|---|---:|---:|---|
| Basic monitoring | `AWS/EC2` | 300 | `{{STORAGE_RESOLUTION_SECONDS}}` | `NOT VERIFIED` |
| Detailed monitoring | `AWS/EC2` | 60 | `{{STORAGE_RESOLUTION_SECONDS}}` | `NOT VERIFIED` |
| `CPUUtilization10Sec` | `{{METRIC_NAMESPACE}}` | 10 | `{{STORAGE_RESOLUTION_SECONDS}}` | `NOT VERIFIED` |
| Custom high-resolution | `{{CUSTOM_NAMESPACE}}` | `{{CUSTOM_PERIOD_SECONDS}}` | `{{CUSTOM_RESOLUTION_SECONDS}}` | `NOT VERIFIED` |
| Native 15s period | Not available | `NOT APPLICABLE` | `NOT APPLICABLE` | `NOT VERIFIED` |

There is no native CloudWatch 15s period. Any 15s comparison must state the alignment, interpolation, or custom publication method explicitly.

## Comparison results

| Experiment ID | Run IDs | Baseline ID | CloudWatch option | Target | Period s | Resolution s | Region | Effective sample count | Missing samples | Query p50 ms | Query p95 ms | Query p99 ms | Storage bytes | Cost USD per hour | Verification status |
|---|---|---|---|---|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|---|
| `{{EXPERIMENT_ID}}` | `{{RUN_IDS}}` | `{{BASELINE_ID}}` | `{{CLOUDWATCH_OPTION}}` | `{{TARGET}}` | `{{PERIOD_SECONDS}}` | `{{STORAGE_RESOLUTION_SECONDS}}` | `{{AWS_REGION}}` | `{{EFFECTIVE_SAMPLE_COUNT}}` | `{{MISSING_SAMPLES}}` | `{{P50_MS}}` | `{{P95_MS}}` | `{{P99_MS}}` | `{{STORAGE_BYTES}}` | `{{COST_USD_PER_HOUR}}` | `NOT VERIFIED` |

## Quality comparison

| Baseline ID | CloudWatch option | Workload type | MAE | RMSE | Event recall | Event detection delay s | Verification status |
|---|---|---|---:|---:|---:|---:|---|
| `{{BASELINE_ID}}` | `{{CLOUDWATCH_OPTION}}` | `{{WORKLOAD_TYPE}}` | `{{MAE}}` | `{{RMSE}}` | `{{EVENT_RECALL}}` | `{{EVENT_DETECTION_DELAY_S}}` | `NOT VERIFIED` |

## Excluded comparisons

| Run ID | Comparison | Exclusion reason | Evidence file |
|---|---|---|---|
| `{{RUN_ID}}` | `{{COMPARISON_ID}}` | `{{EXCLUSION_REASON}}` | `{{EVIDENCE_FILE}}` |

## Findings

`{{FINDINGS_FROM_MEASURED_DATA_ONLY}}`

## Limitations

- No CloudWatch result is established until credentials, region, metric access, and pricing assumptions are verified.
- Periods and resolutions are not interchangeable across basic, detailed, high-resolution, and VictoriaMetrics baselines.
- `query_range` step values and CloudWatch period values are not proof of collection cadence.

## Evidence files

- `{{CLOUDWATCH_RESPONSE_FILES}}`
- `{{CUSTOM_PUBLISH_FILES}}`
- `{{PRICING_EVIDENCE_FILES}}`
- `{{EVENT_FILES}}`
- `{{RUN_SUMMARY_FILES}}`
- `{{MASTER_RESULTS_FILE}}`
