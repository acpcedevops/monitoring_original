# Proposed CCTO Integration Design

Status: proposed only, not applied. This document does not change the live stack, create a staging directory, reload the collector, or overwrite any original file. Phase 1 remains stage-only as implemented in `phase1_framework.md`.

## Control boundary

CCTO is a control-plane component outside the collector process. It reads measured evidence from VictoriaMetrics raw export and result files, writes candidate collector configurations into staging, and waits for explicit approval before any live change. It is not part of the data path from Node Exporter to VictoriaMetrics to Grafana.

```text
Node Exporter targets
  -> OTel Collector prometheus receiver
  -> batch processor
  -> prometheusremotewrite exporter
  -> VictoriaMetrics
  -> Grafana

CCTO controller
  -> staged candidate collector YAML
  -> validation, checksum, approval gate
  -> approved reload operation
  -> live collector config

VictoriaMetrics raw export and results/
  -> CCTO controller evidence loop
```

The collector configuration remains the only proposed control point for scrape interval changes. The two targets remain `node_exporter:9100` and `REMOTE_TARGET_HOST:9100`, separately labeled. The remote-write endpoint remains `http://victoriametrics:8428/api/v1/write` unless separately approved. Staged runs must use the recorded Collector image tag `0.135.0`; `latest` must not be used for a staged run.

## Proposed staging directory

Proposed path, not created by this document:

`ccto-research/staging/<experiment_id>/<run_id>-<decision_id>/`

| Staged item | Purpose |
|---|---|
| `candidate.yaml` | Proposed collector config derived from a reviewed `collector_configs/` file or an approved CCTO decision. |
| `run_config.json` | Exact JSON run config used for the decision, including experiment ID, run ID, baseline, target, seed, and interval. |
| `manifest.json` | Approval ID, operator, UTC times, current and proposed interval, reason code, reload method, source paths, backup paths, and verification outcomes. |
| `checksums.sha256` | SHA-256 values for `candidate.yaml`, `run_config.json`, the backup file, and the applied file after write. |
| `decision_audit.jsonl` | Append-only decision record for this staged decision. |
| `backup/` | Byte-for-byte copy of original config files before any live write. |

`ccto-research/collector_configs/` stays an immutable set of reviewed staged proposals. The per-decision staging directory holds transient candidates and evidence. The experiment runner does not write to either path today.

## Reload mechanism options and approval gates

| Option | Mechanism | Approval gate | Constraints |
|---|---|---|---|
| A. Bind-mount file replacement with operator restart | Write the approved candidate to `/home/sarin/Music/monitoring-setup/otel-config.yaml`; verify applied SHA-256; operator restarts `otel-collector` using an approved command after access is verified. | Gate 1: validation and checksum pass. Gate 2: written approval with experiment ID, run ID, decision ID, operator, UTC window, and rollback target. Gate 3: post-reload health, `up`, and raw-cadence verification. | Preferred because Compose bind-mounts this file at `/etc/otel/config.yaml`. Do not write directly to `/etc/otel/config.yaml` without explicit approval. |
| B. Collector-native reload | Use a reload mechanism only after it is verified for the exact deployed Collector build. | Same three gates, plus Gate 4: documented reload capability verified for the deployed binary. | No reload capability is assumed from the configured image tag. Runtime Collector version and Docker API access are `NOT VERIFIED` from Phase 0. |
| C. Controlled redeploy of the Collector container | Redeploy `otel-collector` with the approved staged file and pinned image `otel/opentelemetry-collector-contrib:0.135.0`. | Same three gates, plus Gate 5: explicit redeploy approval and confirmed no concurrent experiment. | Never substitute `latest`. Do not change other Compose services or published ports without separate approval. |

Every gate must be recorded in the decision audit before the next step. Missing, expired, or mismatched approval stops the rollout.

## Backup and rollback

Before any live write:

1. Copy `/home/sarin/Music/monitoring-setup/otel-config.yaml` byte-for-byte into the staging `backup/` directory.
2. If access is approved and available, also copy `/etc/otel/config.yaml` and record whether it is the bind-mounted copy or a separate file.
3. Record SHA-256, byte size, UTC copy time, source path, and backup path in `manifest.json` and `checksums.sha256`.
4. Record current interval, targets, job name, processors, exporters, and remote-write endpoint as the rollback state.

Rollback procedure:

1. Restore the exact backup bytes to the approved destination path.
2. Verify the restored SHA-256 equals the recorded backup SHA-256.
3. Reload or restart using the same approved method used for the forward change.
4. Verify VM health, target `up == 1`, and raw export cadence for both targets.
5. Mark the audit outcome `ROLLED_BACK`, set affected run rows to `EXCLUDED` or `NOT VERIFIED`, and record the rollback reason.
6. Do not delete the backup or decision record.

