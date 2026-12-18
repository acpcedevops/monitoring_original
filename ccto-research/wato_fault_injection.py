#!/usr/bin/env python3
"""Stage 4 fault injection: deliberately break the collector config and prove the rollback.

One run = one fault scenario under EXP-WATO-FAULT-V4. The scenario applies a broken
collector configuration through the canonical local_config_control apply chain, observes
that the fault is actually visible (collector health / target availability), and asserts
that the chain rolled the system back to the known-good configuration.

Recorded rollback_status is one of:
  ROLLED_BACK          - the apply chain rolled back automatically (expected path)
  ROLLED_BACK_MANUAL   - the safety net restored the backup (recorded as a failed scenario)

Evidence per run (run dir under the evidence root):
  fault_audit.json     - fault spec, timeline, observations, assertions
  run_summary.json     - inclusion_status INCLUDED/EXCLUDED
  checksums.json       - sha256 of the evidence files
  candidates/          - the broken candidate configuration
  staging/             - apply manifest + backup of the known-good configuration
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKSPACE = ROOT.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "experiment"))

import local_config_control as control  # noqa: E402
from utils import ensure_dir, sha256_file, utc_iso, write_json  # noqa: E402
from wato import ensure_remote_job_unchanged  # noqa: E402

DEFAULT_EVIDENCE = WORKSPACE / "research" / "evidence" / "new_wato_live_experiments"
DEFAULT_EXPERIMENT = "EXP-WATO-FAULT-V4"
FAULT_TYPES = ("invalid_yaml", "invalid_interval", "unreachable_endpoint")


def _local_job_block(lines):
    """Return (start, end) line indexes of the local node_exporter scrape job."""
    start = None
    for index, line in enumerate(lines):
        stripped = line.strip()
        if stripped in ("- job_name: node_exporter", "job_name: node_exporter"):
            start = index
            break
    if start is None:
        return None
    end = len(lines)
    for index in range(start + 1, len(lines)):
        stripped = lines[index].strip()
        if stripped.startswith("- job_name:") or stripped.startswith("job_name:"):
            end = index
            break
    return start, end


def build_broken_candidate(live_text, fault_type, interval_s):
    """Return (candidate_text, description) for the requested fault type.

    The remote node_exporter job is never modified: the collector's prometheus receiver
    must keep the remote job intact so the fault stays local and the rollback is provable.
    """
    lines = live_text.splitlines()
    if fault_type == "invalid_yaml":
        broken = list(lines)
        broken.append("exporters: [ { unterminated")
        return "\n".join(broken) + "\n", "collector configuration with an unterminated exporters list"
    if fault_type == "invalid_interval":
        block = _local_job_block(lines)
        if block is None:
            raise ValueError("local node_exporter scrape job not found in the live configuration")
        start, end = block
        broken = list(lines)
        for index in range(start, end):
            if "scrape_interval:" in broken[index]:
                head, _, _ = broken[index].partition("scrape_interval:")
                broken[index] = head + "scrape_interval: -5s"
                return "\n".join(broken) + "\n", "collector configuration with a negative scrape_interval on the local job"
        raise ValueError("scrape_interval not found inside the local node_exporter job")
    if fault_type == "unreachable_endpoint":
        block = _local_job_block(lines)
        if block is None:
            raise ValueError("local node_exporter scrape job not found in the live configuration")
        start, end = block
        broken = list(lines)
        for index in range(start, end):
            if "node_exporter:9100" in broken[index] and "REMOTE_TARGET_HOST" not in broken[index]:
                broken[index] = broken[index].replace("node_exporter:9100", "203.0.113.7:9100")
                return "\n".join(broken) + "\n", "collector configuration pointing the local exporter at an unreachable endpoint"
        raise ValueError("local exporter target not found inside the local node_exporter job")
    raise ValueError("unsupported fault type: " + str(fault_type))


def observe_state():
    """Snapshot collector health, container state and target availability."""
    try:
        health = control.http_text(control.VM_BASE_URL + "/health", timeout=10)
    except Exception as exc:
        health = "ERROR:" + str(exc)
    state = {"observed_at_utc": utc_iso(), "vm_health_raw": health, "vm_health": "VERIFIED" if "ok" in str(health).lower() else "NOT VERIFIED"}
    for label, query in (("local_up", 'up{instance="node_exporter:9100"}'),
                         ("remote_up", 'up{instance="REMOTE_TARGET_HOST:9100"}')):
        try:
            state[label] = control.vm_query(query)
        except Exception as exc:
            state[label] = ["ERROR:" + str(exc)]
    try:
        container, running = control.container_running_status()
    except Exception as exc:
        container, running = "ERROR:" + str(exc), False
    state["collector_container"] = container
    state["collector_running"] = bool(running)
    return state


def fault_is_visible(observation):
    """The fault counts as visible when the collector stopped serving the local target.

    Two independent signals are used, because a broken configuration can fail in two
    different ways:

    * the collector process dies (an invalid configuration) - the container state shows it;
    * the collector stays alive but the local target is no longer scraped (an unreachable
      endpoint) - VictoriaMetrics keeps the last ``up`` value while the series is fresh, so
      the absence of any new scrape sample in the fault window is the reliable signal.
    """
    if observation.get("collector_running") is False:
        return True
    if observation.get("vm_health") != "VERIFIED":
        return True
    delta_count = observation.get("local_cadence_delta_count")
    if delta_count is not None and int(delta_count) == 0:
        return True
    local = observation.get("local_up") or []
    return not (len(local) == 1 and str(local[0]) == "1")


def run_scenario(args):
    evidence_root = Path(args.evidence_root).resolve()
    run_dir = evidence_root / args.experiment_id / args.run_id
    if run_dir.exists() and any(run_dir.iterdir()):
        if not args.force:
            raise SystemExit("run dir exists and is not empty: " + str(run_dir) + " (use --force)")
    ensure_dir(run_dir)
    staging = ensure_dir(run_dir / "staging")
    candidates = ensure_dir(run_dir / "candidates")

    live_text = control.LIVE_CONFIG.read_text(encoding="utf-8")
    pre_sha = sha256_file(control.LIVE_CONFIG)
    backup_path = staging / "backup" / "otel-config.yaml"
    ensure_dir(backup_path.parent)
    shutil.copy2(control.LIVE_CONFIG, backup_path)

    candidate_text, description = build_broken_candidate(live_text, args.fault_type, args.expected_interval_s)
    if not ensure_remote_job_unchanged(live_text, candidate_text):
        raise SystemExit("broken candidate would change the remote node_exporter job")
    candidate_path = candidates / ("FAULT-" + args.run_id + ".yaml")
    candidate_path.write_text(candidate_text, encoding="utf-8")
    candidate_sha = sha256_file(candidate_path)

    preflight = observe_state()
    observations = []
    original_verify = control.verify

    def recording_verify(expected_interval_s, attempts=8, delay_s=15, since_epoch=None, min_cadence_samples=2):
        result = original_verify(expected_interval_s, attempts=attempts, delay_s=delay_s,
                                  since_epoch=since_epoch, min_cadence_samples=min_cadence_samples)
        details = result.get("details") or []
        for item in details:
            try:
                container, running = control.container_running_status()
            except Exception:
                container, running = "", False
            observations.append({
                "observed_at_utc": utc_iso(),
                "vm_health": item.get("vm_health"),
                "local_up": item.get("local_up"),
                "remote_up": item.get("remote_up"),
                "cadence_ok": item.get("cadence_ok"),
                "up_ok": item.get("up_ok"),
                "local_cadence_delta_count": (item.get("local_cadence") or {}).get("delta_count"),
                "collector_container": container,
                "collector_running": bool(running),
            })
        return result

    control.STAGING_ROOT = staging
    control.AUDIT_PATH = run_dir / "decision_audit.jsonl"
    control.verify = recording_verify

    apply_started = time.time()
    apply_error = ""
    try:
        control.command_apply(_apply_namespace(args, candidate_path))
    except SystemExit as exc:
        apply_error = str(exc)
    except Exception as exc:  # pragma: no cover - defensive
        apply_error = "EXCEPTION:" + str(exc)
    finally:
        control.verify = original_verify

    decision_id = "FAULT-" + args.run_id
    # The apply chain stages its manifest at
    # STAGING_ROOT / experiment_id / (run_id + "-" + decision_id) / manifest.json
    # (see local_config_control.command_apply); read it from exactly that path.
    apply_manifest_path = staging / args.experiment_id / (args.run_id + "-" + decision_id) / "manifest.json"
    apply_manifest = {}
    if apply_manifest_path.exists():
        apply_manifest = json.loads(apply_manifest_path.read_text(encoding="utf-8"))
    outcome = apply_manifest.get("outcome", "")
    rollback = apply_manifest.get("rollback", {}) or {}

    post_sha = sha256_file(control.LIVE_CONFIG)
    restored_by_chain = outcome == "ROLLED_BACK" and bool(rollback.get("sha256_match")) and post_sha == pre_sha
    if not restored_by_chain:
        shutil.copyfile(backup_path, control.LIVE_CONFIG)
        control.restart_collector()
        post_sha = sha256_file(control.LIVE_CONFIG)
    restored = post_sha == pre_sha

    recovery = observe_state()
    rollback_status = "ROLLED_BACK" if restored_by_chain else ("ROLLED_BACK_MANUAL" if restored else "ROLLBACK_FAILED")
    fault_visible = any(fault_is_visible(item) for item in observations)

    assertions = {
        "fault_was_visible": fault_visible,
        "apply_chain_rolled_back": outcome == "ROLLED_BACK",
        "rollback_sha256_match": bool(rollback.get("sha256_match")),
        "live_config_restored": restored,
        "collector_healthy_after_restore": recovery.get("vm_health") == "VERIFIED",
        "targets_up_after_restore": recovery.get("local_up") == ["1"] and recovery.get("remote_up") == ["1"],
    }
    included = all(assertions.values()) and rollback_status == "ROLLED_BACK"

    audit = {
        "experiment_id": args.experiment_id,
        "run_id": args.run_id,
        "fault_id": args.fault_id,
        "fault_type": args.fault_type,
        "fault_description": description,
        "expected_interval_s": args.expected_interval_s,
        "requested_fault_duration_s": args.duration_s,
        "candidate_path": str(candidate_path),
        "candidate_sha256": candidate_sha,
        "pre_fault_live_config_sha256": pre_sha,
        "post_fault_live_config_sha256": post_sha,
        "backup_path": str(backup_path),
        "apply_started_utc": utc_iso() if apply_started else "",
        "apply_error": apply_error,
        "apply_outcome": outcome,
        "apply_verification_status": (apply_manifest.get("verification") or {}).get("status", ""),
        "rollback_record": rollback,
        "rollback_status": rollback_status,
        "observations_during_fault": observations,
        "preflight_state": preflight,
        "recovery_state": recovery,
        "assertions": assertions,
        "inclusion_status": "INCLUDED" if included else "EXCLUDED",
        "operator": args.operator,
        "approval_id": args.approval_id,
        "seed": args.seed,
        "created_at_utc": utc_iso(),
    }
    write_json(run_dir / "fault_audit.json", audit)

    summary = {
        "experiment_id": args.experiment_id,
        "run_id": args.run_id,
        "fault_id": args.fault_id,
        "fault_type": args.fault_type,
        "rollback_status": rollback_status,
        "fault_was_visible": fault_visible,
        "assertions_passed": int(sum(1 for value in assertions.values() if value)),
        "assertions_total": len(assertions),
        "inclusion_status": audit["inclusion_status"],
        "exclusion_reason": "" if included else "FAULT_ASSERTION_FAILED",
        "start_utc": audit["apply_started_utc"],
        "end_utc": utc_iso(),
        "operator": args.operator,
        "approval_id": args.approval_id,
        "seed": args.seed,
    }
    write_json(run_dir / "run_summary.json", summary)

    checksums = {}
    for name in ("fault_audit.json", "run_summary.json"):
        path = run_dir / name
        if path.exists():
            checksums[name] = sha256_file(path)
    write_json(run_dir / "checksums.json", checksums)

    return {
        "run_id": args.run_id,
        "fault_type": args.fault_type,
        "rollback_status": rollback_status,
        "inclusion_status": audit["inclusion_status"],
        "assertions": assertions,
        "apply_outcome": outcome,
        "apply_error": apply_error,
    }


def _apply_namespace(args, candidate_path):
    import argparse as _argparse

    return _argparse.Namespace(
        candidate=str(candidate_path),
        experiment_id=args.experiment_id,
        run_id=args.run_id,
        decision_id="FAULT-" + args.run_id,
        approval_id=args.approval_id,
        operator=args.operator,
        interval_s=float(args.expected_interval_s),
        reason="FAULT_INJECTION_" + args.fault_type,
    )


def main():
    parser = argparse.ArgumentParser(description="Inject a collector fault and assert the rollback")
    parser.add_argument("--experiment-id", default=DEFAULT_EXPERIMENT)
    parser.add_argument("--run-id", default="")
    parser.add_argument("--fault-id", default="")
    parser.add_argument("--fault-type", choices=FAULT_TYPES, default="")
    parser.add_argument("--fault-matrix", default="")
    parser.add_argument("--duration-s", type=float, default=60.0)
    parser.add_argument("--expected-interval-s", type=float, default=30.0)
    parser.add_argument("--approval-id", default="APPROVED-WATO-V4-FAULT")
    parser.add_argument("--operator", default="sarin")
    parser.add_argument("--seed", type=int, default=20261210)
    parser.add_argument("--evidence-root", default=str(DEFAULT_EVIDENCE))
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    running = subprocess.run(
        ["pgrep", "-f", "wato_batch[.]py --matrix"], capture_output=True, text=True
    ).stdout.strip()
    if running:
        raise SystemExit("refusing to inject faults while a WATO batch is running (pid " + running + ")")

    if args.fault_matrix:
        matrix = json.loads(Path(args.fault_matrix).read_text(encoding="utf-8"))
        args.experiment_id = matrix.get("experiment_id", args.experiment_id)
        args.approval_id = matrix.get("approval_id", args.approval_id)
        args.operator = matrix.get("operator", args.operator)
        args.seed = int(matrix.get("seed", args.seed))
        results = []
        for scenario in matrix.get("scenarios", []):
            scenario_args = argparse.Namespace(**vars(args))
            scenario_args.run_id = scenario["run_id"]
            scenario_args.fault_id = scenario.get("fault_id", scenario["run_id"])
            scenario_args.fault_type = scenario["fault_type"]
            scenario_args.duration_s = float(scenario.get("duration_s", args.duration_s))
            scenario_args.expected_interval_s = float(scenario.get("expected_interval_s", args.expected_interval_s))
            results.append(run_scenario(scenario_args))
            time.sleep(5)
        summary = {
            "experiment_id": args.experiment_id,
            "scenarios": len(results),
            "included": sum(1 for item in results if item["inclusion_status"] == "INCLUDED"),
            "results": results,
            "finished_at_utc": utc_iso(),
        }
        write_json(Path(args.evidence_root).resolve() / args.experiment_id / "fault_batch_summary.json", summary)
        print(json.dumps(summary, indent=2, sort_keys=True))
        return 0 if summary["included"] == summary["scenarios"] else 1

    if not args.run_id or not args.fault_type:
        raise SystemExit("--run-id and --fault-type are required (or use --fault-matrix)")
    if not args.fault_id:
        args.fault_id = args.run_id
    result = run_scenario(args)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["inclusion_status"] == "INCLUDED" else 1


if __name__ == "__main__":
    sys.exit(main())
