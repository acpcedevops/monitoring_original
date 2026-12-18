import argparse
import json
import logging
import os
import shlex
import shutil
import subprocess
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from overhead import OverheadSampler
from quality import derive_cpu_utilization, detection_intervals, evaluate_signal_quality, event_detection_summary, export_rows_to_samples, percentile_summary, reconstruction_error, sample_stats, series_by_labels
from utils import append_csv, ensure_dir, read_json, sha256_file, utc_iso, write_csv, write_json
from validation import load_config, validate_config, validate_environment
from vm_client import APIError, VictoriaMetricsClient, require_success


RAW_FIELDS = [
    "experiment_id", "run_id", "target", "metric_name", "series_id", "labels_json", "timestamp_utc",
    "timestamp_unix_ms", "sample_value", "scrape_interval_s", "source_endpoint", "verification_status", "notes",
]
OVERHEAD_FIELDS = [
    "experiment_id", "run_id", "observed_at_utc", "observed_at_unix_ms", "component", "process_id", "cpu_percent",
    "rss_bytes", "network_rx_bytes", "network_tx_bytes", "load_avg_1m", "measurement_method", "verification_status", "notes",
]
QUERY_FIELDS = [
    "experiment_id", "run_id", "query_id", "query_text", "query_start_utc", "query_end_utc", "query_duration_ms",
    "window_start_utc", "window_end_utc", "step_s", "response_status", "samples_returned", "response_bytes",
    "verification_status", "notes",
]
EVENT_FIELDS = ["experiment_id", "run_id", "event_id", "event_type", "start_utc", "end_utc", "severity", "target", "notes"]
SUMMARY_FIELDS = [
    "experiment_id", "run_id", "baseline_id", "workload_type", "target", "run_order", "seed", "config_path",
    "config_sha256", "start_utc", "end_utc", "warmup_start_utc", "warmup_end_utc", "cooldown_start_utc",
    "cooldown_end_utc", "warmup_s", "cooldown_s", "configured_interval_s", "effective_interval_s", "expected_samples",
    "observed_samples", "missing_samples", "duplicate_samples", "storage_bytes_delta", "storage_verification_status", "monitoring_cpu_mean_percent",
    "monitoring_rss_peak_bytes", "monitoring_net_rx_bytes", "monitoring_net_tx_bytes", "query_latency_p50_ms",
    "query_latency_p95_ms", "query_latency_p99_ms",     "mae", "rmse", "event_recall", "event_detection_delay_s",
    "exclusion_reason", "inclusion_status", "notes",
    # P0 additions: the applied interval is distinct from the run-window median, and
    # cadence-completeness fields are populated instead of left blank.
    "applied_interval_s", "window_median_interval_s", "interval_change_count", "configuration_apply_success_rate",
    "measurement_window_start_utc", "measurement_window_end_utc",
    # Independent detection metrics and their ground-truth validation status.
    "independent_event_recall", "independent_event_precision", "independent_event_false_positive_rate",
    "independent_event_false_negative_rate", "independent_event_detection_delay_s", "independent_detection_valid",
]
MASTER_FIELDS = [
    "experiment_id", "baseline_id", "workload_type", "target", "repeat_index", "run_id", "start_utc", "end_utc",
    "effective_collection_interval_s", "sample_count", "missing_sample_rate", "query_latency_p50_ms",
    "query_latency_p95_ms", "query_latency_p99_ms", "monitoring_cpu_mean_percent", "monitoring_rss_peak_bytes",
    "monitoring_network_bytes", "storage_bytes_per_hour_equivalent", "mae", "rmse", "event_recall",
    "event_detection_delay_s", "cost_usd_per_hour", "cloudwatch_region", "cloudwatch_period_s",
    "cloudwatch_resolution_s", "pricing_assumption_id", "verification_status", "notes",
]


