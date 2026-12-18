import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiment"))

from utils import write_json
from validation import load_config, validate_environment


DEFAULT_OUTPUT = Path(__file__).resolve().parents[1] / "reports" / "environment_validation.json"


def summarize(report, output):
    vm = report.get("vm", {}) if isinstance(report.get("vm"), dict) else {}
    grafana = report.get("grafana", {}) if isinstance(report.get("grafana"), dict) else {}
    processes = report.get("processes", {}) if isinstance(report.get("processes"), dict) else {}
    verified = all([
        vm.get("status") == "VERIFIED",
        grafana.get("verification_status") == "VERIFIED",
        processes.get("verification_status") == "VERIFIED",
    ])
    return {
        "output": str(output),
        "experiment_id": report.get("experiment_id", ""),
        "target": report.get("target", ""),
        "generated_at_utc": report.get("generated_at_utc", ""),
        "config_sha256": report.get("config_sha256", ""),
        "status": "VERIFIED" if verified else "NOT VERIFIED",
        "vm_status": vm.get("status", ""),
        "grafana_status": grafana.get("verification_status", ""),
        "processes_status": processes.get("verification_status", ""),
    }


def main():
    parser = argparse.ArgumentParser(description="Validate the CCTO experiment environment without changing it")
    parser.add_argument("--config", required=True)
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT))
    args = parser.parse_args()
    output = Path(args.output).resolve()
    try:
        config = load_config(args.config)
        report = validate_environment(config)
    except Exception as exc:
        error_report = {
            "status": "ERROR",
            "error": str(exc),
            "output": str(output),
            "config_path": str(Path(args.config).resolve()),
        }
        try:
            write_json(output, error_report)
        except Exception:
            pass
        print(json.dumps(error_report, indent=2, sort_keys=True))
        return 1
    write_json(output, report)
    print(json.dumps(summarize(report, output), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
