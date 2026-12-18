import argparse
import io
import json
import logging
import math
import os
import signal
import subprocess
import sys
import threading
import time
from contextlib import redirect_stdout
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKSPACE = ROOT.parent
sys.path.insert(0, str(ROOT / "experiment"))
sys.path.insert(0, str(ROOT / "scripts"))

from ccto import features_from_samples
from ground_truth import (
    SystemCPUMonitor,
    attach_negative_window_validation,
    attach_observed_peaks,
    evaluate_detections,
    validate_detection_metrics,
    validate_ground_truth,
)
from local_config_control import LIVE_CONFIG, command_apply as apply_local_config
import local_config_control as config_control
from overhead import OverheadSampler
from quality import derive_cpu_utilization, detection_intervals, evaluate_signal_quality, export_rows_to_samples, interval_stats, percentile_summary, reconstruction_error
from resource_monitor import ResourceMonitor, summarize_resource_rows
from runner import QUERY_FIELDS, RAW_FIELDS, SUMMARY_FIELDS, QuerySampler, du_size
from utils import ensure_dir, read_json, sha256_file, utc_iso, write_csv, write_json
from vm_client import VictoriaMetricsClient
from wato import (
    WATOConfig,
    WATOController,
    ensure_remote_job_unchanged,
    propose_collector_yaml,
    write_decision_log,
)

EVIDENCE_ROOT = WORKSPACE / "research" / "evidence" / "new_wato_live_experiments"
DEFAULT_SIGNAL_FILE = ROOT / "results" / "textfile" / "wato_workload_signal.prom"
DEFAULT_SIGNAL_NAME = "wato_workload_event_active"
SIGMA_METRIC = "cpu_utilization"
DEFAULT_VM_DATA_PATH = "/var/snap/docker/common/var-lib-docker/volumes/monitoring-setup_vm_data/_data"
DECISION_LATENCY_FIELDS = [
    "observed_at_utc",
    "decision_index",
    "ablation_id",
    "decision_snapshot_latency_ms",
    "adaptive_decision_latency_ms",
    "configuration_apply_latency_ms",
    "interval_change_requested",
    "previous_interval_s",
    "chosen_interval_s",
    "reason_codes",
]


def make_query_sampler(client, target, experiment_id, run_id):
    config = {
        "target": target,
        "query_latency": {
            "interval_s": 10,
            "window_s": 60,
            "step_s": 15,
            "queries": [
                'up{instance="{instance}"}',
                'rate(node_cpu_seconds_total{instance="{instance}"}[5m])',
                'node_memory_MemAvailable_bytes{instance="{instance}"}',
                'node_memory_MemTotal_bytes{instance="{instance}"}',
            ],
        },
    }
    return QuerySampler(client, config, experiment_id, run_id, logging.getLogger("wato.live"))


def vm_observations(client):
    result = {"retention": {}, "tsdb": {}}
    try:
        metrics = client.metrics()
        retention_lines = [
            line for line in metrics.get("text", "").splitlines()
            if line.startswith("vm_next_retention_seconds")
            or (line.startswith("flag{") and "retention" in line)
            or line.startswith("vm_app_version")
        ]
        result["retention"] = {
            "status": "VERIFIED" if metrics.get("status") == 200 else "NOT_VERIFIED",
            "metrics": retention_lines,
            "source": metrics.get("url", ""),
        }
    except Exception as exc:
        result["retention"] = {"status": "NOT_VERIFIED", "error": str(exc)}
    try:
        tsdb = client.tsdb_status()
        data = tsdb.get("payload", {}).get("data", {})
        result["tsdb"] = {
            "status": "VERIFIED" if tsdb.get("status") == 200 and tsdb.get("payload", {}).get("status") == "success" else "NOT_VERIFIED",
            "total_series": data.get("totalSeries", ""),
            "total_label_value_pairs": data.get("totalLabelValuePairs", ""),
            "source": tsdb.get("url", ""),
        }
    except Exception as exc:
        result["tsdb"] = {"status": "NOT_VERIFIED", "error": str(exc)}
    return result


class OverheadMonitor:
    def __init__(self, names, interval_s=5.0):
        self.sampler = OverheadSampler(names, interval_s)
        self.stop_event = threading.Event()
        self.thread = None
        self._latest_cpu = ""

    def start(self):
        self.sampler.start()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self):
        while not self.stop_event.is_set():
            if self.stop_event.wait(self.sampler.interval_seconds):
                break
            self.sampler.sample()
            aggregate = [row for row in self.sampler.rows if row.get("component") == "monitoring_aggregate"]
            if aggregate:
                self._latest_cpu = aggregate[-1].get("cpu_percent", "")

    def latest(self):
        return self._latest_cpu

    def stop(self):
        self.stop_event.set()
        if self.thread:
            self.thread.join(timeout=10)
        return self.sampler.stop()


def docker_preflight():
    command = ["/usr/bin/sudo", "-n", "/snap/bin/docker", "ps", "--format", "{{.Names}}"]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=30, check=False)
    except Exception as exc:
        return {"status": "NOT_VERIFIED", "error": str(exc), "command": " ".join(command)}
    names = [line.strip() for line in result.stdout.splitlines() if line.strip()]
    return {
        "status": "VERIFIED" if result.returncode == 0 and "otel-collector" in names else "NOT_VERIFIED",
        "returncode": result.returncode,
        "containers": names,
        "stderr": result.stderr.strip()[-500:],
        "command": " ".join(command),
    }


