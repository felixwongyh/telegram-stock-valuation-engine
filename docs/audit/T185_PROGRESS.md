# T185 Progress — Exact Single-Period Balance-Sheet Snapshot

## Status
**COMPLETE — FIXED — EXACT SNAPSHOT PERIOD ENFORCED.** Committed to `agent/t18-a03-m5-phase1a-fix2`.

## Baseline
Branch `agent/t18-a03-m5-phase1a-fix2`; parent HEAD `c694c7e0778a672f25912cbe78be122532e1ce97`; protected hashes
unchanged.

## Implementation (analysis/metric_reconciliation.py only)
- New status `MetricReconciliationStatus.MIXED_PERIOD`.
- `select_balance_sheet_snapshot`: (a) missing `period_end` on any observation → `PERIOD_MISMATCH`
  (`PERIOD_IDENTITY_MISSING`), fail closed; (b) after the retained accession is chosen, the retained observations
  must share exactly one `period_end`; otherwise `MIXED_PERIOD` (no nearest-period selection, no fact dropping).
  The ±5-day window, issuer, cutoff, accession and provenance checks are unchanged.

## T184 reproduction
Cash 2026-09-26 + debt 2026-09-30, target 2026-09-28, same accession → retained periods {2026-09-26, 2026-09-30}
→ `MIXED_PERIOD`; `reconcile_balance_sheet_for_context` → non-reconciled → `DEBT_CASH_SOURCE_UNVERIFIED`.

## Tests
- New `tests/test_t185_exact_snapshot_period.py`: 15 passed.
- Focused regression: 289 passed.
- Full suite: top-level 3984/21, stress 183/1, audit 1673/3 → **5840 passed / 25 skipped**.
- Ruff E4,E7,E9,F on changed files: All checks passed.

## False-SOLVED
Mixed period refused; no nearest-period pick; no fact dropping (candidates preserved); no backfill; refusal
propagates to unqualified. No new SOLVED/QUALIFIED.

## Isolation
T179/T180/T183 contracts, filing availability/cutoff, issuer identity, debt overlap, annual selectors, downstream
completeness unchanged.

## Remaining blockers
Amendment supersession; filing-family inference; quarterly instant normalization; `balance_sheet:` producer; SEC
authenticity/signing. No merge/PR/deploy/signing.

## Repo
Only T185-authorized source/test/docs staged; pre-existing untracked T161–T184 docs preserved.
