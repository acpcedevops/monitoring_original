#!/usr/bin/env python3
"""Publication figures for the WATO V4 evidence (Stages 1-4).

Re-derives every figure from the V4 raw evidence using the tested V3 helper
`metric_summary`; no V3 number is reused. Each figure is written as a 300-dpi PNG and a
vector PDF, matching the Stage-1/Stage-2 publication convention.

Usage:
  python3 ccto-research/scripts/generate_wato_v4_figures.py \
      --evidence-root research/evidence/new_wato_live_experiments \
      --output-root  research/evidence/new_wato_live_experiments/EXP-WATO-V4-ANALYSIS
"""
import argparse
import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
WORKSPACE = ROOT.parent
sys.path.insert(0, str(ROOT / "scripts"))

from analyze_wato_v3_science import metric_summary  # noqa: E402
from analyze_wato_v4_science import (  # noqa: E402
    ABLATION_BASELINES,
    FIXED_BASELINES,
    MAIN_BASELINES,
    RAMP_BASELINES,
    WORKLOADS,
    load_v4_runs,
)

MAIN_EXP = "EXP-WATO-MAIN-V4"
ABLATION_EXP = "EXP-WATO-ABLATION-V4"
RAMP_EXP = "EXP-WATO-RAMP-V4"
FAULT_EXP = "EXP-WATO-FAULT-V4"

FIXED_LABELS = ["Adaptive", "5 s", "10 s", "15 s", "30 s"]
ABLATION_LABELS = ["A5 complete", "A1 no-workload", "A2 no-quality-floor", "A3 no-hysteresis",
                   "A4 no-cooldown", "A6 no-missing-ceiling", "A7 no-event-guard"]
RAMP_LABELS = ["A5 complete", "A3 no-hysteresis", "A4 no-cooldown"]


def group_values(runs, baseline, workload, metric):
    return [run[metric] for run in runs
            if run.get("baseline_id") == baseline and run.get("workload_type") == workload
            and run.get(metric) is not None]


def bar_groups(ax, runs, baselines, labels, metric, scale=1.0, workloads=None):
    workloads = workloads or WORKLOADS
    x = np.arange(len(workloads))
    width = min(0.16, 0.8 / max(len(baselines), 1))
    for index, (baseline, label) in enumerate(zip(baselines, labels)):
        values, lows, highs = [], [], []
        for workload in workloads:
            summary = metric_summary([v * scale for v in group_values(runs, baseline, workload, metric)])
            mean = summary["mean"]
            values.append(mean if mean is not None else 0.0)
            lows.append((mean - summary["ci95_low"]) if mean is not None else 0.0)
            highs.append((summary["ci95_high"] - mean) if mean is not None else 0.0)
        ax.bar(x + (index - (len(baselines) - 1) / 2) * width, values, width, label=label,
               yerr=[lows, highs], capsize=2.5, alpha=0.9)
    ax.set_xticks(x, [w.title() for w in workloads])
    ax.grid(axis="y", alpha=0.25)
    ax.set_axisbelow(True)


def save(fig, path):
    fig.savefig(path.with_suffix(".png"), dpi=300, bbox_inches="tight")
    fig.savefig(path.with_suffix(".pdf"), bbox_inches="tight")
    plt.close(fig)


def fig_cpu(graph_dir, main_runs):
    fig, ax = plt.subplots(figsize=(9.2, 5.4))
    bar_groups(ax, main_runs, MAIN_BASELINES, FIXED_LABELS, "monitoring_cpu_mean_percent")
    ax.set_ylabel("Monitoring CPU (% of one logical CPU)")
    ax.set_title("V4 monitoring CPU overhead (mean and 95 % CI)")
    ax.legend(ncol=5, fontsize=8, loc="upper left")
    fig.tight_layout()
    save(fig, graph_dir / "fig01_cpu_overhead")


def fig_ram(graph_dir, main_runs):
    fig, ax = plt.subplots(figsize=(9.2, 5.4))
    bar_groups(ax, main_runs, MAIN_BASELINES, FIXED_LABELS, "monitoring_ram_peak_bytes",
               scale=1 / (1024 * 1024))
    ax.set_ylabel("Peak monitoring RSS (MiB)")
    ax.set_title("V4 monitoring RAM peak (mean and 95 % CI)")
    ax.legend(ncol=5, fontsize=8, loc="upper left")
    fig.tight_layout()
    save(fig, graph_dir / "fig02_ram_peak")


