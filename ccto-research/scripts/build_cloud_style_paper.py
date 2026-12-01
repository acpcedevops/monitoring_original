import csv
import hashlib
import json
import math
import statistics
import subprocess
from datetime import datetime
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Rectangle

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


ROOT = Path("/home/sarin/Music/monitoring-setup")
REPORTS = ROOT / "ccto-research/reports"
RESULTS = ROOT / "ccto-research/results"
FIGURES = REPORTS / "figures/cloud_style"
G2_JSON = RESULTS / "processed/g2_validation_live.json"
G2_RUN = RESULTS / "raw/EXP-BZERO-G2-LIVE-VALIDATION/RUN-BZERO-G2-LIVE-HOLDOUT-R04"
G3_RAW = RESULTS / "raw/EXP-BZERO-G3-180"
MD_OUT = REPORTS / "BZero_CloudStyle_Manuscript.md"
DOCX_OUT = REPORTS / "BZero_CloudStyle_Manuscript.docx"
PDF_OUT = REPORTS / "BZero_CloudStyle_Manuscript.pdf"
MANIFEST_OUT = RESULTS / "processed/bzero_cloud_style_paper_manifest.json"

plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "font.size": 9,
    "axes.titlesize": 10,
    "axes.labelsize": 9,
    "xtick.labelsize": 8,
    "ytick.labelsize": 8,
    "legend.fontsize": 8,
    "figure.dpi": 200,
    "savefig.dpi": 240,
    "savefig.bbox": "tight",
})


def mean_ci(values):
    values = [float(v) for v in values if v not in ("", None)]
    mean = statistics.mean(values)
    if len(values) < 2:
        return mean, 0.0, mean, mean
    half = 1.96 * statistics.stdev(values) / math.sqrt(len(values))
    return mean, half, mean - half, mean + half


def fmt_ci(stats, digits=2):
    mean, _, lo, hi = stats
    return f"{mean:.{digits}f} [{lo:.{digits}f}, {hi:.{digits}f}]"


def load_g3():
    runs = []
    for path in sorted(G3_RAW.glob("*/run_summary.json")):
        run = json.loads(path.read_text())
        notes = json.loads(run["notes"]) if isinstance(run["notes"], str) else run["notes"]
        run["notes_obj"] = notes
        detection = notes.get("event_detection", {})
        run["quality_validated"] = bool(notes.get("quality_proxy_validated", False))
        run["fpr"] = float(detection.get("false_positive_rate", 0.0))
        runs.append(run)
    return runs


def summarize_g3(runs):
    baselines = ["L1", "L2", "L3", "L4", "L5"]
    summary = {}
    for baseline in baselines:
        subset = [r for r in runs if r["baseline_id"] == baseline]
        verified = [r for r in subset if r["inclusion_status"] == "INCLUDED" and r["storage_verification_status"] == "VERIFIED"]
        quality = [r for r in verified if r["quality_validated"]]
        summary[baseline] = {
            "n": len(verified),
            "quality_n": len(quality),
            "interval": int(subset[0]["configured_interval_s"]),
            "observed": mean_ci([r["observed_samples"] for r in verified]),
            "expected": mean_ci([r["expected_samples"] for r in verified]),
            "missing": mean_ci([r["missing_samples"] for r in verified]),
            "p50": mean_ci([r["query_latency_p50_ms"] for r in verified]),
            "p95": mean_ci([r["query_latency_p95_ms"] for r in verified]),
            "p99": mean_ci([r["query_latency_p99_ms"] for r in verified]),
            "storage": mean_ci([r["storage_bytes_delta"] for r in verified]),
            "delay": mean_ci([r["event_detection_delay_s"] for r in quality]) if quality else (0.0, 0.0, 0.0, 0.0),
            "all_recall": all(float(r["event_recall"]) == 1.0 for r in verified),
            "fpr_failures": [r["run_id"] for r in verified if r["fpr"] > 0.0],
        }
    return summary


def save_fig(fig, name):
    path = FIGURES / name
    fig.savefig(path, facecolor="white")
    plt.close(fig)
    return path


def fig_architecture():
    fig, ax = plt.subplots(figsize=(12, 6.4))
    ax.set_xlim(0, 12)
    ax.set_ylim(0, 6.4)
    ax.axis("off")

    def box(x, y, w, h, text, color, fontsize=8.5):
        patch = FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.08,rounding_size=0.08", linewidth=1.2, edgecolor="#334155", facecolor=color)
        ax.add_patch(patch)
        ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", fontsize=fontsize)

    def arrow(x1, y1, x2, y2, color="#475569", dashed=False):
        ax.annotate("", xy=(x2, y2), xytext=(x1, y1), arrowprops=dict(arrowstyle="->", color=color, lw=1.4, linestyle="--" if dashed else "-"))

    ax.text(6, 6.05, "B-Zero local monitoring and evidence pipeline", ha="center", va="center", fontsize=13, fontweight="bold", color="#0f172a")
    ax.text(6, 5.65, "Only node_exporter:9100 is modified; the remote target remains unchanged", ha="center", va="center", fontsize=9, color="#64748b")

    box(0.25, 3.95, 2.15, 1.05, "Workload generator\nscheduled windows", "#dbeafe")
    box(0.25, 2.35, 2.15, 1.05, "Textfile signal\nactive = 0 or 1", "#dcfce7")
    box(3.05, 3.15, 2.05, 1.15, "Node Exporter\nnode_exporter:9100", "#fef3c7")
    box(5.75, 3.15, 2.05, 1.15, "OTel Collector\nprometheus receiver\n+ batch", "#fee2e2")
    box(8.45, 3.15, 2.05, 1.15, "VictoriaMetrics\nremote write store", "#e0e7ff")
    box(10.65, 3.15, 1.15, 1.15, "Grafana\nqueries", "#f3e8ff")

    arrow(1.35, 3.95, 1.35, 3.45)
    arrow(2.4, 2.88, 3.05, 3.35)
    arrow(5.1, 3.72, 5.75, 3.72)
    arrow(7.8, 3.72, 8.45, 3.72)
    arrow(10.5, 3.72, 10.65, 3.72)

    box(3.05, 0.75, 2.05, 0.95, "Collector config\napproval gate", "#f1f5f9")
    box(5.75, 0.75, 2.05, 0.95, "Fixed scrape baselines\n5 / 10 / 15 / 30 s", "#f1f5f9")
    box(8.45, 0.75, 2.05, 0.95, "Run summaries\n+ checksums", "#f1f5f9")
    arrow(4.08, 1.25, 6.78, 1.25)
    arrow(7.8, 1.25, 8.45, 1.25)
    arrow(4.08, 1.72, 4.08, 3.12, dashed=True)
    arrow(6.78, 1.72, 6.78, 3.12, dashed=True)
    arrow(9.48, 1.72, 9.48, 3.12, dashed=True)

    ax.text(6, 0.25, "Solid: telemetry flow. Dashed: control, configuration, and evidence flow.", ha="center", va="center", fontsize=8, color="#64748b")
    return save_fig(fig, "fig1_architecture.png")


