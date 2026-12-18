import argparse
import json
import os
import random
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKSPACE = ROOT.parent
sys.path.insert(0, str(ROOT / "experiment"))
sys.path.insert(0, str(ROOT / "scripts"))

from utils import ensure_dir, read_json, utc_iso, write_json

DEFAULT_EVIDENCE_ROOT = WORKSPACE / "research" / "evidence" / "new_wato_live_experiments"
DONE_STATUSES = {"COMPLETED", "SKIPPED"}


def disk_free_bytes(path):
    try:
        return shutil.disk_usage(str(path)).free
    except OSError:
        return 0


def build_tasks(matrix, mode, seed):
    configs = list(matrix.get("configs", []))
    if mode == "pilot":
        configs = [config for config in configs if config.get("mode") == "adaptive"]
        repeats = 1
    else:
        repeats = int(matrix.get("repeats", 5))
    tasks = []
    for config in configs:
        for workload_spec in matrix.get("workloads", []):
            workload = workload_spec if isinstance(workload_spec, dict) else {"workload_type": workload_spec}
            workload_type = workload["workload_type"]
            for repeat in range(1, repeats + 1):
                run_id = "RUN-WATO-{}-{}-R{:02d}".format(config["config_id"], workload_type.upper(), repeat)
                tasks.append(
                    {
                        "config_id": config["config_id"],
                        "mode": config["mode"],
                        "interval_s": float(config["interval_s"]),
                        "policy": config.get("policy_path", "../configurations/wato_policy.json") if config["mode"] == "adaptive" else "",
                        "baseline_id": config.get("baseline_id", config["config_id"]),
                        "workload_type": workload_type,
                        "generator_type": workload.get("generator_type", workload_type),
                        "workload_label": workload.get("label", workload_type),
                        "intensity": workload.get("intensity"),
                        "threads": workload.get("threads"),
                        "event_plan_path": workload.get("event_plan_path", ""),
                        "repeat_index": repeat,
                        "run_id": run_id,
                    }
                )
    if str(matrix.get("ordering", "block_contemporaneous")).lower() == "block_contemporaneous":
        tasks = order_blocks_contemporaneously(tasks, seed)
    else:
        random.Random(seed).shuffle(tasks)
    for index, task in enumerate(tasks, start=1):
        task["run_order"] = index
    return tasks


def order_blocks_contemporaneously(tasks, seed):
    """Order tasks so every compared arm of a block runs back-to-back.

    A block is one (workload_type, repeat_index) combination. All arms inside a block
    are shuffled with a seeded RNG and the blocks themselves are shuffled, so compared
    arms are separated by minutes rather than by hours. This removes the temporal
    confound that limited the executed V3 ablation.
    """
    rng = random.Random(seed)
    blocks = {}
    for task in tasks:
        key = (task.get("workload_type"), task.get("repeat_index"))
        blocks.setdefault(key, []).append(task)
    ordered_blocks = []
    for key in sorted(blocks, key=lambda item: (str(item[0]), int(item[1] or 0))):
        block = list(blocks[key])
        rng.shuffle(block)
        ordered_blocks.append(block)
    rng.shuffle(ordered_blocks)
    ordered = []
    for block_index, block in enumerate(ordered_blocks, start=1):
        for position, task in enumerate(block, start=1):
            task["block_id"] = "B{:02d}-{:02d}".format(block_index, position)
            task["block_index"] = block_index
            task["block_position"] = position
            ordered.append(task)
    return ordered


def dedupe_results(results):
    latest = {}
    order = []
    for result in results or []:
        run_id = result.get("run_id")
        if run_id not in latest:
            order.append(run_id)
        latest[run_id] = result
    return [latest[run_id] for run_id in order]


def pending_tasks(tasks, results):
    done = {
        result.get("run_id")
        for result in results or []
        if result.get("status") in DONE_STATUSES
    }
    return [task for task in tasks if task.get("run_id") not in done]


