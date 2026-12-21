# T109 Progress — Role B independent audit of T108 (Phase C ShareFact producer)

## Status: complete — verdict REJECT (material false-trust path: public ingest_share_facts mints trusted provenance from caller-fabricated FilingShareFacts; provenance directly constructible). Composition/construction chain otherwise careful; N-1/N-2 resolved; no production wiring. Production BLOCKED.

## Verified
- Integrity: HEAD fd99f4f before/after; T108 hashes match (producer 87cbccf8, composer 4d6d5919, test b8b77bc0); baseline intact (filing_share_extractor 06fe77bf, share_count_engine ed19a68a, share_count_evidence 994cd1e6, sec_evidence_ingestion c20f994c); T106/T107 docs intact. No source/test change by audit; no commit/push/merge/PR/deploy.
- A: ComposedShareObservation is plain dataclass (public); produce_share_fact accepts any real obs but returns provenance=None; trusted path is ingest_share_facts(FilingShareFact[]) which re-validates identity FIELDS only (digest format 64-hex, not byte-provenance).
- B DEFECT: ComposedShareProvenance.marker defaults to real _FACT_PROVENANCE_MARKER -> directly-constructed provenance verifies (P6 True). _mint private but importable.
- C MOSTLY GOOD: fact_digest binds accession/value/caliber/concept/unit/dimensions/period -> P2 cross-accession transplant False, P3 value False, P4 unchanged True, P5 wrong-cik False. GAP: verify() with omitted identity args skips cik/payload/availability/metric/scope; observation_digest stored but never recomputed; same-accession different-payload would pass verify(fact).
- D COHERENT but name collision: _mint_share_fact_provenance in share_fact_producer.py (Phase C, ComposedShareProvenance) vs share_count_evidence.py (T93, ShareFactProvenance); distinct, not accepted by build_share_count_evidence; Phase D adapter needed.
- E GOOD: produce_share_fact re-validates metric/unit/value>0/dimensions; preserves fields; calibers distinct; class-specific stays class-specific; constructed ShareFact provenance=None.
- F PARTIAL: ingest_share_facts does not fetch/extract; trusts caller-supplied facts. Genuine path requires FilingShareExtractor().extract() first (test_extractor_to_provenance does, real digest). But test_flow_produces_trusted_provenance feeds fabricated _fact() (sha 'a'*64) -> trusted provenance (P1 True).
- P1 fabricated fact -> ingest_share_facts -> 1 fact trusted=True (FALSE-TRUST). P6 direct-constructed provenance verifies fabricated fact True (FORGED).
- N-1 RESOLVED: _resolve_conflicts keeps distinct accessions separate (by_accession.setdefault), collapses same-accession, sorted -> order-independent.
- N-2 RESOLVED: T106 report L124-129 states 3439/21 + 183/1 + 1673/3 = 5295/25, clarifies 165+18 = one partition.
- Tests: focused T108+T106 = 52 passed; Ruff clean on the 3 files. Mutations 8/8 not replayed (P1/P6 demonstrated directly).
- Wiring: no production import of share_fact_producer; no Telegram/qualification/router; no SOLVED; M5 off. share_count_evidence.py _mint is the untouched T93 one.

## Amendments (for later Role A; not implemented)
1. Establish origin in minting boundary: ingest_share_facts runs extractor itself (ticker) OR re-verifies identity.payload_sha256 against real bytes OR require a creation capability on FilingInstanceIdentity set only by fetch_filing_instance_authenticated.
2. ComposedShareProvenance.marker default None (set only by _mint); verify rejects missing marker.
3. Bind cik/payload/availability/metric/scope into verify (fold into digest or make identity args mandatory).
4. Clarify _mint_share_fact_provenance name collision before Phase D.

## Status preserved
Phase B composition INDEPENDENTLY ACCEPTED; Phase C REJECTED (pending amendment+re-review); Genuine SEC ShareFact producer NOT ESTABLISHED; Genuine positive qualification path NOT AVAILABLE; Production qualification wiring NOT AUTHORIZED; Production readiness BLOCKED; M5 PROHIBITED. No code/test changes by Role B.
