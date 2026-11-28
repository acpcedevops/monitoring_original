# Baseline Snapshot Record

Repository: `https://github.com/acpcedevops/monitoring_original.git`
Branch: `baseline/original-setup`
Tag: `baseline-original-v0.1`
Scope: sanitized configuration, scripts and documentation only.

## Purpose

This snapshot preserves the original monitoring setup before CCTO research implementation. It is intentionally sanitized for a public repository. No experimental results are included.

## Included files

- `.env.example`
- `.gitignore`
- `BASELINE_SNAPSHOT.md`
- `README.md`
- `docker-compose.yml`
- `grafana.ini`
- `grafana_dashboard.json`
- `install_node_exporter.sh`
- `node_exporter.service`
- `otel-config.yaml`

## Excluded files

- `.env`
- `aws/`
- `awscliv2.zip`
- `docker-compose.yml.bak`
- `.~lock.CPU_Alert_Comparison.docx#`
- `CPU_Alert_Comparison.docx`
- `1.png`, `2.png`, `3.png`

## Sanitization applied

- Grafana admin password replaced by a placeholder environment variable.
- Grafana domain and root URL replaced by `localhost`.
- SMTP settings replaced by safe placeholder values.
- EC2 public Node Exporter target removed from the committed collector configuration.
- Secrets and credentials are not stored in the repository.

## Commands used for repository preparation

- `git ls-remote https://github.com/acpcedevops/monitoring_original.git`
- `git init -b baseline/original-setup`
- `git remote add origin https://github.com/acpcedevops/monitoring_original.git`
- `git add ...`
- `git commit -m "Baseline: sanitized original monitoring setup"`
- `git tag -a baseline-original-v0.1 -m "Sanitized original monitoring setup baseline"`
- `git push -u origin baseline/original-setup`
- `git push origin baseline-original-v0.1`

## Status

This snapshot is a configuration baseline only. No component operation is claimed as verified by this commit.