def fig_workflow():
    fig, ax = plt.subplots(figsize=(11, 3.2))
    ax.set_xlim(-6, 186)
    ax.set_ylim(-0.9, 2.4)
    ax.axis("off")
    ax.text(90, 2.15, "Preregistered 180 s signal-validation design", ha="center", va="center", fontsize=12, fontweight="bold")
    ax.add_patch(Rectangle((0, 1.25), 180, 0.42, facecolor="#e2e8f0", edgecolor="#94a3b8"))
    ax.add_patch(Rectangle((15, 1.25), 60, 0.42, facecolor="#fb7185", edgecolor="#be123c"))
    ax.add_patch(Rectangle((90, 1.25), 60, 0.42, facecolor="#93c5fd", edgecolor="#1d4ed8"))
    for x, label in [(0, "0 s"), (15, "15 s"), (75, "75 s"), (90, "90 s"), (150, "150 s"), (180, "180 s")]:
        ax.plot([x, x], [1.16, 1.78], color="#475569", lw=0.8)
        ax.text(x, 0.95, label, ha="center", va="top", fontsize=8)
    ax.text(45, 1.46, "positive cpu_spike\nsignal = 1", ha="center", va="center", color="white", fontsize=8.5, fontweight="bold")
    ax.text(120, 1.46, "negative normal/idle\nsignal = 0", ha="center", va="center", color="#0f172a", fontsize=8.5, fontweight="bold")
    ax.text(90, 0.25, "Detector: active >= 0.5; minimum duration 1 s; 30 s match window; recall >= 0.8 and FPR = 0.0 for acceptance", ha="center", va="center", fontsize=9)
    ax.text(90, -0.35, "Positive and negative windows are separated by a 15 s guard interval and at least 3x the 30 s scrape cadence.", ha="center", va="center", fontsize=8, color="#64748b")
    return save_fig(fig, "fig2_validation_workflow.png")


def parse_iso_ms(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp() * 1000


def fig_holdout_signal():
    samples = []
    with (G2_RUN / "raw_samples.csv").open() as handle:
        for row in csv.DictReader(handle):
            samples.append((int(row["timestamp_unix_ms"]), float(row["sample_value"])))
    start = min(t for t, _ in samples)
    xs = [(t - start) / 1000 for t, _ in samples]
    ys = [v for _, v in samples]

    events = []
    with (G2_RUN / "events.csv").open() as handle:
        for row in csv.DictReader(handle):
            events.append((row["quality_label"], (parse_iso_ms(row["start_utc"]) - start) / 1000, (parse_iso_ms(row["end_utc"]) - start) / 1000))

    fig, ax = plt.subplots(figsize=(11, 3.8))
    colors = {"positive": "#fee2e2", "negative": "#dbeafe"}
    for label, x0, x1 in events:
        ax.axvspan(x0, x1, color=colors[label], alpha=0.85, label=label if label not in ax.get_legend_handles_labels()[1] else None)
    ax.step(xs, ys, where="post", color="#0f766e", lw=1.5, label="ccto_workload_event_active")
    detected = min(x for x, y in zip(xs, ys) if y >= 0.5)
    ax.scatter([detected], [1.0], color="#b91c1c", zorder=5, s=35, label="first detected sample")
    ax.set_xlim(0, max(xs))
    ax.set_ylim(-0.08, 1.18)
    ax.set_xlabel("time relative to capture start (s)")
    ax.set_ylabel("signal value")
    ax.set_title("Holdout R04 real-time signal capture")
    ax.legend(loc="upper right", frameon=False)
    ax.grid(axis="x", color="#e2e8f0", lw=0.6)
    return save_fig(fig, "fig3_holdout_signal.png")


def fig_samples(summary):
    labels = [f"L1\n5 s", f"L2\n5 s", f"L3\n10 s", f"L4\n15 s", f"L5\n30 s"]
    keys = ["L1", "L2", "L3", "L4", "L5"]
    observed = [summary[k]["observed"][0] for k in keys]
    expected = [summary[k]["expected"][0] for k in keys]
    err = [summary[k]["observed"][1] for k in keys]
    x = range(len(keys))
    fig, ax = plt.subplots(figsize=(10, 3.8))
    ax.bar([i - 0.18 for i in x], expected, width=0.36, color="#94a3b8", label="expected samples")
    ax.bar([i + 0.18 for i in x], observed, width=0.36, yerr=err, color="#2563eb", capsize=3, label="observed samples")
    ax.set_xticks(list(x), labels)
    ax.set_ylabel("samples per 180 s run")
    ax.set_title("Sample completeness by baseline")
    ax.legend(frameon=False)
    ax.grid(axis="y", color="#e2e8f0", lw=0.6)
    return save_fig(fig, "fig4_sample_completeness.png")


def fig_delay(summary):
    keys = ["L1", "L2", "L3", "L4", "L5"]
    x = [summary[k]["interval"] for k in keys]
    means = [summary[k]["delay"][0] for k in keys]
    err = [summary[k]["delay"][1] for k in keys]
    fig, ax = plt.subplots(figsize=(10, 3.8))
    ax.errorbar(x, means, yerr=err, fmt="o-", color="#7c3aed", ecolor="#a78bfa", capsize=4, lw=1.8)
    for xi, yi, key in zip(x, means, keys):
        ax.annotate(f"{yi:.1f}", (xi, yi), xytext=(0, 9), textcoords="offset points", ha="center", fontsize=8)
    ax.axvspan(28, 32, color="#fee2e2", alpha=0.75)
    ax.text(30, ax.get_ylim()[1] * 0.9, "L5: 3/5 FPR failures", ha="center", va="top", fontsize=8, color="#b91c1c")
    ax.set_xticks(x, [f"{v} s" for v in x])
    ax.set_xlabel("configured scrape interval")
    ax.set_ylabel("detection delay (s)")
    ax.set_title("Event-detection delay for quality-validated runs")
    ax.grid(color="#e2e8f0", lw=0.6)
    return save_fig(fig, "fig5_detection_delay.png")


def fig_latency(summary):
    keys = ["L1", "L2", "L3", "L4", "L5"]
    labels = ["L1\n5 s", "L2\n5 s", "L3\n10 s", "L4\n15 s", "L5\n30 s"]
    p50 = [summary[k]["p50"][0] for k in keys]
    p50e = [summary[k]["p50"][1] for k in keys]
    p95 = [summary[k]["p95"][0] for k in keys]
    p95e = [summary[k]["p95"][1] for k in keys]
    x = range(len(keys))
    fig, ax = plt.subplots(figsize=(10, 3.8))
    ax.bar([i - 0.18 for i in x], p50, width=0.36, yerr=p50e, capsize=3, color="#0ea5e9", label="p50")
    ax.bar([i + 0.18 for i in x], p95, width=0.36, yerr=p95e, capsize=3, color="#f97316", label="p95")
    ax.set_xticks(list(x), labels)
    ax.set_ylabel("query latency (ms)")
    ax.set_title("VictoriaMetrics query latency by baseline")
    ax.legend(frameon=False)
    ax.grid(axis="y", color="#e2e8f0", lw=0.6)
    return save_fig(fig, "fig6_query_latency.png")


def fig_storage(summary):
    keys = ["L1", "L2", "L3", "L4", "L5"]
    labels = ["L1\n5 s", "L2\n5 s", "L3\n10 s", "L4\n15 s", "L5\n30 s"]
    means = [summary[k]["storage"][0] / 1024 for k in keys]
    err = [summary[k]["storage"][1] / 1024 for k in keys]
    fig, ax = plt.subplots(figsize=(10, 3.8))
    ax.bar(range(len(keys)), means, yerr=err, capsize=4, color="#14b8a6")
    ax.axhline(0, color="#334155", lw=0.8)
    ax.set_xticks(range(len(keys)), labels)
    ax.set_ylabel("storage delta (KiB)")
    ax.set_title("Docker volume storage delta per run")
    ax.grid(axis="y", color="#e2e8f0", lw=0.6)
    return save_fig(fig, "fig7_storage_delta.png")


def set_columns(section, number):
    sect_pr = section._sectPr
    for existing in sect_pr.xpath("./w:cols"):
        sect_pr.remove(existing)
    cols = OxmlElement("w:cols")
    cols.set(qn("w:num"), str(number))
    cols.set(qn("w:space"), "360")
    cols.set(qn("w:equalWidth"), "1")
    sect_pr.append(cols)


def set_cell_shading(cell, fill):
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), fill)


