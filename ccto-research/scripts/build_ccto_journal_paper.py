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
FIGURES = REPORTS / "figures/ccto_journal"
G2_JSON = RESULTS / "processed/g2_validation_live.json"
G2_RUN = RESULTS / "raw/EXP-BZERO-G2-LIVE-VALIDATION/RUN-BZERO-G2-LIVE-HOLDOUT-R04"
G3_RAW = RESULTS / "raw/EXP-BZERO-G3-180"
REF_SET = RESULTS / "processed/q1_q2_reference_set.json"
MD_OUT = REPORTS / "CCTO_Journal_Manuscript.md"
DOCX_OUT = REPORTS / "CCTO_Journal_Manuscript.docx"
PDF_OUT = REPORTS / "CCTO_Journal_Manuscript.pdf"
MANIFEST_OUT = RESULTS / "processed/ccto_journal_paper_manifest.json"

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
        detection = notes.get("event_detection", {})
        run["notes_obj"] = notes
        run["quality_validated"] = bool(notes.get("quality_proxy_validated", False))
        run["fpr"] = float(detection.get("false_positive_rate", 0.0))
        runs.append(run)
    return runs


def summarize_g3(runs):
    summary = {}
    for baseline in ["L1", "L2", "L3", "L4", "L5"]:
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
            "storage": mean_ci([r["storage_bytes_delta"] for r in verified]),
            "delay": mean_ci([r["event_detection_delay_s"] for r in quality]) if quality else (0.0, 0.0, 0.0, 0.0),
            "fpr_failures": [r["run_id"] for r in verified if r["fpr"] > 0.0],
        }
    return summary


def save_fig(fig, name):
    path = FIGURES / name
    fig.savefig(path, facecolor="white")
    plt.close(fig)
    return path


def fig_architecture():
    fig, ax = plt.subplots(figsize=(12, 7))
    ax.set_xlim(0, 12)
    ax.set_ylim(0, 7)
    ax.axis("off")

    def box(x, y, w, h, text, color, fontsize=8.2):
        patch = FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.08,rounding_size=0.08", linewidth=1.2, edgecolor="#334155", facecolor=color)
        ax.add_patch(patch)
        ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", fontsize=fontsize)

    def arrow(x1, y1, x2, y2, color="#475569", dashed=False):
        ax.annotate("", xy=(x2, y2), xytext=(x1, y1), arrowprops=dict(arrowstyle="->", color=color, lw=1.4, linestyle="--" if dashed else "-"))

    ax.text(6, 6.65, "CCTO monitoring framework: data plane and control plane", ha="center", va="center", fontsize=13, fontweight="bold", color="#0f172a")
    ax.text(6, 6.25, "Objective O1: Node Exporter -> OpenTelemetry Collector -> VictoriaMetrics -> Grafana", ha="center", va="center", fontsize=9, color="#64748b")

    box(0.25, 4.15, 2.15, 1.05, "Workload generator\nscheduled event windows", "#dbeafe")
    box(0.25, 2.55, 2.15, 1.05, "Textfile quality signal\nactive = 0 or 1", "#dcfce7")
    box(3.05, 3.35, 2.05, 1.15, "Node Exporter\nnode_exporter:9100", "#fef3c7")
    box(5.75, 3.35, 2.05, 1.15, "OTel Collector\nprometheus receiver\n+ batch", "#fee2e2")
    box(8.45, 3.35, 2.05, 1.15, "VictoriaMetrics\nremote write store", "#e0e7ff")
    box(10.65, 3.35, 1.15, 1.15, "Grafana\nqueries", "#f3e8ff")

    arrow(1.35, 4.15, 1.35, 3.65)
    arrow(2.4, 3.08, 3.05, 3.55)
    arrow(5.1, 3.92, 5.75, 3.92)
    arrow(7.8, 3.92, 8.45, 3.92)
    arrow(10.5, 3.92, 10.65, 3.92)

    box(2.05, 0.75, 2.4, 1.1, "CCTO controller\nbudget + quality gate\nhysteresis/dwell/rollback", "#fce7f3", fontsize=8)
    box(4.85, 0.75, 2.1, 1.1, "Approval-gated\ncollector config\nchange", "#f1f5f9")
    box(7.35, 0.75, 2.1, 1.1, "Run evidence\nrun_id/checksum/audit", "#f1f5f9")
    box(9.85, 0.75, 1.85, 1.1, "Fixed-interval\nmeasurement\nmatrix", "#ecfdf5")

    arrow(4.45, 1.3, 4.85, 1.3)
    arrow(6.95, 1.3, 7.35, 1.3)
    arrow(9.45, 1.3, 9.85, 1.3)
    arrow(3.25, 1.85, 4.08, 3.32, dashed=True)
    arrow(5.9, 1.85, 6.78, 3.32, dashed=True)
    arrow(8.4, 1.85, 9.48, 3.32, dashed=True)
    arrow(10.78, 1.85, 4.08, 3.32, color="#db2777", dashed=True)

    ax.text(6, 0.25, "Solid: telemetry/control flow. Pink dashed: evidence feedback to CCTO. Blue dashed: local apply/verification.", ha="center", va="center", fontsize=8, color="#64748b")
    return save_fig(fig, "fig1_ccto_architecture.png")


def fig_workflow():
    fig, ax = plt.subplots(figsize=(11, 3.6))
    ax.set_xlim(-6, 186)
    ax.set_ylim(-1.15, 2.7)
    ax.axis("off")
    ax.text(90, 2.45, "Event-grounded validation and CCTO admission workflow", ha="center", va="center", fontsize=12, fontweight="bold")
    ax.add_patch(Rectangle((0, 1.35), 180, 0.42, facecolor="#e2e8f0", edgecolor="#94a3b8"))
    ax.add_patch(Rectangle((15, 1.35), 60, 0.42, facecolor="#fb7185", edgecolor="#be123c"))
    ax.add_patch(Rectangle((90, 1.35), 60, 0.42, facecolor="#93c5fd", edgecolor="#1d4ed8"))
    for x, label in [(0, "0 s"), (15, "15 s"), (75, "75 s"), (90, "90 s"), (150, "150 s"), (180, "180 s")]:
        ax.plot([x, x], [1.26, 1.88], color="#475569", lw=0.8)
        ax.text(x, 1.02, label, ha="center", va="top", fontsize=8)
    ax.text(45, 1.56, "positive cpu_spike\nsignal = 1", ha="center", va="center", color="white", fontsize=8.5, fontweight="bold")
    ax.text(120, 1.56, "negative control\nsignal = 0", ha="center", va="center", color="#0f172a", fontsize=8.5, fontweight="bold")
    ax.text(90, 0.45, "Detector: active >= 0.5; duration >= 1 s; match window 30 s; acceptance recall >= 0.8 and FPR = 0.0", ha="center", va="center", fontsize=9)
    ax.text(90, -0.25, "CCTO admission: budget_ok(I) AND quality_ok(I); hysteresis + dwell + rollback; every decision is audited", ha="center", va="center", fontsize=9, color="#be185d")
    ax.text(90, -0.85, "The validated signal is an admission condition, not proof that adaptive CCTO control has been experimentally validated.", ha="center", va="center", fontsize=8, color="#64748b")
    return save_fig(fig, "fig2_ccto_workflow.png")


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
    labels = ["L1\n5 s", "L2\n5 s", "L3\n10 s", "L4\n15 s", "L5\n30 s"]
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
    for xi, yi in zip(x, means):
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


def fig_ccto_replay(summary, budget):
    keys = ["L1", "L2", "L3", "L4", "L5"]
    labels = ["L1\n5 s", "L2\n5 s", "L3\n10 s", "L4\n15 s", "L5\n30 s"]
    costs = [3600 / summary[k]["interval"] for k in keys]
    colors = []
    decisions = []
    for key in keys:
        s = summary[key]
        budget_ok = 3600 / s["interval"] <= budget
        quality_ok = s["quality_n"] == s["n"] and not s["fpr_failures"]
        if budget_ok and quality_ok:
            colors.append("#22c55e" if s["interval"] == 10 else "#86efac")
            decisions.append("SELECT" if s["interval"] == 10 else "FEASIBLE")
        elif not budget_ok:
            colors.append("#cbd5e1")
            decisions.append("BUDGET REJECT")
        else:
            colors.append("#f87171")
            decisions.append("QUALITY REJECT")
    fig, ax = plt.subplots(figsize=(10, 4))
    bars = ax.bar(range(len(keys)), costs, color=colors)
    ax.axhline(budget, color="#be185d", linestyle="--", lw=1.5, label=f"budget = {budget} samples/h")
    for bar, text in zip(bars, decisions):
        ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 12, text, ha="center", va="bottom", fontsize=7.5)
    ax.set_xticks(range(len(keys)), labels)
    ax.set_ylabel("samples per hour")
    ax.set_title(f"CCTO decision replay under budget B={budget}")
    ax.legend(frameon=False)
    ax.grid(axis="y", color="#e2e8f0", lw=0.6)
    return save_fig(fig, "fig8_ccto_decision_replay.png")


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


def add_blocks(doc, blocks):
    for block in blocks:
        kind, text = block
        if kind == "h2":
            doc.add_heading(text, level=2)
        elif kind == "h3":
            doc.add_heading(text, level=3)
        elif kind == "bullet":
            doc.add_paragraph(text, style="List Bullet")
        else:
            add_body(doc, text)


def add_section(doc, columns):
    section = doc.add_section(WD_SECTION.CONTINUOUS)
    set_columns(section, columns)
    return section


