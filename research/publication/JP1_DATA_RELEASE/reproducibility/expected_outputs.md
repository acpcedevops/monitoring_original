# Expected outputs

Produced by the layout and commands in `execution_instructions.md`, executed on 2026-12-18.

## Tables (`_build_tables.py`)

20 table fragments are written. Against the 11 fragments shipped in `tables/`:

| Outcome | Count | Fragments |
|---|---:|---|
| Byte-identical | **5** | `tab_policy`, `tab_decision`, `tab_trajectory`, `tab_faults`, `tab_integrity` |
| Differ | 6 | see below |

| Fragment | Why it differs |
|---|---|
| `tab_ablation` | column widths were adjusted by hand to remove an overfull box |
| `tab_arms` | `\tabcolsep` added by hand to fit the column |
| `tab_instruments` | `\tabcolsep` added by hand |
| `tab_validity` | rewritten from the per-stage archive registers (the generator emits the older wording) |
| `tab_claims` | rewritten for the JP1 claim set (the generator emits the all-objectives claim set) |
| `tab_programme` | **the generator still emits "640 runs"**; the manuscript says 630, which is the verified figure |

The last row is a defect in the generator, not in the manuscript: a reader who regenerates the
table will see 640 and should know that 640 is wrong (the evidence base is 630 runs + 12 fault
scenarios = 642 units).

## Figures (`_build_figures.py`)

8 figures are written, each as a PDF and a PNG. Compared with the figures generated from the
original evidence tree, the **8 PNGs are byte-identical** (0 of 8 changed). The PDFs embed a
creation timestamp and are therefore not byte-comparable; their content is the same.

## Analysis outputs

`analysis/` holds the archived Stage-5 outputs. They are reproduced by `analyze_wato_v4_science.py`
only in the original environment; the script is included for inspection, not re-run here.
