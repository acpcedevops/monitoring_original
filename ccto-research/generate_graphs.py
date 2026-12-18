import argparse
import csv
import hashlib
import html
import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path

FIGURE_NAMES = ("cpu_utilization.svg", "up.svg", "interval_histogram.svg")
COLORS = ("#1f77b4", "#d62728", "#2ca02c", "#ff7f0e", "#9467bd", "#8c564b", "#17becf", "#bcbd22")
SVG_WIDTH = 960
SVG_HEIGHT = 540
PLOT_LEFT = 100
PLOT_RIGHT = 930
PLOT_BOTTOM = 450


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Generate inline SVG figures from raw sample CSV files")
    parser.add_argument("--input", required=True, help="raw_samples.csv input path")
    parser.add_argument("--output-dir", required=True, help="figure output directory")
    parser.add_argument("--label", required=True, help="label rendered in figure titles and index")
    parser.add_argument("--force", action="store_true", help="allow writing into a non-empty output directory")
    parser.add_argument("--interval-metric", default="up", help="metric name used for interval histogram timestamps")
    return parser.parse_args(argv)


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_rows(path):
    with Path(path).open("r", newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def svg_escape(value):
    return html.escape("" if value is None else str(value), quote=True)


def parse_timestamp_ms(row):
    raw_ms = row.get("timestamp_unix_ms")
    if raw_ms is not None:
        text = str(raw_ms).strip()
        if text:
            try:
                value = float(text)
            except (TypeError, ValueError):
                value = None
            if value is not None and math.isfinite(value):
                return int(value)
    raw_utc = row.get("timestamp_utc")
    if raw_utc is None:
        return None
    text = str(raw_utc).strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return int(parsed.astimezone(timezone.utc).timestamp() * 1000)


def format_utc_ms(timestamp_ms, timespec="milliseconds"):
    moment = datetime.fromtimestamp(timestamp_ms / 1000.0, tz=timezone.utc)
    return moment.isoformat(timespec=timespec).replace("+00:00", "Z")


def parse_sample_value(row):
    raw = row.get("sample_value")
    if raw is None:
        return None
    text = str(raw).strip()
    if not text:
        return None
    try:
        value = float(text)
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) else None


def series_key(row):
    value = str(row.get("series_id") or "").strip()
    if value:
        return value
    value = str(row.get("labels_json") or "").strip()
    return value if value else "default"


def series_label(row):
    key = series_key(row)
    target = str(row.get("target") or "").strip()
    labels = str(row.get("labels_json") or "").strip()
    if len(labels) > 120:
        labels = labels[:117] + "..."
    if target and labels:
        return key + " | " + target + " | " + labels
    if target:
        return key + " | " + target
    if labels:
        return key + " | " + labels
    return key


def group_points(rows):
    grouped = {}
    for row in rows:
        timestamp_ms = parse_timestamp_ms(row)
        value = parse_sample_value(row)
        if timestamp_ms is None or value is None:
            continue
        key = series_key(row)
        entry = grouped.setdefault(key, {"label": series_label(row), "points": []})
        entry["points"].append((timestamp_ms, value))
    for entry in grouped.values():
        entry["points"].sort(key=lambda point: point[0])
    return grouped


def axis_ticks(low, high, count=5):
    if high <= low:
        return [low]
    return [low + (high - low) * index / float(count - 1) for index in range(count)]


def number_text(value):
    if isinstance(value, float):
        if value.is_integer() and abs(value) < 1e12:
            return str(int(value))
        return format(value, ".6g")
    return str(value)


def coordinate(value):
    return format(value, ".2f")


def svg_text(x, y, text, extra=""):
    attributes = " " + extra if extra else ""
    return '<text x="' + coordinate(x) + '" y="' + coordinate(y) + '"' + attributes + ">" + svg_escape(text) + "</text>"


