# T183 — Strict Single-Accession Balance-Sheet Snapshot Boundary

**Verdict: FIXED — STRICT SNAPSHOT BOUNDARY ENFORCED.**

A balance-sheet snapshot (cash, short-term investments, debt, finance lease) can no longer be assembled from more
than one SEC accession. `select_balance_sheet_snapshot` requires one eligible accession at the target period for the
whole snapshot and refuses (never mixes, never backfills, never picks the newest) otherwise. The boundary is wired
into `reconcile_balance_sheet_for_context` before any cash/STI/debt/lease selection, so a snapshot refusal
propagates as a non-reconciled (unqualified) result. No new SOLVED/QUALIFIED outcome is introduced.

---

## 1. Baseline
- Branch `agent/t18-a03-m5-phase1a-fix2`; parent HEAD `89b333359ba0f7b1a5290d6f0a93c36ba52e6d3d`.
- Worktree: only pre-existing untracked audit docs (T161–T182); no tracked modifications.
- Protected hashes unchanged (`valuation_qualification.py` c3ed1aa0, `fcf_evidence_bundle.py` cf50fa75,
  `nwc_derivation.py` 2a36c253, `quarterly_fact_normalizer.py` 375cf515, `ttm_composer.py` 70865b50,
  `test_valuation_qualification.py` 1adc6f94).

## 2. Integration path (actual call graph)
`models.reverse_dcf` → `analysis.evidence_context_builder.build_qualification_context` →
`_validate_context` → `reconcile_balance_sheet_for_context` (`analysis/evidence_context_builder.py:1197`):
- `period_end = resolve_ttm_target_date(...)` (`:1222`); `cik = data.cik`; `sec_obs = _balance_sheet_sec_observations(context)` (`:1224`).
- **T183 boundary inserted** (`:1248-1272`): `select_balance_sheet_snapshot(sec_obs, target_period=period_end,
  expected_cik=cik, cutoff=context.cutoff)`; on refusal → a single `MetricReconciliation(TOTAL_DEBT, status, detail="SNAPSHOT_REFUSED: …")`;
  on success → `sec_obs = snapshot.observations`.
- Cash/STI (`:1274+`), debt (`select_mutually_exclusive_debt`, `:1325`), finance lease (`:1360`) all consume the
  **same** `snapshot.observations` — no metric can select a different accession.

`select_balance_sheet_observations` (`analysis/metric_reconciliation.py:1019`) returns **all** same-period matches
(the caller sums) with **no accession check** — the pre-T183 mixing risk. `select_mutually_exclusive_debt` already
refuses duplicate families; `MetricObservation` already carried `accession`/`cik`/`form`/`filed`.

## 3. Selector contract — `select_balance_sheet_snapshot`
Added to `analysis/metric_reconciliation.py` (`BalanceSheetSnapshot` + `select_balance_sheet_snapshot`), plus
`MetricObservation.availability` (copied from `FilingFactObservation.availability` in `observation_from_fact`) and a
new status `CROSS_ACCESSION_AMBIGUOUS`.

Ordered, fail-closed checks:
1. **Target period required** — `target_period is None` → `PERIOD_MISMATCH` (`TARGET_PERIOD_REQUIRED`). Never infers
   the period from the latest observation.
2. **Target-period filter** — retain only observations within the 5-day slack of `target_period`; none → `UNAVAILABLE`
   (`NO_ELIGIBLE_OBSERVATIONS`). Never substitutes an older period.
3. **Issuer consistency** — when `expected_cik` is supplied, every fact's CIK must match; a missing CIK → `ISSUER_MISMATCH`
   (`ISSUER_MISSING`); no `expected_cik` still requires a non-empty, single issuer (`ISSUER_MISMATCH` on multiple).
4. **Filing availability** — when `cutoff` is supplied (tz-aware required; else `CUTOFF_INVALID` → `UNAVAILABLE`), every
   fact needs a tz-aware `availability <= cutoff`; missing/naive → `UNAVAILABLE` (`AVAILABILITY_MISSING`); after
   cutoff → `UNAVAILABLE` (`NOT_AVAILABLE_AT_CUTOFF`). Never uses period_end as availability.
5. **Strict accession consistency** — a missing accession → `ACCESSION_MISMATCH` (`ACCESSION_MISSING`); more than one
   eligible accession → **`CROSS_ACCESSION_AMBIGUOUS`** (no newest/string-ordering/equal-value heuristic).
6. **Retain one accession** — exactly one accession → only its observations, deterministically ordered. `candidates`
   always carries every observation considered (nothing dropped before the refusal is recorded).

