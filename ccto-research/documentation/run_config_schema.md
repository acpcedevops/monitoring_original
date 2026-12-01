# Run Configuration Schema

This document describes JSON keys used by `experiment/validation.py` and `experiment/runner.py`, including keys consumed indirectly through the worker modules. It describes code behavior only; it does not define an implemented CCTO controller.

`Required` means `validate_config` emits an error when the key is absent. `Optional` means absence is allowed and the listed code default applies. `Internal` means the key is inserted at runtime and should not be authored in JSON. Type annotations are inferred from code use; `validate_config` does not enforce most nested types.

## Validation summary

`validate_config` emits these errors:

- `missing field: <field>` for each missing required top-level field.
- `missing field: vm.base_url`.
- `configured_interval_s must be positive`.
- `workload.type must be one of cpu_spike, disk_write, idle, memory_pressure, network_get, normal`.
- `workload.duration_s must be positive`.
- `workload.execution must be local or external_command`.
- `raw_metrics must be a non-empty list`.
- `collector_config not found: <resolved path>`.
- `invalid apply_command: <exception>`.

`validate_config` emits these warnings:

- `external_command workload has no command; runner will exclude the run`.
- `apply_command is configured; runner requires --allow-apply and will not modify the stack by default`.

Unknown keys are ignored. Non-object values for `vm`, `workload`, `query_latency`, `overhead`, or `quality` can raise exceptions because the code calls mapping methods on them without a type check.

## Top-level keys

| Key | Type | Status | Default | Used by | Rules and behavior |
|---|---|---|---|---|---|
| `experiment_id` | string | Required | none | validation, environment report, runner summaries | Presence only; no format check. CLI `--experiment-id` replaces it before validation. |
| `baseline_id` | string | Required | none | runner summary, master row | Presence only; no allowed-value check. |
| `target` | string | Required | none; some runner paths use `""` or `"local"` as a fallback | environment preflight, runner, workload | Presence only; no format check. Replaces `{instance}` in `raw_metrics` and `query_latency.queries`; used in `up{instance="..."}` preflight and raw export labels. |
| `vm` | object | Required | none | validation, environment validation, runner client | Must contain `vm.base_url`; nested keys below. |
| `configured_interval_s` | number | Required | none | validation, raw sample stats, summaries | Must be int or float and `> 0`; stored as `configured_interval_s` in summary. |
| `workload` | object | Required | none | validation, runner, workload.py | Nested keys below. |
| `raw_metrics` | array of strings | Required | none | validation, runner export | Must be a non-empty list. Each entry is formatted with `format_query`, replacing `{instance}` with `target`. Element types are not validated. Export failure for any selector excludes the run. |
| `collector_config` | string or null | Optional | null or absent | validation | If truthy, resolved relative to `_config_path` parent and must exist. The runner never applies, copies, or reloads it. |
| `apply_command` | string | Optional | absent | validation, runner | Must be parseable by `shlex.split`; emits a warning. The runner never executes it and writes `apply_blocked.json`. `--allow-apply` only changes the recorded reason. |
| `warmup_s` | number | Optional | `0` | runner | Sleeps only when `> 0`; start and end UTC values are recorded in the summary. No validation. |
| `cooldown_s` | number | Optional | `0` | runner | Sleeps only when `> 0`; start and end UTC values are recorded in the summary. No validation. |
| `seed` | integer | Optional | `1` in runner; staged configs use `20261128` | runner, workload.py | Passed to `workload.py --seed` and written to the summary. No validation. `workload.seed` is not used for this. |
| `vm_data_path` | string or null | Optional | none | runner `du_size` | Used for storage byte deltas. If absent or null, storage delta stays blank with note `vm_data_path not configured`. Staged configs use `vm.data_path` instead, which is not consumed. |
| `run_order` | integer | Optional | `""` in summary | runner summary | CLI `--run-order` replaces it. No validation. |
| `repeat_index` | integer | Optional | `""` in master row; `1` in generated run ID | runner master row | CLI `--repeat-index` replaces it. No validation. |
| `run_id` | string | Internal or CLI | `RUN-<experiment_id>-<repeat_index>-<UTC_timestamp>` | runner, all artifacts | CLI `--run-id` replaces the generated value. Written into `config_snapshot.json`. |
| `_config_path` | string | Internal | resolved absolute path passed to `--config` | validation, runner | Injected by `load_config`; overwrites any authored value. Used for config checksum, relative `collector_config`, results root, and `config_path`. |

## `vm` keys

| Key | Type | Status | Default | Used by | Rules and behavior |
|---|---|---|---|---|---|
| `vm.base_url` | string | Required inside `vm` | `http://localhost:8428` in `validate_environment`; no default in runner | validation, environment validation, runner client | `validate_config` error if absent. No URL syntax check. Runner strips trailing `/` and uses `/health`, `/api/v1/query`, `/api/v1/query_range`, `/api/v1/export`, and `/metrics`. |
| `vm.timeout_s` | number | Optional | `15` | validation, environment validation, runner client | Converted to float. No range validation. Used for HTTP timeouts. |
| `vm.grafana_url` | string | Optional | `http://localhost:3000` | environment validation | Passed to Grafana health check. No URL syntax check. |
| `vm.data_path` | string or null | Optional | `null` in staged configs | none of validation.py or runner.py | Present in all staged JSON configs but not consumed. It does not satisfy the runner's top-level `vm_data_path`. |

