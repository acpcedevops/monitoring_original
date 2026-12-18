# Baseline Verification

## Purpose

This document records only measurements that were actually observed during Phase 0. It does not report CCTO results or fabricated experiment outcomes.

## Verified

### End-to-end ingestion

`up` queries returned `"1"` for both configured targets:

```text
up{instance="REMOTE_TARGET_HOST:9100", job="node_exporter"} 1
up{instance="node_exporter:9100", job="node_exporter"} 1
```

### Remote EC2 host metrics

`node_cpu_seconds_total{instance="REMOTE_TARGET_HOST:9100"}` returned data through VictoriaMetrics.

Direct Node Exporter verification:

```text
node_exporter_build_info{branch="HEAD",goversion="go1.23.7",instance="REMOTE_TARGET_HOST:9100",job="node_exporter",revision="f2ec547b49af53815038a50265aa2adcd1275959",tags="unknown",version="1.9.1"} 1
```

### Effective scrape cadence

Raw export from VictoriaMetrics was used because `query_range` with `step=1s` returns interpolated step values and cannot prove scrape cadence.

Remote EC2 target raw export:

| Property | Value |
|---|---|
| Query | `up{instance="REMOTE_TARGET_HOST:9100"}` |
| Window | Approximately 300 seconds ending 2026-11-28T07:14:58Z |
| Raw samples | 20 |
| Timestamp deltas | `14.999`, `15.0` seconds |
| Median delta | `15.0` seconds |

Local Compose target raw export:

| Property | Value |
|---|---|
| Query | `up{instance="node_exporter:9100"}` |
| Window | 120 seconds |
| Raw samples | 8 |
| Timestamp deltas | `14.999`, `15.0`, `15.001` seconds |
| Median delta | `15.0` seconds |

Conclusion: configured `scrape_interval: 15s` matches observed raw sample timestamp spacing.

### Component versions

| Component | Verified value | Method |
|---|---|---|
| Host OS | Ubuntu 22.04.5 LTS, Linux 6.8.0-149-generic | `lsb_release`, `uname` |
| CPU | Intel Core i7-10700, 16 logical CPUs | `lscpu` |
| Docker | 29.10.0, build fdd4b8e | `docker version` |
| Docker Compose | v5.7.2 | `docker compose version` |
| VictoriaMetrics | v1.126.0, build `victoria-metrics-20250912-132726-tags-v1.126.0-0-gaa429631a6` | `/metrics` |
| Grafana | 12.2.0, commit `92f1fba9b4b6700328e99e97328d6639df8ddc3d` | `/api/health` |
| Node Exporter remote | 1.9.1, Go 1.23.7, revision `f2ec547b49af53815038a50265aa2adcd1275959` | `/metrics` |
| OTel Collector configured image | `otel/opentelemetry-collector-contrib:0.135.0` | `docker-compose.yml` |
| OTel Collector runtime process | `/otelcol-contrib --config /etc/otel/config.yaml` | `/proc/5496/cmdline` |

## Not verified

| Item | Reason |
|---|---|
| OTel Collector runtime version | Docker API permission denied; only configured image tag and process path available |
| VictoriaMetrics retention | `/api/v1/status/flags` returned HTTP 400; process command line showed no flags |
| Grafana live datasource configuration | API returned HTTP 401 with `admin:admin` |
| Grafana live dashboard state | API returned HTTP 401 with `admin:admin` |
| EC2 security group and firewall rules | AWS CLI had no credentials |
| AWS account identity and region | `aws sts get-caller-identity` returned `NoCredentials` |
| CloudWatch metrics, logs, alarms, and cost | No AWS credentials or billing data |
| Host memory and disk capacity | Values were not retained in the audit log |
| Monitoring-system CPU, memory, and network overhead | Requires controlled workload runs and process-level sampling |
| Storage growth under different intervals | Requires instrumented baseline experiments |

## Baseline interpretation

The existing stack is a working 15-second two-target monitoring pipeline. It is suitable as the starting point for fixed-interval baselines and CCTO experiments, but no cost, quality, overhead, CloudWatch, or CCTO result has been established yet.
