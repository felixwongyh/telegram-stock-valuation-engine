# T156 Progress — Role B independent final re-audit of T155

## Status: complete — verdict ACCEPT. Both T154 findings addressed; T153 critical protections intact; no T152 exploit possible again. Only LOW coverage notes remain.

## Verified
- Integrity: HEAD fd99f4f; valuation_qualification c3ed1aa0 (matches T155), test_valuation_qualification 0ac1aadb (matches T155); fcf_evidence_bundle cf50fa75, nwc_derivation 2a36c253, quarterly_fact_normalizer 375cf515, ttm_composer 70865b50 unchanged. No source/test/doc changes; no commit/push.
- MEDIUM fixed: TestT155 4 fiscal-calendar positive controls (cross-FY spanning FY2023+FY2024; non-calendar FY start 2023-02-01; 52-week 363d; 53-week 370d), each via build_fcf_evidence_bundle + qualify_ttm_fcf_evidence asserting QUALIFIED. All independently passed. Exact 371-day year also QUALIFIED (coverage note).
- LOW fixed: _ttm_component_total now recomputes Q1=cur, Q2/Q3/Q4=cur-prior and compares to q.value (Q*_NORMALIZED_QUARTER_VALUE_MISMATCH); total uses recomputed raw value. 4 q.value mutation tests assert REJECTED + exact code; all passed. 1e-6 absolute tolerance consistent, immaterial for USD magnitudes.
- T153 regression: baseline QUALIFIED; A1 AP role flip REJECTED (NWC_ROLE_MISMATCH); allowlist/lineage checks unchanged.
- Tests: focused 35 passed; full [a-m] 772/19 + [n-z] 3043/2 = 3815 passed / 21 skipped / 0 failed; ruff clean.

## Status preserved
No source/test/doc changes; T152/T153/T154/T155 docs untouched; not production-ready (mapping provenance upstream trust; no SEC ingestion wiring; no signer; no SOLVED path; QUALIFIED FCF != SOLVED). Minimal next: optional 371-day positive control; do not authorize production integration.
