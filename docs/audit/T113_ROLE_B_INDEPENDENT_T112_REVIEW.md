# T113 — Role B Independent Audit of T112 (Raw-Byte Trust Boundary)

**Role:** Independent Reviewer (Role B). Read-only. No code/tests changed.
**Governing rule:** 宁可少一只 SOLVED，也不能多一只错误的 SOLVED.

---

## 1. Verdict

**ACCEPT.**

T112 closes the T111 extractor-injection bypass: the public `extractor=` kwarg is gone (TypeError), `ingest_share_facts` owns the real `FilingShareExtractor`, and the only injectable dependency is a **raw-byte transport** (`client=`) whose bytes are re-hashed and identity-validated inside `fetch_filing_instance_authenticated`. No caller-controlled path can mint trusted provenance without the authenticated fetch/identity validation. P6 and the complete binding remain intact. No production wiring.

---

## 2. Repository integrity

- Branch `agent/t18-a03-m5-phase1a-fix2`; **HEAD `fd99f4f`** before/after.
- T112 hashes **match**: producer `cc834614…`, extractor `eb474a27…`, T108 test `e263f0dc…`, T112 test `3246b649…`.
- Baseline intact: `share_observation_composer` `4d6d5919…`, `share_count_evidence` `994cd1e6…`, `share_count_engine` `ed19a68a…`, `sec_evidence_ingestion` `c20f994c…`, `evidence_context_builder` `b1cdfa67…`, `telegram_bot` `e4403721…`. The only authorized change is `data/filing_share_extractor.py` `06fe77bf…→eb474a27…` (the `client=` seam). No source/test changed by the audit; no destructive git ops; no commit/push/merge/PR/deploy.

---

## 3. P1 — extractor-injection bypass — CLOSED
- `ingest_share_facts(ticker, *, cutoff, client=None, target_cik=None)` (producer L382) — the `extractor` parameter is **removed**. Probe: `ingest_share_facts("X", extractor=object())` → **TypeError**; `ingest_share_facts([_fact()], ...)` (list-of-facts) → **TypeError** (ticker must be a str).
- It constructs `FilingShareExtractor(client=client)` itself (L400) and calls `.extract(ticker)` — callers pass a ticker, never facts/identities/extractors.
- `produce_share_facts(facts, ...)` never mints (returns `provenance=None`) — probe confirmed.

## 4. Raw-byte transport trust boundary — SOUND
- The `client` is a **raw-byte transport** (`fetch_raw(url, source_id=...) → {ok, body, sha256}`), not an authenticated-fetch replacement. `FilingShareExtractor.__init__(client=None)` stores `self._client`; `extract` passes it to `fetch_filing_instance_authenticated(record=..., instance_name=..., client=self._client)`.
- Inside `fetch_filing_instance_authenticated`: `sec = client if client is not None else _default_sec_client()` → `sec.fetch_raw(url)` → `if not body or not digest: return None` → **re-hash** `if hashlib.sha256(body).hexdigest() != digest: return None` → `build_filing_identity(...)`.
- The identity is built from the **submissions `record`** + URL by `build_filing_identity` — the client cannot supply facts, identities or a trusted digest. A transport-declared digest is never trusted by itself (the wrapper re-hashes the actual bytes).

## 5. SHA256 & filing identity verification — SOUND
- Digest computed from the actual returned bytes; compared to the declared digest (mismatch → reject).
- `build_filing_identity` validates cik/accession/form/period against the record; `_url_identifies` enforces https + SEC host + cik/accession path.
- T112 tests: `test_wrong_digest_rejected` (sha `"a"*64` vs real bytes → reject), `test_ok_false_rejected`, `test_empty_body_rejected`, `test_changed_bytes_change_digest` (bytes change → digest changes → new identity), `test_build_filing_identity_rejects_wrong_cik`, `test_url_identifies_rejects_non_sec`.

## 6. P6 & complete binding regression — INTACT
- `ComposedShareProvenance.marker` defaults to `None` (probe: signature default `None`); only `_mint_composed_share_provenance` supplies `_COMPOSED_PROVENANCE_MARKER`.
- `verify` still requires all 7 identity args (any `None` → False), recomputes `observation_digest` and `fact_digest`, checks `_fact_matches_observation`. `trusted_share_provenance(fact)` with no args → False.

