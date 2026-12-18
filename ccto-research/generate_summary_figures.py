import argparse
import csv
import hashlib
import statistics
from collections import defaultdict
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def box(axis, x, y, width, height, text, color):
    patch = FancyBboxPatch(
        (x, y), width, height,
        boxstyle="round,pad=0.02,rounding_size=0.02",
        linewidth=1.5,
        edgecolor=color,
        facecolor="white",
    )
    axis.add_patch(patch)
    axis.text(x + width / 2.0, y + height / 2.0, text, ha="center", va="center", fontsize=9, color="#111111")


def arrow(axis, x1, y1, x2, y2, color, linestyle="-"):
    patch = FancyArrowPatch((x1, y1), (x2, y2), arrowstyle="-|>", mutation_scale=14, linewidth=1.5, linestyle=linestyle, color=color)
    axis.add_patch(patch)


def framework_figure(output_path):
    figure, axis = plt.subplots(figsize=(12, 6.5))
    axis.set_xlim(0, 12)
    axis.set_ylim(0, 6.5)
    axis.axis("off")
    axis.set_title("Existing monitoring framework with CCTO control mechanism added", fontsize=15, fontweight="bold")
    axis.text(0.25, 6.05, "EXISTING DATA PLANE", fontsize=11, fontweight="bold", color="#1F4E79")
    axis.text(0.25, 2.65, "CCTO CONTROL PLANE (ADDED)", fontsize=11, fontweight="bold", color="#C55A11")

    box(axis, 0.35, 4.65, 1.55, 0.85, "Node Exporter\nlocal:9100", "#1F4E79")
    box(axis, 2.25, 4.65, 2.15, 0.85, "OTel Collector\nprometheus receiver", "#1F4E79")
    box(axis, 4.75, 4.65, 1.35, 0.85, "batch\nprocessor", "#1F4E79")
    box(axis, 6.45, 4.65, 2.0, 0.85, "prometheus\nremotewrite", "#1F4E79")
    box(axis, 8.8, 4.65, 1.35, 0.85, "VictoriaMetrics", "#1F4E79")
    box(axis, 10.5, 4.65, 1.1, 0.85, "Grafana", "#1F4E79")
    arrow(axis, 1.9, 5.08, 2.25, 5.08, "#1F4E79")
    arrow(axis, 4.4, 5.08, 4.75, 5.08, "#1F4E79")
    arrow(axis, 6.1, 5.08, 6.45, 5.08, "#1F4E79")
    arrow(axis, 8.45, 5.08, 8.8, 5.08, "#1F4E79")
    arrow(axis, 10.15, 5.08, 10.5, 5.08, "#1F4E79")
    axis.text(6.0, 4.2, "Remote target REMOTE_TARGET_HOST:9100 stayed at 15s during local-only changes", ha="center", fontsize=9, color="#555555")

    box(axis, 0.35, 0.55, 2.05, 1.15, "VM raw export\n+ result files", "#C55A11")
    box(axis, 2.85, 0.55, 2.65, 1.15, "CCTO controller\nbudget, proxy,\nhysteresis, dwell, rollback", "#C55A11")
    box(axis, 6.0, 0.55, 2.0, 1.15, "staged YAML\ncandidate", "#C55A11")
    box(axis, 8.5, 0.55, 2.7, 1.15, "approval-gated apply\nverify + rollback\ndecision audit", "#C55A11")
    arrow(axis, 2.4, 1.12, 2.85, 1.12, "#C55A11")
    arrow(axis, 5.5, 1.12, 6.0, 1.12, "#C55A11")
    arrow(axis, 8.0, 1.12, 8.5, 1.12, "#C55A11")
    arrow(axis, 11.2, 1.12, 3.25, 4.65, "#C55A11", "--")
    axis.text(6.0, 0.15, "CCTO is a control-plane addition; it does not replace the data plane. Applied intervals are exploratory; quality proxy NOT VALIDATED.", ha="center", fontsize=8.5, color="#555555")
    figure.tight_layout()
    figure.savefig(output_path, dpi=180)
    plt.close(figure)


