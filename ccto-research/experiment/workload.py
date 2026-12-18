import argparse
import csv
import json
import multiprocessing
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


def cpu_process_worker(duration_s, intensity, rng_seed):
    rng = random.Random(rng_seed)
    cycle = 0.05
    deadline = time.monotonic() + max(0.0, duration_s)
    while time.monotonic() < deadline:
        busy = cycle * max(0.0, min(1.0, intensity))
        busy_deadline = time.perf_counter() + busy
        while time.perf_counter() < busy_deadline:
            _ = rng.random() * rng.random()
        time.sleep(max(0.0, cycle - busy))


def run_cpu_spike(duration_s, intensity, threads):
    workers = []
    for index in range(max(1, threads)):
        worker = multiprocessing.Process(target=cpu_process_worker, args=(duration_s, intensity, index + 1), daemon=True)
        worker.start()
        workers.append(worker)
    deadline = time.monotonic() + max(0.0, duration_s)
    try:
        while any(worker.is_alive() for worker in workers) and not STOP.is_set() and time.monotonic() < deadline:
            STOP.wait(0.05)
    finally:
        STOP.set()
        for worker in workers:
            if worker.is_alive():
                worker.terminate()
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


def estimated_cpu_percent(intensity, threads, host_cpus=16):
    """Estimate host CPU utilisation percent for a load of threads x intensity.

    Each worker thread occupies `intensity` of one logical CPU, so the host-wide
    utilisation is threads * intensity / host_cpus * 100.
    """
    host_cpus = max(1, int(host_cpus or 1))
    return round(100.0 * (max(1, int(threads)) * max(0.0, float(intensity))) / host_cpus, 3)


def validate_event_plan(plan, duration_s, host_cpus=16):
    """Validate a V4 windowed event plan before any run is executed.

    The plan must make every detection metric identifiable in every workload:
    at least one positive window (so recall, precision, FNR and delay exist) and at
    least one negative window (so FPR has a true-negative denominator).
    """
    errors = []
    warnings = []
    summary = {}
    if not isinstance(plan, dict):
        return {"valid": False, "errors": ["event plan must be a JSON object"], "warnings": [], "summary": {}}
    loads = plan.get("loads") or {}
    windows = plan.get("windows") or []
    if not loads:
        errors.append("event plan must define loads")
    if not windows:
        errors.append("event plan must define windows")
        return {"valid": False, "errors": errors, "warnings": warnings, "summary": summary}
    detector_threshold = float(plan.get("detector_threshold_percent", 80.0))
    controller_threshold = float(plan.get("controller_threshold_percent", 85.0))
    max_interval = float(plan.get("max_candidate_interval_s", 30.0))
    host_cpus = int(plan.get("host_cpus", host_cpus or 16))

    total = 0.0
    labels = []
    classes = []
    for index, window in enumerate(windows):
        label = str(window.get("label", "")).lower()
        load_name = str(window.get("load", ""))
        seconds = float(window.get("seconds", 0) or 0)
        classes.append(str(window.get("class", "")))
        if label not in {"positive", "negative", "guard"}:
            errors.append("window {}: label must be positive, negative or guard".format(index))
        if load_name not in loads:
            errors.append("window {}: unknown load '{}'".format(index, load_name))
        if seconds <= 0:
            errors.append("window {}: seconds must be positive".format(index))
        total += seconds
        labels.append(label)
    if abs(total - float(duration_s)) > 1.0:
        errors.append("window seconds sum {:.3f} does not match duration {:.3f}".format(total, float(duration_s)))
    positives = labels.count("positive")
    negatives = labels.count("negative")
    if positives == 0:
        errors.append("event plan must contain at least one positive window")
    if negatives == 0:
        errors.append("event plan must contain at least one negative window")

    load_estimates = {}
    for name, spec in loads.items():
        estimate = estimated_cpu_percent(spec.get("intensity", 0.0), spec.get("threads", 1), host_cpus)
        load_estimates[name] = estimate
    baseline_name = plan.get("baseline_load", "baseline")
    incident_name = plan.get("incident_load", "incident")
    # Guard windows separate every positive window from the negative window that
    # follows it. Without a guard the first independent /proc/stat observation inside
    # a negative window still covers the tail of the ending incident, so the
    # quiescence check rejects windows that are in fact quiet (V4 pilot defect D1).
    guards = labels.count("guard")
    for index, (window, label) in enumerate(zip(windows, labels)):
        if label == "guard":
            if str(window.get("load", "")) != baseline_name:
                errors.append("window {}: guard window must use the baseline load".format(index))
            if index == 0 or labels[index - 1] != "positive":
                errors.append("window {}: guard window must follow a positive window".format(index))
            if index + 1 >= len(labels) or labels[index + 1] != "negative":
                errors.append("window {}: guard window must be immediately followed by a negative window".format(index))
        elif label == "negative" and index > 0 and labels[index - 1] == "positive":
            errors.append(
                "window {}: negative window directly follows a positive window; a guard window is required "
                "between them so the quiescence check only sees baseline CPU".format(index)
            )
    if positives and negatives and guards == 0:
        errors.append("event plan must insert a guard window between its positive and negative windows")
    if baseline_name in load_estimates and load_estimates[baseline_name] >= detector_threshold:
        errors.append(
            "baseline load {} estimates {:.2f}% CPU which is not below the detector threshold {:.2f}%; "
            "negative windows would not be true negatives".format(baseline_name, load_estimates[baseline_name], detector_threshold)
        )
    if incident_name in load_estimates and load_estimates[incident_name] < controller_threshold:
        errors.append(
            "incident load {} estimates {:.2f}% CPU which is below the controller event threshold {:.2f}%; "
            "the adaptive controller would not react to the incident".format(incident_name, load_estimates[incident_name], controller_threshold)
        )
    if "short" in classes:
        short_seconds = [
            float(window.get("seconds", 0) or 0)
            for window, class_name in zip(windows, classes)
            if class_name == "short"
        ]
        for seconds in short_seconds:
            if seconds >= max_interval:
                warnings.append(
                    "short event of {:.1f}s is not shorter than the longest candidate interval {:.1f}s; "
                    "it cannot reveal scrape-interval aliasing".format(seconds, max_interval)
                )
    summary.update(
        {
            "total_window_s": round(total, 3),
            "positive_windows": positives,
            "negative_windows": negatives,
            "guard_windows": guards,
            "window_classes": sorted(set(classes)),
            "load_estimates_percent": load_estimates,
            "detector_threshold_percent": detector_threshold,
            "controller_threshold_percent": controller_threshold,
        }
    )
    return {"valid": not errors, "errors": errors, "warnings": warnings, "summary": summary}


