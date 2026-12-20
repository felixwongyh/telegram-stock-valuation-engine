# T113 Progress — Role B independent audit of T112 (raw-byte trust boundary)

## Status: complete — verdict ACCEPT. T112 closes the T111 extractor-injection bypass (extractor= kwarg removed -> TypeError; only raw-byte client= injectable, validated by wrapper); P6/binding intact; positive test mocks only SEC network + raw-byte transport; 3/3 key mutations caught; no production wiring. Production BLOCKED.

## Verified
- Integrity: HEAD fd99f4f before/after; T112 hashes match (producer cc834614, extractor eb474a27, T108 test e263f0dc, T112 test 3246b649); baseline intact (composer 4d6d5919, share_count_evidence 994cd1e6, share_count_engine ed19a68a, sec_evidence_ingestion c20f994c, evidence_context_builder b1cdfa67, telegram_bot e4403721). Only authorized change: filing_share_extractor 06fe77bf->eb474a27 (client seam). No destructive git; no commit/push.
- P1 CLOSED: ingest_share_facts(ticker, *, cutoff, client=None, target_cik=None) — extractor param removed; probe: extractor= -> TypeError, list-of-facts -> TypeError; produce_share_facts never mints.
- Raw-byte boundary SOUND: client is fetch_raw transport; wrapper fetch_filing_instance_authenticated re-hashes body (sha256(body)!=digest -> None) + build_filing_identity from submissions record + URL; transport-declared digest not trusted alone.
- SHA256/identity: computed over actual bytes, compared; wrong digest/empty/ok=False/changed-bytes -> reject; wrong cik/non-SEC URL -> reject (T112 tests).
- P6/binding INTACT: marker default None; 7 mandatory identity args; observation_digest + fact_digest recomputed; trusted_share_provenance(fact) no-args -> False.
- Positive integration GENUINE: mocks only IdentityResolver/_get_latest_filings/_fetch_json (SEC metadata) + raw-byte client; real fetch_filing_instance_authenticated (re-hash+identity) + parse + compose + produce + mint + verify run.
- Default prod compat INTACT: FilingShareExtractor() (no args) in share_count_engine.py:737 / filing_share_extractor.py:656; client= passed only by unwired producer (share_fact_producer.py:400). No prod path passes client.
- T93-T98 INTACT: share_count_evidence 994cd1e6, share_count_engine ed19a68a unchanged.
- Mutations (restored cc834614/eb474a27): M1 skip-rehash 1 failed, M2 accept extractor kwarg 2 failed, M3 marker default 1 failed -> all caught. Deeper mutations not separately replayed.
- Tests: focused T112+T110+T108+T106 = 81 passed; T100/T102/T104/T93/T95/T97/filing = 120 passed; full suite 772+2719+183+1673 = 5347 passed / 25 skipped / 0 failed. Ruff clean on 4 T112 files.
- Wiring: no production import of share_fact_producer.

## Bounded notes
Caller-supplied client controls raw bytes (network mock) — explicitly permitted; wrapper still validates hash+identity. Private _mint_composed_share_provenance importable = arbitrary hostile code, not public path. Deeper mutations not replayed.

## Status preserved
Phase B INDEPENDENTLY ACCEPTED; Phase C original REJECTED; T110 amendments REJECTED; T112 amendments INDEPENDENTLY ACCEPTED; Genuine SEC ShareFact producer ESTABLISHED (ingest_share_facts(ticker), raw-byte transport validated); Genuine positive qualification path NOT AVAILABLE; Production qualification wiring NOT AUTHORIZED; Production readiness BLOCKED; M5 PROHIBITED. No code/test changes by Role B.