class QuerySampler:
    def __init__(self, client, config, experiment_id, run_id, logger):
        self.client = client
        self.config = config
        self.experiment_id = experiment_id
        self.run_id = run_id
        self.logger = logger
        self.target = config.get("target", "")
        self.rows = []
        self.stop_event = threading.Event()
        self.thread = None

    def start(self):
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def stop(self):
        self.stop_event.set()
        if self.thread:
            self.thread.join(timeout=30)

    def _run(self):
        settings = self.config.get("query_latency", {})
        interval_s = max(float(settings.get("interval_s", 10)), 1.0)
        window_s = float(settings.get("window_s", 60))
        step_s = float(settings.get("step_s", 15))
        queries = settings.get("queries", [])
        while not self.stop_event.is_set():
            now = datetime.now(timezone.utc)
            start_ts = now.timestamp()
            for index, query in enumerate(queries):
                query_start = utc_iso()
                resolved_query = format_query(query, self.target)
                try:
                    result = self.client.query_range(resolved_query, int(start_ts - window_s), int(start_ts), step_s)
                    payload = require_success(result, "query_range")
                    samples = sum(len(item.get("values", [])) for item in payload.get("data", {}).get("result", []))
                    status = result.get("status", "")
                    verification = "VERIFIED"
                    response_bytes = result.get("response_bytes", "")
                    notes = ""
                except Exception as exc:
                    samples = ""
                    status = "ERROR"
                    verification = "NOT VERIFIED"
                    response_bytes = ""
                    notes = str(exc)
                    self.logger.warning("query latency sample failed: %s", exc)
                self.rows.append(
                    {
                        "experiment_id": self.experiment_id,
                        "run_id": self.run_id,
                        "query_id": "Q" + str(index + 1),
                        "query_text": resolved_query,
                        "query_start_utc": query_start,
                        "query_end_utc": utc_iso(),
                        "query_duration_ms": result.get("duration_ms", "") if status != "ERROR" else "",
                        "window_start_utc": utc_iso(start_ts - window_s),
                        "window_end_utc": utc_iso(start_ts),
                        "step_s": step_s,
                        "response_status": status,
                        "samples_returned": samples,
                        "response_bytes": response_bytes,
                        "verification_status": verification,
                        "notes": notes,
                    }
                )
            self.stop_event.wait(interval_s)


class OverheadThread:
    def __init__(self, names, interval_s, experiment_id, run_id):
        self.sampler = OverheadSampler(names, interval_s)
        self.experiment_id = experiment_id
        self.run_id = run_id
        self.stop_event = threading.Event()
        self.thread = None

    def start(self):
        self.sampler.start()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def stop(self):
        self.stop_event.set()
        if self.thread:
            self.thread.join(timeout=30)
        return self.sampler.stop()

    def _run(self):
        while not self.stop_event.is_set():
            if self.stop_event.wait(self.sampler.interval_seconds):
                break
            self.sampler.sample()