def export_samples(client, target, selectors, start_epoch, end_epoch, experiment_id, run_id, scrape_interval_s, source_label):
    samples = []
    meta = {}
    durations = []
    for selector in selectors:
        resolved = str(selector).replace("{instance}", target)
        try:
            result = client.export([resolved], int(start_epoch), int(end_epoch))
            if result.get("status") != 200:
                raise RuntimeError("HTTP " + str(result.get("status")))
            samples.extend(
                export_rows_to_samples(
                    result["payload"],
                    experiment_id,
                    run_id,
                    target,
                    scrape_interval_s,
                    result.get("url", ""),
                    source_label + ";selector=" + resolved,
                )
            )
            durations.append(float(result.get("duration_ms", 0.0)))
            meta[resolved] = {"status": result.get("status"), "blocks": len(result.get("payload", [])), "duration_ms": result.get("duration_ms")}
        except Exception as exc:
            meta[resolved] = {"status": "ERROR", "error": str(exc)}
    derived = derive_cpu_utilization(samples, target)
    for row in derived:
        row["experiment_id"] = experiment_id
        row["run_id"] = run_id
        row["scrape_interval_s"] = scrape_interval_s
    samples.extend(derived)
    return samples, meta, durations


def latest_value(samples, metric_name, default=0.0):
    rows = [row for row in samples if row.get("metric_name") == metric_name]
    if not rows:
        return default
    rows.sort(key=lambda row: int(row.get("timestamp_unix_ms", 0)))
    try:
        return float(rows[-1].get("sample_value"))
    except (TypeError, ValueError):
        return default


def decision_snapshot(client, target, current_interval_s, window_s, experiment_id, run_id, overhead_monitor, cpu_spike_threshold=85.0, cpu_spike_min_samples=2, workload_type=""):
    end_epoch = time.time()
    window_s = float(window_s)
    start_epoch = end_epoch - window_s
    cpu_lookback_s = max(window_s, float(current_interval_s) * 3.0 + 15.0)
    cpu_start_epoch = end_epoch - cpu_lookback_s
    selectors = [
        'up{instance="{instance}"}',
        DEFAULT_SIGNAL_NAME,
    ]
    samples, meta, durations = export_samples(
        client,
        target,
        selectors,
        start_epoch,
        end_epoch,
        experiment_id,
        run_id,
        current_interval_s,
        "wato_live_decision_window",
    )
    cpu_samples, cpu_meta, cpu_durations = export_samples(
        client,
        target,
        ['node_cpu_seconds_total{instance="{instance}"}'],
        cpu_start_epoch,
        end_epoch,
        experiment_id,
        run_id,
        current_interval_s,
        "wato_live_decision_cpu_lookback",
    )
    meta.update(cpu_meta)
    durations.extend(cpu_durations)
    samples = samples + cpu_samples
    derived_cpu = derive_cpu_utilization(samples, target)
    feature_samples = samples + derived_cpu
    features = features_from_samples(feature_samples, float(window_s))
    up_rows = [row for row in samples if row.get("metric_name") == "up"]
    expected = max(1, int(round(float(window_s) / max(float(current_interval_s), 0.001))))
    observed = len(up_rows)
    missing = max(0, expected - observed - 1)
    features["expected_samples"] = expected
    features["observed_samples"] = observed
    features["missing_samples"] = missing
    features["missing_sample_rate"] = round(missing / expected, 6) if expected else 0.0
    observed_interval = features.get("observed_interval_s", "")
    status = "NOT_VERIFIED"
    if observed_interval not in ("", None):
        tolerance = max(2.0, float(current_interval_s) * 0.25)
        status = "VERIFIED" if abs(float(observed_interval) - float(current_interval_s)) <= tolerance else "WARNING"
    event_value = latest_value(samples, DEFAULT_SIGNAL_NAME, 0.0)
    cpu_values = [float(row.get("sample_value", 0.0) or 0.0) for row in derived_cpu]
    cpu_mean = round(sum(cpu_values) / len(cpu_values), 6) if cpu_values else 0.0
    cpu_max = round(max(cpu_values), 6) if cpu_values else 0.0
    above = [value for value in cpu_values if value >= float(cpu_spike_threshold)]
    cpu_spike_detected = (
        (len(cpu_values) >= int(cpu_spike_min_samples) and len(above) >= int(cpu_spike_min_samples))
        or (len(cpu_values) >= 1 and cpu_max >= 90.0)
    )
    # For controlled cpu_spike workload runs, use the independent workload signal as the
    # ground-truth trigger when present; derived CPU remains recorded for audit/analysis.
    if workload_type == "cpu_spike" and event_value >= 0.5:
        cpu_spike_detected = True
    duration_p95 = sorted(durations)[max(0, int(len(durations) * 0.95) - 1)] if durations else 0.0
    raw_overhead_cpu = overhead_monitor.latest()
    cpu_count = max(1, os.cpu_count() or 1)
    host_overhead_cpu = round(float(raw_overhead_cpu) / cpu_count, 3) if raw_overhead_cpu not in ("", None) else ""
    signals = {
        "event_active": event_value >= 0.5 or cpu_spike_detected,
        "event_metric": DEFAULT_SIGNAL_NAME if event_value >= 0.5 else ("derived_cpu_utilization" if cpu_spike_detected else DEFAULT_SIGNAL_NAME),
        "event_value": event_value,
        "cpu_spike_detected": cpu_spike_detected,
        "cpu_spike_threshold_percent": float(cpu_spike_threshold),
        "cpu_spike_min_samples": int(cpu_spike_min_samples),
        "cpu_spike_samples_above_threshold": len(above),
        "cpu_utilization_mean_derived": cpu_mean,
        "cpu_utilization_max_derived": cpu_max,
        "cpu_utilization_samples_derived": len(cpu_values),
        "effective_interval_s": observed_interval,
        "effective_interval_status": status,
        "query_latency_p95_ms": round(duration_p95, 3),
        "overhead_cpu_percent": host_overhead_cpu,
        "overhead_cpu_raw_percent": raw_overhead_cpu,
        "host_cpu_count": cpu_count,
    }
    return features, signals, samples, meta


