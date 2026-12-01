# Phase 2 Results Template

**NO RESULTS UNTIL MEASURED.** Replace every `{{PLACEHOLDER}}` only with values generated from `ccto-research/results/` files. If a value is unavailable, write `NOT VERIFIED`.

## Run identification

| Field | Value |
|---|---|
| Experiment ID | `{{EXPERIMENT_ID}}` |
| Run IDs | `{{RUN_IDS}}` |
| Analysis UTC | `{{ANALYSIS_UTC}}` |
| Targets | `{{TARGETS}}` |
| Baselines | `{{BASELINE_IDS}}` |
| Workload types | `{{WORKLOAD_TYPES}}` |
| Repeat count | `{{REPEAT_COUNT}}` |
| Random seed | `{{RANDOM_SEED}}` |
| Config paths and checksums | `{{CONFIG_PATHS_AND_SHA256}}` |

## Verification status

| Item | Status | Evidence |
|---|---|---|
| Collector image tag `0.135.0` | `{{VERIFICATION_STATUS}}` | `{{EVIDENCE}}` |
| Collector runtime version | `{{VERIFICATION_STATUS}}` | `{{EVIDENCE}}` |
| VictoriaMetrics version | `{{VERIFICATION_STATUS}}` | `{{EVIDENCE}}` |
| VM raw export cadence | `{{VERIFICATION_STATUS}}` | `{{EVIDENCE}}` |
| Grafana version | `{{VERIFICATION_STATUS}}` | `{{EVIDENCE}}` |
| Node Exporter version | `{{VERIFICATION_STATUS}}` | `{{EVIDENCE}}` |
| Event ground truth | `{{VERIFICATION_STATUS}}` | `{{EVIDENCE}}` |

## Collection and completeness

| Baseline | Target | Workload | Configured interval | Effective interval | Expected samples | Observed samples | Missing samples | Duplicate samples |
|---|---|---|---:|---:|---:|---:|---:|---:|
| `{{BASELINE_ID}}` | `{{TARGET}}` | `{{WORKLOAD_TYPE}}` | `{{CONFIGURED_INTERVAL_S}}` | `{{EFFECTIVE_INTERVAL_S}}` | `{{EXPECTED_SAMPLES}}` | `{{OBSERVED_SAMPLES}}` | `{{MISSING_SAMPLES}}` | `{{DUPLICATE_SAMPLES}}` |

## Query latency

| Baseline | Target | Query ID | p50 ms | p95 ms | p99 ms | Response status | Verification status |
|---|---|---|---:|---:|---:|---|---|
| `{{BASELINE_ID}}` | `{{TARGET}}` | `{{QUERY_ID}}` | `{{P50_MS}}` | `{{P95_MS}}` | `{{P99_MS}}` | `{{RESPONSE_STATUS}}` | `{{VERIFICATION_STATUS}}` |

## Monitoring overhead

| Baseline | Target | Mean CPU percent | Peak RSS bytes | Network RX bytes | Network TX bytes | Storage bytes delta |
|---|---|---:|---:|---:|---:|---:|
| `{{BASELINE_ID}}` | `{{TARGET}}` | `{{MONITORING_CPU_MEAN_PERCENT}}` | `{{MONITORING_RSS_PEAK_BYTES}}` | `{{MONITORING_NET_RX_BYTES}}` | `{{MONITORING_NET_TX_BYTES}}` | `{{STORAGE_BYTES_DELTA}}` |

## Quality against ground truth

| Baseline | Target | Workload | MAE | RMSE | Event recall | Event detection delay s |
|---|---|---|---:|---:|---:|---:|
| `{{BASELINE_ID}}` | `{{TARGET}}` | `{{WORKLOAD_TYPE}}` | `{{MAE}}` | `{{RMSE}}` | `{{EVENT_RECALL}}` | `{{EVENT_DETECTION_DELAY_S}}` |

## Excluded runs

| Run ID | Exclusion reason | Evidence file |
|---|---|---|
| `{{RUN_ID}}` | `{{EXCLUSION_REASON}}` | `{{EVIDENCE_FILE}}` |

## Findings

`{{FINDINGS_FROM_MEASURED_DATA_ONLY}}`

## Limitations

- `{{LIMITATION}}`
- B6 remains `NOT VERIFIED` unless VM-native aggregation support and flags were verified before the run.
- CloudWatch comparisons are separate from this report and require explicit period, resolution, region, and pricing assumptions.

## Evidence files

- `{{RAW_SAMPLE_FILES}}`
- `{{OVERHEAD_FILES}}`
- `{{QUERY_LATENCY_FILES}}`
- `{{EVENT_FILES}}`
- `{{RUN_SUMMARY_FILES}}`
- `{{MASTER_RESULTS_FILE}}`
