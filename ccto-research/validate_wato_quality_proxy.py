#!/usr/bin/env python3
"""P3 quality-proxy validation analysis (pre-registered).

Implements the pre-registered tests of
`research/documentation/WATO_P3_QUALITY_PROXY_VALIDATION_PROTOCOL.md` §3 against the P3
pinned-interval runs (`EXP-WATO-P3-V4`) and the Stage-1 fixed-arm replication arm
(`EXP-WATO-MAIN-V4`):

  P3.1  cell validity      - a (workload, interval) cell is usable only with >= 15 repeats,
                              observed positive windows in every repeat and <= 20 % of repeats
                              ground-truth-invalid.
  P3.3a proxy vs outcome  - Spearman rho(proxy, recall) per workload with a 10 000-resample
                              bootstrap 95 % CI, Holm-adjusted across workloads.
  P3.3a' order check      - Kruskal-Wallis H on the outcome across the four pinned intervals
                              per workload (Holm-adjusted across workloads, alpha = 0.05).
  P3.3b replication arm   - Spearman rho between the P3 cell mean proxy and the Stage-1
                              fixed-arm cell mean outcome over the 12 (workload, interval) cells.
  P3.3c functional form   - lack-of-fit F-test of log(outcome) on the proxy.
  P3.4   verdict          - `quality_proxy_validated` per workload; P3.5 consequence recorded.

The outcome is taken from the independent `/proc/stat` ground truth already produced by the
experiment (`ground_truth_metrics.json`); the proxy is the value the controller computed and
recorded (`decision_log.jsonl`). No measurement instrument is introduced here.

Usage:
  python3 ccto-research/scripts/validate_wato_quality_proxy.py \
      --evidence-root research/evidence/new_wato_live_experiments \
      --p3-experiment-id EXP-WATO-P3-V4 \
      --replication-experiment-id EXP-WATO-MAIN-V4 \
      --output-root research/evidence/new_wato_live_experiments/EXP-WATO-P3-V4/_analysis
"""
import argparse
import csv
import json
import math
import re
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
from scipy import stats

ROOT = Path(__file__).resolve().parents[1]

PINNED_INTERVALS = (5, 10, 15, 30)
WORKLOADS = ("low", "medium", "high")
ALPHA = 0.05
BOOTSTRAP_ITERATIONS = 10000
BOOTSTRAP_SEED = 20261212
RHO_THRESHOLD = 0.60
CONSISTENCY_RHO = 0.50
MIN_REPEATS_PER_CELL = 15
MAX_GT_INVALID_FRACTION = 0.20
ARCHIVE_MARKERS = ("-INVALID", "-ORPHAN", "-PARTIAL", "-FAILED-")


