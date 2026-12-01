# B-Zero CCTO: Existing Framework vs Redesign Plan

## Comparison

| Dimension | Existing framework (current state) | B-Zero Redesign Plan | Benefit of redesign |
|---|---|---|---|
| **Scope / claims** | Mixed local + CloudWatch benchmarking/cost-comparator language in `reports/paper_draft.md`, criteria/publication docs; CW observation exists but excluded. | Strict local-only B-Zero; CloudWatch only historical/excluded, never headline comparator/cost claim. | Removes unsupported $0-AWS-risk claims; scope matches measurable evidence. |
| **Quality signal** | CPU-only aggregate rate proxy in `experiment/quality.py`; **NOT VALIDATED** (holdout cpu_spike recall 0.1667, idle/normal FP, CCTO recall 0.0). | Pre-registered separable signal redesign (workload/event-ground-truth tied), dev/holdout split; CPU-only aggregate = No-Go. | Prevents invalid quality-aware claim; creates a real pass/fail path for defensible evidence. |
| **Control safety** | `experiment/ccto.py:propose_collector_yaml()` rewrites every `scrape_interval`; remote-unchanged/rollback verification can be hardened. | Rewrite only local `node_exporter` job; verify remote `198.51.100.9:9100` stays 15s; rollback verifies restored backup/checksum/interval. | Protects local-only boundary and reduces config-drift risk. |
| **Storage evidence** | `storage_bytes_delta` NOT VERIFIED (`du -sb` permission denied; `sudo -n` needs password). | Verifiable before/after measurement with command/API provenance/attribution; if unavailable, explicitly NOT VERIFIED. | No fabricated storage claim; enables defensible storage metric only when verifiable. |
| **Evidence integrity** | `scripts/recompute_cpu_quality.py` recomputes and updates stored summaries/master; mutation risk. | Immutable/versioned derived outputs, checksums/manifests; raw exports never silently overwritten. | Stronger auditability/reproducibility for review. |
| **Experiment design** | 60s screening; 33 included local baselines + 4 exploratory CCTO runs; 1 run/policy; 45 Phase A pending; no 180s headline matrix/CIs. | Pre-registered 180s matrix: fixed L1-L5 + CCTO default + 3 ablations, >=5 valid repeats/cell, randomized/no-overlap, CIs/stats. | Statistically defensible; suitable for submission-quality comparison if gates pass. |
| **Manuscript readiness** | NOT SUBMISSION-READY: placeholders, unresolved citations, missing pre-reg/declarations/stats/format, scope contradictions. | B-Zero scrub, artifact-cited claims only, resolved citations/DOIs or removal, pre-reg/ethics/data availability/declarations. | Lower desk-reject/integrity risk; clear submission package. |
| **Decision governance** | Exploratory operational results can be misinterpreted as headline success. | Explicit Go/No-Go gates G0-G4; G2 fail = negative/exploratory only. | Saves effort; prevents overclaim; gives clear stop/pivot rule. |

## Key Benefits of Choosing Redesign

- **Defensible claims:** Every headline claim maps to measured `experiment_id/run_id` artifact; no unvalidated quality-aware or CW/cost comparator claim.
- **Reuses existing work:** Keeps working components (`ccto.py` control logic, local apply/audit, runner, configs, report pipeline, existing raw artifacts) and fixes their gaps instead of restarting from zero.
- **Safety/compliance:** Enforces local-only boundary, no remote config changes, no AWS API/cost calls, no secrets in artifacts.
- **Higher Q1 readiness potential:** Pre-registration, validated signal, repeats/CIs, immutable evidence, and clean manuscript packaging address major reviewer concerns. No acceptance guarantee.
- **Honest failure handling:** If G2 fails, you get a clear negative/exploratory result with root cause - not a misleading “successful” CCTO claim.

## G2 Fail Implication (Critical)

- **G2 fail = no meaningful Q1 headline result for quality-aware CCTO.** The work cannot defensibly claim cost-constrained *and quality-aware* optimization.
- **Allowed outcome:** negative/exploratory evidence only, fully documented. No positive headline/success manuscript.
- **Retry requires:** new signal redesign + new pre-registration + fresh holdout (no tuning on failed holdout).