def render_line_svg(rows, metric_name, label, subtitle):
    grouped = group_points(rows)
    usable_points = sum(len(entry["points"]) for entry in grouped.values())
    plotted_keys = sorted(key for key, entry in grouped.items() if len(entry["points"]) >= 2)
    if not plotted_keys:
        reason = "fewer than two points with valid raw export timestamps and numeric sample values for " + metric_name + " (" + str(usable_points) + " usable point(s))"
        return None, reason
    all_points = [point for key in plotted_keys for point in grouped[key]["points"]]
    x_low = min(point[0] for point in all_points)
    x_high = max(point[0] for point in all_points)
    if x_low == x_high:
        x_low -= 1000
        x_high += 1000
    y_low = min(point[1] for point in all_points)
    y_high = max(point[1] for point in all_points)
    if y_low == y_high:
        padding = abs(y_low) * 0.1 if y_low else 1.0
        y_low -= padding
        y_high += padding
    legend_lines = 78 + 16 * len(plotted_keys)
    plot_top = max(120, legend_lines + 16)
    plot_width = PLOT_RIGHT - PLOT_LEFT
    plot_height = PLOT_BOTTOM - plot_top
    title = label + " - " + metric_name

    def scale_x(value):
        return PLOT_LEFT + (value - x_low) / float(x_high - x_low) * plot_width

    def scale_y(value):
        return PLOT_BOTTOM - (value - y_low) / float(y_high - y_low) * plot_height

    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="' + str(SVG_WIDTH) + '" height="' + str(SVG_HEIGHT) + '" viewBox="0 0 ' + str(SVG_WIDTH) + " " + str(SVG_HEIGHT) + '" role="img" aria-labelledby="chart-title chart-desc">',
        '<title id="chart-title">' + svg_escape(title) + "</title>",
        '<desc id="chart-desc">' + svg_escape(subtitle) + "</desc>",
        svg_text(SVG_WIDTH / 2.0, 34, title, 'text-anchor="middle" font-size="20" font-weight="bold" fill="#111"'),
        svg_text(SVG_WIDTH / 2.0, 58, subtitle, 'text-anchor="middle" font-size="12" fill="#555"'),
        svg_text(PLOT_LEFT, 76, "Legend:", 'font-size="12" font-weight="bold" fill="#333"'),
    ]
    for index, key in enumerate(plotted_keys):
        color = COLORS[index % len(COLORS)]
        legend_y = 76 + 16 * (index + 1)
        parts.append('<line x1="' + coordinate(PLOT_LEFT) + '" y1="' + coordinate(legend_y - 4) + '" x2="' + coordinate(PLOT_LEFT + 24) + '" y2="' + coordinate(legend_y - 4) + '" stroke="' + color + '" stroke-width="3"/>')
        parts.append(svg_text(PLOT_LEFT + 32, legend_y, grouped[key]["label"], 'font-size="11" fill="#333"'))
    for tick in axis_ticks(y_low, y_high):
        tick_y = scale_y(tick)
        parts.append('<line x1="' + coordinate(PLOT_LEFT) + '" y1="' + coordinate(tick_y) + '" x2="' + coordinate(PLOT_RIGHT) + '" y2="' + coordinate(tick_y) + '" stroke="#e0e0e0" stroke-width="1"/>')
        parts.append(svg_text(PLOT_LEFT - 10, tick_y + 4, number_text(tick), 'text-anchor="end" font-size="11" fill="#333"'))
    x_timespec = "milliseconds" if x_high - x_low < 60000 else "seconds"
    for tick in axis_ticks(x_low, x_high):
        tick_x = scale_x(tick)
        parts.append('<line x1="' + coordinate(tick_x) + '" y1="' + coordinate(plot_top) + '" x2="' + coordinate(tick_x) + '" y2="' + coordinate(PLOT_BOTTOM) + '" stroke="#eeeeee" stroke-width="1"/>')
        parts.append(svg_text(tick_x, PLOT_BOTTOM + 20, format_utc_ms(int(tick), x_timespec), 'text-anchor="middle" font-size="10" fill="#333"'))
    parts.append('<line x1="' + coordinate(PLOT_LEFT) + '" y1="' + coordinate(PLOT_BOTTOM) + '" x2="' + coordinate(PLOT_RIGHT) + '" y2="' + coordinate(PLOT_BOTTOM) + '" stroke="#222" stroke-width="1.5"/>')
    parts.append('<line x1="' + coordinate(PLOT_LEFT) + '" y1="' + coordinate(plot_top) + '" x2="' + coordinate(PLOT_LEFT) + '" y2="' + coordinate(PLOT_BOTTOM) + '" stroke="#222" stroke-width="1.5"/>')
    for index, key in enumerate(plotted_keys):
        color = COLORS[index % len(COLORS)]
        points = grouped[key]["points"]
        point_string = " ".join(coordinate(scale_x(timestamp_ms)) + "," + coordinate(scale_y(value)) for timestamp_ms, value in points)
        parts.append('<polyline fill="none" stroke="' + color + '" stroke-width="2" points="' + point_string + '"/>')
        for timestamp_ms, value in points:
            parts.append('<circle cx="' + coordinate(scale_x(timestamp_ms)) + '" cy="' + coordinate(scale_y(value)) + '" r="2.5" fill="' + color + '"/>')
    parts.append(svg_text((PLOT_LEFT + PLOT_RIGHT) / 2.0, SVG_HEIGHT - 42, "UTC time from raw export timestamps (timestamp_unix_ms); not query_range", 'text-anchor="middle" font-size="12" fill="#333"'))
    parts.append('<text transform="translate(26,' + coordinate((plot_top + PLOT_BOTTOM) / 2.0) + ') rotate(-90)" text-anchor="middle" font-size="12" fill="#333">' + svg_escape("sample_value") + "</text>")
    parts.append("</svg>")
    return "\n".join(parts) + "\n", None


