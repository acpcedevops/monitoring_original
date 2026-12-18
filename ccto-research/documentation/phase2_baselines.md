# Phase 2 Baseline Configurations

**NO RESULTS UNTIL MEASURED.** This document defines staged Phase 2 baselines only. It does not report performance, cost, quality, storage, or overhead outcomes.

## Scope and integrity

- The original monitoring stack is not modified by these files.
- All collector configs under `collector_configs/` are staged proposals only.
- Every config pins the Collector image tag to `0.135.0` through internal telemetry resource attributes. Do not substitute `latest`.
- Both targets remain present and separately identified: `node_exporter:9100` and `REMOTE_TARGET_HOST:9100`.
- The remote-write endpoint remains `http://victoriametrics:8428/api/v1/write`.
- Effective collection interval must be verified from VictoriaMetrics raw export timestamps via `/api/v1/export`; `query_range` with `step=1s` is not valid evidence.
- Any applied config must be recorded in the run manifest before a run starts.

## Verified starting point

| Item | Verified value | Evidence |
|---|---|---|
| Existing scrape interval | 15s | Raw VM timestamp deltas |
| Existing targets | `node_exporter:9100`, `REMOTE_TARGET_HOST:9100` | Audited `otel-config.yaml` |
| Existing pipeline | prometheus receiver, batch processor, prometheusremotewrite exporter | Audited `otel-config.yaml` |
| Collector configured image | `otel/opentelemetry-collector-contrib:0.135.0` | Audited `docker-compose.yml` |
| VictoriaMetrics version | `v1.126.0` | `/metrics` |
| Grafana version | `12.2.0` | `/api/health` |
| Node Exporter version | `1.9.1` | `/metrics` on both targets |
| Runtime collector version | NOT VERIFIED | Docker API denied |
| VM retention | NOT VERIFIED | `/api/v1/status/flags` returned HTTP 400 |

## Baseline matrix

| Baseline | Staged config | Scrape interval | Pipeline shape | Purpose | Status |
|---|---|---:|---|---|---|
| B1 | `collector_configs/b1_node_exporter_5s.yaml` | 5s | prometheus receiver directly to prometheusremotewrite, no batch processor | Direct Node Exporter scrape path at 5s | STAGED, NOT VERIFIED |
| B2 | `collector_configs/b2_otel_vm_5s.yaml` | 5s | prometheus receiver, batch processor, prometheusremotewrite exporter | OTel Collector plus VM storage at 5s | STAGED, NOT VERIFIED |
| B3 | `collector_configs/b3_otel_vm_10s.yaml` | 10s | prometheus receiver, batch processor, prometheusremotewrite exporter | OTel Collector plus VM storage at 10s | STAGED, NOT VERIFIED |
| B4 | `collector_configs/b4_otel_vm_15s.yaml` | 15s | prometheus receiver, batch processor, prometheusremotewrite exporter | OTel Collector plus VM storage at 15s, matching current interval | STAGED, NOT VERIFIED |
| B5 | `collector_configs/b5_otel_vm_30s.yaml` | 30s | prometheus receiver, batch processor, prometheusremotewrite exporter | OTel Collector plus VM storage at 30s | STAGED, NOT VERIFIED |
| B6 | `collector_configs/b6_vm_native_aggregation.yaml` | 15s | Same pipeline as B4 | Placeholder control for verified VM-native aggregation or storage optimization | STAGED, NOT VERIFIED |

## B1 clarification

B1 means a direct scrape of the Node Exporter endpoints at 5s. In the staged file, the OpenTelemetry Collector `prometheus` receiver performs the scrape and `prometheusremotewrite` sends the result to VictoriaMetrics for storage and query.

B1 is therefore not a no-OTel and no-VM measurement when run with this stack. It removes the batch processor but still uses OTel for collection and VM for storage. A true no-OTel and no-VM baseline would require a separate direct-scrape harness, separate storage, and its own verification. That variant is not defined by the staged configs and is `NOT VERIFIED`.

## B6 caveats

- VictoriaMetrics `v1.126.0` is verified, but support and configuration for a specific native aggregation or storage optimization are `NOT VERIFIED`.
- The staged B6 config intentionally uses the same pipeline as B4. It contains no invented VictoriaMetrics flags, recording rules, downsampling rules, or retention settings.
- B6 may be treated as an aggregation baseline only after the exact VictoriaMetrics capability, flags, endpoint behavior, and effect on raw samples are verified and recorded.
- If no VM-native capability is verified, B6 must be reported as `NOT VERIFIED` and excluded from comparative claims.

## Comparison rules

- Compare only runs with the same target, workload type, workload parameters, query set, run duration, and repeat count.
- Report local `node_exporter:9100` and remote `REMOTE_TARGET_HOST:9100` separately unless a pooled result is explicitly labeled.
- Record sample count, missing samples, effective interval, query latency percentiles, monitoring overhead, storage bytes, and quality metrics from measured files only.
- Do not infer cost from retention because VM retention is `NOT VERIFIED`.
- Do not compare CloudWatch periods to these baselines unless period, resolution, region, and pricing assumptions are stated explicitly.
