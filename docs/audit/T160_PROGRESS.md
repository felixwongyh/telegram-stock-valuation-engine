# T160 Progress — Role B independent audit of T159 + RA-4 sequencing

## Status: complete — verdict ACCEPT T159 — RA-4 MUST BE RESEQUENCED. Findings correct; proposed RA-4 order unsafe (connects a sign_context caller before signing-input contract + SEC authenticity chain).

## Verified (read-only; no source/test/config changed)
- Integrity: HEAD fd99f4f; protected hashes match (valuation_qualification c3ed1aa0, test 1adc6f94, fcf_evidence_bundle cf50fa75, nwc_derivation 2a36c253, quarterly_fact_normalizer 375cf515, ttm_composer 70865b50). T159 docs present.
- Test-key trust anchor (HIGH): _trusted_public_key() defaults to test key (_ATTESTATION_PUBLIC_N) with no env; test private half in tests/support/t33_provenance.py. require_production_signer=1 + no key -> trust None (verify False) and sign_context -> SignerUnavailable (probes). Test-key attestation verifies under default but refused under production-like config.
- Signing boundary: signs evidence_context_digest = SHA-256 of evidence_context_payload (ticker/security_identifier/facts/mappings/source_records/cutoff/currency/share_basis/derived/...). Binds CONTENT but NOT provenance (no SEC accession/raw-byte/ingestion-origin; no attestation purpose/version/nonce).
- Fabricated-context attack: sign_context() signs ANY object (no _validate_context / ingestion-origin check). A caller passing fabricated facts/source_records/mappings + a caller invoking sign_context yields a verifying attestation. NOT prevented. Missing boundary: signing-input contract (C) + SEC authenticity chain (D).
- SEC: annual-only (10-K/20-F), no 10-Q, EVIDENCE_READY_UNQUALIFIED, not imported by production entry; client = transport/source integrity (content-addressed SHA-256, write-once, divergences) NOT independent authenticity. Production entry build_qualification_context(data,ticker,cutoff) -> UNAVAILABLE_NO_EVIDENCE.
- MappingDecision: caller-supplied mappings accepted; attestation is the only gate -> upstream trust assumption.
- RA-4 sequencing: proposed G(provision key)+H(connect caller) before C(signing-input contract)+D(SEC authenticity) -> unsafe. Recommended: A -> C/D -> E/F -> G -> H -> I.
- Smallest safe next task: A (remove test-key trust from production defaults; fail closed by default; explicit test opt-in).
- Protections T137-T158 intact & hashed-stable; no production integration authorized.

## Status preserved
No source/test/config changes; no key/signature/env change; T152-T159 docs untouched; not production-ready (BLOCKED). No commit/push/branch change.
