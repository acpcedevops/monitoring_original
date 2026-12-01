import argparse
import csv
import hashlib
import statistics
from collections import defaultdict
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_rows(path):
    with Path(path).open("r", newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def plot_metric(rows, metric_name, label, output_path):
    grouped = defaultdict(list)
    for row in rows:
        if row.get("metric_name") != metric_name:
            continue
        try:
            timestamp = int(row["timestamp_unix_ms"])
            value = float(row["sample_value"])
        except (KeyError, TypeError, ValueError):
            continue
        series_id = row.get("series_id", "")
        grouped[series_id].append((timestamp, value))
    figure, axis = plt.subplots(figsize=(10, 5.4))
    for series_id, points in sorted(grouped.items()):
        points.sort()
        axis.plot([point[0] / 1000.0 for point in points], [point[1] for point in points], marker="o", linewidth=1.4, markersize=3, label=series_id[:12])
    axis.set_title(label + " " + metric_name)
    axis.set_xlabel("UTC time from raw export timestamps")
    axis.set_ylabel(metric_name)
    axis.grid(alpha=0.25)
    axis.legend(fontsize=8, loc="best")
    figure.autofmt_xdate()
    figure.tight_layout()
    figure.savefig(output_path, dpi=160)
    plt.close(figure)
    return sum(len(points) for points in grouped.values())


def plot_interval_histogram(rows, metric_name, label, output_path):
    timestamps = []
    for row in rows:
        if row.get("metric_name") != metric_name:
            continue
        try:
            timestamps.append(int(row["timestamp_unix_ms"]))
        except (KeyError, TypeError, ValueError):
            continue
    timestamps.sort()
    deltas = [(right - left) / 1000.0 for left, right in zip(timestamps, timestamps[1:]) if right > left]
    figure, axis = plt.subplots(figsize=(10, 5.4))
    axis.hist(deltas, bins=max(1, min(30, len(deltas))), color="#1f77b4", edgecolor="#1f1f1f")
    median = round(statistics.median(deltas), 4) if deltas else 0.0
    axis.set_title(label + " " + metric_name + " interval histogram; median " + str(median) + "s")
    axis.set_xlabel("Delta between consecutive raw export timestamps (s)")
    axis.set_ylabel("Count")
    axis.grid(alpha=0.25)
    figure.tight_layout()
    figure.savefig(output_path, dpi=160)
    plt.close(figure)
    return len(deltas)


def main():
    parser = argparse.ArgumentParser(description="Generate PNG figures from raw sample CSV files")
    parser.add_argument("--input", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--label", required=True)
    parser.add_argument("--interval-metric", default="up")
    args = parser.parse_args()
    input_path = Path(args.input).resolve()
    output_dir = Path(args.output_dir).resolve()
    png_dir = output_dir / "png"
    png_dir.mkdir(parents=True, exist_ok=True)
    rows = read_rows(input_path)
    counts = {
        "cpu_utilization.png": plot_metric(rows, "cpu_utilization", args.label, png_dir / "cpu_utilization.png"),
        "up.png": plot_metric(rows, "up", args.label, png_dir / "up.png"),
        "interval_histogram.png": plot_interval_histogram(rows, args.interval_metric, args.label, png_dir / "interval_histogram.png"),
    }
    index = "\n".join([
        "# Figure provenance",
        "",
        "- Label: " + args.label,
        "- Input: `" + str(input_path) + "`",
        "- Input SHA-256: `" + sha256_file(input_path) + "`",
        "- Rows read: " + str(len(rows)),
        "- Interval metric: `" + args.interval_metric + "`",
        "- CPU points plotted: " + str(counts["cpu_utilization.png"]),
        "- Up points plotted: " + str(counts["up.png"]),
        "- Interval deltas plotted: " + str(counts["interval_histogram.png"]),
        "- Status: exploratory local-only evidence; not a headline result",
        "",
    ])
    (output_dir / "index.md").write_text(index, encoding="utf-8")
    print(str(output_dir))


if __name__ == "__main__":
    main()
