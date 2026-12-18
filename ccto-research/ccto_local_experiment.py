import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "experiment"))

from ccto import CCTOConfig, CCTOController, features_from_samples, propose_collector_yaml, write_decision_log
from utils import ensure_dir, sha256_file, utc_iso, write_json

BASELINE_EXPERIMENT = "EXP-20261128T090000Z-LOCAL01"
CCTO_EXPERIMENT = "EXP-20261128T100000Z-CCTOLOCAL01"
VM_DATA_PATH = "/var/snap/docker/common/var-lib-docker/volumes/monitoring-setup_vm_data/_data"
WORKLOAD_PARAMS = {
    "idle": (0.0, 1),
    "normal": (0.6, 2),
    "cpu_spike": (0.8, 4),
    "scheduled": (0.8, 4),
}


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def evidence_record(run_id):
    run_dir = ROOT / "results" / "raw" / BASELINE_EXPERIMENT / run_id
    raw_path = run_dir / "raw_samples.csv"
    summary_path = run_dir / "run_summary.json"
    if not raw_path.exists() or not summary_path.exists():
        raise SystemExit("evidence run missing artifacts: " + run_id)
    import csv

    with raw_path.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    summary = read_json(summary_path)
    return {
        "run_id": run_id,
        "timestamp": summary.get("end_utc") or summary.get("start_utc") or utc_iso(),
        "features": features_from_samples(rows, 60.0),
        "baseline_id": summary.get("baseline_id", ""),
        "workload_type": summary.get("workload_type", ""),
    }


def simulate(policy_path, evidence_runs, initial_interval_s):
    policy_document = read_json(policy_path)
    policy = policy_document.get("policy", policy_document)
    config = CCTOConfig(policy, config_path=policy_path)
    controller = CCTOController(config, initial_interval_s=initial_interval_s)
    observations = []
    for run_id in evidence_runs:
        record = evidence_record(run_id)
        controller.observe(record["timestamp"], record["features"])
        state = controller.decide()
        observations.append({
            "run_id": record["run_id"],
            "baseline_id": record["baseline_id"],
            "workload_type": record["workload_type"],
            "timestamp": record["timestamp"],
            "features": record["features"],
            "state": state,
        })
    return {
        "experiment_id": CCTO_EXPERIMENT,
        "policy_path": str(Path(policy_path).resolve()),
        "policy_checksum": config.checksum,
        "config_version": config.config_version,
        "initial_interval_s": float(initial_interval_s),
        "observations": observations,
        "decisions": controller.decision_log(),
        "final_state": controller.state(),
        "quality_proxy_validated": False,
    }


def make_run_config(template_config, run_config_path, candidate_path, interval_s, baseline_id, workload_type, duration_s, run_id):
    config = json.loads(json.dumps(template_config))
    intensity, threads = WORKLOAD_PARAMS[workload_type]
    config["experiment_id"] = CCTO_EXPERIMENT
    config["baseline_id"] = baseline_id
    config["target"] = "node_exporter:9100"
    config["vm"]["base_url"] = "http://localhost:8428"
    config["vm"]["grafana_url"] = "http://localhost:3000"
    config["vm"]["data_path"] = VM_DATA_PATH
    config["vm_data_path"] = VM_DATA_PATH
    config["configured_interval_s"] = float(interval_s)
    config["warmup_s"] = 120
    config["cooldown_s"] = 60
    config["collector_config"] = str(candidate_path.relative_to(run_config_path.parent))
    config["workload"]["type"] = workload_type
    config["workload"]["execution"] = "local"
    config["workload"]["duration_s"] = float(duration_s)
    config["workload"]["intensity"] = intensity
    config["workload"]["threads"] = threads
    config["quality"]["target"] = "node_exporter:9100"
    config["quality"]["event_metric"] = "ccto_workload_event_active"
    config["quality"]["event_threshold"] = 0.5
    config["quality"]["event_operator"] = ">="
    config["quality"]["min_event_duration_s"] = 1.0
    config["quality"]["event_types"] = ["cpu_spike", "scheduled"]
    config["quality"]["validation_signal"] = "ccto_workload_event_active"
    config["run_id"] = run_id
    write_json(run_config_path, config)
    return config


def command_simulate(args):
    result = simulate(args.policy, args.evidence_run, args.initial_interval_s)
    print(json.dumps({
        "policy": result["config_version"],
        "policy_checksum": result["policy_checksum"],
        "decision_count": len(result["decisions"]),
        "chosen_interval_s": result["final_state"].get("interval_s"),
        "reason_codes": [record.get("reason_codes", []) for record in result["decisions"]],
        "quality_proxy_validated": False,
    }, indent=2, sort_keys=True))


