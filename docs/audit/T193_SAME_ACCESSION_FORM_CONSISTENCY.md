# T193 — Same-Accession Filing Form Consistency

**Verdict: FIXED — SAME-ACCESSION FORM CONSISTENCY ENFORCED.**

A single accession represents one filing identity and may now carry exactly one normalized filing form. If the retained
accession contains more than one distinct normalized form (e.g. `10-K` + `10-Q` under one accession), the whole snapshot
is refused with `FILING_FORM_INCONSISTENT`. Case/whitespace-equivalent forms are the same form. No balance-sheet
producer is introduced; the guard only narrows acceptance.

---

## 1. Baseline
- Branch `agent/t18-a03-m5-phase1a-fix2`; parent HEAD `e38fafcfaa460dac67645a043d16b1cfc7760fa2`.
- Worktree: only pre-existing untracked audit docs (T161–T192); no tracked modifications.
- Protected hashes unchanged (`valuation_qualification.py` c3ed1aa0, `fcf_evidence_bundle.py` cf50fa75,
  `nwc_derivation.py` 2a36c253, `quarterly_fact_normalizer.py` 375cf515, `ttm_composer.py` 70865b50,
  `test_valuation_qualification.py` 1adc6f94).

## 2. Selector ordering (final)
`select_balance_sheet_snapshot` now applies, in order:
1. T183 — issuer/accession consistency (`CROSS_ACCESSION_AMBIGUOUS`, `ACCESSION_MISMATCH`, `ISSUER_MISMATCH`).
2. T185 — exact actual period (`MIXED_PERIOD`, `PERIOD_MISMATCH`).
3. T188 — original-only filing role (`FILING_ROLE_NOT_ORIGINAL`).
4. T191 — financial-statement form eligibility (`FILING_NOT_FINANCIAL_STATEMENT`).
5. **T193 — same-accession form consistency (`FILING_FORM_INCONSISTENT`).** (`_forms = {str(o.form).strip().upper()
   for o in retained}`; `len(_forms) != 1` → refuse.)

## 3. Exact implementation and refusal behavior
- New status `MetricReconciliationStatus.FILING_FORM_INCONSISTENT` (verified=False).
- After T191 establishes every retained observation has an eligible ORIGINAL form, require `len({o.form.strip().upper()
  for o in retained}) == 1`. If >1 distinct normalized form: refuse the entire snapshot.
- `detail`: `FILING_FORM_INCONSISTENT: one accession carries <n> distinct forms [<sorted>]; a single filing identity
  must have one form`.
- `candidates=issuer_matched` preserved for diagnostics; no rejected observation is exposed as an accepted value
  (`observations == ()`, `accession is None` on refusal).
- Normalizes case and surrounding whitespace; equivalent normalized forms accepted; deterministic under permutation.
- Does not change the T191 allowlist, `classify_form`, or annual income-statement selection; no preferred-form pick,
  no merge/backfill, no amendment supersession.

## 4. Changed files and hashes
- `analysis/metric_reconciliation.py` — new status `FILING_FORM_INCONSISTENT` + the same-accession form-consistency
  guard in `select_balance_sheet_snapshot`.
- `tests/test_t193_same_accession_form_consistency.py` — new focused tests.
- `docs/audit/T193_SAME_ACCESSION_FORM_CONSISTENCY.md`, `docs/audit/T193_PROGRESS.md`.

Hashes recorded in T193_PROGRESS / final report.

## 5. Tests and results
- New `tests/test_t193_same_accession_form_consistency.py`: 18 passed — `10-K+10-K` accepted; `10-K+10-Q` and
  `10-KT+10-QT` → `FILING_FORM_INCONSISTENT`; case/whitespace-equivalent accepted; `10-K+8-K` →
  `FILING_NOT_FINANCIAL_STATEMENT`; `10-K`+unknown/blank refused; amendment/contradictory role refused;
  cross-accession/mixed-period/post-cutoff/missing-availability unchanged; permutation deterministic; rejected
  candidates not exposed; annual selection unaffected; integration (consistent reconciles / mixed refused).
- T183/T185/T188/T191 regressions: 108 passed.
- Focused regression: 357 passed.
- Full suite: top-level **4052 passed / 21 skipped**; stress **183 passed / 1 skipped**; audit **1673 passed /
  3 skipped** → **5908 passed / 25 skipped, 0 failed**.
- Ruff `E4,E7,E9,F` on changed files: **All checks passed**.

## 6. False-SOLVED analysis
- A single accession can no longer mix distinct eligible forms (e.g. `10-K` + `10-Q`); the whole snapshot refuses.
- Mixed eligible + ineligible still refuses at T191 (`FILING_NOT_FINANCIAL_STATEMENT`); amendment/unknown/blank at
  T188; cross-accession at T183; mixed period at T185.
- No `balance_sheet:` producer, no synthetic production evidence, no attestation change, no new SOLVED/QUALIFIED path.
  Missing producer remains `UNQUALIFIED`/`UNAVAILABLE_NO_EVIDENCE`. Synthetic facts do not establish SEC authenticity.

## 7. Remaining blockers
Genuine balance-sheet producer (extraction/bridge emitting `balance_sheet:` observations from the real SEC payload)
and the production attestation remain outstanding; amendment lineage/supersession still not implemented. No
merge/PR/deploy/signing.

**No SOLVED. No QUALIFIED. Not production-ready.**
