#!/usr/bin/env python3
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiment"))

from utils import read_json, write_json
from wato import WATOConfig

BASE = ROOT / "configurations" / "wato_policy.json"
ABLATIONS = {
    "A1_NO_WORKLOAD_AWARENESS": "disable_workload_awareness",
    "A2_NO_QUALITY_CONSTRAINTS": "disable_quality_constraints",
    "A3_NO_HYSTERESIS": "disable_hysteresis",
    "A4_NO_COOLDOWN": "disable_cooldown",
}


def main():
    base = read_json(BASE)
    outputs = []
    for ablation, flag in ABLATIONS.items():
        policy = json.loads(json.dumps(base))
        policy["ablation_id"] = ablation
        policy[flag] = True
        config = WATOConfig(policy)
        path = BASE.with_name("wato_policy_" + ablation.lower() + ".json")
        write_json(path, policy)
        outputs.append({"ablation_id": ablation, "path": str(path), "checksum": config.checksum})
    policy = json.loads(json.dumps(base))
    policy["ablation_id"] = "A5_COMPLETE"
    config = WATOConfig(policy)
    path = BASE.with_name("wato_policy_a5_complete.json")
    write_json(path, policy)
    outputs.append({"ablation_id": "A5_COMPLETE", "path": str(path), "checksum": config.checksum})
    print(json.dumps(outputs, indent=2))


if __name__ == "__main__":
    main()
