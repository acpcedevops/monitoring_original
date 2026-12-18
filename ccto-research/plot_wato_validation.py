#!/usr/bin/env python3
from __future__ import annotations

import csv
import json
import math
from datetime import datetime, timezone
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt


ROOT = Path(__file__).resolve().parents[2]
EXPERIMENT_ROOT = ROOT / "research" / "evidence" / "new_wato_live_experiments" / "EXP-WATO-MATRIX-V1"
VALIDATION_DIR = EXPERIMENT_ROOT / "_validation"
GRAPH_DIR = VALIDATION_DIR / "graphs"

BASELINES = ["WATO-ADAPTIVE", "WATO-FIXED-5S", "WATO-FIXED-10S", "WATO-FIXED-15S", "WATO-FIXED-30S"]
WORKLOADS = ["cpu_spike", "idle", "scheduled"]
WORKLOAD_LABELS = {"cpu_spike": "CPU spike", "idle": "Idle", "scheduled": "Scheduled"}
BASELINE_LABELS = {
    "WATO-ADAPTIVE": "WATO adaptive",
    "WATO-FIXED-5S": "Fixed 5 s",
    "WATO-FIXED-10S": "Fixed 10 s",
    "WATO-FIXED-15S": "Fixed 15 s",
    "WATO-FIXED-30S": "Fixed 30 s",
}
COLORS = {
    "WATO-ADAPTIVE": "#1f77b4",
    "WATO-FIXED-5S": "#d62728",
    "WATO-FIXED-10S": "#ff7f0e",
    "WATO-FIXED-15S": "#2ca02c",
    "WATO-FIXED-30S": "#9467bd",
}
MARKERS = {"cpu_spike": "o", "scheduled": "s", "idle": "^"}


def load_data() -> dict:
    return json.loads((VALIDATION_DIR / "validation_data.json").read_text(encoding="utf-8"))


def write_csv(name: str, headers: list[str], rows: list[list]) -> Path:
    path = GRAPH_DIR / f"{name}.csv"
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(headers)
        writer.writerows(rows)
    return path


def save_figure(fig: plt.Figure, name: str) -> dict:
    png = GRAPH_DIR / f"{name}.png"
    pdf = GRAPH_DIR / f"{name}.pdf"
    fig.savefig(png, dpi=220, bbox_inches="tight")
    fig.savefig(pdf, bbox_inches="tight")
    plt.close(fig)
    return {"name": name, "png": str(png.relative_to(EXPERIMENT_ROOT)), "pdf": str(pdf.relative_to(EXPERIMENT_ROOT))}


def lookup_groups(data: dict) -> dict:
    return {
        (row["baseline_id"], row["workload_type"], row["metric"]): row
        for row in data["groups"]
    }


def lookup_paired(data: dict) -> dict:
    return {
        (row["fixed_baseline"], row["metric"]): row
        for row in data["paired"]
    }


def values_for(runs: list[dict], metric: str, baseline: str, workload: str) -> list[float]:
    return [
        run[metric]
        for run in runs
        if run["baseline_id"] == baseline and run["workload_type"] == workload and run.get(metric) is not None
    ]


def grouped_bars(ax: plt.Axes, groups: dict, metric: str, title: str, ylabel: str, scale: float = 1.0) -> None:
    width = 0.16
    for index, baseline in enumerate(BASELINES):
        offset = (index - (len(BASELINES) - 1) / 2.0) * width
        for workload_index, workload in enumerate(WORKLOADS):
            group = groups.get((baseline, workload, metric))
            if not group or group["mean"] is None:
                continue
            x = workload_index + offset
            y = group["mean"] / scale
            low = group["ci95_low"]
            high = group["ci95_high"]
            yerr = None
            if low is not None and high is not None:
                yerr = [[max(0.0, y - low / scale)], [max(0.0, high / scale - y)]]
            ax.bar(
                x,
                y,
                width=width,
                color=COLORS[baseline],
                label=BASELINE_LABELS[baseline] if workload_index == 0 else None,
                yerr=yerr,
                capsize=2,
                error_kw={"linewidth": 0.7},
            )
    ax.set_xticks(range(len(WORKLOADS)), [WORKLOAD_LABELS[workload] for workload in WORKLOADS])
    ax.set_ylabel(ylabel)
    ax.set_title(title, loc="left")
    ax.legend(frameon=False, fontsize=8, ncol=2)


