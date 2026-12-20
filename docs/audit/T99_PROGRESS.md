# T99 Progress — Read-only SEC ShareFact production integration readiness audit

## Status: complete — Phase A (authenticated fetch + identity binding) SAFE to authorize; producer NOT AVAILABLE; production BLOCKED.

## Verified
- Integrity: HEAD fd99f4f; T88-T97 hashes intact (share_count_evidence 994cd1e6, share_count_engine ed19a68a, sec_evidence_ingestion c20f994c, test_t93 07bc2b99); T98 report present (7930 bytes). No commit/push/merge/PR/deploy; no cache contamination.
- Production path: providers.py L3017-3026 -> ShareCountEngine().fetch -> _enrich_from_filing_xbrl -> FilingShareExtractor().extract (direct httpx _fetch_text -> r.text, NO sha256) -> ShareFact(provenance=None, dimensions=canonical_dimensions) -> mkt.sec_share_count -> share_count_selector (models/multiples.py, models/bank.py).
- Existing in production: ShareCountEngine, FilingShareExtractor, share_count_selector, canonical_dimensions/parse_dimensions/_dimensions_trust_ok.
- Missing/unwired: fetch_raw (T93, raw bytes+sha256) NOT wired (extractor uses r.text); ingest_sec_evidence (no consumer); compose_share_observations ABSENT; ShareFactProvenance/_mint (no consumer); build_share_count_evidence (no consumer). Production ShareFact.provenance=None.
- SEC source auth gap: no raw-byte preservation, no sha256 over instance bytes, cik/accession from submissions JSON not bound to instance bytes. companyfacts vs filing-instance are distinct payloads. Required: fetch via fetch_raw + bind (cik,accession,form,period) to payload sha256.
- Financial correctness: calibers/dimensions/scope/period/availability must be bound in composition; never substitute weighted-avg for period-end, class-specific for issuer-wide, market-implied for SEC-reported; exactly-one obs; unit/scale reject.
- Failure matrix: 21 scenarios each with fail-closed outcome (wrong CIK/accession/hash, empty, period, availability, amendment, duplicate, caliber, missing/legacy/forged dims, multi-class, issuer-vs-class, unit, obs/prov mismatch, mutation, reuse, caller digest, no source auth).
- Staged plan: A authenticated fetch+identity binding (read-only); B composition; C ShareFact+provenance mint (inside controlled ingestion); D real SEC e2e +/- tests; E Role B review. No phase enables live qualification wiring or M5.
- Recommendation: Phase A SAFE to authorize (read-only; no mint; no qualification wiring) with preconditions (fetch_raw, identity->hash bind, canonical_dimensions).

## Status
Genuine SEC ShareFact producer NOT AVAILABLE; positive path NOT AVAILABLE; Production SEC integration NOT AUTHORIZED; Live qualification wiring NOT AUTHORIZED; Production readiness BLOCKED; M5 PROHIBITED. No source/test changes by Role B.
