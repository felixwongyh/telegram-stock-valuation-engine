# T191 Progress — Financial-Statement Filing Eligibility Guard

## Status
**COMPLETE — FIXED — FINANCIAL-STATEMENT FILING ELIGIBILITY ENFORCED.** Committed to `agent/t18-a03-m5-phase1a-fix2`.

## Baseline
Branch `agent/t18-a03-m5-phase1a-fix2`; parent HEAD `596fbb4f743ebbc9ec3f810814cfd1ed549193c6`; protected hashes
unchanged.

## Implementation
- `analysis/metric_reconciliation.py`:
  - New status `FILING_NOT_FINANCIAL_STATEMENT`.
  - `BALANCE_SHEET_FINANCIAL_STATEMENT_FORMS = {"10-K","10-Q","10-KT","10-QT","20-F","40-F"}` (exported).
  - `_financial_statement_eligible(form)` — strip/upper membership; non-str/blank → False.
  - `select_balance_sheet_snapshot`: after T183/T185/T188, every retained observation must be an eligible
    financial-statement form; one ineligible/unknown form refuses the whole snapshot (candidates preserved).

## Eligibility policy
Eligible: 10-K, 10-Q, 10-KT, 10-QT, 20-F, 40-F (periodic financial-statement filings that report a balance sheet).
Ineligible: 8-K, 6-K, S-1, S-3, S-4, S-11, DEF 14A, 424B4, 424B5 (event-driven/offering/proxy/prospectus), and
unknown/blank/malformed (fail-closed). Form-based filing eligibility, not US-GAAP taxonomy validation.

## Refusal semantics
`FILING_NOT_FINANCIAL_STATEMENT` with `detail=...form=<repr>...` and preserved `candidates`. No per-metric fallback,
no different-accession selection, no merge, no amendment supersession; annual selection untouched.

## Tests
- New `tests/test_t191_financial_statement_filing_eligibility.py`: 32 passed.
- Focused regression: 339 passed.
- Full suite: top-level 4034/21, stress 183/1, audit 1673/3 → **5890 passed / 25 skipped**.
- Ruff E4,E7,E9,F on changed files: All checks passed.

## Qualification safety
No `balance_sheet:` producer introduced; no fabricated production evidence; no attestation change; no new
SOLVED/QUALIFIED path. Existing missing-producer behavior remains `UNQUALIFIED`/`UNAVAILABLE_NO_EVIDENCE`.

## False-SOLVED
Non-financial-statement filings (8-K/6-K/S-1/S-3/S-4/S-11/DEF 14A/424B*) cannot enter a balance-sheet snapshot even
when ORIGINAL; mixed eligible+ineligible refuses the whole snapshot; T183/T185/T188 preserved.

## Repo
Only T191-authorized files staged; pre-existing untracked T161–T190 docs preserved. No merge/PR/deploy/signing.
