import argparse
import csv
import json
import os
import random
import signal
import threading
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from utils import ensure_dir, sha256_text, utc_iso


STOP = threading.Event()


def handle_signal(signum, frame):
    STOP.set()


EVENT_FIELDS = ["experiment_id", "run_id", "event_id", "event_type", "start_utc", "end_utc", "severity", "target", "quality_label", "notes"]


def write_event(path, experiment_id, run_id, event_type, start_utc, end_utc, severity, target, notes, quality_label=""):
    ensure_dir(Path(path).parent)
    exists = Path(path).exists() and Path(path).stat().st_size > 0
    with open(path, "a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=EVENT_FIELDS)
        if not exists:
            writer.writeheader()
        writer.writerow(
            {
                "experiment_id": experiment_id,
                "run_id": run_id,
                "event_id": "EVT-" + sha256_text(run_id + event_type + start_utc + str(quality_label))[:12],
                "event_type": event_type,
                "start_utc": start_utc,
                "end_utc": end_utc,
                "severity": severity,
                "target": target,
                "quality_label": quality_label,
                "notes": notes,
            }
        )


def cpu_worker(intensity, rng_seed):
    rng = random.Random(rng_seed)
    cycle = 0.05
    while not STOP.is_set():
        busy = cycle * max(0.0, min(1.0, intensity))
        deadline = time.perf_counter() + busy
        while time.perf_counter() < deadline and not STOP.is_set():
            _ = rng.random() * rng.random()
        STOP.wait(max(0.0, cycle - busy))


def run_cpu_spike(duration_s, intensity, threads):
    workers = []
    for index in range(max(1, threads)):
        worker = threading.Thread(target=cpu_worker, args=(intensity, index + 1), daemon=True)
        worker.start()
        workers.append(worker)
    STOP.wait(duration_s)
    STOP.set()
    for worker in workers:
        worker.join(timeout=2)


def run_memory_pressure(duration_s, memory_mb):
    chunks = []
    total = max(0, memory_mb) * 1024 * 1024
    chunk_size = min(16 * 1024 * 1024, max(1024 * 1024, total // 16 or 1024 * 1024))
    allocated = 0
    while allocated < total and not STOP.is_set():
        size = min(chunk_size, total - allocated)
        chunks.append(bytearray(size))
        for offset in range(0, size, 4096):
            chunks[-1][offset] = 1
        allocated += size
        STOP.wait(0.01)
    STOP.wait(max(0.0, duration_s - (time.monotonic() % 1)))
    STOP.set()
    chunks.clear()


def run_disk_write(duration_s, file_size_mb, workdir, keep_file):
    ensure_dir(workdir)
    path = Path(workdir) / ("ccto-load-" + str(os.getpid()) + ".bin")
    remaining = max(0, file_size_mb) * 1024 * 1024
    block = os.urandom(min(1024 * 1024, max(4096, remaining or 4096)))
    started = time.monotonic()
    with open(path, "wb") as handle:
        while remaining > 0 and not STOP.is_set() and time.monotonic() - started < duration_s:
            chunk = block[: min(len(block), remaining)]
            handle.write(chunk)
            remaining -= len(chunk)
        handle.flush()
        os.fsync(handle.fileno())
    while time.monotonic() - started < duration_s and not STOP.is_set():
        STOP.wait(0.1)
    if not keep_file:
        path.unlink(missing_ok=True)
    return str(path)


def run_network_get(duration_s, url, rate_per_s, allow_external):
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        raise ValueError("network_get URL must use http or https")
    hostname = parsed.hostname or ""
    if not allow_external and hostname not in {"localhost", "127.0.0.1", "::1"}:
        raise ValueError("external URL blocked; pass --allow-external-url only with approval")
    interval = 1.0 / max(0.01, rate_per_s)
    started = time.monotonic()
    responses = 0
    failures = 0
    while time.monotonic() - started < duration_s and not STOP.is_set():
        request = urllib.request.Request(url, headers={"User-Agent": "ccto-workload/1.0"})
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                response.read(4096)
                responses += 1
        except Exception:
            failures += 1
        STOP.wait(interval)
    return {"responses": responses, "failures": failures}


def write_ccto_signal(path, metric_name, value, labels):
    ensure_dir(Path(path).parent)
    label_text = ",".join(f'{k}="{v}"' for k, v in sorted(labels.items()))
    content = f"# HELP {metric_name} CCTO quality validation signal\n# TYPE {metric_name} gauge\n{metric_name}{{{label_text}}} {float(value)}\n"
    Path(path).write_text(content, encoding="utf-8")


def clear_ccto_signal(path):
    p = Path(path)
    if p.exists():
        p.unlink()


def run_scheduled(args):
    signal_file = args.signal_file
    signal_name = args.signal_name
    labels = {"experiment_id": args.experiment_id, "run_id": args.run_id, "target": args.target}
    start = time.monotonic()
    end_time = start + float(args.duration)
    # Q1-friendly window design: each labeled window must cover >=3 scrape samples at 15-30s.
    # With 180s duration: positive 15-75s (60s), negative 90-150s (60s), trailing idle.
    positive = [15.0, min(float(args.duration) - 15.0, 75.0)]
    negative = [90.0, min(float(args.duration) - 5.0, 150.0)]
    events = []
    plan = [
        ("positive", "cpu_spike", positive, args.intensity, max(1, args.threads)),
        ("negative", "normal", negative, min(0.15, args.intensity), 1),
    ]
    for quality_label, event_type, window, intensity, threads in plan:
        if window[1] <= window[0] or window[0] >= args.duration:
            continue
        while not STOP.is_set() and time.monotonic() - start < window[0]:
            write_ccto_signal(signal_file, signal_name, 0.0, labels)
            STOP.wait(0.5)
        if STOP.is_set() or time.monotonic() >= end_time:
            break
        event_start = utc_iso()
        signal_val = 1.0 if quality_label == "positive" else 0.0
        write_ccto_signal(signal_file, signal_name, signal_val, labels)
        duration = max(0.0, min(window[1], args.duration) - (time.monotonic() - start))
        def run_window(_duration=duration, _intensity=intensity, _threads=threads, _event_type=event_type):
            if _event_type == "cpu_spike":
                run_cpu_spike(_duration, _intensity, _threads)
            else:
                time.sleep(_duration)
        STOP.clear()
        t = threading.Thread(target=run_window, daemon=True)
        t.start()
        deadline = time.monotonic() + duration
        while t.is_alive() and time.monotonic() < deadline:
            write_ccto_signal(signal_file, signal_name, signal_val, labels)
            t.join(timeout=1.0)
        STOP.set()
        t.join(timeout=2)
        STOP.clear()
        event_end = utc_iso()
        write_ccto_signal(signal_file, signal_name, 0.0, labels)
        write_event(args.events_file, args.experiment_id, args.run_id, event_type, event_start, event_end,
                    "high" if quality_label == "positive" else "low", args.target,
                    json.dumps({"quality_label": quality_label, "window_s": window, "signal": signal_name, "window_design": "gte_3x_scrape_at_30s"}, sort_keys=True),
                    quality_label=quality_label)
        events.append({"quality_label": quality_label, "event_type": event_type, "start_utc": event_start, "end_utc": event_end})
    while not STOP.is_set() and time.monotonic() < end_time:
        write_ccto_signal(signal_file, signal_name, 0.0, labels)
        STOP.wait(0.5)
    write_ccto_signal(signal_file, signal_name, 0.0, labels)
    return {"mode": "scheduled", "events": events, "signal_file": signal_file, "signal_name": signal_name}


def main():
    parser = argparse.ArgumentParser(description="Safe configurable workload generator")
    parser.add_argument("--type", choices=["idle", "normal", "cpu_spike", "memory_pressure", "disk_write", "network_get", "scheduled"], required=True)
    parser.add_argument("--experiment-id", required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--target", default="local")
    parser.add_argument("--events-file", required=True)
    parser.add_argument("--duration", type=float, default=60.0)
    parser.add_argument("--intensity", type=float, default=0.6)
    parser.add_argument("--threads", type=int, default=2)
    parser.add_argument("--memory-mb", type=int, default=128)
    parser.add_argument("--file-size-mb", type=int, default=128)
    parser.add_argument("--url", default="http://127.0.0.1:9100/metrics")
    parser.add_argument("--rate", type=float, default=2.0)
    parser.add_argument("--workdir", default="results/tmp")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--keep-file", action="store_true")
    parser.add_argument("--allow-external-url", action="store_true")
    parser.add_argument("--signal-file", default=str(Path(__file__).resolve().parent.parent / "results" / "textfile" / "ccto_workload_signal.prom"))
    parser.add_argument("--signal-name", default="ccto_workload_event_active")
    args = parser.parse_args()

    signal.signal(signal.SIGTERM, handle_signal)
    signal.signal(signal.SIGINT, handle_signal)

    if args.duration <= 0:
        raise ValueError("--duration must be positive")
    if not 0.0 <= args.intensity <= 1.0:
        raise ValueError("--intensity must be between 0 and 1")
    if args.threads < 1 or args.threads > 64:
        raise ValueError("--threads must be between 1 and 64")
    if args.memory_mb < 1 or args.memory_mb > 4096:
        raise ValueError("--memory-mb must be between 1 and 4096")
    if args.file_size_mb < 1 or args.file_size_mb > 4096:
        raise ValueError("--file-size-mb must be between 1 and 4096")

    started = datetime.now(timezone.utc)
    start_utc = utc_iso(started)
    details = {}
    if args.type == "idle":
        STOP.wait(args.duration)
    elif args.type == "normal":
        run_cpu_spike(args.duration, min(0.15, args.intensity), max(1, min(args.threads, 2)))
    elif args.type == "cpu_spike":
        run_cpu_spike(args.duration, args.intensity, args.threads)
    elif args.type == "memory_pressure":
        run_memory_pressure(args.duration, args.memory_mb)
    elif args.type == "disk_write":
        path = run_disk_write(args.duration, args.file_size_mb, args.workdir, args.keep_file)
        details = {"path": path, "kept": args.keep_file}
    elif args.type == "network_get":
        details = run_network_get(args.duration, args.url, args.rate, args.allow_external)
    elif args.type == "scheduled":
        details = run_scheduled(args)

    ended = datetime.now(timezone.utc)
    end_utc = utc_iso(ended)
    if args.type != "scheduled":
        severity = "none" if args.type in {"idle", "normal"} else ("low" if args.intensity < 0.4 else "high" if args.intensity > 0.8 else "medium")
        notes = json.dumps({"duration_s": args.duration, "intensity": args.intensity, "threads": args.threads, "details": details}, sort_keys=True)
        quality_label = "positive" if args.type == "cpu_spike" else ("negative" if args.type in {"idle", "normal"} else "")
        write_event(args.events_file, args.experiment_id, args.run_id, args.type, start_utc, end_utc, severity, args.target, notes, quality_label=quality_label)
    print(json.dumps({"status": "completed", "start_utc": start_utc, "end_utc": end_utc, "details": details}, sort_keys=True))


if __name__ == "__main__":
    main()