def manifest_matches(manifest, matrix, mode, tasks):
    if manifest.get("experiment_id") != matrix.get("experiment_id"):
        return False
    if manifest.get("mode") != mode:
        return False
    existing_tasks = manifest.get("tasks")
    if not isinstance(existing_tasks, list) or len(existing_tasks) != len(tasks):
        return False
    return [task.get("run_id") for task in existing_tasks] == [task.get("run_id") for task in tasks]


def docker_ok():
    command = ["/usr/bin/sudo", "-n", "/snap/bin/docker", "ps", "--format", "{{.Names}}"]
    result = subprocess.run(command, capture_output=True, text=True, timeout=30, check=False)
    password = os.environ.get("CCTO_SUDO_PASSWORD", "")
    if result.returncode != 0 and password:
        command = ["/usr/bin/sudo", "-S", "-p", "", "/snap/bin/docker", "ps", "--format", "{{.Names}}"]
        result = subprocess.run(command, input=password + "\n", capture_output=True, text=True, timeout=30, check=False)
    names = [line.strip() for line in result.stdout.splitlines() if line.strip()]
    return result.returncode == 0 and "otel-collector" in names, names, result.stderr.strip()[-500:]


PLAN_GENERATOR_TYPES = {"v4_windowed", "v4_ramp"}


def event_plan_file(task):
    """Resolve a task's V4 event plan the same way policy_path is resolved.

    Matrix paths are relative to ``ccto-research/datasets`` (for example
    ``../datasets/v4_event_plans/v4_events_low.json``). The run subprocess is
    launched with ``cwd = ROOT``, so passing the raw value would resolve against
    the repository root and miss the file. Returns None when the task needs no
    plan or declares none.
    """
    generator = task.get("generator_type", task.get("workload_type"))
    if generator not in PLAN_GENERATOR_TYPES:
        return None
    relative = str(task.get("event_plan_path", "") or "")
    if not relative:
        return None
    path = Path(relative)
    if not path.is_absolute():
        path = ROOT / "datasets" / relative
    return path.resolve()


def missing_event_plan_errors(tasks):
    """Fail-fast report for tasks that need an event plan but cannot resolve one."""
    errors = []
    for task in tasks:
        generator = task.get("generator_type", task.get("workload_type"))
        if generator not in PLAN_GENERATOR_TYPES:
            continue
        plan = event_plan_file(task)
        if plan is None:
            errors.append("{}: generator {} requires event_plan_path".format(task["run_id"], generator))
        elif not plan.is_file():
            errors.append("{}: event plan not found: {}".format(task["run_id"], plan))
    return errors


def included_evidence_dir(run_dir):
    candidates = [run_dir] + sorted(run_dir.parent.glob(run_dir.name + "-RETRY*"))
    for candidate in candidates:
        summary_path = candidate / "run_summary.json"
        if summary_path.exists():
            summary = read_json(summary_path)
            if summary.get("inclusion_status") == "INCLUDED":
                return candidate
    return None


