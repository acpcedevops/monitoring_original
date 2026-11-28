# CCTO Journal Manuscript Criteria Report

**Document name:** `CCTO_Journal_Manuscript_Criteria_Report`  
**Status:** criteria-compliance report and manuscript planning document. NOT SUBMISSION-READY.  
**Prepared from:** `Cloud_Monitoring_Journal_Manuscript_Guide.pdf` and measured artifacts under `ccto-research/results/`.

This report applies every criterion in the sample manuscript guide to the CCTO research artifacts. It does not convert missing, excluded, or unvalidated evidence into results.

## 1. Journal selection

| Criterion | Journal of Cloud Computing | Cluster Computing | Current status |
|---|---|---|---|
| Publisher model | Fully open access | Hybrid | Recorded; official pages must be rechecked before submission |
| Scope fit | Strong fit for cloud monitoring and cloud-system optimization | Stronger only with substantial multi-node/cluster evidence | Journal of Cloud Computing is the more direct fit for current evidence |
| Author instructions | Double-line spacing, page/line numbering, editable source, Springer LaTeX encouraged | Springer LaTeX template with `[iicol]` recommended, Word accepted, compiled PDF + source | Formatting not yet applied |
| Abstract/keywords | Follow article type instructions | 100–150 words, 4–6 keywords | Placeholder draft exists; final abstract not written |
| Cost note | APC listed in guide as £1,340 / US$1,890 / €1,490, subject to change | Check Open Choice only if choosing open access | Fees not rechecked at submission time |
| Indexing/quartile | Recheck official sources at submission | Recheck official sources at submission | NOT VERIFIED |

Recommendation: use **Journal of Cloud Computing** unless a full multi-node scale study is completed.

## 2. Suggested title

Current working title in `reports/paper_draft.md`:

> Cost-Constrained and Quality-Aware Telemetry Optimization for Cloud Infrastructure Monitoring: An Open-Source Implementation Using Node Exporter, OpenTelemetry Collector, VictoriaMetrics and Grafana with AWS CloudWatch Benchmarking

Guide-aligned alternative:

> Design and Experimental Evaluation of a Cost-Constrained Adaptive Monitoring Controller for Cloud Infrastructure

The cluster-specific alternative title must not be used because multi-node scalability is not measured.

## 3. Recommended manuscript structure

| Section | Required content | Current status | Evidence or gap |
|---|---|---|---|
| Title page | Title, authors, affiliations, corresponding author, ORCID | Placeholder only | Author placeholders in `reports/paper_draft.md` |
| Abstract | Problem, gap, method, setup, key numerical results, conclusion | NOT SUBMISSION-READY | Measured headline results are unavailable; quality proxy failed validation |
| Keywords | 4–6 relevant terms | Draft exists | Final keyword set not selected |
| 1. Introduction | Monitoring problem, fixed-interval limitations, gap, contributions, organization | Draft sections exist | Must be rewritten around validated claims only |
| 2. Related Work | Critical comparison of monitoring, adaptive sampling, TSDB and cloud-provider work | Partial | `documentation/literature_gap.md` exists; citations/DOIs require verification |
| 3. Problem Definition and RQs | Workload, resources, constraints, objectives, explicit RQs | Defined | CCTO cost model and guardrails in `documentation/phase3_ccto.md` |
| 4. Proposed Framework | Architecture, OTel path, controller, VM storage, Grafana, event logic, algorithm | Partially complete | Framework diagram added to work report; pseudocode exists in controller documentation |
| 5. Experimental Methodology | Host/VM specs, versions, workloads, baselines, repeats, warmup, collection | Partially complete | Local-only runs are documented; remote/cloud controlled methodology not completed |
| 6. Results and Analysis | Sample reduction, detection, storage, overhead, latency, variability | Incomplete | Measured operational results exist; quality and benefit results do not |
| 7. Discussion | Trade-offs, thresholds, scalability, threats, limitations | Partial | Quality validation failure documented; scalability NOT VERIFIED |
| 8. Conclusion and Future Work | Answer RQs with measured evidence; limitations and next work | Placeholder | RQs cannot be answered until validation succeeds |
| Declarations/References | Funding, conflicts, contributions, availability, ethics, verified references | Placeholder | Not completed |

