# T101 Progress — Role B independent review of T100 Phase A (SEC raw fetch + identity binding)

## Status: complete — verdict ACCEPT WITH REQUIRED AMENDMENTS (R-C1 identity-not-per-fact; R-C2 errors=replace; R-C3 missing-contact test gap). No false-qualification. Production BLOCKED.

## Verified
- Integrity: HEAD fd99f4f before/after; T100 hashes match (filing_share_extractor 8307c457, test_t100 545b6d33); T66/T93/T95/T97 intact (sec_evidence_ingestion c20f994c, share_count_engine ed19a68a, share_count_evidence 994cd1e6, test_t93 07bc2b99); T98/T99/T100 reports present. No commit/push/merge/PR/deploy; no cache contamination.
- Raw-byte integrity PASS: fetch_raw returns raw bytes + sha256(body) over exact bytes; fetch_filing_instance_authenticated re-hashes body and rejects mismatch; same body decoded for extraction (hashed==extracted); caller cannot supply hash; empty/missing/mismatch/non-200 reject.
- URL/host/redirect PASS: _url_identifies requires https + www.sec.gov + /edgar/data/{cik}/{accession}/; path traversal (/,..) rejected; httpx no follow_redirects (default) -> no cross-host redirect.
- Identity binding PASS: build_filing_identity validates cik/accession/form/period against submissions record + URL; missing fields/digest -> None; companyfacts vs filing-instance separate identities.
- R-C1 BOUNDED: self._identities[ticker] is separate mutable state, NOT per-fact (ShareFact has no identity; _identity discarded); acceptable Phase A, must be structural before Phase C.
- Contact/failure PASS but R-C3: _default_sec_client fails closed (except->None); no-contact->None verified; BUT M7 accept-missing-contact mutation NOT caught (26 passed) -> test gap.
- R-C2 BOUNDED: xml_bytes.decode(utf-8, errors=replace) can silently alter malformed XBRL; recommend strict decode + reject (digest over raw bytes is correct).
- Financial semantics unchanged; ShareFact.provenance default None (share_count_engine:199).
- Scope: no compose_share_observations / ShareFactProvenance / _mint / _EvidenceProvenance / _composition_digest / build_share_count_evidence / live qualification / M5.
- Regression: focused 117; full suite 772+2618+183+1673 = 5246 passed / 25 skipped / 0 failed. Ruff clean.
- Mutations (independent, restored 8307c457): M2 hash-A-extract-B 4f, M3 skip-rehash 1f, M4 accept-http 1f, M5 accept-wrong-host 1f, M6 accept-form-mismatch 1f => caught; M7 accept-missing-contact 0f NOT caught. r.text-fallback and companyfacts-conflation mutations not re-run (probe/source show fallback off-path, identities separate).

## Verdict
ACCEPT WITH REQUIRED AMENDMENTS (R-C1, R-C2, R-C3). Raw-byte + identity + URL + contact core correct. Genuine SEC ShareFact producer NOT AVAILABLE; positive path NOT AVAILABLE; ShareFact provenance NOT MINTED; Live qualification wiring NOT AUTHORIZED; Production readiness BLOCKED; M5 PROHIBITED. No source/test changes by Role B.