## `workload` keys

| Key | Type | Status | Default | Used by | Rules and behavior |
|---|---|---|---|---|---|
| `workload.type` | string | Required by validation | none | validation, runner, workload.py | Must be one of `idle`, `normal`, `cpu_spike`, `memory_pressure`, `disk_write`, `network_get`. `workload.py` applies the same choice set. |
| `workload.execution` | string | Required by validation | `local` in runner fallback | validation, runner | Must be `local` or `external_command`. With `local`, the runner invokes `experiment/workload.py`. With `external_command`, the runner substitutes placeholders and splits the command with `shlex.split`. |
| `workload.duration_s` | number | Required | none | validation, runner, workload.py | Must be int or float and `> 0`. CLI `--duration` replaces it. Workload subprocess timeout is `duration_s + 120` seconds. |
| `workload.intensity` | number | Optional | `0.6` | runner, workload.py | `validate_config` does not check it; `workload.py` requires `0.0 <= intensity <= 1.0`. |
| `workload.threads` | integer | Optional | `2` | runner, workload.py | No config validation; `workload.py` requires `1 <= threads <= 64`. |
| `workload.memory_mb` | integer | Optional | `128` | runner, workload.py | No config validation; `workload.py` requires `1 <= memory_mb <= 4096`. |
| `workload.file_size_mb` | integer | Optional | `128` | runner, workload.py | No config validation; `workload.py` requires `1 <= file_size_mb <= 4096`. |
| `workload.url` | string | Optional | `http://127.0.0.1:9100/metrics` | runner, workload.py | Used only by `network_get`. `workload.py` requires `http` or `https`. Non-loopback hosts require `workload.allow_external_url`. |
| `workload.rate` | number | Optional | `2.0` | runner, workload.py | Used only by `network_get`; request interval is `1 / max(0.01, rate)`. No config validation. |
| `workload.keep_file` | boolean | Optional | `false` | runner, workload.py | Truthy value appends `--keep-file`. Used only by `disk_write`. |
| `workload.allow_external_url` | boolean | Optional | `false` | runner, workload.py | Truthy value appends `--allow-external-url`. Required by `workload.py` for non-loopback URL hosts. |
| `workload.command` | string | Optional | `""` | validation, runner external branch | If `execution` is `external_command` and this is absent or falsy, validation emits a warning. Runner substitutes `{experiment_id}`, `{run_id}`, `{events_file}`, `{duration}`, and `{target}`, then calls `shlex.split`. `validate_config` does not check this command's quoting. |
| `workload.workdir` | string | Optional | `tmp` in staged configs; runner passes `<run_dir>/tmp` | none of validation.py or runner.py | Present in all staged configs but ignored by the runner. |
| `workload.seed` | integer | Optional | `20261128` in staged configs; `1` in workload.py | none of validation.py or runner.py | Present in all staged configs but ignored by the runner; top-level `seed` is passed instead. |

## `query_latency` keys

`query_latency` itself is Optional with default `{}`. No keys in this object are checked by `validate_config`.

| Key | Type | Status | Default | Used by | Rules and behavior |
|---|---|---|---|---|---|
| `query_latency.interval_s` | number | Optional | `10` | runner `QuerySampler` | Converted to float and clamped to at least `1.0`. Controls delay between query batches. |
| `query_latency.window_s` | number | Optional | `60` | runner `QuerySampler` | Converted to float; range start is `now - window_s`. No validation. |
| `query_latency.step_s` | number | Optional | `15` | runner `QuerySampler` | Converted to float and passed to `/api/v1/query_range`. Recorded as `step_s`; not used as cadence evidence. |
| `query_latency.queries` | array of strings | Optional | `[]` | runner `QuerySampler` | Each query replaces `{instance}` with `target` before submission. The unformatted query is recorded as `query_text`. Empty list produces no query latency rows. Query syntax is not validated. |

## `overhead` keys

`overhead` itself is Optional with default `{}`. No keys in this object are checked by `validate_config`.

| Key | Type | Status | Default | Used by | Rules and behavior |
|---|---|---|---|---|---|
| `overhead.sample_interval_s` | number | Optional | `5` | runner `OverheadThread`, `OverheadSampler` | `OverheadSampler` clamps to at least `0.5` seconds. No validation. |
| `overhead.process_names` | array of strings | Optional | `["otelcol-contrib", "victoria-metrics-prod", "grafana", "node_exporter"]` | environment validation, runner `OverheadThread` | Matched as substrings of `/proc/<pid>/comm` and `/proc/<pid>/cmdline`. No validation; empty list yields no matched processes. |

