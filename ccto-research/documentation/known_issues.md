# Known Issues

## Critical experimental integrity issue

No performance, cost, quality, storage, overhead, CloudWatch, or CCTO result may be reported until it is produced by the framework from measured data. Tables, figures, and paper text must be generated from files under `ccto-research/results/` and must cite the corresponding run identifiers.

`query_range` with `step=1s` must not be used to infer collection interval. It returns values at every requested step. Effective cadence must be verified from VictoriaMetrics raw export timestamps via `/api/v1/export`.

## Security issues

| Issue | Evidence | Research handling |
|---|---|---|
| EC2 Node Exporter is publicly reachable | `http://REMOTE_TARGET_HOST:9100/metrics` returned data from the audit host | Treat as existing known issue; do not widen exposure; document in threats/limitations |
| Grafana and VictoriaMetrics are published on `0.0.0.0` in Compose | `ports: "3000:3000"` and `ports: "8428:8428"` | Do not add authentication or firewall changes without approval |
| VictoriaMetrics remote-write endpoint has no authentication in `otel-config.yaml` | `endpoint: "http://victoriametrics:8428/api/v1/write"` | Use only inside the controlled experiment network |
| `.env` contained secrets | Original file excluded from public baseline | Never copy secret values into docs, configs, results, or git |
| GitHub token was exposed in chat | Token value intentionally not repeated | Revoke token; use short-lived credentials for any future push |

## Reproducibility issues

| Issue | Evidence | Mitigation |
|---|---|---|
| `latest` image tags | Compose uses `victoriametrics/victoria-metrics:latest`, `grafana/grafana:latest`, `prom/node-exporter:latest` | Record runtime versions in every run manifest |
| Grafana API credentials unknown | `admin:admin` returned HTTP 401 | Mark live datasource/dashboard state `NOT VERIFIED` |
| VM retention unknown | `/api/v1/status/flags` returned HTTP 400 and process cmdline had no flags | Do not report retention-derived cost claims |
| Docker API denied | `permission denied while trying to connect to the docker API` | Use HTTP APIs and `/proc` where possible; mark container metadata `NOT VERIFIED` |
| AWS credentials | Default profile returned `NoCredentials`; local `research` SSO profile verified on 2026-11-28 | CloudWatch read-only collection is available; `pricing:GetProducts` remains denied and custom metric publication was not attempted |

## Measurement validity issues

1. Two targets are mixed under one job: `node_exporter:9100` and `REMOTE_TARGET_HOST:9100`. Experiments must record the target explicitly.
2. The EC2 target and local Docker host are different subjects. They must not be aggregated in the same headline result without stating the target.
3. Workloads must use unique IDs and UTC timestamps in raw files.
4. Monitoring stack changes must be staged and reviewed before application; live configs must not be silently overwritten.
5. CloudWatch periods do not match a native 15-second collection cadence. Comparisons must state the period, resolution, region, and pricing assumptions.
6. Grafana visualization alone is not a quality metric. Event ground truth and metric reconstruction errors must come from stored raw data.

## Operational issues

| Issue | Status |
|---|---|
| Existing monitoring stack was not modified during Phase 0 | Verified |
| Baseline branch and tag pushed to public GitHub | Verified |
| CCTO algorithm not implemented at the time of Phase 0 | Verified |
| Phase 1 framework not yet executed against the live stack | Verified at Phase 0 completion |
