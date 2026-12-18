# Phase 1 Framework (Implemented)

Status: the Phase 1 harness is implemented as a stage-only experiment runner. It does not report results by itself. Every reported value must come from files under `ccto-research/results/` and cite the matching experiment and run IDs.

Run all commands from `/home/sarin/Music/monitoring-setup/ccto-research` unless an absolute path is given. Replace the `...` placeholders with the approved experiment and run identifiers from the randomized run plan.

## Implemented modules

| Path | Implemented role |
|---|---|
| `experiment/runner.py` | Loads and validates a JSON run config, performs dry-run or measured run, starts query-latency and overhead samplers, invokes the workload generator, exports raw VM samples, derives `cpu_utilization`, computes summaries, and writes all run artifacts. |
| `experiment/validation.py` | Injects `_config_path` with `load_config`, checks config fields with `validate_config`, and probes host, VM, Grafana, processes, and target with `validate_environment`. |
| `experiment/vm_client.py` | HTTP client for VM `/health`, `/api/v1/query`, `/api/v1/query_range`, `/api/v1/export`, and `/metrics`; `require_success` enforces HTTP 200 and non-error payloads. |
| `experiment/workload.py` | Local workload generator for `idle`, `normal`, `cpu_spike`, `memory_pressure`, `disk_write`, and `network_get`; writes event ground truth rows to `events.csv`; blocks external URLs unless explicitly enabled. |
| `experiment/overhead.py` | Samples matched monitoring processes from `/proc/<pid>/stat` and host network counters from `/proc/net/dev`; computes CPU, RSS, network, and load summaries. |
| `experiment/quality.py` | Converts VM export blocks to raw sample rows, derives CPU utilization, computes sample statistics and percentiles, aligns a reference series, and evaluates event detection. |
| `experiment/utils.py` | JSON, CSV, directory, UTC timestamp, checksum, percentile, and environment-sanitizing helpers. |
| `scripts/validate_config.py` | Prints config validation JSON and exits non-zero when invalid. |
| `scripts/validate_environment.py` | Writes an environment validation report and prints a short verification summary. |
| `scripts/prepare_run_plan.py` | Generates a deterministic shuffled run plan with seeds, workloads, targets, baselines, repeats, run orders, and run IDs. |
| `scripts/build_report.py` | Builds a markdown table from measured rows in `master_results.csv`; emits a `NO RESULTS` warning when no measured rows exist. |

## Implemented commands

```bash
python3 experiment/runner.py --config configurations/b4_otel_vm_15s.json --dry-run
python3 experiment/runner.py --config configurations/b4_otel_vm_15s.json --run-id RUN-... --repeat-index 1
python3 scripts/validate_config.py --config configurations/b4_otel_vm_15s.json
python3 scripts/validate_environment.py --config configurations/b4_otel_vm_15s.json --output reports/environment_validation.json
python3 scripts/prepare_run_plan.py --experiment-id EXP-... --seeds 1,2,3 --workloads cpu_spike,normal --targets REMOTE_TARGET_HOST:9100 --baselines B2,B3,B4,B5 --repeats 5 --output datasets/run_plan.json
```

## Run behavior

`--dry-run` validates the config, writes `environment_validation.json`, writes a summary row marked `EXCLUDED` with exclusion reason `dry run`, prints a JSON status object, and stops before workload execution.

A measured run performs environment preflight, measures `vm_data_path` bytes if configured, runs warmup, starts overhead and query samplers, runs the workload, runs cooldown, exports raw VM samples, derives CPU utilization, computes quality and event metrics, writes per-run artifacts, and appends a master result row. Failed preflight, workload exit failure, or raw export failure marks the run `EXCLUDED` and records the reason.

Effective collection interval is derived from raw `/api/v1/export` timestamps. Query-latency measurements are not used as cadence evidence.

## Output layout

| Path | Content |
|---|---|
| `results/raw/<experiment_id>/<run_id>/config_snapshot.json` | Config after CLI overrides, including injected `_config_path` and `run_id`. |
| `results/raw/<experiment_id>/<run_id>/config_validation.json` | Config validation result from `validate_config`. |
| `results/raw/<experiment_id>/<run_id>/environment_validation.json` | Host, VM, Grafana, process, and target preflight report. |
| `results/raw/<experiment_id>/<run_id>/runner.log` | Runner event log. |
| `results/raw/<experiment_id>/<run_id>/raw_samples.csv` | Raw export samples and derived `cpu_utilization` samples. |
| `results/raw/<experiment_id>/<run_id>/overhead.csv` | Process and aggregate overhead samples. |
| `results/raw/<experiment_id>/<run_id>/query_latency.csv` | Query timing, status, sample count, and response bytes. |
| `results/raw/<experiment_id>/<run_id>/events.csv` | Workload event ground truth. |
| `results/raw/<experiment_id>/<run_id>/export_manifest.json` | Export status per raw metric selector. |
| `results/raw/<experiment_id>/<run_id>/run_summary.json`, `run_summary.csv` | Full per-run summary. |
| `results/processed/master_results.csv` | Appended master row for every run, including excluded runs. |
| `results/raw/<experiment_id>/<run_id>/apply_blocked.json` | Written when `apply_command` is present, recording that no stack change was made. |

`--results-root` can move the root, but the default is `ccto-research/results`. The runner writes raw, processed, and result data under `results/`; it does not write into original monitoring files.

## Safety invariants

- The runner does not apply configs to the live stack. `apply_command` is never executed. With `--allow-apply`, the runner writes `apply_blocked.json` with reason `runner does not modify the live stack`; without it, the reason is `--allow-apply not supplied`.
- The framework never uses `latest` while running staged configs. Staged collector configs are reviewed artifacts that record the Collector image tag `0.135.0`; any `latest` tag for a staged run is a blocker. Original `latest` tags in the observed Compose file remain untouched and unverified.
- `collector_config` is checked for file existence during validation. The runner does not copy, mount, reload, or activate it.
- Approval is required before integration. Any reload, file replacement, container restart, credential change, or network exposure change belongs to the proposed workflow in `integration_design.md` and must be approved before execution.
- The CCTO controller is implemented in `experiment/ccto.py` and exercised by `scripts/replay_ccto.py`. It is not wired into the live runner as an applied control loop, and its quality proxy is not experimentally validated.

## Current implementation limits

- `runner.py` reads storage path from top-level `vm_data_path` or falls back to `vm.data_path`; staged configs currently set `vm.data_path` to `null`, so storage deltas remain blank with note `vm_data_path not configured`.
- `workload.workdir` is resolved under the run directory and `workload.seed` is passed to `workload.py`; both are now consumed by the runner.
- `policy.*` keys are consumed by `scripts/replay_ccto.py` through `experiment/ccto.py`, not by the live runner.
- `apply_command` is accepted and warned about but intentionally never executed.
- `collector_config` is validated for existence but is not copied, mounted, reloaded, or applied by the runner.
- `run_plan` in `configurations/run_plan_template.json` and `notes` in baseline configs are documentation artifacts and are not consumed by `validation.py` or `runner.py`.
- Master cost and CloudWatch fields are emitted as empty placeholders; no pricing or CloudWatch collection is implemented.
- `configurations/ccto_sensitivity_grid.json` is a grid definition, not a runnable experiment config; `validate_config.py` should be applied to run configs only.
