#!/usr/bin/env python3
import json
import os
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKSPACE = ROOT.parent
sys.path.insert(0, str(ROOT / "experiment"))
sys.path.insert(0, str(ROOT / "scripts"))

from quality import percentile_summary
from resource_monitor import ResourceMonitor, summarize_resource_rows
from runner import QUERY_FIELDS, du_size
from utils import ensure_dir, write_csv, write_json
from vm_client import VictoriaMetricsClient
from wato_live_run import DEFAULT_VM_DATA_PATH, make_query_sampler, vm_observations

OUTPUT_DIR = WORKSPACE / "research" / "evidence" / "new_wato_live_experiments" / "EXP-WATO-MATRIX-V1" / "_validation" / "resource_measurement"


def main():
    ensure_dir(OUTPUT_DIR)
    client = VictoriaMetricsClient()
    storage_before, before_note, before_status = du_size(DEFAULT_VM_DATA_PATH)
    vm_before = vm_observations(client)
    started = time.time()
    monitor = ResourceMonitor(os.getpid(), 1.0, threading.get_native_id())
    query = make_query_sampler(client, "node_exporter:9100", "RESOURCE-PROBE", "RUN-RESOURCE-PROBE")
    monitor.start()
    query.start()
    code = "import os,sys,time\nend=time.monotonic()+float(sys.argv[1])\nx=0\nwhile time.monotonic()<end:\n x=(x+1)%1000000\nprint(os.times().user+os.times().system)\n"
    child = subprocess.Popen(
        ["python3", "-c", code, "3", "--target", "node_exporter:9100"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    monitor.register_workload(child.pid)
    stdout, stderr = child.communicate(timeout=10)
    time.sleep(0.25)
    rows = monitor.stop()
    query.stop()
    ended = time.time()
    storage_after, after_note, after_status = du_size(DEFAULT_VM_DATA_PATH)
    vm_after = vm_observations(client)
    summary = summarize_resource_rows(rows, ended - started)
    query_rows = query.rows
    if rows:
        write_csv(OUTPUT_DIR / "resource_samples.csv", list(rows[0]), rows)
    write_json(OUTPUT_DIR / "resource_summary.json", summary)
    write_csv(OUTPUT_DIR / "query_latency.csv", QUERY_FIELDS, query_rows)
    storage = {
        "before_bytes": storage_before,
        "after_bytes": storage_after,
        "delta_bytes": int(storage_after) - int(storage_before) if storage_before != "" and storage_after != "" else "",
        "before_status": before_status,
        "after_status": after_status,
        "before_note": before_note,
        "after_note": after_note,
        "before_vm": vm_before,
        "after_vm": vm_after,
    }
    write_json(OUTPUT_DIR / "storage_probe.json", storage)
    latency_values = [float(row["query_duration_ms"]) for row in query_rows if row.get("query_duration_ms") not in (None, "")]
    controller_tids = {str(row.get("thread_id", "")) for row in rows if row.get("role") == "controller"}
    workload_pids = {row.get("process_id") for row in rows if row.get("role") == "workload"}
    monitoring_pids = {row.get("process_id") for row in rows if row.get("role") == "monitoring"}
    network_statuses = {
        component: summary.get(component + "_network", {}).get("status")
        for component in ["otelcol-contrib", "victoria-metrics-prod", "grafana", "node_exporter"]
    }
    checks = {
        "child_completed": child.returncode == 0,
        "workload_pid_separated": str(child.pid) in workload_pids and str(child.pid) not in monitoring_pids,
        "controller_main_thread_measured": controller_tids == {str(threading.get_native_id())},
        "workload_cpu_observed": summary["workload"]["cpu_mean_percent"] != "" and summary["workload"]["cpu_mean_percent"] >= 20.0,
        "controller_cpu_observed": summary["controller"]["cpu_mean_percent"] != "",
        "monitoring_cpu_observed": summary["monitoring"]["cpu_mean_percent"] != "",
        "network_namespaces_verified": all(status in {"VERIFIED", "PARTIAL"} for status in network_statuses.values()),
        "storage_verified": before_status == "VERIFIED" and after_status == "VERIFIED",
        "tsdb_observed": vm_before.get("tsdb", {}).get("status") == "VERIFIED" and vm_after.get("tsdb", {}).get("status") == "VERIFIED",
        "retention_observed": vm_after.get("retention", {}).get("status") == "VERIFIED" and bool(vm_after.get("retention", {}).get("metrics")),
        "standard_queries_verified": len(latency_values) >= 4 and all(str(row.get("response_status")) == "200" for row in query_rows),
        "resource_rows_preserved": len(rows) >= 4,
    }
    result = {
        "artifact_type": "WATO_RESOURCE_MEASUREMENT_PROBE",
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "duration_s": round(ended - started, 6),
        "child_pid": child.pid,
        "child_stdout": stdout.strip(),
        "child_stderr": stderr.strip(),
        "controller_tids": sorted(controller_tids),
        "workload_pids": sorted(workload_pids),
        "monitoring_pids": sorted(monitoring_pids),
        "network_statuses": network_statuses,
        "query_count": len(latency_values),
        "query_latency_ms": percentile_summary(latency_values),
        "storage_delta_bytes": storage["delta_bytes"],
        "resource_summary": summary,
        "checks": checks,
        "status": "PASS" if all(checks.values()) else "FAIL",
    }
    write_json(OUTPUT_DIR / "validation_summary.json", result)
    print(json.dumps(result, indent=2))
    if result["status"] != "PASS":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
