# T128 Progress — Role B independent re-audit of T127 issued-vs-outstanding correction

## Status: complete — verdict ACCEPT. T126 finding CLOSED: CommonStockSharesIssued refused (ok=False, mapping=None, metric=None, UNSUPPORTED_CONCEPT) via two independent code-level gates (_ACCEPTED_CONCEPTS + _CONCEPT_TAXONOMY). Other 4 concepts unchanged. Allow-list correct subset (excludes non-mappable SharesOutstanding). No regressions. D4 still required. Production BLOCKED.

## Verified
- Integrity: HEAD fd99f4f; T127 composer 0ffa3ab3, test 44b26416; only those 2 files changed; protected baseline intact (bridge 06bf8b71, adapter d95c0d8f, Evidence b69e123e, obs-composer 4d6d5919, sec_concept_resolver 0a9fbdf8, producer cc834614, extractor eb474a27, engine ed19a68a, evidence_context_builder b1cdfa67). No destructive git; no commit/push.
- Issued correction: removed from _CONCEPT_TAXONOMY + excluded from _ACCEPTED_CONCEPTS; gate local not in _ACCEPTED_CONCEPTS -> UNSUPPORTED_CONCEPT; probe ok=False/mapping=None/metric=None.
- Positive controls (4): EntityCommonStockSharesOutstanding->period_end, CommonStockSharesOutstanding->period_end, WeightedAverageNumberOfSharesOutstandingBasic->weighted_basic, WeightedAverageNumberOfDilutedSharesOutstanding->weighted_diluted. All ok=True.
- Allow-list vs authoritative: _ACCEPTED_CONCEPTS subset of _SHARE_BASIS_CONCEPTS; AUTH-ACCEPTED={SharesOutstanding} (bare, not in _CONCEPT_SHARE_METRIC, not extracted -> not mappable, correct to exclude); ACCEPTED-AUTH=empty (no expansion). _CONCEPT_TAXONOMY keys == _ACCEPTED_CONCEPTS.
- Mutation probes: M1 taxonomy-only -> UNSUPPORTED_CONCEPT (allow-list gate); M2 allow-list-only -> TAXONOMY_UNKNOWN (taxonomy gate); M3 both patched (code change) -> accept (inherent; runtime caller cannot bypass); M4 restored -> UNSUPPORTED_CONCEPT. Defense-in-depth.
- Tests: focused 196; full 772+2798+183+1673 = 5426 passed / 25 skipped / 0 failed; ruff clean.

## Status preserved
T127 correction ACCEPT; issued false mapping CLOSED; other 4 unchanged; D1/D2/Phase C unchanged; D4 NOT IMPLEMENTED; Financial Evidence production wiring ABSENT; Production Qualification/SOLVED NOT AUTHORIZED; M5 PROHIBITED; Production readiness BLOCKED. No source/test/config/CHANGELOG changes by Role B. Recommended next: authorize D4 (explicit read-side verification function).