def command_run(args):
    simulation = simulate(args.policy, args.evidence_run, args.initial_interval_s)
    chosen_interval = simulation["final_state"].get("interval_s")
    if chosen_interval is None:
        raise SystemExit("CCTO produced no interval")
    staging_dir = ensure_dir(ROOT / "staging" / CCTO_EXPERIMENT / args.run_id)
    candidate_path = staging_dir / "candidate.yaml"
    run_config_path = staging_dir / "run_config.json"
    decision_log_path = staging_dir / "decision_audit.jsonl"
    template_yaml = (ROOT / "collector_configs" / "local" / "l4_otel_vm_15s.yaml").read_text(encoding="utf-8")
    candidate_path.write_text(propose_collector_yaml(template_yaml, chosen_interval, job_name="node_exporter"), encoding="utf-8")
    write_decision_log(decision_log_path, simulation["decisions"])
    template_config = read_json(ROOT / "configurations" / "l4_cpu_spike_15s.json")
    run_config = make_run_config(
        template_config,
        run_config_path,
        candidate_path,
        chosen_interval,
        args.baseline_id,
        args.workload_type,
        args.duration,
        args.run_id,
    )
    write_json(staging_dir / "simulation.json", simulation)
    write_json(staging_dir / "checksums.json", {
        "candidate_yaml": sha256_file(candidate_path),
        "run_config": sha256_file(run_config_path),
        "policy": simulation["policy_checksum"],
    })
    apply_command = [
        "python3", str(ROOT / "scripts" / "local_config_control.py"),
        "apply",
        "--candidate", str(candidate_path),
        "--experiment-id", CCTO_EXPERIMENT,
        "--run-id", args.run_id,
        "--decision-id", "DEC-" + args.run_id,
        "--approval-id", args.approval_id,
        "--operator", args.operator,
        "--interval-s", str(chosen_interval),
        "--reason", "CCTO_LOCAL_DECISION_APPLIED",
    ]
    apply_result = subprocess.run(apply_command, capture_output=True, text=True, cwd=str(ROOT), timeout=600)
    (staging_dir / "apply.stdout.json").write_text(apply_result.stdout, encoding="utf-8")
    (staging_dir / "apply.stderr.txt").write_text(apply_result.stderr, encoding="utf-8")
    if apply_result.returncode != 0:
        raise SystemExit("CCTO apply failed: " + apply_result.stderr.strip()[-1000:])
    runner_command = [
        "python3", str(ROOT / "experiment" / "runner.py"),
        "--config", str(run_config_path),
        "--experiment-id", CCTO_EXPERIMENT,
        "--run-id", args.run_id,
        "--repeat-index", "1",
        "--run-order", "1",
        "--results-root", str(ROOT / "results"),
    ]
    runner_result = subprocess.run(runner_command, capture_output=True, text=True, cwd=str(ROOT), timeout=900)
    (staging_dir / "runner.stdout.json").write_text(runner_result.stdout, encoding="utf-8")
    (staging_dir / "runner.stderr.txt").write_text(runner_result.stderr, encoding="utf-8")
    if runner_result.returncode != 0:
        raise SystemExit("CCTO runner failed: " + runner_result.stderr.strip()[-1000:])
    result_payload = json.loads(runner_result.stdout)
    quality_validated = False
    try:
        summary_path = Path(result_payload.get("run_dir", "")) / "run_summary.json"
        if summary_path.exists():
            rs = read_json(summary_path)
            notes = rs.get("notes", {})
            if isinstance(notes, str):
                notes = json.loads(notes) if notes else {}
            quality_validated = bool(notes.get("quality_proxy_validated"))
    except Exception:
        quality_validated = False
    audit = {
        "timestamp_utc": utc_iso(),
        "experiment_id": CCTO_EXPERIMENT,
        "run_id": args.run_id,
        "baseline_id": args.baseline_id,
        "policy_path": simulation["policy_path"],
        "policy_checksum": simulation["policy_checksum"],
        "chosen_interval_s": chosen_interval,
        "quality_proxy_validated": quality_validated,
        "result_label": "CCTO_DECISION_VALIDATED" if quality_validated else "EXPLORATORY_CCTO_DECISION",
        "runner_status": result_payload.get("status"),
        "run_dir": result_payload.get("run_dir"),
    }
    audit_path = ROOT / "results" / "processed" / "ccto_experiment_log.jsonl"
    ensure_dir(audit_path.parent)
    with audit_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(audit, sort_keys=True, separators=(",", ":")) + "\n")
    print(json.dumps(audit, indent=2, sort_keys=True))


def main():
    parser = argparse.ArgumentParser(description="Local-only CCTO apply, audit, and ablation runner")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("simulate", "run"):
        parser_cmd = sub.add_parser(name)
        parser_cmd.add_argument("--policy", required=True)
        parser_cmd.add_argument("--evidence-run", action="append", required=True)
        parser_cmd.add_argument("--initial-interval-s", type=float, default=15.0)
        if name == "run":
            parser_cmd.add_argument("--run-id", required=True)
            parser_cmd.add_argument("--baseline-id", required=True)
            parser_cmd.add_argument("--workload-type", default="cpu_spike")
            parser_cmd.add_argument("--duration", type=float, default=60.0)
            parser_cmd.add_argument("--approval-id", default="APPROVED-LOCAL-ONLY-PHASE-A-20261128")
            parser_cmd.add_argument("--operator", default="sarin")
    args = parser.parse_args()
    if args.command == "simulate":
        command_simulate(args)
    elif args.command == "run":
        command_run(args)


if __name__ == "__main__":
    main()
