# T180 Progress — Close Missing TTM Target-Date Bypass

## Status
**COMPLETE — FIXED.** Narrow fail-closed guard for `ttm.period_end=None`/unresolved in
`_validate_context`. No filing-eligibility / instant-ingestion / producer work. Commit + push to
`agent/t18-a03-m5-phase1a-fix2`.

## Baseline
Branch `agent/t18-a03-m5-phase1a-fix2`; parent HEAD `ff65a65210d924ca54d7804c0905b921a4938c8d` (T179);
protected hashes unchanged.

## Root cause
`if ttm is not None and ttm_period_raw is not None:` in `_validate_context` skipped the TTM target-date check when
`ttm` existed but `period_end` was `None`/empty.

## Fix
- `_validate_context` TTM block → `if ttm is not None:`; resolve via `resolve_ttm_target_date`; refuse
  `CONTEXT_TTM_PERIOD_UNRESOLVED` when unresolved. (Missing TTM object stays fail-closed earlier via
  `currency_consistency` → `CURRENCY:TTM_CURRENCY_MISSING`.)
- Share-period check now resolves the TTM label via `resolve_ttm_target_date` (valid label compares as its date;
  unresolved label falls through to `CONTEXT_TTM_PERIOD_UNRESOLVED`). No test relied on the old label mismatch.

## Before/after (pytest harness, real entry point)
`None`/`""`/malformed → `REJECTED CONTEXT_TTM_PERIOD_UNRESOLVED`; valid `TTM(2023-12-31)` → `QUALIFIED`;
valid ISO → `QUALIFIED`; resolved-different → `REJECTED` (period rejection); missing TTM →
`REJECTED CURRENCY:TTM_CURRENCY_MISSING`. None reach `QUALIFIED` except valid targets.

## Tests
- T180: 15 passed. T179: 33 passed. Focused regression: 249 passed.
- Full suite: top-level 3944/21, stress 183/1, audit 1673/3 → **5800 passed / 25 skipped**.
- Ruff E4,E7,E9,F: All checks passed.

## Isolation
`_select_debt`/T176, T174 D&A, TTM composition, duration normalization, SEC extraction, filing eligibility,
instant ingestion, `balance_sheet:` producer, five-day policy — unchanged.

## Noted limitation
`CONTEXT_TTM_PERIOD_MISMATCH` is shadowed by `SHARE_PERIOD_MISMATCH` for `share_basis="ttm"` (both fail closed).
Provider-vs-SEC fiscal-calendar period basis remains a separate task. No signer/authenticity claim.

## Repo
Only T180 source/test/docs staged and committed; pre-existing untracked audit docs preserved. No merge/PR/deploy.