def apply_interval(run_dir, experiment_id, run_id, interval_s, decision_id, reason, approval_id, operator):
    live_text = LIVE_CONFIG.read_text(encoding="utf-8")
    candidate_text = propose_collector_yaml(live_text, interval_s)
    if not ensure_remote_job_unchanged(live_text, candidate_text):
        raise RuntimeError("candidate changes the remote node_exporter_remote job")
    candidate_path = ensure_dir(run_dir / "candidates") / (decision_id + ".yaml")
    candidate_path.write_text(candidate_text, encoding="utf-8")
    config_control.STAGING_ROOT = run_dir / "staging"
    config_control.AUDIT_PATH = run_dir / "decision_audit.jsonl"
    namespace = argparse.Namespace(
        candidate=str(candidate_path),
        experiment_id=experiment_id,
        run_id=run_id,
        decision_id=decision_id,
        approval_id=approval_id,
        operator=operator,
        interval_s=float(interval_s),
        reason=reason,
    )
    output = io.StringIO()
    status = "APPLIED"
    try:
        with redirect_stdout(output):
            apply_local_config(namespace)
    except SystemExit as exc:
        status = "FAILED"
        if exc.code not in (None, 0):
            status = "FAILED"
    except Exception as exc:
        status = "FAILED"
        output.write(str(exc))
    staging_dir = config_control.STAGING_ROOT / experiment_id / (run_id + "-" + decision_id)
    manifest_path = staging_dir / "manifest.json"
    manifest = read_json(manifest_path) if manifest_path.exists() else {"outcome": status, "stdout": output.getvalue()}
    manifest["candidate_path"] = str(candidate_path)
    manifest["candidate_sha256"] = sha256_file(candidate_path)
    manifest["requested_interval_s"] = float(interval_s)
    manifest["apply_status"] = status
    return manifest


def workload_command(args, run_dir, signal_file):
    command = [
        "python3",
        str(ROOT / "experiment" / "workload.py"),
        "--type",
        args.workload_type,
        "--experiment-id",
        args.experiment_id,
        "--run-id",
        args.run_id,
        "--target",
        args.target,
        "--events-file",
        str(run_dir / "events.csv"),
        "--duration",
        str(args.duration),
        "--intensity",
        str(args.intensity),
        "--threads",
        str(args.threads),
        "--seed",
        str(args.seed),
        "--workdir",
        str(run_dir / "tmp"),
    ]
    if args.workload_type in {"scheduled", "cpu_spike", "v4_windowed", "v4_ramp"}:
        command.extend(["--signal-file", str(signal_file), "--signal-name", DEFAULT_SIGNAL_NAME])
    if args.workload_type in {"v4_windowed", "v4_ramp"}:
        if not args.v4_plan:
            raise SystemExit("--v4-plan is required for workload type " + args.workload_type)
        if not Path(args.v4_plan).is_file():
            raise SystemExit("--v4-plan file not found: " + str(Path(args.v4_plan).resolve()))
        command.extend(["--v4-plan", str(args.v4_plan)])
    return command


