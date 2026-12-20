# T149 Progress — Immutable FCF evidence bundle

## Status
**COMPLETE — ACCEPT.** Additive, isolated evidence-retention module. No numerical change, no
qualification/signing/attestation, no SOLVED.

## Files (new only)
- `analysis/fcf_evidence_bundle.py` (`bbb84fc3`): frozen `FCFEvidenceBundle` + `build_fcf_evidence_bundle(*,
  fcf, components, nwc, as_of)`. Preserves genuine raw `FilingFactObservation`s (references) for EBIT,
  D&A, CapEx, income tax, pretax; quarterly derivation lineage (`calculation_method` per quarter);
  four-quarter TTM lineage; NWC current/previous snapshot facts; FCF cross-check. Fail-closed validation
  with machine-readable reasons. Mints no trust.
- `tests/test_t149_fcf_evidence_bundle.py` (`0c9af2a1`): 20 tests (synthetic fixtures; verify actual
  refusal reasons, immutability, no synthetic creation).

## Integrity
HEAD `fd99f4f`; protected unchanged (T139 `375cf515`, T140 `70865b50`, T142 `2a36c253`, T144 `82a2c51a`
/ test `cc873c58`, `filing_facts` `b847cdd2`, `sec_evidence_ingestion` `c20f994c`, `valuation_qualification`
`598730d4`). No production caller of the builder.

## Verification
- T149: 20 passed. Focused regression: 192 passed.
- Full suite: top-level 3762/21, stress 183/1, audit 1673/3 → **5618 passed / 25 skipped / 0 failed**.
- Ruff E4,E7,E9,F: All checks passed.

## Status line
Evidence bundle: COMPLETE (test-only) · qualification/signing/SEC wiring/SOLVED: NONE · protected:
unchanged · HEAD fd99f4f · no commit/push/merge/PR/deploy.

## T150A amendment
Bundle `40d8d084`, test `0f818003`. Added explicit per-quarter derivation lineage (Q1 reported; Q2/Q3 YTD
diff; Q4 annual-minus-9m), independent arithmetic recompute (1e-6), method-label enforcement, duplicate
`period_end` refusal, cross-fiscal-year TTM support. T149/T150A: 29 passed; full suite 5627 passed / 25
skipped / 0 failed; Ruff clean. No upstream/qualification change; no trust minted; no production wiring.