def read_json(path):
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def read_jsonl(path):
    records = []
    with open(path, "r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                records.append(json.loads(line))
    return records


def resolve_policy_path(relative):
    """Resolve a matrix-relative policy path the same way the batch runner does."""
    if not relative:
        return None
    path = Path(relative)
    if path.is_absolute():
        return path
    return (ROOT / "datasets" / relative).resolve()


def run_proxy_values(decision_log_path, pinned_interval):
    """Quality proxy values the controller computed for the pinned interval."""
    if not Path(decision_log_path).is_file():
        return []
    values = []
    for record in read_jsonl(decision_log_path):
        for candidate in record.get("candidates", []):
            interval = float(candidate.get("interval_s", 0.0))
            if abs(interval - float(pinned_interval)) > 1e-9:
                continue
            proxy = candidate.get("quality_proxy")
            if proxy is not None:
                values.append(float(proxy))
    return values


def run_outcome(ground_truth_path):
    """Independent ground-truth outcome for one run."""
    if not Path(ground_truth_path).is_file():
        return None
    results = read_json(ground_truth_path)["results"]
    validation = results.get("ground_truth_validation", {})
    positive = [event for event in results.get("event_records", []) if event.get("quality_label") == "positive"]
    detected = [event for event in positive if event.get("classification") == "TP"]
    return {
        "recall": results.get("recall"),
        "precision": results.get("precision"),
        "detection_delay_mean_s": results.get("detection_delay_mean_s"),
        "false_negative_rate": results.get("false_negative_rate"),
        "false_positive_rate": results.get("false_positive_rate"),
        "tp_events": results.get("tp_events"),
        "fn_events": results.get("fn_events"),
        "positive_windows": len(positive),
        "detection_coverage": (len(detected) / len(positive)) if positive else None,
        "ground_truth_valid": validation.get("ground_truth_valid"),
        "detection_metrics_valid": results.get("detection_metrics_valid"),
        "negative_windows": validation.get("negative_windows"),
        "negative_windows_quiescent": validation.get("negative_windows_quiescent"),
    }


def pinned_interval_for(task, run_dir):
    """The single candidate interval the run was pinned to."""
    policy_path = resolve_policy_path((task or {}).get("policy", ""))
    if policy_path and Path(policy_path).is_file():
        candidates = read_json(policy_path).get("candidate_intervals_s") or []
        if len(candidates) == 1:
            return float(candidates[0])
    manifest_path = Path(run_dir) / "run_manifest.json"
    if manifest_path.is_file():
        candidates = read_json(manifest_path).get("candidate_intervals_s") or []
        if len(candidates) == 1:
            return float(candidates[0])
    for label in ((task or {}).get("config_id", ""), Path(run_dir).name):
        match = re.search(r"(\d+)S", str(label))
        if match:
            return float(match.group(1))
    return None


def collect_runs(evidence_root, experiment_id):
    """Collect every non-archived run of an experiment with its proxy and outcome."""
    root = Path(evidence_root) / experiment_id
    if not root.is_dir():
        return []
    tasks = {}
    manifest_path = root / "_batch" / "batch_manifest.json"
    if manifest_path.is_file():
        for task in read_json(manifest_path).get("tasks", []):
            tasks[task.get("run_id")] = task
    rows = []
    for run_dir in sorted(root.glob("RUN-*")):
        if not run_dir.is_dir() or any(marker in run_dir.name for marker in ARCHIVE_MARKERS):
            continue
        run_id = run_dir.name
        task = tasks.get(run_id, {})
        interval = pinned_interval_for(task, run_dir)
        if interval is None:
            continue
        proxies = run_proxy_values(run_dir / "decision_log.jsonl", interval)
        outcome = run_outcome(run_dir / "ground_truth_metrics.json")
        summary_path = run_dir / "run_summary.json"
        summary = read_json(summary_path) if summary_path.is_file() else {}
        row = {
            "run_id": run_id,
            "experiment_id": experiment_id,
            "config_id": task.get("config_id", ""),
            "workload": str(task.get("workload_type", "")).lower(),
            "interval_s": interval,
            "repeat_index": task.get("repeat_index", ""),
            "proxy_n_decisions": len(proxies),
            "proxy_median": float(np.median(proxies)) if proxies else None,
            "proxy_mean": float(np.mean(proxies)) if proxies else None,
            "proxy_min": float(np.min(proxies)) if proxies else None,
            "proxy_max": float(np.max(proxies)) if proxies else None,
            "inclusion_status": summary.get("inclusion_status", ""),
            "effective_interval_s": summary.get("effective_interval_s"),
            "applied_interval_s": summary.get("applied_interval_s"),
        }
        row.update(outcome or {})
        rows.append(row)
    return rows


def collect_replication_arm(evidence_root, experiment_id="EXP-WATO-MAIN-V4"):
    """Stage-1 fixed arms: the same outcome measured at the same four intervals."""
    root = Path(evidence_root) / experiment_id
    if not root.is_dir():
        return []
    rows = []
    for run_dir in sorted(root.glob("RUN-WATO-FIXED-*")):
        if not run_dir.is_dir() or any(marker in run_dir.name for marker in ARCHIVE_MARKERS):
            continue
        parts = run_dir.name.split("-")
        interval = None
        workload = None
        for index, part in enumerate(parts):
            match = re.fullmatch(r"(\d+)S", part)
            if match and interval is None:
                interval = float(match.group(1))
                if index + 1 < len(parts):
                    workload = parts[index + 1].lower()
                break
        if interval is None or workload is None:
            continue
        outcome = run_outcome(run_dir / "ground_truth_metrics.json")
        summary_path = run_dir / "run_summary.json"
        summary = read_json(summary_path) if summary_path.is_file() else {}
        if not outcome:
            continue
        rows.append({
            "run_id": run_dir.name,
            "workload": workload,
            "interval_s": interval,
            "recall": outcome.get("recall"),
            "precision": outcome.get("precision"),
            "ground_truth_valid": outcome.get("ground_truth_valid"),
            "inclusion_status": summary.get("inclusion_status", ""),
        })
    return rows


def usable_rows(rows):
    """Rows that may enter a statistical test: included, gt-valid, det-valid, outcome observed."""
    usable = []
    for row in rows:
        if row.get("inclusion_status") != "INCLUDED":
            continue
        if row.get("ground_truth_valid") is not True:
            continue
        if row.get("detection_metrics_valid") is not True:
            continue
        if row.get("recall") is None or row.get("proxy_median") is None:
            continue
        usable.append(row)
    return usable


def cell_validity(rows):
    """P3.1 per (workload, interval) cell validity."""
    cells = {}
    grouped = defaultdict(list)
    for row in rows:
        grouped[(row["workload"], float(row["interval_s"]))].append(row)
    for key, members in sorted(grouped.items()):
        invalid = [row for row in members if row.get("ground_truth_valid") is not True]
        no_positive = [row for row in members if not row.get("positive_windows")]
        fraction = len(invalid) / len(members) if members else 1.0
        cells[key] = {
            "workload": key[0],
            "interval_s": key[1],
            "repeats": len(members),
            "gt_invalid": len(invalid),
            "gt_invalid_fraction": round(fraction, 6),
            "repeats_without_positive_windows": len(no_positive),
            "usable": len(usable_rows(members)),
            "valid": bool(
                len(members) >= MIN_REPEATS_PER_CELL
                and not no_positive
                and fraction <= MAX_GT_INVALID_FRACTION
            ),
            "mean_recall": float(np.mean([row["recall"] for row in usable_rows(members)])) if usable_rows(members) else None,
            "mean_proxy": float(np.mean([row["proxy_median"] for row in usable_rows(members)])) if usable_rows(members) else None,
        }
    return cells


def spearman_rho(x, y):
    if len(x) < 3:
        return None, None
    result = stats.spearmanr(x, y)
    rho = float(result.statistic)
    pvalue = float(result.pvalue)
    if math.isnan(rho):
        return None, None
    return rho, pvalue


def bootstrap_spearman_ci(x, y, iterations=BOOTSTRAP_ITERATIONS, seed=BOOTSTRAP_SEED):
    """Percentile bootstrap CI for Spearman rho (resampling pairs)."""
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    n = len(x)
    if n < 3:
        return None, None
    rng = np.random.default_rng(seed)
    stats_out = []
    for _ in range(iterations):
        index = rng.integers(0, n, size=n)
        sample_x = x[index]
        sample_y = y[index]
        if np.all(sample_x == sample_x[0]) or np.all(sample_y == sample_y[0]):
            continue
        rho = stats.spearmanr(sample_x, sample_y).statistic
        if not math.isnan(rho):
            stats_out.append(float(rho))
    if len(stats_out) < 100:
        return None, None
    lower = float(np.percentile(stats_out, 2.5))
    upper = float(np.percentile(stats_out, 97.5))
    return lower, upper


def holm_adjust(pvalues):
    """Holm-Bonferroni adjusted p-values, order preserved."""
    values = [p for p in pvalues if p is not None]
    if not values:
        return [None for _ in pvalues]
    order = sorted(range(len(values)), key=lambda i: values[i])
    adjusted = [None] * len(values)
    running = 0.0
    m = len(values)
    for rank, index in enumerate(order):
        candidate = (m - rank) * values[index]
        running = max(running, candidate)
        adjusted[index] = min(1.0, running)
    return adjusted


def kruskal_wallis(groups):
    groups = [list(group) for group in groups if len(group) > 0]
    if len(groups) < 2:
        return None, None
    result = stats.kruskal(*groups)
    return float(result.statistic), float(result.pvalue)


def lack_of_fit_f_test(x, y, groups, replicate_n=None, within_ss=None):
    """Lack-of-fit F-test of log(outcome) on the proxy, using within-cell replication.

    The proxy varies from run to run inside a (workload, interval) cell (the risk score moves),
    so the classical "replicates at an identical x" decomposition does not apply. The test is
    therefore run on the **cell means** (one observation per cell = mean proxy, mean log
    outcome) with the pure error taken from the within-cell replication:

        SSE(A)      residual sum of squares of  y = mu + tau_group + beta * x
        SSE(pure)   expected pure error of the cell means, sum over cells of s2_c / n_c
        SS(lof)     SSE(A) - SSE(pure)
        F           (SS(lof) / (k - p)) / (SSE(pure) / sum(n_c - 1))

    A significant lack of fit means the proxy is rank-informative but not functionally
    calibrated for the outcome.
    """
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    labels = list(groups)
    k = len(x)
    if k < 4:
        return None
    levels = sorted(set(labels))
    design = [np.ones(k), x]
    for level in levels[1:]:
        design.append(np.array([1.0 if label == level else 0.0 for label in labels]))
    matrix = np.vstack(design).T
    beta, _, _, _ = np.linalg.lstsq(matrix, y, rcond=None)
    sse_full = float(np.sum((y - matrix @ beta) ** 2))
    parameters = 2 + len(levels) - 1
    if replicate_n is None or within_ss is None:
        return None
    pure_error = 0.0
    pure_df = 0
    for count, ss in zip(replicate_n, within_ss):
        if count and count > 1:
            pure_error += float(ss) / float(count)
            pure_df += int(count) - 1
    if pure_error <= 0 or pure_df <= 0:
        return None
    lack_of_fit = max(0.0, sse_full - pure_error)
    dlof = k - parameters
    if dlof <= 0:
        return None
    f_value = (lack_of_fit / dlof) / (pure_error / pure_df)
    pvalue = float(stats.f.sf(f_value, dlof, pure_df))
    return {
        "f": float(f_value),
        "p": pvalue,
        "dof_lack_of_fit": dlof,
        "dof_pure_error": pure_df,
        "sse_cell_means": sse_full,
        "sse_pure_error": pure_error,
        "sse_lack_of_fit": lack_of_fit,
        "slope_log_outcome_on_proxy": float(beta[1]),
        "n_cells": k,
    }


def p33a(rows, cells, bootstrap_iterations=BOOTSTRAP_ITERATIONS):
    """Proxy vs outcome within each workload."""
    results = {}
    for workload in WORKLOADS:
        selected = [
            row for row in rows
            if row["workload"] == workload
            and cells.get((workload, float(row["interval_s"])), {}).get("valid")
        ]
        if len(selected) < 3:
            results[workload] = {"n": len(selected), "rho": None, "p": None, "ci_low": None,
                                 "ci_high": None, "passes": False, "reason": "insufficient validated observations"}
            continue
        x = [row["proxy_median"] for row in selected]
        y = [row["recall"] for row in selected]
        rho, pvalue = spearman_rho(x, y)
        low, high = bootstrap_spearman_ci(x, y, iterations=bootstrap_iterations)
        per_interval = {}
        for interval in sorted({float(row["interval_s"]) for row in selected}):
            subset = [row for row in selected if float(row["interval_s"]) == interval]
            interval_rho, interval_p = spearman_rho(
                [row["proxy_median"] for row in subset], [row["recall"] for row in subset])
            per_interval[str(interval)] = {"n": len(subset), "rho": interval_rho, "p": interval_p}
        passes = bool(rho is not None and rho >= RHO_THRESHOLD and low is not None and low > 0.0)
        results[workload] = {
            "n": len(selected),
            "intervals": sorted({float(row["interval_s"]) for row in selected}),
            "rho": rho,
            "p": pvalue,
            "ci_low": low,
            "ci_high": high,
            "bootstrap_iterations": bootstrap_iterations,
            "per_interval_rho": per_interval,
            "passes": passes,
            "rule": "rho >= 0.60 and bootstrap CI lower bound > 0",
        }
    adjusted = holm_adjust([results[w]["p"] for w in WORKLOADS])
    for workload, value in zip(WORKLOADS, adjusted):
        results[workload]["p_holm_adjusted"] = value
        if value is not None and results[workload]["p"] is not None:
            results[workload]["passes"] = bool(results[workload]["passes"] and value <= ALPHA)
    return results


def p33a_order(rows, cells):
    """Order check: does the outcome separate the four pinned intervals?"""
    results = {}
    for workload in WORKLOADS:
        groups = []
        for interval in PINNED_INTERVALS:
            values = [
                row["recall"] for row in rows
                if row["workload"] == workload
                and float(row["interval_s"]) == float(interval)
                and cells.get((workload, float(interval)), {}).get("valid")
            ]
            groups.append(values)
        h, pvalue = kruskal_wallis(groups)
        results[workload] = {
            "h": h,
            "p": pvalue,
            "group_sizes": [len(group) for group in groups],
            "separates_intervals": None if pvalue is None else bool(pvalue <= ALPHA),
        }
    adjusted = holm_adjust([results[w]["p"] for w in WORKLOADS])
    for workload, value in zip(WORKLOADS, adjusted):
        results[workload]["p_holm_adjusted"] = value
        results[workload]["separates_intervals"] = bool(
            results[workload]["p"] is not None and value is not None and value <= ALPHA
        )
    return results


def p33b(p3_rows, replication, cells):
    """Consistency with the Stage-1 fixed-arm replication arm over 12 cells."""
    replication_cells = {}
    for row in replication:
        if row.get("recall") is None or row.get("ground_truth_valid") is not True:
            continue
        replication_cells.setdefault((row["workload"], float(row["interval_s"])), []).append(row["recall"])
    pairs = []
    for workload in WORKLOADS:
        for interval in PINNED_INTERVALS:
            cell = cells.get((workload, float(interval)), {})
            if not cell.get("valid") or cell.get("mean_proxy") is None:
                continue
            values = replication_cells.get((workload, float(interval)))
            if not values:
                continue
            pairs.append({
                "workload": workload,
                "interval_s": float(interval),
                "p3_mean_proxy": cell["mean_proxy"],
                "replication_mean_outcome": float(np.mean(values)),
                "replication_n": len(values),
            })
    if len(pairs) < 3:
        return {"cells": pairs, "rho": None, "p": None, "consistent": False,
                "reason": "insufficient cells", "opposite_signed_workloads": []}
    rho, pvalue = spearman_rho([p["p3_mean_proxy"] for p in pairs], [p["replication_mean_outcome"] for p in pairs])
    opposite = []
    for workload in WORKLOADS:
        subset = [p for p in pairs if p["workload"] == workload]
        if len(subset) < 3:
            continue
        work_rho, _ = spearman_rho([p["p3_mean_proxy"] for p in subset], [p["replication_mean_outcome"] for p in subset])
        if work_rho is not None and work_rho < 0:
            opposite.append({"workload": workload, "rho": work_rho})
    consistent = bool(rho is not None and rho >= CONSISTENCY_RHO and not opposite)
    return {
        "cells": pairs,
        "n_cells": len(pairs),
        "rho": rho,
        "p": pvalue,
        "opposite_signed_workloads": opposite,
        "consistent": consistent,
        "rule": "rho >= 0.50 and no workload with an opposite-signed cell relationship",
    }


def p33c(rows, cells):
    """Functional-form check: lack of fit of log(outcome) on the proxy."""
    selected = [
        row for row in rows
        if row.get("recall") and float(row["recall"]) > 0
        and cells.get((row["workload"], float(row["interval_s"])), {}).get("valid")
    ]
    excluded = [
        row["run_id"] for row in rows
        if row.get("recall") is not None
        and float(row["recall"]) <= 0
        and cells.get((row["workload"], float(row["interval_s"])), {}).get("valid")
    ]
    if len(selected) < 6:
        return {"n": len(selected), "excluded_non_positive_outcome": excluded, "significant_lack_of_fit": None}
    grouped = defaultdict(list)
    for row in selected:
        grouped[(row["workload"], float(row["interval_s"]))].append(row)
    cell_x, cell_y, cell_groups, replicate_n, within_ss = [], [], [], [], []
    for key, members in sorted(grouped.items()):
        logs = [math.log(float(row["recall"])) for row in members]
        mean_log = float(np.mean(logs))
        cell_x.append(float(np.mean([row["proxy_median"] for row in members])))
        cell_y.append(mean_log)
        cell_groups.append(key[0])
        replicate_n.append(len(members))
        within_ss.append(float(np.sum([(value - mean_log) ** 2 for value in logs])))
    result = lack_of_fit_f_test(cell_x, cell_y, cell_groups, replicate_n, within_ss)
    if result is None:
        return {"n": len(selected), "excluded_non_positive_outcome": excluded, "significant_lack_of_fit": None}
    result["excluded_non_positive_outcome"] = excluded
    result["n_runs"] = len(selected)
    result["significant_lack_of_fit"] = bool(result["p"] <= ALPHA)
    result["interpretation"] = (
        "proxy is rank-informative but not functionally calibrated - the constraint may be used "
        "directionally, not as a calibrated quantity"
        if result["p"] <= ALPHA else
        "no significant lack of fit - the proxy may be used as a functional quantity for this outcome"
    )
    return result


def build_verdict(rows, replication, bootstrap_iterations=BOOTSTRAP_ITERATIONS):
    cells = cell_validity(rows)
    usable = usable_rows(rows)
    a = p33a(usable, cells, bootstrap_iterations=bootstrap_iterations)
    order = p33a_order(usable, cells)
    b = p33b(usable, replication, cells)
    c = p33c(usable, cells)
    workload_verdict = {}
    for workload in WORKLOADS:
        passes_a = bool(a.get(workload, {}).get("passes"))
        separates = bool(order.get(workload, {}).get("separates_intervals"))
        contradicts = any(entry["workload"] == workload for entry in b.get("opposite_signed_workloads", []))
        validated = bool(passes_a and separates and not contradicts)
        workload_verdict[workload] = {
            "quality_proxy_validated": validated,
            "p33a_passes": passes_a,
            "p33a_prime_separates_intervals": separates,
            "p33b_contradicts": contradicts,
        }
    any_validated = any(entry["quality_proxy_validated"] for entry in workload_verdict.values())
    return {
        "protocol": "research/documentation/WATO_P3_QUALITY_PROXY_VALIDATION_PROTOCOL.md",
        "analysis": "ccto-research/scripts/validate_wato_quality_proxy.py",
        "alpha": ALPHA,
        "bootstrap_iterations": bootstrap_iterations,
        "rules": {
            "p33a": "rho >= 0.60 and bootstrap CI lower bound > 0 (Holm-adjusted p <= alpha also required)",
            "p33a_prime": "Kruskal-Wallis across the four pinned intervals, Holm-adjusted, alpha = 0.05",
            "p33b": "rho >= 0.50 against the Stage-1 fixed-arm replication arm and no opposite-signed workload",
            "p33c": "lack-of-fit F-test of log(outcome) on the proxy, alpha = 0.05",
        },
        "counts": {
            "runs_found": len(rows),
            "runs_usable": len(usable),
            "cells": len(cells),
            "cells_valid": sum(1 for cell in cells.values() if cell["valid"]),
            "replication_runs": len(replication),
        },
        "cell_validity": {f"{workload}@{interval}": value for (workload, interval), value in cells.items()},
        "p33a": a,
        "p33a_prime": order,
        "p33b": b,
        "p33c": c,
        "workload_verdict": workload_verdict,
        "quality_proxy_validated": any_validated,
        "p35_consequence": (
            "the A2 (quality-floor) ablation may be interpreted as evidence about the quality "
            "constraint for the validated workloads only, with the scope limitation stated"
            if any_validated else
            "the quality proxy is not validated against an independently measured quality outcome; "
            "all quality-effectiveness claims are withdrawn and the quality floor is reported as a "
            "design constraint rather than an empirically effective one"
        ),
    }


def write_csv(path, rows, fieldnames):
    if not rows:
        return
    with open(path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in fieldnames})


