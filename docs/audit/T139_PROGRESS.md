# T139 Progress — quarterly/YTD normalizer (pure)

## Status
**COMPLETE.** Pure, fail-closed quarterly/YTD normalizer. No TTM, no wiring, no signing, no SOLVED.

## Files (new only)
- `analysis/quarterly_fact_normalizer.py` (`375cf515`): `normalize_quarters(observations, *, now=None)`
  → `NormalizationResult(quarters, refusals)`. Q1 standalone; Q2=6m−3m; Q3=9m−6m; Q4=annual−9m;
  homogeneous CIK/concept/unit/taxonomy/dimensions; exactly-one-annual guard; dedupe/amendment;
  future-filing refusal; instant/ΔNWC refused; sign preserved; no provenance minted; no wiring.
- `tests/test_t139_quarterly_fact_normalizer.py` (`d03a40d2`): 13 tests (synthetic fixtures).

## Integrity
HEAD `fd99f4f`; protected unchanged (`filing_facts` `b847cdd2`, `sec_evidence_ingestion` `c20f994c`,
T137 `279614f0`, D4 `57638118`, PIT `003eb0d4`). No caller of `normalize_quarters` outside module+test.

## Verification
- T139: 13 passed. Filing/provenance/amendment/mapping: 137 + 192 passed.
- Full suite: top-level 3657/21, stress 183/1, audit 1673/3 → **5513 passed / 25 skipped / 0 failed**.
- Ruff E4,E7,E9,F: All checks passed.

## Status line
Normalizer: COMPLETE (test-only) · TTM composer/wiring/signing/SOLVED: NONE · protected: unchanged ·
SEC-derived TTM readiness: NOT claimed · HEAD fd99f4f · no commit/push/merge/PR/deploy.