def interval_deltas(rows):
    grouped = {}
    valid_points = 0
    for row in rows:
        timestamp_ms = parse_timestamp_ms(row)
        if timestamp_ms is None:
            continue
        grouped.setdefault(series_key(row), []).append(timestamp_ms)
        valid_points += 1
    deltas = []
    for timestamps in grouped.values():
        timestamps.sort()
        deltas.extend((later - earlier) / 1000.0 for earlier, later in zip(timestamps, timestamps[1:]))
    if valid_points < 2:
        reason = "fewer than two up points with valid raw export timestamps (" + str(valid_points) + " usable point(s))"
        return [], reason
    if not deltas:
        reason = "fewer than two up points in any single series with valid raw export timestamps; no intervals computed"
        return [], reason
    return sorted(deltas), None


def render_histogram_svg(deltas, label, subtitle, metric_name="up"):
    if len(deltas) < 1:
        return None, "no up timestamp intervals were available"
    count = len(deltas)
    low = min(deltas)
    high = max(deltas)
    bin_count = min(20, max(1, int(math.ceil(math.sqrt(count)))))
    if high == low:
        edges = [low - 0.5, low + 0.5]
        bin_counts = [count]
    else:
        width = (high - low) / float(bin_count)
        edges = [low + width * index for index in range(bin_count + 1)]
        bin_counts = [0] * bin_count
        for value in deltas:
            index = min(bin_count - 1, max(0, int((value - low) / width)))
            bin_counts[index] += 1
    max_count = max(bin_counts)
    plot_top = 120
    plot_width = PLOT_RIGHT - PLOT_LEFT
    plot_height = PLOT_BOTTOM - plot_top
    domain_low = edges[0]
    domain_high = edges[-1]
    if domain_low == domain_high:
        domain_low -= 1.0
        domain_high += 1.0

    def scale_x(value):
        return PLOT_LEFT + (value - domain_low) / float(domain_high - domain_low) * plot_width

    def scale_y(value):
        return PLOT_BOTTOM - value / float(max_count) * plot_height if max_count else PLOT_BOTTOM

    title = label + " - " + metric_name + " export interval histogram"
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="' + str(SVG_WIDTH) + '" height="' + str(SVG_HEIGHT) + '" viewBox="0 0 ' + str(SVG_WIDTH) + " " + str(SVG_HEIGHT) + '" role="img" aria-labelledby="chart-title chart-desc">',
        '<title id="chart-title">' + svg_escape(title) + "</title>",
        '<desc id="chart-desc">' + svg_escape(subtitle) + "</desc>",
        svg_text(SVG_WIDTH / 2.0, 34, title, 'text-anchor="middle" font-size="20" font-weight="bold" fill="#111"'),
        svg_text(SVG_WIDTH / 2.0, 58, subtitle, 'text-anchor="middle" font-size="12" fill="#555"'),
        svg_text(PLOT_LEFT, 78, "Legend: interval counts from raw export timestamps, not query_range", 'font-size="12" fill="#333"'),
    ]
    y_ticks = sorted(set(int(round(max_count * index / 4.0)) for index in range(5)))
    for tick in y_ticks:
        tick_y = scale_y(tick)
        parts.append('<line x1="' + coordinate(PLOT_LEFT) + '" y1="' + coordinate(tick_y) + '" x2="' + coordinate(PLOT_RIGHT) + '" y2="' + coordinate(tick_y) + '" stroke="#e0e0e0" stroke-width="1"/>')
        parts.append(svg_text(PLOT_LEFT - 10, tick_y + 4, str(tick), 'text-anchor="end" font-size="11" fill="#333"'))
    x_ticks = axis_ticks(domain_low, domain_high, min(6, len(edges)))
    for tick in x_ticks:
        tick_x = scale_x(tick)
        parts.append('<line x1="' + coordinate(tick_x) + '" y1="' + coordinate(plot_top) + '" x2="' + coordinate(tick_x) + '" y2="' + coordinate(PLOT_BOTTOM) + '" stroke="#eeeeee" stroke-width="1"/>')
        parts.append(svg_text(tick_x, PLOT_BOTTOM + 20, number_text(tick) + " s", 'text-anchor="middle" font-size="11" fill="#333"'))
    slot_width = plot_width / float(len(bin_counts))
    bar_width = max(1.0, slot_width * 0.78)
    for index, count_in_bin in enumerate(bin_counts):
        center_x = scale_x((edges[index] + edges[index + 1]) / 2.0)
        bar_y = scale_y(count_in_bin)
        parts.append('<rect x="' + coordinate(center_x - bar_width / 2.0) + '" y="' + coordinate(bar_y) + '" width="' + coordinate(bar_width) + '" height="' + coordinate(PLOT_BOTTOM - bar_y) + '" fill="#1f77b4" stroke="#145a86" stroke-width="1"/>')
        parts.append(svg_text(center_x, bar_y - 6, str(count_in_bin), 'text-anchor="middle" font-size="10" fill="#222"'))
    parts.append('<line x1="' + coordinate(PLOT_LEFT) + '" y1="' + coordinate(PLOT_BOTTOM) + '" x2="' + coordinate(PLOT_RIGHT) + '" y2="' + coordinate(PLOT_BOTTOM) + '" stroke="#222" stroke-width="1.5"/>')
    parts.append('<line x1="' + coordinate(PLOT_LEFT) + '" y1="' + coordinate(plot_top) + '" x2="' + coordinate(PLOT_LEFT) + '" y2="' + coordinate(PLOT_BOTTOM) + '" stroke="#222" stroke-width="1.5"/>')
    parts.append(svg_text((PLOT_LEFT + PLOT_RIGHT) / 2.0, SVG_HEIGHT - 42, "Delta between consecutive " + metric_name + " raw export timestamps (s); not query_range", 'text-anchor="middle" font-size="12" fill="#333"'))
    parts.append('<text transform="translate(26,' + coordinate((plot_top + PLOT_BOTTOM) / 2.0) + ') rotate(-90)" text-anchor="middle" font-size="12" fill="#333">' + svg_escape("Count") + "</text>")
    parts.append("</svg>")
    return "\n".join(parts) + "\n", None


