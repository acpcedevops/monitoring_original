# CSV Schemas

**NO RESULTS UNTIL MEASURED.** These schemas define file structure only. No row values are provided.

## General rules

- Use UTF-8, comma-separated values, and one header row.
- Use RFC 3339 UTC timestamps ending in `Z`.
- Use Unix milliseconds for numeric timestamps.
- Use empty fields for unavailable values and set the verification or exclusion field explicitly.
- Use JSON strings for label maps and parameter maps.
- Do not write estimated values into measured-value columns.
- Every file must carry `experiment_id` and `run_id` where applicable.

## Raw sample schema

File pattern: `raw_sample_<experiment_id>_<run_id>.csv`

```text
experiment_id,run_id,target,metric_name,series_id,labels_json,timestamp_utc,timestamp_unix_ms,sample_value,scrape_interval_s,source_endpoint,verification_status,notes
```

| Field | Type or unit | Meaning |
|---|---|---|
| `experiment_id` | string | Study identifier |
| `run_id` | string | Run identifier |
| `target` | string | `node_exporter:9100` or `REMOTE_TARGET_HOST:9100` |
| `metric_name` | string | Metric name from raw export |
| `series_id` | string | Stable identifier for the label set |
| `labels_json` | JSON string | Raw label map |
| `timestamp_utc` | RFC 3339 UTC | Raw sample timestamp |
| `timestamp_unix_ms` | integer | Raw sample timestamp in milliseconds |
| `sample_value` | float or string | Raw sample value |
| `scrape_interval_s` | float | Configured interval for the run |
| `source_endpoint` | string | Raw export endpoint used |
| `verification_status` | string | `VERIFIED` or `NOT VERIFIED` |
| `notes` | string | Run-specific observations |

## Overhead schema

File pattern: `overhead_<experiment_id>_<run_id>.csv`

```text
experiment_id,run_id,observed_at_utc,observed_at_unix_ms,component,process_id,cpu_percent,rss_bytes,network_rx_bytes,network_tx_bytes,load_avg_1m,measurement_method,verification_status,notes
```

| Field | Type or unit | Meaning |
|---|---|---|
| `experiment_id` | string | Study identifier |
| `run_id` | string | Run identifier |
| `observed_at_utc` | RFC 3339 UTC | Observation timestamp |
| `observed_at_unix_ms` | integer | Observation timestamp in milliseconds |
| `component` | string | Collector, VM, Grafana, exporter, or workload component |
| `process_id` | string | PID, container ID, or `NOT VERIFIED` |
| `cpu_percent` | float | CPU use at observation time |
| `rss_bytes` | integer | Resident set size in bytes |
| `network_rx_bytes` | integer | Cumulative received bytes |
| `network_tx_bytes` | integer | Cumulative transmitted bytes |
| `load_avg_1m` | float | Host one-minute load average |
| `measurement_method` | string | Sampling source and command |
| `verification_status` | string | `VERIFIED` or `NOT VERIFIED` |
| `notes` | string | Run-specific observations |

## Query latency schema

File pattern: `query_latency_<experiment_id>_<run_id>.csv`

```text
experiment_id,run_id,query_id,query_text,query_start_utc,query_end_utc,query_duration_ms,window_start_utc,window_end_utc,step_s,response_status,samples_returned,response_bytes,verification_status,notes
```

| Field | Type or unit | Meaning |
|---|---|---|
| `experiment_id` | string | Study identifier |
| `run_id` | string | Run identifier |
| `query_id` | string | Unique query identifier |
| `query_text` | string | Exact query submitted |
| `query_start_utc` | RFC 3339 UTC | Request start |
| `query_end_utc` | RFC 3339 UTC | Response completion |
| `query_duration_ms` | float | Measured response duration |
| `window_start_utc` | RFC 3339 UTC | Query range start |
| `window_end_utc` | RFC 3339 UTC | Query range end |
| `step_s` | float | Query step, recorded but not used as cadence proof |
| `response_status` | integer or string | HTTP or API status |
| `samples_returned` | integer | Number of returned samples |
| `response_bytes` | integer | Response size in bytes |
| `verification_status` | string | `VERIFIED` or `NOT VERIFIED` |
| `notes` | string | Run-specific observations |

## Event schema

File pattern: `event_<experiment_id>_<run_id>.csv`

```text
experiment_id,run_id,event_id,event_type,start_utc,end_utc,severity,target,notes
```

| Field | Type or unit | Meaning |
|---|---|---|
| `experiment_id` | string | Study identifier |
| `run_id` | string | Run identifier |
| `event_id` | string | Unique event identifier |
| `event_type` | string | `idle`, `normal`, `cpu_spike`, `memory_pressure`, `disk_write`, `network_get`, or declared variant |
| `start_utc` | RFC 3339 UTC | Event start |
| `end_utc` | RFC 3339 UTC | Event end |
| `severity` | string | Declared severity label |
| `target` | string | Target affected by the event |
| `notes` | string | Event description and threshold context |

The template file is `datasets/ground_truth_template.csv`.

## Run summary schema

File pattern: `run_summary_<experiment_id>_<run_id>.csv`

```text
experiment_id,run_id,baseline_id,workload_type,target,run_order,seed,config_path,config_sha256,start_utc,end_utc,warmup_start_utc,warmup_end_utc,cooldown_start_utc,cooldown_end_utc,warmup_s,cooldown_s,configured_interval_s,effective_interval_s,expected_samples,observed_samples,missing_samples,duplicate_samples,storage_bytes_delta,monitoring_cpu_mean_percent,monitoring_rss_peak_bytes,monitoring_net_rx_bytes,monitoring_net_tx_bytes,query_latency_p50_ms,query_latency_p95_ms,query_latency_p99_ms,mae,rmse,event_recall,event_detection_delay_s,exclusion_reason,inclusion_status,notes
```

