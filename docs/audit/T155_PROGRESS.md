# T155 Progress — fiscal-calendar positive controls + quarter consistency

## Status
**COMPLETE — ACCEPT.** Bounded amendments for T154's MEDIUM (missing qualification-layer calendar
positive controls) + LOW (`q.value` not re-checked).

## Changed files (authorized only)
- `analysis/valuation_qualification.py` (`c3ed1aa0`): `_ttm_component_total` now recomputes each quarter
  from raw facts and compares to `q.value` (1e-6) → `*_Q{n}_NORMALIZED_QUARTER_VALUE_MISMATCH`; total still
  summed from recomputed raws (q.value never the arithmetic source). No other rule changed.
- `tests/test_valuation_qualification.py` (`0ac1aadb`): +8 tests — 4 real-API calendar positive controls
  (cross-FY, non-calendar FY, 52-week, 53-week) + 4 q.value mutation refusals. `_raw`/`_prov` gained an
  optional `filed` (availability derived from it) to place a valid cross-FY filing date.

## Integrity
HEAD `fd99f4f`; protected unchanged (`fcf_evidence_bundle` `cf50fa75`, `test_t149` `1d1e559c`,
`nwc_derivation` `2a36c253`, `ttm_composer` `70865b50`, `fcf_composer` `82a2c51a`,
`quarterly_fact_normalizer` `375cf515`, `qualification_share_input` `279614f0`, `filing_facts`
`b847cdd2`). T154 docs untouched.

## Verification
- T151/T153/T155: 35 passed. Qualification + evidence suites: 199 passed.
- Full suite: top-level 3815/21, stress 183/1, audit 1673/3 → **5671 passed / 25 skipped / 0 failed**.
- Ruff E4,E7,E9,F: All checks passed.

## Status line
Fiscal-calendar positive controls + q.value consistency: COMPLETE (test-only) · T153 guarantees
preserved · mapping provenance: unchanged upstream assumption · production/signing/SOLVED: NONE ·
protected unchanged · HEAD fd99f4f · no commit/push/PR.
