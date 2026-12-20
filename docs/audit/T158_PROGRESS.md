# T158 Progress — Role B independent audit of T157 exact 371-day positive control

## Status: complete — verdict ACCEPT. 371-day test correct + genuine; T153/T155 protections intact; no threshold weakened; first-run failure demonstrably unrelated to T157.

## Verified
- Integrity: HEAD fd99f4f (unchanged incl. across a mid-audit restart); T157 test file 1adc6f94 (matches); production sources unchanged from T155 (valuation_qualification c3ed1aa0, fcf_evidence_bundle cf50fa75, nwc_derivation 2a36c253, quarterly_fact_normalizer 375cf515, ttm_composer 70865b50). T157 modified only the test file.
- 371-day test: FY 2023-01-01..2024-01-07 (371d); quarters 98/97/97/76d, no gaps/overlaps, exact prior boundaries; annual raw 371d >= 350. Uses real build_fcf_evidence_bundle + qualify_ttm_fcf_evidence (no mock/bypass) -> QUALIFIED.
- First-run failure: original log unavailable (not invented). Failure was in tests/audit/ partition, which does NOT collect the T157-modified top-level file; audit partition green twice (1673/3). Classified: explained + demonstrably unrelated to T157 (exact first-run test name unavailable).
- Regression: T153 baseline QUALIFIED / A1 role-flip REJECTED; all 5 fiscal-calendar positive controls QUALIFIED; 4 q.value mutations REJECTED; no thresholds weakened.
- Tests: focused 36 passed; [a-m] 772/19 + [n-z] 3044/2 + audit 1673/3 + stress 183/1 = 5672 passed / 25 skipped / 0 failed; ruff clean.

## Status preserved
No source/test/doc changes; T152-T157 docs untouched; not production-ready (no SEC ingestion/authenticity chain/signer/SOLVED path; QUALIFIED FCF != SOLVED). No commit/push/branch change.