Named volumes `vm_data` and `grafana_data` must not be deleted, replaced, reset, or migrated as part of a collector interval change.

## Configuration checksums

The integration design requires all of the following checksums:

- SHA-256 of the JSON run config before the run, matching the `config_sha256` written by Phase 1.
- SHA-256 of the staged candidate collector YAML before approval.
- SHA-256 of every backup file before any live write.
- SHA-256 of the applied live file after write.
- SHA-256 of the restored file after rollback.

A mismatch between approved, staged, applied, or restored checksums is a safe stop. Phase 1 currently checksums the JSON run config only; it does not checksum or activate `collector_config`.

## Decision audit

Each proposed interval decision must append one JSON object to `results/processed/decision_audit.jsonl` and copy it into the staged `decision_audit.jsonl`. Required fields:

| Field | Meaning |
|---|---|
| `timestamp_utc` | UTC decision time. |
| `experiment_id`, `run_id`, `decision_id` | Unique identifiers; no reuse. |
| `current_interval_s`, `proposed_interval_s` | Interval transition under consideration. |
| `reason_code` | Budget, quality, workload change, rollback, or safe-stop reason. |
| `policy_inputs` | Cost and quality inputs used by the decision. |
| `predicted_cost_effect`, `predicted_quality_effect` | Predicted effects before application. |
| `hysteresis_margin`, `dwell_s`, `rollback_window_s` | Stability controls applied to the decision. |
| `approval_id`, `operator` | Approval identity and operator. |
| `config_path`, `config_sha256` | Staged config and its checksum. |
| `backup_path`, `backup_sha256` | Rollback source and its checksum. |
| `reload_method` | Approved reload option from the table above. |
| `outcome` | `STAGED`, `APPROVED`, `APPLIED`, `REJECTED`, or `ROLLED_BACK`. |
| `verification_status` | `VERIFIED` or `NOT VERIFIED`. |
| `notes` | Observations, failures, and follow-up actions. |

No CCTO decision log is implemented in Phase 1.

## Safe stop conditions

Stop immediately, make no further interval decision, and roll back any applied change when any of the following occurs:

- Approval is missing, expired, inconsistent with the staged checksum, or outside the approved UTC window.
- VM health fails or Grafana health fails.
- `up != 1` for either configured target during the measured window.
- Raw export is missing, truncated, or has no data for a declared series.
- Effective interval from raw export timestamps does not match the approved interval beyond the declared tolerance.
- Duplicate or relabeled series prevent unambiguous matching.
- Query calls time out or return non-success responses during the measured window.
- Event ground truth is missing, overlapping without declaration, or outside the measured window.
- Workload exits nonzero or is modified from the approved parameter set.
- Overhead sampling is missing beyond the declared tolerance.
- Storage measurement cannot be attributed to the run window.
- Quality recall or reconstruction error violates the pre-registered constraint.
- Sample-rate cost exceeds the approved budget.
- Concurrent activity affects the same host, target, VM, or query endpoint.
- Any security posture changes, especially new exposure of Node Exporter, VictoriaMetrics, Grafana, credentials, or firewall rules.
- A staged checksum differs from the applied or restored checksum.

## Original files that must not be overwritten without approval

The following are original setup or baseline artifacts. None may be overwritten, replaced, deleted, reformatted, or reloaded from a modified copy without explicit approval:

| Original path | Reason |
|---|---|
| `/home/sarin/Music/monitoring-setup/otel-config.yaml` | Original live collector source config and Compose bind-mount source. |
| `/etc/otel/config.yaml` | Runtime collector config bind-mount target. |
| `/home/sarin/Music/monitoring-setup/docker-compose.yml` | Original Compose definition, service images, ports, volumes, and restart policy. |
| `/home/sarin/Music/monitoring-setup/grafana.ini` | Original Grafana source config. |
| `/etc/grafana/grafana.ini` | Runtime Grafana config bind-mount target. |
| `/home/sarin/Music/monitoring-setup/grafana_dashboard.json` | Original dashboard artifact. |
| `/home/sarin/Music/monitoring-setup/node_exporter.service` | Original Node Exporter systemd unit artifact. |
| `/etc/systemd/system/node_exporter.service` | Host systemd unit if present. |
| `/home/sarin/Music/monitoring-setup/install_node_exporter.sh` | Original Node Exporter installation artifact. |
| `/home/sarin/Music/monitoring-setup/.env` | Original secret-bearing environment file. |
| `/home/sarin/Music/monitoring-setup/README.md` | Original setup documentation. |
| `/home/sarin/Music/monitoring-setup/docker-compose.yml.bak` | Original backup artifact. |
| `/home/sarin/Music/monitoring-setup/CPU_Alert_Comparison.docx` | Original document artifact. |
| `/home/sarin/Music/monitoring-setup/.~lock.CPU_Alert_Comparison.docx#` | Original lock artifact. |
| `/home/sarin/Music/monitoring-setup/1.png` | Original image artifact. |
| `/home/sarin/Music/monitoring-setup/2.png` | Original image artifact. |
| `/home/sarin/Music/monitoring-setup/3.png` | Original image artifact. |
| `/home/sarin/Music/monitoring-setup/aws/` | Original AWS CLI artifact directory. |
| `/home/sarin/Music/monitoring-setup/aws/dist/aws` | Original AWS CLI binary. |
| `/home/sarin/Music/monitoring-setup/awscliv2.zip` | Original AWS CLI archive. |

