# T111 — Role B Independent Audit of T110 (Authenticated ShareFact Provenance Repair)

**Role:** Independent Reviewer (Role B). Read-only. No code/tests changed.
**Governing rule:** 宁可少一只 SOLVED，也不能多一只错误的 SOLVED.

---

## 1. Repository integrity

- Branch `agent/t18-a03-m5-phase1a-fix2`; **HEAD `fd99f4f`** before/after.
- T110 hashes **match**: producer `20c59841…`, T108 test `962f5fd0…`, T110 test `3a093098…`.
- Baseline intact: `filing_share_extractor` `06fe77bf…`, `share_count_engine` `ed19a68a…`, `share_count_evidence` `994cd1e6…`, `share_observation_composer` `4d6d5919…`, `sec_evidence_ingestion` `c20f994c…`. T109/T110 docs present. No source/test changed by the audit; no commit/push/merge/PR/deploy.

---

## 2. P1 (authenticated source origin) — **NOT CLOSED (material defect)**

`ingest_share_facts(ticker, *, cutoff, extractor=None, target_cik=None)` (L382) now runs `extractor.extract(ticker)` — good — but `extractor` is **caller-injectable**.

**Probe (reproduced):**
```
class FakeExtractor:
    def extract(self, ticker): return [<fabricated FilingShareFact, sha="a"*64>]
r = ingest_share_facts("AAPL", cutoff=..., extractor=FakeExtractor())
# → 1 fact, provenance.marker set, trusted_share_provenance(fact, <full identity>) == True
```
A caller-supplied fake extractor returns arbitrary facts that receive **trusted** provenance. The task explicitly flags this (adversarial probe #4): "An injected custom extractor can bypass authenticated fetch and still mint trusted provenance"; "A test double must not silently become a production trust bypass"; "If any caller-controlled route can mint trusted provenance without the authenticated source boundary, classify it as a material defect." → **Material defect.**

Mitigating: the **default** path (`extractor=None` → `FilingShareExtractor()`) is genuine; `produce_share_facts(facts, ...)` (L373) never mints (returns `provenance=None`), so the former "pass a list of facts" bypass is closed (`test_old_shape_rejected` raises `TypeError`). The only remaining bypass is the explicit `extractor=` injection.

---

## 3. P6 (direct provenance construction) — **FIXED**

- `ComposedShareProvenance.marker: Optional[object] = None` (L181) — default is **not** the sentinel.
- `_mint_composed_share_provenance` (L293) supplies `marker=_COMPOSED_PROVENANCE_MARKER` (L324) — the real marker is module-private.
- `verify` returns False unless `self.marker is _COMPOSED_PROVENANCE_MARKER` (L198). A directly-constructed object with default args → marker `None` → False. Replacing the marker with a non-sentinel → False. Obtaining the real sentinel requires importing a module-private symbol ("arbitrary hostile code in the same process" — acceptable per the task's caveat; not a public-API path).
- Tests `test_direct_construction_fails`, `test_marker_none_explicit`, `test_marker_incorrect`, `test_copied_provenance_other_fact` cover this.

---

## 4. Complete provenance binding — **FIXED**

`verify(fact, *, cik, accession, payload_sha256, form, period, instance_url, availability)` (L186):
- **All 7 identity args are mandatory**: `if any(provided[k] is None for k in _IDENTITY_FIELDS): return False` — omitted/partial identity fails closed.
- Validates cik (normalised), accession, payload_sha256 (lower), form, period, instance_url, availability (ISO-normalised).
- **Recomputes** `observation_digest` from the live provenance object (`_observation_digest(self)`) — a stored-only digest is rejected.
- **Recomputes** `fact_digest` from the live fact and compares.
- `_fact_matches_observation(fact, self)` checks fact↔observation consistency.
- `trusted_share_provenance(fact, *, <7 args>)` (L333) forwards all 7; **`trusted_share_provenance(fact)` with no args → False** (probe confirmed).

Binding covers value/unit/concept/metric/caliber/period/period_type/form/accession/dimensions/scope/class/availability/source payload identity. The observation fields are stored on the provenance object and recomputed into `observation_digest`. This is complete for the composition scope.

---

## 5. Positive end-to-end integration — **PARTIAL**

The positive path `_genuine(monkeypatch)` (T108 test, used by T110) does:
`_setup(monkeypatch, …, lambda record, instance_name, client=None: (_XML, ida))` → `ingest_share_facts("X", cutoff=…)` → real `FilingShareExtractor().extract` → real `parse_share_facts_from_xbrl(_XML)` → compose → produce → mint.
- **Executes:** real extraction/parsing, composition, construction, minting, verification.
- **Mocked:** `fetch_filing_instance_authenticated` — so the **`SecEdgarClient.fetch_raw` byte-hash + independent re-hash does NOT execute**; the test constructs `ida.payload_sha256 = sha256(_XML)` directly. The "actual filing-byte hash validation" (the re-hash inside `fetch_filing_instance_authenticated`) is bypassed.
- It is **not** "preconstructed facts injected into the minting function" (it injects at the fetch boundary and runs real parse/compose/mint), but it does **not** exercise the actual byte-hash validation. **Coverage gap** vs T111 §7 ("actual filing-byte hash validation").

---

## 6. T93–T98 compatibility — **INTACT**
- `analysis/share_count_evidence.py` unchanged (`994cd1e6…`); its `_mint_share_fact_provenance` (T93 `ShareFactProvenance`) untouched.
- The Phase C `_mint_composed_share_provenance` is a distinct private name (no collision with T93's `_mint_share_fact_provenance`); `ComposedShareProvenance` is not accepted by `build_share_count_evidence`. No import cycle; no production caller.

---

## 7. Independent mutation / test evidence
- Focused T110+T108+T106: **69 passed**; Ruff `E4,E7,E9,F` clean on the three files.
- T110's 20 tests cover direct construction, marker None/incorrect, copied provenance, omitted/partial identity, observation-digest recompute, stored-field tamper, changed availability/payload/cik/form/url, cross-filing transplant, mutated scope/fact_digest, T93 no-collision, old-shape rejection, produce-never-mints, fabricated-fact-no-provenance. These are genuine for the covered invariants.
- **Not covered:** the `extractor=` injection bypass (no test asserts that a fake extractor cannot mint; my probe shows it can). Mutations were not independently replayed beyond the probes above.

---

## 8. Required amendments (for a later Role A pass — not implemented)
1. **Close the `extractor` injection bypass.** Either (a) drop the `extractor` parameter (always `FilingShareExtractor()`); or (b) require `isinstance(extractor, FilingShareExtractor)`; or (c) replace it with a `client` parameter so tests mock `SecEdgarClient.fetch_raw` (network) while the real extractor, byte-hash and re-hash run. A fake `.extract()` returning fabricated facts must never mint trusted provenance.
2. **Positive test should mock the transport, not `fetch_filing_instance_authenticated`.** Drive the real `fetch_raw` (with a fake HTTP client) so the actual byte hash + independent re-hash executes, satisfying T111 §7.
3. Add a negative test: `ingest_share_facts(ticker, extractor=<fake returning fabricated facts>)` must yield `provenance=None` / be rejected.

---

## 9. Verdict

**REJECT.**

- **P6: FIXED.** Complete binding: **FIXED.** `produce_share_facts` never mints: **FIXED.** T93–T98: **INTACT.** No production wiring.
- **P1: NOT fully closed** — the `extractor=` injection is a caller-controlled route that mints trusted provenance from fabricated facts (probe-confirmed). This is a material false-trust route, so ACCEPT is not permissible and it is not merely a documentation issue.
- **Positive integration: PARTIAL** — byte-hash validation is mocked.

The repair is close: a narrow amendment (constrain/remove the `extractor` injection + exercise `fetch_raw` in the positive test) would likely close it.

---

## 10. Final status

- Phase B composition: **INDEPENDENTLY ACCEPTED.**
- Phase C original implementation: **REJECTED** (T109).
- T110 amendments: **REJECTED** (P6 + binding fixed; P1 extractor-injection bypass remains).
- Genuine SEC ShareFact producer: **NOT ESTABLISHED** (public `extractor` injection can mint from fabricated facts).
- Genuine positive qualification path: **NOT AVAILABLE.**
- Production qualification wiring: **NOT AUTHORIZED.**
- Production readiness: **BLOCKED.**
- M5: **PROHIBITED.**

No code or tests were modified by Role B; nothing committed. No Phase D work authorized.

**Report SHA256:** `6e6223b1d813f4e133ba2e76519bcd81094e95a4b756d0e4bc1e1ac12cf99fa1`
