# T130 Progress — Role B independent adversarial audit of T129 D4 verifier

## Status: complete — verdict ACCEPT WITH REQUIRED AMENDMENTS (D4 final acceptance NOT granted). Verifier sound on: fail-closed API, original-observation re-derivation via D3 composer, fingerprint equality, source_evidence_id/sha256 binding, issued rejection, explicit basis/scope, standalone PIT helpers. MATERIAL: cik/accession/period NOT bound to authenticated source (A1/A2/A3 accepted keeping src ids; P1 fabricated obs+mapping accepted). Production BLOCKED.

## Verified
- Integrity: HEAD fd99f4f; T129 verifier 4603f1de, test 90f2e5fe; protected prior intact (composer 0ffa3ab3, D3 test 44b26416, adapter d95c0d8f, bridge 06bf8b71, producer cc834614, obs-composer 4d6d5919). No destructive git; no commit/push.
- Fail-closed probes: BASIS_REQUIRED/SCOPE_REQUIRED/OBSERVATION_INVALID/MAPPING_NOT_ACCEPTED/MAPPING_MISMATCH/ISSUED_SHARES_REJECTED/UNIT_INCOMPATIBLE/BASIS_MISMATCH all correct; success returns re-derived mapping.
- Source-id binding: change source_evidence_id/sha256 -> MAPPING_MISMATCH (PASS).
- MATERIAL: change accession/cik/period_end keeping src ids -> VERIFIED (accepted); fabricated obs+mapping -> VERIFIED. cik/accession/period only format-checked, not bound to authenticated source; observation authenticity assumed from D2.
- PIT helpers: CA(00:00,04:00)->04:00 preserved; IA(03:59)->False, IA(04:00)->True; naive/None/no-inputs refused; inputs not mutated. Standalone only (production PIT NOT IMPLEMENTED).
- Tests: focused 224; full 772+2826+183+1673 = 5454 passed / 25 skipped / 0 failed; ruff clean.

## Required amendment
Bind observation cik/accession/period_end to authenticated source (assert source_evidence_id embeds cik+accession + period matches; OR accept D2 ShareCountEvidence + re-run D1 bridge instead of bare FilingFactObservation). Bounded; D4 not final-accepted until closed.

## Final status
Repository integrity PASS; D4 API fail-closed PASS; original-observation re-binding PASS; authenticated source identity verification FAIL; manual mapping rejection PASS; cross-observation (source) PASS / (cik/accession/period) FAIL; accession/CIK/period binding FAIL; issued-share PASS; explicit basis/scope PASS; standalone PIT PASS; production PIT NOT IMPLEMENTED; D1/D2/Phase C unchanged YES; Revenue/FCF production Evidence ABSENT; Qualification/Router/Telegram/Dashboard NOT AUTHORIZED; Production SOLVED NOT AUTHORIZED; M5 PROHIBITED; D4 final acceptance NOT GRANTED. No source/test/config/CHANGELOG changes by Role B. Recommended next: Role A minimal correction (bind cik/accession/period), then re-audit.