def set_repeat_header(row):
    tr_pr = row._tr.get_or_add_trPr()
    header = OxmlElement("w:tblHeader")
    header.set(qn("w:val"), "true")
    tr_pr.append(header)


def add_table(doc, headers, rows, widths=None, font_size=7.5):
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    set_repeat_header(table.rows[0])
    for index, text in enumerate(headers):
        cell = table.rows[0].cells[index]
        cell.text = str(text)
        set_cell_shading(cell, "D9EAF7")
        for paragraph in cell.paragraphs:
            paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
            for run in paragraph.runs:
                run.font.size = Pt(font_size)
                run.font.bold = True
        if widths:
            cell.width = Inches(widths[index])
    for row_values in rows:
        cells = table.add_row().cells
        for index, value in enumerate(row_values):
            cells[index].text = str(value)
            for paragraph in cells[index].paragraphs:
                for run in paragraph.runs:
                    run.font.size = Pt(font_size)
            if widths:
                cells[index].width = Inches(widths[index])
    doc.add_paragraph()
    return table


def add_caption(doc, text):
    paragraph = doc.add_paragraph(style="Caption")
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = paragraph.add_run(text)
    run.font.size = Pt(8)


def add_figure(doc, path, width):
    paragraph = doc.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    paragraph.add_run().add_picture(str(path), width=Inches(width))


def add_body(doc, text):
    paragraph = doc.add_paragraph(text)
    paragraph.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    return paragraph


def add_section(doc, columns):
    section = doc.add_section(WD_SECTION.CONTINUOUS)
    set_columns(section, columns)
    return section


