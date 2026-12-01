System Health Monitoring (node_exporter -> OpenTelemetry Collector -> VictoriaMetrics -> Grafana)
=========================================================================================

What this project contains (quick):
- docker-compose.yml         : Quick local setup (VictoriaMetrics, OpenTelemetry Collector, Grafana, Node Exporter)
- otel-config.yaml          : OpenTelemetry Collector config that scrapes node_exporter and remote-writes to VictoriaMetrics
- node_exporter.service     : Example systemd unit (for installing node_exporter on a Linux host)
- grafana_dashboard.json    : Example Grafana dashboard JSON (panels for CPU / Memory / Disk)
- README.md                 : This file

Quickstart (Docker Compose)
---------------------------
1. Install Docker and Docker Compose on your machine (or use Docker Desktop).
2. Open a terminal in the folder containing docker-compose.yml and otel-config.yaml.
3. Start the stack:
   $ docker compose up -d

4. Wait a few seconds, then:
   - Grafana UI: http://localhost:3000 (admin / CHANGE_ME) -- change password after first login
   - VictoriaMetrics UI: http://localhost:8428
   - OpenTelemetry Collector logs: docker logs -f otel-collector
   - Node Exporter (container) metrics: http://localhost:9100/metrics

How the flow works (high level)
-------------------------------
1) node_exporter exposes host metrics (CPU, memory, disk, filesystem, network) on /metrics (port 9100).
2) OpenTelemetry Collector (prometheus receiver) scrapes those metrics.
3) Collector uses prometheusremotewrite exporter to push metrics to VictoriaMetrics' Prometheus remote_write endpoint (/api/v1/write).
4) Grafana queries VictoriaMetrics (via Prometheus-compatible API or VictoriaMetrics plugin) to visualize metrics.

Customizing to monitor many servers (recommended production approach)
----------------------------------------------------------------------
- Install node_exporter on each server you want to monitor (see "Install node_exporter (systemd)" below).
- Update otel-config.yaml's prometheus.receiver.scrape_configs.static_configs.targets with each server address, e.g.:
    static_configs:
      - targets: ['10.0.0.12:9100', '10.0.0.13:9100']

- Restart otel-collector (or, if using docker-compose, `docker compose restart otel-collector`).
- The collector will start scraping all configured targets and remote-writing them into VictoriaMetrics.

Install node_exporter (systemd, example)
----------------------------------------
1. Create a user:
   sudo useradd --no-create-home --shell /bin/false node_exporter

2. Download the latest node_exporter binary from GitHub releases and install:
   VERSION=1.9.1   # pick latest stable from https://github.com/prometheus/node_exporter/releases
   wget https://github.com/prometheus/node_exporter/releases/download/v$VERSION/node_exporter-$VERSION.linux-amd64.tar.gz
   tar xvf node_exporter-$VERSION.linux-amd64.tar.gz
   sudo mv node_exporter-$VERSION.linux-amd64/node_exporter /usr/local/bin/
   sudo chown node_exporter:node_exporter /usr/local/bin/node_exporter

3. Save the provided systemd unit file to /etc/systemd/system/node_exporter.service
   sudo systemctl daemon-reload
   sudo systemctl enable --now node_exporter

4. Verify:
   curl http://localhost:9100/metrics | head -n 10

Install OpenTelemetry Collector (binary)
----------------------------------------
- You can run the collector as a container (docker-compose in this repo uses otel/opentelemetry-collector-contrib)
- If you prefer a binary install, download a release from OpenTelemetry and run with `--config=/path/to/otel-config.yaml`

Grafana: add data source and import dashboard
---------------------------------------------
Option A (Prometheus-style):
- In Grafana, add a Prometheus datasource with URL: http://victoriametrics:8428 (or http://<vm-host>:8428 when remote)
- Use the dashboard JSON file in this repo to import a starter dashboard or create panels with the sample queries included in the grafana_dashboard.json file.

Option B (VictoriaMetrics plugin):
- Install the VictoriaMetrics datasource plugin in Grafana (recommended for MetricsQL features) and point it to your VictoriaMetrics server.

Security & production notes
---------------------------
- In production you should secure connections between services (TLS), and use authentication for remote_write if available.
- For large-scale scraping consider using vmagent (VictoriaMetrics' lightweight agent) or run collectors per-region and use relabeling to reduce cardinality.
- Monitor the collector and VictoriaMetrics logs; verify ingestion with curl to VictoriaMetrics APIs.

Troubleshooting quick checks
----------------------------
- Can the collector reach node_exporter?
  $ docker exec -it otel-collector curl -sf http://node_exporter:9100/metrics | head -n 5

- Is VictoriaMetrics receiving remote_write pushes?
  Check the otel-collector logs for successful POSTs to /api/v1/write and check VictoriaMetrics UI logs.