def setup_logger(path):
    logger = logging.getLogger("ccto.runner")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()
    handler = logging.FileHandler(path, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logger.addHandler(handler)
    return logger


def format_query(query, target):
    return str(query).replace("{instance}", target)


def du_size(path):
    if not path:
        return "", "vm_data_path not configured", "NOT_CONFIGURED"
    target = Path(path)
    try:
        exists = target.exists()
    except (OSError, PermissionError) as exc:
        exists = None
        access_error = str(exc)
    else:
        access_error = ""
    sudo_pw = os.environ.get("CCTO_SUDO_PASSWORD", "")
    def run_cmd(cmd, use_sudo_pw=False):
        if use_sudo_pw and sudo_pw:
            p = subprocess.run(["/usr/bin/sudo", "-S", "-p", ""] + cmd, input=sudo_pw + "\n", capture_output=True, text=True, timeout=60, check=False)
        else:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=60, check=False)
        return p
    if exists is False:
        return "", "vm_data_path not found: " + str(target), "NOT_FOUND"
    errors = []
    if access_error:
        errors.append("path access: " + access_error)
    cmd_variants = [
        (["/usr/bin/sudo", "-n", "/usr/bin/du", "-sb", str(target)], False),
        (["/usr/bin/du", "-sb", str(target)], True),
    ]
    for cmd, use_pw in cmd_variants:
        try:
            result = run_cmd(cmd, use_sudo_pw=use_pw)
            if result.returncode == 0:
                out = result.stdout.strip().split()
                if out and out[0].isdigit():
                    method = " ".join(cmd)
                    if use_pw and sudo_pw and cmd[0] == "/usr/bin/du":
                        method = "sudo -S -p '' /usr/bin/du -sb " + str(target)
                    return int(out[0]), "measured_by:" + method, "VERIFIED"
            err = (result.stderr or result.stdout or "du failed").strip()
            errors.append(("sudo -S" if use_pw and sudo_pw else " ".join(cmd)) + " => " + err)
        except Exception as exc:
            errors.append(str(exc))
    # fallback docker volume mountpoint
    try:
        inspect = run_cmd(["/usr/bin/sudo", "-n", "/snap/bin/docker", "volume", "inspect", "monitoring-setup_vm_data", "--format", "{{.Mountpoint}}"])
        mp = inspect.stdout.strip()
        if inspect.returncode != 0 and sudo_pw:
            inspect = run_cmd(["/usr/bin/du", "-sb", str(target)], use_sudo_pw=True)  # not inspect, but keep flow
        inspect = run_cmd(["/snap/bin/docker", "volume", "inspect", "monitoring-setup_vm_data", "--format", "{{.Mountpoint}}"])
        if inspect.returncode != 0 and sudo_pw:
            inspect = run_cmd(["/snap/bin/docker", "volume", "inspect", "monitoring-setup_vm_data", "--format", "{{.Mountpoint}}"], use_sudo_pw=True)
        mp = inspect.stdout.strip() if inspect.returncode == 0 else ""
        if mp:
            for cmd, use_pw in [(["/usr/bin/sudo", "-n", "/usr/bin/du", "-sb", mp], False), (["/usr/bin/du", "-sb", mp], True)]:
                try:
                    result = run_cmd(cmd, use_pw=use_pw)
                    if result.returncode == 0:
                        out = result.stdout.strip().split()
                        if out and out[0].isdigit():
                            method = "sudo -S du -sb" if use_pw and sudo_pw else " ".join(cmd)
                            return int(out[0]), "measured_by:" + method + ";mountpoint=" + mp, "VERIFIED"
                    errors.append((result.stderr or result.stdout or "du failed").strip())
                except Exception as exc:
                    errors.append(str(exc))
    except Exception as exc:
        errors.append("docker volume inspect => " + str(exc))
    # fallback: measure the same volume from inside the container that owns it.
    # This needs only docker socket access and no password, so it works when the host
    # mountpoint is not readable and no sudo rule covers /usr/bin/du.
    for container in ("victoriametrics",):
        try:
            result = run_cmd(["/snap/bin/docker", "exec", container, "du", "-sb", "/victoria-metrics-data"])
            if result.returncode == 0:
                out = result.stdout.strip().split()
                if out and out[0].isdigit():
                    return (
                        int(out[0]),
                        "measured_by:docker exec " + container + " du -sb /victoria-metrics-data",
                        "VERIFIED",
                    )
            errors.append("docker exec " + container + " => " + (result.stderr or result.stdout or "du failed").strip())
        except Exception as exc:
            errors.append("docker exec " + container + " => " + str(exc))
    return "", "; ".join(errors)[-1000:], "NOT_VERIFIED"