def plot_cpu(groups: dict, runs: list[dict]) -> dict:
    fig, ax = plt.subplots(figsize=(9.2, 4.8))
    grouped_bars(
        ax,
        groups,
        "monitoring_cpu_mean_percent_robust",
        "Corrected monitoring CPU mean by baseline and workload",
        "Mean CPU (% of host)",
    )
    ax.text(
        0.01,
        -0.19,
        "Derived by excluding the first sampler row with elapsed_s < 0.5 s and spurious values above the host CPU ceiling; stored summary means remain contaminated.",
        transform=ax.transAxes,
        fontsize=7.5,
        va="top",
    )
    rows = []
    for baseline in BASELINES:
        for workload in WORKLOADS:
            group = groups.get((baseline, workload, "monitoring_cpu_mean_percent_robust"))
            if group:
                rows.append([baseline, workload, group["n"], group["mean"], group["ci95_low"], group["ci95_high"]])
    write_csv("01_cpu_overhead_corrected", ["baseline", "workload", "n", "mean_percent", "ci95_low", "ci95_high"], rows)
    return save_figure(fig, "01_cpu_overhead_corrected")


def plot_ram(groups: dict) -> dict:
    fig, ax = plt.subplots(figsize=(9.2, 4.8))
    grouped_bars(
        ax,
        groups,
        "monitoring_rss_peak_bytes",
        "Peak monitoring-stack RSS by baseline and workload",
        "Peak RSS (MiB)",
        scale=1024.0 * 1024.0,
    )
    ax.text(
        0.01,
        -0.18,
        "Peak RSS covers the local monitoring stack and is descriptive, not a causal per-scrape WATO cost.",
        transform=ax.transAxes,
        fontsize=7.5,
        va="top",
    )
    rows = []
    for baseline in BASELINES:
        for workload in WORKLOADS:
            group = groups.get((baseline, workload, "monitoring_rss_peak_bytes"))
            if group:
                rows.append([baseline, workload, group["n"], group["mean"] / (1024.0 * 1024.0), group["ci95_low"] / (1024.0 * 1024.0) if group["ci95_low"] is not None else "", group["ci95_high"] / (1024.0 * 1024.0) if group["ci95_high"] is not None else ""])
    write_csv("02_ram_peak_mib", ["baseline", "workload", "n", "mean_mib", "ci95_low_mib", "ci95_high_mib"], rows)
    return save_figure(fig, "02_ram_peak_mib")


def plot_network(groups: dict) -> dict:
    fig, axes = plt.subplots(1, 2, figsize=(12.0, 4.6), sharex=True)
    grouped_bars(
        axes[0],
        groups,
        "monitoring_net_rx_bytes",
        "Host receive bytes by baseline and workload",
        "RX (MiB, host-wide)",
        scale=1024.0 * 1024.0,
    )
    grouped_bars(
        axes[1],
        groups,
        "monitoring_net_tx_bytes",
        "Host transmit bytes by baseline and workload",
        "TX (MiB, host-wide)",
        scale=1024.0 * 1024.0,
    )
    handles, labels = axes[0].get_legend_handles_labels()
    for ax in axes:
        legend = ax.get_legend()
        if legend:
            legend.remove()
    fig.legend(handles, labels, loc="lower center", ncol=5, frameon=False, fontsize=8)
    fig.suptitle("Network counters are host-wide /proc/net/dev deltas, not monitoring-process traffic", x=0.01, ha="left", fontsize=9)
    fig.subplots_adjust(bottom=0.24, top=0.82, wspace=0.25)
    rows = []
    for baseline in BASELINES:
        for workload in WORKLOADS:
            rx = groups.get((baseline, workload, "monitoring_net_rx_bytes"))
            tx = groups.get((baseline, workload, "monitoring_net_tx_bytes"))
            rows.append([
                baseline,
                workload,
                rx["mean"] / (1024.0 * 1024.0) if rx and rx["mean"] is not None else "",
                tx["mean"] / (1024.0 * 1024.0) if tx and tx["mean"] is not None else "",
            ])
    write_csv("03_network_hostwide", ["baseline", "workload", "rx_mean_mib", "tx_mean_mib"], rows)
    return save_figure(fig, "03_network_hostwide")