def load_event_plan(path):
    plan = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(plan.get("plan"), dict):
        plan = dict(plan["plan"])
    return plan


def run_v4_windowed(args, plan):
    """Execute the V4 windowed event schedule.

    Every workload runs the same schedule of alternating positive and negative windows,
    so Recall, Precision, FPR, FNR and Detection Delay are identifiable in every
    compared condition. The generator's own signal file records the schedule for audit;
    the evaluation detector never uses it, so detection evidence stays independent.
    """
    signal_file = args.signal_file
    signal_name = args.signal_name
    labels = {"experiment_id": args.experiment_id, "run_id": args.run_id, "target": args.target}
    loads = plan["loads"]
    windows = plan["windows"]
    start = time.monotonic()
    end_time = start + float(args.duration)
    events = []
    window_offset = 0.0
    for index, window in enumerate(windows):
        window_start_offset = window_offset
        window_offset += float(window.get("seconds", 0) or 0)
        load = loads[str(window.get("load", ""))]
        intensity = float(load.get("intensity", 0.0))
        threads = max(1, int(load.get("threads", 1)))
        label = str(window.get("label", "")).lower()
        event_class = str(window.get("class", ""))
        duration = max(0.0, window_offset - window_start_offset)
        while not STOP.is_set() and time.monotonic() - start < window_start_offset:
            write_ccto_signal(signal_file, signal_name, 0.0, labels)
            STOP.wait(0.25)
        if STOP.is_set() or time.monotonic() >= end_time:
            break
        event_start = utc_iso()
        signal_val = 1.0 if label == "positive" else 0.0
        write_ccto_signal(signal_file, signal_name, signal_val, labels)
        remaining = max(0.0, min(window_offset, float(args.duration)) - (time.monotonic() - start))

        def run_window(_duration=remaining, _intensity=intensity, _threads=threads):
            if _duration > 0:
                run_cpu_spike(_duration, _intensity, _threads)

        STOP.clear()
        worker = threading.Thread(target=run_window, daemon=True)
        worker.start()
        deadline = time.monotonic() + remaining
        while worker.is_alive() and time.monotonic() < deadline:
            write_ccto_signal(signal_file, signal_name, signal_val, labels)
            worker.join(timeout=0.5)
        STOP.set()
        worker.join(timeout=3)
        STOP.clear()
        event_end = utc_iso()
        write_ccto_signal(signal_file, signal_name, 0.0, labels)
        notes = json.dumps(
            {
                "quality_label": label,
                "event_class": event_class,
                "window_s": duration,
                "load": str(window.get("load", "")),
                "intensity": intensity,
                "threads": threads,
                "estimated_cpu_percent": estimated_cpu_percent(intensity, threads, plan.get("host_cpus", 16)),
                "window_index": index,
                "window_design": "v4_windowed_v1",
            },
            sort_keys=True,
        )
        write_event(
            args.events_file,
            args.experiment_id,
            args.run_id,
            "cpu_spike" if label == "positive" else "normal",
            event_start,
            event_end,
            "high" if label == "positive" else "low",
            args.target,
            notes,
            quality_label=label,
        )
        events.append(
            {
                "quality_label": label,
                "event_class": event_class,
                "event_type": "cpu_spike" if label == "positive" else "normal",
                "start_utc": event_start,
                "end_utc": event_end,
                "window_s": duration,
            }
        )
    while not STOP.is_set() and time.monotonic() < end_time:
        write_ccto_signal(signal_file, signal_name, 0.0, labels)
        STOP.wait(0.25)
    write_ccto_signal(signal_file, signal_name, 0.0, labels)
    return {"mode": "v4_windowed", "events": events, "signal_file": signal_file, "signal_name": signal_name}