**No backfill:** the retained subset is the only input to downstream selectors; a metric absent from the retained
accession is refused downstream (`UNAVAILABLE`), never filled from another/older accession.

## 4. Refusal behavior
- New code: `MetricReconciliationStatus.CROSS_ACCESSION_AMBIGUOUS` (verified=False).
- Reused: `ISSUER_MISMATCH`, `ACCESSION_MISMATCH`, `PERIOD_MISMATCH`, `UNAVAILABLE` (`CUTOFF_INVALID` /
  `AVAILABILITY_MISSING` / `NOT_AVAILABLE_AT_CUTOFF` / `NO_ELIGIBLE_OBSERVATIONS`).
- The reconciler returns a single `TOTAL_DEBT` refusal with `detail="SNAPSHOT_REFUSED: …"`; `MaterialMetricReport.ok`
  is False → the model surfaces `DEBT_CASH_SOURCE_UNVERIFIED` (existing fail-closed path). No zero/default value,
  no successful reconciliation.

## 5. Existing test adjustments (documented, not weakened)
- `tests/test_t41_debt_cash_source_qualification.py::TestCash::test_wrong_cik_refused`: a wrong CIK is now refused at
  the **snapshot** boundary (whole snapshot), not per-metric cash. Assertion changed from
  `"CASH_AND_EQUIVALENTS:ISSUER_MISMATCH" in codes` to `any("ISSUER_MISMATCH" in c for c in codes)` — **stricter**
  (whole snapshot refused). Also removed two **pre-existing** unused imports (`pytest`, `MetricReconciliationStatus`)
  from this changed file to keep Ruff clean.
- `tests/test_t179_ttm_target_date_contract.py::test_resolvable_target_reaches_reconciliation`: the spy target moved
  from `select_mutually_exclusive_debt` to the new `select_balance_sheet_snapshot` boundary (which now runs first);
  the test still proves the resolved target date reaches the reconciliation boundary with `date(2026,9,30)`.

No other test changed; no test weakened.

## 6. Tests and quality
- New `tests/test_t183_strict_snapshot_selector.py`: **25 passed** (single accession accepted; cash+debt different
  accessions refused; identical-value two-accession refused; different-value refused; missing accession; missing/
  mismatched/multiple issuer; wrong period excluded; no-eligible refused; target-period required; post-cutoff /
  missing / naive availability / invalid cutoff refused; older-accession no backfill; duplicate same-family
  downstream refusal; total+component overlap preserved; candidates preserved; order permutation; integration
  single-accession reconciles; integration cross-accession refused; integration empty refused).
- Focused regression (T183, T41, T43, T49, T37, T174, T47, T76, T104, T179, T180, qualification): **274 passed**.
- Full suite: top-level **3969 passed / 21 skipped**; stress **183 passed / 1 skipped**; audit **1673 passed /
  3 skipped** → **5825 passed / 25 skipped, 0 failed**.
- Ruff `E4,E7,E9,F` on changed files: **All checks passed**.

## 7. False-SOLVED analysis
- **Multiple accessions cannot be combined**: the snapshot refuses `CROSS_ACCESSION_AMBIGUOUS` before any selection;
  `sec_obs` is replaced by the one-accession subset.
- **No backfill**: only the retained accession reaches `select_balance_sheet_observations`/`select_mutually_exclusive_debt`;
  a missing metric is `UNAVAILABLE`.
- **Missing lineage cannot become trusted**: missing accession → `ACCESSION_MISMATCH`; missing/mismatched issuer →
  `ISSUER_MISMATCH`; post-cutoff/missing availability → `UNAVAILABLE`.
- **Amendments cannot silently supersede**: original + amendment at one period → two accessions → refused (no
  supersession implemented).
- **Refusal propagates** to `MaterialMetricReport.ok == False` → `DEBT_CASH_SOURCE_UNVERIFIED` (unqualified).

No new SOLVED/QUALIFIED outcome is introduced. The product is not claimed production-ready.

## 8. Regression boundaries preserved
T174 D&A disambiguation, T176 LT_TOTAL overlap refusal, T179 target-date + 5-day policy, T180 missing-target-date
fail-closed, T139/T140/T142/T143, FCF evidence/qualification, share evidence/lineage, and annual income-statement
selection are unchanged (their suites pass). `select_annual_observation`/`_select_non_debt`/`_select_debt` internals
untouched.

## 9. Remaining blockers (out of T183 scope)
Amendment supersession; filing-family inference; quarterly instant-fact normalization; a real `balance_sheet:`
producer; SEC authenticity/signing. No merge/PR/deploy/signing.

**No SOLVED. No QUALIFIED. Not production-ready.**
