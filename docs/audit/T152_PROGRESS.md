# T152 Progress — Role B independent security audit of T151 TTM FCF qualification API

## Status: complete — verdict REJECT. CRITICAL false-accept: qualify_ttm_fcf_evidence reconstructs NWC from caller-supplied NWCResult.included_concepts (concept,role) with no fixed allowlist/deterministic role -> flip role or omit component (keeping delta_nwc + free_cash_flow consistent) still yields QUALIFIED.

## Verified
- Integrity: HEAD fd99f4f; valuation_qualification.py 5613faa6 (T151 change), test_valuation_qualification.py ba932b07; fcf_evidence_bundle cf50fa75 + test 1d1e559c unchanged. Worktree dirty (accumulated T-series M baseline). No source/test/doc changes; no commit/push.
- _ttm_reconstruct_nwc (L613-627): total += v if role=='asset' else -v for (concept,role) in bundle.nwc.result.included_concepts; no allowlist; role only sets sign.
- Probes: baseline qualified 74; A1 AP role flipped asset -> qualified 64; A3 AP omitted -> qualified 69. build_fcf_evidence_bundle _validate_snapshot validates NWC obs period/cik/unit/availability but NOT included_concepts roles; delta + FCF reconciled because caller adjusts both.
- Other: _ttm_component_total weaker than T150C (no period_start/duration/required-source-set) -> HIGH for caller-constructed bundle; mappings caller-supplied (MEDIUM); qualify_fact structural-only no refetch/rehash, no attestation/SOLVED (MEDIUM); tax/capex/NaN/inf/bool guards sound (LOW).
- Tests: focused T151 14 passed; NOT covering NWC role substitution/omission. Full [a-m] 772/19 + [n-z] 3022/2 = 3794 passed / 21 skipped / 0 failed; ruff clean.

## Minimal amendment
1 CRITICAL: fixed module-level concept->role allowlist in _ttm_reconstruct_nwc; reject unsupported/mismatched (NWC_CONCEPT_UNSUPPORTED/NWC_ROLE_MISMATCH); recompute delta from fixed map; add role-substitution tests.
2 HIGH: require builder-issued bundle provenance or re-run T150C lineage.
3 MEDIUM: document mappings upstream trust.

## Status preserved
No source/test/doc changes; no qualification API modified; no trust minted; no production ingestion; T151 docs untouched; not production-ready (QUALIFIED FCF != SOLVED).