## 7. Positive integration test — GENUINE (network-only mocked)
`_genuine`/`test_real_fetch_executes_and_verifies`:
- **Mocked:** `IdentityResolver`, `_get_latest_filings`, `_fetch_json` (SEC metadata network) and the raw-byte `client=_FakeTransport(_XML)` (transport).
- **Executes (real production logic):** `FilingShareExtractor.extract` → `fetch_filing_instance_authenticated` (URL check + `fetch_raw` + **SHA256 re-hash** + `build_filing_identity`) → `parse_share_facts_from_xbrl` → `compose_share_observations` → `produce_share_fact` → `_mint_composed_share_provenance` → `trusted_share_provenance`.
- `test_changed_bytes_change_digest` shows changed bytes → new digest → new identity → verify against actual bytes. Only the lowest-level network is mocked — satisfies T113 §6.

## 8. Default production compatibility — INTACT
- `FilingShareExtractor()` is constructed with **no args** in production (`data/share_count_engine.py:737`, `data/filing_share_extractor.py:656`); the new `client=None` default → `_default_sec_client()` → real `SecEdgarClient`, unchanged. `client=` is passed **only** by the (unwired) Phase C producer (`share_fact_producer.py:400`). No production path passes `client`. No new fallback/cache/stale identity.

## 9. T93–T98 compatibility — INTACT
- `analysis/share_count_evidence.py` (`994cd1e6…`) and `data/share_count_engine.py` (`ed19a68a…`) unchanged; T93 `_mint_share_fact_provenance` / `ShareFactProvenance` untouched; the Phase C mint is a distinct private name; no import cycle.

## 10. Independent mutation results (reversible; restored to `cc834614`/`eb474a27`)
| Mutation | Result |
|---|---|
| M1 skip re-hash (`fetch_filing_instance_authenticated`) | **1 failed** (caught — `test_wrong_digest_rejected`) |
| M2 accept `extractor=` kwarg (`**kwargs`) | **2 failed** (caught — `test_old_extractor_kwarg_rejected`, `test_fake_extractor_object_rejected`) |
| M3 marker default → real sentinel | **1 failed** (caught — `test_direct_construction_fails`) |

Source restored exactly (`cc834614…`, `eb474a27…`). Deeper mutations (bypass `build_filing_identity`, partial-identity verify) not separately replayed — NOT INDEPENDENTLY VERIFIED beyond the T112/T110 tests, which cover them.

## 11. Regression & Ruff
- Focused T112+T110+T108+T106: **81 passed**.
- T100/T102/T104/T93/T95/T97/filing_evidence: **120 passed** (extractor `client` seam is backward-compatible).
- Full suite: `[a-m]` 772/19 skip; `[n-z]` 2719/2 skip; stress 183/1 skip; audit 1673/3 skip → **5347 passed / 25 skipped / 0 failed**.
- Ruff `E4,E7,E9,F` clean on the four T112 files.

## 12. Unresolved defects / coverage gaps
- None material. Bounded: (a) a caller-supplied `client` controls the **raw bytes** (a network mock) — explicitly permitted by the task ("Do not confuse a caller-controlled raw-byte transport with a caller-controlled authenticated fetch implementation"); the wrapper still validates hash + identity against the submissions record. (b) The private `_mint_composed_share_provenance` is importable — "arbitrary hostile code in the same process" (module-private sentinel), not a public path. (c) Deeper mutations not independently replayed (noted above).

## 13. Final status
- Phase B composition: **INDEPENDENTLY ACCEPTED.**
- Phase C original implementation: **REJECTED** (T109).
- T110 amendments: **REJECTED** (T111 — P6/binding fixed; extractor-injection bypass remained).
- **T112 amendments: INDEPENDENTLY ACCEPTED** (P1 bypass closed; P6/binding intact).
- Genuine SEC ShareFact producer: **ESTABLISHED** (via `ingest_share_facts(ticker)` — authenticated fetch + re-hash + identity validation + parse + compose + mint; only the raw-byte transport is injectable, and it is validated).
- Genuine positive qualification path: **NOT AVAILABLE.**
- Production qualification wiring: **NOT AUTHORIZED.**
- Production readiness: **BLOCKED.**
- M5: **PROHIBITED.**

This ACCEPT authorizes no Phase D work and no production qualification wiring. No code or tests were modified; nothing committed.

**Report SHA256:** `939d99260a25950ff7c31621c1f6c8345ade1d97611fabcbce8fe4d9a322f42d`