def utc_bounds(rows):
    timestamps = [parse_timestamp_ms(row) for row in rows]
    timestamps = [value for value in timestamps if value is not None]
    if not timestamps:
        return None, None
    return min(timestamps), max(timestamps)


def build_index(input_arg, digest, rows, label, generated, skipped, start_ms, end_ms, interval_metric="up"):
    metric_names = sorted({str(row.get("metric_name") or "") for row in rows if str(row.get("metric_name") or "")})
    lines = [
        "# Generated figures",
        "",
        "Input path: " + input_arg,
        "Input sha256: " + digest,
        "Row count: " + str(len(rows)),
        "Metric names found: " + (", ".join(metric_names) if metric_names else "(none)"),
        "UTC start: " + (format_utc_ms(start_ms) if start_ms is not None else "(not available)"),
        "UTC end: " + (format_utc_ms(end_ms) if end_ms is not None else "(not available)"),
        "Label: " + label,
        "",
        "Interval deltas use raw export timestamps from `timestamp_unix_ms` for metric `" + interval_metric + "`, not `query_range` step values.",
        "",
        "## Generated SVGs",
        "",
    ]
    if generated:
        for name in FIGURE_NAMES:
            if name in generated:
                lines.append("- [" + name + "](" + name + ") - " + generated[name])
    else:
        lines.append("- (none)")
    lines.extend(["", "## Skipped figures", ""])
    if skipped:
        for name in FIGURE_NAMES:
            if name in skipped:
                lines.append("- `" + name + "` - " + skipped[name])
    else:
        lines.append("- (none)")
    return "\n".join(lines) + "\n"


