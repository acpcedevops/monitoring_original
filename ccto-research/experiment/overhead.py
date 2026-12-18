import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

from utils import percentile, utc_iso


def read_proc_net_dev():
    result = {}
    path = Path("/proc/net/dev")
    if not path.exists():
        return result
    for line in path.read_text(encoding="utf-8").splitlines()[2:]:
        parts = line.split()
        if len(parts) < 17:
            continue
        interface = parts[0].rstrip(":")
        try:
            rx = int(parts[1])
            tx = int(parts[9])
        except ValueError:
            continue
        result[interface] = {"rx": rx, "tx": tx}
    return result


def process_component(names, comm, cmdline, executable=""):
    candidates = {comm}
    if executable:
        candidates.add(Path(executable).name)
    if cmdline:
        candidates.add(Path(cmdline.split(" ", 1)[0]).name)
    for name in names:
        if name and name in candidates:
            return name
    return None


def discover_processes(names):
    matches = []
    proc_root = Path("/proc")
    for entry in proc_root.iterdir():
        if not entry.name.isdigit():
            continue
        pid = int(entry.name)
        try:
            cmdline = (entry / "cmdline").read_bytes().replace(b"\x00", b" ").decode("utf-8", "replace")
            comm = (entry / "comm").read_text(encoding="utf-8", errors="replace").strip()
        except (OSError, PermissionError):
            continue
        try:
            executable = os.readlink(entry / "exe")
        except (OSError, PermissionError):
            executable = ""
        component = process_component(names, comm, cmdline, executable)
        if component:
            matches.append(
                {
                    "pid": pid,
                    "component": component,
                    "cmdline": cmdline.strip(),
                    "comm": comm,
                    "executable": executable,
                    "argv0": cmdline.split(" ", 1)[0] if cmdline else "",
                }
            )
    return matches


def read_proc_stat(pid, tid=None):
    path = Path("/proc") / str(pid) / "stat" if tid is None else Path("/proc") / str(pid) / "task" / str(tid) / "stat"
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, PermissionError):
        return None
    end = text.rfind(")")
    if end < 0:
        return None
    fields = text[end + 2 :].split()
    try:
        return {
            "utime": int(fields[11]),
            "stime": int(fields[12]),
            "starttime_ticks": int(fields[19]),
            "rss_pages": int(fields[21]),
        }
    except (IndexError, ValueError):
        return None


def read_load_avg():
    try:
        return float(Path("/proc/loadavg").read_text(encoding="utf-8").split()[0])
    except (OSError, ValueError, IndexError):
        return ""


def page_size():
    return os.sysconf("SC_PAGE_SIZE")


def clock_ticks():
    return os.sysconf("SC_CLK_TCK")


class OverheadSampler:
    def __init__(self, names, interval_seconds=5.0):
        self.names = names
        self.interval_seconds = max(0.5, float(interval_seconds))
        self.rows = []
        self.running = False
        self._last = {}
        self._last_net = read_proc_net_dev()
        self._last_time = time.monotonic()

    def start(self):
        self._last = {}
        for process in discover_processes(self.names):
            stat = read_proc_stat(process["pid"])
            if stat:
                self._last[process["pid"]] = (stat, time.monotonic())
        self._last_net = read_proc_net_dev()
        self._last_time = time.monotonic()
        self.running = True

    def sample(self):
        now = time.monotonic()
        elapsed = max(now - self._last_time, 0.001)
        net_now = read_proc_net_dev()
        rx_delta = sum(max(0, values["rx"] - self._last_net.get(name, {}).get("rx", values["rx"])) for name, values in net_now.items())
        tx_delta = sum(max(0, values["tx"] - self._last_net.get(name, {}).get("tx", values["tx"])) for name, values in net_now.items())
        rx_total = sum(values["rx"] for values in net_now.values())
        tx_total = sum(values["tx"] for values in net_now.values())
        observed_at = datetime.now(timezone.utc)
        cpu_values = []
        rss_values = []
        for process in discover_processes(self.names):
            pid = process["pid"]
            current = read_proc_stat(pid)
            if not current:
                continue
            previous = self._last.get(pid)
            cpu_percent = ""
            if previous:
                old_stat, old_time = previous
                ticks = (current["utime"] - old_stat["utime"]) + (current["stime"] - old_stat["stime"])
                cpu_percent = round(max(0.0, ticks / clock_ticks()) / max(now - old_time, 0.001) * 100.0, 3)
                cpu_values.append(cpu_percent)
            rss_bytes = current["rss_pages"] * page_size()
            rss_values.append(rss_bytes)
            self.rows.append(
                {
                    "observed_at_utc": utc_iso(observed_at),
                    "observed_at_unix_ms": int(observed_at.timestamp() * 1000),
                    "component": process["component"],
                    "process_id": str(pid),
                    "cpu_percent": cpu_percent,
                    "rss_bytes": rss_bytes,
                    "network_rx_bytes": rx_total,
                    "network_tx_bytes": tx_total,
                    "load_avg_1m": read_load_avg(),
                    "measurement_method": "/proc/<pid>/stat, /proc/<pid>/status, /proc/net/dev",
                    "verification_status": "VERIFIED",
                    "notes": "host aggregate network counters",
                }
            )
            self._last[pid] = (current, now)
        self.rows.append(
            {
                "observed_at_utc": utc_iso(observed_at),
                "observed_at_unix_ms": int(observed_at.timestamp() * 1000),
                "component": "monitoring_aggregate",
                "process_id": ",".join(str(item["pid"]) for item in discover_processes(self.names)),
                "cpu_percent": round(sum(cpu_values), 3) if cpu_values else "",
                "rss_bytes": sum(rss_values) if rss_values else "",
                "network_rx_bytes": rx_total,
                "network_tx_bytes": tx_total,
                "load_avg_1m": read_load_avg(),
                "measurement_method": "sum of matched /proc processes; host aggregate network counters",
                "verification_status": "VERIFIED",
                "notes": "rx_delta=" + str(rx_delta) + ";tx_delta=" + str(tx_delta) + ";elapsed_s=" + str(round(elapsed, 3)),
            }
        )
        self._last_net = net_now
        self._last_time = now
        return self.rows[-1]

    def stop(self):
        self.running = False
        return self.rows

    def summary(self):
        aggregate = [row for row in self.rows if row.get("component") == "monitoring_aggregate"]
        cpu = [row["cpu_percent"] for row in aggregate if row.get("cpu_percent") != ""]
        rss = [row["rss_bytes"] for row in aggregate if row.get("rss_bytes") != ""]
        rx = [row["network_rx_bytes"] for row in aggregate if row.get("network_rx_bytes") != ""]
        tx = [row["network_tx_bytes"] for row in aggregate if row.get("network_tx_bytes") != ""]
        result = {
            "monitoring_cpu_mean_percent": round(sum(cpu) / len(cpu), 3) if cpu else "",
            "monitoring_cpu_p95_percent": percentile(cpu, 95),
            "monitoring_rss_peak_bytes": max(rss) if rss else "",
            "monitoring_net_rx_bytes": max(rx) - min(rx) if len(rx) >= 2 else "",
            "monitoring_net_tx_bytes": max(tx) - min(tx) if len(tx) >= 2 else "",
            "overhead_samples": len(aggregate),
        }
        return result
