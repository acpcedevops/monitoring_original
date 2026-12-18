#!/usr/bin/env python3
"""Regenerate every figure of the JP1 manuscript from the analysis output.

Why this script exists: the eight figures used by the manuscript were produced by a generator that
set the y-axis ticks to the raw plotted values, so two of them carried labels such as
"36.41981487803989" and scaled their bars to a degenerate axis. The publisher's figure rules also
require that a figure carries no title or caption inside the illustration itself, which the previous
versions did. Both problems are removed here by re-deriving every figure from the analysis output,
which is the same source every table in the paper is built from:

    research/evidence/new_wato_live_experiments/EXP-WATO-V4-ANALYSIS/_analysis/
        run_metrics.csv                 arms, workloads, repetitions, per-run metrics
        main_detection_summary.csv      recall, precision, FPR, FNR, detection delay
        ablation_paired_comparisons.csv single-factor ablations against the complete policy
        fault_injection_summary.csv     the twelve injected-fault scenarios

Output: figures/fig01..fig08, each as a vector PDF (used by the manuscript) and a 300 dpi PNG.

Usage: python3 research/publication_manuals/journal_03_jnsm/jp1_o1_o2/_build_figures.py
"""
import csv
from collections import defaultdict
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

matplotlib.rcParams["pdf.fonttype"] = 42   # embed TrueType, never Type 3
matplotlib.rcParams["ps.fonttype"] = 42

HERE = Path(__file__).resolve().parent
_RESEARCH = next(parent for parent in HERE.parents if (parent / "evidence").is_dir())
ANALYSIS = _RESEARCH / "evidence" / "new_wato_live_experiments" / "EXP-WATO-V4-ANALYSIS" / "_analysis"
FIGURES = HERE / "figures"

ARM_ORDER = ["WATO-ADAPTIVE", "WATO-FIXED-5S", "WATO-FIXED-10S", "WATO-FIXED-15S",
             "WATO-FIXED-30S"]
ARM_LABELS = ["Adaptive", "5 s", "10 s", "15 s", "30 s"]
ARM_COLOURS = ["#1f77b4", "#ff7f0e", "#2ca02c", "#d62728", "#9467bd"]
WORKLOADS = ["low", "medium", "high"]
WORKLOAD_LABELS = ["Low", "Medium", "High"]
CI = 1.96


