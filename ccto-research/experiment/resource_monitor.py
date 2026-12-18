import json
import os
import subprocess
import threading
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from overhead import clock_ticks, discover_processes, page_size, read_proc_stat
from utils import percentile, utc_iso

MONITORING_COMPONENTS = ["otelcol-contrib", "victoria-metrics-prod", "grafana", "node_exporter"]
NETWORK_PROBE = Path(__file__).resolve().parent / "privileged_network_probe.py"


def boot_time_epoch():
    for line in Path("/proc/stat").read_text(encoding="utf-8").splitlines():
        if line.startswith("btime "):
            return int(line.split()[1])
    raise ValueError("btime not found")


def process_start_epoch(stat):
    return boot_time_epoch() + stat["starttime_ticks"] / clock_ticks()


def process_identity(pid, role, component):
    root = Path("/proc") / str(pid)
    try:
        cmdline = (root / "cmdline").read_bytes().replace(b"\x00", b" ").decode("utf-8", "replace").strip()
        comm = (root / "comm").read_text(encoding="utf-8", errors="replace").strip()
    except (OSError, PermissionError):
        return None
    try:
        executable = os.readlink(root / "exe")
    except (OSError, PermissionError):
        executable = ""
    return {
        "pid": int(pid),
        "role": role,
        "component": component,
        "cmdline": cmdline,
        "comm": comm,
        "executable": executable,
        "argv0": cmdline.split(" ", 1)[0] if cmdline else "",
    }


def monitoring_identities():
    return [
        {
            **process,
            "role": "monitoring",
            "argv0": process.get("argv0") or (process.get("cmdline", "").split(" ", 1)[0] if process.get("cmdline") else ""),
        }
        for process in discover_processes(MONITORING_COMPONENTS)
    ]


def descendant_pids(root_pid):
    result = []
    pending = [int(root_pid)]
    seen = set()
    while pending:
        pid = pending.pop()
        if pid in seen:
            continue
        seen.add(pid)
        try:
            text = (Path("/proc") / str(pid) / "task" / str(pid) / "children").read_text(encoding="utf-8").strip()
            children = [int(value) for value in text.split()] if text else []
        except (OSError, PermissionError, ValueError):
            children = []
        for child in children:
            if child not in seen:
                result.append(child)
                pending.append(child)
    return sorted(set(result))


def privileged_network_snapshot(pids):
    pids = sorted({str(int(pid)) for pid in pids}, key=int)
    if not pids:
        return {}
    base = ["/usr/bin/python3", str(NETWORK_PROBE)] + pids
    attempts = [(["/usr/bin/sudo", "-n"] + base, None)]
    password = os.environ.get("CCTO_SUDO_PASSWORD", "")
    if password:
        attempts.append((["/usr/bin/sudo", "-S", "-p", ""] + base, password + "\n"))
    for command, input_text in attempts:
        try:
            result = subprocess.run(command, input=input_text, capture_output=True, text=True, timeout=20, check=False)
            if result.returncode == 0:
                return json.loads(result.stdout)
        except (OSError, subprocess.SubprocessError, json.JSONDecodeError):
            continue
    return {}


def cpu_fields(stat, previous, now_monotonic, now_wall, last_sample_wall):
    start_epoch = process_start_epoch(stat)
    if previous and previous[0]["starttime_ticks"] == stat["starttime_ticks"]:
        old_stat, old_monotonic, _ = previous
        ticks = (stat["utime"] - old_stat["utime"]) + (stat["stime"] - old_stat["stime"])
        interval = max(now_monotonic - old_monotonic, 0.001)
        return round(max(0.0, ticks / clock_ticks()) / interval * 100.0, 6), round(interval, 6), "VALID_INTERVAL", start_epoch
    if start_epoch >= last_sample_wall - 1.0 and start_epoch <= now_wall:
        ticks = stat["utime"] + stat["stime"]
        interval = max(now_wall - start_epoch, 0.001)
        status = "PROCESS_START_INTERVAL" if start_epoch >= last_sample_wall else "PROCESS_START_DISCOVERY_OVERLAP"
        return round(max(0.0, ticks / clock_ticks()) / interval * 100.0, 6), round(interval, 6), status, start_epoch
    return "", "", "NO_VALID_BASELINE", start_epoch