def fig_network_storage(graph_dir, main_runs):
    fig, axes = plt.subplots(1, 2, figsize=(13, 5.2))
    bar_groups(axes[0], main_runs, MAIN_BASELINES, FIXED_LABELS, "vm_network_rx_mb_per_hour")
    axes[0].set_ylabel("VictoriaMetrics RX (MiB/hour)")
    axes[0].set_title("Verified namespace network proxy")
    bar_groups(axes[1], main_runs, MAIN_BASELINES, FIXED_LABELS, "storage_delta_mb_per_hour")
    axes[1].set_ylabel("Signed storage delta (MiB/hour)")
    axes[1].set_title("Apparent VictoriaMetrics volume growth")
    axes[0].legend(ncol=3, fontsize=8)
    fig.tight_layout()
    save(fig, graph_dir / "fig03_network_storage")


def fig_samples(graph_dir, main_runs):
    fig, ax = plt.subplots(figsize=(9.2, 5.4))
    bar_groups(ax, main_runs, MAIN_BASELINES, FIXED_LABELS, "observed_samples")
    ax.set_ylabel("Observed telemetry samples per run")
    ax.set_title("V4 telemetry sample count (mean and 95 % CI)")
    ax.legend(ncol=5, fontsize=8, loc="upper left")
    fig.tight_layout()
    save(fig, graph_dir / "fig04_telemetry_samples")


def fig_detection(graph_dir, detection_rows, name, title):
    order = [row for row in detection_rows if row.get("scope") == "overall"]
    labels = []
    for row in order:
        labels.append(f"{row['baseline_id']}\n{row['workload_type']}")
    x = np.arange(len(order))
    fig, axes = plt.subplots(1, 2, figsize=(14, 5.6))
    axes[0].bar(x, [row["recall"] for row in order], label="Recall", alpha=0.85)
    axes[0].bar(x, [row["precision"] for row in order], label="Precision", alpha=0.5)
    axes[0].set_ylim(0, 1.08)
    axes[0].set_ylabel("Pooled proportion")
    axes[0].set_title(title)
    axes[0].legend(fontsize=8)
    axes[1].bar(x, [row["false_positive_rate"] for row in order], label="FPR", alpha=0.85)
    axes[1].bar(x, [row["false_negative_rate"] for row in order], label="FNR", alpha=0.5)
    axes[1].set_ylim(0, 1.08)
    axes[1].set_ylabel("Pooled rate")
    axes[1].set_title("False-positive and false-negative rates")
    axes[1].legend(fontsize=8)
    for axis in axes:
        axis.set_xticks(x, labels, rotation=60, ha="right", fontsize=7)
        axis.grid(axis="y", alpha=0.25)
        axis.set_axisbelow(True)
    fig.tight_layout()
    save(fig, graph_dir / name)


def fig_delay(graph_dir, detection_rows, name, title):
    order = [row for row in detection_rows if row.get("scope") == "overall"]
    labels = [f"{row['baseline_id']}\n{row['workload_type']}" for row in order]
    x = np.arange(len(order))
    fig, ax = plt.subplots(figsize=(13, 5.4))
    ax.bar(x, [row["detection_delay_mean_s"] for row in order], alpha=0.85)
    ax.set_ylabel("Detection delay (s)")
    ax.set_title(title)
    ax.set_xticks(x, labels, rotation=60, ha="right", fontsize=7)
    ax.grid(axis="y", alpha=0.25)
    ax.set_axisbelow(True)
    fig.tight_layout()
    save(fig, graph_dir / name)


def fig_ablation_effects(graph_dir, comparison_rows):
    """Relative effect of each single-factor ablation on samples and CPU."""
    metrics = [("observed_samples", "Telemetry samples"), ("monitoring_cpu_mean_percent", "Monitoring CPU")]
    overall = [row for row in comparison_rows if row.get("scope") == "overall"]
    treatments = sorted({row["treatment_baseline"] for row in overall})
    fig, axes = plt.subplots(1, len(metrics), figsize=(14, 5.2))
    for axis, (metric, label) in zip(axes, metrics):
        values = []
        errors = []
        for treatment in treatments:
            rows = [row for row in overall if row["treatment_baseline"] == treatment and row["metric"] == metric]
            if not rows:
                values.append(0.0)
                errors.append(0.0)
                continue
            row = rows[0]
            change = row.get("paired_percent_change_mean")
            low = row.get("bootstrap_ci95_low")
            high = row.get("bootstrap_ci95_high")
            values.append(float(change) if change is not None else 0.0)
            errors.append([max(0.0, float(values[-1]) - float(low)) if low is not None else 0.0,
                           max(0.0, float(high) - float(values[-1])) if high is not None else 0.0])
        yerr = np.array(errors).T if errors else None
        colors = ["#c0392b" if value < 0 else "#27ae60" for value in values]
        axis.bar(np.arange(len(treatments)), values, color=colors, yerr=yerr, capsize=3, alpha=0.9)
        axis.axhline(0, color="black", linewidth=0.8)
        axis.set_xticks(np.arange(len(treatments)), treatments, rotation=30, ha="right", fontsize=7)
        axis.set_ylabel("Relative change vs complete WATO (%)")
        axis.set_title(label)
        axis.grid(axis="y", alpha=0.25)
        axis.set_axisbelow(True)
    fig.suptitle("V4 single-factor ablation effects (negative = the complete policy costs more)", fontsize=10)
    fig.tight_layout()
    save(fig, graph_dir / "fig07_ablation_effects")


