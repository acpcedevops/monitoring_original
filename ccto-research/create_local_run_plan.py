import json
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXPERIMENT_ID = "EXP-20261128T090000Z-LOCAL01"
SEED = 20261128
BASELINES = [
    ("L1", 5),
    ("L2", 5),
    ("L3", 10),
    ("L4", 15),
    ("L5", 30),
]
WORKLOADS = ["idle", "normal", "cpu_spike"]
REPEATS = 5


def main():
    runs = []
    for baseline, interval in BASELINES:
        for workload in WORKLOADS:
            for repeat in range(1, REPEATS + 1):
                runs.append({
                    "experiment_id": EXPERIMENT_ID,
                    "baseline_id": baseline,
                    "workload_type": workload,
                    "repeat_index": repeat,
                    "configured_interval_s": interval,
                    "config_path": "configurations/" + baseline.lower() + "_" + workload + "_" + str(interval) + "s.json",
                    "run_id": "RUN-LOCAL01-" + baseline + "-" + workload.upper() + "-R" + str(repeat).zfill(2),
                })
    random.Random(SEED).shuffle(runs)
    for order, run in enumerate(runs, 1):
        run["run_order"] = order
    output = ROOT / "datasets" / "local_phase_a_run_plan.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps({
        "experiment_id": EXPERIMENT_ID,
        "seed": SEED,
        "status": "ACTIVE_PHASE_A",
        "duration_s": 60,
        "warmup_s": 120,
        "cooldown_s": 60,
        "run_count": len(runs),
        "runs": runs,
    }, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"plan": str(output), "run_count": len(runs), "seed": SEED}, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
