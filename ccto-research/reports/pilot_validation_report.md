# Pilot Validation Report

Status: `EXCLUDED FROM PAPER EVIDENCE`. This report verifies that the framework runs against the unchanged live monitoring stack. It is not a baseline experiment, CCTO result, cost result, or CloudWatch result.

## Run identity

| Field | Value |
|---|---|
| Experiment ID | `EXP-PILOT-20261128` |
| Run ID | `RUN-PILOT-002` |
| Baseline label | `PILOT-CURRENT-15S` |
| Target | `node_exporter:9100` |
| Workload | `cpu_spike` on the local audit host |
| Config | `configurations/pilot_current_15s.json` |
| Config SHA-256 | `cfeb40fdb1e6ffc176012cf8afdf4b27e9488c70e68ae61148967aad716b2d63` |
| Start UTC | `2026-11-28T07:38:47.285Z` |
| End UTC | `2026-11-28T07:39:17.752Z` |
| Inclusion status | `EXCLUDED` |
| Exclusion reason | `pilot validation run; not baseline evidence` |

`RUN-PILOT-001` failed with a same-file event-copy error. The bug was fixed before `RUN-PILOT-002`; the failed attempt remains in the raw result tree for auditability.

## Measured framework outcome

These values are measured pilot observations only.

| Metric | Value |
|---|---:|
| Configured interval | `15` s |
| Effective interval from raw export | `15.0` s |
| Expected samples | `3` |
| Observed `up` samples | `2` |
| Missing samples | `1` |
| Duplicate samples | `0` |
| Query latency p50 | `1.5425` ms |
| Query latency p95 | `6.02115` ms |
| Query latency p99 | `11.91223` ms |
| Monitoring CPU mean | `93.897` percent |
| Monitoring RSS peak | `627904512` bytes |
| Monitoring network RX delta | `1022363` bytes |
| Monitoring network TX delta | `516987` bytes |
| Event recall | `1.0` |
| Event detection delay | `11.653` s |
| Storage delta | `NOT VERIFIED` |

The CPU and network overhead figures are process/host measurements from the pilot host. They are not normalized per monitored target and must not be used as headline cost results.

## Verification outcome

- VM health: `VERIFIED`
- Grafana health: `VERIFIED`
- Matched monitoring processes: `VERIFIED`
- Raw export for all four selectors: HTTP `200`
- Derived `cpu_utilization`: generated from `node_cpu_seconds_total`
- Master report: `NO RESULTS`, because the pilot row is not verified evidence

## CCTO replay outcome

Replay over `RUN-PILOT-002/raw_samples.csv` produced a deterministic policy trace labeled `REPLAY`, not an experimental measurement.

| Field | Value |
|---|---|
| Policy | `configurations/ccto_default.json` |
| Policy checksum | `7513432bfd291adee6aafb5550832a3009709fe790013e9674ea130ead205d05` |
| Input SHA-256 | `161f7209246fa79bffc733ecb5a87f84d884995ce37437d5b2155c2340f29c2b` |
| Input rows | `264` |
| Windows | `1` |
| Decisions | `1` |
| Chosen interval | `15.0` s |
| Reason codes | `QUALITY_PROXY_CONSTRAINT_ACTIVE`, `NO_CHANGE` |
| Quality proxy validated | `false` |

The replay staged a collector proposal but did not apply it. Output: `reports/ccto_replay/pilot_001/`.

## Figures

Generated from `RUN-PILOT-002/raw_samples.csv` only:

- `reports/figures/pilot_001/cpu_utilization.svg`
- `reports/figures/pilot_001/up.svg`
- `reports/figures/pilot_001/interval_histogram.svg`
- `reports/figures/pilot_001/index.md`

The interval histogram uses raw export timestamps, not `query_range` step values.

## What remains required before paper results

1. Obtain explicit approval to stage/apply collector configs.
2. Run at least five valid repeats per baseline, workload, and target combination from the randomized plan.
3. Supply a verified VM data path for storage measurements.
4. Supply AWS credentials, region, and pricing assumptions before any CloudWatch comparison.
5. Validate or replace the CCTO quality proxy before using it as evidence.
