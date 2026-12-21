# T191 — Financial-Statement Filing Eligibility Guard

**Verdict: FIXED — FINANCIAL-STATEMENT FILING ELIGIBILITY ENFORCED.**

A balance-sheet snapshot may now contain only observations from a periodic financial-statement filing
(10-K/10-Q/10-KT/10-QT/20-F/40-F), even when the filing role is ORIGINAL. 8-K/6-K/S-1/S-3/S-4/S-11/DEF 14A/424B*
and unknown/blank/malformed forms refuse the whole snapshot with `FILING_NOT_FINANCIAL_STATEMENT`. No balance-sheet
producer is introduced; the guard only narrows acceptance.

---

## 1. Baseline
- Branch `agent/t18-a03-m5-phase1a-fix2`; parent HEAD `596fbb4f743ebbc9ec3f810814cfd1ed549193c6`.
- Worktree: only pre-existing untracked audit docs (T161–T190); no tracked modifications.
- Protected hashes unchanged (`valuation_qualification.py` c3ed1aa0, `fcf_evidence_bundle.py` cf50fa75,
  `nwc_derivation.py` 2a36c253, `quarterly_fact_normalizer.py` 375cf515, `ttm_composer.py` 70865b50,
  `test_valuation_qualification.py` 1adc6f94).

## 2. Eligibility allowlist and rationale
`BALANCE_SHEET_FINANCIAL_STATEMENT_FORMS = {"10-K", "10-Q", "10-KT", "10-QT", "20-F", "40-F"}`.

| Form | Eligible | Rationale |
|---|---|---|
| 10-K | yes | US annual report; reports a periodic balance sheet |
| 10-Q | yes | US quarterly report; reports a periodic balance sheet |
| 10-KT | yes | transition report (fiscal-year change); reports a balance sheet for the transition period |
| 10-QT | yes | transition quarterly report; reports a balance sheet |
| 20-F | yes | foreign private issuer annual report; reports a balance sheet |
| 40-F | yes | Canadian MJDS annual report; reports a balance sheet |
| 8-K | no | event-driven current report (not a periodic financial statement) — ineligible pending resolution |
| 6-K | no | foreign issuer event-driven current report — ineligible pending resolution |
| S-1 / S-3 / S-4 / S-11 | no | registration statements (offering documents), not periodic financial statements |
| DEF 14A | no | proxy statement |
| 424B4 / 424B5 | no | prospectus |
| unknown / blank / malformed | no | fail-closed (ineligible pending resolution) |

Rationale: the policy is explicit, conservative and fail-closed — only periodic financial-statement filings that
report a balance sheet are eligible. An 8-K/6-K may include financial statements as exhibits, but it is event-driven,
not a periodic financial-statement filing, so it is ineligible until a separate eligibility resolution exists. This is
a **form-based filing-eligibility** guard, not an official US-GAAP taxonomy validation. Transition forms (10-KT/10-QT)
are included because they report a balance sheet for a transition period (assessed, not auto-excluded).

## 3. Exact refusal semantics
At `select_balance_sheet_snapshot`, after the T183 (issuer/accession) and T185 (exact-period) checks and the T188
(ORIGINAL-only) check, every retained observation's form must satisfy `_financial_statement_eligible(form)`
(`form.strip().upper() in BALANCE_SHEET_FINANCIAL_STATEMENT_FORMS`). One ineligible or unknown form refuses the
**entire** snapshot:

- Status: `MetricReconciliationStatus.FILING_NOT_FINANCIAL_STATEMENT` (new, `verified=False`).
- `detail`: `FILING_NOT_FINANCIAL_STATEMENT: form=<repr> is not an eligible balance-sheet financial-statement filing`.
- `candidates` preserved for diagnostics (rejected candidates are not exposed as accepted values).
- No per-metric fallback, no different-accession selection, no merging, no amendment supersession. Annual
  income-statement selection is untouched.

## 4. Changed files and hashes
- `analysis/metric_reconciliation.py` — new status `FILING_NOT_FINANCIAL_STATEMENT`, constant
  `BALANCE_SHEET_FINANCIAL_STATEMENT_FORMS`, helper `_financial_statement_eligible`, and the T191 refusal in
  `select_balance_sheet_snapshot`; exported the constant.
- `tests/test_t191_financial_statement_filing_eligibility.py` — new focused tests.
- `docs/audit/T191_FINANCIAL_STATEMENT_FILING_ELIGIBILITY.md`, `docs/audit/T191_PROGRESS.md`.

Hashes are recorded in the final report / T191_PROGRESS.

## 5. Tests and results
- New `tests/test_t191_financial_statement_filing_eligibility.py`: 32 passed — helper matrix; eligible 10-K/10-Q/
  10-KT/10-QT/20-F/40-F accepted; ORIGINAL 8-K/6-K/S-1/S-3/S-4/S-11/DEF 14A/424B4/424B5 refused
  (`FILING_NOT_FINANCIAL_STATEMENT`); mixed eligible+ineligible refuses the whole snapshot; unknown/blank/malformed
  refused; amendment and contradictory role still refused (T188); cross-accession/mixed-period/post-cutoff/
  missing-availability unchanged; permutation deterministic; annual selection unaffected; integration
  (10-K reconciles / 8-K refused).
- Focused regression: 339 passed.
- Full suite: top-level **4034 passed / 21 skipped**; stress **183 passed / 1 skipped**; audit **1673 passed /
  3 skipped** → **5890 passed / 25 skipped, 0 failed**.
- Ruff `E4,E7,E9,F` on changed files: **All checks passed**.

## 6. False-SOLVED analysis
- A non-financial-statement filing (8-K/6-K/S-1/S-3/S-4/S-11/DEF 14A/424B*) can no longer supply a balance-sheet
  observation, even when ORIGINAL (T191 refuses the whole snapshot).
- Mixed eligible + ineligible in one snapshot → entire snapshot refused (no per-metric fallback).
- T183/T185/T188 refusals preserved; annual selection untouched.
- No new `balance_sheet:` producer, no fabricated production evidence, no attestation change, no new SOLVED/QUALIFIED
  path. Existing missing-producer behavior remains `UNQUALIFIED`/`UNAVAILABLE_NO_EVIDENCE`.
- Synthetic test facts do not establish SEC authenticity.

## 7. Remaining blockers
The genuine balance-sheet producer (extraction/bridge emitting `balance_sheet:` observations from the real SEC
payload) and the production attestation remain outstanding. Amendment lineage/supersession is still not implemented.
No merge/PR/deploy/signing.

**No SOLVED. No QUALIFIED. Not production-ready.**
