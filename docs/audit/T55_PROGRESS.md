# T55 Progress

## Architecture findings
- M3 resolver: data/sec_concept_resolver.py (resolve_concept, MappingEvidence, MappingDecision, ConceptIdentity, ConceptDefinition, MappingRule, MappingStatus, concept_identity_from_observation bridge).
- Canonical table: analysis/metric_reconciliation.py (CanonicalMetric, ALLOWED_SEC_CONCEPTS, DEBT_CONCEPT_FAMILY, DEBT_FAMILY_METRIC, DEBT_REPRESENTATIONS, concept_metric).
- Ingestion: analysis/sec_evidence_ingestion.py (extract_facts -> _select_annual[uses concept_metric] -> _reconciliation_context -> reconcile).
- us-gaap ns = http://fasb.org/us-gaap/2023, taxonomy us-gaap, version 2023.
- identity mapping (src qname==target qname) => resolve_concept EXACT when definition valid.
- Scope: production ingestion wiring OUT OF SCOPE (T55 s10). Composer = standalone module + tests.