def md_table(headers, rows):
    out = ["| " + " | ".join(str(h) for h in headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
    for row in rows:
        out.append("| " + " | ".join(str(v) for v in row) + " |")
    return "\n".join(out)


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


g2 = json.loads(G2_JSON.read_text())
runs = load_g3()
summary = summarize_g3(runs)

fig_paths = {
    "architecture": fig_architecture(),
    "workflow": fig_workflow(),
    "holdout": fig_holdout_signal(),
    "samples": fig_samples(summary),
    "delay": fig_delay(summary),
    "latency": fig_latency(summary),
    "storage": fig_storage(summary),
}

g2_rows = []
for split in ["dev", "holdout"]:
    a = g2["aggregate"][split]
    g2_rows.append([split, a["runs"], a["positive_events"], a["detected"], f"{a['recall']:.1f}", a["negative_windows"], a["false_positives"], f"{a['fpr']:.1f}", "PASS" if a["pass"] else "FAIL"])

g3_rows = []
for key in ["L1", "L2", "L3", "L4", "L5"]:
    s = summary[key]
    g3_rows.append([
        key,
        f"{s['interval']} s",
        s["n"],
        s["quality_n"],
        fmt_ci(s["observed"]),
        fmt_ci(s["missing"]),
        fmt_ci(s["p50"]),
        fmt_ci(s["p95"]),
        fmt_ci(s["storage"], 0),
        fmt_ci(s["delay"]),
    ])

failure_runs = [rid for key in summary for rid in summary[key]["fpr_failures"]]
all_included = all(r["inclusion_status"] == "INCLUDED" for r in runs)
all_verified = all(r["storage_verification_status"] == "VERIFIED" for r in runs)
all_recall = all(float(r["event_recall"]) == 1.0 for r in runs)

markdown = f"""# An event-grounded framework for quality validation and scrape-interval evaluation in local cloud monitoring

**RESEARCH Open Access — journal-style draft**

**Author(s):** [to be completed by authors]  
**Affiliation(s):** [to be completed by authors]  
**Correspondence:** [to be completed by authors]

## Abstract

Monitoring interval selection determines the temporal fidelity of operational telemetry and the volume of data retained for analysis. This paper presents a B-Zero framework for validating a workload-grounded quality signal and evaluating fixed scrape intervals in a local open-source monitoring stack comprising Node Exporter, the OpenTelemetry Collector, VictoriaMetrics, and Grafana. The framework separates an event-quality signal from unvalidated resource proxies, applies an approval-gated local configuration workflow, and requires every reported metric to be traceable to a run artifact. A redesigned 180 s validation protocol was applied to the `ccto_workload_event_active` signal, with a 60 s positive window, a 60 s negative control window, and 1 s real-time capture. On the fresh holdout, the detector achieved recall 1.0 and false-positive rate 0.0. The validated workload was then used in a preregistered matrix of five fixed scrape intervals over 25 sequential, non-overlapping runs. All runs were included and all storage checks were verified. Sample completeness decreased monotonically with interval, from {summary['L1']['observed'][0]:.1f} observed samples at 5 s to {summary['L5']['observed'][0]:.1f} at 30 s. Quality-validated detection delay increased from {summary['L1']['delay'][0]:.2f} s and {summary['L2']['delay'][0]:.2f} s at 5 s to {summary['L5']['delay'][0]:.2f} s at 30 s. Query-latency differences were small relative to confidence intervals: p50 ranged from {min(summary[k]['p50'][0] for k in summary):.2f} ms to {max(summary[k]['p50'][0] for k in summary):.2f} ms, and p95 ranged from {min(summary[k]['p95'][0] for k in summary):.2f} ms to {max(summary[k]['p95'][0] for k in summary):.2f} ms. At the 30 s interval, three of five runs failed the false-positive criterion and were excluded from quality-aware interpretation. The results provide a reproducible basis for interval evaluation without CloudWatch comparison, monetary cost claims, or unvalidated CPU-proxy evidence.

**Keywords:** cloud monitoring; data quality; scrape interval; OpenTelemetry; VictoriaMetrics; event-grounded validation; reproducible evaluation

## 1 Introduction

Fixed scrape intervals are the default control knob in many pull-based monitoring systems. Shortening the interval raises sample density and may reduce event-detection latency, but increases collection and storage work. Lengthening the interval reduces telemetry volume but can misalign short-lived events with the sampling grid. This trade-off is especially important when monitoring claims are used to support quality-aware orchestration or self-healing decisions.

Existing research has studied adaptive monitoring pace, trace sampling, sketch-based metric processing, and cost-quality trade-offs. However, a monitoring report can still overstate what has been measured if the ground-truth signal is not validated, if run artifacts do not support the aggregate values, or if a coarse scrape interval creates false detections. A defensible evaluation therefore needs a validation layer between workload generation and reported monitoring quality.

This paper frames that problem as a B-Zero local monitoring study. B-Zero here denotes a scope in which no proprietary comparator, cloud billing endpoint, remote intervention, or monetary cost claim is used. The study does not introduce a new monitoring framework, sketching method, or adaptive scheduler. Its contributions are:

1. An event-grounded validation workflow that distinguishes a validated workload-event signal from an unvalidated resource proxy.
2. A preregistered fixed-interval evaluation in which all headline values are traceable to experiment and run artifacts.
3. A reproducible negative result showing that a 30 s scrape interval produced false positives in three of five runs under the adopted validation rule.
4. An evidence discipline that separates verified measurements, quality-validated runs, excluded interpretations, and unavailable evidence.

## 2 Background and related work

Monitoring management in cloud and edge systems often addresses three separate questions: what to collect, how frequently to collect it, and how to distinguish useful signals from telemetry noise. Table 1 summarizes representative work and the specific gap addressed here.

{md_table(["Work", "Primary focus", "Relevance and boundary for this study"], [
["Fodor and Sonkoly [1]", "Adaptive monitoring for cloud-native microservices", "Motivates interval adaptation; does not provide the event-signal validation protocol used here"],
["Marouf et al. [2]", "Dynamic monitoring pace scheduling", "Supports the importance of pace control; this study evaluates fixed intervals only"],
["Cornacchia et al. [3]", "Sketch-based fine-grained metric processing", "Addresses metric processing cost; not evaluated in this local OpenTelemetry pipeline"],
["Xie et al. [4]", "Trace sampling optimization", "Related telemetry-volume problem, but trace sampling is distinct from metric scrape cadence"],
["Yaseen et al. [5]", "Cost versus quality in monitoring networks", "Motivates explicit quality boundaries; this paper makes no monetary cost claim"],
["Grambow et al. [6]", "Microbenchmark suites for performance change detection", "Supports controlled workload design; this study validates a workload-event signal before interpretation"]
])}

*Table 1. Related work and the boundary of the present study.*

Unlike scheduler- or sketch-centric studies, this work treats the quality signal itself as an object of validation. The central question is not whether a monitoring system can collect more data, but whether a reported quality outcome is supported by a signal whose sampling window is compatible with the scrape cadence under test.

## 3 B-Zero framework

### 3.1 Architecture

The local evidence pipeline is shown in Fig. 1. A workload generator emits scheduled positive and negative windows and writes `ccto_workload_event_active` through a textfile collector. Node Exporter exposes the signal together with host metrics. The OpenTelemetry Collector receives Prometheus-format metrics, applies batching, and exports to VictoriaMetrics through remote write. Grafana queries the stored series. Configuration changes are made only through an approval-gated local control path that records checksums and container restarts.

### 3.2 Event-grounded quality signal

The quality signal is distinct from CPU utilization. CPU values are generated by the workload and measured by the monitoring stack, but CPU-only quality inference remains NOT VALIDATED in this study. The dedicated event signal is set to 1 only during positive `cpu_spike` windows and to 0 during negative `normal` or idle windows. A detector declares a positive event when the signal is at least 0.5 for at least 1 s and matches the scheduled positive window within 30 s. Acceptance requires recall at least 0.8 and false-positive rate exactly 0.0 on a fresh holdout.

### 3.3 Measurement and validation workflow

Fig. 2 shows the redesigned 180 s validation window. The positive window occupies 15-75 s, the negative window occupies 90-150 s, and a guard interval separates them. This design was chosen after shorter 20-30 s windows proved too short relative to 15-30 s scrape cadence. The detector delay is measured from the start of the positive window to the first qualifying signal sample. A false positive is any qualifying signal during the negative window.

Fig. 3 shows the real-time capture for holdout R04. The signal transitions from 0 to 1 shortly after the positive window begins, remains high through the positive window, returns to 0, and stays low through the negative control window. The first detected sample is marked.

### 3.4 Evidence discipline

Every headline result is tied to an `experiment_id` and `run_id`. A run may be INCLUDED only if verification passes, raw exports are present, checksums are consistent, event windows are valid, there is no concurrent activity, and storage verification succeeds. Values that cannot be verified remain `NOT VERIFIED`, `NOT VALIDATED`, or `EXCLUDED`; no value is estimated or imputed.

## 4 Experimental design

### 4.1 Research questions

- RQ1: Does the redesigned event signal satisfy the preregistered acceptance criteria on a fresh holdout?
- RQ2: Do all configured runs complete with included status and verified storage?
- RQ3: How do fixed scrape intervals affect sample completeness, query latency, storage delta, and detection delay?
- RQ4: Does a coarse scrape interval introduce a quality-validation failure mode?

### 4.2 Environment and baselines

The experiment used `experiment_id=EXP-BZERO-G2-LIVE-VALIDATION` for signal validation and `EXP-BZERO-G3-180` for the interval matrix. The G3 matrix used seeded randomized run order with 25 sequential, non-overlapping runs. Each run had 120 s warmup, 180 s measured duration, and 60 s cooldown. Table 2 lists the baselines.

{md_table(["Baseline", "Configured interval", "Workload", "Repeats", "Measured duration"], [
["L1", "5 s", "scheduled", "5", "180 s"],
["L2", "5 s", "scheduled", "5", "180 s"],
["L3", "10 s", "scheduled", "5", "180 s"],
["L4", "15 s", "scheduled", "5", "180 s"],
["L5", "30 s", "scheduled", "5", "180 s"]
])}

*Table 2. Fixed-interval experimental baselines. The matrix does not include CCTO default or ablation cells.*

### 4.3 Metrics

For each run, the runner recorded expected and observed samples, missing and duplicate samples, VictoriaMetrics query latency percentiles, Docker volume storage delta, monitoring process overhead, event recall, event detection delay, and false-positive rate. Quality-validated runs are those whose run notes report `quality_proxy_validated=true`, corresponding to recall 1.0 and FPR 0.0 for the scheduled signal. Confidence intervals are normal-approximation 95% intervals over repeats within a baseline.

### 4.4 Artifacts and reproducibility

The primary artifacts are `g2_validation_live.json`, `g2_live_validation_manifest.json`, the raw G2 run directories, the G3 plan `bzero_g3_scheduled_180_plan.json`, the 25 G3 `run_summary.json` files, and the paper manifest generated with this document. The preregistration and protocol are stored under `ccto-research/documentation/`. Public repository and DOI fields must be added only after sanitization and author approval.

## 5 Results

### 5.1 G2 event-signal validation

The G2 rerun passed. Table 3 reports the dev and holdout aggregates. The fresh holdout achieved recall 1.0 and FPR 0.0 with two positive events and two negative windows.

{md_table(["Split", "Runs", "Positive events", "Detected", "Recall", "Negative windows", "False positives", "FPR", "Result"], g2_rows)}

*Table 3. Event-grounded signal validation from `g2_validation_live.json`.*

### 5.2 Run integrity

All 25 G3 runs were INCLUDED, all storage measurements were VERIFIED, and all runs achieved event recall 1.0. Twenty-two runs had FPR 0.0 and were quality-validated. Three L5 runs had FPR 1.0 and are retained as measured runs but excluded from quality-aware delay interpretation: {", ".join(failure_runs)}.

### 5.3 Sample completeness

Fig. 4 shows observed samples per 180 s run. Observed sample counts declined from {summary['L1']['observed'][0]:.1f} and {summary['L2']['observed'][0]:.1f} at 5 s to {summary['L3']['observed'][0]:.1f} at 10 s, {summary['L4']['observed'][0]:.1f} at 15 s, and {summary['L5']['observed'][0]:.1f} at 30 s. Missing samples were small in absolute terms and did not show a monotonic interval pattern.

### 5.4 Query latency and storage

Fig. 5 shows detection delay, Fig. 6 shows query latency, and Fig. 7 shows storage delta. Query p50 and p95 differences were small relative to their confidence intervals, so the evidence does not support a strong query-latency ordering. Storage deltas were verified but had wide intervals; no baseline can be claimed as storage-optimal from these runs.

### 5.5 Detection delay and failure modes

For quality-validated runs, detection delay increased with interval, from {summary['L1']['delay'][0]:.2f} s and {summary['L2']['delay'][0]:.2f} s at 5 s to {summary['L5']['delay'][0]:.2f} s at 30 s. The 30 s baseline also contained the three FPR failures. This supports a conservative interpretation: coarse intervals may retain scheduled event detection while still failing a zero-FPR validation rule when window phase and scrape alignment overlap adjacent conditions.

{md_table(["Baseline", "Interval", "n", "Quality n", "Observed samples", "Missing samples", "Query p50 (ms)", "Query p95 (ms)", "Storage delta (bytes)", "Delay (s)"], g3_rows)}

*Table 4. Mean values with 95% confidence intervals from the 25 G3 run summaries. Delay is computed only from quality-validated runs.*

## 6 Discussion

### 6.1 Principal findings

The main finding is methodological. A quality signal can pass a validation gate on a fresh holdout when its window is long enough for the cadence under test, but the same validation rule can still fail at a coarse interval when guard time and scrape phase are insufficient. The 30 s result is therefore a reliability warning rather than a general claim that 30 s collection is unusable.

### 6.2 Implications for monitoring management

For teams using pull-based monitoring, interval selection should be coupled to event duration and an explicit false-positive criterion. Sample volume alone is an inadequate quality measure. Query latency and storage deltas may be relatively noisy or overlapping, while detection delay and false-positive behavior expose more decision-relevant differences.

### 6.3 Limitations

The validation uses a synthetic workload signal emitted through a real textfile collector path and stored in VictoriaMetrics. It does not prove detection of arbitrary production anomalies. The study uses one local host, one target, one stack, and one event pattern. Five repeats per baseline provide descriptive intervals but limited power for formal equivalence or superiority tests. G2 validation used real-time local capture rather than a full VM-scraped holdout, although G3 raw samples confirm VM ingestion of the metric. The CPU-only aggregate remains excluded because the corrected CPU-rate holdout check failed.

## 7 Conclusions and future work

This paper presented a B-Zero framework for event-grounded quality validation and scrape-interval evaluation. The redesigned signal passed fresh-holdout validation. A 25-run fixed-interval study showed predictable sample-completeness and detection-delay trade-offs, small query-latency differences, noisy storage deltas, and a clear false-positive failure mode at 30 s in three of five runs. Future work should extend the protocol to VM-scraped holdouts, multiple hosts and targets, longer event taxonomies, and adaptive schedulers whose decisions are gated by the same evidence discipline.

## Declarations

**Author contributions:** [to be completed by authors].  
**Funding:** [to be completed by authors].  
**Data availability:** All cited artifacts are currently local under `ccto-research/results/`; a public repository and DOI must be added after sanitization.  
**Code availability:** Runner, workload, validation, and paper-generation scripts are local under `ccto-research/scripts/` and `ccto-research/experiment/`.  
**Competing interests:** [to be declared by authors].  
**Ethics approval and consent to participate:** Not applicable.

## References

1. Fodor G, Sonkoly B (2025) Adaptive Monitoring for Cloud-Native Microservices. IEEE/IFIP NOMS 2025. DOI: 10.1109/noms57970.2025.11073663
2. Marouf M, et al. (2025) Towards a Generic and Configurable Approach to Dynamic Monitoring Pace Scheduling. IEEE CloudCom 2025. DOI: 10.1109/cloudcom67567.2025.11331575
3. Cornacchia G, et al. (2026) Observability Is Eating Your Cores: Fine-Grained Analysis of Microservice Metrics with IPU-Hosted Sketches. USENIX NSDI 2026. https://www.usenix.org/conference/nsdi26/presentation/cornacchia
4. Xie Y, et al. (2025) TracePicker: Optimization-Based Trace Sampling for Microservice-Based Systems. FSE 2025 / PACMSE. DOI: 10.1145/3729351
5. Yaseen A, et al. (2021) Towards a Cost vs. Quality Sweet Spot for Monitoring Networks. ACM HotNets 2021. DOI: 10.1145/3484266.3487390
6. Grambow M, et al. (2022) Using Microbenchmark Suites to Detect Application Performance Changes. IEEE Transactions on Cloud Computing 2022. DOI: 10.1109/TCC.2022.3217947

Unverified OpenTelemetry, Grafana, and dedicated VictoriaMetrics references were omitted rather than cited without verification.

## Figure captions

Fig. 1 Architecture of the local B-Zero monitoring and evidence pipeline. Solid arrows denote telemetry flow; dashed arrows denote control, configuration, and evidence flow.  
Fig. 2 Preregistered 180 s signal-validation window design and detector rule.  
Fig. 3 Signal trace for holdout R04 with event windows and the first detected positive sample.  
Fig. 4 Observed samples per 180 s run by baseline with 95% confidence intervals.  
Fig. 5 Event-detection delay by interval for quality-validated runs with 95% confidence intervals.  
Fig. 6 VictoriaMetrics query latency percentiles by baseline with 95% confidence intervals.  
Fig. 7 Docker volume storage delta per run by baseline with 95% confidence intervals.
"""

MD_OUT.write_text(markdown)

doc = Document()
doc.core_properties.title = "An event-grounded framework for quality validation and scrape-interval evaluation in local cloud monitoring"
doc.core_properties.subject = "B-Zero journal-style manuscript generated from verified artifacts"
doc.core_properties.author = "[to be completed by authors]"
doc.core_properties.keywords = "cloud monitoring; data quality; scrape interval; OpenTelemetry; VictoriaMetrics"

normal = doc.styles["Normal"]
normal.font.name = "Liberation Serif"
normal.font.size = Pt(9.5)
normal.paragraph_format.space_after = Pt(6)
normal.paragraph_format.line_spacing = 1.08

for style_name, size, color in [("Heading 1", 13, RGBColor(31, 78, 121)), ("Heading 2", 11, RGBColor(31, 78, 121)), ("Heading 3", 9.5, RGBColor(51, 65, 85))]:
    style = doc.styles[style_name]
    style.font.name = "Liberation Sans"
    style.font.size = Pt(size)
    style.font.bold = True
    style.font.color.rgb = color
    style.paragraph_format.space_before = Pt(8)
    style.paragraph_format.space_after = Pt(4)

section = doc.sections[0]
set_columns(section, 1)
section.page_width = Inches(8.27)
section.page_height = Inches(11.69)
section.top_margin = Inches(0.75)
section.bottom_margin = Inches(0.7)
section.left_margin = Inches(0.65)
section.right_margin = Inches(0.65)

header = section.header.paragraphs[0]
header.text = "RESEARCH Open Access — journal-style draft"
header.alignment = WD_ALIGN_PARAGRAPH.RIGHT
for run in header.runs:
    run.font.name = "Liberation Sans"
    run.font.size = Pt(8)
    run.font.color.rgb = RGBColor(100, 116, 139)

p = doc.add_paragraph()
p.alignment = WD_ALIGN_PARAGRAPH.CENTER
r = p.add_run("An event-grounded framework for quality validation and scrape-interval evaluation in local cloud monitoring")
r.bold = True
r.font.name = "Liberation Sans"
r.font.size = Pt(18)
r.font.color.rgb = RGBColor(15, 23, 42)

p = doc.add_paragraph()
p.alignment = WD_ALIGN_PARAGRAPH.CENTER
r = p.add_run("Author(s): [to be completed by authors]  |  Affiliation(s): [to be completed by authors]")
r.font.size = Pt(9)
r.font.color.rgb = RGBColor(71, 85, 105)

p = doc.add_paragraph()
p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
p.add_run("Abstract. ").bold = True
p.add_run(markdown.split("## Abstract\n\n", 1)[1].split("\n\n**Keywords:**", 1)[0])

p = doc.add_paragraph()
p.add_run("Keywords: ").bold = True
p.add_run("cloud monitoring; data quality; scrape interval; OpenTelemetry; VictoriaMetrics; event-grounded validation; reproducible evaluation")

add_section(doc, 2)
doc.add_heading("1 Introduction", level=1)
add_body(doc, "Fixed scrape intervals are the default control knob in many pull-based monitoring systems. Shortening the interval raises sample density and may reduce event-detection latency, but increases collection and storage work. Lengthening the interval reduces telemetry volume but can misalign short-lived events with the sampling grid. This trade-off is especially important when monitoring claims are used to support quality-aware orchestration or self-healing decisions.")
add_body(doc, "Existing research has studied adaptive monitoring pace, trace sampling, sketch-based metric processing, and cost-quality trade-offs. However, a monitoring report can still overstate what has been measured if the ground-truth signal is not validated, if run artifacts do not support the aggregate values, or if a coarse scrape interval creates false detections. A defensible evaluation therefore needs a validation layer between workload generation and reported monitoring quality.")
add_body(doc, "This paper frames that problem as a B-Zero local monitoring study. B-Zero here denotes a scope in which no proprietary comparator, cloud billing endpoint, remote intervention, or monetary cost claim is used. The study does not introduce a new monitoring framework, sketching method, or adaptive scheduler. Its contributions are an event-grounded validation workflow, a preregistered fixed-interval evaluation with run-level evidence, a reproducible 30 s false-positive failure mode, and an evidence discipline that separates verified measurements from excluded interpretations.")

doc.add_heading("2 Background and related work", level=1)
add_body(doc, "Monitoring management in cloud and edge systems often addresses three separate questions: what to collect, how frequently to collect it, and how to distinguish useful signals from telemetry noise. Table 1 summarizes representative work and the specific gap addressed here.")
add_section(doc, 1)
add_table(doc, ["Work", "Primary focus", "Relevance and boundary for this study"], [
["Fodor and Sonkoly [1]", "Adaptive monitoring for cloud-native microservices", "Motivates interval adaptation; does not provide the event-signal validation protocol used here"],
["Marouf et al. [2]", "Dynamic monitoring pace scheduling", "Supports pace control; this study evaluates fixed intervals only"],
["Cornacchia et al. [3]", "Sketch-based metric processing", "Addresses metric cost; not evaluated in this local pipeline"],
["Xie et al. [4]", "Trace sampling optimization", "Related volume problem; trace sampling is distinct from metric scrape cadence"],
["Yaseen et al. [5]", "Cost versus quality", "Motivates quality boundaries; this paper makes no cost claim"],
["Grambow et al. [6]", "Performance-change benchmarks", "Supports controlled workload design; signal validation is added here"],
], widths=[1.8, 2.4, 2.7], font_size=8)
add_caption(doc, "Table 1. Related work and the boundary of the present study.")
add_section(doc, 2)
add_body(doc, "Unlike scheduler- or sketch-centric studies, this work treats the quality signal itself as an object of validation. The central question is not whether a monitoring system can collect more data, but whether a reported quality outcome is supported by a signal whose sampling window is compatible with the scrape cadence under test.")

doc.add_heading("3 B-Zero framework", level=1)
doc.add_heading("3.1 Architecture", level=2)
add_body(doc, "The local evidence pipeline is shown in Fig. 1. A workload generator emits scheduled positive and negative windows and writes ccto_workload_event_active through a textfile collector. Node Exporter exposes the signal with host metrics. The OpenTelemetry Collector receives Prometheus-format metrics, applies batching, and exports to VictoriaMetrics through remote write. Configuration changes are made only through an approval-gated local control path that records checksums and container restarts.")

add_section(doc, 1)
add_figure(doc, fig_paths["architecture"], 6.9)
add_caption(doc, "Fig. 1 Architecture of the local B-Zero monitoring and evidence pipeline. Solid arrows denote telemetry flow; dashed arrows denote control, configuration, and evidence flow.")
add_section(doc, 2)

doc.add_heading("3.2 Event-grounded quality signal", level=2)
add_body(doc, "The quality signal is distinct from CPU utilization. CPU values are generated by the workload and measured by the stack, but CPU-only quality inference remains NOT VALIDATED. The dedicated event signal is set to 1 only during positive cpu_spike windows and to 0 during negative normal or idle windows. A detector declares a positive event when the signal is at least 0.5 for at least 1 s and matches the scheduled positive window within 30 s. Acceptance requires recall at least 0.8 and FPR exactly 0.0 on a fresh holdout.")

doc.add_heading("3.3 Measurement and validation workflow", level=2)
add_body(doc, "Fig. 2 shows the redesigned 180 s validation window. The positive window occupies 15-75 s, the negative window occupies 90-150 s, and a guard interval separates them. This design was chosen after shorter windows proved too short relative to 15-30 s scrape cadence. Fig. 3 shows the real-time capture for holdout R04, including the first detected sample.")

add_section(doc, 1)
add_figure(doc, fig_paths["workflow"], 6.9)
add_caption(doc, "Fig. 2 Preregistered 180 s signal-validation window design and detector rule.")
add_figure(doc, fig_paths["holdout"], 6.9)
add_caption(doc, "Fig. 3 Signal trace for holdout R04 with event windows and the first detected positive sample.")
add_section(doc, 2)

doc.add_heading("3.4 Evidence discipline", level=2)
add_body(doc, "Every headline result is tied to an experiment_id and run_id. A run may be INCLUDED only if verification passes, raw exports are present, checksums are consistent, event windows are valid, there is no concurrent activity, and storage verification succeeds. Values that cannot be verified remain NOT VERIFIED, NOT VALIDATED, or EXCLUDED; no value is estimated or imputed.")

doc.add_heading("4 Experimental design", level=1)
doc.add_heading("4.1 Research questions", level=2)
for text in [
    "RQ1: Does the redesigned event signal satisfy preregistered acceptance criteria on a fresh holdout?",
    "RQ2: Do all configured runs complete with included status and verified storage?",
    "RQ3: How do fixed scrape intervals affect sample completeness, query latency, storage delta, and detection delay?",
    "RQ4: Does a coarse scrape interval introduce a quality-validation failure mode?",
]:
    doc.add_paragraph(text, style="List Bullet")

doc.add_heading("4.2 Environment and baselines", level=2)
add_body(doc, "Signal validation used EXP-BZERO-G2-LIVE-VALIDATION. The interval matrix used EXP-BZERO-G3-180 with seeded randomized run order and 25 sequential, non-overlapping runs. Each run had 120 s warmup, 180 s measured duration, and 60 s cooldown. Table 2 lists the baselines.")
add_section(doc, 1)
add_table(doc, ["Baseline", "Configured interval", "Workload", "Repeats", "Measured duration"], [
["L1", "5 s", "scheduled", "5", "180 s"],
["L2", "5 s", "scheduled", "5", "180 s"],
["L3", "10 s", "scheduled", "5", "180 s"],
["L4", "15 s", "scheduled", "5", "180 s"],
["L5", "30 s", "scheduled", "5", "180 s"],
], widths=[1.1, 1.5, 1.3, 1.1, 1.6], font_size=8)
add_caption(doc, "Table 2. Fixed-interval experimental baselines. The matrix does not include CCTO default or ablation cells.")
add_section(doc, 2)

doc.add_heading("4.3 Metrics", level=2)
add_body(doc, "For each run, the runner recorded expected and observed samples, missing and duplicate samples, VictoriaMetrics query latency percentiles, Docker volume storage delta, monitoring process overhead, event recall, event detection delay, and false-positive rate. Quality-validated runs are those whose run notes report quality_proxy_validated=true. Confidence intervals are normal-approximation 95% intervals over repeats within a baseline.")

doc.add_heading("4.4 Artifacts and reproducibility", level=2)
add_body(doc, "Primary artifacts are g2_validation_live.json, g2_live_validation_manifest.json, raw G2 run directories, bzero_g3_scheduled_180_plan.json, 25 G3 run_summary.json files, and the paper manifest generated with this document. Preregistration and protocol are stored under ccto-research/documentation/. Public repository and DOI fields must be added only after sanitization and author approval.")

doc.add_heading("5 Results", level=1)
doc.add_heading("5.1 G2 event-signal validation", level=2)
add_body(doc, "The G2 rerun passed. Table 3 reports dev and holdout aggregates. The fresh holdout achieved recall 1.0 and FPR 0.0 with two positive events and two negative windows.")
add_section(doc, 1)
add_table(doc, ["Split", "Runs", "Positive", "Detected", "Recall", "Negative", "FP", "FPR", "Result"], g2_rows, widths=[0.75, 0.6, 0.8, 0.8, 0.7, 0.8, 0.5, 0.6, 0.8], font_size=8)
add_caption(doc, "Table 3. Event-grounded signal validation from g2_validation_live.json.")
add_section(doc, 2)

doc.add_heading("5.2 Run integrity", level=2)
add_body(doc, f"All 25 G3 runs were INCLUDED, all storage measurements were VERIFIED, and all runs achieved event recall 1.0. Twenty-two runs had FPR 0.0 and were quality-validated. Three L5 runs had FPR 1.0 and are retained as measured runs but excluded from quality-aware delay interpretation: {', '.join(failure_runs)}.")

doc.add_heading("5.3 Sample completeness", level=2)
add_body(doc, f"Observed sample counts declined from {summary['L1']['observed'][0]:.1f} and {summary['L2']['observed'][0]:.1f} at 5 s to {summary['L3']['observed'][0]:.1f} at 10 s, {summary['L4']['observed'][0]:.1f} at 15 s, and {summary['L5']['observed'][0]:.1f} at 30 s. Missing samples were small in absolute terms and did not show a monotonic interval pattern.")
add_section(doc, 1)
add_figure(doc, fig_paths["samples"], 6.9)
add_caption(doc, "Fig. 4 Observed samples per 180 s run by baseline with 95% confidence intervals.")
add_figure(doc, fig_paths["delay"], 6.9)
add_caption(doc, "Fig. 5 Event-detection delay by interval for quality-validated runs with 95% confidence intervals.")
add_figure(doc, fig_paths["latency"], 6.9)
add_caption(doc, "Fig. 6 VictoriaMetrics query latency percentiles by baseline with 95% confidence intervals.")
add_figure(doc, fig_paths["storage"], 6.9)
add_caption(doc, "Fig. 7 Docker volume storage delta per run by baseline with 95% confidence intervals.")
add_section(doc, 2)

doc.add_heading("5.4 Query latency, storage, and failure modes", level=2)
add_body(doc, "Query p50 and p95 differences were small relative to their confidence intervals, so the evidence does not support a strong query-latency ordering. Storage deltas were verified but had wide intervals; no baseline can be claimed as storage-optimal. For quality-validated runs, detection delay increased with interval. The 30 s baseline also contained the three FPR failures, supporting a conservative interpretation that coarse intervals may retain scheduled event detection while still failing a zero-FPR validation rule.")

add_section(doc, 1)
add_table(doc, ["Baseline", "Interval", "n", "QV n", "Observed", "Missing", "p50 ms", "p95 ms", "Storage B", "Delay s"], g3_rows, widths=[0.6, 0.6, 0.35, 0.45, 0.9, 0.8, 0.8, 0.8, 1.25, 0.8], font_size=7)
add_caption(doc, "Table 4. Mean values with 95% confidence intervals from the 25 G3 run summaries. Delay is computed only from quality-validated runs.")
add_section(doc, 2)

doc.add_heading("6 Discussion", level=1)
doc.add_heading("6.1 Principal findings", level=2)
add_body(doc, "The main finding is methodological. A quality signal can pass a validation gate on a fresh holdout when its window is long enough for the cadence under test, but the same validation rule can still fail at a coarse interval when guard time and scrape phase are insufficient. The 30 s result is therefore a reliability warning rather than a general claim that 30 s collection is unusable.")
doc.add_heading("6.2 Implications for monitoring management", level=2)
add_body(doc, "For teams using pull-based monitoring, interval selection should be coupled to event duration and an explicit false-positive criterion. Sample volume alone is an inadequate quality measure. Query latency and storage deltas may be relatively noisy or overlapping, while detection delay and false-positive behavior expose more decision-relevant differences.")
doc.add_heading("6.3 Limitations", level=2)
add_body(doc, "The validation uses a synthetic workload signal emitted through a real textfile collector path and stored in VictoriaMetrics. It does not prove detection of arbitrary production anomalies. The study uses one local host, one target, one stack, and one event pattern. Five repeats per baseline provide descriptive intervals but limited power for formal tests. G2 validation used real-time local capture rather than a full VM-scraped holdout, although G3 raw samples confirm VM ingestion. The CPU-only aggregate remains excluded because the corrected CPU-rate holdout check failed.")

doc.add_heading("7 Conclusions and future work", level=1)
add_body(doc, "This paper presented a B-Zero framework for event-grounded quality validation and scrape-interval evaluation. The redesigned signal passed fresh-holdout validation. A 25-run fixed-interval study showed predictable sample-completeness and detection-delay trade-offs, small query-latency differences, noisy storage deltas, and a clear false-positive failure mode at 30 s in three of five runs. Future work should extend the protocol to VM-scraped holdouts, multiple hosts and targets, longer event taxonomies, and adaptive schedulers gated by the same evidence discipline.")

doc.add_heading("Declarations", level=1)
add_body(doc, "Author contributions: [to be completed by authors]. Funding: [to be completed by authors]. Data availability: all cited artifacts are currently local under ccto-research/results/; a public repository and DOI must be added after sanitization. Code availability: runner, workload, validation, and paper-generation scripts are local under ccto-research/scripts/ and ccto-research/experiment/. Competing interests: [to be declared by authors]. Ethics approval and consent to participate: Not applicable.")

doc.add_heading("References", level=1)
references = [
"1. Fodor G, Sonkoly B (2025) Adaptive Monitoring for Cloud-Native Microservices. IEEE/IFIP NOMS 2025. DOI: 10.1109/noms57970.2025.11073663",
"2. Marouf M, et al. (2025) Towards a Generic and Configurable Approach to Dynamic Monitoring Pace Scheduling. IEEE CloudCom 2025. DOI: 10.1109/cloudcom67567.2025.11331575",
"3. Cornacchia G, et al. (2026) Observability Is Eating Your Cores: Fine-Grained Analysis of Microservice Metrics with IPU-Hosted Sketches. USENIX NSDI 2026. https://www.usenix.org/conference/nsdi26/presentation/cornacchia",
"4. Xie Y, et al. (2025) TracePicker: Optimization-Based Trace Sampling for Microservice-Based Systems. FSE 2025 / PACMSE. DOI: 10.1145/3729351",
"5. Yaseen A, et al. (2021) Towards a Cost vs. Quality Sweet Spot for Monitoring Networks. ACM HotNets 2021. DOI: 10.1145/3484266.3487390",
"6. Grambow M, et al. (2022) Using Microbenchmark Suites to Detect Application Performance Changes. IEEE Transactions on Cloud Computing 2022. DOI: 10.1109/TCC.2022.3217947",
]
for reference in references:
    add_body(doc, reference)
add_body(doc, "Unverified OpenTelemetry, Grafana, and dedicated VictoriaMetrics references were omitted rather than cited without verification.")

doc.save(DOCX_OUT)

subprocess.run(["libreoffice", "--headless", "--convert-to", "pdf", "--outdir", str(REPORTS), str(DOCX_OUT)], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

outputs = [MD_OUT, DOCX_OUT, PDF_OUT] + list(fig_paths.values())
manifest = {
    "generated_at_utc": datetime.utcnow().isoformat() + "Z",
    "style_reference": "ccto-research/reports/cloud.pdf",
    "primary_experiments": ["EXP-BZERO-G2-LIVE-VALIDATION", "EXP-BZERO-G3-180"],
    "all_g3_runs_included": all_included,
    "all_g3_storage_verified": all_verified,
    "all_g3_recall_1": all_recall,
    "g2_pass": bool(g2["g2_pass"]),
    "quality_validated_runs": sum(1 for r in runs if r["quality_validated"]),
    "fpr_failure_runs": failure_runs,
    "outputs": {str(path.relative_to(ROOT)): {"sha256": sha256(path), "bytes": path.stat().st_size} for path in outputs},
}
MANIFEST_OUT.write_text(json.dumps(manifest, indent=2) + "\n")

print(json.dumps({
    "markdown": str(MD_OUT),
    "docx": str(DOCX_OUT),
    "pdf": str(PDF_OUT),
    "manifest": str(MANIFEST_OUT),
    "figures": [str(p) for p in fig_paths.values()],
    "g2_pass": g2["g2_pass"],
    "runs": len(runs),
    "quality_validated": manifest["quality_validated_runs"],
    "fpr_failure_runs": failure_runs,
}, indent=2))
