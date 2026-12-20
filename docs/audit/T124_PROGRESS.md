# T124 Progress — Role B independent audit of T123 D3 share mapping DESIGN

## Status: complete — verdict ACCEPT WITH REQUIRED AMENDMENTS (design-only; D3 not implemented). D3 isolated-composer design is sound; no new false-trust path. Amendments: A1 reuse existing ShareMetric enum; A2 explicit D4 verification (source-evidence + target-metric bind, not just source-concept). Production BLOCKED.

## Verified
- Integrity: HEAD fd99f4f; protected hashes match (bridge 06bf8b71, adapter d95c0d8f, D2 test da50fc7b, Evidence b69e123e, t115test 3b4047ad, producer cc834614, composer 4d6d5919, extractor eb474a27, engine ed19a68a, ingestion c20f994c, evidence_context_builder b1cdfa67, telegram e4403721). T123 docs present. Design-only. No destructive git; no commit/push.
- M3 architecture: MappingDecision (sec_concept_resolver.py:1341) plain dataclass, accepted=EXACT/ACCEPTED, no capability; ConceptIdentity (:774) frozen/snapshot-validated (source_evidence_id/source_sha256); qualify_fact (valuation_qualification.py:202) checks real type + accepted + _mapping_binds_to_observation (SOURCE concept local name only) — NOT target metric nor source evidence; ALLOWED_SEC_CONCEPTS/CanonicalMetric us-gaap no share metric; namespace table supports us-gaap+dei.
- Share metrics already distinct: ShareMetric enum (share_observation_composer.py:59-62) + _SHARE_BASIS_CONCEPTS (evidence_context_builder.py:493-507): period-end dei:EntityCommonStockSharesOutstanding (period_end_dei/instant), basic us-gaap:WeightedAverageNumberOfSharesOutstandingBasic, diluted us-gaap:WeightedAverageNumberOfDilutedSharesOutstanding. DEI supported at namespace+concept; only valuation CanonicalMetric lacks a share metric.
- D3 design: isolated composer (share_mapping_composer.py, compose_share_mapping(observation, share_basis, share_scope) -> ShareMappingResult) is smallest safe; builds genuine MappingDecision from observation ConceptIdentity; explicit basis/scope; no CanonicalMetric/financial-composer/qualify_fact/D2 change. Sound.
- Trust boundary: MappingDecision not a capability; qualify_fact source-concept bind insufficient (ignores target_qname + source_evidence_id/sha256); D4 must add narrow verification (source concept + source evidence id/sha256 + target metric + accession/cik/period/unit/dimensions/basis/caliber/scope/availability), reusing ConceptIdentity/concept_identity_from_observation/binding_evidence.
- D4 constraints verified: target_share_basis explicit (default "ttm" at evidence_context_builder.py:1644+); 00:00 share vs 04:00 M2 PIT reconciliation; no silent advancement; validate vs original observation; preserve D1/D2 chain.
- Financial Evidence blocker: bridge_sec_evidence no production caller; D3 alone cannot make positive Qualification.

## Amendments (design-only; not implemented)
A1: reuse existing ShareMetric (share_observation_composer) — do not duplicate. A2: D4 must implement explicit verification function (source-evidence id/sha256 + target-metric bind), not just "composer output only".

## Status preserved
D1 FINAL ACCEPTED; D2 FINAL ACCEPTED; D3 DESIGN ACCEPTED WITH AMENDMENTS; D3 implementation NOT AUTHORIZED; D4-D6 NOT AUTHORIZED; Financial Evidence production wiring ABSENT; Qualification Builder/Router/Telegram/Dashboard NOT AUTHORIZED; Production SOLVED NOT AUTHORIZED; M5 PROHIBITED; Production readiness BLOCKED. No source/test/config/CHANGELOG changes by Role B.
