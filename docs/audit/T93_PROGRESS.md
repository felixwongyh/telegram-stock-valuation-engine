# T93 Progress — Genuine SEC ShareFact Provenance Bridge

## Status
Bridge **components** implemented (additive, fully verified). End-to-end positive
provenance path **NOT AVAILABLE** (requires real SEC ingestion to verify; final
ingestion wiring not implemented). HEAD `fd99f4f` unchanged.

## Implemented
- `data/share_count_engine.py::canonical_dimensions` (sorted JSON of [axis,member]
  pairs; missing=None, empty="[]", legacy string passthrough; no strip/lower; malformed
  → sentinel) + used in `_enrich_from_filing_xbrl` (replaces lossy `str(dict)`).
- `data/filing_facts.py`: `SecProvenance.dimensions` + `as_dict()` (so the composition
  digest covers dimensions).
- `analysis/sec_concept_mapping_composer.py`: `ComposedObservation` share fields
  (period_start/availability/dimensions/caliber/scope/target_ticker/target_share_class)
  + `as_dict()`.
- `analysis/sec_evidence_ingestion.py`: `_composition_digest` covers the share
  observation fields (availability/caliber/scope/target_*; dimensions/period_start via
  `provenance.as_dict()`). **No `_EvidenceProvenance` change.**
- `data/sec_edgar_client.py::fetch_raw` — verbatim XBRL payload + `sha256`, no JSON.

## Tests
- `tests/test_t93_sharefact_provenance_bridge.py` (23): canonical dimensions;
  SecProvenance/ComposedObservation fields; digest coverage; fetch_raw; fail-closed.
- Mutation 10/10 caught (canonical dims lower/no-sort, digest caliber, fetch_raw JSON,
  as_dict dimensions; plus T88/T90 invariants), restored + hash-verified.

## Regression
- Top-level 3322/21; stress 165/1 + 18; audit 1673/3 → **5178 passed / 25 skipped / 0 failed**.
- Ruff clean. `analysis/share_count_evidence.py` = `62ed5ac6…` unchanged. No `/val`,
  router, report, dashboard, or M5 wiring; no cache.

## Remaining blocker (documented)
`compose_share_observations` + `ingest_sec_evidence` fetch/append/mint (steps 2-wiring,
3–5) are not implemented: they need a share `CanonicalMetric` + share `MappingDecision`
(M3 rule), and the genuine positive path can only be verified against real SEC
ingestion (unavailable offline). `ShareFact` still lacks `cik`.

## Final status
- T88–T90 ShareFact binding: CLOSED
- T91 review: ACCEPTED
- T66 provenance boundary: INTACT
- Genuine SEC ShareFact producer: NOT AVAILABLE
- Positive genuine SEC ShareFact path: NOT AVAILABLE
- Production SEC integration: NOT AUTHORIZED
- Live qualification wiring: NOT AUTHORIZED
- Production readiness: BLOCKED
- M5: PROHIBITED
