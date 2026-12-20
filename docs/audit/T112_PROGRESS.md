# T112 Progress — Close T111 Extractor-Injection Trust Bypass

## Status
T111 P1 closed. `ingest_share_facts(ticker, *, cutoff, client=None, target_cik=None)`
now owns the production `FilingShareExtractor`; the only injectable dependency is a
raw-byte `client` transport (bytes hashed/verified/host-path/identity-validated by the
real `fetch_filing_instance_authenticated`). `extractor=` removed. `produce_share_facts`
still constructs only (no mint). P6 + complete binding unchanged.

## Changed
- `analysis/share_fact_producer.py` (`cc834614…`) — client transport, not extractor.
- `data/filing_share_extractor.py` (`eb474a27…`) — additive `client` byte seam
  (production `client=None` unchanged).
- `tests/test_t108_share_fact_producer.py` (`e263f0dc…`) — transport-only fixture.
- `tests/test_t112_extractor_injection_boundary.py` (`3246b649…`, new, 12).

## Verified
- Extractor injection rejected; fake extractor rejected; caller facts/observations never
  mint; fabricated/wrong digest rejected by the real hash check; changed bytes change
  the digest; wrong CIK / non-SEC host rejected; genuine positive via real fetch+parse+mint.
- Mutation 7/7 caught (M1 extractor, M3 SHA256, M5 identity, M6 host/path, M7 marker,
  M8 observation digest, M9 partial identity; M2→M1, M4→M3); restored.
- Focused 304 passed; top-level 3491/21; stress 183/1 (165 + 18); audit 1673/3 →
  **5347 passed / 25 skipped / 0 failed**. Ruff clean.
- Trust-boundary (T66/T93/T95/T97/T104/T106/telegram) byte-identical; no production
  caller; HEAD `fd99f4f`.

## Final status (pending independent Role B)
- Phase B: INDEPENDENTLY ACCEPTED
- Phase C: NOT ESTABLISHED
- Genuine SEC ShareFact producer: NOT ESTABLISHED
- Genuine positive qualification path: NOT AVAILABLE
- Production qualification wiring: NOT AUTHORIZED
- Production readiness: BLOCKED
- M5: PROHIBITED
