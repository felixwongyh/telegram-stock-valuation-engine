# T107 Progress — Role B independent review of T106 (Phase B share observation composer)

## Status: complete — verdict ACCEPT (composition-only; A-F pass; fail-closed intact; no false-accept; no wiring/minting). Production BLOCKED.

## Verified
- Integrity: HEAD fd99f4f before/after; T106 hashes match (composer edc838ae, test 3f3a78a5); baseline intact (filing_share_extractor 06fe77bf, share_count_engine ed19a68a, share_count_evidence 994cd1e6, sec_concept_mapping_composer cfb4784e, sec_evidence_ingestion c20f994c). T106 files new/untracked; docs present. No commit/push/merge/PR/deploy; tree unchanged by audit.
- A identity: _compose_one reads fact.identity directly (not as_dict/_raw_bytes/order); rejects missing/invalid identity, CIK/target-CIK, accession(dash-norm), form, period, 64-hex digest, URL(https+SEC host+cik/accession). Structural authenticated identity (T100/T102 frozen) — not merely format.
- B metric/caliber: 3 period-end + basic + diluted distinct with expected period_type (instant/duration); weighted-avg-as-instant -> CALIBER_PERIOD_MISMATCH; unsupported -> UNSUPPORTED_CONCEPT; unit raw-shares; value finite/>0/non-bool.
- C dimensions: reuse parse_dimensions(canonical_dimensions); MISSING/LEGACY/INVALID -> reject; EMPTY_STRUCTURED -> ISSUER_WIDE; STRUCTURED requires has_class_dimension else NON_CLASS_DIMENSION -> CLASS_SPECIFIC. No class->issuer-wide summing.
- D PIT: tz-aware cutoff required (naive/missing -> CUTOFF_INVALID all); availability_for conservative end-of-filing-day US Eastern (never backdated); after-cutoff -> NOT_AVAILABLE_AT_CUTOFF; missing/malformed filing date -> reject.
- E output: qualified=False unconditional (default + explicit); composer imports/calls none of _mint/_trusted_provenance/ShareFactProvenance/_EvidenceProvenance/_composition_digest/build_share_count_evidence; FilingInstanceIdentity not treated as provenance.
- F conflicts: group by (metric,scope,target_share_class,dimensions,period_end); distinct>1 -> CONFLICTING_VALUES reject; equal-value dedupe same[0] (bounded note N-1: first accession retained; same value).
- Tests: T106 29 def test_ / 29 passed; covers all required categories.
- Count reconciled: 3439 (top-level) + 183 (stress; report "165+18") + 1673 (audit) = 5295 passed / 25 skipped / 0 failed. Report's 5277 omitted the 18 stress tests; final 5295 correct (T105 5266 + 29). N-2 doc note.
- Wiring: no production caller of compose_share_observations (only composer definition); ShareFact.provenance default None; no M5.
- Mutations: T106 reports 9/9; not independently replayed (invariants verified by source + focused 29 passed).

## Amendments (non-material)
N-1 (doc): deterministic representative for equal-value cross-accession dedupe before Phase C. N-2 (doc): fix stress 165->183 arithmetic in T106 report.

## Status preserved
Genuine SEC ShareFact producer NOT AVAILABLE; genuine positive qualification path NOT AVAILABLE; ShareFact provenance NOT MINTED; Live qualification wiring NOT AUTHORIZED; Production readiness BLOCKED; M5 PROHIBITED. ACCEPT covers composition only; does not authorize Phase C/minting/wiring/SOLVED. No source/test changes by Role B.
