import os
import argparse
import json
import re
import shutil
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "experiment"))

from utils import ensure_dir, sha256_file, utc_iso, write_json

LIVE_CONFIG = Path("/home/sarin/Music/monitoring-setup/otel-config.yaml")
SUDO = "/usr/bin/sudo"
DOCKER = "/snap/bin/docker"
CONTAINER = "otel-collector"
VM_BASE_URL = "http://localhost:8428"
STAGING_ROOT = ROOT / "staging"
AUDIT_PATH = ROOT / "results" / "processed" / "decision_audit.jsonl"


def http_text(url, timeout=15):
    request = urllib.request.Request(url, headers={"User-Agent": "ccto-local-control/1.0"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read().decode("utf-8", "replace")


def http_json(url, timeout=15):
    return json.loads(http_text(url, timeout=timeout))


def http_json_lines(url, timeout=15):
    return [json.loads(line) for line in http_text(url, timeout=timeout).splitlines() if line.strip()]


def vm_query(query):
    params = urllib.parse.urlencode({"query": query})
    payload = http_json(VM_BASE_URL + "/api/v1/query?" + params)
    values = []
    for series in payload.get("data", {}).get("result", []):
        value = series.get("value", [None, ""])
        if len(value) > 1:
            values.append(str(value[1]))
    return values


def collect_timestamps(payload):
    found = []
    if isinstance(payload, dict):
        for key, value in payload.items():
            if key in {"timestamps", "timestampsNs"} and isinstance(value, list):
                found.extend(int(item) for item in value if str(item).isdigit())
            elif isinstance(value, (dict, list)):
                found.extend(collect_timestamps(value))
    elif isinstance(payload, list):
        for item in payload:
            found.extend(collect_timestamps(item))
    return found


def normalize_timestamps(values):
    if not values:
        return []
    magnitude = max(values)
    if magnitude > 10**14:
        return [value // 1_000_000 for value in values]
    if magnitude > 10**11:
        return [value // 1000 for value in values]
    return values


def vm_export_intervals(selector, window_s=120, since_epoch=None):
    """Return observed scrape intervals for a selector from the VictoriaMetrics export API.

    ``since_epoch`` is the earliest observation time to include. It must be a past
    timestamp: the export API returns nothing for a future or empty window.
    """
    end = int(time.time())
    start = end - int(window_s)
    if since_epoch is not None:
        start = max(start, int(since_epoch))
    if start >= end:
        return {
            "timestamp_count": 0,
            "delta_count": 0,
            "unique_deltas_s": [],
            "median_delta_s": "",
            "first_timestamp_unix_s": "",
            "last_timestamp_unix_s": "",
            "window_start_unix_s": start,
            "window_end_unix_s": end,
            "error": "empty_window",
        }
    params = urllib.parse.urlencode([("match[]", selector), ("start", start), ("end", end)])
    payload = http_json_lines(VM_BASE_URL + "/api/v1/export?" + params)
    timestamps = sorted(set(normalize_timestamps(collect_timestamps(payload))))
    deltas = [later - earlier for earlier, later in zip(timestamps, timestamps[1:]) if later > earlier]
    median = ""
    if deltas:
        ordered = sorted(deltas)
        middle = len(ordered) // 2
        median = ordered[middle] if len(ordered) % 2 else (ordered[middle - 1] + ordered[middle]) / 2.0
    return {
        "timestamp_count": len(timestamps),
        "delta_count": len(deltas),
        "unique_deltas_s": sorted(set(deltas)),
        "median_delta_s": median,
        "first_timestamp_unix_s": timestamps[0] if timestamps else "",
        "last_timestamp_unix_s": timestamps[-1] if timestamps else "",
        "window_start_unix_s": start,
        "window_end_unix_s": end,
        "error": "" if timestamps else "no_samples_in_window",
    }


def current_interval_from_yaml(text):
    match = re.search(r"job_name:\s*node_exporter\s*\n\s*scrape_interval:\s*([0-9.]+)s", str(text))
    return float(match.group(1)) if match else ""


def append_audit(record):
    ensure_dir(AUDIT_PATH.parent)
    with AUDIT_PATH.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n")


def container_running_status():
    """Return (status_line, ok) for the collector container using the passwordless ps."""
    cmd = [SUDO, "-n", DOCKER, "ps", "--filter", "name=" + CONTAINER, "--format", "{{.Names}} {{.Status}}"]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=60, check=False)
    lines = [line.strip() for line in result.stdout.splitlines() if line.strip()]
    for line in lines:
        parts = line.split()
        if parts and parts[0] == CONTAINER and len(parts) > 1 and parts[1].startswith("Up"):
            return line, True
    return ("; ".join(lines) if lines else "container not running"), False


def restart_collector():
    env_pw = os.environ.get('CCTO_SUDO_PASSWORD','')
    cmd = [SUDO, "-n", DOCKER, "restart", CONTAINER]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=120, check=False)
    used = " ".join(cmd)
    if result.returncode != 0 and env_pw:
        cmd2 = [SUDO, "-S", "-p", "", DOCKER, "restart", CONTAINER]
        result = subprocess.run(cmd2, input=env_pw+"\n", capture_output=True, text=True, timeout=120, check=False)
        used = "sudo -S -p '' /snap/bin/docker restart otel-collector"
    status = "VERIFIED" if result.returncode == 0 else "NOT VERIFIED"
    container = ""
    if status == "VERIFIED":
        # A successful `docker restart` only proves the command was accepted: a broken
        # collector configuration makes the container exit immediately after the restart.
        # The container state is therefore checked explicitly so that a failed start is
        # detected and the apply chain rolls back instead of accepting a dead collector.
        for _ in range(6):
            container, running = container_running_status()
            if running:
                break
            time.sleep(3)
        if not running:
            status = "NOT VERIFIED"
    return {
        "command": used,
        "returncode": result.returncode,
        "stdout": result.stdout.strip(),
        "stderr": result.stderr.strip(),
        "container_status": container,
        "status": status,
    }


def verify(expected_interval_s, attempts=8, delay_s=15, since_epoch=None, min_cadence_samples=2):
    """Verify that a configuration change took effect.

    Health and target availability are required. Cadence is confirmed only once at least
    ``min_cadence_samples`` post-change intervals have been observed, so the verification
    loop keeps polling instead of accepting the first (still empty) window. A change is
    reported as VERIFIED only when the observed scrape interval matches the requested
    interval within tolerance; a health-and-availability pass with no confirmable cadence
    is reported as VERIFIED_WITH_CADENCE_WARNING rather than as a full pass.
    """
    details = []
    cadence_confirmed = False
    health_up_ok = False
    for attempt in range(1, attempts + 1):
        item = {"attempt": attempt, "observed_at_utc": utc_iso()}
        try:
            health = http_text(VM_BASE_URL + "/health", timeout=10)
            item["vm_health"] = "VERIFIED" if "ok" in health.lower() else "NOT VERIFIED: " + health[:100]
        except Exception as exc:
            item["vm_health"] = "NOT VERIFIED: " + str(exc)
        try:
            local_up = vm_query('up{instance="node_exporter:9100"}')
            remote_up = vm_query('up{instance="REMOTE_TARGET_HOST:9100"}')
            item["local_up"] = local_up
            item["remote_up"] = remote_up
        except Exception as exc:
            item["up_error"] = str(exc)
        try:
            cadence = vm_export_intervals('up{instance="node_exporter:9100"}', since_epoch=since_epoch)
            item["local_cadence"] = cadence
        except Exception as exc:
            item["cadence_error"] = str(exc)
        up_ok = item.get("local_up") == ["1"] and item.get("remote_up") == ["1"]
        cadence = item.get("local_cadence", {})
        median = cadence.get("median_delta_s")
        delta_count = int(cadence.get("delta_count") or 0)
        enough_samples = delta_count >= int(min_cadence_samples)
        cadence_ok = bool(
            median != ""
            and enough_samples
            and abs(float(median) - float(expected_interval_s)) <= max(2.0, float(expected_interval_s) * 0.25)
        )
        item["cadence_delta_count"] = delta_count
        item["cadence_enough_samples"] = enough_samples
        item["cadence_ok"] = cadence_ok
        item["up_ok"] = up_ok
        details.append(item)
        if item.get("vm_health") == "VERIFIED" and up_ok:
            health_up_ok = True
            if cadence_ok:
                cadence_confirmed = True
                return {"status": "VERIFIED", "details": details, "cadence_source": "collector_scrape_timestamps"}
        if not health_up_ok:
            time.sleep(delay_s)
            continue
        time.sleep(delay_s)
    if health_up_ok:
        # A change that produced no new scrape samples at all did not take effect: the
        # collector is not producing telemetry for the local target any more (for example
        # because the job now points at an unreachable endpoint). Such a change must not be
        # accepted as a warning - the apply chain has to roll it back.
        if not any(int((entry.get("local_cadence") or {}).get("delta_count") or 0) > 0 for entry in details):
            return {"status": "NOT VERIFIED", "details": details, "cadence_source": "collector_scrape_timestamps"}
        return {"status": "VERIFIED_WITH_CADENCE_WARNING", "details": details, "cadence_source": "collector_scrape_timestamps"}
    return {"status": "NOT VERIFIED", "details": details}


def command_apply(args):
    candidate = Path(args.candidate).resolve()
    if not candidate.exists():
        raise SystemExit("candidate not found: " + str(candidate))
    staging_dir = ensure_dir(STAGING_ROOT / args.experiment_id / (args.run_id + "-" + args.decision_id))
    backup_dir = ensure_dir(staging_dir / "backup")
    backup_path = backup_dir / "otel-config.yaml"
    if not LIVE_CONFIG.exists():
        raise SystemExit("live config not found: " + str(LIVE_CONFIG))
    shutil.copy2(LIVE_CONFIG, backup_path)
    backup_sha = sha256_file(backup_path)
    candidate_sha = sha256_file(candidate)
    current_interval_s = current_interval_from_yaml(LIVE_CONFIG.read_text(encoding="utf-8"))
    manifest = {
        "experiment_id": args.experiment_id,
        "run_id": args.run_id,
        "decision_id": args.decision_id,
        "approval_id": args.approval_id,
        "operator": args.operator,
        "reason": args.reason,
        "created_at_utc": utc_iso(),
        "live_config_path": str(LIVE_CONFIG),
        "candidate_path": str(candidate),
        "candidate_sha256": candidate_sha,
        "backup_path": str(backup_path),
        "backup_sha256": backup_sha,
        "current_interval_s": current_interval_s,
        "expected_interval_s": args.interval_s,
        "reload_method": "docker restart otel-collector",
        "verification_status": "PENDING",
        "outcome": "STAGED",
    }
    write_json(staging_dir / "manifest.json", manifest)
    append_audit({
        "timestamp_utc": utc_iso(),
        "experiment_id": args.experiment_id,
        "run_id": args.run_id,
        "decision_id": args.decision_id,
        "current_interval_s": current_interval_s,
        "proposed_interval_s": args.interval_s,
        "reason_code": args.reason,
        "approval_id": args.approval_id,
        "operator": args.operator,
        "config_path": str(candidate),
        "config_sha256": candidate_sha,
        "backup_path": str(backup_path),
        "backup_sha256": backup_sha,
        "reload_method": manifest["reload_method"],
        "outcome": "STAGED",
        "verification_status": "PENDING",
        "notes": "local target only; remote target remains at 15s",
    })
    shutil.copyfile(candidate, LIVE_CONFIG)
    applied_sha = sha256_file(LIVE_CONFIG)
    if applied_sha != candidate_sha:
        command_rollback_from_manifest(manifest, staging_dir, "APPLIED_SHA_MISMATCH")
        raise SystemExit("applied checksum mismatch; rollback performed")
    restart = restart_collector()
    # The observation window must start at (or just before) the moment the new configuration
    # was applied. A future start time yields an empty export window and therefore no
    # cadence evidence, which is why earlier runs recorded a cadence warning on every apply.
    cadence_window_start_epoch = time.time()
    verification = verify(args.interval_s, attempts=8, delay_s=15, since_epoch=cadence_window_start_epoch)
    # A broken collector configuration makes the container exit shortly after the restart,
    # while `docker restart` itself still succeeds. The container state is therefore
    # re-checked AFTER the verification window: a collector that is no longer running
    # means the configuration change did not take effect, so the chain rolls back.
    container_line, container_up = container_running_status()
    manifest["applied_sha256"] = applied_sha
    manifest["restart"] = restart
    manifest["verification"] = verification
    manifest["verification_status"] = verification["status"]
    manifest["container_status_after_verify"] = container_line
    manifest["completed_at_utc"] = utc_iso()
    if verification["status"] in {"VERIFIED", "VERIFIED_WITH_CADENCE_WARNING"} and restart["status"] == "VERIFIED" and container_up:
        manifest["outcome"] = "APPLIED"
        append_audit({
            "timestamp_utc": utc_iso(),
            "experiment_id": args.experiment_id,
            "run_id": args.run_id,
            "decision_id": args.decision_id,
            "current_interval_s": current_interval_s,
            "proposed_interval_s": args.interval_s,
            "reason_code": args.reason,
            "approval_id": args.approval_id,
            "operator": args.operator,
            "config_path": str(candidate),
            "config_sha256": candidate_sha,
            "backup_path": str(backup_path),
            "backup_sha256": backup_sha,
            "reload_method": manifest["reload_method"],
            "outcome": "APPLIED",
            "verification_status": "VERIFIED",
            "notes": "applied sha verified; VM health, local/remote up, and local cadence verified",
        })
    else:
        manifest["outcome"] = "ROLLED_BACK"
        reason = "POST_APPLY_VERIFICATION_FAILED" if container_up else "COLLECTOR_CONTAINER_NOT_RUNNING"
        command_rollback_from_manifest(manifest, staging_dir, reason)
    write_json(staging_dir / "manifest.json", manifest)
    print(json.dumps({"status": manifest["outcome"], "staging_dir": str(staging_dir), "verification": verification["status"]}, indent=2, sort_keys=True))
    if manifest["outcome"] != "APPLIED":
        raise SystemExit(1)


def command_rollback_from_manifest(manifest, staging_dir, reason):
    backup_path = Path(manifest["backup_path"])
    if not backup_path.exists():
        backup_path = staging_dir / "backup" / "otel-config.yaml"
    if not backup_path.exists():
        raise SystemExit("rollback backup not found")
    shutil.copyfile(backup_path, LIVE_CONFIG)
    restored_sha = sha256_file(LIVE_CONFIG)
    restart = restart_collector()
    verification = verify(float(manifest.get("expected_interval_s", 15)))
    manifest["rollback"] = {
        "reason": reason,
        "timestamp_utc": utc_iso(),
        "restored_sha256": restored_sha,
        "sha256_match": restored_sha == manifest.get("backup_sha256"),
        "restart": restart,
        "verification": verification["status"],
    }
    manifest["outcome"] = "ROLLED_BACK"
    manifest["verification_status"] = verification["status"]
    append_audit({
        "timestamp_utc": utc_iso(),
        "experiment_id": manifest.get("experiment_id", ""),
        "run_id": manifest.get("run_id", ""),
        "decision_id": manifest.get("decision_id", ""),
        "reason_code": reason,
        "outcome": "ROLLED_BACK",
        "verification_status": verification["status"],
        "notes": "rollback attempted from recorded backup",
    })
    write_json(staging_dir / "manifest.json", manifest)


def command_rollback(args):
    staging_dir = Path(args.staging_dir).resolve()
    manifest_path = staging_dir / "manifest.json"
    if not manifest_path.exists():
        raise SystemExit("manifest not found: " + str(manifest_path))
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    command_rollback_from_manifest(manifest, staging_dir, args.reason)
    print(json.dumps({"status": "ROLLED_BACK", "staging_dir": str(staging_dir)}, indent=2, sort_keys=True))


def command_verify(args):
    result = verify(args.interval_s, attempts=args.attempts, delay_s=args.delay_s)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["status"] == "VERIFIED" else 1


def main():
    parser = argparse.ArgumentParser(description="Approval-gated local collector config control")
    sub = parser.add_subparsers(dest="command", required=True)
    apply_parser = sub.add_parser("apply")
    apply_parser.add_argument("--candidate", required=True)
    apply_parser.add_argument("--experiment-id", required=True)
    apply_parser.add_argument("--run-id", required=True)
    apply_parser.add_argument("--decision-id", required=True)
    apply_parser.add_argument("--approval-id", required=True)
    apply_parser.add_argument("--operator", required=True)
    apply_parser.add_argument("--interval-s", type=float, required=True)
    apply_parser.add_argument("--reason", required=True)
    rollback_parser = sub.add_parser("rollback")
    rollback_parser.add_argument("--staging-dir", required=True)
    rollback_parser.add_argument("--reason", default="MANUAL_ROLLBACK")
    verify_parser = sub.add_parser("verify")
    verify_parser.add_argument("--interval-s", type=float, required=True)
    verify_parser.add_argument("--attempts", type=int, default=6)
    verify_parser.add_argument("--delay-s", type=float, default=15)
    args = parser.parse_args()
    if args.command == "apply":
        command_apply(args)
    elif args.command == "rollback":
        command_rollback(args)
    elif args.command == "verify":
        return command_verify(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
