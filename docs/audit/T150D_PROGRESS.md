# T150D Progress — Role B independent re-audit of T150C lineage repair

## Status: complete — verdict ACCEPT. All three T150B false-accept paths CLOSED and independently reproduced as refused. Fiscal-period/source identity now adequately validated.

## Verified
- Integrity: HEAD fd99f4f; T149 bundle cf50fa75 (was 40d8d084), test 1d1e559c (was 0f818003), both untracked; protected unchanged (filing_facts b847cdd2, normalizer 375cf515, ttm_composer 70865b50, fcf_composer 82a2c51a, valuation_qualification 598730d4, nwc_derivation 2a36c253). Worktree dirty (accumulated T-series M baseline). No destructive git; no commit/push.
- _validate_component: required_ends={q.period_end}∪{q.period_start-1day non-Q1} -> UNRELATED_SOURCE; Q1 cur.period_start==q.period_start + 0<dur<350; Q2/Q3/Q4 prior=by_end[q.period_start-1day], cur.period_start==prior.period_start, Q4 dur>=350 else 0<dur<350; duplicate -> DUPLICATE_SOURCE_PERIOD. _ANNUAL_DAYS=350.
- Probes: P0 ok; P1 -> EBIT_Q1_PERIOD_START_MISMATCH; P1b -> EBIT_Q2_PERIOD_START_MISMATCH; P2c -> EBIT_UNRELATED_SOURCE; Q4 malformed duration -> EBIT_Q4_PERIOD_START_MISMATCH; duplicate -> EBIT_DUPLICATE_SOURCE_PERIOD; Q1 over-long -> EBIT_Q1_PERIOD_START_MISMATCH. Positive controls (valid/cross-FY) still accepted.
- Tests: focused T149 38; targeted 153; full [a-m] 772/19 + [n-z] 3008/2 = 3780 passed / 21 skipped / 0 failed; ruff clean.

## Notes
- Raw SecProvenance has no fiscal_year/quarter field -> fiscal identity = dates+accession; correct-dates-wrong-identity not representable (no gap).
- _ANNUAL_DAYS=350 is a fail-closed annual detector (52/53-week >=364 passes; short transitions refused; ~351-day is annual-length, no false-accept).

## Status preserved
No source/test changes; no qualification API modified; no production ingestion; no trust minted; T151 not started. No remaining false-accept path; no amendment required.