def run_task(task, matrix, args):
    run_dir = Path(args.evidence_root).resolve() / matrix["experiment_id"] / task["run_id"]
    included_dir = included_evidence_dir(run_dir) if not args.force else None
    if included_dir is not None:
        return {"status": "SKIPPED", "run_id": task["run_id"], "reason": "included summary exists", "evidence_run_id": included_dir.name}
    plan_file = event_plan_file(task)
    command = [
        "python3",
        str(ROOT / "scripts" / "wato_live_run.py"),
        "--experiment-id",
        matrix["experiment_id"],
        "--run-id",
        task["run_id"],
        "--mode",
        task["mode"],
        "--interval-s",
        str(task["interval_s"]),
        "--workload-type",
        task.get("generator_type", task["workload_type"]),
        "--v4-plan",
        str(plan_file) if plan_file else "",
        "--duration",
        str(matrix.get("duration_s", 240)),
        "--warmup",
        str(matrix.get("warmup_s", 30)),
        "--cooldown",
        str(matrix.get("cooldown_s", 30)),
        "--decision-interval",
        str(matrix.get("decision_interval_s", 15)),
        "--decision-window",
        str(matrix.get("decision_window_s", 60)),
        "--min-decision-window-s",
        str(matrix.get("min_decision_window_s", 30)),
        "--post-apply-settle-s",
        str(matrix.get("post_apply_settle_s", 10)),
        "--vm-data-path",
        matrix.get("vm_data_path", "/var/snap/docker/common/var-lib-docker/volumes/monitoring-setup_vm_data/_data"),
        "--target",
        matrix.get("target", "node_exporter:9100"),
        "--remote-target",
        matrix.get("remote_target", "REMOTE_TARGET_HOST:9100"),
        "--evidence-root",
        str(Path(args.evidence_root).resolve()),
        "--baseline-id",
        task["baseline_id"],
        "--approval-id",
        args.approval_id,
        "--operator",
        args.operator,
        "--seed",
        str(matrix.get("seed", args.seed) + task["repeat_index"]),
        "--intensity",
        str(task["intensity"] if task.get("intensity") is not None else matrix.get("intensity", 0.8)),
        "--threads",
        str(task["threads"] if task.get("threads") is not None else matrix.get("threads", 4)),
        "--run-order",
        str(task["run_order"]),
        "--force",
    ]
    if task["policy"]:
        policy_path = (ROOT / "datasets" / task["policy"]).resolve()
        command.extend(["--policy", str(policy_path)])
    log_dir = ensure_dir(Path(args.evidence_root).resolve() / matrix["experiment_id"] / "_batch" / "logs")
    log_path = log_dir / (task["run_id"] + ".log")
    started = time.time()
    with log_path.open("w", encoding="utf-8") as log:
        log.write("COMMAND: " + " ".join(command) + "\n")
        log.flush()
        result = subprocess.run(command, capture_output=True, text=True, cwd=str(ROOT), timeout=args.run_timeout, check=False)
        log.write("RETURNCODE: " + str(result.returncode) + "\n")
        log.write("STDOUT:\n" + result.stdout + "\n")
        log.write("STDERR:\n" + result.stderr + "\n")
    return {
        "status": "COMPLETED" if result.returncode == 0 else "FAILED",
        "run_id": task["run_id"],
        "returncode": result.returncode,
        "duration_s": round(time.time() - started, 3),
        "log_path": str(log_path),
        "stdout_tail": result.stdout.strip()[-1000:],
        "stderr_tail": result.stderr.strip()[-1000:],
    }


