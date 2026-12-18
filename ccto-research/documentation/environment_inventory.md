# Environment Inventory

Audit date: 2026-11-28 UTC. Workspace: `/home/sarin/Music/monitoring-setup`.

All entries below are measured from the local audit host or the configured remote target. Items marked `NOT VERIFIED` were not confirmed.

## Host

Command:

```bash
lsb_release -a 2>/dev/null
uname -sr
lscpu | grep -E 'Model name|CPU\(s\)|Thread|Core|Socket'
free -h
df -h
date -u
```

Result:

| Item | Value |
|---|---|
| OS | Ubuntu 22.04.5 LTS |
| Kernel | Linux 6.8.0-149-generic |
| CPU | `Intel(R) Core(TM) i7-10700 CPU @ 2.90GHz` |
| Logical CPUs | 16 |
| Memory | `NOT VERIFIED` from retained audit output |
| Root filesystem capacity | `NOT VERIFIED` from retained audit output |
| Audit UTC time | 2026-11-28T07:08Z to 2026-11-28T07:14Z |

## Docker runtime

Commands:

```bash
docker version
docker compose version
docker ps
sudo -n docker ps
```

Result:

| Item | Value |
|---|---|
| Docker Engine | `29.10.0`, build `fdd4b8e` |
| Docker Compose | `v5.7.2` |
| Docker API access | `permission denied while trying to connect to the docker API at unix:///var/run/docker.sock` for the audit user |
| Elevated Docker details | `NOT VERIFIED`; detailed `sudo -n docker ps` output was truncated in the retained audit log |
| Deployment mechanism | Docker Compose processes and Snap Docker daemon observed; no relevant systemd units found |

## Process and unit inventory

Commands:

```bash
ps -eo pid,ppid,etime,stat,args | grep -Ei 'dockerd|otelcol|grafana|victoria|node_exporter|prometheus|vmagent'
systemctl list-units --all --type=service --no-pager | grep -Ei 'grafana|otel|victoria|vmagent|node_exporter' || true
```

Observed runtime processes:

| PID | Process command |
|---:|---|
| 5496 | `/otelcol-contrib --config /etc/otel/config.yaml` |
| 5498 | `grafana server --homepath=/usr/share/grafana --config=/etc/grafana/grafana.ini --packaging=docker cfg:default.log.mode=console cfg:default.paths.data=/var/lib/grafana cfg:default.paths.logs=/var/log/grafana cfg:default.paths.plugins=/var/lib/grafana/plugins cfg:default.paths.provisioning=/etc/grafana/provisioning` |
| 5500 | `/victoria-metrics-prod` |
| 5526 | `/bin/node_exporter --path.rootfs=/host` |

No matching systemd units were found for `grafana-server`, `otelcol`, `victoriametrics`, `vmagent`, or `node_exporter`.

Process command lines were read from `/proc/<pid>/cmdline`:

```bash
tr '\0' ' ' < /proc/5500/cmdline
tr '\0' ' ' < /proc/5496/cmdline
tr '\0' ' ' < /proc/5498/cmdline
```

Results:

```text
/victoria-metrics-prod
/otelcol-contrib --config /etc/otel/config.yaml
grafana server --homepath=/usr/share/grafana --config=/etc/grafana/grafana.ini --packaging=docker cfg:default.log.mode=console cfg:default.paths.data=/var/lib/grafana cfg:default.paths.logs=/var/log/grafana cfg:default.paths.plugins=/var/lib/grafana/plugins cfg:default.paths.provisioning=/etc/grafana/provisioning
```

## VictoriaMetrics

Commands:

```bash
curl -fsS http://localhost:8428/health
curl -fsS http://localhost:8428/metrics | grep vm_app_version
curl -fsS http://localhost:8428/api/v1/status/flags
```

Result:

| Item | Value |
|---|---|
| Endpoint | `http://localhost:8428` |
| Health | `OK` |
| Version | `victoria-metrics-20250912-132726-tags-v1.126.0-0-gaa429631a6`, short version `v1.126.0` |
| Process command line | `/victoria-metrics-prod` only; no retention flag visible |
| Retention setting | `NOT VERIFIED`; `/api/v1/status/flags` returned `curl: (22) The requested URL returned error: 400` |
| Data directory setting | `NOT VERIFIED`; Compose declares named volume `vm_data` mounted at `/victoria-metrics-data` |

Version metric observed:

```text
vm_app_version{version="victoria-metrics-20250912-132726-tags-v1.126.0-0-gaa429631a6", short_version="v1.126.0"} 1
```

## OpenTelemetry Collector

Commands:

```bash
tr '\0' ' ' < /proc/5496/cmdline
curl -fsS http://localhost:8428/api/v1/query?query=up
```

Result:

| Item | Value |
|---|---|
| Runtime process | `/otelcol-contrib --config /etc/otel/config.yaml` |
| Configured image | `otel/opentelemetry-collector-contrib:0.135.0` from `docker-compose.yml` |
| Runtime version | `NOT VERIFIED`; Docker API access denied |
| Config file source | `./otel-config.yaml` mounted read-only at `/etc/otel/config.yaml` |
| Pipeline | `prometheus` receiver -> `batch` processor -> `prometheusremotewrite` exporter |
| Scrape interval | `15s` |
| Scrape targets | `node_exporter:9100`, `REMOTE_TARGET_HOST:9100` |
| Remote-write endpoint | `http://victoriametrics:8428/api/v1/write` |

## Grafana

Commands:

```bash
curl -fsS http://localhost:3000/api/health
curl -fsS -u admin:admin http://localhost:3000/api/datasources
curl -fsS -u admin:admin http://localhost:3000/api/dashboards/db
```

