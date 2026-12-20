# T111 Progress — Role B independent audit of T110 (authenticated ShareFact provenance repair)

## Status: complete — verdict REJECT (P6 FIXED, complete binding FIXED, produce_share_facts never mints; but P1 NOT fully closed: public `extractor=` injection mints trusted provenance from a fake extractor returning fabricated facts). Production BLOCKED.

## Verified
- Integrity: HEAD fd99f4f before/after; T110 hashes match (producer 20c59841, T108 test 962f5fd0, T110 test 3a093098); baseline intact (filing_share_extractor 06fe77bf, share_count_engine ed19a68a, share_count_evidence 994cd1e6, share_observation_composer 4d6d5919, sec_evidence_ingestion c20f994c). No source/test change by audit; no commit/push/merge/PR/deploy.
- P1 NOT CLOSED: ingest_share_facts(ticker, extractor=None) runs extractor.extract(ticker); extractor is caller-injectable. Probe: FakeExtractor returning fabricated fact (sha 'a'*64) -> 1 fact, marker set, trusted(full)=True. Task §3: "a test double must not silently become a production trust bypass" / "classify it as a material defect". Mitigating: default path (FilingShareExtractor()) genuine; produce_share_facts never mints; old list-of-facts shape rejected (TypeError).
- P6 FIXED: marker default None (L181); only _mint_composed_share_provenance sets real _COMPOSED_PROVENANCE_MARKER (L324); verify rejects marker != sentinel. Direct construction default -> False.
- Complete binding FIXED: verify requires all 7 identity args (any None -> False); recomputes observation_digest from live prov + fact_digest from live fact + _fact_matches_observation. trusted_share_provenance(fact) no-args -> False (probe).
- Positive integration PARTIAL: _genuine mocks fetch_filing_instance_authenticated (bypasses fetch_raw + re-hash; ida.payload_sha256=sha256(_XML) built directly). Real parse/compose/mint execute; actual byte-hash validation does not.
- T93-T98 INTACT: share_count_evidence.py 994cd1e6 unchanged; distinct private name; no production caller.
- Tests: focused T110+T108+T106 = 69 passed; Ruff clean on 3 files. No test covers extractor-injection bypass.
- Wiring: no production import of share_fact_producer.

## Amendments (for later Role A; not implemented)
1. Close extractor injection: drop param OR require isinstance(extractor, FilingShareExtractor) OR take a client (mock fetch_raw). A fake .extract() must never mint.
2. Positive test mocks transport (fetch_raw), not fetch_filing_instance_authenticated, so real byte hash + re-hash runs.
3. Add negative test: ingest_share_facts(ticker, extractor=fake) -> provenance None / rejected.

## Status preserved
Phase B INDEPENDENTLY ACCEPTED; Phase C original REJECTED; T110 amendments REJECTED (P1 extractor-injection bypass remains); Genuine SEC ShareFact producer NOT ESTABLISHED; Genuine positive qualification path NOT AVAILABLE; Production qualification wiring NOT AUTHORIZED; Production readiness BLOCKED; M5 PROHIBITED. No code/test changes by Role B.