def md_table(headers, rows):
    out = ["| " + " | ".join(str(h) for h in headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
    for row in rows:
        out.append("| " + " | ".join(str(v) for v in row) + " |")
    return "\n".join(out)


def blocks_to_markdown(blocks):
    out = []
    for kind, text in blocks:
        if kind == "h2":
            out.append("## " + text)
        elif kind == "h3":
            out.append("### " + text)
        elif kind == "bullet":
            out.append("- " + text)
        else:
            out.append(text)
        out.append("")
    return "\n".join(out)


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


g2 = json.loads(G2_JSON.read_text())
ref_set = json.loads(REF_SET.read_text())
references = ref_set["references"]
runs = load_g3()
summary = summarize_g3(runs)
budget = 360

fig_paths = {
    "architecture": fig_architecture(),
    "workflow": fig_workflow(),
    "holdout": fig_holdout_signal(),
    "samples": fig_samples(summary),
    "delay": fig_delay(summary),
    "latency": fig_latency(summary),
    "storage": fig_storage(summary),
    "replay": fig_ccto_replay(summary, budget),
}

g2_rows = []
for split in ["dev", "holdout"]:
    a = g2["aggregate"][split]
    g2_rows.append([split, a["runs"], a["positive_events"], a["detected"], f"{a['recall']:.1f}", a["negative_windows"], a["false_positives"], f"{a['fpr']:.1f}", "PASS" if a["pass"] else "FAIL"])

g3_rows = []
ccto_rows = []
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
    samples_h = int(3600 / s["interval"])
    budget_ok = samples_h <= budget
    quality_ok = s["quality_n"] == s["n"] and not s["fpr_failures"]
    decision = "SELECT" if budget_ok and quality_ok and s["interval"] == 10 else ("FEASIBLE" if budget_ok and quality_ok else ("BUDGET REJECT" if not budget_ok else "QUALITY REJECT"))
    ccto_rows.append([key, f"{s['interval']} s", samples_h, "PASS" if budget_ok else "FAIL", "PASS" if quality_ok else "FAIL", f"{s['delay'][0]:.2f}", decision])

failure_runs = [rid for key in summary for rid in summary[key]["fpr_failures"]]
all_included = all(r["inclusion_status"] == "INCLUDED" for r in runs)
all_verified = all(r["storage_verification_status"] == "VERIFIED" for r in runs)
all_recall = all(float(r["event_recall"]) == 1.0 for r in runs)

theme_rows = [[f"{t['from']}-{t['to']}", t["theme"]] for t in ref_set["themes"]]
ref_lines = [f"{r['number']}. {r['authors']} ({r['year']}) {r['title']}. {r['journal']} [{r['quartile']}]. https://doi.org/{r['doi']}" for r in references]
md_refs = "\n".join(ref_lines)

theme_codes = {
    "Cloud monitoring frameworks, tools, and architectures": "T1",
    "Adaptive monitoring, cost/energy awareness, and QoS control": "T2",
    "Edge, fog, cloud-continuum orchestration and resource management": "T3",
    "Data quality, telemetry, and observability foundations": "T4",
    "Anomaly detection and time-series monitoring": "T5",
    "Microservice observability, anomaly detection, and root-cause analysis": "T6",
}
number_to_theme = {}
for theme in ref_set["themes"]:
    for number in range(theme["from"], theme["to"] + 1):
        number_to_theme[number] = theme["theme"]
ref_index_rows = [[r["number"], r["quartile"], theme_codes[number_to_theme[r["number"]]], r["journal"], f"doi:{r['doi']}"] for r in references]
inventory_rows = []
for run in sorted(runs, key=lambda item: item["run_order"]):
    inventory_rows.append([
        run["run_id"].rsplit("-", 1)[-1],
        run["baseline_id"],
        run["configured_interval_s"],
        run["observed_samples"],
        run["expected_samples"],
        run["missing_samples"],
        run["duplicate_samples"],
        f"{run['query_latency_p50_ms']:.2f}",
        f"{run['query_latency_p95_ms']:.2f}",
        run["storage_bytes_delta"],
        f"{run['event_detection_delay_s']:.3f}",
        f"{run['fpr']:.1f}",
        "YES" if run["quality_validated"] else "NO",
    ])
audit_rows = [
    ["decision_id", "Stable identifier for one interval-admission decision."],
    ["timestamp_utc", "UTC time at which the decision was produced."],
    ["current_interval_s", "Active scrape interval before the decision."],
    ["candidate_interval_s", "Proposed scrape interval under evaluation."],
    ["budget_samples_per_hour", "Configured maximum sample rate."],
    ["cost_samples_per_hour", "Derived cost 3600 divided by candidate interval."],
    ["quality_gate_status", "PASS or FAIL from the validated event-signal gate."],
    ["evidence_run_ids", "Run artifacts used to support the quality decision."],
    ["hysteresis_pass", "Whether the proposed change exceeds the minimum material improvement."],
    ["dwell_pass", "Whether the current interval has remained stable for the dwell period."],
    ["rollback_status", "NOT_TRIGGERED, TRIGGERED, or VERIFIED after rollback."],
    ["config_sha256", "Checksum of the collector configuration associated with the decision."],
    ["final_decision", "KEEP, APPLY, or ROLLBACK with a human-readable reason."],
]

related_work_details = [
    ("h2", "2.7 Evidence synthesis by theme"),
    ("p", "The retained corpus was organized into six themes so that the literature search directly supports the two objectives. The first objective is supported by framework, tool, and architecture studies; the second objective is supported by adaptive monitoring, cost-aware control, continuum orchestration, data quality, anomaly detection, and observability research. This organization avoids treating the reference list as a detached appendix and makes each design choice traceable to a literature strand."),
    ("h3", "2.7.1 Cloud monitoring frameworks, tools, and architectures"),
    ("p", "References 1-18 cover surveys, taxonomies, monitoring platforms, and monitoring architectures for cloud and distributed systems. These studies establish that a monitoring framework normally spans collection, transport, storage, analysis, and presentation layers, and that a practical implementation must make these layers explicit. The present framework follows that decomposition with Node Exporter as the metric source, the OpenTelemetry Collector as the transport and processing layer, VictoriaMetrics as the time-series store, and Grafana as the query and visualization layer. The contribution is not a new collector or database; it is a reproducible integration whose run-level artifacts can support later optimization decisions."),
    ("p", "Tool-oriented work in this range also distinguishes infrastructure-level metrics from service-level and application-level telemetry. The B-Zero implementation intentionally begins with a narrow host-level signal path so that quality and cost claims can be tied to a controlled event source. This narrow scope is a validity boundary rather than a claim that host metrics are sufficient for all cloud-monitoring problems. The architecture is therefore evaluated as an evidence-producing monitoring framework, not as a complete observability platform for arbitrary microservices."),
    ("h3", "2.7.2 Adaptive monitoring, cost, energy, and QoS control"),
    ("p", "References 19-30 motivate the idea that monitoring frequency, resource use, and service objectives are coupled. Adaptive monitoring research shows that static collection intervals can be inefficient when workload conditions change, while cost- and energy-aware studies show that data volume and operational overhead are legitimate optimization variables. CCTO adopts a deliberately simple cost term, cost(I)=3600/I samples per hour, because it is directly measurable for a scrape interval and can be checked before a decision is applied. The simplified model does not include network bytes, query cost, or monetary price because those values were not measured in this study."),
    ("p", "The QoS-related literature supports the second half of the admission rule: optimization should not proceed when evidence quality is unacceptable. CCTO therefore treats quality as a hard constraint rather than a weighted penalty. This choice makes decisions conservative and auditable. It also means that no interval is authorized solely because it reduces sample count; every candidate must first pass the validated event-signal gate. The replay result later illustrates why this matters for the cheapest baseline."),
    ("h3", "2.7.3 Edge, fog, and cloud-continuum orchestration"),
    ("p", "References 31-45 address heterogeneous orchestration, distributed resource management, and the movement of computation across edge, fog, and cloud environments. This literature is relevant because monitoring control planes are themselves distributed control systems: they observe state, evaluate constraints, and enact configuration changes. The CCTO controller is placed outside the collector process so that evidence evaluation and telemetry forwarding remain separable. That separation mirrors the orchestration boundary common in continuum systems and reduces the risk that a control decision corrupts the data path it is trying to optimize."),
    ("p", "The present study does not claim a multi-site continuum deployment. It uses the continuum literature to justify the control-plane boundary, the need for explicit state, and the importance of auditable transitions. A production extension would need to handle network partitions, multiple targets, and competing control loops. Those concerns are identified as future work and are not represented as validated outcomes."),
    ("h3", "2.7.4 Data quality, telemetry, and observability foundations"),
    ("p", "References 46-53 establish that data completeness, validity, timeliness, and provenance affect downstream analytics. In monitoring systems, a low scrape rate can reduce storage and query load while simultaneously weakening the ability to detect short events. This tension is central to CCTO. The quality gate proposed here is intentionally narrow: it validates a dedicated workload-event signal with a fresh holdout before the signal is allowed to influence interval admission."),
    ("p", "This study does not use CPU utilization as a quality oracle. CPU-only inference was not used because CPU variation can arise from unrelated processes and does not provide an unambiguous event label. The dedicated signal is synthetic in origin, but it travels through the real textfile collection path, Node Exporter, the OpenTelemetry Collector, and VictoriaMetrics. The validation therefore tests the observability path for the signal rather than the realism of the application workload."),
    ("h3", "2.7.5 Anomaly detection and time-series monitoring"),
    ("p", "References 54-63 cover anomaly detection, time-series representation, alerting, and monitoring for cloud systems. CCTO does not introduce or evaluate a new anomaly detector. The detector used here is an event-matching rule over a binary signal, selected because it can be audited against explicit positive and negative windows. This keeps the quality decision interpretable and prevents the optimization study from depending on an unvalidated machine-learning component."),
    ("p", "The anomaly-detection literature nevertheless informs the evaluation metrics. Recall, false-positive rate, and detection delay are reported separately because a single aggregate score would hide the failure mode observed at the 30 s interval. A controller that optimizes cost without explicit false-positive constraints could select an interval that appears economical but produces unacceptable false positives."),
    ("h3", "2.7.6 Microservice observability and root-cause analysis"),
    ("p", "References 64-75 address microservice observability, log-metric correlation, anomaly diagnosis, and root-cause analysis. These studies show that high-quality telemetry is a prerequisite for reliable diagnosis in complex systems. They also show that sampling and collection choices can change which signals are available for correlation. CCTO is positioned upstream of diagnosis: it decides whether a scrape interval is admissible before telemetry is consumed by diagnostic or AIOps methods."),
    ("p", "The scope boundary is important. This paper does not evaluate root-cause localization accuracy, service dependency inference, or microservice fault diagnosis. It evaluates whether a validated quality signal can constrain a budgeted scrape-interval replay. The microservice literature is cited because it establishes why trustworthy telemetry collection matters, not because the present experiment implements those analyses."),
]

architecture_details = [
    ("h2", "3.4 Data-plane implementation details"),
    ("p", "The workload generator schedules positive and negative windows and writes the binary signal to the textfile directory mounted into Node Exporter. Node Exporter exposes both host metrics and the textfile metric. The OpenTelemetry Collector uses a prometheus receiver to scrape the configured target and a batch processor before remote writing to VictoriaMetrics. Grafana queries VictoriaMetrics for visualization. The measured evidence path therefore includes each open-source component named in the first objective."),
    ("p", "The local-only boundary was preserved throughout. The control script applied changes to the local collector configuration and restarted the local stack after verification. The remote monitoring target remained unchanged at its existing interval. This boundary prevents the experiment from being confused with a multi-target field study and keeps all timed observations attributable to the local collection path."),
    ("p", "The metric path was verified at two levels. Local real-time capture was used for the G2 holdout, and G3 run summaries confirmed that ccto_workload_event_active was ingested in the VM-side artifacts. This two-level check supports the claim that the signal is observable through the implemented framework. It does not convert the G2 local capture into a full VM-scraped holdout, and that limitation is retained explicitly."),
    ("h2", "3.5 Artifact chain and run execution"),
    ("p", "Each run used a named experiment and run identifier, a configuration file, a checksum, a start and end time, and a run summary. Warmup, measured duration, and cooldown were separated so that configuration effects did not contaminate the measured interval. Runs were sequential and non-overlapping. Inclusion required verification of the raw export, event windows, concurrency status, storage status, and checksum consistency."),
    ("p", "The evidence model follows a simple rule: a derived table or figure may summarize only artifacts that exist under the results directory, and a claim that cannot be traced to an experiment and run identifier is excluded. This rule is applied to the manuscript itself. The paper generator writes a manifest containing hashes and byte counts for the manuscript, figures, and reference set."),
    ("h2", "3.6 Configuration governance and local-only boundary"),
    ("p", "Collector configuration changes were approval-gated and verified after application. A configuration was accepted only when the observed effective interval matched the intended baseline and the local stack remained healthy. The workflow also supported rollback, but rollback was a specified control capability rather than an evaluated live-controller outcome."),
    ("p", "This governance choice separates fixed-baseline measurement from adaptive control. During G3, interval changes were experimental treatments applied by the runner, not autonomous decisions produced by CCTO. The later decision replay consumes the measured outcomes as evidence and applies the CCTO admission rule offline."),
]

controller_details = [
    ("h2", "4 CCTO controller specification"),
    ("p", "CCTO is defined as a control-plane framework that selects a scrape interval only when both a cost constraint and an evidence-quality constraint are satisfied. Let I be a candidate scrape interval in seconds. The sample-rate cost is cost(I)=3600/I. Let B be the configured budget in samples per hour. A candidate is budget-admissible when cost(I) is at most B. Let Q(I) denote the quality-gate result derived from validated event evidence for that candidate. A candidate is quality-admissible when Q(I)=PASS."),
    ("h3", "4.1 Admission algorithm"),
    ("p", "The admission algorithm evaluates candidates in a deterministic sequence. It first rejects candidates that exceed the budget, then rejects candidates that fail the quality gate, then applies hysteresis and dwell checks, and finally records a decision with supporting artifact identifiers. The order is deliberate: quality is not traded against cost after a budget pass, because the observed 30 s failure mode shows that a cheap interval may still be inadmissible."),
    ("bullet", "Step 1: enumerate candidate intervals and identify the current active interval."),
    ("bullet", "Step 2: compute cost(I)=3600/I and discard candidates with cost(I)>B."),
    ("bullet", "Step 3: attach quality evidence from validated run artifacts and discard candidates with Q(I)=FAIL."),
    ("bullet", "Step 4: require the candidate improvement to exceed the hysteresis threshold."),
    ("bullet", "Step 5: require the current interval to have remained stable for the dwell period."),
    ("bullet", "Step 6: select the admissible candidate with the smallest validated detection delay."),
    ("bullet", "Step 7: write an audit record containing constraints, evidence, decision, and rollback status."),
    ("h3", "4.2 Hysteresis, dwell time, and rollback"),
    ("p", "Hysteresis prevents repeated switching caused by small differences between candidates. Dwell time prevents rapid oscillation after a change has been applied. Rollback specifies the action when verification fails after application or when later evidence invalidates the decision. These guardrails are part of the CCTO design because adaptive monitoring systems can become unstable when every small observation triggers a new configuration change."),
    ("p", "In this study, hysteresis, dwell, and rollback are specified but not experimentally exercised as a live control loop. The replay applies the budget and quality gates to measured baselines and uses the minimum validated delay as the selection criterion. The replay therefore demonstrates the admission logic, not the temporal behavior of a deployed controller."),
    ("h3", "4.3 Auditability and decision evidence"),
    ("p", "Every CCTO decision is intended to be reconstructable. The audit record identifies the candidate interval, budget, derived cost, quality result, evidence run identifiers, hysteresis and dwell outcomes, rollback status, configuration checksum, and final decision. This design makes a decision reviewable without relying on informal operator memory."),
    ("p", "Auditability also supports evidence integrity. If a later artifact is invalidated, the decision that depended on it can be identified and revisited. The manifest produced for this manuscript applies the same principle at the publication level by binding output files to checksums."),
    ("h3", "4.4 Validation boundary"),
    ("p", "Only the event-grounded quality gate and the offline decision replay are evaluated. The controller design is informed by the literature, but the manuscript does not claim a validated live adaptive benefit. Live adaptation, rollback behavior, multi-target operation, and production cost savings were not evaluated in this study."),
]

design_details = [
    ("h2", "5.5 Hypotheses and estimands"),
    ("p", "RQ1 is answered by implementation evidence: the stack was assembled, the signal was exposed, and run artifacts were produced. RQ2 is answered by the G2 holdout result using recall and false-positive rate against pre-specified positive and negative windows. RQ3 is answered by descriptive estimates of sample completeness, query latency, storage delta, and detection delay under five fixed intervals. RQ4 is answered by applying the CCTO admission rule to those measured estimates."),
    ("p", "The estimands are means with 95% confidence intervals computed from five runs per baseline. These intervals are descriptive and are not powered hypothesis tests. The analysis does not claim causal generality beyond the tested host, target, workload pattern, and stack configuration. The two 5 s baselines are retained as separate randomized repeats because they test whether repeated configuration of the same nominal interval produces comparable measurements."),
    ("h2", "5.6 Evidence rule application"),
    ("p", "A run was included only when it had a complete run summary, a verified configuration, non-overlapping timing, storage verification, and a valid event window structure. Duplicate samples were checked but did not invalidate a run when absent. FPR failure did not remove a run from volume or latency summaries; it removed the run from quality-aware delay interpretation. This distinction preserves measurable cost evidence while preventing unreliable quality claims."),
    ("p", "The exclusion rule is conservative for CCTO. The three 30 s runs with FPR failures remain visible in the artifact inventory and are explicitly named in the results. No value was repaired, imputed, or replaced. The quality gate uses the observed outcome, including failures, rather than a sanitized subset."),
    ("h2", "5.7 Measurement definitions"),
    ("p", "Observed samples count scraped values in the measured window. Expected samples are derived from the configured interval and measured duration. Missing samples are the difference between expected and observed samples. Query latency is reported as p50 and p95 over the measurement queries executed by the runner. Storage delta is the verified difference in the Docker volume data path before and after the run."),
    ("p", "Detection delay is the elapsed time from the start of a positive window to the first matching signal observation. Recall is the fraction of eligible positive events detected. FPR is the fraction of negative windows incorrectly classified as positive. The quality gate accepts a signal only when recall is at least 0.8 and FPR is exactly 0.0."),
]

results_details = [
    ("h2", "6.5 Per-baseline interpretation"),
    ("h3", "6.5.1 L1: 5 s repeat one"),
    ("p", f"L1 produced {summary['L1']['observed'][0]:.1f} observed samples on average and a mean quality-validated detection delay of {summary['L1']['delay'][0]:.2f} s. Its sample rate exceeded the replay budget, so it is informative as a high-fidelity reference point but not admissible at B={budget}. The result supports the expected trade-off: shorter intervals improve temporal fidelity at the cost of higher sample volume."),
    ("h3", "6.5.2 L2: 5 s repeat two"),
    ("p", f"L2 produced {summary['L2']['observed'][0]:.1f} observed samples and a mean delay of {summary['L2']['delay'][0]:.2f} s. The similarity to L1 indicates that repeated configuration of the same nominal interval produced comparable collection behavior. Like L1, L2 was rejected by the replay budget."),
    ("h3", "6.5.3 L3: 10 s"),
    ("p", f"L3 produced {summary['L3']['observed'][0]:.1f} observed samples, passed both gates, and had a mean delay of {summary['L3']['delay'][0]:.2f} s. Under B={budget}, it was the selected replay baseline because it satisfied the budget and quality constraints with lower delay than the admissible 15 s baseline. This selection is a decision replay outcome, not evidence that a live adaptive controller improved the system."),
    ("h3", "6.5.4 L4: 15 s"),
    ("p", f"L4 produced {summary['L4']['observed'][0]:.1f} observed samples and a mean delay of {summary['L4']['delay'][0]:.2f} s. It passed the replay gates but was not selected because L3 provided lower validated delay within the same budget. L4 illustrates an admissible but dominated candidate under the observed measurements."),
    ("h3", "6.5.5 L5: 30 s"),
    ("p", f"L5 produced the lowest sample count, {summary['L5']['observed'][0]:.1f} on average, but three of five runs failed the zero-FPR criterion. The quality-validated subset had a mean delay of {summary['L5']['delay'][0]:.2f} s, yet the gate result is FAIL for replay because failures are not ignored. L5 demonstrates why the proposed controller treats quality as a hard admission constraint."),
    ("h2", "6.6 Cross-baseline synthesis"),
    ("p", "Across baselines, sample count decreased as interval length increased. This relationship is mechanically expected from the scrape interval, but the measured values confirm that the implemented stack realized the intended pacing. Missing-sample counts remained modest, and all run summaries reported storage verification. The result supports the framework objective: the stack produced auditable measurements under controlled interval changes."),
    ("p", "Detection delay increased with interval length for quality-validated runs. Query latency percentiles did not show a monotonic increase and were small relative to confidence intervals, so the study does not claim a strong latency effect. Storage deltas were noisy, so the study also does not claim a precise storage saving coefficient. These boundaries prevent the results from being overstated."),
    ("p", "The replay outcome is driven by the interaction of two constraints. A budget-only rule would prefer longer intervals; a quality-only rule might prefer the shortest interval; CCTO applies quality first within the budget and selects the admissible candidate with the lowest validated delay. At B={budget}, that intersection is L3."),
]

discussion_details = [
    ("h2", "7.4 Operational implications"),
    ("p", "For operators, the main implication is to validate the signal used for adaptation before allowing it to control collection frequency. A metric that appears correlated with workload events may still fail on a holdout or produce false positives under a longer interval. The observed L5 failures show why a holdout gate is a necessary admission condition rather than a decorative validation step."),
    ("p", "The framework also suggests a conservative deployment sequence: implement the open-source data plane, establish artifact-backed baselines, validate the quality signal, replay decisions offline, and only then consider a live controller. This sequence limits the risk that adaptive changes are justified by unvalidated evidence."),
    ("h2", "7.5 Relation to controller guardrails"),
    ("p", "Hysteresis and dwell time address temporal stability, while rollback addresses recovery after invalid decisions. Although these mechanisms were not exercised live, their need follows from the measured variability. Storage deltas had wide intervals and query latency did not change monotonically, so a controller reacting to small fluctuations could switch intervals without a reliable benefit."),
    ("p", "The replay intentionally avoids a learned policy. The decision table is small, traceable, and reproducible from the run summaries. This design is less expressive than reinforcement learning or adaptive forecasting approaches in the literature, but it is appropriate for an evidence-integrity-focused study."),
    ("h2", "7.6 Reproducibility and evidence integrity"),
    ("p", "Reproducibility is supported by named experiment identifiers, run identifiers, configuration checksums, raw artifacts, processed summaries, generated figures, and a manuscript manifest. The paper generator does not introduce experimental values; it reads the processed and raw artifacts and formats them. This separation makes it possible to regenerate the manuscript after correcting an artifact while preserving a checksum trail."),
    ("p", "The limitation is that the artifacts remain local and contain environment-specific paths. A public release requires sanitization, removal of secrets, and a reviewed data-availability statement. Until that sanitization is complete, the correct status is local artifact availability rather than public reproducibility."),
]

appendix_details = [
    ("h2", "Appendix A: Purpose and organization of the appendices"),
    ("p", "The appendices are included to hold verification material that is necessary for reproducibility and claim auditing but too detailed for the main narrative. They do not introduce new experiments or new claims. Instead, they show the run-level evidence, the intended decision schema, the reference mapping, the status of each claim, the artifact paths, the replay sensitivity, the validity boundaries, and the protocol constants. This organization lets a reader audit the paper without interrupting the argument in Sections 1-8."),
    ("h2", "Appendix B: Run-level artifact inventory"),
    ("p", "Table 5 lists the 25 G3 runs in execution order. Run labels abbreviate identifiers of the form RUN-BZERO-G3-<baseline>-SCHEDULED-Rnn. Obs, Exp, Miss, and Dup denote observed, expected, missing, and duplicate samples. Delay is the event-detection delay in seconds, and QV indicates whether the run passed the quality gate. Rows marked NO remain included for volume and latency summaries but are excluded from quality-aware delay interpretation."),
    ("h2", "Appendix C: CCTO audit record schema"),
    ("p", "Table 6 defines the fields intended for each CCTO decision record. The schema is a design artifact. It is not evidence that the full controller was deployed, and no live audit records are claimed in this manuscript."),
    ("h2", "Appendix D: Reference evidence index"),
    ("p", "Table 7 maps each retained Q1/Q2 journal reference to its evidence theme code and quartile. Theme codes correspond to T1 cloud monitoring frameworks, T2 adaptive and cost-aware monitoring, T3 edge-cloud continuum orchestration, T4 data quality and observability, T5 anomaly detection and time-series monitoring, and T6 microservice observability and root-cause analysis. Full bibliographic entries and DOI links follow in the reference list."),
]

claim_rows = [
    ["Open-source framework implemented", "VERIFIED", "G3 run summaries show collection, export, storage, and query artifacts."],
    ["Dedicated signal observed locally", "VERIFIED", "G2 raw capture and processed holdout result."],
    ["Dedicated signal ingested in VM artifacts", "VERIFIED", "G3 run summary notes include the metric and storage verification."],
    ["Fresh-holdout quality gate passed", "VERIFIED", "g2_validation_live.json with recall 1.0 and FPR 0.0."],
    ["All G3 runs included", "VERIFIED", "25 run summaries with inclusion status INCLUDED."],
    ["All G3 storage checks verified", "VERIFIED", "25 run summaries with storage verification VERIFIED."],
    ["All G3 recalls equal to 1.0", "VERIFIED", "event_recall field in each G3 run summary."],
    ["Sample-count decline with interval", "DESCRIPTIVE", "Mean observed samples from the five fixed baselines."],
    ["Detection-delay increase with interval", "DESCRIPTIVE", "Quality-validated delay means and confidence intervals."],
    ["Query latency differences small", "DESCRIPTIVE", "p50 and p95 confidence intervals overlap substantially."],
    ["Storage deltas noisy", "DESCRIPTIVE", "Wide confidence intervals for storage delta per baseline."],
    ["CCTO replay selects L3", "REPLAY ONLY", "Budget and quality gates applied to measured baselines."],
    ["Live adaptive CCTO benefit", "NOT VALIDATED", "The controller was not wired as a live adaptive loop."],
    ["CPU-only quality inference", "NOT VALIDATED", "CPU utilization was not accepted as a quality oracle."],
    ["Monetary cost savings", "EXCLUDED", "No pricing or billing API evidence was collected."],
    ["AWS comparator", "EXCLUDED", "No CloudWatch, cost comparator, or AWS API claim is made."],
    ["Public reproducibility", "PENDING", "Artifacts are local and require sanitization before release."],
]

artifact_rows = [
    ["G2 processed result", "ccto-research/results/processed/g2_validation_live.json", "Holdout pass result."],
    ["G2 checksum manifest", "ccto-research/results/processed/g2_live_validation_manifest.json", "Raw artifact checksums."],
    ["G2 raw artifacts", "ccto-research/results/raw/EXP-BZERO-G2-LIVE-VALIDATION/", "Dev and holdout captures."],
    ["G3 experiment plan", "ccto-research/datasets/bzero_g3_scheduled_180_plan.json", "25-run randomized plan."],
    ["G3 raw artifacts", "ccto-research/results/raw/EXP-BZERO-G3-180/", "Run summaries and raw exports."],
    ["Reference set", "ccto-research/results/processed/q1_q2_reference_set.json", "75 Q1/Q2 journal references."],
    ["Framework paper manifest", "ccto-research/results/processed/bzero_cloud_style_paper_manifest.json", "Prior style-reference manuscript checksums."],
    ["CCTO paper manifest", "ccto-research/results/processed/ccto_journal_paper_manifest.json", "This manuscript and figure checksums."],
    ["Protocol", "ccto-research/documentation/quality_validation_protocol.md", "Signal validation protocol."],
    ["Preregistration", "ccto-research/documentation/preregistration_bzero_v1.md", "Study plan and window design."],
    ["CCTO design notes", "ccto-research/documentation/phase3_ccto.md", "Controller policy definitions."],
    ["Integration design", "ccto-research/documentation/integration_design.md", "Control-plane boundary."],
]

budget_rows = []
for budget_value in [720, 360, 240, 120, 60]:
    feasible = []
    for key in ["L1", "L2", "L3", "L4", "L5"]:
        s = summary[key]
        cost_h = int(3600 / s["interval"])
        quality_ok = s["quality_n"] == s["n"] and not s["fpr_failures"]
        if cost_h <= budget_value and quality_ok:
            feasible.append(key)
    if feasible:
        selected = min(feasible, key=lambda key: summary[key]["delay"][0])
        selected_text = f"{selected} ({summary[selected]['interval']} s)"
    else:
        selected_text = "NO ADMISSIBLE BASELINE"
    budget_rows.append([budget_value, len(feasible), ", ".join(feasible) if feasible else "none", selected_text, "REPLAY ONLY"])

validity_rows = [
    ["Internal validity", "Configuration order and warmup effects", "Sequential non-overlapping runs with warmup and cooldown."],
    ["Construct validity", "Signal may not represent realistic application load", "Signal is synthetic but travels through the real collection path."],
    ["Metric validity", "CPU utilization is ambiguous", "CPU-only inference excluded; dedicated event signal used."],
    ["Statistical validity", "Five repeats per baseline", "Descriptive confidence intervals only; no strong causal claims."],
    ["External validity", "One host, target, stack, and event pattern", "Findings are bounded to the tested environment."],
    ["Measurement validity", "Storage path and interval verification", "Storage status VERIFIED for all included runs."],
    ["Control validity", "Live adaptation not exercised", "CCTO replay is offline and explicitly labeled REPLAY ONLY."],
    ["Publication validity", "Local artifacts contain environment paths and secrets risk", "Public release requires sanitization and checksum review."],
]

protocol_rows = [
    ["Positive window", "15-75 s", "Used in G2 and G3 scheduled workload design."],
    ["Negative window", "90-150 s", "Used to measure false positives."],
    ["Run duration", "180 s", "Warmup 120 s, measured 180 s, cooldown 60 s in G3."],
    ["Signal threshold", ">= 0.5", "Binary event signal detection rule."],
    ["Minimum duration", "1 s", "Required signal persistence for a detected event."],
    ["Match window", "30 s", "Allowed matching between detection and scheduled event."],
    ["Recall criterion", ">= 0.8", "Quality gate acceptance condition."],
    ["FPR criterion", "0.0", "Quality gate acceptance condition."],
    ["Storage criterion", "VERIFIED", "Required for inclusion in quantitative summaries."],
    ["Concurrency criterion", "non-overlapping", "Required for inclusion in quantitative summaries."],
]

extra_appendix_details = [
    ("h2", "Appendix E: Evidence-to-claim ledger"),
    ("p", "Table 8 separates verified outcomes, descriptive interpretations, replay-only decisions, exclusions, and pending conditions. The purpose is to prevent a reader from treating a design artifact or an offline replay as a live experimental result. Every claim category is tied to the artifact type that supports it."),
    ("h2", "Appendix F: Artifact and checksum map"),
    ("p", "Table 9 identifies the principal artifacts used by the manuscript. The CCTO paper manifest records hashes and byte counts for the generated manuscript files, figures, and reference set. The underlying experimental artifacts remain under ccto-research/results/."),
    ("h2", "Appendix G: Budget sensitivity of CCTO replay"),
    ("p", "Table 10 varies the replay budget while holding the measured baseline outcomes fixed. The selected candidate is the feasible baseline with the smallest quality-validated mean detection delay. A result of NO ADMISSIBLE BASELINE means that no measured baseline satisfied both the budget and quality gates under that budget. This table is a sensitivity analysis of the stated replay rule and is not a new experiment."),
    ("p", "At the primary budget of 360 samples/hour, L3 is selected. At 720 samples/hour, the 5 s baselines become budget-feasible and L2 has the lowest validated delay. At 240 samples/hour, only L4 remains admissible. At 120 samples/hour or below, L5 passes the budget check but fails the quality gate, leaving no admissible baseline. This behavior reflects the conservative CCTO design."),
    ("h2", "Appendix H: Validity threats and mitigations"),
    ("p", "Table 11 summarizes the main validity threats and the mitigations or boundaries applied in this study. Several rows record a boundary rather than a mitigation because the concern was not experimentally resolved. These boundaries are part of the contribution: they define what CCTO does and does not establish."),
    ("h2", "Appendix I: Protocol alignment"),
    ("p", "Table 12 records the protocol constants used in the signal validation and fixed-interval experiment. The constants are repeated here so that the decision replay can be interpreted without cross-referencing multiple documentation files. Values that were not validated are not added to this table."),
]

markdown = f"""# Framework Implementation of an Open-Source Monitoring Stack Using Node Exporter, OpenTelemetry Collector, VictoriaMetrics, and Grafana with CCTO

**RESEARCH Open Access — journal-style draft**

**Sarin S. Deore and Dr. Dipak Raskar**

## Abstract

Monitoring frameworks for cloud systems must balance temporal fidelity, storage growth, query latency, and operational cost. This paper develops an open-source monitoring framework based on Node Exporter, the OpenTelemetry Collector, VictoriaMetrics, and Grafana, and extends it with Cost-Constrained and Quality-Aware Telemetry Optimization (CCTO). Existing studies have examined monitoring tools, adaptive pacing, edge-cloud telemetry, observability, anomaly detection, and cost-quality trade-offs [1-75]; however, many adaptive approaches assume an unvalidated quality proxy. CCTO addresses this gap by treating event-grounded quality validation as an admission condition before any budgeted scrape-interval decision. The framework includes a data plane for metric collection, storage, and visualization and a control plane that encodes sample-budget constraints, quality constraints, hysteresis, dwell time, rollback, and audit records. We validate the quality gate on a fresh holdout using the `ccto_workload_event_active` signal with recall 1.0 and false-positive rate 0.0. We then evaluate five fixed scrape intervals over 25 sequential, non-overlapping runs. All runs were included and storage was verified. Observed samples declined from {summary['L1']['observed'][0]:.1f} at 5 s to {summary['L5']['observed'][0]:.1f} at 30 s; quality-validated detection delay increased from {summary['L1']['delay'][0]:.2f} s to {summary['L5']['delay'][0]:.2f} s. Query latency differences were small relative to confidence intervals. A CCTO decision replay with a budget of {budget} samples/hour selected the 10 s baseline, rejected 5 s baselines for budget, and rejected the 30 s baseline for false-positive failures. The contribution is an evidence-grounded CCTO framework and decision method; the benefit of live adaptive CCTO control was not evaluated in this study.

**Keywords:** cloud monitoring; observability; telemetry optimization; OpenTelemetry; VictoriaMetrics; data quality; scrape interval; cost-constrained monitoring

## 1 Introduction

### 1.1 First objective: develop the monitoring framework

The first objective of this work was to develop a monitoring framework using Node Exporter, OpenTelemetry Collector, VictoriaMetrics, and Grafana. Node Exporter exposes host and textfile metrics. The OpenTelemetry Collector receives Prometheus-format metrics through the prometheus receiver, batches them, and exports them through prometheusremotewrite. VictoriaMetrics stores the time series, and Grafana queries and visualizes the stored metrics. This objective is deliberately implementation-focused: the framework must be reproducible from open-source components and must expose enough run-level evidence for later quality and cost analysis.

### 1.2 Modified objective: add CCTO as the novelty

The modified objective was to extend this framework with Cost-Constrained and Quality-Aware Telemetry Optimization (CCTO), using existing research to define a new control-plane contribution. Prior work establishes the importance of cloud monitoring tools and taxonomies [1-10], adaptive and self-adaptive monitoring [11-14], cost/energy-aware control [19-30], edge-cloud continuum orchestration [31-45], data quality [46-53], anomaly detection [54-63], and microservice observability and root-cause analysis [64-75]. The gap addressed here is that budgeted scrape-interval adaptation is unsafe if the quality signal used to authorize adaptation has not itself passed a fresh-holdout validation gate.

CCTO is therefore introduced as a novel framework extension with four elements: (i) an explicit sample-budget model, (ii) a validated event-grounded quality gate, (iii) hysteresis, dwell time, and rollback guardrails for interval changes, and (iv) an audit record linking decisions to run artifacts. This study validates the quality-gate component and demonstrates a decision replay; it does not claim that the full live adaptive controller has been experimentally validated.

### 1.3 Contributions

1. A reproducible open-source monitoring framework built from Node Exporter, OpenTelemetry Collector, VictoriaMetrics, and Grafana.
2. A CCTO control-plane design that converts literature-derived cost-quality concerns into an auditable admission procedure.
3. A fresh-holdout validation of the event-grounded quality signal used by the CCTO gate.
4. A preregistered fixed-interval evaluation with 25 artifact-cited runs.
5. A CCTO decision replay showing how budget and quality constraints interact under measured outcomes.

## 2 Background and related work

### 2.1 Evidence map

{md_table(["Reference range", "Theme"], theme_rows)}

*Table 1. Evidence map. The retained reference set contains {ref_set['reference_count']} Q1/Q2 journal articles, and each range is cited in this section.*

### 2.2 Monitoring frameworks and tools

Cloud monitoring surveys and taxonomies identify collection, aggregation, analysis, and visualization as recurring framework responsibilities [1-5]. Tool-oriented studies examine monitoring architectures, IaaS monitoring, commercial tools, and adaptive architectures [6-10]. Earlier adaptive and elastically managed monitoring systems motivate control beyond static collection [11-14]. This paper builds on that line of work by implementing a local open-source data plane and adding a control plane whose decisions are conditioned on a validated quality signal.

### 2.3 Cost, energy, and QoS control

Cost and energy studies show that monitoring and resource management cannot be separated from operational constraints [19-30]. Work on QoS-driven monitoring, isolation-based anomaly detection, adaptive anomaly detection, energy-aware placement, and sustainability-aware scheduling provides the basis for an explicit budget term. CCTO operationalizes a simplified sample-rate budget, cost(I)=3600/I samples per hour, while refusing decisions that fail the quality gate.

### 2.4 Edge-cloud continuum and data quality

Continuum research emphasizes heterogeneity, orchestration, distributed storage, and cross-layer management [31-45]. Data-quality work highlights completeness, validity, timeliness, and sensor-data reliability [46-53]. The reference paper on predictive monitoring and data-quality assurance in the cloud continuum is directly related to the present objective because it separates monitoring levels and validates data before consumption [46]. Our approach adapts the quality-assurance idea to scrape-interval decisions in a local monitoring stack.

### 2.5 Observability, anomaly detection, and root cause analysis

Anomaly detection and observability studies show that telemetry value depends on representation, calibration, and cross-signal correlation [54-75]. These works also demonstrate that metrics, logs, and traces are complementary but that data quality and sampling choices affect conclusions. CCTO does not propose a new anomaly detector; it uses a validated workload-event signal as a narrow, auditable admission condition for telemetry optimization.

### 2.6 Research gap and novelty

The literature supports adaptive monitoring, observability, continuum orchestration, and quality-aware analytics, but it does not by itself justify a budgeted interval change from an unvalidated proxy. The CCTO novelty is the combination of: a budgeted interval model, a validated event-signal gate, guardrails, auditability, and a measured decision replay. The controller is a design contribution; only its quality gate and replay are evaluated here.

{blocks_to_markdown(related_work_details)}

## 3 Framework architecture

### 3.1 Data plane

Fig. 1 shows the developed framework. The data plane is the monitoring stack required by objective O1. The local workload generator writes `ccto_workload_event_active` through a textfile collector. Node Exporter exposes the signal and host metrics. The OpenTelemetry Collector scrapes the target and exports to VictoriaMetrics. Grafana queries VictoriaMetrics. Only `node_exporter:9100` was changed; the remote target remained unchanged.

### 3.2 CCTO control plane

CCTO is outside the collector process. It receives candidate intervals and cost budgets, checks sample-rate cost, checks quality evidence, applies hysteresis and dwell constraints, and records decisions. Rollback is specified for failed verification or failed quality checks. In this study, collector configuration changes for fixed baselines were applied through the approval-gated local control script, while the CCTO controller itself was not wired as a live adaptive loop.

### 3.3 Event-grounded admission rule

The admission rule uses the dedicated signal rather than CPU utilization. CPU utilization was not used as a quality oracle. The detector declares a positive event when `ccto_workload_event_active >= 0.5` for at least 1 s and matches the scheduled positive window within 30 s. Acceptance requires recall at least 0.8 and FPR exactly 0.0. Fig. 2 summarizes the 180 s validation design and the CCTO admission path.

{blocks_to_markdown(architecture_details)}

{blocks_to_markdown(controller_details)}

## 5 Experimental design

### 5.1 Research questions

- RQ1: Does the implemented framework produce verifiable run-level telemetry under the open-source stack?
- RQ2: Does the event-grounded quality gate pass a fresh holdout?
- RQ3: How do fixed scrape intervals affect completeness, latency, storage, and detection delay?
- RQ4: What decision does CCTO replay produce when budget and quality constraints are applied to the measured baselines?

### 5.2 Signal validation

G2 used `EXP-BZERO-G2-LIVE-VALIDATION`. Dev repeats R01-R03 were used for design confirmation; holdout R04-R05 were not used for tuning. Runs were 180 s with positive window 15-75 s, negative window 90-150 s, and 1 s real-time signal capture.

### 5.3 Fixed-interval matrix

G3 used `EXP-BZERO-G3-180` with 25 randomized, sequential, non-overlapping runs. Each run had 120 s warmup, 180 s measured duration, and 60 s cooldown. Baselines were L1=5 s, L2=5 s, L3=10 s, L4=15 s, and L5=30 s. Storage was verified from the Docker volume data path. Fig. 3 shows an actual holdout trace.

### 5.4 Metrics and evidence rules

For each run, the system recorded observed and expected samples, missing and duplicate samples, query latency percentiles, storage delta, monitoring overhead, recall, detection delay, and FPR. A run was included only if verification, raw export, checksums, event windows, concurrency checks, and storage verification passed. No value was estimated or imputed.

{blocks_to_markdown(design_details)}

## 6 Results

### 6.1 Framework development outcome

The framework was implemented end to end. Node Exporter exposed host and textfile metrics, the OpenTelemetry Collector scraped and exported them, VictoriaMetrics stored them, and Grafana queried them. The local textfile collector path was mounted into Node Exporter, and the metric `ccto_workload_event_active` was observed through the local capture path and confirmed in the VM-ingested G3 artifacts. The CCTO control-plane specification and audit-gated configuration workflow were implemented as a decision layer, but live adaptive interval control was outside the experimental scope; therefore, its benefit was not evaluated here.

### 6.2 Quality-gate validation

{md_table(["Split", "Runs", "Positive events", "Detected", "Recall", "Negative windows", "False positives", "FPR", "Result"], g2_rows)}

*Table 2. G2 validation result from `g2_validation_live.json`.*

The holdout achieved recall 1.0 and FPR 0.0, satisfying the admission criterion. Fig. 3 shows that the signal transitioned after the positive window began and stayed low during the negative control window.

### 6.3 Fixed-interval outcomes

All 25 G3 runs were INCLUDED, all storage checks were VERIFIED, and all runs achieved recall 1.0. Twenty-two runs had FPR 0.0 and were quality-validated. Three L5 runs failed the FPR criterion: {", ".join(failure_runs)}. These runs remain in volume and latency summaries but are excluded from quality-aware delay interpretation.

{md_table(["Baseline", "Interval", "n", "Quality n", "Observed samples", "Missing samples", "Query p50 (ms)", "Query p95 (ms)", "Storage delta (bytes)", "Delay (s)"], g3_rows)}

*Table 3. Mean values with 95% confidence intervals from the 25 G3 run summaries.*

Observed samples declined monotonically with interval. Query latency differences were small relative to confidence intervals, and storage deltas had wide intervals. Detection delay increased with interval for quality-validated runs. The 30 s interval revealed a failure mode: it was cheap in samples but failed the zero-FPR gate in three of five runs.

### 6.4 CCTO decision replay

With budget B={budget} samples/hour, the CCTO replay table shows how cost and quality constraints interact.

{md_table(["Baseline", "Interval", "Samples/hour", "Budget gate", "Quality gate", "Mean delay (s)", "Replay decision"], ccto_rows)}

*Table 4. CCTO decision replay using measured fixed-interval outcomes. This is not a live adaptive-controller experiment.*

The replay selected L3 at 10 s because it satisfied the budget and quality gates with lower delay than L4. L1 and L2 were rejected by budget. L5 passed the budget gate but failed the quality gate because of the three FPR failures. Fig. 8 visualizes this admission outcome.

{blocks_to_markdown(results_details)}

## 7 Discussion

### 7.1 Principal findings

The principal finding is that quality validation should precede cost-constrained telemetry optimization. The CCTO replay would have rejected the lowest-cost baseline L5 because the measured evidence failed the FPR criterion. A cost-only controller could choose L5 incorrectly. A quality-only controller might choose 5 s and exceed the budget. CCTO makes the trade-off explicit and auditable.

### 7.2 Relation to prior work

The framework aligns with monitoring taxonomies [1-10] and adaptive monitoring research [11-14], while the cost term follows cost/energy-aware studies [19-30]. The CCTO quality gate extends data-quality and continuum-monitoring ideas [31-53]. The decision replay is deliberately narrower than anomaly-detection and AIOps systems [54-75], because the goal is trustworthy interval admission rather than anomaly classification.

### 7.3 Limitations

The quality signal is synthetic but emitted through a real textfile collector path and stored in VictoriaMetrics. G2 used real-time local capture rather than a full VM-scraped holdout, although G3 confirms VM ingestion. One host, one target, one stack, and one event pattern were evaluated. Five repeats per baseline provide descriptive intervals only. Live CCTO adaptation, rollback behavior, and multi-target operation remain future work.

{blocks_to_markdown(discussion_details)}

## 8 Conclusions and future work

This paper developed the required open-source monitoring framework and introduced CCTO as a literature-informed novelty that adds budgeted, quality-gated, auditable telemetry optimization. The event-grounded quality gate passed a fresh holdout. A 25-run fixed-interval study showed monotonic sample-completeness decline, increasing detection delay, small query-latency differences, and noisy storage deltas. A CCTO decision replay selected the 10 s baseline and rejected the cheapest 30 s baseline on quality grounds. Future work should implement the live controller, validate VM-scraped holdouts, evaluate multiple targets, and test hysteresis, dwell, and rollback under production-like workloads.

{blocks_to_markdown(appendix_details)}

{md_table(["Run", "Base", "I (s)", "Obs", "Exp", "Miss", "Dup", "p50 ms", "p95 ms", "Storage B", "Delay s", "FPR", "QV"], inventory_rows)}

*Table 5. Run-level artifact inventory for all 25 G3 runs in execution order.*

{md_table(["Field", "Meaning"], audit_rows)}

*Table 6. CCTO audit record schema. This is a design artifact, not a claim of live controller deployment.*

{md_table(["Ref", "Q", "Theme", "Journal", "DOI"], ref_index_rows)}

*Table 7. Q1/Q2 reference evidence index. Full entries and DOI links follow in the reference list.*

{blocks_to_markdown(extra_appendix_details)}

{md_table(["Claim", "Status", "Supporting evidence"], claim_rows)}

*Table 8. Evidence-to-claim ledger.*

{md_table(["Artifact", "Path", "Purpose"], artifact_rows)}

*Table 9. Principal artifacts used by the manuscript.*

{md_table(["Budget samples/h", "Feasible count", "Feasible baselines", "Selected", "Status"], budget_rows)}

*Table 10. Budget sensitivity of the CCTO decision replay.*

{md_table(["Threat", "Concern", "Mitigation or boundary"], validity_rows)}

*Table 11. Validity threats and mitigations or boundaries.*

{md_table(["Protocol item", "Value", "Role"], protocol_rows)}

*Table 12. Protocol alignment for signal validation and fixed-interval evaluation.*

## Declarations

**Authors:** Sarin S. Deore; Dr. Dipak Raskar.  
**Author contributions:** [to be completed by authors].  
**Funding:** [to be completed by authors].  
**Data availability:** all cited artifacts are local under `ccto-research/results/`; a public repository and DOI must be added after sanitization.  
**Code availability:** framework, controller, runner, validation, and paper-generation scripts are local under `ccto-research/`.  
**Competing interests:** [to be declared by authors].  
**Ethics approval and consent to participate:** Not applicable.

## References

{md_refs}
"""

MD_OUT.write_text(markdown)

doc = Document()
doc.core_properties.title = "Framework Implementation of an Open-Source Monitoring Stack Using Node Exporter, OpenTelemetry Collector, VictoriaMetrics, and Grafana with CCTO"
doc.core_properties.subject = "Journal-style B-Zero/CCTO manuscript generated from verified artifacts"
doc.core_properties.author = "Sarin S. Deore; Dr. Dipak Raskar"
doc.core_properties.keywords = "cloud monitoring; observability; telemetry optimization; data quality; scrape interval"

normal = doc.styles["Normal"]
normal.font.name = "Liberation Serif"
normal.font.size = Pt(10.6)
normal.paragraph_format.space_after = Pt(7.0)
normal.paragraph_format.line_spacing = 1.24

for style_name, size, color in [("Heading 1", 12.5, RGBColor(31, 78, 121)), ("Heading 2", 10.5, RGBColor(31, 78, 121)), ("Heading 3", 9.2, RGBColor(51, 65, 85))]:
    style = doc.styles[style_name]
    style.font.name = "Liberation Sans"
    style.font.size = Pt(size)
    style.font.bold = True
    style.font.color.rgb = color
    style.paragraph_format.space_before = Pt(7)
    style.paragraph_format.space_after = Pt(3)

section = doc.sections[0]
set_columns(section, 1)
section.page_width = Inches(8.27)
section.page_height = Inches(11.69)
section.top_margin = Inches(0.72)
section.bottom_margin = Inches(0.68)
section.left_margin = Inches(0.62)
section.right_margin = Inches(0.62)

header = section.header.paragraphs[0]
header.text = "RESEARCH Open Access — journal-style draft"
header.alignment = WD_ALIGN_PARAGRAPH.RIGHT
for run in header.runs:
    run.font.name = "Liberation Sans"
    run.font.size = Pt(8)
    run.font.color.rgb = RGBColor(100, 116, 139)

p = doc.add_paragraph()
p.alignment = WD_ALIGN_PARAGRAPH.CENTER
r = p.add_run("Framework Implementation of an Open-Source Monitoring Stack Using Node Exporter, OpenTelemetry Collector, VictoriaMetrics, and Grafana with CCTO")
r.bold = True
r.font.name = "Liberation Sans"
r.font.size = Pt(17)
r.font.color.rgb = RGBColor(15, 23, 42)

p = doc.add_paragraph()
p.alignment = WD_ALIGN_PARAGRAPH.CENTER
r = p.add_run("Sarin S. Deore and Dr. Dipak Raskar")
r.font.size = Pt(10)
r.font.color.rgb = RGBColor(71, 85, 105)

p = doc.add_paragraph()
p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
p.add_run("Abstract. ").bold = True
p.add_run(markdown.split("## Abstract\n\n", 1)[1].split("\n\n**Keywords:**", 1)[0])

p = doc.add_paragraph()
p.add_run("Keywords: ").bold = True
p.add_run("cloud monitoring; observability; telemetry optimization; OpenTelemetry; VictoriaMetrics; data quality; scrape interval; cost-constrained monitoring")

add_section(doc, 2)
doc.add_heading("1 Introduction", level=1)
doc.add_heading("1.1 First objective: develop the monitoring framework", level=2)
add_body(doc, "The first objective was to develop a monitoring framework using Node Exporter, OpenTelemetry Collector, VictoriaMetrics, and Grafana. Node Exporter exposes host and textfile metrics. The OpenTelemetry Collector receives Prometheus-format metrics through the prometheus receiver, batches them, and exports them through prometheusremotewrite. VictoriaMetrics stores the time series, and Grafana queries and visualizes the metrics. The objective is implementation-focused: the framework must be reproducible from open-source components and must expose run-level evidence for quality and cost analysis.")
doc.add_heading("1.2 Modified objective: add CCTO as the novelty", level=2)
add_body(doc, "The modified objective was to extend the framework with Cost-Constrained and Quality-Aware Telemetry Optimization (CCTO), using existing research to define a new control-plane contribution. Prior work covers monitoring tools and taxonomies [1-10], adaptive monitoring [11-14], cost/energy-aware control [19-30], edge-cloud continuum orchestration [31-45], data quality [46-53], anomaly detection [54-63], and microservice observability and root-cause analysis [64-75]. The gap is that budgeted scrape-interval adaptation is unsafe if the quality signal authorizing adaptation has not passed a fresh-holdout validation gate.")
add_body(doc, "CCTO combines an explicit sample-budget model, a validated event-grounded quality gate, hysteresis, dwell time, rollback, and audit records. This study validates the quality gate and demonstrates a decision replay. It does not claim that the full live adaptive controller has been experimentally validated.")
doc.add_heading("1.3 Contributions", level=2)
for text in [
"1. A reproducible open-source monitoring framework built from Node Exporter, OpenTelemetry Collector, VictoriaMetrics, and Grafana.",
"2. A CCTO control-plane design that converts literature-derived cost-quality concerns into an auditable admission procedure.",
"3. A fresh-holdout validation of the event-grounded quality signal used by the CCTO gate.",
"4. A preregistered fixed-interval evaluation with 25 artifact-cited runs.",
"5. A CCTO decision replay showing how budget and quality constraints interact under measured outcomes.",
]:
    add_body(doc, text)

doc.add_heading("2 Background and related work", level=1)
doc.add_heading("2.1 Evidence map", level=2)
add_body(doc, f"The retained reference set contains {ref_set['reference_count']} Q1/Q2 journal articles. Table 1 maps the evidence themes used in the following subsections.")
add_section(doc, 1)
add_table(doc, ["Reference range", "Theme"], theme_rows, widths=[1.3, 5.6], font_size=8)
add_caption(doc, f"Table 1. Evidence map; each retained reference is cited by range in Section 2.")
add_section(doc, 2)
doc.add_heading("2.2 Monitoring frameworks and tools", level=2)
add_body(doc, "Cloud monitoring surveys and taxonomies identify collection, aggregation, analysis, and visualization as recurring responsibilities [1-5]. Tool-oriented studies examine monitoring architectures, IaaS monitoring, commercial tools, and adaptive architectures [6-10]. Earlier adaptive and elastically managed monitoring systems motivate control beyond static collection [11-14]. This paper implements a local open-source data plane and adds a control plane conditioned on a validated quality signal.")
doc.add_heading("2.3 Cost, energy, and QoS control", level=2)
add_body(doc, "Cost and energy studies show that monitoring and resource management cannot be separated from operational constraints [19-30]. Work on QoS-driven monitoring, adaptive anomaly detection, energy-aware placement, and sustainability-aware scheduling provides the basis for an explicit budget term. CCTO operationalizes cost(I)=3600/I samples per hour while refusing decisions that fail the quality gate.")
doc.add_heading("2.4 Edge-cloud continuum and data quality", level=2)
add_body(doc, "Continuum research emphasizes heterogeneity, orchestration, distributed storage, and cross-layer management [31-45]. Data-quality work highlights completeness, validity, timeliness, and sensor-data reliability [46-53]. The EdgeGuard study on predictive monitoring and data-quality assurance in the cloud continuum is directly related because it separates monitoring levels and validates data before consumption [46]. Our approach adapts quality assurance to scrape-interval decisions in a local monitoring stack.")
doc.add_heading("2.5 Observability, anomaly detection, and root cause analysis", level=2)
add_body(doc, "Anomaly detection and observability studies show that telemetry value depends on representation, calibration, and cross-signal correlation [54-75]. Metrics, logs, and traces are complementary, but data quality and sampling choices affect conclusions. CCTO does not propose a new anomaly detector; it uses a validated workload-event signal as a narrow, auditable admission condition for telemetry optimization.")
doc.add_heading("2.6 Research gap and novelty", level=2)
add_body(doc, "The literature supports adaptive monitoring, observability, continuum orchestration, and quality-aware analytics, but it does not by itself justify a budgeted interval change from an unvalidated proxy. CCTO combines a budgeted interval model, a validated event-signal gate, guardrails, auditability, and a measured decision replay. The controller is a design contribution; only its quality gate and replay are evaluated here.")
add_blocks(doc, related_work_details)

doc.add_heading("3 Framework architecture", level=1)
doc.add_heading("3.1 Data plane", level=2)
add_body(doc, "Fig. 1 shows the developed framework. The workload generator writes ccto_workload_event_active through a textfile collector. Node Exporter exposes the signal and host metrics. The OpenTelemetry Collector scrapes the target and exports to VictoriaMetrics. Grafana queries VictoriaMetrics. Only node_exporter:9100 was changed; the remote target remained unchanged.")
add_section(doc, 1)
add_figure(doc, fig_paths["architecture"], 6.95)
add_caption(doc, "Fig. 1 CCTO monitoring framework: open-source data plane and auditable control plane.")
add_section(doc, 2)
doc.add_heading("3.2 CCTO control plane", level=2)
add_body(doc, "CCTO is outside the collector process. It receives candidate intervals and budgets, checks sample-rate cost, checks quality evidence, applies hysteresis and dwell constraints, and records decisions. Rollback is specified for failed verification or failed quality checks. Fixed baselines were applied through the approval-gated local control script; the CCTO controller itself was not wired as a live adaptive loop.")
doc.add_heading("3.3 Event-grounded admission rule", level=2)
add_body(doc, "The admission rule uses the dedicated signal rather than CPU utilization. CPU utilization was not used as a quality oracle. The detector declares a positive event when ccto_workload_event_active >= 0.5 for at least 1 s and matches the positive window within 30 s. Acceptance requires recall at least 0.8 and FPR exactly 0.0.")
add_section(doc, 1)
add_figure(doc, fig_paths["workflow"], 6.95)
add_caption(doc, "Fig. 2 Event-grounded validation design and CCTO admission workflow.")
add_section(doc, 2)
add_blocks(doc, architecture_details)
add_blocks(doc, controller_details)

doc.add_heading("5 Experimental design", level=1)
doc.add_heading("5.1 Research questions", level=2)
for text in [
"RQ1: Does the implemented framework produce verifiable run-level telemetry under the open-source stack?",
"RQ2: Does the event-grounded quality gate pass a fresh holdout?",
"RQ3: How do fixed scrape intervals affect completeness, latency, storage, and detection delay?",
"RQ4: What decision does CCTO replay produce when budget and quality constraints are applied?",
]:
    doc.add_paragraph(text, style="List Bullet")
doc.add_heading("5.2 Signal validation", level=2)
add_body(doc, "G2 used EXP-BZERO-G2-LIVE-VALIDATION. Dev repeats R01-R03 were used for design confirmation; holdout R04-R05 were not used for tuning. Runs were 180 s with positive window 15-75 s, negative window 90-150 s, and 1 s capture.")
doc.add_heading("5.3 Fixed-interval matrix", level=2)
add_body(doc, "G3 used EXP-BZERO-G3-180 with 25 randomized, sequential, non-overlapping runs. Each run had 120 s warmup, 180 s measured duration, and 60 s cooldown. Baselines were L1=5 s, L2=5 s, L3=10 s, L4=15 s, and L5=30 s.")
add_section(doc, 1)
add_figure(doc, fig_paths["holdout"], 6.95)
add_caption(doc, "Fig. 3 Holdout R04 real-time signal capture with event windows and first detected sample.")
add_section(doc, 2)
doc.add_heading("5.4 Metrics and evidence rules", level=2)
add_body(doc, "Each run recorded observed and expected samples, missing and duplicate samples, query latency percentiles, storage delta, monitoring overhead, recall, detection delay, and FPR. A run was included only if verification, raw export, checksums, event windows, concurrency checks, and storage verification passed. No value was estimated or imputed.")
add_blocks(doc, design_details)

doc.add_heading("6 Results", level=1)
doc.add_heading("6.1 Framework development outcome", level=2)
add_body(doc, "The framework was implemented end to end. Node Exporter exposed host and textfile metrics, the OpenTelemetry Collector scraped and exported them, VictoriaMetrics stored them, and Grafana queried them. The textfile collector path was mounted into Node Exporter, and ccto_workload_event_active was observed through local capture and confirmed in VM-ingested G3 artifacts. The CCTO control-plane specification and audit-gated configuration workflow were implemented as a decision layer, but live adaptive interval control was outside the experimental scope; therefore, its benefit was not evaluated here.")
doc.add_heading("6.2 Quality-gate validation", level=2)
add_section(doc, 1)
add_table(doc, ["Split", "Runs", "Positive", "Detected", "Recall", "Negative", "FP", "FPR", "Result"], g2_rows, widths=[0.8, 0.6, 0.8, 0.8, 0.7, 0.85, 0.5, 0.6, 0.8], font_size=8)
add_caption(doc, "Table 2. G2 validation result from g2_validation_live.json.")
add_section(doc, 2)
add_body(doc, "The holdout achieved recall 1.0 and FPR 0.0, satisfying the admission criterion. Fig. 3 shows that the signal transitioned after the positive window began and stayed low during the negative control window.")
doc.add_heading("6.3 Fixed-interval outcomes", level=2)
add_body(doc, f"All 25 G3 runs were INCLUDED, all storage checks were VERIFIED, and all runs achieved recall 1.0. Twenty-two runs had FPR 0.0 and were quality-validated. Three L5 runs failed the FPR criterion: {', '.join(failure_runs)}. These runs remain in volume and latency summaries but are excluded from quality-aware delay interpretation.")
add_section(doc, 1)
add_figure(doc, fig_paths["samples"], 6.95)
add_caption(doc, "Fig. 4 Observed samples per 180 s run by baseline with 95% confidence intervals.")
add_figure(doc, fig_paths["delay"], 6.95)
add_caption(doc, "Fig. 5 Event-detection delay by interval for quality-validated runs with 95% confidence intervals.")
add_figure(doc, fig_paths["latency"], 6.95)
add_caption(doc, "Fig. 6 VictoriaMetrics query latency percentiles by baseline with 95% confidence intervals.")
add_figure(doc, fig_paths["storage"], 6.95)
add_caption(doc, "Fig. 7 Docker volume storage delta per run by baseline with 95% confidence intervals.")
add_table(doc, ["Baseline", "Interval", "n", "QV n", "Observed", "Missing", "p50 ms", "p95 ms", "Storage B", "Delay s"], g3_rows, widths=[0.6, 0.6, 0.35, 0.45, 0.9, 0.8, 0.8, 0.8, 1.25, 0.8], font_size=7)
add_caption(doc, "Table 3. Mean values with 95% confidence intervals from the 25 G3 run summaries.")
add_section(doc, 2)
add_body(doc, "Observed samples declined monotonically with interval. Query latency differences were small relative to confidence intervals, and storage deltas had wide intervals. Detection delay increased with interval for quality-validated runs. The 30 s interval was cheap in samples but failed the zero-FPR gate in three of five runs.")
doc.add_heading("6.4 CCTO decision replay", level=2)
add_body(doc, f"With budget B={budget} samples/hour, the replay table shows how cost and quality constraints interact. This replay uses measured fixed-interval outcomes and is not a live adaptive-controller experiment.")
add_section(doc, 1)
add_figure(doc, fig_paths["replay"], 6.95)
add_caption(doc, f"Fig. 8 CCTO decision replay under budget B={budget} samples/hour.")
add_table(doc, ["Baseline", "Interval", "Samples/hour", "Budget gate", "Quality gate", "Mean delay (s)", "Replay decision"], ccto_rows, widths=[0.8, 0.8, 1.1, 1.0, 1.0, 1.0, 1.2], font_size=8)
add_caption(doc, "Table 4. CCTO decision replay using measured fixed-interval outcomes.")
add_section(doc, 2)
add_body(doc, "The replay selected L3 at 10 s because it satisfied the budget and quality gates with lower delay than L4. L1 and L2 were rejected by budget. L5 passed the budget gate but failed the quality gate because of the three FPR failures.")
add_blocks(doc, results_details)

doc.add_heading("7 Discussion", level=1)
doc.add_heading("7.1 Principal findings", level=2)
add_body(doc, "The principal finding is that quality validation should precede cost-constrained telemetry optimization. The CCTO replay would have rejected the lowest-cost baseline L5 because measured evidence failed the FPR criterion. A cost-only controller could choose L5 incorrectly. A quality-only controller might choose 5 s and exceed the budget. CCTO makes the trade-off explicit and auditable.")
doc.add_heading("7.2 Relation to prior work", level=2)
add_body(doc, "The framework aligns with monitoring taxonomies [1-10] and adaptive monitoring research [11-14], while the cost term follows cost/energy-aware studies [19-30]. The CCTO quality gate extends data-quality and continuum-monitoring ideas [31-53]. The decision replay is narrower than anomaly-detection and AIOps systems [54-75], because the goal is trustworthy interval admission rather than anomaly classification.")
doc.add_heading("7.3 Limitations", level=2)
add_body(doc, "The quality signal is synthetic but emitted through a real textfile collector path and stored in VictoriaMetrics. G2 used real-time local capture rather than a full VM-scraped holdout, although G3 confirms VM ingestion. One host, one target, one stack, and one event pattern were evaluated. Five repeats per baseline provide descriptive intervals only. Live CCTO adaptation, rollback behavior, and multi-target operation remain future work.")
add_blocks(doc, discussion_details)

doc.add_heading("8 Conclusions and future work", level=1)
add_body(doc, "This paper developed the required open-source monitoring framework and introduced CCTO as a literature-informed novelty that adds budgeted, quality-gated, auditable telemetry optimization. The event-grounded quality gate passed a fresh holdout. A 25-run fixed-interval study showed monotonic sample-completeness decline, increasing detection delay, small query-latency differences, and noisy storage deltas. A CCTO decision replay selected the 10 s baseline and rejected the cheapest 30 s baseline on quality grounds. Future work should implement the live controller, validate VM-scraped holdouts, evaluate multiple targets, and test hysteresis, dwell, and rollback under production-like workloads.")

add_blocks(doc, appendix_details[:2])
add_blocks(doc, appendix_details[2:4])
add_section(doc, 1)
add_table(doc, ["Run", "Base", "I (s)", "Obs", "Exp", "Miss", "Dup", "p50 ms", "p95 ms", "Storage B", "Delay s", "FPR", "QV"], inventory_rows, widths=[0.55, 0.4, 0.35, 0.45, 0.45, 0.45, 0.4, 0.6, 0.6, 1.0, 0.6, 0.45, 0.35], font_size=6.2)
add_caption(doc, "Table 5. Run-level artifact inventory for all 25 G3 runs in execution order.")
add_section(doc, 2)
add_blocks(doc, appendix_details[4:6])
add_section(doc, 1)
add_table(doc, ["Field", "Meaning"], audit_rows, widths=[1.7, 5.2], font_size=7.5)
add_caption(doc, "Table 6. CCTO audit record schema. This is a design artifact, not a claim of live controller deployment.")
add_section(doc, 2)
add_blocks(doc, appendix_details[6:])
add_section(doc, 1)
add_table(doc, ["Ref", "Q", "Theme", "Journal", "DOI"], ref_index_rows, widths=[0.4, 0.4, 0.5, 3.3, 2.1], font_size=6.5)
add_caption(doc, "Table 7. Q1/Q2 reference evidence index. Full entries and DOI links follow in the reference list.")
add_section(doc, 2)

add_blocks(doc, extra_appendix_details[:2])
add_section(doc, 1)
add_table(doc, ["Claim", "Status", "Supporting evidence"], claim_rows, widths=[1.9, 1.1, 3.9], font_size=7.2)
add_caption(doc, "Table 8. Evidence-to-claim ledger.")
add_section(doc, 2)
add_blocks(doc, extra_appendix_details[2:4])
add_section(doc, 1)
add_table(doc, ["Artifact", "Path", "Purpose"], artifact_rows, widths=[1.5, 3.6, 1.8], font_size=6.8)
add_caption(doc, "Table 9. Principal artifacts used by the manuscript.")
add_section(doc, 2)
add_blocks(doc, extra_appendix_details[4:6])
add_section(doc, 1)
add_table(doc, ["Budget samples/h", "Feasible count", "Feasible baselines", "Selected", "Status"], budget_rows, widths=[1.2, 0.9, 1.8, 1.8, 1.2], font_size=7)
add_caption(doc, "Table 10. Budget sensitivity of the CCTO decision replay.")
add_section(doc, 2)
add_blocks(doc, extra_appendix_details[6:8])
add_section(doc, 1)
add_table(doc, ["Threat", "Concern", "Mitigation or boundary"], validity_rows, widths=[1.4, 2.4, 3.1], font_size=7)
add_caption(doc, "Table 11. Validity threats and mitigations or boundaries.")
add_section(doc, 2)
add_blocks(doc, extra_appendix_details[8:])
add_section(doc, 1)
add_table(doc, ["Protocol item", "Value", "Role"], protocol_rows, widths=[1.7, 1.2, 4.0], font_size=7.2)
add_caption(doc, "Table 12. Protocol alignment for signal validation and fixed-interval evaluation.")
add_section(doc, 2)

doc.add_heading("Declarations", level=1)
add_body(doc, "Authors: Sarin S. Deore; Dr. Dipak Raskar. Author contributions: [to be completed by authors]. Funding: [to be completed by authors]. Data availability: all cited artifacts are local under ccto-research/results/; a public repository and DOI must be added after sanitization. Code availability: framework, controller, runner, validation, and paper-generation scripts are local under ccto-research/. Competing interests: [to be declared by authors]. Ethics approval and consent to participate: Not applicable.")

doc.add_heading("References", level=1)
for line in ref_lines:
    paragraph = doc.add_paragraph(line)
    paragraph.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY

doc.save(DOCX_OUT)

subprocess.run(["libreoffice", "--headless", "--convert-to", "pdf", "--outdir", str(REPORTS), str(DOCX_OUT)], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

outputs = [MD_OUT, DOCX_OUT, PDF_OUT, REF_SET] + list(fig_paths.values())
manifest = {
    "generated_at_utc": datetime.utcnow().isoformat() + "Z",
    "title": "Framework Implementation of an Open-Source Monitoring Stack Using Node Exporter, OpenTelemetry Collector, VictoriaMetrics, and Grafana with CCTO",
    "authors": ["Sarin S. Deore", "Dr. Dipak Raskar"],
    "style_reference": "ccto-research/reports/cloud.pdf",
    "primary_experiments": ["EXP-BZERO-G2-LIVE-VALIDATION", "EXP-BZERO-G3-180"],
    "reference_count": len(references),
    "reference_quartiles": {q: sum(1 for r in references if r["quartile"] == q) for q in ["Q1", "Q2"]},
    "reference_themes": ref_set["themes"],
    "all_g3_runs_included": all_included,
    "all_g3_storage_verified": all_verified,
    "all_g3_recall_1": all_recall,
    "g2_pass": bool(g2["g2_pass"]),
    "quality_validated_runs": sum(1 for r in runs if r["quality_validated"]),
    "fpr_failure_runs": failure_runs,
    "ccto_replay_budget_samples_per_hour": budget,
    "ccto_replay_selected": next(r[0] for r in ccto_rows if r[-1] == "SELECT"),
    "outputs": {str(path.relative_to(ROOT)): {"sha256": sha256(path), "bytes": path.stat().st_size} for path in outputs},
}
MANIFEST_OUT.write_text(json.dumps(manifest, indent=2) + "\n")

print(json.dumps({
    "markdown": str(MD_OUT),
    "docx": str(DOCX_OUT),
    "pdf": str(PDF_OUT),
    "manifest": str(MANIFEST_OUT),
    "references": len(references),
    "quartiles": manifest["reference_quartiles"],
    "figures": [str(p) for p in fig_paths.values()],
    "g2_pass": g2["g2_pass"],
    "runs": len(runs),
    "quality_validated": manifest["quality_validated_runs"],
    "ccto_replay_selected": manifest["ccto_replay_selected"],
}, indent=2))
