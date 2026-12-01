import shlex
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from utils import read_json, utc_iso
from vm_client import VictoriaMetricsClient, require_success


ALLOWED_WORKLOADS = {"idle", "normal", "cpu_spike", "memory_pressure", "disk_write", "network_get", "scheduled"}


def load_config(path):
    config_path = Path(path).resolve()
    config = read_json(config_path)
    config["_config_path"] = str(config_path)
    return config


def validate_config(config):
    errors = []
    warnings = []
    required = ["experiment_id", "baseline_id", "target", "vm", "configured_interval_s", "workload", "raw_metrics"]
    for field in required:
        if field not in config:
            errors.append("missing field: " + field)
    if "base_url" not in config.get("vm", {}):
        errors.append("missing field: vm.base_url")
    if not isinstance(config.get("configured_interval_s"), (int, float)) or config.get("configured_interval_s") <= 0:
        errors.append("configured_interval_s must be positive")
    workload = config.get("workload", {})
    if workload.get("type") not in ALLOWED_WORKLOADS:
        errors.append("workload.type must be one of " + ", ".join(sorted(ALLOWED_WORKLOADS)))
    if not isinstance(workload.get("duration_s"), (int, float)) or workload.get("duration_s") <= 0:
        errors.append("workload.duration_s must be positive")
    if workload.get("execution") not in {"local", "external_command"}:
        errors.append("workload.execution must be local or external_command")
    if workload.get("execution") == "external_command" and not workload.get("command"):
        warnings.append("external_command workload has no command; runner will exclude the run")
    raw_metrics = config.get("raw_metrics", [])
    if not isinstance(raw_metrics, list) or not raw_metrics:
        errors.append("raw_metrics must be a non-empty list")
    config_path = config.get("_config_path")
    collector_config = config.get("collector_config")
    if collector_config:
        resolved = (Path(config_path).parent / collector_config).resolve() if config_path else Path(collector_config).resolve()
        if not resolved.exists():
            errors.append("collector_config not found: " + str(resolved))
    apply_command = config.get("apply_command")
    if apply_command:
        warnings.append("apply_command is configured; runner requires --allow-apply and will not modify the stack by default")
        try:
            shlex.split(apply_command)
        except ValueError as exc:
            errors.append("invalid apply_command: " + str(exc))
    return {"valid": not errors, "errors": errors, "warnings": warnings, "validated_at_utc": utc_iso()}


def command_output(command):
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=20, check=False)
        return {
            "command": " ".join(command),
            "returncode": result.returncode,
            "stdout": result.stdout.strip(),
            "stderr": result.stderr.strip(),
            "status": "VERIFIED" if result.returncode == 0 else "NOT VERIFIED",
        }
    except (OSError, subprocess.SubprocessError) as exc:
        return {"command": " ".join(command), "returncode": "", "stdout": "", "stderr": str(exc), "status": "NOT VERIFIED"}


def verify_vm(client, target_instance):
    result = {"status": "NOT VERIFIED"}
    try:
        health = client.health()
        result["health"] = health
        versions = client.version_metrics()
        result["versions"] = versions
        up_query = 'up{instance="' + target_instance + '"}'
        up = client.query(up_query)
        result["up_query"] = up
        payload = require_success(up, "up query")
        values = []
        for series in payload.get("data", {}).get("result", []):
            values.append(series.get("value", [None, ""])[1])
        result["up_values"] = values
        end = int(datetime.now(timezone.utc).timestamp())
        exported = client.export(['up{instance="' + target_instance + '"}'], end - 120, end)
        result["export"] = {"status": exported["status"], "response_bytes": exported["response_bytes"], "url": exported["url"]}
        result["status"] = "VERIFIED" if health["status"] == 200 and values and all(value == "1" for value in values) else "NOT VERIFIED"
    except Exception as exc:
        result["error"] = str(exc)
    return result


def verify_grafana(base_url):
    import urllib.request

    url = base_url.rstrip("/") + "/api/health"
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "ccto-research/1.0"})
        with urllib.request.urlopen(request, timeout=10.0) as response:
            body = response.read().decode("utf-8", "replace").strip()
            status = response.status
        return {"url": url, "status_code": status, "body": body, "verification_status": "VERIFIED" if status == 200 else "NOT VERIFIED"}
    except Exception as exc:
        return {"url": url, "error": str(exc), "verification_status": "NOT VERIFIED"}


def validate_environment(config):
    vm = config.get("vm", {})
    client = VictoriaMetricsClient(vm.get("base_url", "http://localhost:8428"), float(vm.get("timeout_s", 15)))
    report = {
        "generated_at_utc": utc_iso(),
        "experiment_id": config.get("experiment_id"),
        "target": config.get("target"),
        "config_sha256": "",
        "host": {},
        "vm": {},
        "grafana": {},
        "processes": {},
    }
    config_path = config.get("_config_path")
    if config_path and Path(config_path).exists():
        from utils import sha256_file

        report["config_sha256"] = sha256_file(config_path)
    report["host"]["os_release"] = command_output(["lsb_release", "-a"])
    report["host"]["kernel"] = command_output(["uname", "-sr"])
    report["host"]["cpu"] = command_output(["lscpu"])
    report["host"]["memory"] = command_output(["free", "-h"])
    report["host"]["disk"] = command_output(["df", "-h"])
    report["host"]["docker_version"] = command_output(["docker", "version"])
    report["host"]["docker_compose_version"] = command_output(["docker", "compose", "version"])
    report["vm"] = verify_vm(client, config.get("target", ""))
    report["grafana"] = verify_grafana(vm.get("grafana_url", "http://localhost:3000"))
    from overhead import discover_processes

    names = config.get("overhead", {}).get("process_names", ["otelcol-contrib", "victoria-metrics-prod", "grafana", "node_exporter"])
    processes = discover_processes(names)
    report["processes"] = {
        "verification_status": "VERIFIED" if processes else "NOT VERIFIED",
        "matched": processes,
        "names": names,
    }
    return report
