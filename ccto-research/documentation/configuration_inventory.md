# Configuration Inventory

This document records audited configuration values. Sensitive values from `.env` are deliberately not reproduced.

## `docker-compose.yml`

Observed file: `/home/sarin/Music/monitoring-setup/docker-compose.yml`.

| Service | Image | Ports / exposure | Volumes | Notes |
|---|---|---|---|---|
| `victoriametrics` | `victoriametrics/victoria-metrics:latest` | `0.0.0.0:8428 -> 8428` | `vm_data:/victoria-metrics-data` | No retention flag in Compose |
| `otel-collector` | `otel/opentelemetry-collector-contrib:0.135.0` | No published port in Compose | `./otel-config.yaml:/etc/otel/config.yaml:ro` | Command: `["--config", "/etc/otel/config.yaml"]` |
| `grafana` | `grafana/grafana:latest` | `0.0.0.0:3000 -> 3000` | `grafana_data:/var/lib/grafana`, `./grafana.ini:/etc/grafana/grafana.ini` | `env_file: .env`; explicit environment also sets admin password and domain values |
| `node_exporter` | `prom/node-exporter:latest` | `expose: 9100` | `/:/host:ro` | `pid: "host"`; command `--path.rootfs=/host` |

Named volumes: `vm_data`, `grafana_data`.

Reproducibility issue: `latest` tags are used for VictoriaMetrics, Grafana, and Node Exporter. Runtime versions were verified where possible, but `latest` reduces long-term reproducibility.

## `otel-config.yaml`

Observed file: `/home/sarin/Music/monitoring-setup/otel-config.yaml`.

```yaml
receivers:
  prometheus:
    config:
      scrape_configs:
        - job_name: 'node_exporter'
          scrape_interval: 15s
          static_configs:
            - targets: ['node_exporter:9100','REMOTE_TARGET_HOST:9100']

processors:
  batch:

exporters:
  prometheusremotewrite:
    endpoint: "http://victoriametrics:8428/api/v1/write"

service:
  pipelines:
    metrics:
      receivers: [prometheus]
      processors: [batch]
      exporters: [prometheusremotewrite]
```

| Setting | Value |
|---|---|
| Receiver | `prometheus` |
| Job | `node_exporter` |
| Scrape interval | `15s` |
| Targets | `node_exporter:9100`, `REMOTE_TARGET_HOST:9100` |
| Processor | `batch` |
| Exporter | `prometheusremotewrite` |
| Remote-write endpoint | `http://victoriametrics:8428/api/v1/write` |

Effective interval verification is recorded in `environment_inventory.md` and `baseline_verification.md`.

## `grafana.ini`

Observed file: `/home/sarin/Music/monitoring-setup/grafana.ini`.

```ini
[server]
domain = grafana.example.com
root_url = https://grafana.example.com
```

Grafana live datasource and dashboard APIs were not verified because `admin:admin` returned HTTP 401.

## `grafana_dashboard.json`

Observed file: `/home/sarin/Music/monitoring-setup/grafana_dashboard.json`.

The file exists in the original setup and is included in the sanitized baseline snapshot. Exact panel queries were not separately audited in the retained Phase 0 output; live dashboard state is `NOT VERIFIED`.

## Node Exporter installation artifacts

Observed files:

- `/home/sarin/Music/monitoring-setup/install_node_exporter.sh`
- `/home/sarin/Music/monitoring-setup/node_exporter.service`

| Item | Value |
|---|---|
| Script version | `1.9.1` |
| Architecture detection | `x86_64 -> amd64`, `aarch64 -> arm64` |
| Installed binary | `/usr/local/bin/node_exporter` |
| Service user/group | `node_exporter` |
| Systemd `ExecStart` | `/usr/local/bin/node_exporter --path.rootfs=/` |
| Restart policy | `always`, `RestartSec=5s` |

The remote EC2 Node Exporter build info verified version `1.9.1`, `go1.23.7`, revision `f2ec547b49af53815038a50265aa2adcd1275959`.

## `.env`

Observed file: `/home/sarin/Music/monitoring-setup/.env`.

Excluded from the public GitHub baseline. Sensitive values were not copied into this research directory.

## AWS artifacts

Observed path: `/home/sarin/Music/monitoring-setup/aws/dist/aws`.

The bundled AWS CLI was executable, but `aws sts get-caller-identity` failed with `NoCredentials`. No AWS account, EC2 metadata, CloudWatch metric, or pricing data was verified.

## Sanitized public baseline

Public repository: `https://github.com/acpcedevops/monitoring_original.git`.

| Git object | Value |
|---|---|
| Branch | `baseline/original-setup` |
| Tag | `baseline-original-v0.1` |
| Commit | `8f9bac3139a6e3e546b04435c8b0ab4578592d1e` |

Excluded from public baseline: `.env`, `aws/`, `awscliv2.zip`, `docker-compose.yml.bak`, `.~lock.CPU_Alert_Comparison.docx#`, `CPU_Alert_Comparison.docx`, `1.png`, `2.png`, `3.png`.

Included in public baseline: `.gitignore`, `.env.example`, `BASELINE_SNAPSHOT.md`, `README.md`, `docker-compose.yml`, `grafana.ini`, `grafana_dashboard.json`, `install_node_exporter.sh`, `node_exporter.service`, `otel-config.yaml`.
