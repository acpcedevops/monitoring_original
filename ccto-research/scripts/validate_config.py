import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiment"))

from validation import load_config, validate_config


def build_result(config_path):
    try:
        config = load_config(config_path)
    except Exception as exc:
        return {
            "valid": False,
            "errors": ["failed to load config: " + str(exc)],
            "warnings": [],
            "config_path": str(Path(config_path).resolve()),
        }
    result = validate_config(config)
    result["config_path"] = config.get("_config_path", "")
    return result


def main():
    parser = argparse.ArgumentParser(description="Validate a CCTO experiment configuration")
    parser.add_argument("--config", required=True)
    args = parser.parse_args()
    result = build_result(args.config)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result.get("valid") else 1


if __name__ == "__main__":
    raise SystemExit(main())
