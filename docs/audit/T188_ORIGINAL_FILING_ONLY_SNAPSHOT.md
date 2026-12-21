# T188 — Original-Filing-Only Balance-Sheet Snapshot

**Verdict: FIXED — ORIGINAL-FILING-ONLY SNAPSHOT ENFORCED.**

A production balance-sheet snapshot may now contain only observations whose filing role is positively established as
**ORIGINAL**. AMENDMENT / UNKNOWN / missing / contradictory role metadata refuse the snapshot with
`FILING_ROLE_NOT_ORIGINAL`. Amendment supersession is **not** implemented (T186/T187 established lineage is not
proven); this guard refuses rather than infers.

---

## 1. Baseline
- Branch `agent/t18-a03-m5-phase1a-fix2`; parent HEAD `c0935af99a9c94a9465373562eb1cac335922b3a`.
- Worktree: only pre-existing untracked audit docs (T161–T187); no tracked modifications.
- Protected hashes unchanged (`valuation_qualification.py` c3ed1aa0, `fcf_evidence_bundle.py` cf50fa75,
  `nwc_derivation.py` 2a36c253, `quarterly_fact_normalizer.py` 375cf515, `ttm_composer.py` 70865b50,
  `test_valuation_qualification.py` 1adc6f94).

## 2. Exact metadata propagation path
`SecProvenance.amendment_role` (`data/filing_facts.py:255`) → `classify_form(form)` (canonical: `/A`→AMENDMENT;
`_ORIGINAL_FORMS`→ORIGINAL; else UNKNOWN) → `FilingFactObservation.amendment_role` (`:380`) →
`MetricObservation.amendment_role` (new typed field, `analysis/metric_reconciliation.py`) via
`observation_from_fact` → `_amendment_role_value(prov)` (reads `prov.amendment_role`, uppercases).

- `MetricObservation.amended` (a bool derived from `"amend" in form.lower()`) is **unreliable** (it is `False` for
  `10-K/A`) and is **not** used by the guard.
- No `analysis` import in `data/filing_facts.py`, so the selector's lazy `from data.filing_facts import classify_form`
  has no cycle.

## 3. Exact refusal semantics
At `select_balance_sheet_snapshot` (after the T183 issuer/accession and T185 exact-period checks, on the retained
accession), each retained observation must satisfy `_original_filing_role`:

- `canonical = classify_form(o.form).value.upper()` (reuses the existing classifier; blank form → `UNKNOWN`).
- If `o.amendment_role` is present and differs from `canonical` → **contradictory** → refuse.
- Effective role = `o.amendment_role` if present else `canonical`.
- Effective role must be `ORIGINAL`; otherwise refuse.

Refusal status: `MetricReconciliationStatus.FILING_ROLE_NOT_ORIGINAL` (new, verified=False), `candidates` preserved.
Covers: AMENDMENT, UNKNOWN, missing (blank form + no role), and contradictory form-vs-role. No inference from a
missing field, a default boolean, accession chronology, or a non-`/A` string that has not passed `classify_form`.

## 4. Tests and quality
- New `tests/test_t188_original_filing_only.py`: **18 passed** — ORIGINAL accepted; role derived from form when absent;
  AMENDMENT/UNKNOWN/missing/contradictory refused; amended cannot replace only one metric; original+amendment across
  two accessions → `CROSS_ACCESSION_AMBIGUOUS`; post-cutoff amendment refused; missing availability refused; T184
  mixed-period → `MIXED_PERIOD`; T183 cross-accession → `CROSS_ACCESSION_AMBIGUOUS`; permutation deterministic;
  annual selection unaffected; integration ORIGINAL reconciles / amendment refused.
- T183/T185 `_mo` fixtures now supply `form="10-K"`/`amendment_role="ORIGINAL"` (documented fixture completion — the
  contract now requires positively-ORIGINAL metadata; assertions unchanged).
- Focused regression (T188, T183, T185, T179, T180, T174, T41, T43, T49, T37, T47, T76, T104, qualification):
  **307 passed**.
- Full suite: top-level **4002 passed / 21 skipped**; stress **183 passed / 1 skipped**; audit **1673 passed /
  3 skipped** → **5858 passed / 25 skipped, 0 failed**.
- Ruff `E4,E7,E9,F` on changed files: **All checks passed**.

## 5. False-SOLVED analysis
- An amendment, unknown form, missing role, or contradictory metadata can no longer enter a balance-sheet snapshot
  (`FILING_ROLE_NOT_ORIGINAL`).
- An amended filing cannot replace only one metric while original facts supply the others (same accession/period →
  the AMENDMENT observation refuses the whole snapshot).
- Original+amendment across accessions still refuses (`CROSS_ACCESSION_AMBIGUOUS`); mixed periods still refuse
  (`MIXED_PERIOD`); post-cutoff/missing availability still refuse.
- No backfill, no newest-accession selection, no merging, no supersession.
- No new SOLVED/QUALIFIED path; product not claimed production-ready. Synthetic test facts do not establish SEC
  authenticity.

## 6. Remaining blockers
Amendment lineage/supersession (not implemented — amended periods are refused, not superseded); a real production
`balance_sheet:` producer; SEC authenticity/signing. No merge/PR/deploy/signing.

**No SOLVED. No QUALIFIED. Not production-ready.**
