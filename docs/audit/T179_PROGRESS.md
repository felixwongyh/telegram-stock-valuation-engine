# T179 Progress — Fail-Closed TTM Balance-Sheet Target-Date Contract

## Status
**COMPLETE — FIXED.** Narrow target-date resolver + fail-closed guards. No instant ingestion / filing-eligibility
/ producer added. Commit + push to `agent/t18-a03-m5-phase1a-fix2`.

## Baseline
Branch `agent/t18-a03-m5-phase1a-fix2`; parent HEAD `336d7de27d6086a5efa2ddf9006747a931609d94`; protected hashes
unchanged.

## Root cause
`ttm.period_end` is a label `'TTM(2026-09-30)'`; `_parse_date` → None → `reconcile_balance_sheet_for_context`
passed `period_end=None` to debt/cash selection and `reconcile_metric` skipped its period check; builder compared the
raw label string (misleading `CONTEXT_TTM_PERIOD_MISMATCH`).

## Fix
- New `resolve_ttm_target_date` (`analysis/evidence_context_builder.py`, exported): accepts exact `TTM(<ISO>)`,
  exact ISO, `date`/`datetime`; rejects None/empty/malformed/impossible/arbitrary text; no fallback.
- `reconcile_balance_sheet_for_context`: resolve target date; if unresolved → refusal report
  (`TOTAL_DEBT:UNAVAILABLE`, `TTM_TARGET_DATE_UNRESOLVED`) **before** any cash/debt selection.
- `build_qualification_context`: unresolved → `REJECTED CONTEXT_TTM_PERIOD_UNRESOLVED`; resolved-but-absent →
  `REJECTED CONTEXT_TTM_PERIOD_MISMATCH` (unchanged exact membership).
- Five-day slack policy untouched.

## Before/after (live AAPL)
`_parse_date('TTM(2026-09-30)')` = None → `resolve_ttm_target_date` = `date(2026,9,30)`; resolvable target reaches
reconciliation (`ok=False` only for no SEC facts, `unresolved_refusal=False`); `TTM()` → refuses
`TTM_TARGET_DATE_UNRESOLVED`.

## Tests
- T179 focused: 33 passed.
- Focused regression: 234 passed.
- Full suite: top-level 3929/21, stress 183/1, audit 1673/3 → **5785 passed / 25 skipped**.
- Ruff E4,E7,E9,F: All checks passed.

## Isolation
T174 D&A selector and T176 debt-overlap refusal unchanged (their tests pass). `_select_debt`, concept priorities,
duration normalization, TTM composition unchanged.

## Remaining blockers
Filing-eligibility/amendment/cross-accession policy; `balance_sheet:` producer; quarterly instant ingestion;
provider-vs-SEC period basis for the builder's exact-membership check; no signer/authenticity claim.

## Repo
Only T179 source/test/docs staged and committed; pre-existing untracked audit docs preserved. No merge/PR/deploy.
