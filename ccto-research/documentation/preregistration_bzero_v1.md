# B-Zero Preregistration v1

- Scope: local-only B-Zero, $0 AWS. No CloudWatch/cost comparator headline claims. No remote config changes; `REMOTE_TARGET_HOST:9100` remains 15s if present.
- Primary quality signal (G2 redesign): `ccto_workload_event_active` from scheduled workload, positive/negative labeled windows. Q1 window design: 180s run, positive 15-75s, negative 90-150s (>=3x 15-30s scrape), 1s capture, threshold>=0.5, match 30s, min 1s.
- Acceptance: recall >= 0.8, false positive rate == 0.0, fresh holdout no tuning. G2 live validation PASS recorded in `results/processed/g2_validation_live.json`.
- G1 storage: requires verifiable command/API provenance; if not verifiable => NOT VERIFIED, no storage claim.
- G3 matrix: 180s measured, 120s warmup, 60s cooldown, >=5 repeats/cell, fixed L1-L5 + CCTO default/ablations, randomized no-overlap.
- G4: artifact-cited claims only; unresolved citations/placeholders removed; declarations/availability/ethics complete.
- Stop rule: G2 fail on fresh holdout => no quality-aware Q1 headline claim; negative/exploratory only.
