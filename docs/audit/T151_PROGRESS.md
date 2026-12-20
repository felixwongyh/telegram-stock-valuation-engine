# T151 Progress — derived-TTM FCF qualification API

## Status
**COMPLETE — ACCEPT.** Additive qualification API; no numerical/ingestion/signing change.

## Changed files (authorized only)
- `analysis/valuation_qualification.py` (`5613faa6`): added `qualify_ttm_fcf_evidence(*, bundle, fcf,
  cutoff, mappings, policy=...)` → `InputQualification`. Qualifies every raw observation via the existing
  `qualify_fact`, independently recomputes Q1–Q4/TTM/tax/NOPAT/FCF, validates CapEx concept+sign, NWC
  reconstruction + delta + period alignment, and reconciles with `FCFResult`. Also fixed 2 pre-existing
  Ruff findings (`E741` `l`→`ln`, `F821` add `Mapping` import) in the same file (zero behaviour change).
  `__all__` +`qualify_ttm_fcf_evidence`.
- `tests/test_valuation_qualification.py` (`ba932b07`, new): 14 tests with genuine
  `FilingFactObservation`/`MappingDecision` objects.

## Backward compatibility
`qualify_fact` / `qualify_derived_fcf` / `build_qualification_context` / result types unchanged; existing
qualification suites pass.

## Integrity
HEAD `fd99f4f`; protected unchanged (`fcf_evidence_bundle` `cf50fa75`, `test_t149` `1d1e559c`,
`filing_facts` `b847cdd2`, `sec_evidence_ingestion` `c20f994c`, T139 `375cf515`, T140 `70865b50`,
T142 `2a36c253`, T144 `82a2c51a`, T137 `279614f0`). T150D docs present/untouched.

## Verification
- T151: 14 passed. Qualification suites: 140 passed.
- Full suite: top-level 3794/21, stress 183/1, audit 1673/3 → **5650 passed / 25 skipped / 0 failed**.
- Ruff E4,E7,E9,F: All checks passed.

## Status line
Derived-TTM FCF qualification API: COMPLETE (test-only) · production ingestion/signing/SOLVED: NONE ·
protected: unchanged · HEAD fd99f4f · no commit/push/merge/PR/deploy.