## 4. Experimental plan criteria

| Dimension | Guide requirement | Current evidence | Status |
|---|---|---|---|
| Monitoring efficiency | Samples/points ingested and reduction percentage, baseline vs proposed | Local fixed runs and 4 applied CCTO runs exist; default/no-dwell/no-rollback selected 15s, no-hysteresis selected 20s | Operational data exists; reduction percentage not claimed |
| Event quality | Detection rate, missed events, detection delay by workload/threshold | Corrected CPU-rate validation gave holdout recall `0.1667`; CCTO recall `0.0` at threshold 80.0 | FAILED VALIDATION |
| Storage | Database disk growth, bytes/sample, retention | VM path identified; scoped sudo for `du` still failed from agent session | NOT VERIFIED |
| System overhead | Collector/controller CPU and memory, average and peak | CCTO CPU mean ranged `46.665–88.428` percent; RSS peak ranged `552394752–560787456` bytes | MEASURED; not normalized as benefit |
| Performance | Ingestion latency, query latency, dashboard response | Query p50 ranged `1.078–1.3025` ms and p95 ranged `2.4505–2.9863` ms in CCTO runs | MEASURED for query latency; ingestion/dashboard latency NOT VERIFIED |
| Robustness | False triggers, oscillation, recovery, hysteresis/cooldown | Hysteresis blocks recorded; dwell and rollback implemented; false positives observed | IMPLEMENTED; robustness claim not supported |
| Scalability | Increase nodes and report trend | One local target plus one CloudWatch observation only | NOT VERIFIED |

### Minimum experiment matrix

| Scenario | Required workload | Current status |
|---|---|---|
| S0 | Idle / normal workload | LOCAL01 includes idle and normal runs |
| S1 | CPU load steps 30/50/70/85% | Partial: idle, normal, cpu_spike only; no four-step ladder |
| S2 | Memory pressure | Implemented in workload generator; not run |
| S3 | Disk I/O stress | Implemented in workload generator; not run |
| S4 | Network throughput/latency load | Implemented in workload generator; not run |
| S5 | Mixed workload | Not run |
| S6 | Multi-node scale test | Not run; no cluster claim allowed |

## 5. Equations and reporting discipline

| Metric | Guide formula | Current reporting status |
|---|---|---|
| Sample reduction (%) | `100 × (1 − proposed sample count / baseline sample count)` | Not claimed because all CCTO runs are exploratory and the quality proxy is invalid |
| Detection rate (%) | `100 × detected injected events / total injected events` | Corrected holdout CPU-spike detection rate `16.67%`; below acceptance |
| Missed-event rate (%) | `100 × missed injected events / total injected events` | Corrected holdout missed-event rate `83.33%` |
| Relative overhead (%) | `100 × (proposed resource use − baseline resource use) / baseline resource use` | Not claimed; monitored process overhead was measured but not converted to relative benefit |
| Detection delay | Detection timestamp − event start | Collected for runs, but unusable as headline due failed event quality |

Reporting discipline applied:

- Ground truth files are stored as `events.csv` per run.
- Raw exports are stored as `raw_samples.csv` per run.
- Exact configuration snapshots and checksums are stored per run.
- Included rows are marked `VERIFIED`; excluded pilot and CloudWatch rows remain excluded.
- Negative findings are retained: quality validation failed and CCTO results are exploratory.

## 6. What makes the work publishable

| Guide criterion | Current status | Evidence or required action |
|---|---|---|
| One precise technical novelty | Defined | CCTO controller: cost-constrained, quality-aware, hysteresis/dwell/rollback, audited local apply |
| Controller specified mathematically or pseudocode | Partial | `experiment/ccto.py` and `documentation/phase3_ccto.md`; paper pseudocode still needed |
| Meaningful baselines | Partial | Fixed 5s/10s/15s/30s local intervals exist; threshold-only and reproducible adaptive baselines not implemented |
| Ablation tests | Complete at operational level | Default, no-hysteresis, no-dwell, no-rollback applied and measured; not usable as quality benefit due proxy failure |
| Independent repetitions | Partial | 33 included local baseline runs; 45 local plan runs remain pending; CCTO has one run per policy |
| Scripts/configs/datasets published | Partial | GitHub dev branch has PDFs only; research source is local and must be pushed or anonymized before submission |
| No fabrication | Satisfied | All nonexistent or unverified values are marked `NOT VERIFIED`, `EXCLUDED`, or `NOT VALIDATED` |