def plot_measurement_coverage(data: dict) -> dict:
    runs = data["runs"]
    total_runs = len(runs)
    total_ablations = len(data["ablation_availability"])
    checks = [
        ("CPU robust (derived)", sum(1 for run in runs if run.get("monitoring_cpu_mean_percent_robust") is not None), total_runs, "measured"),
        ("CPU raw summary valid", total_runs - sum(1 for run in runs if run.get("cpu_invalid_samples")), total_runs, "missing"),
        ("Peak RSS", sum(1 for run in runs if run.get("monitoring_rss_peak_bytes") is not None), total_runs, "measured"),
        ("Host network", sum(1 for run in runs if run.get("monitoring_net_rx_bytes") is not None), total_runs, "not attributable"),
        ("Storage growth", data["audit_summary"]["storage_available_runs"], total_runs, "missing"),
        ("Query latency", data["audit_summary"]["query_latency_available_runs"], total_runs, "missing"),
        ("WATO ablations", sum(1 for row in data["ablation_availability"] if row["status"] != "MISSING"), total_ablations, "missing"),
    ]
    labels = [row[0] for row in checks]
    fractions = [row[1] / row[2] for row in checks]
    kinds = [row[3] for row in checks]
    palette = {"measured": "#2ca02c", "not attributable": "#ff7f0e", "missing": "#d62728"}
    fig, ax = plt.subplots(figsize=(9.0, 4.2))
    bars = ax.barh(labels, fractions, color=[palette[kind] for kind in kinds])
    for bar, row in zip(bars, checks):
        ax.text(bar.get_width() + 0.015, bar.get_y() + bar.get_height() / 2.0, f"{row[1]}/{row[2]}", va="center", fontsize=9)
    ax.set_xlim(0, 1.12)
    ax.set_xlabel("Fraction of expected evidence units available")
    ax.set_title("Efficiency and control evidence coverage", loc="left")
    ax.invert_yaxis()
    handles = [plt.Rectangle((0, 0), 1, 1, color=palette[kind]) for kind in ["measured", "not attributable", "missing"]]
    ax.legend(handles, ["measured", "measured but not attributable", "missing"], frameon=False, fontsize=8, loc="lower right")
    rows = [[row[0], row[1], row[2], round(row[1] / row[2], 4), row[3]] for row in checks]
    write_csv("04_measurement_coverage", ["metric", "usable_units", "expected_units", "fraction", "status"], rows)
    return save_figure(fig, "04_measurement_coverage")


def plot_samples(groups: dict) -> dict:
    fig, ax = plt.subplots(figsize=(9.2, 4.8))
    grouped_bars(
        ax,
        groups,
        "observed_samples",
        "Observed samples by baseline and workload",
        "Samples per run",
    )
    rows = []
    for baseline in BASELINES:
        for workload in WORKLOADS:
            group = groups.get((baseline, workload, "observed_samples"))
            if group:
                rows.append([baseline, workload, group["n"], group["mean"], group["ci95_low"], group["ci95_high"]])
    write_csv("05_observed_samples", ["baseline", "workload", "n", "mean_samples", "ci95_low", "ci95_high"], rows)
    return save_figure(fig, "05_observed_samples")


def plot_recall_fpr(groups: dict) -> dict:
    fig, axes = plt.subplots(1, 2, figsize=(12.0, 4.8), sharey=True)
    for ax, metric, title in [
        (axes[0], "event_recall_raw", "Workload-event recall"),
        (axes[1], "false_positive_rate_raw", "False-positive rate"),
    ]:
        width = 0.16
        for index, baseline in enumerate(BASELINES):
            offset = (index - (len(BASELINES) - 1) / 2.0) * width
            for workload_index, workload in enumerate(WORKLOADS):
                group = groups.get((baseline, workload, metric))
                x = workload_index + offset
                if group and group["mean"] is not None:
                    ax.bar(x, group["mean"], width=width, color=COLORS[baseline], label=BASELINE_LABELS[baseline] if workload_index == 0 else None)
                else:
                    ax.text(x, 0.02, "n/a", ha="center", va="bottom", fontsize=6, rotation=90, color="#555555")
        ax.set_xticks(range(len(WORKLOADS)), [WORKLOAD_LABELS[workload] for workload in WORKLOADS])
        ax.set_ylim(0, 1.08)
        ax.set_title(title, loc="left")
    axes[0].set_ylabel("Rate")
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="lower center", ncol=5, frameon=False, fontsize=8)
    fig.suptitle("n/a means the metric is not identifiable from the available run windows", x=0.01, ha="left", fontsize=9)
    fig.subplots_adjust(bottom=0.25, top=0.83, wspace=0.08)
    rows = []
    for baseline in BASELINES:
        for workload in WORKLOADS:
            recall = groups.get((baseline, workload, "event_recall_raw"))
            fpr = groups.get((baseline, workload, "false_positive_rate_raw"))
            rows.append([
                baseline,
                workload,
                recall["mean"] if recall and recall["mean"] is not None else "",
                fpr["mean"] if fpr and fpr["mean"] is not None else "",
            ])
    write_csv("06_recall_and_fpr", ["baseline", "workload", "recall_mean", "false_positive_rate_mean"], rows)
    return save_figure(fig, "06_recall_and_fpr")


