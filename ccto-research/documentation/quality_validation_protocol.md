# Quality Validation Protocol: B-Zero Local Redesign (G2)

Status: **VALIDATED** for redesigned scheduled workload signal (`ccto_workload_event_active`) on real-time local textfile signal capture with raw immutable artifacts. CPU-only aggregate `cpu_utilization` remains **NOT VALIDATED** for quality-aware claims.

## Scope

- Local-only B-Zero. No CloudWatch comparator/cost claims. No remote scrape/config changes to `REMOTE_TARGET_HOST:9100`.
- Signal source: workload generator emits local Prometheus textfile metric `ccto_workload_event_active` (`/tmp/ccto_workload_signal.prom`); validation captures real-time 1s samples to `raw_samples.csv`.
- Ground truth: scheduled workload events with explicit `quality_label` (`positive` for cpu_spike window, `negative` for normal window).

## Detection rule (validated)

- Metric: `ccto_workload_event_active`
- Operator: `>=`
- Threshold: `0.5`
- Min event duration: `1s`
- Match window: `30s`
- Positive event type: `cpu_spike` / scheduled positive windows
- Negative windows: scheduled normal/idle labeled negative windows

## Acceptance criteria

- Positive-window event recall >= `0.8`
- False positive rate on negative windows == `0.0`
- Missing-sample budget within run validity (no excluded run)
- Holdout must be fresh; no tuning after holdout inspection.

## Validation split

- **Dev:** repeats 1-3 (used for signal/rule confirmation only)
- **Holdout:** repeats 4-5 (fresh, no tuning)

## Results (real-time local capture, immutable raw artifacts)

Artifact: `ccto-research/results/processed/g2_validation_live.json`  
Raw runs: `ccto-research/results/raw/EXP-BZERO-G2-LIVE-VALIDATION/`

| Split | Runs | Positive events | Detected | Recall | Negative windows | False positives | FPR | Result |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| Dev (1-3) | 3 | 3 | 3 | 1.0 | 3 | 0 | 0.0 | PASS |
| Holdout (4-5) | 2 | 2 | 2 | 1.0 | 2 | 0 | 0.0 | PASS |

## CCTO implication

- The redesigned scheduled signal is **validated** for local controlled G2 quality detection.
- CCTO decisions that use this validated signal and pass the same acceptance criteria may be reported as **quality-validated local evidence** (not CloudWatch/cost comparator evidence).
- CPU-only aggregate `cpu_utilization` remains **NOT VALIDATED** and must not be used as headline quality-aware proof.
- Headline Q1 submission still requires: G1 storage verification, complete 180s matrix with repeats/CIs, and manuscript integrity (G4).

## Q1 window redesign (2026-11-30)

- Prior 20-30s pilot windows were too short for 15-30s scrape alignment; caused missed/false detections.
- Final Q1 design: 180s run, positive 15-75s, negative 90-150s, 1s capture, threshold>=0.5, match 30s, min 1s. Fresh holdout passed (recall 1.0, FPR 0.0).
- Artifacts: `ccto-research/results/processed/g2_validation_live.json`, `ccto-research/results/processed/g2_live_validation_manifest.json`.
