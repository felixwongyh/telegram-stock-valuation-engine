# T112 — Role A: Close the T111 Extractor-Injection Trust Bypass

Narrow repair of the T111 P1 (caller-controlled `extractor=` injection). Baseline
`agent/t18-a03-m5-phase1a-fix2` @ `fd99f4f` (unchanged before/after). Governing rule:
**宁可少一只 SOLVED，也不能多一只错误的 SOLVED。**

## 1. Original T111 bypass and exact repair

**Bypass** (reproduced): `ingest_share_facts(ticker, *, cutoff, extractor=None, ...)`
accepted a caller-supplied `extractor` whose `.extract(ticker)` returns fabricated
`FilingShareFact`s → trusted `ComposedShareProvenance` was minted from them.

**Repair**: the public trusted entry owns the production `FilingShareExtractor` and the
entire fetch→compose→construct→mint sequence. `extractor=` is gone. The only injectable
dependency is a **raw-byte transport** (`client`) consumed by the real
`fetch_filing_instance_authenticated`. The T110 facts-arg shape remains rejected
(`TypeError`); `produce_share_facts(facts, ...)` still constructs only (no mint).

## 2. Final public API signature

```python
ingest_share_facts(ticker: str, *, cutoff, client=None, target_cik=None) -> ShareFactProductionResult
produce_share_facts(facts, *, cutoff, target_cik=None) -> ShareFactProductionResult   # construction only, no mint
produce_share_fact(obs) -> ShareFact                                                   # construction only, no mint
trusted_share_provenance(fact, *, cik, accession, payload_sha256, form, period, instance_url, availability) -> bool
```

## 3. Why caller-controlled extractor injection is no longer possible

`ingest_share_facts` has no `extractor` parameter; passing one raises `TypeError`. It
always constructs `FilingShareExtractor(client=client)` itself and runs
`extract → compose → construct → mint` internally. Callers cannot supply facts, an
extractor, or an arbitrary object that returns facts/identities.

## 4. The one injectable dependency (`client`) and why it cannot bypass authentication

`client` is a raw-byte transport (`fetch_raw(url, *, source_id=...) -> outcome`). The
real `fetch_filing_instance_authenticated` performs, on whatever bytes the transport
returns: `sha256(body)` computation, equality against the transport-declared digest,
`_url_identifies` host/path check (https + `www.sec.gov` + `/edgar/data/{cik}/{acc}/`),
and `build_filing_identity` validation (cik/accession/form/period against the SEC
submissions record). The client controls **only the response bytes** — it cannot supply
facts, identities, or a pre-blessed digest (the digest is recomputed and re-checked).
`FilingShareExtractor.__init__(client=None)` is an additive byte-transport seam;
production (`client=None`) is byte-for-byte the prior behavior.

## 5. Positive end-to-end execution trace

`tests/test_t112_extractor_injection_boundary.py::TestGenuinePositive` runs
`ingest_share_facts("X", client=<transport returning real XBRL bytes>)`. Executed by
**production code** (only the SEC network responses — resolver, submissions, index —
are monkeypatched; the transport returns bytes):
1. `SecEdgarClient.fetch_raw`-equivalent byte transport returns the response bytes;
2. `fetch_filing_instance_authenticated` computes `sha256(bytes)` and verifies it;
3. `_url_identifies` host/path + `build_filing_identity` validation execute;
4. `parse_share_facts_from_xbrl` (real extractor parsing) executes;
5. `compose_share_observations` + `produce_share_fact` + `_mint_composed_share_provenance`;
6. `trusted_share_provenance` verifies against the known identity.
`TestInjectionCannotBypass::test_changed_bytes_change_digest` shows that different
response bytes change the digest and invalidate the original identity/provenance.

## 6. Negative adversarial tests (T112, 12)

Old `extractor=` rejected (TypeError); fake extractor object rejected; caller facts
never mint; caller observation never mints; fabricated 64-hex digest → no provenance;
wrong 64-hex digest rejected by the real hash check; `ok=False`/empty-body rejected;
changed bytes change the digest; wrong-CIK identity rejected; non-SEC host/path
rejected.

## 7. Mutation results (7/7 caught; restored)

| ID | Mutation | Caught by |
|---|---|---|
| M1 | reintroduce `extractor=` injection | `test_old_extractor_kwarg_rejected` |
| M3 | skip raw-byte SHA256 | `test_wrong_digest_rejected` |
| M5 | skip filing identity validation | `test_build_filing_identity_rejects_wrong_cik` |
| M6 | skip SEC host/path | `test_url_identifies_rejects_non_sec` |
| M7 | restore valid marker default | `test_direct_construction_fails` (T110) |
| M8 | skip observation digest recompute | `test_observation_digest_recomputed` (T110) |
| M9 | allow omitted/partial identity | `test_omitted_identity_fails` (T110) |

(M2 "fake extractor mints" folds into M1; M4 "skip re-verification" folds into M3.)
All restored; hashes verified (`cc834614…` producer, `eb474a27…` extractor).

## 8. Regression and Ruff

- Focused (T112+T108+T106+T110+T100/T102/T104+T93/T95/T97+T88/T86/T82/T84): **304 passed**
- Top-level: **3491 passed / 21 skipped**
- Stress (excl t10): **165 / 1**; t10: **18** → stress partition **183 / 1**
- Audit: **1673 passed / 3 skipped**
- **Total: 5347 passed / 25 skipped / 0 failed** (3491 + 183 + 1673)
- Ruff (`E4,E7,E9,F`) on all changed files → **All checks passed.**

## 9. Changed files and hashes

- `analysis/share_fact_producer.py` `cc834614…`
- `data/filing_share_extractor.py` `eb474a27…` (additive `client` byte-transport seam;
  production `client=None` unchanged) — **the one baseline file changed, strictly
  necessary for transport injection**
- `tests/test_t108_share_fact_producer.py` `e263f0dc…`
- `tests/test_t112_extractor_injection_boundary.py` `3246b649…` (new)
- Unchanged: `share_observation_composer.py` `4d6d5919…`, `share_count_evidence.py`
  `994cd1e6…`, `share_count_engine.py` `ed19a68a…`, `sec_evidence_ingestion.py`
  `c20f994c…`, `evidence_context_builder.py` `b1cdfa67…`, `telegram_bot.py` `e4403721…`.

## 10. P6 and complete binding remain unchanged

`ComposedShareProvenance.marker` still defaults to `None`; direct construction still
fails; `verify` still requires all seven identity args, recomputes `observation_digest`
and `fact_digest`, and checks fact↔observation consistency (re-exercised by T110 tests).

## 11. T93–T98 semantics intact

`analysis/share_count_evidence.py::_mint_share_fact_provenance`, `ShareFactProvenance`,
and `build_share_count_evidence` are byte-identical (`994cd1e6…`); T93/T95/T97 tests
pass. `data/share_count_engine.py` unchanged (`ed19a68a…`).

## 12. Authorization status

This is implementation only. **Independent Role B acceptance is still required.**
Until Role B accepts T112:

- Phase B: **INDEPENDENTLY ACCEPTED**
- Phase C: **NOT ESTABLISHED**
- Genuine SEC ShareFact producer: **NOT ESTABLISHED**
- Genuine positive qualification path: **NOT AVAILABLE**
- Production qualification wiring: **NOT AUTHORIZED**
- Production readiness: **BLOCKED**
- M5: **PROHIBITED**