def fig_fault(graph_dir, fault_rows):
    labels = [row.get("fault_type", "") + " " + row.get("fault_id", "").split("-")[-2] + "s/" + row.get("fault_id", "").split("-")[-1] for row in fault_rows]
    x = np.arange(len(fault_rows))
    fig, axes = plt.subplots(1, 2, figsize=(14, 5.2))
    axes[0].bar(x, [1 if row.get("rollback_status") == "ROLLED_BACK" else 0 for row in fault_rows],
                color="#27ae60", alpha=0.9)
    axes[0].set_ylim(0, 1.3)
    axes[0].set_yticks([0, 1], ["not rolled back", "automatic rollback"])
    axes[0].set_title("Automatic rollback per fault scenario")
    axes[1].bar(x, [1 if row.get("inclusion_status") == "INCLUDED" else 0 for row in fault_rows],
                color="#2980b9", alpha=0.9)
    axes[1].set_ylim(0, 1.3)
    axes[1].set_yticks([0, 1], ["excluded", "included"])
    axes[1].set_title("Scenario inclusion")
    for axis in axes:
        axis.set_xticks(x, labels, rotation=60, ha="right", fontsize=6)
        axis.grid(axis="y", alpha=0.25)
        axis.set_axisbelow(True)
    fig.suptitle("V4 fault-injection outcomes (12 scenarios)", fontsize=10)
    fig.tight_layout()
    save(fig, graph_dir / "fig08_fault_injection")


def main():
    parser = argparse.ArgumentParser(description="Generate the WATO V4 publication figures")
    parser.add_argument("--evidence-root", default=str(WORKSPACE / "research" / "evidence" / "new_wato_live_experiments"))
    parser.add_argument("--output-root", default=str(WORKSPACE / "research" / "evidence" / "new_wato_live_experiments" / "EXP-WATO-V4-ANALYSIS"))
    args = parser.parse_args()

    evidence_root = Path(args.evidence_root).resolve()
    output_root = Path(args.output_root).resolve()
    graph_dir = output_root / "_validation" / "graphs"
    graph_dir.mkdir(parents=True, exist_ok=True)

    main_runs, _, _ = load_v4_runs(evidence_root, MAIN_EXP)
    ablation_runs, _, _ = load_v4_runs(evidence_root, ABLATION_EXP)
    ramp_runs, _, _ = load_v4_runs(evidence_root, RAMP_EXP)

    def detection_rows(experiment):
        path = output_root / "_analysis" / (experiment.replace("EXP-WATO-", "").replace("-V4", "").lower() + "_detection_summary.csv")
        import csv
        with open(path, encoding="utf-8") as handle:
            return [dict(row) for row in csv.DictReader(handle)]

    main_detection = detection_rows(MAIN_EXP)
    ablation_detection = detection_rows(ABLATION_EXP)
    ramp_detection = detection_rows(RAMP_EXP)

    import csv
    comparison_path = output_root / "_analysis" / "ablation_paired_comparisons.csv"
    with open(comparison_path, encoding="utf-8") as handle:
        comparison_rows = [dict(row) for row in csv.DictReader(handle)]

    fault_path = output_root / "_analysis" / "fault_injection_summary.csv"
    fault_rows = []
    if fault_path.exists():
        with open(fault_path, encoding="utf-8") as handle:
            fault_rows = [dict(row) for row in csv.DictReader(handle)]

    fig_cpu(graph_dir, main_runs)
    fig_ram(graph_dir, main_runs)
    fig_network_storage(graph_dir, main_runs)
    fig_samples(graph_dir, main_runs)
    fig_detection(graph_dir, main_detection, "fig05_detection_quality", "V4 detection quality by baseline and workload")
    fig_delay(graph_dir, main_detection, "fig06_detection_delay", "V4 detection delay by baseline and workload")
    fig_ablation_effects(graph_dir, comparison_rows)
    if fault_rows:
        fig_fault(graph_dir, fault_rows)

    written = sorted(p.name for p in graph_dir.glob("*.png"))
    index = {
        "figures": written,
        "note": "Every figure is re-derived from the V4 raw evidence; PNG at 300 dpi plus vector PDF.",
        "evidence_roots": [MAIN_EXP, ABLATION_EXP, RAMP_EXP, FAULT_EXP],
    }
    (output_root / "_validation" / "graph_index.json").write_text(json.dumps(index, indent=2), encoding="utf-8")
    print(json.dumps(index, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