def read_rows(path):
    with Path(path).open("r", newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def group_values(rows, key):
    grouped = defaultdict(list)
    for row in rows:
        raw = row.get(key, "")
        try:
            value = float(raw)
        except (TypeError, ValueError):
            continue
        grouped[row.get("baseline_id", "")].append(value)
    return grouped


def result_figure(input_path, output_path):
    rows = [
        row for row in read_rows(input_path)
        if row.get("verification_status") == "VERIFIED"
        and row.get("workload_type") == "cpu_spike"
        and row.get("experiment_id") in {"EXP-20261128T090000Z-LOCAL01", "EXP-20261128T100000Z-CCTOLOCAL01"}
    ]
    order = ["L1", "L2", "L3", "L4", "L5", "CCTO-DEFAULT", "CCTO-ABL-NO-HYS", "CCTO-ABL-NO-DWELL", "CCTO-ABL-NO-ROLLBACK"]
    intervals = group_values(rows, "effective_collection_interval_s")
    p50 = group_values(rows, "query_latency_p50_ms")
    p95 = group_values(rows, "query_latency_p95_ms")
    labels = [name for name in order if intervals.get(name)]
    means = {
        "interval": [statistics.fmean(intervals[name]) for name in labels],
        "p50": [statistics.fmean(p50[name]) if p50.get(name) else 0.0 for name in labels],
        "p95": [statistics.fmean(p95[name]) if p95.get(name) else 0.0 for name in labels],
    }
    figure, axes = plt.subplots(2, 1, figsize=(12, 9), sharex=True)
    positions = list(range(len(labels)))
    axes[0].bar(positions, means["interval"], color=["#1F4E79"] * 5 + ["#C55A11"] * (len(labels) - 5))
    axes[0].set_ylabel("Mean effective interval (s)")
    axes[0].set_title("Measured fixed intervals vs applied CCTO decisions (cpu_spike)")
    axes[0].grid(axis="y", alpha=0.25)
    for position, value in zip(positions, means["interval"]):
        axes[0].text(position, value, str(round(value, 1)), ha="center", va="bottom", fontsize=9)
    width = 0.38
    axes[1].bar([position - width / 2 for position in positions], means["p50"], width=width, label="p50 ms", color="#1F4E79")
    axes[1].bar([position + width / 2 for position in positions], means["p95"], width=width, label="p95 ms", color="#C55A11")
    axes[1].set_ylabel("Mean query latency (ms)")
    axes[1].set_xticks(positions, labels, rotation=25, ha="right")
    axes[1].grid(axis="y", alpha=0.25)
    axes[1].legend()
    axes[1].text(0.01, 0.92, "EXPLORATORY: CCTO quality proxy NOT VALIDATED; no benefit claim.", transform=axes[1].transAxes, fontsize=9, color="#8B0000")
    figure.suptitle("Fixed-interval screening and applied CCTO ablations from master_results.csv", fontsize=14, fontweight="bold")
    figure.tight_layout(rect=(0, 0, 1, 0.96))
    figure.savefig(output_path, dpi=180)
    plt.close(figure)
    return len(rows)


def write_index(output_dir, inputs, label, note):
    lines = ["# Figure provenance", "", "- Label: " + label]
    for path in inputs:
        lines.append("- Input: `" + str(Path(path).resolve()) + "`")
        lines.append("- Input SHA-256: `" + sha256_file(path) + "`")
    lines.extend([note, ""])
    (output_dir / "index.md").write_text("\n".join(lines), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description="Generate framework and CCTO result figures")
    parser.add_argument("--master", required=True)
    parser.add_argument("--output-root", required=True)
    args = parser.parse_args()
    output_root = Path(args.output_root).resolve()
    framework_dir = output_root / "ccto_framework"
    result_dir = output_root / "ccto_results_comparison"
    framework_dir.mkdir(parents=True, exist_ok=True)
    result_dir.mkdir(parents=True, exist_ok=True)
    framework_figure(framework_dir / "ccto_framework.png")
    write_index(framework_dir, [], "CCTO_CONTROL_MECHANISM", "- Status: design diagram from documented framework; not a measured result")
    row_count = result_figure(Path(args.master).resolve(), result_dir / "fixed_vs_ccto.png")
    write_index(result_dir, [args.master], "FIXED_VS_CCTO_EXPLORATORY", "- Rows used: " + str(row_count) + "; status: exploratory, quality proxy NOT VALIDATED")
    print(str(framework_dir / "ccto_framework.png"))
    print(str(result_dir / "fixed_vs_ccto.png"))


if __name__ == "__main__":
    main()