## 7. Journal-specific submission checks

### Journal of Cloud Computing

- Double-line spacing, page and line numbering: NOT APPLIED.
- SI units: mostly used in measured fields; final manuscript must standardize units.
- Editable DOCX/LaTeX source: DOCX exists; final formatted source not prepared.
- Required Availability of Data and Materials section: not written.
- APC and waiver/funding options: not rechecked at submission time.

### Cluster Computing

- Springer template with `[iicol]`: NOT APPLIED.
- Decimal headings with no more than three levels: NOT APPLIED.
- Abstract 100–150 words and 4–6 keywords: not completed.
- Numbered square-bracket references: not completed.
- Statements and Declarations after References: not completed.
- Editable source plus compiled PDF: source exists locally; submission bundle not prepared.

## 8. Pre-submission checklist

| Checklist item | Status |
|---|---|
| Research question and novelty explicit | PARTIAL |
| Related work includes recent primary research and critical comparison | NOT COMPLETE |
| Every result comes from reproducible experiments | PARTIAL: local results are reproducible; final headline results are not available |
| Baselines fairly configured and documented | PARTIAL: local fixed intervals are documented; full matrix incomplete |
| Figures readable and referenced in text | COMPLETE for work report figures; manuscript references incomplete |
| Tables include units, definitions and conditions | PARTIAL: evidence tables include paths and statuses; final manuscript tables not prepared |
| Statistical variation and limitations reported | NOT COMPLETE: repeats are partial and confidence intervals not computed |
| Data/code availability statement accurate | NOT WRITTEN |
| All citations verified and DOIs checked | NOT COMPLETE |
| All authors approve manuscript and order | NOT COMPLETE |
| Journal scope, indexing/quartile, fees and author instructions rechecked | NOT COMPLETE |

## 9. Evidence currently available

| Evidence | Status | Source |
|---|---|---|
| 33 included local fixed-interval baseline runs | VERIFIED, PARTIAL MATRIX | `results/processed/master_results.csv`; `results/raw/EXP-20261128T090000Z-LOCAL01/` |
| 4 applied CCTO and ablation runs | VERIFIED OPERATIONALLY, EXPLORATORY | `results/raw/EXP-20261128T100000Z-CCTOLOCAL01/`; `results/processed/ccto_experiment_log.jsonl` |
| Framework plus CCTO mechanism figure | COMPLETE | `reports/figures/ccto_framework/ccto_framework.png` |
| Fixed vs CCTO result figure | COMPLETE, EXPLORATORY | `reports/figures/ccto_results_comparison/fixed_vs_ccto.png` |
| Corrected CPU-rate quality validation | FAILED | `documentation/quality_validation_protocol.md`; `results/processed/cpu_quality_recheck.json` |
| CloudWatch basic 5-minute observation | VERIFIED OBSERVATION, EXCLUDED | `results/raw/EXP-CW-20261128/RUN-CW-BASIC-5M-002/` |
| CloudWatch pricing API access | ACCESS VERIFIED, NO COST RESULT | `scripts/collect_cloudwatch.py`; pricing probe artifacts |
| Storage delta | NOT VERIFIED | scoped sudo for VM data path still failed |

## 10. Conclusion

The current artifact package satisfies the guide’s requirements for honest planning, architecture documentation, experiment logging, ablation execution, audited controller decisions, and figure provenance. It does **not** yet satisfy the requirements for a submission-ready journal manuscript because the quality proxy failed validation, the full experiment matrix is incomplete, cost and storage results are unavailable, citations are unresolved, and journal formatting/declarations are not completed.
