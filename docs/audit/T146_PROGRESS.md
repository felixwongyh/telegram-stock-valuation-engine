# T146 Progress — T144 CapEx concept/sign hardening

## Status
**COMPLETE — ACCEPT.** Minimal isolated amendment. No production integration, no signing, no SOLVED.

## Changed files (only the two authorized)
- `analysis/fcf_composer.py` (`82a2c51a`): added `_CAPEX_CONCEPTS` allowlist; in `compose_ttm_fcf`
  require `capex.concept` ∈ allowlist (`CAPEX_CONCEPT_UNSUPPORTED`), `capex.value < 0` →
  `CAPEX_SIGN_AMBIGUOUS`, unsourced zero → `CAPEX_ZERO_UNSOURCED`. All other behavior unchanged.
- `tests/test_t144_fcf_composer.py` (`cc873c58`): replaced unsafe negative-CapEx test; +10 T146 tests.

## Integrity
HEAD `fd99f4f`; protected unchanged (T140 `70865b50`, T139 `375cf515`, T142 `2a36c253`, T137
`279614f0`, D4 `57638118`, PIT `003eb0d4`). No production caller of `compose_ttm_fcf`.

## Verification
- T144/T146: 37 passed. Focused regression: 172 passed.
- Full suite: top-level 3742/21, stress 183/1, audit 1673/3 → **5598 passed / 25 skipped / 0 failed**.
- Ruff E4,E7,E9,F: All checks passed.

## Status line
CapEx concept/sign validation: COMPLETE (test-only) · production integration/signing/SOLVED: NONE ·
protected: unchanged · HEAD fd99f4f · no commit/push/merge/PR/deploy.