## `quality` keys

`quality` itself is Optional with default `{}`. No keys in this object are checked by `validate_config`.

| Key | Type | Status | Default | Used by | Rules and behavior |
|---|---|---|---|---|---|
| `quality.reference_run` | string or null | Optional | `null` | runner quality stage | CLI `--reference-run` replaces it. `.json` is read with `read_json`; `.csv` is read with `csv.DictReader`. Path existence and row shape are not validated. MAE and RMSE are computed only when a path and candidate samples exist. |
| `quality.reference_metric` | string | Optional | `""` in runner; `cpu_utilization` in staged configs | runner quality stage | First tries series key `(reference_metric, "")`, then falls back to rows where `metric_name` equals this value. No validation. |
| `quality.event_metric` | string | Optional | `cpu_utilization` | runner event detection | Filters samples passed to `detection_intervals`. No validation. |
| `quality.event_operator` | string | Optional | `>=` | runner event detection | Exact supported values are `>=`, `>`, `<=`, and `<`. Any other value follows the final `<` branch in `detection_intervals`. No validation. |
| `quality.event_threshold` | number | Optional | `80.0` | runner event detection | Converted to float and compared against `event_metric` values. No validation. |
| `quality.event_types` | array of strings | Optional | `["cpu_spike"]` | runner event detection | Converted to a set; events whose `event_type` is in the set are eligible. No validation. |
| `quality.min_event_duration_s` | number | Optional | `0` | runner event detection | Converted to float; detections shorter than this are discarded. No validation. |
| `quality.event_match_window_s` | number | Optional | `30.0` | runner event detection | Converted to float; widens the end side of event matching. No validation. |
| `quality.tolerance_ms` | number | Optional | `15000` | runner reconstruction error | Converted to float; maximum timestamp alignment tolerance. No validation. |

## `policy` keys

`policy` appears in `configurations/ccto_default.json` but is not read by `validation.py` or `runner.py`. The types and values below are the staged JSON values only; they are not enforced and have no runtime effect in Phase 1.

| Key | Type | Status | Staged value | Used by | Rules and behavior |
|---|---|---|---|---|---|
| `policy` | object | Optional | present in `ccto_default.json` only | none | Unknown to validation and runner. |
| `policy.enabled` | boolean | Optional | `true` | none | No validation or runtime use. |
| `policy.min_interval_s` | number | Optional | `5` | none | No validation or runtime use. |
| `policy.max_interval_s` | number | Optional | `30` | none | No validation or runtime use. |
| `policy.cost_budget_samples_per_hour` | number | Optional | `720` | none | No validation or runtime use. |
| `policy.quality_min_event_recall` | number | Optional | `0.9` | none | No validation or runtime use. |
| `policy.quality_min_mae` | number or null | Optional | `null` | none | No validation or runtime use. |
| `policy.hysteresis_margin` | number | Optional | `0.1` | none | No validation or runtime use. |
| `policy.dwell_s` | number | Optional | `300` | none | No validation or runtime use. |
| `policy.rollback_window_s` | number | Optional | `600` | none | No validation or runtime use. |

## Present in staged configs but not consumed

| Key | Type | Where present | Code behavior |
|---|---|---|---|
| `notes` | string | `b1_node_exporter_5s.json`, `b6_vm_native_aggregation.json` | Ignored by validation.py and runner.py. |
| `run_plan` | object | `run_plan_template.json` | Ignored by validation.py and runner.py. `prepare_run_plan.py` uses CLI arguments instead. |
| `run_plan.repeats_per_combination` | number | `run_plan_template.json`, value `5` | Ignored. |
| `run_plan.randomize_order` | boolean | `run_plan_template.json`, value `true` | Ignored. |
| `run_plan.order_seed` | number | `run_plan_template.json`, value `20261128` | Ignored. |
| `run_plan.interleave_baselines` | boolean | `run_plan_template.json`, value `true` | Ignored. |
| `run_plan.targets` | array of strings | `run_plan_template.json` | Ignored. |
| `run_plan.baseline_ids` | array of strings | `run_plan_template.json` | Ignored. |
| `run_plan.workload_types` | array of strings | `run_plan_template.json` | Ignored. |
| `run_plan.status` | string | `run_plan_template.json`, value `TEMPLATE` | Ignored. |

## CLI overrides and generated values

| CLI option | Effect on config |
|---|---|
| `--experiment-id` | Replaces `experiment_id` before validation. |
| `--run-id` | Replaces generated `run_id`. |
| `--repeat-index` | Replaces `repeat_index`. |
| `--run-order` | Replaces `run_order`. |
| `--duration` | Replaces `workload.duration_s`. |
| `--reference-run` | Replaces `quality.reference_run`. |
| `--results-root` | Replaces default results root of `<config_parent>/../results`. |
| `--dry-run` | Writes environment validation and an `EXCLUDED` summary; no workload, query, overhead, or export run. |
| `--allow-apply` | Does not enable execution; only changes the reason recorded in `apply_blocked.json`. |
