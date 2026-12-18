# JP1 research data release

Evidence and analysis for **JP1**, the journal paper

> Design and Evaluation of an Integrated Open-Source tool Framework with Quality-Constrained
> Workload-Aware Adaptive Telemetry Optimization for Cloud Infrastructure Monitoring

by **Sarin S. Deore** and **Dipak Raskar**, Department of Computer Science and Engineering,
Amity University, Mumbai, India. The paper is prepared for the *Journal of Network and Systems
Management* (Springer Nature).

## What is in the package

The package contains the archived evidence of the **630 included experimental runs** (225 main,
315 ablation, 90 ramp), the **12 fault-injection scenarios**, and the Stage-5 analysis outputs from
which every table and figure of JP1 is derived. It also contains the scripts that regenerate the
tables and figures, and the figures and tables themselves as used in the manuscript.

| Directory | Contents |
|---|---|
| `experimental_data/` | one directory per included run, named by its run id, with its original contents: run manifest, per-file checksums, decision log, apply audit, ground-truth series, resource and query-latency series, raw samples, and the staged configuration snapshots |
| `controller_logs/` | `decision_index.csv`: decisions, candidates, feasibility and rollback counts per run |
| `configuration_audits/` | `apply_index.csv`: one row per configuration apply, with its status and the backup/applied checksum prefixes |
| `fault_injection/` | the twelve final fault scenarios, the batch summary and the fault summary table |
| `analysis/` | the Stage-5 outputs (see below) |
| `figures/`, `tables/` | the figures and table fragments used in JP1 |
| `scripts/` | the analysis, figure and table generators |
| `reproducibility/` | environment, execution instructions and expected outputs |
| `CHECKSUMS/SHA256SUMS.txt` | SHA-256 of every file in the package |

`analysis/statistical_analysis/` holds the run metrics and the analysis summary;
`analysis/comparison_reports/` the paired comparisons, the detection summaries and the fault summary;
`analysis/validation_reports/` the three stage evidence audits.

## Verified figures

Every figure below was recomputed from the archive on 2026-12-18, not copied from the manuscript.

| Figure | Value | Verified from |
|---|---|---|
| Included runs | 630 (225 + 315 + 90) | `run_metrics.csv`, all `INCLUDED` |
| Fault scenarios | 12, all with automatic rollback and restored configuration | `fault_injection_summary.csv` |
| Controller runs | 450 | runs with a decision log |
| Decisions / candidate evaluations | 2,721 / 10,884 | decision logs of the 450 controller runs |
| Checksum entries, mismatches | 8,640, 0 | the three stage evidence audits, and re-verified independently against each run's `checksums.json` |
| Configuration applies | 1,767 | the three stage evidence audits |
| Regression tests | 185, all passing | the test suite, re-run on 2026-12-18 |

## What is not in the package

- Superseded attempts of quarantined runs (archived in the original evidence tree under explicit suffixes) and runs excluded from the analysis. See `MANIFEST.md` §4.
- The raw evidence tree itself, which is untouched at its original location.
- The `aws/` command-line installation, the `.env` file, and any credential.

## Integrity

`CHECKSUMS/SHA256SUMS.txt` lists every file. Verify with

```
sha256sum -c CHECKSUMS/SHA256SUMS.txt
```

from the package root. In addition, the 8,640 files covered by the per-run `checksums.json` manifests were re-hashed against those manifests when the package was assembled: 0 mismatches, 0 missing.

## Reproducibility

The tables and figures can be regenerated from this package without re-running the experiments; see
`reproducibility/execution_instructions.md`. Full reproduction (re-running the experiments) needs the
original stack and is not claimed here.

## Licence

No licence has been granted yet; see `LICENSE`.