Result:

| Item | Value |
|---|---|
| Endpoint | `http://localhost:3000` |
| Version | `12.2.0` |
| Commit | `92f1fba9b4b6700328e99e97328d6639df8ddc3d` |
| Dashboard source file | `/home/sarin/Music/monitoring-setup/grafana_dashboard.json` |
| Datasource API | `NOT VERIFIED`; `curl: (22) The requested URL returned error: 401` with `admin:admin` |
| Dashboard API | `NOT VERIFIED`; `curl: (22) The requested URL returned error: 401` with `admin:admin` |
| Configured domain | `grafana.example.com` |
| Configured root URL | `https://grafana.example.com` |

Health response verified the version and commit. The `admin:admin` failure indicates credentials differ from the README/compose example or API access requires another authentication path.

## Node Exporter targets

Commands:

```bash
curl -fsS http://REMOTE_TARGET_HOST:9100/metrics | grep node_exporter_build_info
curl -fsS http://localhost:9100/metrics | grep node_exporter_build_info
curl -fsS 'http://localhost:8428/api/v1/query?query=up%7Binstance%3D%22REMOTE_TARGET_HOST%3A9100%22%7D'
curl -fsS 'http://localhost:8428/api/v1/query?query=node_cpu_seconds_total%7Binstance%3D%22REMOTE_TARGET_HOST%3A9100%22%7D'
```

Result:

| Item | Value |
|---|---|
| Remote target | `REMOTE_TARGET_HOST:9100` |
| Remote TCP reachability | Reachable from the audit host |
| Remote Node Exporter version | `1.9.1` |
| Remote Go version | `go1.23.7` |
| Remote revision | `f2ec547b49af53815038a50265aa2adcd1275959` |
| Local container Node Exporter | `/bin/node_exporter --path.rootfs=/host`; build info also version `1.9.1` |
| Ingested labels | `job="node_exporter"`, `instance="REMOTE_TARGET_HOST:9100"` and `instance="node_exporter:9100"` |
| Ingestion status | `up{instance="REMOTE_TARGET_HOST:9100"}` and `up{instance="node_exporter:9100"}` both returned `"1"` |
| EC2 CPU metric | `node_cpu_seconds_total{instance="REMOTE_TARGET_HOST:9100"}` returned data |
| EC2 security group rules | `NOT VERIFIED`; no AWS credentials |

Build info metric observed from the remote target:

```text
node_exporter_build_info{branch="HEAD",goversion="go1.23.7",instance="REMOTE_TARGET_HOST:9100",job="node_exporter",revision="f2ec547b49af53815038a50265aa2adcd1275959",tags="unknown",version="1.9.1"} 1
```

## Effective scrape interval verification

`query_range` with `step=1` is not sufficient to infer scrape interval because it returns one value per requested step. Raw export was used instead.

Command:

```bash
python3 - <<'PY'
import json, urllib.request, datetime, statistics
end = int(datetime.datetime.now(datetime.timezone.utc).timestamp())
start = end - 300
url = f"http://localhost:8428/api/v1/export?match[]=up%7Binstance%3D%22REMOTE_TARGET_HOST%3A9100%22%7D&start={start}&end={end}"
with urllib.request.urlopen(url, timeout=15) as r:
    raw = r.read().decode()
rows = [json.loads(line) for line in raw.splitlines() if line.strip()]
ts = sorted(int(x) for row in rows for x in row.get("timestamps", []))
deltas = [round((b - a) / 1000, 3) for a, b in zip(ts, ts[1:])]
print("RAW_SAMPLES", len(ts))
print("UNIQUE_DELTAS_SEC", sorted(set(deltas)))
print("MEDIAN_DELTA_SEC", statistics.median(deltas))
PY
```

Result for `up{instance="REMOTE_TARGET_HOST:9100"}`:

| Item | Value |
|---|---|
| Raw samples | 20 over approximately 285 s |
| Unique timestamp deltas | `[14.999, 15.0]` seconds |
| Median delta | `15.0` seconds |
| First timestamp | `2026-11-28T07:09:21.633000+00:00` |
| Last timestamp | `2026-11-28T07:14:06.632000+00:00` |

Result for `up{instance="node_exporter:9100"}` over the last 120 seconds:

| Item | Value |
|---|---|
| Raw samples | 8 |
| Unique timestamp deltas | `[14.999, 15.0, 15.001]` seconds |
| Median delta | `15.0` seconds |

Conclusion: the effective VictoriaMetrics timestamp spacing for both configured targets is 15 seconds, consistent with `otel-config.yaml`.

## AWS and CloudWatch

Command:

```bash
./aws/dist/aws sts get-caller-identity
```

Result:

```text
aws: [ERROR]: An error occurred (NoCredentials): Unable to locate credentials. You can configure credentials by running "aws login".
```

| Item | Value |
|---|---|
| AWS identity | `NOT VERIFIED` |
| EC2 instance metadata | `NOT VERIFIED` |
| CloudWatch metrics/logs | `NOT VERIFIED` |
| CloudWatch cost data | `NOT VERIFIED` |

## Exposed endpoints and security posture

| Endpoint | Exposure observed | Note |
|---|---|---|
| `http://localhost:3000` | Bound to `0.0.0.0:3000` in Compose | Grafana UI |
| `http://localhost:8428` | Bound to `0.0.0.0:8428` in Compose | VictoriaMetrics, no auth configured in Compose |
| `http://REMOTE_TARGET_HOST:9100/metrics` | Publicly reachable from audit host | Node Exporter metrics exposed outside the private network |
| `http://node_exporter:9100` | Compose internal target | Local container target |

No changes were made to the existing environment during the audit.
