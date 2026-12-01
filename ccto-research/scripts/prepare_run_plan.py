import argparse
import hashlib
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiment"))

from utils import write_json


def parse_values(values):
    result = []
    for value in values:
        for part in str(value).split(","):
            item = part.strip()
            if item and item not in result:
                result.append(item)
    return result


def parse_seeds(values):
    result = []
    for value in parse_values(values):
        try:
            seed = int(value)
        except ValueError:
            raise ValueError("seed must be an integer: " + value)
        if seed not in result:
            result.append(seed)
    return result


def plan_seed_for(experiment_id):
    digest = hashlib.sha256(experiment_id.encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big")


def build_plan(experiment_id, seeds, workloads, targets, baselines, repeats):
    plan_seed = plan_seed_for(experiment_id)
    entries = []
    for baseline_id in baselines:
        for workload_type in workloads:
            for target in targets:
                for repeat_index in range(1, repeats + 1):
                    entries.append({
                        "experiment_id": experiment_id,
                        "baseline_id": baseline_id,
                        "workload_type": workload_type,
                        "target": target,
                        "repeat_index": repeat_index,
                        "seed": seeds[(repeat_index - 1) % len(seeds)],
                    })
    rng = random.Random(plan_seed)
    rng.shuffle(entries)
    for run_order, entry in enumerate(entries, start=1):
        entry["run_order"] = run_order
        entry["run_id"] = "RUN-" + experiment_id + "-" + format(run_order, "03d")
    ordered_keys = ["experiment_id", "run_id", "baseline_id", "workload_type", "target", "repeat_index", "run_order", "seed"]
    runs = [{key: entry[key] for key in ordered_keys} for entry in entries]
    return {
        "experiment_id": experiment_id,
        "plan_seed": plan_seed,
        "seeds": seeds,
        "workloads": workloads,
        "targets": targets,
        "baselines": baselines,
        "repeats": repeats,
        "total_runs": len(runs),
        "runs": runs,
    }


def main():
    parser = argparse.ArgumentParser(description="Generate a deterministic randomized CCTO run plan")
    parser.add_argument("--experiment-id", required=True)
    parser.add_argument("--seeds", required=True, action="append")
    parser.add_argument("--workloads", required=True, action="append")
    parser.add_argument("--targets", required=True, action="append")
    parser.add_argument("--baselines", required=True, action="append")
    parser.add_argument("--repeats", required=True, type=int)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    experiment_id = args.experiment_id.strip()
    workloads = parse_values(args.workloads)
    targets = parse_values(args.targets)
    baselines = parse_values(args.baselines)
    try:
        seeds = parse_seeds(args.seeds)
    except ValueError as exc:
        parser.error(str(exc))
    if not experiment_id:
        parser.error("--experiment-id must not be empty")
    if not seeds:
        parser.error("--seeds must contain at least one integer")
    if not workloads:
        parser.error("--workloads must contain at least one value")
    if not targets:
        parser.error("--targets must contain at least one value")
    if not baselines:
        parser.error("--baselines must contain at least one value")
    if args.repeats < 1:
        parser.error("--repeats must be at least 1")
    plan = build_plan(experiment_id, seeds, workloads, targets, baselines, args.repeats)
    output = Path(args.output).resolve()
    write_json(output, plan)
    print(json.dumps({"output": str(output), "plan_seed": plan["plan_seed"], "total_runs": plan["total_runs"]}, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