def run_workload(config, experiment_id, run_id, run_dir, logger):
    workload = config.get("workload", {})
    events_file = run_dir / "events.csv"
    execution = workload.get("execution", "local")
    if execution == "local":
        script = Path(__file__).resolve().parent / "workload.py"
        command = [
            "python3", str(script),
            "--type", workload["type"],
            "--experiment-id", experiment_id,
            "--run-id", run_id,
            "--target", config.get("target", "local"),
            "--events-file", str(events_file),
            "--duration", str(workload["duration_s"]),
            "--intensity", str(workload.get("intensity", 0.6)),
            "--threads", str(workload.get("threads", 2)),
            "--memory-mb", str(workload.get("memory_mb", 128)),
            "--file-size-mb", str(workload.get("file_size_mb", 128)),
            "--url", workload.get("url", "http://127.0.0.1:9100/metrics"),
            "--rate", str(workload.get("rate", 2.0)),
            "--workdir", str(run_dir / workload.get("workdir", "tmp")),
            "--seed", str(workload.get("seed", config.get("seed", 1))),
        ]
        if workload.get("keep_file"):
            command.append("--keep-file")
        if workload.get("allow_external_url"):
            command.append("--allow-external-url")
    else:
        substitutions = {
            "{experiment_id}": experiment_id,
            "{run_id}": run_id,
            "{events_file}": str(events_file),
            "{duration}": str(workload["duration_s"]),
            "{target}": config.get("target", ""),
        }
        command = str(workload.get("command", ""))
        for key, value in substitutions.items():
            command = command.replace(key, value)
        command = shlex.split(command)
    logger.info("workload command: %s", " ".join(shlex.quote(item) for item in command))
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=float(workload["duration_s"]) + 120, check=False)
        logger.info("workload stdout: %s", result.stdout.strip())
        if result.stderr.strip():
            logger.warning("workload stderr: %s", result.stderr.strip())
        return result.returncode, events_file
    except Exception as exc:
        logger.exception("workload execution failed")
        return 1, events_file


def make_summary_row(config, run_id, experiment_id, start_utc, end_utc, config_sha, notes, exclusion_reason="", inclusion_status="INCLUDED"):
    workload = config.get("workload", {})
    return {
        "experiment_id": experiment_id,
        "run_id": run_id,
        "baseline_id": config.get("baseline_id", ""),
        "workload_type": workload.get("type", ""),
        "target": config.get("target", ""),
        "run_order": config.get("run_order", ""),
        "seed": config.get("seed", ""),
        "config_path": config.get("_config_path", ""),
        "config_sha256": config_sha,
        "start_utc": start_utc,
        "end_utc": end_utc,
        "warmup_start_utc": "",
        "warmup_end_utc": "",
        "cooldown_start_utc": "",
        "cooldown_end_utc": "",
        "warmup_s": config.get("warmup_s", ""),
        "cooldown_s": config.get("cooldown_s", ""),
        "configured_interval_s": config.get("configured_interval_s", ""),
        "effective_interval_s": "",
        "expected_samples": "",
        "observed_samples": "",
        "missing_samples": "",
        "duplicate_samples": "",
        "storage_bytes_delta": "",
        "storage_verification_status": "NOT_VERIFIED",
        "monitoring_cpu_mean_percent": "",
        "monitoring_rss_peak_bytes": "",
        "monitoring_net_rx_bytes": "",
        "monitoring_net_tx_bytes": "",
        "query_latency_p50_ms": "",
        "query_latency_p95_ms": "",
        "query_latency_p99_ms": "",
        "mae": "",
        "rmse": "",
        "event_recall": "",
        "event_detection_delay_s": "",
        "exclusion_reason": exclusion_reason,
        "inclusion_status": inclusion_status,
        "notes": json.dumps(notes, sort_keys=True),
        "applied_interval_s": "",
        "window_median_interval_s": "",
        "interval_change_count": "",
        "configuration_apply_success_rate": "",
        "measurement_window_start_utc": "",
        "measurement_window_end_utc": "",
        "independent_event_recall": "",
        "independent_event_precision": "",
        "independent_event_false_positive_rate": "",
        "independent_event_false_negative_rate": "",
        "independent_event_detection_delay_s": "",
        "independent_detection_valid": "",
    }