The Phase 0 public baseline `https://github.com/acpcedevops/monitoring_original.git` also documents these original files: `/home/sarin/Music/monitoring-setup/.gitignore`, `/home/sarin/Music/monitoring-setup/.env.example`, `/home/sarin/Music/monitoring-setup/BASELINE_SNAPSHOT.md`, `/home/sarin/Music/monitoring-setup/README.md`, `/home/sarin/Music/monitoring-setup/docker-compose.yml`, `/home/sarin/Music/monitoring-setup/grafana.ini`, `/home/sarin/Music/monitoring-setup/grafana_dashboard.json`, `/home/sarin/Music/monitoring-setup/install_node_exporter.sh`, `/home/sarin/Music/monitoring-setup/node_exporter.service`, and `/home/sarin/Music/monitoring-setup/otel-config.yaml`. The first three are documented baseline artifacts even though they were not observed in the current workspace listing; they remain protected if found.

Secret values from `.env` must never be copied into staging, configs, results, reports, or git.

## Pre-approval checklist

- Unique `experiment_id`, `run_id`, and `decision_id` are assigned and recorded; no identifiers are reused.
- Candidate YAML exists in the proposed staging directory and is derived from a reviewed `collector_configs/` file or an explicitly documented decision.
- Both targets, job name, pipeline components, and remote-write endpoint are unchanged unless the change is separately listed in the approval.
- Collector image tag is pinned to `0.135.0`; no `latest` tag is used for the staged run.
- `python3 scripts/validate_config.py --config <run_config.json>` passes.
- `python3 scripts/validate_environment.py --config <run_config.json> --output <staging_environment_validation.json>` has been run and its status is understood; any `NOT VERIFIED` item is explicitly accepted or blocks approval.
- Current raw cadence for both targets is verified from VictoriaMetrics raw export before any interval change.
- Candidate, run config, and backup SHA-256 values are recorded.
- Backup copy is complete and its checksum is verified before any live write.
- Rollback path, restore command, reload method, operator, UTC window, and approval ID are recorded.
- No concurrent run, workload, or redeploy affects the same host, target, VM, or query endpoint.
- Workload parameters, query set, warmup, cooldown, seeds, and repeat count are fixed for the experiment.
- Quality and cost thresholds are pre-registered and recorded in the decision audit.
- Safe-stop owner and contact method are identified.
- Authorization for the EC2 target is confirmed; public exposure is not widened.
- Written approval is attached before the rollout begins.

## Rollout steps

1. Freeze the experiment context and assign identifiers.
2. Write the candidate YAML and run config to the proposed staging directory.
3. Validate the run config and environment; record both outputs.
4. Record candidate checksums and write the pre-apply decision audit row.
5. Copy original config files into `backup/` and verify backup checksums.
6. Obtain the written approval; stop if any checklist item is unmet.
7. Apply the candidate using only the approved reload option from the table above.
8. Verify the applied file checksum, VM health, Grafana health, both `up` queries, and raw export timestamp spacing.
9. Execute the Phase 1 runner for the approved run ID and repeat index; remember that the runner never applies configs itself.
10. Monitor every safe-stop condition during warmup, workload, cooldown, and export.
11. Append the final decision outcome and verification status to the audit.
12. On any safe stop, restore the backup, verify the restored checksum, repeat health and cadence checks, and mark affected rows `EXCLUDED` or `NOT VERIFIED`.
13. On success, keep the backup and audit intact; restore the baseline only under an approved later decision or protocol step.
14. Generate reports only from measured rows under `results/`; do not claim cost, quality, or overhead benefits before measurement.
