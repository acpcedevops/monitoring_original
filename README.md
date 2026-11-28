# System Health Monitoring Baseline

Sanitized baseline of the local open-source monitoring setup:

Node Exporter -> OpenTelemetry Collector -> VictoriaMetrics -> Grafana

This public snapshot contains configuration and scripts only. Real credentials, real public IP addresses, real domains, AWS CLI files, archives, images, documents and lock files are excluded.

## Files

- `docker-compose.yml`: local stack definition with sanitized Grafana settings and no `env_file` dependency.
- `otel-config.yaml`: collector scrape and remote-write configuration with only the local Node Exporter target.
- `grafana.ini`: sanitized Grafana server settings.
- `grafana_dashboard.json`: starter CPU, memory and disk dashboard.
- `node_exporter.service`: example systemd unit.
- `install_node_exporter.sh`: example installation script.
- `.env.example`: environment variable names and safe placeholder values.

## Reproduction

1. Copy `.env.example` to `.env`.
2. Replace placeholders with local-only values.
3. Start the stack with `docker compose up -d`.
4. Grafana is available at `http://localhost:3000`.
5. VictoriaMetrics is available at `http://localhost:8428`.

## Security notes

- Real Grafana credentials were removed from `docker-compose.yml`.
- The remote EC2 Node Exporter target was removed from `otel-config.yaml`.
- The real Grafana domain/root URL was replaced with `localhost`.
- `.env` is ignored and must never be committed.
- Node Exporter must not be exposed publicly without network-level restriction.

## Verification status

The committed files are a sanitized configuration snapshot. Runtime operation, metric ingestion, alerting and CloudWatch comparisons are **NOT VERIFIED** in this baseline commit; they belong to later research phases.