def role_summary(rows, role, component=None):
    selected = [row for row in rows if row.get("role") == role and (component is None or row.get("component") == component)]
    timestamps = defaultdict(list)
    rss_timestamps = defaultdict(list)
    for row in selected:
        key = row["observed_at_unix_ms"]
        if row.get("cpu_percent") not in (None, ""):
            timestamps[key].append(float(row["cpu_percent"]))
        if row.get("rss_bytes") not in (None, ""):
            rss_timestamps[key].append(int(row["rss_bytes"]))
    cpu = [sum(values) for _, values in sorted(timestamps.items()) if values]
    rss = [sum(values) for _, values in sorted(rss_timestamps.items()) if values]
    return {
        "cpu_mean_percent": round(sum(cpu) / len(cpu), 6) if cpu else "",
        "cpu_p95_percent": percentile(cpu, 95),
        "cpu_peak_percent": max(cpu) if cpu else "",
        "ram_mean_bytes": round(sum(rss) / len(rss)) if rss else "",
        "ram_peak_bytes": max(rss) if rss else "",
        "cpu_samples": len(cpu),
        "ram_samples": len(rss),
    }


def summarize_resource_rows(rows, duration_s, host_cpu_count=None):
    host_cpu_count = max(1, host_cpu_count or os.cpu_count() or 1)
    result = {"sample_timestamps": len({row["observed_at_unix_ms"] for row in rows})}
    for name, role, component in [
        ("monitoring", "monitoring", None),
        ("collector", "monitoring", "otelcol-contrib"),
        ("node_exporter", "monitoring", "node_exporter"),
        ("victoriametrics", "monitoring", "victoria-metrics-prod"),
        ("grafana", "monitoring", "grafana"),
        ("controller", "controller", None),
        ("workload", "workload", None),
    ]:
        values = role_summary(rows, role, component)
        values["cpu_mean_percent_host"] = round(values["cpu_mean_percent"] / host_cpu_count, 6) if values["cpu_mean_percent"] != "" else ""
        values["cpu_p95_percent_host"] = round(values["cpu_p95_percent"] / host_cpu_count, 6) if values["cpu_p95_percent"] != "" else ""
        result[name] = values
    for component in MONITORING_COMPONENTS:
        selected = [row for row in rows if row.get("role") == "monitoring" and row.get("component") == component]
        rx = sum(int(row["network_rx_delta_bytes"]) for row in selected if row.get("network_rx_delta_bytes") not in (None, ""))
        tx = sum(int(row["network_tx_delta_bytes"]) for row in selected if row.get("network_tx_delta_bytes") not in (None, ""))
        statuses = {row.get("network_measurement_status", "") for row in selected}
        result[component + "_network"] = {
            "rx_bytes": rx,
            "tx_bytes": tx,
            "rx_mb_per_hour": round(rx / (1024 * 1024) * 3600.0 / duration_s, 6) if duration_s > 0 else "",
            "tx_mb_per_hour": round(tx / (1024 * 1024) * 3600.0 / duration_s, 6) if duration_s > 0 else "",
            "status": "NOT_VERIFIED" if not selected or "NOT_VERIFIED" in statuses else "PARTIAL" if statuses - {"VERIFIED"} else "VERIFIED",
            "boundary": "per-container network namespace counters; RX/TX reported separately and not summed across components",
            "namespaces": sorted({row.get("network_namespace", "") for row in selected if row.get("network_namespace")}),
        }
    result["incomplete_cpu_process_rows"] = sum(1 for row in rows if row.get("cpu_measurement_status") == "NO_VALID_BASELINE")
    return result


