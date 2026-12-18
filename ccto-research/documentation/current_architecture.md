# Current Architecture

## Measured deployment

The deployed monitoring path is:

```text
Node Exporter targets
  -> OpenTelemetry Collector contrib prometheus receiver
  -> batch processor
  -> prometheusremotewrite exporter
  -> VictoriaMetrics
  -> Grafana queries and dashboard panels
```

Two Node Exporter targets are configured in `/home/sarin/Music/monitoring-setup/otel-config.yaml`:

1. `node_exporter:9100`, the local Compose container exposing host metrics from the audit host.
2. `REMOTE_TARGET_HOST:9100`, the remote EC2 host exposing Node Exporter metrics.

The collector is running as `/otelcol-contrib --config /etc/otel/config.yaml`. The Compose file declares image `otel/opentelemetry-collector-contrib:0.135.0`, but the runtime version was not verified because the Docker API denied access.

VictoriaMetrics is running as `/victoria-metrics-prod`. Version `v1.126.0` was verified from its `/metrics` endpoint. Retention was not verified.

Grafana is running as `grafana server --config=/etc/grafana/grafana.ini`. Version `12.2.0` was verified from `/api/health`. Datasource and dashboard APIs returned HTTP 401 with `admin:admin`; their live configuration was not verified.

## Data flow

```text
scrape_interval: 15s
targets:
  - node_exporter:9100
  - REMOTE_TARGET_HOST:9100
job: node_exporter
remote_write: http://victoriametrics:8428/api/v1/write
```

Raw VictoriaMetrics export confirmed 15-second timestamp spacing for both `up{instance="REMOTE_TARGET_HOST:9100"}` and `up{instance="node_exporter:9100"}`.

## Runtime topology

```text
Audit host / local Compose stack
├── victoriametrics
│   ├── 0.0.0.0:8428
│   └── named volume: vm_data -> /victoria-metrics-data
├── otel-collector
│   ├── config: ./otel-config.yaml -> /etc/otel/config.yaml:ro
│   └── no published port declared in Compose
├── grafana
│   ├── 0.0.0.0:3000
│   ├── env_file: .env
│   ├── config: ./grafana.ini -> /etc/grafana/grafana.ini
│   └── named volume: grafana_data -> /var/lib/grafana
└── node_exporter
    ├── pid: host
    ├── root filesystem mounted read-only at /host
    └── exposed only to Compose network via expose: 9100

Remote EC2 target
└── REMOTE_TARGET_HOST:9100
    └── publicly reachable Node Exporter 1.9.1
```

## Verified labels

| Metric | Labels |
|---|---|
| `node_exporter_build_info` | `job="node_exporter"`, `instance="REMOTE_TARGET_HOST:9100"` |
| `node_exporter_build_info` | `job="node_exporter"`, `instance="node_exporter:9100"` |
| `up` | `job="node_exporter"`, `instance="REMOTE_TARGET_HOST:9100"`, value `"1"` |
| `up` | `job="node_exporter"`, `instance="node_exporter:9100"`, value `"1"` |
| `node_cpu_seconds_total` | Data returned for `instance="REMOTE_TARGET_HOST:9100"` |

## Architectural consequences for CCTO

1. The control point is the collector scrape configuration, because the collector determines ingestion cadence for both targets.
2. The remote EC2 target is the primary infrastructure-monitoring subject; the local Compose `node_exporter:9100` target is a second subject and must be labeled separately in all results.
3. VictoriaMetrics raw export must be used to verify effective sampling cadence; Prometheus-compatible `query_range` with `step=1s` is not sufficient.
4. Any CCTO implementation should emit decisions as audit records and write proposed configs to a staging path before being applied to the running stack.
5. Until Grafana API authentication and VM retention are verified, those components must be documented as `NOT VERIFIED` in the paper.
6. The public EC2 Node Exporter endpoint is a security issue and must not be treated as a controlled production deployment.