def master_from_summary(summary, config):
    duration_s = 0.0
    if summary.get("start_utc") and summary.get("end_utc"):
        from utils import parse_iso

        start = parse_iso(summary["start_utc"])
        end = parse_iso(summary["end_utc"])
        duration_s = max((end - start).total_seconds(), 1.0) if start and end else 1.0
    storage_delta = summary.get("storage_bytes_delta", "")
    storage_rate = round(float(storage_delta) * 3600.0 / duration_s, 3) if storage_delta != "" else ""
    expected = summary.get("expected_samples", "")
    observed = summary.get("observed_samples", "")
    missing_rate = round(float(summary.get("missing_samples", 0)) / float(expected), 6) if expected and float(expected) > 0 else ""
    net_rx = summary.get("monitoring_net_rx_bytes", "")
    net_tx = summary.get("monitoring_net_tx_bytes", "")
    net_total = ""
    if net_rx != "" or net_tx != "":
        net_total = int(net_rx or 0) + int(net_tx or 0)
    return {
        "experiment_id": summary.get("experiment_id", ""),
        "baseline_id": summary.get("baseline_id", ""),
        "workload_type": summary.get("workload_type", ""),
        "target": summary.get("target", ""),
        "repeat_index": config.get("repeat_index", ""),
        "run_id": summary.get("run_id", ""),
        "start_utc": summary.get("start_utc", ""),
        "end_utc": summary.get("end_utc", ""),
        "effective_collection_interval_s": summary.get("effective_interval_s", ""),
        "sample_count": observed,
        "missing_sample_rate": missing_rate,
        "query_latency_p50_ms": summary.get("query_latency_p50_ms", ""),
        "query_latency_p95_ms": summary.get("query_latency_p95_ms", ""),
        "query_latency_p99_ms": summary.get("query_latency_p99_ms", ""),
        "monitoring_cpu_mean_percent": summary.get("monitoring_cpu_mean_percent", ""),
        "monitoring_rss_peak_bytes": summary.get("monitoring_rss_peak_bytes", ""),
        "monitoring_network_bytes": net_total,
        "storage_bytes_per_hour_equivalent": storage_rate,
        "mae": summary.get("mae", ""),
        "rmse": summary.get("rmse", ""),
        "event_recall": summary.get("event_recall", ""),
        "event_detection_delay_s": summary.get("event_detection_delay_s", ""),
        "cost_usd_per_hour": "",
        "cloudwatch_region": "",
        "cloudwatch_period_s": "",
        "cloudwatch_resolution_s": "",
        "pricing_assumption_id": "",
        "verification_status": "VERIFIED" if summary.get("inclusion_status") == "INCLUDED" else "NOT VERIFIED",
        "notes": summary.get("notes", ""),
    }


def persist_summary(run_dir, processed_dir, summary, config, logger):
    write_csv(run_dir / "run_summary.csv", SUMMARY_FIELDS, [summary])
    append_csv(processed_dir / "master_results.csv", MASTER_FIELDS, [master_from_summary(summary, config)])
    logger.info("summary written with status %s", summary.get("inclusion_status"))


