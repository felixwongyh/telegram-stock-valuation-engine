# T138 Progress — SEC quarterly→TTM audit (read-only)

## Status
Read-only audit complete. **No source/test changes.** Verdict: **ARCHITECTURAL BLOCKERS REMAIN.**

## Integrity
Branch `agent/t18-a03-m5-phase1a-fix2`; HEAD `fd99f4f`. T137 adapter present; D1–D4/PIT unchanged.

## Findings
- **Extraction:** `data.filing_facts.extract_facts` is form-agnostic and already accepts `10-Q`
  (plus 10-K/10-KT/10-QT/20-F/40-F/8-K/6-K) with durations/units/accession/CIK/availability →
  **quarterly facts are extractable**.
- **Selection:** `ingest_sec_evidence` is **annual-only** (`_ANNUAL_FORM_PREFIXES`, `_is_annual`,
  300–400d); `_select_annual` is legacy (production uses the M3 composer). **No 10-Q selection.**
- **TTM:** no quarterly→TTM composer (4-quarter, fiscal-boundary, dedupe, amendment, cutoff,
  unit/currency, missing-quarter refusal).
- **Alignment:** `data.ttm.period_end` is provider-supplied; builder checks it ∈ context periods;
  all observations must share one TTM endpoint; T134 PIT gate exists but unwired.
- **Derived FCF:** `qualify_derived_fcf` requires every component qualified; formula
  `FCF = op_income×(1−tax) + D&A − CapEx − ΔNWC`; the quarterly pipeline can supply it; no new
  formula needed.

## Recommended T139 (single)
**Quarterly/YTD fact normalization** — pure, fail-closed function over `FilingFactObservation`s:
select 10-Q quarter facts + derive standalone quarters from YTD (6m−3m, 9m−6m, annual−9m) with
double-count/duplicate/amendment/period/unit guards; refuse on missing/ambiguous. No TTM/wiring/
signing/SOLVED. First dependency of the TTM composer.

## Status line
Verdict: ARCHITECTURAL BLOCKERS REMAIN · no source changes · HEAD fd99f4f · no commit/push/merge/PR/deploy.
