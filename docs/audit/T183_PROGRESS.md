# T183 Progress — Strict Single-Accession Balance-Sheet Snapshot Boundary

## Status
**COMPLETE — FIXED — STRICT SNAPSHOT BOUNDARY ENFORCED.** Committed to `agent/t18-a03-m5-phase1a-fix2`.

## Baseline
Branch `agent/t18-a03-m5-phase1a-fix2`; parent HEAD `89b333359ba0f7b1a5290d6f0a93c36ba52e6d3d`; protected hashes
unchanged.

## Implementation
- `analysis/metric_reconciliation.py`: added `MetricObservation.availability` (copied in `observation_from_fact`);
  `MetricReconciliationStatus.CROSS_ACCESSION_AMBIGUOUS`; `BalanceSheetSnapshot` + `select_balance_sheet_snapshot`
  (target-period required; issuer; tz-aware cutoff availability; strict single accession; no backfill; deterministic
  order; candidates preserved). Exported in `__all__`.
- `analysis/evidence_context_builder.py`: `reconcile_balance_sheet_for_context` runs the snapshot boundary after the
  target-date guard and before cash/STI/debt/lease; refusal → single `TOTAL_DEBT` non-reconciled row
  (`SNAPSHOT_REFUSED: …`); success → `sec_obs = snapshot.observations` for every balance-sheet metric.

## Refusal behavior
`CROSS_ACCESSION_AMBIGUOUS` (new); reused `ISSUER_MISMATCH`, `ACCESSION_MISMATCH`, `PERIOD_MISMATCH`, `UNAVAILABLE`
(`CUTOFF_INVALID`/`AVAILABILITY_MISSING`/`NOT_AVAILABLE_AT_CUTOFF`/`NO_ELIGIBLE_OBSERVATIONS`). Report non-ok →
`DEBT_CASH_SOURCE_UNVERIFIED`.

## Tests
- New `tests/test_t183_strict_snapshot_selector.py`: 25 passed.
- Focused regression: 274 passed.
- Full suite: top-level 3969/21, stress 183/1, audit 1673/3 → **5825 passed / 25 skipped**.
- Ruff E4,E7,E9,F on changed files: All checks passed.

## Existing test adjustments (documented, stricter not weaker)
- t41 `test_wrong_cik_refused`: wrong CIK now refused at the snapshot boundary (whole snapshot) — assertion accepts
  any `ISSUER_MISMATCH`; removed two pre-existing unused imports from the changed file.
- t179 `test_resolvable_target_reaches_reconciliation`: spy moved to the new snapshot boundary; still asserts the
  resolved target `2026-09-30` reaches reconciliation.

## False-SOLVED
Cross-accession mixing refused before selection; no backfill; missing lineage/issuer/availability refused; amendments
not superseded (original+amendment → refused); refusal propagates to unqualified. No new SOLVED/QUALIFIED.

## Isolation
T174/T176/T179/T180/T139/T140/T142/T143, FCF evidence/qualification, share lineage, annual selection unchanged.

## Remaining blockers
Amendment supersession; filing-family inference; quarterly instant normalization; `balance_sheet:` producer; SEC
authenticity/signing. No merge/PR/deploy/signing.

## Repo
Only T183-authorized source/test/docs staged; pre-existing untracked T161–T182 docs preserved.