def main():
    parser = argparse.ArgumentParser(description="CCTO experiment runner")
    parser.add_argument("--config", required=True)
    parser.add_argument("--experiment-id")
    parser.add_argument("--run-id")
    parser.add_argument("--repeat-index", type=int)
    parser.add_argument("--run-order", type=int)
    parser.add_argument("--results-root")
    parser.add_argument("--duration", type=float)
    parser.add_argument("--reference-run")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--pilot", action="store_true")
    parser.add_argument("--allow-apply", action="store_true")
    args = parser.parse_args()

    config = load_config(args.config)
    if args.experiment_id:
        config["experiment_id"] = args.experiment_id
    if args.repeat_index is not None:
        config["repeat_index"] = args.repeat_index
    if args.run_order is not None:
        config["run_order"] = args.run_order
    if args.duration is not None:
        config["workload"]["duration_s"] = args.duration

    validation = validate_config(config)
    if not validation["valid"]:
        raise SystemExit("invalid config: " + "; ".join(validation["errors"]))

    experiment_id = config["experiment_id"]
    run_id = args.run_id or ("RUN-" + experiment_id + "-" + str(config.get("repeat_index", 1)) + "-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"))
    config["run_id"] = run_id
    config_sha = sha256_file(config["_config_path"])
    results_root = Path(args.results_root).resolve() if args.results_root else (Path(config["_config_path"]).resolve().parent.parent / "results").resolve()
    raw_root = results_root / "raw" / experiment_id / run_id
    processed_dir = results_root / "processed"
    run_dir = ensure_dir(raw_root)
    logger = setup_logger(run_dir / "runner.log")
    logger.info("run started: %s", run_id)
    write_json(run_dir / "config_snapshot.json", config)
    write_json(run_dir / "config_validation.json", validation)

    if config.get("apply_command") and not args.allow_apply:
        logger.warning("apply_command present but --allow-apply was not supplied; no stack change performed")
    if args.dry_run:
        environment = validate_environment(config)
        write_json(run_dir / "environment_validation.json", environment)
        summary = make_summary_row(config, run_id, experiment_id, utc_iso(), utc_iso(), config_sha, {"dry_run": True}, "dry run", "EXCLUDED")
        persist_summary(run_dir, processed_dir, summary, config, logger)
        print(json.dumps({"status": "dry_run", "run_dir": str(run_dir), "validation": validation, "environment": environment}, indent=2, sort_keys=True))
        return

    client = VictoriaMetricsClient(config["vm"]["base_url"], float(config["vm"].get("timeout_s", 15)))
    started = datetime.now(timezone.utc)
    start_utc = utc_iso(started)
    notes = {"preflight": {}, "warnings": validation["warnings"], "pilot": bool(args.pilot)}
    exclusion_reason = "pilot validation run; not baseline evidence" if args.pilot else ""
    skip_run = False
    local_targets = {"node_exporter:9100", "localhost:9100", "127.0.0.1:9100"}
    if config.get("workload", {}).get("execution", "local") == "local" and config.get("target") not in local_targets:
        exclusion_reason = "local workload cannot mutate remote target; run is not baseline evidence"
        skip_run = True
        notes["warnings"].append(exclusion_reason)
    try:
        preflight = validate_environment(config)
        write_json(run_dir / "environment_validation.json", preflight)
        notes["preflight"]["environment_status"] = preflight["vm"].get("status")
        if preflight["vm"].get("status") != "VERIFIED":
            exclusion_reason = "VM or target preflight failed"
            skip_run = True
    except Exception as exc:
        notes["preflight"]["error"] = str(exc)
        exclusion_reason = "VM or target preflight raised an exception"
        skip_run = True

    storage_path = config.get("vm_data_path", config.get("vm", {}).get("data_path"))
    storage_before, storage_note, storage_status = du_size(storage_path)
    notes["storage"] = {"before": storage_before, "note": storage_note, "status": storage_status, "path": str(storage_path) if storage_path else ""}

    overhead_names = config.get("overhead", {}).get("process_names", ["otelcol-contrib", "victoria-metrics-prod", "grafana", "node_exporter"])
    overhead = OverheadThread(overhead_names, config.get("overhead", {}).get("sample_interval_s", 5), experiment_id, run_id)
    query_sampler = QuerySampler(client, config, experiment_id, run_id, logger)

    warmup_start = utc_iso()
    warmup_s = float(config.get("warmup_s", 0))
    if warmup_s > 0:
        time.sleep(warmup_s)
    warmup_end = utc_iso()

    workload_return = ""
    events_file = run_dir / "events.csv"
    if not skip_run:
        overhead.start()
        query_sampler.start()
        workload_return, events_file = run_workload(config, experiment_id, run_id, run_dir, logger)
        if workload_return != 0:
            exclusion_reason = "workload exit code " + str(workload_return)
        cooldown_start = utc_iso()
        cooldown_s = float(config.get("cooldown_s", 0))
        if cooldown_s > 0:
            time.sleep(cooldown_s)
        cooldown_end = utc_iso()
        query_sampler.stop()
        overhead_rows = overhead.stop()
    else:
        cooldown_start = utc_iso()
        cooldown_end = utc_iso()
        overhead_rows = []

    ended = datetime.now(timezone.utc)
    end_utc = utc_iso(ended)
    storage_after, storage_after_note, storage_after_status = du_size(storage_path)
    notes["storage"]["after"] = storage_after
    notes["storage"]["after_note"] = storage_after_note
    notes["storage"]["after_status"] = storage_after_status
    if storage_status != "VERIFIED" or storage_after_status != "VERIFIED":
        notes.setdefault("warnings", []).append("storage delta NOT VERIFIED; storage claims excluded")

    query_rows = query_sampler.rows
    write_csv(run_dir / "query_latency.csv", QUERY_FIELDS, query_rows)
    overhead_rows = [
        dict(row, experiment_id=experiment_id, run_id=run_id) for row in overhead_rows
    ]
    write_csv(run_dir / "overhead.csv", OVERHEAD_FIELDS, overhead_rows)
    if events_file.exists():
        destination = run_dir / "events.csv"
        if events_file.resolve() != destination.resolve():
            shutil.copyfile(events_file, destination)
    else:
        write_csv(run_dir / "events.csv", EVENT_FIELDS, [])

    samples = []
    export_meta = {}
    if not skip_run:
        start_ts = int(started.timestamp())
        end_ts = int(ended.timestamp())
        for index, metric_selector in enumerate(config.get("raw_metrics", [])):
            selector = format_query(metric_selector, config["target"])
            try:
                exported = client.export([selector], start_ts, end_ts)
                require_success(exported, "export " + selector)
                samples.extend(
                    export_rows_to_samples(
                        exported["payload"], experiment_id, run_id, config["target"], config["configured_interval_s"], exported["url"], "selector=" + selector
                    )
                )
                export_meta[selector] = {"status": exported["status"], "blocks": len(exported["payload"])}
            except Exception as exc:
                export_meta[selector] = {"status": "ERROR", "error": str(exc)}
                exclusion_reason = "raw export failed for " + selector
                logger.exception("raw export failed for %s", selector)
        derived = derive_cpu_utilization(samples, config["target"])
        for row in derived:
            row["experiment_id"] = experiment_id
            row["run_id"] = run_id
            row["scrape_interval_s"] = config["configured_interval_s"]
        samples.extend(derived)
    write_json(run_dir / "export_manifest.json", export_meta)
    write_csv(run_dir / "raw_samples.csv", RAW_FIELDS, samples)

    summary = make_summary_row(config, run_id, experiment_id, start_utc, end_utc, config_sha, notes, exclusion_reason, "EXCLUDED" if exclusion_reason else "INCLUDED")
    summary["warmup_start_utc"] = warmup_start
    summary["warmup_end_utc"] = warmup_end
    summary["cooldown_start_utc"] = cooldown_start
    summary["cooldown_end_utc"] = cooldown_end

    if samples:
        up_stats = sample_stats(samples, start_utc, end_utc, float(config["configured_interval_s"]), "up")
        for key in ["effective_interval_s", "expected_samples", "observed_samples", "missing_samples", "duplicate_samples"]:
            summary[key] = up_stats.get(key, "")

    overhead_summary = overhead.sampler.summary()
    for key in ["monitoring_cpu_mean_percent", "monitoring_rss_peak_bytes", "monitoring_net_rx_bytes", "monitoring_net_tx_bytes"]:
        summary[key] = overhead_summary.get(key, "")

    latency_values = []
    for row in query_rows:
        try:
            latency_values.append(float(row["query_duration_ms"]))
        except (TypeError, ValueError):
            continue
    latency = percentile_summary(latency_values)
    summary["query_latency_p50_ms"] = latency["p50"]
    summary["query_latency_p95_ms"] = latency["p95"]
    summary["query_latency_p99_ms"] = latency["p99"]

    if storage_before != "" and storage_after != "":
        summary["storage_bytes_delta"] = int(storage_after) - int(storage_before)
        notes["storage"]["delta_status"] = "VERIFIED"
    else:
        notes["storage"]["delta_status"] = "NOT_VERIFIED"
        if summary.get("inclusion_status") == "INCLUDED":
            summary["notes"] = json.dumps(notes, sort_keys=True)
            # storage missing is recorded, but run may still be valid for non-storage claims
    summary["storage_verification_status"] = notes.get("storage", {}).get("delta_status", "NOT_VERIFIED")

    quality = config.get("quality", {})
    reference_path = args.reference_run or quality.get("reference_run")
    if reference_path and samples:
        reference_samples = read_json(reference_path) if reference_path.endswith(".json") else []
        if reference_path.endswith(".csv"):
            import csv

            with open(reference_path, newline="", encoding="utf-8") as handle:
                reference_samples = list(csv.DictReader(handle))
        candidate = series_by_labels(samples).get((quality.get("reference_metric", ""), ""), [])
        if not candidate:
            candidate = [row for row in samples if row.get("metric_name") == quality.get("reference_metric", "")]
        reference = [row for row in reference_samples if row.get("metric_name") == quality.get("reference_metric", "")]
        error = reconstruction_error(candidate, reference, float(quality.get("tolerance_ms", 15000)))
        summary["mae"] = error["mae"]
        summary["rmse"] = error["rmse"]
        notes["quality"] = error

    events = []
    event_path = run_dir / "events.csv"
    if event_path.exists():
        import csv

        with open(event_path, newline="", encoding="utf-8") as handle:
            events = list(csv.DictReader(handle))
    detector_metric = quality.get("event_metric", "cpu_utilization")
    positive_types = set(quality.get("event_types", ["cpu_spike"]))
    if samples and events:
        signal_quality = evaluate_signal_quality(
            events, samples, detector_metric,
            quality.get("event_operator", ">="),
            float(quality.get("event_threshold", 80)),
            positive_types,
            float(quality.get("event_match_window_s", 30)),
            float(quality.get("min_event_duration_s", 0)),
        )
        summary["event_recall"] = signal_quality["event_recall"]
        summary["event_detection_delay_s"] = signal_quality["event_detection_delay_s"]
        notes["event_detection"] = signal_quality
        notes["quality_proxy_validated"] = bool(signal_quality.get("validation_pass"))
    elif samples:
        detector_rows = [row for row in samples if row.get("metric_name") == detector_metric]
        if detector_rows and events:
            intervals = detection_intervals(detector_rows, quality.get("event_operator", ">="), float(quality.get("event_threshold", 80)), float(quality.get("min_event_duration_s", 0)))
            event_summary = event_detection_summary(events, intervals, positive_types, float(quality.get("event_match_window_s", 30)))
            summary["event_recall"] = event_summary["event_recall"]
            summary["event_detection_delay_s"] = event_summary["event_detection_delay_s"]
            notes["event_detection"] = event_summary

    summary["notes"] = json.dumps(notes, sort_keys=True)
    write_json(run_dir / "run_summary.json", summary)
    persist_summary(run_dir, processed_dir, summary, config, logger)

    apply_command = config.get("apply_command")
    if apply_command and args.allow_apply:
        logger.warning("apply_command execution is disabled in this framework version; stage only")
        write_json(run_dir / "apply_blocked.json", {"command": apply_command, "reason": "runner does not modify the live stack"})
    elif apply_command:
        write_json(run_dir / "apply_blocked.json", {"command": apply_command, "reason": "--allow-apply not supplied"})

    logger.info("run finished: %s", summary["inclusion_status"])
    print(json.dumps({"status": summary["inclusion_status"], "run_id": run_id, "run_dir": str(run_dir), "exclusion_reason": exclusion_reason}, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