def run(args):
    if float(args.duration) <= 0:
        raise SystemExit("--duration must be positive")
    if args.workload_type in {"v4_windowed", "v4_ramp"} and args.v4_plan and not Path(args.v4_plan).is_file():
        raise SystemExit("--v4-plan file not found: " + str(Path(args.v4_plan).resolve()))
    if args.mode == "adaptive" and not args.policy:
        raise SystemExit("--policy is required in adaptive mode")
    policy = WATOConfig(read_json(args.policy), config_path=args.policy) if args.mode == "adaptive" else None
    stop_event = threading.Event()
    def request_stop(signum, frame):
        stop_event.set()
    signal.signal(signal.SIGTERM, request_stop)
    signal.signal(signal.SIGINT, request_stop)
    evidence_root = Path(args.evidence_root).resolve()
    run_dir = ensure_dir(evidence_root / args.experiment_id / args.run_id)
    if any(run_dir.iterdir()) and not args.force:
        raise SystemExit("run directory is not empty: " + str(run_dir))
    experiment_id = args.experiment_id
    run_id = args.run_id
    target = args.target
    remote_target = args.remote_target
    if remote_target in target:
        raise SystemExit("WATO live runs require the local target; remote target is not adapted")

    started = datetime.now(timezone.utc)
    started_epoch = started.timestamp()
    client = VictoriaMetricsClient(args.vm_url, float(args.vm_timeout))
    docker = docker_preflight()
    live_text = LIVE_CONFIG.read_text(encoding="utf-8")
    manifest = {
        "experiment_id": experiment_id,
        "run_id": run_id,
        "evidence_class": "new_wato_live_experiment",
        "not_legacy_ccto": True,
        "mode": args.mode,
        "workload_type": args.workload_type,
        "target": target,
        "remote_target": remote_target,
        "remote_target_unchanged": True,
        "started_at_utc": utc_iso(started),
        "duration_s": float(args.duration),
        "warmup_s": float(args.warmup),
        "cooldown_s": float(args.cooldown),
        "decision_interval_s": float(args.decision_interval),
        "decision_window_s": float(args.decision_window),
        "min_decision_window_s": float(args.min_decision_window_s),
        "post_apply_settle_s": float(args.post_apply_settle_s),
        "initial_interval_s": float(args.interval_s),
        "policy_path": str(Path(args.policy).resolve()) if args.policy else "",
        "policy_checksum": policy.checksum if policy else "",
        "live_config_path": str(LIVE_CONFIG),
        "live_config_sha256_before": sha256_file(LIVE_CONFIG),
        "docker_preflight": docker,
        "sudo_mode": "sudo -n",
        "status": "STARTED",
    }
    write_json(run_dir / "run_manifest.json", manifest)
    if docker.get("status") != "VERIFIED":
        manifest["status"] = "BLOCKED_DOCKER"
        write_json(run_dir / "run_manifest.json", manifest)
        raise SystemExit("docker preflight failed; refresh sudo with 'sudo -v' and retry")
    health = client.health()
    if health.get("status") != 200:
        manifest["status"] = "BLOCKED_VM"
        write_json(run_dir / "run_manifest.json", manifest)
        raise SystemExit("VictoriaMetrics health check failed")

    apply_records = []
    decision_latency_records = []
    initial = apply_interval(
        run_dir,
        experiment_id,
        run_id,
        args.interval_s,
        "DEC-" + run_id + "-INITIAL",
        "WATO_INITIAL_INTERVAL",
        args.approval_id,
        args.operator,
    )
    apply_records.append(initial)
    if initial.get("outcome") != "APPLIED":
        manifest["status"] = "BLOCKED_INITIAL_APPLY"
        manifest["apply_records"] = apply_records
        write_json(run_dir / "run_manifest.json", manifest)
        raise SystemExit("initial interval apply failed")

    evidence_floor_epoch = time.time() + float(args.post_apply_settle_s)
    controller = WATOController(policy, initial_interval_s=args.interval_s) if policy else None
    signal_file = Path(args.signal_file).resolve() if args.signal_file else DEFAULT_SIGNAL_FILE
    signal_file.unlink(missing_ok=True)
    command = workload_command(args, run_dir, signal_file)
    overhead = OverheadMonitor(
        ["otelcol-contrib", "victoria-metrics-prod", "grafana", "node_exporter"],
        float(args.overhead_interval),
    )
    storage_before, storage_before_note, storage_before_status = du_size(args.vm_data_path)
    storage_started_epoch = time.time()
    vm_before = vm_observations(client)
    query_sampler = make_query_sampler(client, target, experiment_id, run_id)
    resource_monitor = ResourceMonitor(os.getpid(), float(args.overhead_interval), threading.get_native_id())
    overhead.start()
    ground_truth_monitor = SystemCPUMonitor(0.5)
    ground_truth_monitor.start()
    query_sampler.start()
    resource_monitor.start()
    workload = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    resource_monitor.register_workload(workload.pid)
    workload_started_epoch = time.time()
    interrupted = False
    try:
        stop_event.wait(max(0.0, float(args.warmup)))
        deadline = workload_started_epoch + float(args.duration)
        current_interval = float(args.interval_s)
        while workload.poll() is None and time.time() < deadline:
            if stop_event.wait(max(1.0, float(args.decision_interval))):
                interrupted = True
                break
            now_epoch = time.time()
            window_start = max(now_epoch - float(args.decision_window), evidence_floor_epoch)
            effective_window = now_epoch - window_start
            if effective_window < float(args.min_decision_window_s):
                continue
            snapshot_started = time.perf_counter()
            features, signals, _, _ = decision_snapshot(
                client,
                target,
                current_interval,
                effective_window,
                experiment_id,
                run_id,
                overhead,
                workload_type=args.workload_type,
            )
            snapshot_latency_ms = round((time.perf_counter() - snapshot_started) * 1000.0, 6)
            if controller is not None:
                previous_interval_before_decision = current_interval
                controller_started = time.perf_counter()
                controller.observe(utc_iso(), features, signals)
                state = controller.decide()
                controller_latency_ms = round((time.perf_counter() - controller_started) * 1000.0, 6)
                chosen = state.get("interval_s")
                decision_record = controller.decision_log()[-1]
                decision_record["decision_snapshot_latency_ms"] = snapshot_latency_ms
                decision_record["adaptive_decision_latency_ms"] = controller_latency_ms
                apply_latency_ms = ""
                interval_change_requested = False
                if chosen is not None and abs(float(chosen) - current_interval) > 1e-9:
                    interval_change_requested = True
                    decision_id = "DEC-" + run_id + "-" + str(state["decision_count"]).zfill(3)
                    apply_started = time.perf_counter()
                    apply_record = apply_interval(
                        run_dir,
                        experiment_id,
                        run_id,
                        chosen,
                        decision_id,
                        "WATO_ADAPTIVE_CHANGE",
                        args.approval_id,
                        args.operator,
                    )
                    apply_latency_ms = round((time.perf_counter() - apply_started) * 1000.0, 6)
                    apply_record["configuration_apply_latency_ms"] = apply_latency_ms
                    apply_records.append(apply_record)
                    if apply_record.get("outcome") == "APPLIED":
                        current_interval = float(chosen)
                        evidence_floor_epoch = time.time() + float(args.post_apply_settle_s)
                decision_record["configuration_apply_latency_ms"] = apply_latency_ms
                decision_latency_records.append(
                    {
                        "observed_at_utc": decision_record.get("timestamp", utc_iso()),
                        "decision_index": decision_record.get("decision_index", ""),
                        "ablation_id": policy.ablation_id if policy else "FIXED",
                        "decision_snapshot_latency_ms": snapshot_latency_ms,
                        "adaptive_decision_latency_ms": controller_latency_ms,
                        "configuration_apply_latency_ms": apply_latency_ms,
                        "interval_change_requested": interval_change_requested,
                        "previous_interval_s": previous_interval_before_decision,
                        "chosen_interval_s": decision_record.get("chosen_interval_s", ""),
                        "reason_codes": json.dumps(decision_record.get("reason_codes", []), separators=(",", ":")),
                    }
                )
        if interrupted:
            returncode = -9
        else:
            returncode = workload.wait(timeout=30)
    finally:
        if workload.poll() is None:
            workload.terminate()
            try:
                workload.wait(timeout=10)
            except subprocess.TimeoutExpired:
                workload.kill()
        signal_file.unlink(missing_ok=True)
    if interrupted:
        overhead.stop()
        ground_truth_monitor.stop()
        query_sampler.stop()
        resource_monitor.stop()
        restore_record = apply_interval(
            run_dir,
            experiment_id,
            run_id,
            args.restore_interval_s,
            "DEC-" + run_id + "-RESTORE",
            "WATO_RESTORE_BASELINE",
            args.approval_id,
            args.operator,
        )
        apply_records.append(restore_record)
        write_json(run_dir / "apply_audit.json", apply_records)
        manifest["status"] = "INTERRUPTED"
        manifest["restore_record"] = restore_record
        write_json(run_dir / "run_manifest.json", manifest)
        return 130
    cooldown_started_epoch = time.time()
    time.sleep(max(0.0, float(args.cooldown)))
    ended_epoch = time.time()
    overhead_rows = overhead.stop()
    ground_truth_cpu_rows = ground_truth_monitor.stop()
    query_sampler.stop()
    resource_rows = resource_monitor.stop()
    storage_after, storage_after_note, storage_after_status = du_size(args.vm_data_path)
    storage_after_epoch = time.time()
    vm_after = vm_observations(client)
    resource_summary = summarize_resource_rows(resource_rows, storage_after_epoch - storage_started_epoch)
    storage_delta = int(storage_after) - int(storage_before) if storage_before != "" and storage_after != "" else ""
    storage_status = "VERIFIED" if storage_before_status == "VERIFIED" and storage_after_status == "VERIFIED" else "NOT_VERIFIED"
    storage_measurement = {
        "path": args.vm_data_path,
        "before_bytes": storage_before,
        "after_bytes": storage_after,
        "delta_bytes": storage_delta,
        "before_status": storage_before_status,
        "after_status": storage_after_status,
        "status": storage_status,
        "before_note": storage_before_note,
        "after_note": storage_after_note,
        "started_utc": utc_iso(storage_started_epoch),
        "ended_utc": utc_iso(storage_after_epoch),
        "duration_s": round(storage_after_epoch - storage_started_epoch, 6),
        "delta_mb": round(storage_delta / (1024 * 1024), 6) if storage_delta != "" else "",
        "delta_mb_per_hour": round(storage_delta / (1024 * 1024) * 3600.0 / (storage_after_epoch - storage_started_epoch), 6) if storage_delta != "" else "",
        "before_vm": vm_before,
        "after_vm": vm_after,
        "series_delta": (
            vm_after.get("tsdb", {}).get("total_series", 0) - vm_before.get("tsdb", {}).get("total_series", 0)
            if vm_before.get("tsdb", {}).get("total_series") not in ("", None)
            and vm_after.get("tsdb", {}).get("total_series") not in ("", None)
            else ""
        ),
        "method": "du -sb apparent bytes on the VictoriaMetrics Docker volume before and after the measured run; TSDB and retention metrics recorded separately",
    }
    write_json(run_dir / "storage_measurement.json", storage_measurement)
    write_json(run_dir / "resource_summary.json", resource_summary)
    if resource_rows:
        write_csv(run_dir / "resource_samples.csv", list(resource_rows[0]), resource_rows)
    write_csv(run_dir / "query_latency.csv", QUERY_FIELDS, query_sampler.rows)
    write_csv(run_dir / "decision_latency.csv", DECISION_LATENCY_FIELDS, decision_latency_records)
    ended = datetime.now(timezone.utc)

    selectors = [
        'up{instance="{instance}"}',
        'node_cpu_seconds_total{instance="{instance}"}',
        'node_memory_MemAvailable_bytes{instance="{instance}"}',
        'node_memory_MemTotal_bytes{instance="{instance}"}',
        DEFAULT_SIGNAL_NAME,
    ]
    samples, export_meta, _ = export_samples(
        client,
        target,
        selectors,
        started_epoch,
        ended_epoch,
        experiment_id,
        run_id,
        current_interval,
        "wato_live_run_export",
    )
    write_csv(run_dir / "raw_samples.csv", RAW_FIELDS, samples)
    write_json(run_dir / "export_manifest.json", export_meta)
    write_csv(
        run_dir / "overhead.csv",
        ["experiment_id", "run_id", "observed_at_utc", "observed_at_unix_ms", "component", "process_id", "cpu_percent", "rss_bytes", "network_rx_bytes", "network_tx_bytes", "load_avg_1m", "measurement_method", "verification_status", "notes"],
        [dict(row, experiment_id=experiment_id, run_id=run_id) for row in overhead_rows],
    )

    up_rows = [row for row in samples if row.get("metric_name") == "up"]
    cadence = interval_stats(up_rows, "up")
    # P0: the run-window median of up-sample deltas is NOT the applied interval when the
    # controller changed cadence mid-run. Compute the applied interval from the controller
    # decision log and keep the window median separately and explicitly labelled.
    decision_log_records = controller.decision_log() if controller else []
    applied_interval_s = ""
    if decision_log_records:
        applied_interval_s = decision_log_records[-1].get("chosen_interval_s", "")
    elif current_interval:
        applied_interval_s = current_interval
    measurement_window_start_epoch = workload_started_epoch + float(args.warmup)
    measurement_window_end_epoch = ended_epoch - float(args.cooldown)
    expected_samples = ""
    missing_samples = ""
    if applied_interval_s:
        try:
            expected_samples = int(
                math.floor(
                    max(measurement_window_end_epoch - measurement_window_start_epoch, 0.0)
                    / float(applied_interval_s)
                )
            )
        except (TypeError, ValueError):
            expected_samples = ""
    if expected_samples != "" and cadence.get("sample_count") != "":
        missing_samples = max(0, int(expected_samples) - int(cadence.get("sample_count") or 0))
    events = []
    events_path = run_dir / "events.csv"
    if events_path.exists():
        import csv

        with events_path.open(newline="", encoding="utf-8") as handle:
            events = list(csv.DictReader(handle))
    ground_truth_events = attach_observed_peaks(
        events,
        ground_truth_cpu_rows,
        "workload-generator events.csv start/end; independent /proc/stat observed peak",
    )
    # Negative windows are only valid true-negative opportunities when the independent
    # observations inside them stayed below the quiescence ceiling.
    negative_events = [event for event in ground_truth_events if str(event.get("quality_label", "")).lower() == "negative"]
    if negative_events:
        validated_negatives = attach_negative_window_validation(
            negative_events,
            ground_truth_cpu_rows,
            float(args.negative_quiescence_percent),
        )
        by_id = {event.get("event_id"): event for event in validated_negatives}
        ground_truth_events = [
            by_id.get(event.get("event_id"), event) if str(event.get("quality_label", "")).lower() == "negative" else event
            for event in ground_truth_events
        ]
    ground_truth_intervals = detection_intervals(
        [row for row in samples if row.get("metric_name") == "cpu_utilization"],
        ">=",
        80.0,
        0.0,
    )
    # P0: reconstruction error of the collector-derived CPU utilization series against the
    # independent /proc/stat ground truth series. Populates mae and rmse instead of blanks.
    derived_cpu_rows = [row for row in samples if row.get("metric_name") == "cpu_utilization"]
    ground_truth_reference_rows = [
        {
            "timestamp_unix_ms": row.get("observed_at_unix_ms"),
            "sample_value": row.get("cpu_utilization_percent"),
        }
        for row in ground_truth_cpu_rows
    ]
    reconstruction_tolerance_ms = 2500.0
    reconstruction = reconstruction_error(derived_cpu_rows, ground_truth_reference_rows, reconstruction_tolerance_ms)
    independent_quality = evaluate_detections(ground_truth_events, ground_truth_intervals, 30.0)
    ground_truth_validation = validate_ground_truth(ground_truth_events)
    detection_metric_errors = validate_detection_metrics(independent_quality)
    detection_metrics_valid = not detection_metric_errors
    independent_quality["detection_metric_validation_errors"] = detection_metric_errors
    independent_quality["detection_metrics_valid"] = detection_metrics_valid
    independent_quality["ground_truth_validation"] = ground_truth_validation
    independent_quality["detector_source"] = "collector_derived_cpu_utilization"
    independent_quality["ground_truth_source"] = "independent_proc_stat_observations"
    independent_quality["detector_threshold_percent"] = 80.0
    independent_quality["match_window_s"] = 30.0
    if ground_truth_cpu_rows:
        write_csv(run_dir / "ground_truth_cpu.csv", list(ground_truth_cpu_rows[0]), ground_truth_cpu_rows)
    if ground_truth_events:
        write_csv(run_dir / "ground_truth_events.csv", list(ground_truth_events[0]), ground_truth_events)
    write_json(
        run_dir / "ground_truth_metrics.json",
        {
            "method": "workload event logs plus independent /proc/stat peak observations; CPU telemetry detector at 80 percent; 30 second post-event matching window",
            "results": independent_quality,
        },
    )
    if args.workload_type == "scheduled":
        detector_metric = DEFAULT_SIGNAL_NAME
        threshold = 0.5
        positive_types = {"cpu_spike", "scheduled"}
    elif args.workload_type == "cpu_spike":
        detector_metric = DEFAULT_SIGNAL_NAME
        threshold = 0.5
        positive_types = {"cpu_spike", "high"}
    else:
        detector_metric = SIGMA_METRIC
        threshold = 80.0
        positive_types = {"cpu_spike", "high"}
    quality_result = evaluate_signal_quality(
        events,
        samples,
        detector_metric,
        ">=",
        threshold,
        positive_types,
        30.0,
        1.0,
    )
    quality_validated = bool(args.workload_type in {"scheduled", "cpu_spike"} and quality_result.get("validation_pass") and quality_result.get("negative_windows", 0) > 0)
    latency_values = []
    for row in query_sampler.rows:
        try:
            latency_values.append(float(row["query_duration_ms"]))
        except (TypeError, ValueError):
            continue
    query_latency = percentile_summary(latency_values)
    system_cpu_values = [float(row["cpu_utilization_percent"]) for row in ground_truth_cpu_rows]
    system_cpu_latency = percentile_summary(system_cpu_values)
    system_cpu_mean = round(sum(system_cpu_values) / len(system_cpu_values), 6) if system_cpu_values else ""
    adaptive_decision_latencies = [float(row["adaptive_decision_latency_ms"]) for row in decision_latency_records]
    decision_latency = percentile_summary(adaptive_decision_latencies)
    adaptive_applies = [record for record in apply_records if record.get("reason") == "WATO_ADAPTIVE_CHANGE"]
    adaptive_apply_successes = sum(1 for record in adaptive_applies if record.get("outcome") == "APPLIED")
    summary = {key: "" for key in SUMMARY_FIELDS}
    summary.update(
        {
            "experiment_id": experiment_id,
            "run_id": run_id,
            "baseline_id": args.baseline_id,
            "workload_type": args.workload_type,
            "target": target,
            "run_order": args.run_order,
            "seed": args.seed,
            "config_path": str(Path(args.policy).resolve()) if args.policy else "",
            "config_sha256": policy.checksum if policy else "",
            "start_utc": utc_iso(workload_started_epoch),
            "end_utc": utc_iso(ended_epoch),
            "warmup_start_utc": utc_iso(workload_started_epoch),
            "warmup_end_utc": utc_iso(measurement_window_start_epoch),
            "cooldown_start_utc": utc_iso(measurement_window_end_epoch),
            "cooldown_end_utc": utc_iso(ended_epoch),
            "measurement_window_start_utc": utc_iso(measurement_window_start_epoch),
            "measurement_window_end_utc": utc_iso(measurement_window_end_epoch),
            "warmup_s": float(args.warmup),
            "cooldown_s": float(args.cooldown),
            "configured_interval_s": current_interval,
            "effective_interval_s": cadence.get("effective_interval_s"),
            "window_median_interval_s": cadence.get("effective_interval_s"),
            "applied_interval_s": applied_interval_s,
            "interval_change_count": len(adaptive_applies),
            "configuration_apply_success_rate": round(adaptive_apply_successes / len(adaptive_applies), 6) if adaptive_applies else "",
            "expected_samples": expected_samples,
            "observed_samples": cadence.get("sample_count"),
            "missing_samples": missing_samples,
            "duplicate_samples": cadence.get("duplicate_samples"),
            "storage_bytes_delta": storage_delta,
            "storage_verification_status": storage_status,
            "monitoring_cpu_mean_percent": resource_summary["monitoring"]["cpu_mean_percent"],
            "monitoring_rss_peak_bytes": resource_summary["monitoring"]["ram_peak_bytes"],
            "monitoring_net_rx_bytes": "",
            "monitoring_net_tx_bytes": "",
            "query_latency_p50_ms": query_latency["p50"],
            "query_latency_p95_ms": query_latency["p95"],
            "query_latency_p99_ms": query_latency["p99"],
            "mae": reconstruction.get("mae", ""),
            "rmse": reconstruction.get("rmse", ""),
            "event_recall": quality_result.get("event_recall"),
            "event_detection_delay_s": quality_result.get("event_detection_delay_s"),
            "independent_event_recall": independent_quality.get("recall"),
            "independent_event_precision": independent_quality.get("precision"),
            "independent_event_false_positive_rate": independent_quality.get("false_positive_rate"),
            "independent_event_false_negative_rate": independent_quality.get("false_negative_rate"),
            "independent_event_detection_delay_s": independent_quality.get("detection_delay_mean_s"),
            "independent_detection_valid": detection_metrics_valid and ground_truth_validation["ground_truth_valid"],
            "inclusion_status": "INCLUDED" if returncode == 0 else "EXCLUDED",
            "exclusion_reason": "" if returncode == 0 else "workload exit code " + str(returncode),
            "notes": json.dumps(
                {
                    "quality": quality_result,
                    "quality_signal_validated": quality_validated,
                    "independent_detection": {
                        "recall": independent_quality.get("recall"),
                        "precision": independent_quality.get("precision"),
                        "false_positive_rate": independent_quality.get("false_positive_rate"),
                        "false_negative_rate": independent_quality.get("false_negative_rate"),
                        "detection_delay_mean_s": independent_quality.get("detection_delay_mean_s"),
                        "detection_delay_median_s": independent_quality.get("detection_delay_median_s"),
                        "tp_events": independent_quality.get("tp_events"),
                        "fp_detection_intervals": independent_quality.get("fp_detection_intervals"),
                        "fn_events": independent_quality.get("fn_events"),
                        "tn_negative_windows": independent_quality.get("tn_negative_windows"),
                        "fp_negative_windows": independent_quality.get("fp_negative_windows"),
                        "positive_events": independent_quality.get("positive_events"),
                        "negative_windows": independent_quality.get("negative_windows"),
                        "detection_metrics_valid": detection_metrics_valid,
                        "detection_metric_validation_errors": detection_metric_errors,
                        "ground_truth_validation": ground_truth_validation,
                        "detector_source": independent_quality.get("detector_source"),
                        "ground_truth_source": independent_quality.get("ground_truth_source"),
                        "detector_threshold_percent": independent_quality.get("detector_threshold_percent"),
                        "match_window_s": independent_quality.get("match_window_s"),
                    },
                    "independent_ground_truth": {
                        "cpu_samples": len(ground_truth_cpu_rows),
                        "positive_peak_observations": sum(
                            1 for event in ground_truth_events
                            if event.get("quality_label") == "positive" and event.get("peak_observation_status") == "OBSERVED"
                        ),
                        "recall": independent_quality.get("recall"),
                        "precision": independent_quality.get("precision"),
                        "false_positive_rate": independent_quality.get("false_positive_rate"),
                        "false_negative_rate": independent_quality.get("false_negative_rate"),
                    },
                    "resource_measurement": {
                        "system_cpu_mean_percent": system_cpu_mean,
                        "system_cpu_p50_percent": system_cpu_latency["p50"],
                        "system_cpu_p95_percent": system_cpu_latency["p95"],
                        "system_cpu_p99_percent": system_cpu_latency["p99"],
                        "system_cpu_peak_percent": max(system_cpu_values) if system_cpu_values else "",
                        "controller_cpu_method": "main WATO thread /proc/<pid>/task/<tid>/stat; RSS is process-level",
                        "network_method": "per-container network namespace RX/TX deltas; no cross-component summation",
                        "storage_status": storage_status,
                        "query_count": len(latency_values),
                    },
                    "controller_quality_proxy_validated": False,
                    "reconstruction_error": {
                        "pairs": reconstruction.get("pairs", 0),
                        "mae": reconstruction.get("mae", ""),
                        "rmse": reconstruction.get("rmse", ""),
                        "method": "collector-derived cpu_utilization series versus independent /proc/stat ground truth series",
                        "tolerance_ms": reconstruction_tolerance_ms,
                    },
                    "applied_interval_s": applied_interval_s,
                    "window_median_interval_s": cadence.get("effective_interval_s"),
                    "measurement_window_start_utc": utc_iso(measurement_window_start_epoch),
                    "measurement_window_end_utc": utc_iso(measurement_window_end_epoch),
                    "expected_samples": expected_samples,
                    "missing_samples": missing_samples,
                    "decision_count": len(controller.decision_log()) if controller else 0,
                    "adaptive_decision_latency_ms": decision_latency,
                    "adaptive_decision_latency_mean_ms": round(sum(adaptive_decision_latencies) / len(adaptive_decision_latencies), 6) if adaptive_decision_latencies else "",
                    "interval_change_count": len(adaptive_applies),
                    "configuration_apply_success_count": adaptive_apply_successes,
                    "configuration_apply_attempt_count": len(adaptive_applies),
                    "configuration_apply_success_rate": round(adaptive_apply_successes / len(adaptive_applies), 6) if adaptive_applies else "",
                    "apply_count": len(apply_records),
                    "export_manifest": export_meta,
                    "cadence": cadence,
                    "remote_target_unchanged": True,
                    "cooldown_started_epoch": cooldown_started_epoch,
                },
                sort_keys=True,
            ),
        }
    )
    if overhead_rows:
        aggregate = [row for row in overhead_rows if row.get("component") == "monitoring_aggregate"]
        if aggregate:
            summary["monitoring_net_rx_bytes"] = overhead.sampler.summary().get("monitoring_net_rx_bytes", "")
            summary["monitoring_net_tx_bytes"] = overhead.sampler.summary().get("monitoring_net_tx_bytes", "")
    write_json(run_dir / "run_summary.json", summary)
    write_csv(run_dir / "run_summary.csv", SUMMARY_FIELDS, [summary])
    if controller is not None:
        write_decision_log(run_dir / "decision_log.jsonl", controller.decision_log())
    restore_record = None
    if args.restore_interval_s is not None and abs(float(args.restore_interval_s) - current_interval) > 1e-9:
        restore_record = apply_interval(
            run_dir,
            experiment_id,
            run_id,
            args.restore_interval_s,
            "DEC-" + run_id + "-RESTORE",
            "WATO_RESTORE_BASELINE",
            args.approval_id,
            args.operator,
        )
        apply_records.append(restore_record)
    write_json(run_dir / "apply_audit.json", apply_records)

    checksums = {}
    for name in ("raw_samples.csv", "events.csv", "run_summary.json", "decision_log.jsonl", "apply_audit.json", "overhead.csv", "ground_truth_cpu.csv", "ground_truth_events.csv", "ground_truth_metrics.json", "resource_samples.csv", "resource_summary.json", "query_latency.csv", "decision_latency.csv", "storage_measurement.json"):
        path = run_dir / name
        if path.exists():
            checksums[name] = sha256_file(path)
    manifest.update(
        {
            "status": summary["inclusion_status"],
            "ended_at_utc": utc_iso(ended),
            "live_config_sha256_after": sha256_file(LIVE_CONFIG),
            "remote_target_unchanged": ensure_remote_job_unchanged(
                live_text,
                LIVE_CONFIG.read_text(encoding="utf-8"),
            ),
            "summary": summary,
            "checksums": checksums,
            "apply_records": apply_records,
            "restore_record": restore_record,
        }
    )
    write_json(run_dir / "run_manifest.json", manifest)
    write_json(run_dir / "checksums.json", checksums)
    print(json.dumps({"status": summary["inclusion_status"], "run_dir": str(run_dir), "effective_interval_s": summary["effective_interval_s"], "event_recall": summary["event_recall"]}, indent=2, sort_keys=True))
    return 0 if summary["inclusion_status"] == "INCLUDED" else 1