def plot_delay(groups: dict) -> dict:
    fig, ax = plt.subplots(figsize=(9.2, 4.8))
    grouped_bars(
        ax,
        groups,
        "event_detection_delay_raw",
        "Event detection delay by baseline and workload",
        "Detection delay (s)",
    )
    ax.text(
        0.01,
        -0.18,
        "Delay is only identified for workloads with positive events; idle has no positive event and is omitted.",
        transform=ax.transAxes,
        fontsize=7.5,
        va="top",
    )
    rows = []
    for baseline in BASELINES:
        for workload in WORKLOADS:
            group = groups.get((baseline, workload, "event_detection_delay_raw"))
            if group:
                rows.append([baseline, workload, group["n"], group["mean"], group["ci95_low"], group["ci95_high"]])
    write_csv("07_detection_delay", ["baseline", "workload", "n", "mean_delay_s", "ci95_low", "ci95_high"], rows)
    return save_figure(fig, "07_detection_delay")


def parse_timestamp(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def plot_adaptive_timeline(data: dict) -> dict:
    fig, axes = plt.subplots(1, 3, figsize=(14.0, 4.6), sharey=True)
    timeline_rows = []
    for ax, workload in zip(axes, WORKLOADS):
        for repeat_index in range(1, 6):
            run_id = f"RUN-WATO-ADAPTIVE-{workload.upper()}-R{repeat_index:02d}"
            run_dir = EXPERIMENT_ROOT / run_id
            summary_path = run_dir / "run_summary.json"
            decision_path = run_dir / "decision_log.jsonl"
            if not summary_path.exists() or not decision_path.exists():
                continue
            summary = json.loads(summary_path.read_text(encoding="utf-8"))
            start = parse_timestamp(summary["start_utc"])
            times = [0.0]
            intervals = [float(summary["configured_interval_s"])]
            for line in decision_path.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                decision = json.loads(line)
                elapsed = (parse_timestamp(decision["timestamp"]) - start).total_seconds()
                times.append(elapsed)
                intervals.append(float(decision["chosen_interval_s"]))
                timeline_rows.append([
                    run_id,
                    workload,
                    repeat_index,
                    decision["timestamp"],
                    round(elapsed, 3),
                    decision["chosen_interval_s"],
                    decision.get("current_interval_effective_s"),
                    decision.get("reason_codes", []),
                ])
            ax.step(times, intervals, where="post", marker="o", markersize=3, linewidth=1.2, alpha=0.85, label=f"Repeat {repeat_index}")
            for current, following in zip(times[:-1], times[1:]):
                if following - current > 60:
                    ax.axvline(current, color="#bbbbbb", linewidth=0.5, zorder=0)
        ax.set_title(WORKLOAD_LABELS[workload], loc="left")
        ax.set_xlabel("Seconds since run start")
        ax.set_yticks([5, 10, 15, 30])
        ax.set_ylim(0, 33)
        ax.grid(alpha=0.25)
    axes[0].set_ylabel("Chosen interval (s)")
    axes[0].legend(frameon=False, fontsize=7, ncol=2)
    fig.suptitle("WATO adaptive interval decisions; initial configured interval is 30 s", x=0.01, ha="left", fontsize=9)
    fig.subplots_adjust(bottom=0.18, top=0.82, wspace=0.08)
    write_csv(
        "08_adaptive_interval_timeline",
        ["run_id", "workload", "repeat_index", "decision_timestamp", "elapsed_s", "chosen_interval_s", "current_interval_effective_s", "reason_codes"],
        timeline_rows,
    )
    return save_figure(fig, "08_adaptive_interval_timeline")


def plot_efficiency_quality(data: dict, groups: dict) -> dict:
    fig, ax = plt.subplots(figsize=(8.6, 5.4))
    rows = []
    for baseline in BASELINES:
        for workload in ["cpu_spike", "scheduled"]:
            for run in data["runs"]:
                if run["baseline_id"] != baseline or run["workload_type"] != workload:
                    continue
                samples = run.get("observed_samples")
                delay = run.get("event_detection_delay_raw")
                if samples is None or delay is None:
                    continue
                ax.scatter(
                    samples,
                    delay,
                    s=34,
                    color=COLORS[baseline],
                    marker=MARKERS[workload],
                    alpha=0.82,
                    edgecolor="white",
                    linewidth=0.4,
                )
                rows.append([baseline, workload, run["run_id"], samples, delay, run.get("event_recall_raw")])
    for baseline in BASELINES:
        ax.scatter([], [], color=COLORS[baseline], label=BASELINE_LABELS[baseline], s=30)
    for workload in ["cpu_spike", "scheduled"]:
        ax.scatter([], [], color="#444444", marker=MARKERS[workload], label=WORKLOAD_LABELS[workload], s=30)
    ax.set_xlabel("Observed samples per run")
    ax.set_ylabel("Event detection delay (s)")
    ax.set_title("Efficiency-quality trade-off for positive-event runs", loc="left")
    ax.legend(frameon=False, fontsize=8, ncol=2)
    ax.grid(alpha=0.25)
    ax.text(
        0.01,
        -0.16,
        "All displayed runs have workload-event recall = 1.0. Idle runs are excluded because they have no positive event.",
        transform=ax.transAxes,
        fontsize=7.5,
        va="top",
    )
    write_csv("09_efficiency_quality", ["baseline", "workload", "run_id", "observed_samples", "detection_delay_s", "recall"], rows)
    return save_figure(fig, "09_efficiency_quality")


def plot_ablation_availability(data: dict) -> dict:
    rows = data["ablation_availability"]
    labels = [row["ablation"] for row in rows]
    counts = [0 if row["status"] == "MISSING" else 1 for row in rows]
    fig, ax = plt.subplots(figsize=(9.0, 4.0))
    ax.axvspan(0, 1, color="#fdecea", zorder=0)
    bars = ax.barh(labels, counts, color="#d62728")
    for bar, row in zip(bars, rows):
        ax.text(0.02, bar.get_y() + bar.get_height() / 2.0, row["status"], va="center", fontsize=9, color="#7f1d1d")
    ax.set_xlim(0, 1.0)
    ax.set_xlabel("Available WATO ablation cells (0 = none)")
    ax.set_title("WATO ablation evidence is absent", loc="left")
    ax.invert_yaxis()
    ax.text(
        0.01,
        -0.18,
        "No WATO run disables workload awareness, quality constraints, hysteresis, or cooldown; historical CCTO ablations are a different controller and are excluded.",
        transform=ax.transAxes,
        fontsize=7.5,
        va="top",
    )
    write_csv("10_ablation_availability", ["ablation", "status", "available_cells", "reason"], [[row["ablation"], row["status"], 0 if row["status"] == "MISSING" else 1, row["reason"]] for row in rows])
    return save_figure(fig, "10_ablation_availability")


def plot_identifiability(groups: dict) -> dict:
    metrics = [
        ("event_recall_raw", "Recall"),
        ("false_positive_rate_raw", "FPR"),
        ("event_detection_delay_raw", "Delay"),
    ]
    fig, ax = plt.subplots(figsize=(7.6, 4.4))
    width = 0.24
    for index, workload in enumerate(WORKLOADS):
        offset = (index - 1) * width
        for metric_index, (metric, label) in enumerate(metrics):
            group = groups.get(("WATO-ADAPTIVE", workload, metric))
            y = metric_index + offset
            if group and group["mean"] is not None:
                ax.barh(y, 1.0, height=width, color="#2ca02c", alpha=0.85)
                ax.text(0.02, y, "identified", va="center", fontsize=7, color="white")
            else:
                ax.barh(y, 1.0, height=width, color="#d62728", alpha=0.75)
                ax.text(0.02, y, "not identifiable", va="center", fontsize=7, color="white")
    ax.set_yticks(range(len(metrics)), [label for _, label in metrics])
    ax.set_xticks([])
    ax.set_xlim(0, 1.0)
    ax.set_title("WATO detection-metric identifiability by workload", loc="left")
    handles = [plt.Rectangle((0, 0), 1, 1, color="#2ca02c"), plt.Rectangle((0, 0), 1, 1, color="#d62728")]
    ax.legend(handles, ["identified", "not identifiable"], frameon=False, fontsize=8, loc="lower right")
    rows = []
    for workload in WORKLOADS:
        for metric, label in metrics:
            group = groups.get(("WATO-ADAPTIVE", workload, metric))
            rows.append([workload, label, "identified" if group and group["mean"] is not None else "not identifiable"])
    write_csv("11_detection_identifiability", ["workload", "metric", "status"], rows)
    return save_figure(fig, "11_detection_identifiability")


def write_index(manifest: list[dict], data: dict) -> None:
    lines = [
        "# WATO Publication Graph Index",
        "",
        f"Experiment: `{data['experiment_id']}`",
        "",
        f"Generated: `{datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')}`",
        "",
        "All graphs are generated from `validation_data.json` and existing decision logs. No new experiments were run and no raw data were modified.",
        "",
        "| # | Graph | PNG | PDF | Source | Main caveat |",
        "|---|---|---|---|---|---|",
    ]
    caveats = {
        "01_cpu_overhead_corrected": "Corrected means; stored summary means are contaminated by the first sampler row.",
        "02_ram_peak_mib": "Monitoring-stack RSS, descriptive only.",
        "03_network_hostwide": "Host-wide /proc/net/dev deltas, not WATO traffic.",
        "04_measurement_coverage": "Shows missing storage, query-latency, and ablation evidence.",
        "05_observed_samples": "Directly measured and attributable to sampling policy.",
        "06_recall_and_fpr": "Recall uses a synthetic workload marker; CPU-spike FPR is not identifiable; idle recall is not applicable.",
        "07_detection_delay": "Positive-event workloads only; delay trade-off must be reported.",
        "08_adaptive_interval_timeline": "Decision logs only; no counterfactual control.",
        "09_efficiency_quality": "Positive-event runs only; workload-marker recall is 1.0, not independent detection accuracy.",
        "10_ablation_availability": "No WATO ablation cells exist.",
        "11_detection_identifiability": "Shows which detection metrics are identifiable per workload.",
    }
    for index, item in enumerate(manifest, start=1):
        source = "`validation_data.json` / `decision_log.jsonl`" if item["name"] == "08_adaptive_interval_timeline" else "`validation_data.json`"
        lines.append(f"| {index} | `{item['name']}` | `{item['png']}` | `{item['pdf']}` | {source} | {caveats[item['name']]} |")
    lines.extend([
        "",
        "## Headline evidence",
        "",
        "- The CPU-spike and scheduled workload-marker recalls reproduce at 1.0.",
        "- The recall metric is a synthetic workload marker, not an independent anomaly detector.",
        "- Sample counts fall substantially relative to fixed 5 s in all three workloads.",
        "- Detection delay is longer for WATO than fixed 5 s, especially for scheduled workload.",
        "- CPU overhead must use the corrected derived mean; stored summary means are not publication-grade.",
        "- Storage growth, query latency, process-specific network traffic, and WATO ablations remain unavailable.",
        "",
        "## Suggested use",
        "",
        "- Use graphs 5, 6 (scheduled and idle panels), and 7 for the defensible sample-reduction and detection trade-off story.",
        "- Use graphs 1, 2, and 3 only as descriptive measurements with explicit attribution limits.",
        "- Use graph 4 and graph 10 in the limitations/evidence-gap discussion, not as positive results.",
        "- Use graph 8 to illustrate controller behavior, not to claim causal benefit without ablations.",
        "",
    ])
    (VALIDATION_DIR / "WATO_PUBLICATION_GRAPH_INDEX.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    GRAPH_DIR.mkdir(parents=True, exist_ok=True)
    data = load_data()
    groups = lookup_groups(data)
    manifest = [
        plot_cpu(groups, data["runs"]),
        plot_ram(groups),
        plot_network(groups),
        plot_measurement_coverage(data),
        plot_samples(groups),
        plot_recall_fpr(groups),
        plot_delay(groups),
        plot_adaptive_timeline(data),
        plot_efficiency_quality(data, groups),
        plot_ablation_availability(data),
        plot_identifiability(groups),
    ]
    write_index(manifest, data)
    (GRAPH_DIR / "graph_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"graphs": len(manifest), "output_dir": str(GRAPH_DIR)}, indent=2))


if __name__ == "__main__":
    main()