def main():
    parser = argparse.ArgumentParser(description="Validate the WATO quality proxy against the independent ground-truth outcome (P3)")
    parser.add_argument("--evidence-root", default=str(ROOT.parent / "research" / "evidence" / "new_wato_live_experiments"))
    parser.add_argument("--p3-experiment-id", default="EXP-WATO-P3-V4")
    parser.add_argument("--replication-experiment-id", default="EXP-WATO-MAIN-V4")
    parser.add_argument("--output-root", default="")
    args = parser.parse_args()

    evidence_root = Path(args.evidence_root)
    output_root = Path(args.output_root) if args.output_root else evidence_root / args.p3_experiment_id / "_analysis"
    output_root.mkdir(parents=True, exist_ok=True)

    rows = collect_runs(evidence_root, args.p3_experiment_id)
    replication = collect_replication_arm(evidence_root, args.replication_experiment_id)
    verdict = build_verdict(rows, replication)

    write_csv(output_root / "p3_quality_proxy_runs.csv", rows, [
        "run_id", "config_id", "workload", "interval_s", "repeat_index", "proxy_median", "proxy_mean",
        "proxy_min", "proxy_max", "proxy_n_decisions", "recall", "precision", "detection_coverage",
        "detection_delay_mean_s", "ground_truth_valid", "detection_metrics_valid", "inclusion_status",
        "effective_interval_s", "applied_interval_s", "positive_windows",
    ])
    verdict_path = output_root / "quality_proxy_verdict.json"
    with open(verdict_path, "w", encoding="utf-8") as handle:
        json.dump(verdict, handle, indent=2, sort_keys=True)
    print(json.dumps({
        "runs_found": verdict["counts"]["runs_found"],
        "runs_usable": verdict["counts"]["runs_usable"],
        "cells_valid": verdict["counts"]["cells_valid"],
        "quality_proxy_validated": verdict["quality_proxy_validated"],
        "per_workload": {k: v["quality_proxy_validated"] for k, v in verdict["workload_verdict"].items()},
        "verdict_path": str(verdict_path),
    }, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