def generate(input_arg, output_dir, label, force, interval_metric="up"):
    input_path = Path(input_arg)
    if not input_path.is_file():
        raise FileNotFoundError("input file not found: " + input_arg)
    digest = sha256_file(input_path)
    rows = read_rows(input_path)
    start_ms, end_ms = utc_bounds(rows)
    generated = {}
    generated_notes = {}
    skipped = {}
    line_subtitle = "Raw export timestamps (timestamp_unix_ms), numeric sample_value; not query_range"
    histogram_subtitle = "Deltas from sorted consecutive " + interval_metric + " raw export timestamps per series_id; not query_range"

    for metric_name, filename in (("cpu_utilization", "cpu_utilization.svg"), ("up", "up.svg")):
        metric_rows = [row for row in rows if row.get("metric_name") == metric_name]
        svg, reason = render_line_svg(metric_rows, metric_name, label, line_subtitle)
        if svg is None:
            skipped[filename] = reason
        else:
            generated[filename] = svg
            generated_notes[filename] = "Line plot of " + metric_name + " sample_value by raw export timestamp"

    deltas, reason = interval_deltas([row for row in rows if row.get("metric_name") == interval_metric])
    if not deltas:
        skipped["interval_histogram.svg"] = reason
    else:
        svg, reason = render_histogram_svg(deltas, label, histogram_subtitle, interval_metric)
        if svg is None:
            skipped["interval_histogram.svg"] = reason
        else:
            generated["interval_histogram.svg"] = svg
            generated_notes["interval_histogram.svg"] = "Histogram of " + str(len(deltas)) + " " + interval_metric + " interval(s) from raw export timestamps, not query_range"

    index_text = build_index(input_arg, digest, rows, label, generated_notes, skipped, start_ms, end_ms, interval_metric)
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)
    if force:
        for name in FIGURE_NAMES + ("index.md",):
            target = output_path / name
            if target.exists() or target.is_symlink():
                if target.is_dir() and not target.is_symlink():
                    raise IsADirectoryError("expected a file at " + str(target))
                target.unlink()
    for name in FIGURE_NAMES:
        if name in generated:
            (output_path / name).write_text(generated[name], encoding="utf-8")
    (output_path / "index.md").write_text(index_text, encoding="utf-8")
    return {
        "input": input_arg,
        "output_dir": str(output_path),
        "sha256": digest,
        "row_count": len(rows),
        "generated": [name for name in FIGURE_NAMES if name in generated],
        "skipped": {name: skipped[name] for name in FIGURE_NAMES if name in skipped},
        "status": "GENERATED" if generated else "NO FIGURES",
    }


def main(argv=None):
    args = parse_args(argv)
    try:
        output_path = Path(args.output_dir)
        if output_path.exists():
            if output_path.is_file():
                raise NotADirectoryError("output path is a file: " + str(output_path))
            if any(output_path.iterdir()) and not args.force:
                print("Refusing to overwrite non-empty output directory without --force: " + str(output_path), file=sys.stderr)
                return 2
        summary = generate(args.input, args.output_dir, args.label, args.force, args.interval_metric)
    except (OSError, csv.Error, ValueError) as exc:
        print("error: " + str(exc), file=sys.stderr)
        return 2
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
