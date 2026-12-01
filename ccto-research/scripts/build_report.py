import argparse
import csv
import json
from pathlib import Path

UNMEASURED_STATUSES = {"NOT VERIFIED", "EXCLUDED"}
DEPRECATED_BZERO_FIELDS = {"cost_usd_per_hour", "cloudwatch_region", "cloudwatch_period_s", "cloudwatch_resolution_s", "pricing_assumption_id"}


def read_rows(path):
    if not path.exists():
        return [], []
    with path.open("r", newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        fieldnames = list(reader.fieldnames or [])
        rows = [dict(row) for row in reader]
    return fieldnames, rows


def cell(value):
    return "" if value is None else str(value)


def measured_rows(rows):
    return [
        row
        for row in rows
        if cell(row.get("verification_status")).strip().upper() not in UNMEASURED_STATUSES
        and cell(row.get("inclusion_status", "INCLUDED")).strip().upper() != "EXCLUDED"
    ]


def render_table(fieldnames, rows):
    lines = []
    lines.append("| " + " | ".join(cell(name) for name in fieldnames) + " |")
    lines.append("| " + " | ".join("---" for _ in fieldnames) + " |")
    for row in rows:
        lines.append("| " + " | ".join(cell(row.get(name)) for name in fieldnames) + " |")
    return lines


def build_report(path, fieldnames, rows):
    included = measured_rows(rows)
    lines = ["# CCTO B-Zero Results Report", "", "Source: `" + str(path) + "`", ""]
    lines.append("> B-Zero scope: local-only evidence. CloudWatch/cost comparator fields are deprecated for headline claims and must remain NOT VERIFIED/empty.")
    lines.append("")
    if not rows:
        lines.append("> **NO RESULTS WARNING**: No rows were found in the master results file.")
        lines.append("")
        return "\n".join(lines), included
    if not included:
        lines.append("> **NO RESULTS WARNING**: No measured rows were found in the master results file.")
        lines.append("")
        return "\n".join(lines), included
    lines.append("Measured rows: " + str(len(included)) + " of " + str(len(rows)))
    lines.append("")
    lines.append("Values are reproduced verbatim from the master results file; missing fields are empty. Deprecated B-Zero fields: " + ", ".join(sorted(DEPRECATED_BZERO_FIELDS)) + ".")
    lines.append("")
    lines.extend(render_table(fieldnames, included))
    lines.append("")
    return "\n".join(lines), included


def main():
    parser = argparse.ArgumentParser(description="Build a markdown report from measured CCTO master results")
    parser.add_argument("--master", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    master = Path(args.master).resolve()
    fieldnames, rows = read_rows(master)
    text, included = build_report(master, fieldnames, rows)
    output = Path(args.output).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(text, encoding="utf-8")
    print(json.dumps({"output": str(output), "rows_read": len(rows), "rows_reported": len(included), "status": "NO RESULTS" if not included else "REPORTED"}, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
