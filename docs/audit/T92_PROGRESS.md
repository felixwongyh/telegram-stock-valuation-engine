# T92 Progress — Genuine SEC ShareFact Producer Feasibility (read-only)

## Status
Read-only audit complete. No source/test modified; no producer built; no wiring; no
M5. HEAD `fd99f4f` unchanged.

## Key findings
- **Genuine share extraction EXISTS:** `data/filing_share_extractor.py` parses
  filing-instance XBRL with dimensions; concepts include outstanding
  (`EntityCommonStockSharesOutstanding`, `CommonStockSharesOutstanding`), issued, and
  weighted-average basic/diluted. `ShareCaliber` separates them; `MarketData` keeps
  `sec_weighted_avg_basic/diluted` apart from `shares_outstanding`.
- **Selection + ShareFact construction EXIST:** `share_count_selector.select_share_count`
  and `share_count_engine._enrich_from_filing_xbrl` (→ `ShareFact`, source
  `"filing_xbrl"`), used in production by `data/providers.py:3017`.
- **T66 binding is MISSING:** the only `_EvidenceProvenance` minting site is
  `ingest_sec_evidence` (companyfacts payload). The share path is separate; its
  `ShareFact.provenance` is `None`; nothing mints `ShareFactProvenance` for shares.
- **Schema limits:** no shares `CanonicalMetric`; `SecProvenance` has no `dimensions`;
  `ComposedObservation` cannot express dimensions/caliber/scope/period_start/
  availability/target (hence `_composition_has_matching_share_obs` never matches);
  `ShareFact` lacks `cik`; `ShareFact.dimensions` is `str(dict)` (lossy); `companyfacts`
  vs filing-instance XBRL are different payloads (`payload_sha256` coverage).

## Feasibility verdict
Feasible and **bounded**: the extraction/selection/construction already exist; the
remaining work is to bring share facts into the authenticated composition (dimensions
+ shares metric), add `cik`, canonicalize dimensions, and mint `ShareFactProvenance`
inside the ingestion boundary — **without** a new signer/authority and **without**
modifying `_EvidenceProvenance`. Not implemented in this task.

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
