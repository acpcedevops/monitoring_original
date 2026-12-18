# Execution instructions

The scripts in `scripts/` were written for the WATO project layout, so they expect the analysis
outputs one level deep under `research/evidence/...`. The commands below rebuild exactly that layout
from this package using symbolic links, so that nothing is copied twice and the scripts run
unmodified. **They were executed on 2026-12-18 and both generators completed with exit 0.**

## 1. Requirements

- Python 3.10 with matplotlib, pandas, numpy, scipy (see `environment.md`).
- About 200 MB of free space for the generated tables and figures.
- A shell, on Linux.

## 2. Build the layout

```bash
WS=/tmp/jp1_repro            # any empty directory
PKG=/path/to/JP1_DATA_RELEASE
mkdir -p "$WS/research/evidence/new_wato_live_experiments/EXP-WATO-V4-ANALYSIS/_analysis"
mkdir -p "$WS/research/publication/JP1/scripts"

# analysis outputs, flattened (the scripts read them from one directory)
for f in $(find "$PKG/analysis" -type f); do
  ln -s "$f" "$WS/research/evidence/new_wato_live_experiments/EXP-WATO-V4-ANALYSIS/_analysis/$(basename "$f")"
done

# the run directories, under their original experiment names
for pair in EXP-WATO-MAIN-V4:stage1_main EXP-WATO-ABLATION-V4:stage2_ablation EXP-WATO-RAMP-V4:stage3_ramp; do
  exp=${pair%%:*}; sub=${pair##*:}
  mkdir -p "$WS/research/evidence/new_wato_live_experiments/$exp"
  for d in "$PKG/experimental_data/$sub"/*/; do
    ln -sfn "$d" "$WS/research/evidence/new_wato_live_experiments/$exp/$(basename "$d")"
  done
done

# the scripts
cp "$PKG/scripts/_build_tables.py" "$PKG/scripts/_build_figures.py" "$WS/research/publication/JP1/scripts/"
```

## 3. Regenerate the tables and figures

```bash
cd "$WS/research/publication/JP1/scripts"
python3 _build_tables.py      # writes tables/ next to the script
python3 _build_figures.py     # writes figures/ next to the script
```

## 4. Compare with the manuscript's versions

```bash
for f in "$PKG"/tables/*.tex; do
  cmp -s "$f" "tables/$(basename "$f")" && echo "identical $(basename "$f")" || echo "differs   $(basename "$f")"
done
```

See `expected_outputs.md` for what this comparison produces and why.

## 5. Verify the package checksums

```bash
cd "$PKG"
sha256sum -c CHECKSUMS/SHA256SUMS.txt
```

## 6. What is *not* reproducible here

Re-running the experiments needs the full deployment (Docker, the OpenTelemetry Collector, the
remote target) and is not claimed. The statistical analysis script `analyze_wato_v4_science.py` is
included, but it needs the original environment and is not exercised by the steps above; its archived
outputs are in `analysis/`.