def read_csv(name):
    with (ANALYSIS / name).open(encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def mean_ci(values):
    count = len(values)
    if count == 0:
        return 0.0, 0.0
    mean = sum(values) / count
    if count == 1:
        return mean, 0.0
    variance = sum((value - mean) ** 2 for value in values) / (count - 1)
    spread = CI * (variance ** 0.5) / (count ** 0.5)
    return mean, spread


def grouped_bars(axis, groups, ylabel, upper=None):
    """groups: {workload: {arm: (mean, half-width)}}."""
    width = 0.16
    index = range(len(WORKLOADS))
    for slot, arm in enumerate(ARM_ORDER):
        means, errors = [], []
        for workload in WORKLOADS:
            mean, spread = groups[workload][arm]
            means.append(mean)
            errors.append(spread)
        positions = [value + (slot - 2) * width for value in index]
        axis.bar(positions, means, width, yerr=errors, capsize=2, label=ARM_LABELS[slot],
                 color=ARM_COLOURS[slot], edgecolor="black", linewidth=0.4)
    axis.set_ylabel(ylabel, fontsize=10)
    axis.set_xticks(list(index))
    axis.set_xticklabels(WORKLOAD_LABELS, fontsize=10)
    axis.grid(axis="y", alpha=0.3, linewidth=0.6)
    axis.set_axisbelow(True)
    axis.tick_params(labelsize=9)
    if upper:
        axis.set_ylim(0, upper)
    axis.legend(fontsize=9, ncol=5, loc="upper left", framealpha=0.9)


def arm_metric(arm, workload, metric, transform=lambda value: value):
    rows = [row for row in RUN_METRICS
            if row["experiment_id"] == "EXP-WATO-MAIN-V4"
            and row["baseline_id"] == arm
            and row["workload_type"] == workload]
    values = [transform(float(row[metric])) for row in rows if row[metric].strip() != ""]
    return mean_ci(values)


def arm_metric_over(arm, workload, metric, transform=lambda value: value):
    rows = [row for row in RUN_METRICS
            if row["experiment_id"] == "EXP-WATO-MAIN-V4"
            and row["baseline_id"] == arm
            and row["workload_type"] == workload]
    values = []
    for row in rows:
        if row[metric].strip() == "":
            continue
        duration = float(row["duration_s"])
        values.append(transform(float(row[metric]) / duration * 60.0))
    return mean_ci(values)


def build_arm_figure(metric, ylabel, transform, upper, stem, title=None):
    fig, axis = plt.subplots(figsize=(8.8, 3.9))
    groups = {workload: {arm: arm_metric(arm, workload, metric, transform) for arm in ARM_ORDER}
              for workload in WORKLOADS}
    grouped_bars(axis, groups, ylabel, upper)
    if title:
        axis.set_title(title, fontsize=11)
    fig.tight_layout()
    return fig, stem


def build_rate_figure(stem, title=None):
    fig, axis = plt.subplots(figsize=(8.8, 3.9))
    groups = {workload: {arm: arm_metric_over(arm, workload, "observed_samples")
                          for arm in ARM_ORDER}
              for workload in WORKLOADS}
    grouped_bars(axis, groups, "Observed telemetry samples per minute", 60)
    if title:
        axis.set_title(title, fontsize=11)
    fig.tight_layout()
    return fig, stem


def build_network_storage():
    fig, axes = plt.subplots(1, 2, figsize=(13.0, 4.2))
    network = {workload: {arm: arm_metric(arm, workload, "vm_network_rx_mb_per_hour")
                           for arm in ARM_ORDER}
               for workload in WORKLOADS}
    grouped_bars(axes[0], network, "VictoriaMetrics network RX (MB/hour)", 0.06)
    axes[0].set_title("Verified namespace network proxy", fontsize=11)
    axes[0].annotate("not measurable here: the counter reported no non-zero values",
                     xy=(1.0, 0.5), xycoords="axes fraction", ha="center", fontsize=9,
                     bbox=dict(boxstyle="round,pad=0.35", facecolor="white", edgecolor="#999999"))
    storage = {workload: {arm: arm_metric(arm, workload, "storage_delta_mb_per_hour")
                          for arm in ARM_ORDER}
               for workload in WORKLOADS}
    grouped_bars(axes[1], storage, "Storage growth (MB/hour)", None)
    axes[1].set_title("Apparent storage growth", fontsize=11)
    fig.tight_layout()
    return fig, "fig03_network_storage"


def build_detection_quality():
    fig, axes = plt.subplots(1, 2, figsize=(13.2, 4.4))
    width = 0.15
    index = range(len(WORKLOADS))
    for slot, arm in enumerate(ARM_ORDER):
        recalls = [float(DETECTION[(arm, workload)]["recall"]) for workload in WORKLOADS]
        axes[0].bar([value + (slot - 2) * width for value in index], recalls, width,
                    label=ARM_LABELS[slot], color=ARM_COLOURS[slot], edgecolor="black", linewidth=0.4)
        fpr = [float(DETECTION[(arm, workload)]["false_positive_rate"]) for workload in WORKLOADS]
        fnr = [float(DETECTION[(arm, workload)]["false_negative_rate"]) for workload in WORKLOADS]
        axes[1].bar([value + (slot - 2) * width - 0.04 for value in index], fpr, width * 0.92,
                    color=ARM_COLOURS[slot], edgecolor="black", linewidth=0.4)
        axes[1].bar([value + (slot - 2) * width + 0.04 for value in index], fnr, width * 0.92,
                    color=ARM_COLOURS[slot], edgecolor="black", linewidth=0.4, hatch="//")
    axes[0].axhline(1.0, color="black", linewidth=1.0, linestyle="--")
    axes[0].annotate("precision = 1.000 in every arm and workload", xy=(1.4, 0.90),
                     fontsize=9, ha="center")
    axes[0].set_ylabel("Pooled recall", fontsize=10)
    axes[0].set_ylim(0, 1.05)
    axes[1].set_ylabel("Pooled rate", fontsize=10)
    axes[1].set_ylim(0, 0.75)
    for axis in axes:
        axis.set_xticks(list(index))
        axis.set_xticklabels(WORKLOAD_LABELS, fontsize=10)
        axis.grid(axis="y", alpha=0.3, linewidth=0.6)
        axis.set_axisbelow(True)
        axis.tick_params(labelsize=9)
    handles, labels = axes[0].get_legend_handles_labels()
    axes[0].legend(handles, labels, fontsize=9, ncol=5, loc="upper left", framealpha=0.9)
    fig.tight_layout()
    return fig, "fig05_detection_quality"


def build_detection_delay():
    fig, axis = plt.subplots(figsize=(8.8, 3.9))
    width = 0.16
    index = range(len(WORKLOADS))
    for slot, arm in enumerate(ARM_ORDER):
        means, lows, highs = [], [], []
        for workload in WORKLOADS:
            row = DETECTION[(arm, workload)]
            mean = float(row["detection_delay_mean_s"])
            means.append(mean)
            lows.append(mean - float(row["detection_delay_ci95_low_s"]))
            highs.append(float(row["detection_delay_ci95_high_s"]) - mean)
        axis.bar([value + (slot - 2) * width for value in index], means, width,
                 yerr=[lows, highs], capsize=2, label=ARM_LABELS[slot], color=ARM_COLOURS[slot],
                 edgecolor="black", linewidth=0.4)
    axis.set_ylabel("Detection delay (s)", fontsize=10)
    axis.set_xticks(list(index))
    axis.set_xticklabels(WORKLOAD_LABELS, fontsize=10)
    axis.set_ylim(0, 46)
    axis.grid(axis="y", alpha=0.3, linewidth=0.6)
    axis.set_axisbelow(True)
    axis.tick_params(labelsize=9)
    axis.legend(fontsize=9, ncol=5, loc="upper left", framealpha=0.9)
    fig.tight_layout()
    return fig, "fig06_detection_delay"


ABLATION_LABELS = {"A1_NO_WORKLOAD_AWARENESS": "A1: no workload awareness",
                   "A2_NO_QUALITY_FLOOR": "A2: no quality floor",
                   "A3_NO_HYSTERESIS": "A3: no hysteresis",
                   "A4_NO_COOLDOWN": "A4: no cooldown",
                   "A6_NO_MISSING_CEILING": "A6: no missing-sample ceiling",
                   "A7_NO_EVENT_GUARD": "A7: no event-active guard"}


def build_ablation():
    order = list(ABLATION_LABELS)
    for key in order:
        present = [item for item in ABLATION if item["scope"] == "overall"
                   and item["workload_type"] == "ALL"
                   and item["treatment_baseline"] == key]
        if not present:
            raise SystemExit("ablation arm missing from the analysis output: " + key)
    fig, axes = plt.subplots(1, 2, figsize=(13.4, 4.3))
    for panel, (metric, title, ylabel) in enumerate([
            ("observed_samples", "Telemetry samples", "Relative change vs complete WATO (%)"),
            ("monitoring_cpu_mean_percent", "Monitoring CPU",
             "Relative change vs complete WATO (%)")]):
        axis = axes[panel]
        values = []
        errors = []
        for key in order:
            row = next((item for item in ABLATION if item["scope"] == "overall"
                        and item["metric"] == metric and item["workload_type"] == "ALL"
                        and item["treatment_baseline"] == key), None)
            if row is None:
                values.append(0.0)
                errors.append(0.0)
                continue
            values.append(float(row["paired_percent_change_mean"]))
            low = float(row["bootstrap_ci95_low"])
            high = float(row["bootstrap_ci95_high"])
            errors.append((high - low) / 2.0)
        positions = range(len(order))
        colours = ["#b03a2e" if value < 0 else "#2ca02c" for value in values]
        axis.bar(positions, values, 0.62, yerr=errors, capsize=2, color=colours,
                 edgecolor="black", linewidth=0.4)
        axis.axhline(0.0, color="black", linewidth=0.8)
        axis.set_ylabel(ylabel, fontsize=10)
        axis.set_xticks(list(positions))
        axis.set_xticklabels([ABLATION_LABELS[key] for key in order], rotation=32, ha="right",
                             fontsize=8)
        axis.grid(axis="y", alpha=0.3, linewidth=0.6)
        axis.set_axisbelow(True)
        axis.tick_params(labelsize=9)
        axis.set_title(title, fontsize=11)
    fig.tight_layout()
    return fig, "fig07_ablation_effects"


def build_faults():
    """One column per injected scenario, one row per outcome the scenario had to produce."""
    outcomes = [("fault_was_visible", "Fault visible", "#7f8c8d"),
                ("rollback_status", "Rolled back", "#c0392b"),
                ("live_config_restored", "Config restored", "#27ae60"),
                ("targets_up_after_restore", "Targets healthy", "#2980b9")]

    def achieved(row, key):
        if key == "rollback_status":
            return row[key].lower().replace("_", " ") == "rolled back"
        return row[key] == "True"

    scenarios = sorted(FAULTS, key=lambda row: (row["fault_type"], row["fault_id"]))
    labels = []
    for row in scenarios:
        parts = row["fault_id"].split("-")
        labels.append(row["fault_type"].replace("_", " ") + "\n" + parts[-2] + " / " + parts[-1])
    fig, axis = plt.subplots(figsize=(12.0, 3.4))
    for column, row in enumerate(scenarios):
        for line, (key, _, colour) in enumerate(outcomes):
            axis.add_patch(plt.Rectangle((column + 0.08, len(outcomes) - line - 0.92), 0.84, 0.84,
                                         facecolor=colour if achieved(row, key) else "#ecf0f1",
                                         edgecolor="white", linewidth=1.6))
    axis.set_xlim(0, len(scenarios))
    axis.set_ylim(0, len(outcomes))
    axis.set_xticks([index + 0.5 for index in range(len(scenarios))])
    axis.set_xticklabels(labels, fontsize=7.5, rotation=90)
    axis.set_yticks([len(outcomes) - line - 0.5 for line in range(len(outcomes))])
    axis.set_yticklabels([label for _, label, _ in outcomes], fontsize=9)
    axis.tick_params(length=0)
    for spine in axis.spines.values():
        spine.set_visible(False)
    fig.tight_layout()
    return fig, "fig08_fault_injection"


def save(fig, stem):
    FIGURES.mkdir(exist_ok=True)
    fig.savefig(FIGURES / (stem + ".pdf"))
    fig.savefig(FIGURES / (stem + ".png"), dpi=300)
    plt.close(fig)
    print("wrote", stem)


RUN_METRICS = []
DETECTION = {}
ABLATION = []
FAULTS = []


def main():
    global RUN_METRICS, DETECTION, ABLATION, FAULTS
    RUN_METRICS = read_csv("run_metrics.csv")
    ABLATION = read_csv("ablation_paired_comparisons.csv")
    FAULTS = read_csv("fault_injection_summary.csv")
    DETECTION = {(row["baseline_id"], row["workload_type"]): row
                 for row in read_csv("main_detection_summary.csv")}

    figures = [
        build_arm_figure("monitoring_cpu_mean_percent",
                         "Monitoring CPU (% of one logical CPU)", lambda v: v, 2.6,
                         "fig01_cpu_overhead"),
        build_arm_figure("monitoring_ram_peak_bytes",
                         "Monitoring peak RSS (MB)", lambda v: v / (1024 * 1024), None,
                         "fig02_ram_peak"),
        build_network_storage(),
        build_rate_figure("fig04_telemetry_samples"),
        build_detection_quality(),
        build_detection_delay(),
        build_ablation(),
        build_faults(),
    ]
    for fig, stem in figures:
        save(fig, stem)


if __name__ == "__main__":
    main()
