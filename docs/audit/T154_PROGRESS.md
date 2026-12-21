# T154 Progress — Role B independent security re-audit of T153

## Status: complete — verdict ACCEPT WITH REQUIRED AMENDMENTS. Both T152 vulnerabilities CLOSED (demonstrated). No false QUALIFIED remains. Bounded coverage gaps only.

## Verified
- Integrity: HEAD fd99f4f; valuation_qualification f1a21f00 (matches T153), test_valuation_qualification 46aeb9e1 (matches T153); fcf_evidence_bundle cf50fa75, test_t149 1d1e559c, nwc_derivation 2a36c253 unchanged. No source/test/doc changes; no commit/push.
- Area A CLOSED: _ttm_reconstruct_nwc uses fixed _TTM_NWC_ROLE (not caller included_concepts); total from observations. Allowlist exact-match to nwc_derivation.py (5 assets, 5 liabilities, 3 overlap groups, core sets). Probes: A1 role flip -> NWC_ROLE_MISMATCH; A2 omit -> NWC_MISSING_CORE_LIABILITY; A3 unsupported cash (mapped) -> NWC_CONCEPT_UNSUPPORTED; A4 dup -> NWC_DUPLICATE_COMPONENT; A4b AR net+gross (mapped) -> AMBIGUOUS_AR. Extra NWC_CURRENT/PREVIOUS_MISMATCH reconciliation (L804-809).
- Area C/E CLOSED: _ttm_component_total re-applies T150C invariants; post-builder mutation probes -> EBIT_Q1_PERIOD_START_MISMATCH, EBIT_DUPLICATE_SOURCE_PERIOD. Tests test_lineage_* cover wrong period_start/prior/unrelated/duplicate/FY.
- Area B/D/F: raw facts qualified via qualify_fact; FCF/NWC reconciled; tax/capex/NaN/inf/bool guards sound.
- Findings: LOW _ttm_component_total no q.value arithmetic re-check (FCF uses raws; no false-accept); MEDIUM no qualification-layer cross-FY/non-calendar/52-53wk positive control.
- Tests: focused 27 passed (assert REJECTED); full [a-m] 772/19 + [n-z] 3035/2 = 3807 passed / 21 skipped / 0 failed; ruff clean.

## Status preserved
No source/test/doc changes; T152/T153 docs untouched; not production-ready (QUALIFIED FCF != SOLVED; mapping provenance upstream trust; no SEC ingestion wiring; no signer; no SOLVED path). Minimal next: qualification-layer cross-FY/non-calendar/52-53wk positive controls; optional q.value re-check.