def run_v4_ramp(args, plan):
    """Execute a workload ramp so the controller makes several interval transitions.

    The ramp steps the background load through the plan's load levels while repeating
    the positive and negative incident windows, which is the only way to make the
    hysteresis, cooldown and rollback behaviour observable inside a single run.
    """
    signal_file = args.signal_file
    signal_name = args.signal_name
    labels = {"experiment_id": args.experiment_id, "run_id": args.run_id, "target": args.target}
    loads = plan["loads"]
    windows = plan["windows"]
    ramp_loads = [str(name) for name in plan.get("ramp_load_sequence", []) if name in loads]
    if len(ramp_loads) < 2:
        raise ValueError("ramp plan requires at least two distinct ramp_load_sequence entries")
    start = time.monotonic()
    end_time = start + float(args.duration)
    events = []
    offset = 0.0
    ramp_position = 0
    for index, window in enumerate(windows):
        seconds = float(window.get("seconds", 0) or 0)
        label = str(window.get("label", "")).lower()
        event_class = str(window.get("class", ""))
        # The ramp alternates the background load across windows while keeping the
        # incident windows at their planned load. Guard windows always run the
        # baseline load and do not advance the ramp sequence, so inserting them
        # keeps the original background-load alignment.
        if label == "guard":
            load_name = str(plan.get("baseline_load", "baseline"))
            base_load_name = load_name
        else:
            ramp_index = ramp_position % len(ramp_loads)
            ramp_position += 1
            base_load_name = ramp_loads[ramp_index]
            if label == "positive":
                load_name = str(window.get("load", "incident"))
            else:
                load_name = base_load_name
        load = loads[load_name]
        intensity = float(load.get("intensity", 0.0))
        threads = max(1, int(load.get("threads", 1)))
        window_start_offset = offset
        offset += seconds
        while not STOP.is_set() and time.monotonic() - start < window_start_offset:
            write_ccto_signal(signal_file, signal_name, 0.0, labels)
            STOP.wait(0.25)
        if STOP.is_set() or time.monotonic() >= end_time:
            break
        event_start = utc_iso()
        signal_val = 1.0 if label == "positive" else 0.0
        write_ccto_signal(signal_file, signal_name, signal_val, labels)
        remaining = max(0.0, min(offset, float(args.duration)) - (time.monotonic() - start))

        def run_window(_duration=remaining, _intensity=intensity, _threads=threads):
            if _duration > 0:
                run_cpu_spike(_duration, _intensity, _threads)

        STOP.clear()
        worker = threading.Thread(target=run_window, daemon=True)
        worker.start()
        deadline = time.monotonic() + remaining
        while worker.is_alive() and time.monotonic() < deadline:
            write_ccto_signal(signal_file, signal_name, signal_val, labels)
            worker.join(timeout=0.5)
        STOP.set()
        worker.join(timeout=3)
        STOP.clear()
        event_end = utc_iso()
        write_ccto_signal(signal_file, signal_name, 0.0, labels)
        notes = json.dumps(
            {
                "quality_label": label,
                "event_class": event_class,
                "window_s": seconds,
                "load": load_name,
                "ramp_load": base_load_name,
                "intensity": intensity,
                "threads": threads,
                "estimated_cpu_percent": estimated_cpu_percent(intensity, threads, plan.get("host_cpus", 16)),
                "window_index": index,
                "window_design": "v4_ramp_v1",
            },
            sort_keys=True,
        )
        write_event(
            args.events_file,
            args.experiment_id,
            args.run_id,
            "cpu_spike" if label == "positive" else "normal",
            event_start,
            event_end,
            "high" if label == "positive" else "low",
            args.target,
            notes,
            quality_label=label,
        )
        events.append(
            {
                "quality_label": label,
                "event_class": event_class,
                "event_type": "cpu_spike" if label == "positive" else "normal",
                "start_utc": event_start,
                "end_utc": event_end,
                "window_s": seconds,
                "load": load_name,
            }
        )
    while not STOP.is_set() and time.monotonic() < end_time:
        write_ccto_signal(signal_file, signal_name, 0.0, labels)
        STOP.wait(0.25)
    write_ccto_signal(signal_file, signal_name, 0.0, labels)
    return {"mode": "v4_ramp", "events": events, "ramp_load_sequence": ramp_loads, "signal_file": signal_file, "signal_name": signal_name}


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
    parser.add_argument("--type", choices=["idle", "normal", "low", "medium", "high", "cpu_spike", "memory_pressure", "disk_write", "network_get", "scheduled", "v4_windowed", "v4_ramp"], required=True)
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
    parser.add_argument("--v4-plan", default="", help="path to a V4 event plan JSON (required for --type v4_windowed and --type v4_ramp)")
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
    elif args.type in {"low", "medium", "high"}:
        run_cpu_spike(args.duration, args.intensity, args.threads)
    elif args.type == "cpu_spike":
        labels = {"experiment_id": args.experiment_id, "run_id": args.run_id, "target": args.target}
        write_ccto_signal(args.signal_file, args.signal_name, 1.0, labels)
        try:
            run_cpu_spike(args.duration, args.intensity, args.threads)
        finally:
            write_ccto_signal(args.signal_file, args.signal_name, 0.0, labels)
    elif args.type == "memory_pressure":
        run_memory_pressure(args.duration, args.memory_mb)
    elif args.type == "disk_write":
        path = run_disk_write(args.duration, args.file_size_mb, args.workdir, args.keep_file)
        details = {"path": path, "kept": args.keep_file}
    elif args.type == "network_get":
        details = run_network_get(args.duration, args.url, args.rate, args.allow_external)
    elif args.type == "scheduled":
        details = run_scheduled(args)
    elif args.type == "v4_windowed":
        if not args.v4_plan:
            raise ValueError("--v4-plan is required for --type v4_windowed")
        plan = load_event_plan(args.v4_plan)
        validation = validate_event_plan(plan, args.duration)
        if not validation["valid"]:
            raise ValueError("invalid V4 event plan: " + "; ".join(validation["errors"]))
        details = run_v4_windowed(args, plan)
        details["event_plan_validation"] = validation
    elif args.type == "v4_ramp":
        if not args.v4_plan:
            raise ValueError("--v4-plan is required for --type v4_ramp")
        plan = load_event_plan(args.v4_plan)
        validation = validate_event_plan(plan, args.duration)
        if not validation["valid"]:
            raise ValueError("invalid V4 event plan: " + "; ".join(validation["errors"]))
        details = run_v4_ramp(args, plan)
        details["event_plan_validation"] = validation

    ended = datetime.now(timezone.utc)
    end_utc = utc_iso(ended)
    if args.type not in {"scheduled", "v4_windowed", "v4_ramp"}:
        severity = "none" if args.type in {"idle", "normal"} else ("low" if args.intensity < 0.4 else "high" if args.intensity > 0.8 else "medium")
        notes = json.dumps({"duration_s": args.duration, "intensity": args.intensity, "threads": args.threads, "details": details}, sort_keys=True)
        quality_label = "positive" if args.type in {"cpu_spike", "high"} else ("negative" if args.type in {"idle", "normal", "low", "medium"} else "")
        write_event(args.events_file, args.experiment_id, args.run_id, args.type, start_utc, end_utc, severity, args.target, notes, quality_label=quality_label)
    print(json.dumps({"status": "completed", "start_utc": start_utc, "end_utc": end_utc, "details": details}, sort_keys=True))


if __name__ == "__main__":
    main()
