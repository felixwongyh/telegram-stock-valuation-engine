# T144 Progress — TTM FCF composer (pure)

## Status
**COMPLETE — ACCEPT.** Isolated, fail-closed TTM FCF composer. No qualification/signing/SOLVED.

## Files (new only)
- `analysis/fcf_composer.py` (`bc7eb35f`): `compose_ttm_fcf(*, ebit, da, capex, income_tax,
  pretax_income, nwc, as_of) -> FCFResult`. `NOPAT = EBIT × (1 − tax_rate)`, `tax_rate =
  income_tax/pretax_income`, `FCF = NOPAT + D&A − CapEx − ΔNWC`; validates CIK/unit/TTM-period, ΔNWC
  snapshot alignment, availability ≤ as_of, finite values, tax-rate sanity (no clamp); derived=True;
  no trust minted; no wiring.
- `tests/test_t144_fcf_composer.py` (`1707a053`): 27 tests (synthetic TTMAggregate + NWCResult).

## Integrity
HEAD `fd99f4f`; protected unchanged (T139 `375cf515`, T140 `70865b50`, T142 `2a36c253`, T137
`279614f0`, `filing_facts` `b847cdd2`, `sec_evidence_ingestion` `c20f994c`, `valuation_qualification`
`598730d4`, D4 `57638118`, PIT `003eb0d4`). No caller of `compose_ttm_fcf` outside module+test.

## Verification
- T144: 27 passed. Focused regression: 162 passed.
- Full suite: top-level 3732/21, stress 183/1, audit 1673/3 → **5588 passed / 25 skipped / 0 failed**.
- Ruff E4,E7,E9,F: All checks passed.

## Status line
FCF composer: COMPLETE (test-only) · qualification/signing/SEC wiring/SOLVED: NONE · protected:
unchanged · production SEC FCF readiness: NOT claimed · HEAD fd99f4f · no commit/push/merge/PR/deploy.
