# T85 Progress — Role B independent review of T82 + T84 closure

## Status: complete — verdict ACCEPT WITH REQUIRED AMENDMENTS (R1 closed; R2 acceptable; R3 fail-closed, fact-level binding = required amendment). No false-VERIFIED/false-qualified in reviewed scope.

## Verified
- Integrity: HEAD fd99f4f before/after; T76/T78 hashes unchanged (40fd7df0/b1cdfa67/12da38e4/62991e6d/68fefd14). T82/T84 hashes captured (security_identity c7e0e5b6, share_count_evidence ead57f12, models b6ccc3c9, providers 19730368, share_count_engine f205029a, test_t84 0e27979e). No unexpected source/test changes.
- R1 CLOSED: verified_identifier re-validates isinstance/status/ticker-shape/internal-consistency(original→normalized)/CIK-digits/share-class. Probe: 9 adversarial cases -> None; valid builder -> 'GOOGL'; frozen mutation -> FrozenInstanceError; GOOG/GOOGL distinct. No inconsistent-identity identifier; no cross-security reuse.
- R2 ACCEPTABLE: security_identifier is mutable (read-only broke 314 T72 tests) — documented mutable metadata, NOT a VERIFIED identity/qualification authority. Assignment can't mint VERIFIED (separate security_identity); _security_identity_issue: mismatch->SECURITY_IDENTIFIER_MISMATCH, FIGI->SECURITY_IDENTITY_UNVERIFIABLE, match->None; fingerprint-excluded.
- R3 FAIL-CLOSED: _trusted_provenance requires isinstance(prov,_EvidenceProvenance) + verify_production_provenance(fact). T66 _EvidenceProvenance authenticates composition_digest(M3)+cik/accession/payload_sha256 (NOT ShareFact fields). ShareFact has no composition -> verify False -> UNTRUSTED_PROVENANCE. Fixture/manual/SEC-string/forged -> all False; ShareFact frozen (provenance immutable); dataclasses.replace drops it; as_dict excludes it. No caller path -> qualified=True. MISSING LINK (required amendment): fact-level binding to exact ShareFact fields not demonstrated — T66 binds composition, ShareFact carries none; must bind value/unit/basis/scope/cik/accession/period/availability/target before future qualification.
- Share-count semantics: basis/caliber, weighted vs point-in-time, issuer vs class, CIK, accession, cutoff, raw unit, positive value all enforced (adversarial combos). Semantic pass != trusted provenance.
- Production: no SEC ingestion wiring; no /val/pipeline/router/report/dashboard qualification wiring; no signer; no M5. share_count_evidence imported only by tests; security_identity only by Yahoo provider (TICKER_ONLY, identifier None).
- Regression: T82+T84 focused 47 passed; FULL SUITE 5078 passed / 25 skipped / 0 failed (matches T84 baseline; 0 regressions). Ruff clean on T82/T84 files.

## Verdict
ACCEPT WITH REQUIRED AMENDMENTS. R1 closed; R2 acceptable (documented mutable); R3 fail-closed (safe, no false-qualified) with a bounded required amendment (fact-level ShareFact binding) for future wiring. No material identity/provenance/qualification bypass; no false-VERIFIED/false-qualified/false-SOLVED in reviewed scope.
Production SEC integration NOT AUTHORIZED. Production readiness BLOCKED. M5 PROHIBITED. No source/test changes by Role B.
