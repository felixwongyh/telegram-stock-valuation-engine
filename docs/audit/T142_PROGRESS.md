# T142 Progress — Operating NWC / ΔNWC derivation (pure)

## Status
**COMPLETE — ACCEPT.** Isolated, fail-closed Operating NWC / ΔNWC derivation. No FCF, no
qualification, no signing, no SOLVED.

## Files (new only)
- `analysis/nwc_derivation.py` (`5a0e927e`): `derive_delta_nwc(current_observations,
  previous_observations, *, target_cik, target_currency, as_of) -> NWCResult`. Explicit us-gaap
  allowlist (assets/liabilities/excluded/broad-refused); instant-only; same CIK/unit; availability
  ≤ as_of; no dimensions; dedupe/`/A`; core AR+AP required; `OperatingNWC = assets − liabilities`,
  `ΔNWC = current − previous`; derived=True; no trust minted; no wiring.
- `tests/test_t142_nwc_derivation.py` (`e888c28f`): 22 tests (synthetic instant facts).

## Integrity
HEAD `fd99f4f`; protected unchanged (T139 `375cf515`, T140 `70865b50`, T137 `279614f0`,
`filing_facts` `b847cdd2`, `sec_evidence_ingestion` `c20f994c`, `sec_concept_mapping_composer`
`cfb4784e`, D4 `57638118`, PIT `003eb0d4`). No caller of `derive_delta_nwc` outside module+test.

## Verification
- T142: 22 passed. Focused regression: 126 passed.
- Full suite: top-level 3696/21, stress 183/1, audit 1673/3 → **5552 passed / 25 skipped / 0 failed**.
- Ruff E4,E7,E9,F: All checks passed.

## Status line
NWC derivation: COMPLETE (test-only) · FCF/qualification/signing/SOLVED: NONE · protected: unchanged ·
production ΔNWC readiness: NOT claimed · HEAD fd99f4f · no commit/push/merge/PR/deploy.