| Field | Type or unit | Meaning |
|---|---|---|
| `experiment_id` | string | Study identifier |
| `run_id` | string | Run identifier |
| `baseline_id` | string | B1 through B6 or CloudWatch option |
| `workload_type` | string | Workload name |
| `target` | string | Target under test |
| `run_order` | integer | Position in randomized order |
| `seed` | string | Random seed |
| `config_path` | string | Staged config path |
| `config_sha256` | string | Config checksum |
| `start_utc` | RFC 3339 UTC | Measured window start |
| `end_utc` | RFC 3339 UTC | Measured window end |
| `warmup_start_utc` | RFC 3339 UTC | Warmup start |
| `warmup_end_utc` | RFC 3339 UTC | Warmup end |
| `cooldown_start_utc` | RFC 3339 UTC | Cooldown start |
| `cooldown_end_utc` | RFC 3339 UTC | Cooldown end |
| `warmup_s` | float | Warmup duration |
| `cooldown_s` | float | Cooldown duration |
| `configured_interval_s` | float | Configured collection interval |
| `effective_interval_s` | float | Median raw timestamp delta |
| `expected_samples` | integer | Expected samples under declared boundary rule |
| `observed_samples` | integer | Raw samples observed |
| `missing_samples` | integer | Expected minus observed, after declared exclusions |
| `duplicate_samples` | integer | Repeated timestamps for the same series |
| `storage_bytes_delta` | integer | Storage bytes added during the run |
| `monitoring_cpu_mean_percent` | float | Mean monitoring CPU use |
| `monitoring_rss_peak_bytes` | integer | Peak monitoring RSS in bytes |
| `monitoring_net_rx_bytes` | integer | Monitoring received bytes |
| `monitoring_net_tx_bytes` | integer | Monitoring transmitted bytes |
| `query_latency_p50_ms` | float | Query latency 50th percentile |
| `query_latency_p95_ms` | float | Query latency 95th percentile |
| `query_latency_p99_ms` | float | Query latency 99th percentile |
| `mae` | float | Mean absolute error |
| `rmse` | float | Root mean squared error |
| `event_recall` | float | Fraction of declared events detected |
| `event_detection_delay_s` | float | Detection delay summary value |
| `exclusion_reason` | string | Reason for exclusion or empty |
| `inclusion_status` | string | `INCLUDED` or `EXCLUDED` |
| `notes` | string | Run-specific observations |

## Master results schema

File pattern: `master_results.csv`

```text
experiment_id,baseline_id,workload_type,target,repeat_index,run_id,start_utc,end_utc,effective_collection_interval_s,sample_count,missing_sample_rate,query_latency_p50_ms,query_latency_p95_ms,query_latency_p99_ms,monitoring_cpu_mean_percent,monitoring_rss_peak_bytes,monitoring_network_bytes,storage_bytes_per_hour_equivalent,mae,rmse,event_recall,event_detection_delay_s,cost_usd_per_hour,cloudwatch_region,cloudwatch_period_s,cloudwatch_resolution_s,pricing_assumption_id,verification_status,notes
```

| Field | Type or unit | Meaning |
|---|---|---|
| `experiment_id` | string | Study identifier |
| `baseline_id` | string | B1 through B6 or CloudWatch option |
| `workload_type` | string | Workload name |
| `target` | string | Target under test |
| `repeat_index` | integer | Repeat number within the combination |
| `run_id` | string | Source run identifier |
| `start_utc` | RFC 3339 UTC | Measured window start |
| `end_utc` | RFC 3339 UTC | Measured window end |
| `effective_collection_interval_s` | float | Median raw timestamp delta |
| `sample_count` | integer | Raw samples observed |
| `missing_sample_rate` | float | Missing samples divided by expected samples |
| `query_latency_p50_ms` | float | Query latency 50th percentile |
| `query_latency_p95_ms` | float | Query latency 95th percentile |
| `query_latency_p99_ms` | float | Query latency 99th percentile |
| `monitoring_cpu_mean_percent` | float | Mean monitoring CPU use |
| `monitoring_rss_peak_bytes` | integer | Peak monitoring RSS in bytes |
| `monitoring_network_bytes` | integer | Received plus transmitted monitoring bytes |
| `storage_bytes_per_hour_equivalent` | float | Measured storage delta normalized to one hour |
| `mae` | float | Mean absolute error |
| `rmse` | float | Root mean squared error |
| `event_recall` | float | Fraction of declared events detected |
| `event_detection_delay_s` | float | Detection delay summary value |
| `cost_usd_per_hour` | float | Cost only when pricing assumptions are verified |
| `cloudwatch_region` | string | Region for CloudWatch rows or empty |
| `cloudwatch_period_s` | float | CloudWatch period or empty |
| `cloudwatch_resolution_s` | float | CloudWatch storage resolution or empty |
| `pricing_assumption_id` | string | Reference to recorded pricing assumptions |
| `verification_status` | string | `VERIFIED` or `NOT VERIFIED` |
| `notes` | string | Run-specific observations |

## Placeholder rule

Templates may contain `{{PLACEHOLDER}}` markers before measurement. Generated data files must not contain placeholder markers unless the row is explicitly a template row and excluded from results.
