# Environment

Recorded from the machine on which the WATO experiments were run and the JP1 analysis was
regenerated (2026-12-18).

## Hardware and operating system

| Item | Value |
|---|---|
| Host | single machine, 16 logical cores |
| OS | Ubuntu 22.04.5 LTS |
| Kernel | 6.8.0-149-generic |
| Architecture | x86_64 |
| Monitoring targets | one local Node Exporter, one remote Node Exporter reached over the public internet |

The evaluation boundary is this single host; no multi-node or managed-service replication was
performed.

## Software

| Software | Version | Used for |
|---|---|---|
| Python | 3.10.12 | analysis, figure and table generation |
| matplotlib | 3.10.8 | figures (`_build_figures.py`) |
| pandas | 2.3.3 | analysis |
| numpy | 2.2.6 | analysis |
| scipy | 1.15.3 | statistical tests |
| pdfTeX (TeX Live) | 3.141592653-2.6-1.40.22, TeX Live 2022/Debian | building the manuscript |
| BibTeX | 0.99d | reference list |
| `sn-jnl` class | 2019/11/18 v0.1 | Springer Nature layout |
| Git | 2.34.1 | release |

## Monitoring stack (the system under test)

| Component | Image |
|---|---|
| VictoriaMetrics | `victoriametrics/victoria-metrics:latest` (as deployed) |
| OpenTelemetry Collector | `otel/opentelemetry-collector-contrib:0.135.0` |
| Grafana | `grafana/grafana:latest` (as deployed) |
| Node Exporter | `prom/node-exporter:latest` (as deployed) |

The exact deployed configuration of each run is preserved in that run's `staging/` directory, which
is the authoritative record rather than this summary.

## Notes

- `docker` was not running on the machine at the time of this release, so the stack was not
  restarted; nothing in the package was produced by re-running an experiment.
- The collector network-traffic instrumentation (namespace counters) read zero in every run of every
  arm on this host; that is an environment limitation, recorded in the paper.
