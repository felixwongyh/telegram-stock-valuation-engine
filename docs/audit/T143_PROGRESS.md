# T143 Progress — NWC taxonomy hardening (T142 amendment)

## Status
**COMPLETE — ACCEPT.** Narrow safety amendment to T142. No FCF/qualification/signing/SOLVED.

## Changed files (only the two allowed)
- `analysis/nwc_derivation.py` (`2a36c253`): removed `OtherAssetsCurrent`/`OtherLiabilitiesCurrent`
  from the operating sets; added `_UNCLASSIFIED` (refuse if present) and `_OVERLAP_GROUPS`
  (AR / AP / contract-liability families ≤1 per snapshot); `_operating_nwc` now refuses economic
  overlap and unclassified OtherCurrent items. Public API unchanged.
- `tests/test_t142_nwc_derivation.py` (`8a7365e1`): +9 T143 tests (gross/net AR, overlap groups,
  unclassified OtherCurrent, duplicate determinism).

## Integrity
HEAD `fd99f4f`; protected unchanged (T139 `375cf515`, T140 `70865b50`, T137 `279614f0`,
`filing_facts` `b847cdd2`, `sec_evidence_ingestion` `c20f994c`, D4 `57638118`, PIT `003eb0d4`).
No caller of `derive_delta_nwc` outside module+test.

## Verification
- T142+T143: 31 passed. Focused regression: 135 passed.
- Full suite: top-level 3705/21, stress 183/1, audit 1673/3 → **5561 passed / 25 skipped / 0 failed**.
- Ruff E4,E7,E9,F: All checks passed.

## Status line
NWC hardening: COMPLETE (test-only) · FCF/qualification/signing/SOLVED: NONE · protected: unchanged ·
production evidence readiness: NOT claimed · HEAD fd99f4f · no commit/push/merge/PR/deploy.
