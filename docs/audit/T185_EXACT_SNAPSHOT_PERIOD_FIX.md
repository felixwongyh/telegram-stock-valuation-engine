# T185 — Exact Single-Period Balance-Sheet Snapshot

**Verdict: FIXED — EXACT SNAPSHOT PERIOD ENFORCED.**

T184 confirmed one snapshot could carry multiple actual `period_end` values (e.g. cash 2026-09-26, debt 2026-09-30,
target 2026-09-28) while still passing the T183 single-accession policy, because the ±5-day window admitted both
periods. T185 requires exactly one distinct `period_end` in the retained accession and refuses otherwise with
`MIXED_PERIOD` — no nearest-period selection, no fact dropping, no cross-accession backfill.

---

## 1. Baseline
- Branch `agent/t18-a03-m5-phase1a-fix2`; parent HEAD `c694c7e0778a672f25912cbe78be122532e1ce97`.
- Worktree: only pre-existing untracked audit docs (T161–T184); no tracked modifications.
- Protected hashes unchanged (`valuation_qualification.py` c3ed1aa0, `fcf_evidence_bundle.py` cf50fa75,
  `nwc_derivation.py` 2a36c253, `quarterly_fact_normalizer.py` 375cf515, `ttm_composer.py` 70865b50,
  `test_valuation_qualification.py` 1adc6f94).

## 2. Exact period contract (narrow change in `analysis/metric_reconciliation.py`)
`select_balance_sheet_snapshot` unchanged through the T183 checks (target period required; ±5-day window; issuer;
tz-aware cutoff availability; strict single accession). Two additions:

1. **Missing period identity fails closed** (after the target-period check, before the window): any observation with
   `period_end is None` → `REJECTED` `PERIOD_MISMATCH` (`PERIOD_IDENTITY_MISSING`). It is never silently excluded.
2. **Exact single period** (after the retained accession is chosen): `periods = {o.period_end for o in retained}`;
   `len(periods) != 1` → `REJECTED` **`MIXED_PERIOD`** (detail lists the distinct periods). The retained accession's
   observations must share exactly one `period_end`. No nearest-period selection, no dropping facts from the other
   period, no backfill.

New status: `MetricReconciliationStatus.MIXED_PERIOD` (verified=False). Reused: `PERIOD_MISMATCH` (missing period
identity). The ±5-day window, issuer, cutoff, accession, provenance and debt/overlap checks are unchanged.

## 3. T184 reproduction (now refused)
Cash `period_end=2026-09-26`, debt `period_end=2026-09-30`, target `2026-09-28`, same accession, both within ±5 days:
- window keeps both; issuer ok; cutoff ok; one accession (`acc-A`);
- retained periods = `{2026-09-26, 2026-09-30}` → **`MIXED_PERIOD`**; `candidates` preserves all four observations;
- `reconcile_balance_sheet_for_context` returns a non-reconciled `TOTAL_DEBT` row → `DEBT_CASH_SOURCE_UNVERIFIED`.

## 4. Tests and quality
- New `tests/test_t185_exact_snapshot_period.py`: **15 passed** — one-period accepted; same-accession two periods →
  `MIXED_PERIOD`; T184 reproduction refused; no-nearest-period; cross-accession precedence (different periods and same
  period → `CROSS_ACCESSION_AMBIGUOUS`); outside-window excluded; exact-target multiple concepts downstream OK;
  missing period_end refused; order-permutation determinism; duplicate same-period preserved; integration mixed-period
  refused; integration single-period reconciles.
- Focused regression (T185, T183, T179, T180, T41, T174, T43, T49, T37, T47, T76, T104, qualification): **289 passed**.
- Full suite: top-level **3984 passed / 21 skipped**; stress **183 passed / 1 skipped**; audit **1673 passed /
  3 skipped** → **5840 passed / 25 skipped, 0 failed**.
- Ruff `E4,E7,E9,F` on changed files: **All checks passed**.

## 5. False-SOLVED analysis
- A single accession can no longer produce a mixed-period snapshot (`MIXED_PERIOD`).
- The T184 reproduction now refuses; no nearest-period auto-selection; no facts dropped to manufacture consistency
  (`candidates` preserved); no older-period/cross-accession backfill.
- Refusal propagates to `MaterialMetricReport.ok == False` → `DEBT_CASH_SOURCE_UNVERIFIED` (unqualified).
- No new SOLVED/QUALIFIED outcome; product not claimed production-ready.

## 6. Regression boundaries preserved
T179 `resolve_ttm_target_date` and ±5-day tolerance; T180 missing/invalid TTM target-date refusal; T183 strict
single-accession rule; filing availability/cutoff; issuer identity; debt concept overlap; annual income-statement
selectors; downstream metric completeness — all unchanged (their suites pass).

## 7. Remaining blockers (out of T185 scope)
Amendment supersession; filing-family inference; quarterly instant-fact normalization; a real `balance_sheet:`
producer; SEC authenticity/signing. No merge/PR/deploy/signing.

**No SOLVED. No QUALIFIED. Not production-ready.**
