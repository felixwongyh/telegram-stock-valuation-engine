# T153 Progress — NWC role substitution + T150C lineage bypass repair

## Status
**COMPLETE — ACCEPT.** Minimal, fail-closed repair of the two T152-demonstrated false-accepts.

## Changed files (authorized only)
- `analysis/valuation_qualification.py` (`f1a21f00`):
  - Fixed Operating-NWC concept→role allowlist (`_TTM_NWC_ASSETS/_LIABILITIES/_ROLE/_OVERLAP/_CORE_*`)
    transcribed from T142/T143 `nwc_derivation.py`.
  - `_ttm_reconstruct_nwc` rewritten: roles from the allowlist only; declared descriptors validated
    (support + role); reconstruction sums qualified raw facts; duplicate/overlap/core checks.
  - Caller reconciliation: declared-unsourced → `NWC_MISSING_COMPONENT`; reconstructed current/previous
    must match `NWCResult` (`NWC_CURRENT_MISMATCH`/`NWC_PREVIOUS_MISMATCH`); ΔNWC recomputed.
  - `_ttm_component_total` re-applies the full T150C lineage invariants (period_start/duration/prior
    boundary/unrelated/duplicate/arithmetic) so a directly-constructed bundle cannot bypass the builder.
- `tests/test_valuation_qualification.py` (`46aeb9e1`): +13 T153 tests (NWC role/omission/unsupported/
  duplicate/declared-unsourced + lineage bypass set + positive controls).

## Integrity
HEAD `fd99f4f`; protected unchanged (`fcf_evidence_bundle` `cf50fa75`, `test_t149` `1d1e559c`,
`filing_facts` `b847cdd2`, `sec_evidence_ingestion` `c20f994c`, T139 `375cf515`, T140 `70865b50`,
T142 `2a36c253`, T144 `82a2c51a`, T137 `279614f0`). T152 docs present/untouched.

## Verification
- T151/T153: 27 passed. Qualification + evidence suites: 191 passed.
- Full suite: top-level 3807/21, stress 183/1, audit 1673/3 → **5663 passed / 25 skipped / 0 failed**.
- Ruff E4,E7,E9,F: All checks passed.

## Status line
NWC role substitution + lineage bypass: REPAIRED (test-only) · mapping provenance: unchanged upstream
assumption · production/signing/SOLVED: NONE · protected unchanged · HEAD fd99f4f · no commit/push/PR.