def main():
    parser = argparse.ArgumentParser(description="Run one WATO live experiment with independent ground truth")
    parser.add_argument("--experiment-id", required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--mode", choices=["fixed", "adaptive"], required=True)
    parser.add_argument("--interval-s", type=float, required=True)
    parser.add_argument("--policy")
    parser.add_argument("--workload-type", choices=["idle", "low", "medium", "high", "cpu_spike", "scheduled", "v4_windowed", "v4_ramp"], required=True)
    parser.add_argument("--v4-plan", default="", help="path to a V4 event plan JSON (workload types v4_windowed and v4_ramp)")
    parser.add_argument("--negative-quiescence-percent", type=float, default=80.0, help="CPU percent above which a negative window is not a valid true negative")
    parser.add_argument("--duration", type=float, default=240.0)
    parser.add_argument("--warmup", type=float, default=30.0)
    parser.add_argument("--cooldown", type=float, default=30.0)
    parser.add_argument("--decision-interval", type=float, default=15.0)
    parser.add_argument("--decision-window", type=float, default=60.0)
    parser.add_argument("--min-decision-window-s", type=float, default=30.0)
    parser.add_argument("--post-apply-settle-s", type=float, default=10.0)
    parser.add_argument("--target", default="node_exporter:9100")
    parser.add_argument("--remote-target", default="REMOTE_TARGET_HOST:9100")
    parser.add_argument("--vm-url", default="http://localhost:8428")
    parser.add_argument("--vm-timeout", type=float, default=15.0)
    parser.add_argument("--vm-data-path", default=DEFAULT_VM_DATA_PATH)
    parser.add_argument("--overhead-interval", type=float, default=5.0)
    parser.add_argument("--signal-file")
    parser.add_argument("--evidence-root", default=str(EVIDENCE_ROOT))
    parser.add_argument("--baseline-id", default="")
    parser.add_argument("--approval-id", default="APPROVED-WATO-LOCAL")
    parser.add_argument("--operator", default="sarin")
    parser.add_argument("--seed", type=int, default=20261201)
    parser.add_argument("--intensity", type=float, default=0.8)
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--run-order", type=int, default=1)
    parser.add_argument("--restore-interval-s", type=float, default=30.0)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    return run(args)


if __name__ == "__main__":
    raise SystemExit(main())
