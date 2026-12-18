# Manifest and evidence inventory

**Package:** `research/publication/JP1_DATA_RELEASE/` · **Assembled:** 2026-12-18
**Builder:** `../_scripts/_build_data_release.py` (reads the evidence tree, writes only this package)
**Total:** 17,224 files · 1.94 GB (the counts below are of the package as assembled)

## 1. Inventory

| Directory | Files | Size |
|---|---:|---:|
| `experimental_data/` | 17,091 | 1,935.8 MB |
| `fault_injection/` | 98 | 1.2 MB |
| `analysis/` | 12 | 0.3 MB |
| `configuration_audits/` | 1 | 0.2 MB |
| `controller_logs/` | 1 | 0.0 MB |
| `figures/` | 5 | 0.1 MB |
| `tables/` | 11 | 0.0 MB |
| `scripts/` | 5 | 0.1 MB |
| `CHECKSUMS/SHA256SUMS.txt` | 1 | 2.8 MB |

`experimental_data/stage1_main/` holds 225 run directories, `stage2_ablation/` 315 and
`stage3_ramp/` 90; `fault_injection/` holds the 12 final scenarios plus two summary files.

## 2. Traceability

Every run directory is a byte-for-byte copy of its archived original, and each keeps its own
`run_manifest.json` and `checksums.json`. When the package was assembled:

- **8,640 files** were re-hashed against the **archived `checksums.json` of their run**: 0 mismatches,
  0 missing.
- `CHECKSUMS/SHA256SUMS.txt` covers all 17,224 files and verifies with `sha256sum -c`.

## 3. Discrepancies found while verifying the manuscript's figures

| Reported in JP1 | Actual in the archive | Status |
|---|---|---|
| 630 runs | 630 (`run_metrics.csv`, all INCLUDED) | verified |
| 12 fault scenarios | 12, all rolled back and restored | verified |
| 8,640 checksum entries | 2,970 + 4,410 + 1,260 = 8,640, 0 mismatches | verified |
| 185/185 regression tests | `Ran 185 tests ... OK` | verified |
| 360 controller runs · 2,144 decisions · 8,576 candidate evaluations · guard 2,876 · floor 1,565 · feasible 5,348 | **450 controller runs · 2,721 decisions · 10,884 evaluations · guard 3,862 · floor 2,099 · feasible 6,629** | **discrepancy: the manuscript's count deduplicated the 90 run ids shared by the ablation and ramp stages and so omitted 90 runs. The manuscript (JP1) and CP2 were corrected on 2026-12-18; the qualitative conclusions are unchanged (no empty feasible set, largest feasible interval chosen except the first decision of each run, 0 rollbacks, only the event guard and the quality floor ever binding).** |
| 1,767 configuration applies | 473 + 979 + 315 = 1,767 | verified (a raw count of apply audits including the archived invalid attempts gives 1,822; 1,767 is the count for the included runs) |

## 4. Exclusions, and why

| Excluded | Reason |
|---|---|
| `.env` | contains Grafana SMTP credentials |
| `aws/`, `awscliv2.zip` | installed tooling, not research evidence |
| Superseded attempts of quarantined runs (`*-INVALID-*`, `*-ORPHAN-*`, `*-PARTIAL-*`) | not included runs; preserved in the original evidence tree. Registered: Stage 1, 13 entries (8 invalid, 1 second attempt, 3 partial, 1 failed); Stage 2, 14 entries (11 invalid runs / 12 attempts, 1 orphan, 1 reconciled); Stage 3, 0 |
| Runs excluded from the analysis | none: all 630 runs are INCLUDED, and the audits report `excluded_runs = []` |
| `research/` manuscripts and other project files | not evidence for this release; the papers are published separately |

## 5. Known identifiers inside the originals

The evidence is copied unmodified, so values that were present in it remain:

- **Remote target address `52.202.89.90`** (a public AWS address of the remote Node Exporter target)
  appears in 4,830 files: the per-run configuration snapshots and manifests. It is already published
  in the papers' tables and is not an internal address. The sanitised setup in the repository root
  uses `REMOTE_TARGET_HOST` instead.
- **Absolute host paths** (`/home/sarin/...`) appear in several archived JSON files. They are the
  original paths and are kept for traceability.
- **No** credential, private key, token, `.env` value or live domain name is present (scanned
  2026-12-18).

## 6. Regeneration status

| Artefact | Result |
|---|---|
| Figures: `_build_figures.py` | **8/8 regenerate to byte-identical PNGs** |
| Tables: `_build_tables.py` | **14 of 20 fragments regenerate byte-identically**. Six differ: five because of manual formatting or scope edits recorded in the change log (`tab_ablation`, `tab_arms`, `tab_instruments`, `tab_validity`, `tab_claims`); `tab_programme` differs because **the generator still emits the stale "640 runs"** caption while the manuscript says 630 --- the generator is the defect, and the manuscript's number is the verified one |
| Statistical analysis: `analyze_wato_v4_science.py` | the Stage-5 outputs in `analysis/` are its archived outputs; it requires the original environment and was not re-run here |