def main():
    parser = argparse.ArgumentParser(description="Sequential WATO matrix runner")
    parser.add_argument("--matrix", default=str(ROOT / "datasets" / "wato_matrix.json"))
    parser.add_argument("--mode", choices=["pilot", "full", "dry-run"], default="pilot")
    parser.add_argument("--evidence-root", default=str(DEFAULT_EVIDENCE_ROOT))
    parser.add_argument("--approval-id", default="APPROVED-WATO-LOCAL")
    parser.add_argument("--operator", default="sarin")
    parser.add_argument("--seed", type=int, default=20261201)
    parser.add_argument("--run-timeout", type=float, default=1800.0)
    parser.add_argument("--min-free-gb", type=float, default=2.0)
    parser.add_argument("--max-runs", type=int)
    parser.add_argument("--stop-on-failure", action="store_true")
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    matrix = read_json(args.matrix)
    tasks = build_tasks(matrix, "full" if args.mode == "dry-run" else args.mode, args.seed)
    if args.max_runs:
        tasks = tasks[: args.max_runs]
    plan_errors = missing_event_plan_errors(tasks)
    if plan_errors:
        raise SystemExit("event plan validation failed before any run:\n  " + "\n  ".join(plan_errors))
    batch_dir = ensure_dir(Path(args.evidence_root).resolve() / matrix["experiment_id"] / "_batch")
    manifest_path = batch_dir / "batch_manifest.json"
    manifest = None
    if args.mode != "dry-run" and not args.force and manifest_path.exists():
        existing = read_json(manifest_path)
        if existing.get("mode") == "dry-run":
            write_json(batch_dir / "dry_run_manifest.json", existing)
            manifest = None
        else:
            if not manifest_matches(existing, matrix, args.mode, tasks):
                raise SystemExit("existing batch manifest does not match requested matrix/mode; use --force to restart")
            existing["results"] = dedupe_results(existing.get("results", []))
            existing["status"] = "RUNNING"
            existing["resumed_at_utc"] = utc_iso()
            manifest = existing
    if manifest is None:
        manifest = {
            "experiment_id": matrix["experiment_id"],
            "mode": args.mode,
            "generated_at_utc": utc_iso(),
            "task_count": len(tasks),
            "tasks": tasks,
            "results": [],
            "status": "PLANNED" if args.mode == "dry-run" else "RUNNING",
        }
    write_json(manifest_path, manifest)
    if args.mode == "dry-run":
        print(json.dumps(manifest, indent=2, sort_keys=True))
        return 0

    pending = pending_tasks(tasks, manifest["results"])
    if not pending:
        manifest["results"] = dedupe_results(manifest["results"])
        completed = sum(1 for item in manifest["results"] if item.get("status") == "COMPLETED")
        skipped = sum(1 for item in manifest["results"] if item.get("status") == "SKIPPED")
        failed = sum(1 for item in manifest["results"] if item.get("status") == "FAILED")
        manifest["status"] = "COMPLETED"
        manifest["completed_count"] = completed
        manifest["skipped_count"] = skipped
        manifest["failed_count"] = failed
        write_json(manifest_path, manifest)
        print(json.dumps({"status": manifest["status"], "completed": completed, "skipped": skipped, "failed": failed}, indent=2, sort_keys=True))
        return 0 if failed == 0 else 1

    ok, names, stderr = docker_ok()
    if not ok:
        manifest["status"] = "BLOCKED_DOCKER"
        manifest["docker"] = {"containers": names, "stderr": stderr}
        write_json(manifest_path, manifest)
        print(json.dumps(manifest["docker"], indent=2, sort_keys=True))
        return 2
    for task in pending:
        free_gb = disk_free_bytes(WORKSPACE) / (1024 ** 3)
        if free_gb < args.min_free_gb:
            result = {"status": "BLOCKED_DISK", "run_id": task["run_id"], "free_gb": round(free_gb, 3)}
            manifest["results"] = [item for item in manifest["results"] if item.get("run_id") != task["run_id"]]
            manifest["results"].append(result)
            manifest["status"] = "BLOCKED_DISK"
            write_json(manifest_path, manifest)
            print(json.dumps(result, indent=2, sort_keys=True))
            return 3
        print(json.dumps({"progress": task["run_order"], "total": len(tasks), "run_id": task["run_id"]}, sort_keys=True), flush=True)
        manifest["results"] = [item for item in manifest["results"] if item.get("run_id") != task["run_id"]]
        result = run_task(task, matrix, args)
        result["task"] = task
        manifest["results"].append(result)
        write_json(manifest_path, manifest)
        if result.get("status") == "FAILED" and args.stop_on_failure:
            manifest["status"] = "STOPPED_ON_FAILURE"
            write_json(manifest_path, manifest)
            return 1
    manifest["results"] = dedupe_results(manifest["results"])
    completed = sum(1 for item in manifest["results"] if item.get("status") == "COMPLETED")
    skipped = sum(1 for item in manifest["results"] if item.get("status") == "SKIPPED")
    failed = sum(1 for item in manifest["results"] if item.get("status") == "FAILED")
    manifest["status"] = "COMPLETED"
    manifest["completed_count"] = completed
    manifest["skipped_count"] = skipped
    manifest["failed_count"] = failed
    write_json(manifest_path, manifest)
    print(json.dumps({"status": manifest["status"], "completed": completed, "skipped": skipped, "failed": failed}, indent=2, sort_keys=True))
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