class ResourceMonitor:
    def __init__(self, controller_pid, interval_s=5.0, controller_tid=None):
        self.controller_pid = int(controller_pid)
        self.controller_tid = int(controller_tid or threading.get_native_id())
        self.interval_s = max(0.5, float(interval_s))
        self.rows = []
        self.stop_event = threading.Event()
        self.thread = None
        self._last = {}
        self._network_last = {}
        self._controller_network_namespace = ""
        self._workload_pid = None

    def _identities(self):
        identities = monitoring_identities()
        controller = process_identity(self.controller_pid, "controller", "wato_controller")
        if controller:
            controller["thread_id"] = self.controller_tid
            identities.append(controller)
        if self._workload_pid is not None:
            workload_pids = [self._workload_pid] + descendant_pids(self._workload_pid)
            for workload_pid in workload_pids:
                component = "workload_generator" if workload_pid == self._workload_pid else "workload_worker"
                workload = process_identity(workload_pid, "workload", component)
                if workload:
                    identities.append(workload)
        return identities

    def _stat(self, identity):
        return read_proc_stat(identity["pid"], identity.get("thread_id"))

    def _prime(self, identity):
        stat = self._stat(identity)
        if stat:
            self._last[identity["pid"]] = (stat, time.monotonic(), time.time())

    def _prime_network(self, identities):
        snapshot = privileged_network_snapshot([process["pid"] for process in identities])
        for process in identities:
            info = snapshot.get(str(process["pid"]), {})
            if info.get("status") != "VERIFIED":
                continue
            if process["role"] == "controller":
                self._controller_network_namespace = info["network_namespace"]
            if process["role"] == "monitoring":
                key = (process["component"], info["network_namespace"])
                self._network_last[key] = (info["rx_bytes"], info["tx_bytes"])

    def start(self):
        identities = self._identities()
        for identity in identities:
            self._prime(identity)
        self._prime_network(identities)
        self._last_sample_wall = time.time()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def register_workload(self, pid):
        self._workload_pid = int(pid)
        identity = process_identity(pid, "workload", "workload_generator")
        if identity:
            self._prime(identity)

    def _run(self):
        while not self.stop_event.is_set():
            if self.stop_event.wait(self.interval_s):
                break
            self.sample()

    def sample(self):
        now_monotonic = time.monotonic()
        now_wall = time.time()
        observed = datetime.now(timezone.utc)
        identities = self._identities()
        network = privileged_network_snapshot([process["pid"] for process in identities])
        current_network = {}
        emitted_namespaces = set()
        sample_rows = []
        for process in identities:
            pid = process["pid"]
            stat = self._stat(process)
            if not stat:
                continue
            cpu, cpu_elapsed, cpu_status, start_epoch = cpu_fields(
                stat,
                self._last.get(pid),
                now_monotonic,
                now_wall,
                self._last_sample_wall,
            )
            info = network.get(str(pid), {})
            rx_delta = ""
            tx_delta = ""
            namespace = info.get("network_namespace", "")
            network_status = info.get("status", "NOT_VERIFIED")
            if info.get("status") == "VERIFIED":
                if process["role"] == "controller":
                    self._controller_network_namespace = namespace
                    network_status = "HOST_SHARED_NOT_ATTRIBUTED"
                elif process["role"] == "workload":
                    network_status = "HOST_SHARED_NOT_ATTRIBUTED" if namespace == self._controller_network_namespace else "NOT_ATTRIBUTED"
                else:
                    key = (process["component"], namespace)
                    current_network[key] = (info["rx_bytes"], info["tx_bytes"])
                    if key in emitted_namespaces:
                        network_status = "SHARED_NAMESPACE_DEDUPLICATED"
                    elif key not in self._network_last:
                        if start_epoch >= self._last_sample_wall - 1.0:
                            rx_delta = info["rx_bytes"]
                            tx_delta = info["tx_bytes"]
                            network_status = "NEW_NAMESPACE_PROCESS_START"
                        else:
                            rx_delta = 0
                            tx_delta = 0
                            network_status = "NEW_NAMESPACE_BASELINE"
                    else:
                        old_rx, old_tx = self._network_last[key]
                        rx_delta = max(0, info["rx_bytes"] - old_rx)
                        tx_delta = max(0, info["tx_bytes"] - old_tx)
                        network_status = "VERIFIED" if info["rx_bytes"] >= old_rx and info["tx_bytes"] >= old_tx else "COUNTER_RESET"
                    emitted_namespaces.add(key)
            sample_rows.append(
                {
                    "observed_at_utc": utc_iso(observed),
                    "observed_at_unix_ms": int(observed.timestamp() * 1000),
                    "role": process["role"],
                    "component": process["component"],
                    "process_id": str(pid),
                    "thread_id": process.get("thread_id", ""),
                    "comm": process.get("comm", ""),
                    "executable": process.get("executable", ""),
                    "argv0": process.get("argv0", ""),
                    "cmdline": process.get("cmdline", ""),
                    "process_start_utc": utc_iso(start_epoch),
                    "utime_ticks": stat["utime"],
                    "stime_ticks": stat["stime"],
                    "starttime_ticks": stat["starttime_ticks"],
                    "cpu_elapsed_s": cpu_elapsed,
                    "cpu_measurement_status": cpu_status,
                    "cpu_percent": cpu,
                    "cpu_percent_host": round(cpu / max(1, os.cpu_count() or 1), 6) if cpu != "" else "",
                    "rss_bytes": stat["rss_pages"] * page_size(),
                    "network_namespace": namespace,
                    "network_rx_bytes_total": info.get("rx_bytes", ""),
                    "network_tx_bytes_total": info.get("tx_bytes", ""),
                    "network_rx_delta_bytes": rx_delta,
                    "network_tx_delta_bytes": tx_delta,
                    "network_measurement_status": network_status,
                }
            )
            self._last[pid] = (stat, now_monotonic, now_wall)
        self.rows.extend(sample_rows)
        self._network_last = current_network
        self._last_sample_wall = now_wall

    def stop(self):
        self.stop_event.set()
        if self.thread:
            self.thread.join(timeout=max(10.0, self.interval_s * 2))
        return self.rows
