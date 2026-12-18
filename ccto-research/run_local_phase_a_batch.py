import argparse
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main():
    parser = argparse.ArgumentParser(description="Run a sequential batch from the local Phase A plan")
    parser.add_argument("--start-order", type=int, required=True)
    parser.add_argument("--end-order", type=int, required=True)
    parser.add_argument("--approval-id", default="APPROVED-LOCAL-ONLY-PHASE-A-20261128")
    parser.add_argument("--operator", default="sarin")
    args = parser.parse_args()
    plan = json.loads((ROOT / "datasets" / "local_phase_a_run_plan.json").read_text(encoding="utf-8"))
    selected = [run for run in plan["runs"] if args.start_order <= run["run_order"] <= args.end_order]
    if not selected:
        raise SystemExit("no runs selected")
    log_dir = ROOT / "results" / "processed" / "run_logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    completed = []
    skipped = []
    failed = None
    for run in selected:
        run_dir = ROOT / "results" / "raw" / run["experiment_id"] / run["run_id"]
        summary_path = run_dir / "run_summary.json"
        if summary_path.exists():
            existing = json.loads(summary_path.read_text(encoding="utf-8"))
            if existing.get("inclusion_status") == "INCLUDED":
                skipped.append(run["run_id"])
                print(json.dumps({"status": "SKIPPED", "run_id": run["run_id"]}, sort_keys=True), flush=True)
                continue
        config_path = ROOT / run["config_path"]
        config = json.loads(config_path.read_text(encoding="utf-8"))
        candidate_path = (config_path.parent / config["collector_config"]).resolve()
        apply_command = [
            "python3", str(ROOT / "scripts" / "local_config_control.py"),
            "apply",
            "--candidate", str(candidate_path),
            "--experiment-id", run["experiment_id"],
            "--run-id", run["run_id"],
            "--decision-id", "DEC-" + run["run_id"],
            "--approval-id", args.approval_id,
            "--operator", args.operator,
            "--interval-s", str(config["configured_interval_s"]),
            "--reason", "PHASE_A_PLANNED_LOCAL_INTERVAL_APPLY",
        ]
        apply_result = subprocess.run(apply_command, capture_output=True, text=True, cwd=str(ROOT), timeout=600)
        (log_dir / (run["run_id"] + ".apply.stdout.json")).write_text(apply_result.stdout, encoding="utf-8")
        (log_dir / (run["run_id"] + ".apply.stderr.txt")).write_text(apply_result.stderr, encoding="utf-8")
        if apply_result.returncode != 0:
            failed = {"run_id": run["run_id"], "stage": "apply", "returncode": apply_result.returncode, "stderr": apply_result.stderr.strip()[-1000:]}
            print(json.dumps({"status": "FAILED", **failed}, sort_keys=True), flush=True)
            break
        command = [
            "python3", str(ROOT / "experiment" / "runner.py"),
            "--config", str(ROOT / run["config_path"]),
            "--experiment-id", run["experiment_id"],
            "--run-id", run["run_id"],
            "--repeat-index", str(run["repeat_index"]),
            "--run-order", str(run["run_order"]),
            "--results-root", str(ROOT / "results"),
        ]
        result = subprocess.run(command, capture_output=True, text=True, cwd=str(ROOT), timeout=900)
        (log_dir / (run["run_id"] + ".stdout.json")).write_text(result.stdout, encoding="utf-8")
        (log_dir / (run["run_id"] + ".stderr.txt")).write_text(result.stderr, encoding="utf-8")
        if result.returncode != 0:
            failed = {"run_id": run["run_id"], "returncode": result.returncode, "stderr": result.stderr.strip()[-1000:]}
            print(json.dumps({"status": "FAILED", **failed}, sort_keys=True), flush=True)
            break
        payload = json.loads(result.stdout)
        completed.append({"run_id": run["run_id"], "status": payload.get("status"), "run_dir": payload.get("run_dir")})
        print(json.dumps({"status": "COMPLETED", "run_id": run["run_id"], "run_status": payload.get("status")}, sort_keys=True), flush=True)
    print(json.dumps({"completed_count": len(completed), "skipped_count": len(skipped), "failed": failed}, indent=2, sort_keys=True), flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
