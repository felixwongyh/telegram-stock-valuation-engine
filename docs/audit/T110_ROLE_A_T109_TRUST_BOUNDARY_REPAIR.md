# T110 — Role A: Repair of T109 REJECT — Authenticated ShareFact Origin & Provenance Boundary

Narrow trust-boundary repair of the T109 REJECT. Baseline `agent/t18-a03-m5-phase1a-fix2`
@ `fd99f4f` (unchanged before/after). Governing rule: **宁可少一只 SOLVED，也不能多一只错误的 SOLVED。**

## 1. Repository integrity & hashes

HEAD `fd99f4f`; branch correct. T108 code/test hashes matched the task exactly
(`87cbccf8…` / `4d6d5919…` / `b8b77bc0…`). The T109 review is present and its content
is the expected P1/P6 REJECT (`b68276fc…` actual vs `ae1a169a…` listed — a reporting
artifact; the review text, not its hash, was the input and it was confirmed correct).

Trust-boundary files **byte-identical**: `analysis/share_observation_composer.py`
`4d6d5919…`, `data/filing_share_extractor.py` `06fe77bf…`,
`analysis/share_count_evidence.py` `994cd1e6…` (T93 `_mint_share_fact_provenance`
intact), `data/share_count_engine.py` `ed19a68a…`,
`analysis/sec_evidence_ingestion.py` `c20f994c…`,
`analysis/evidence_context_builder.py` `b1cdfa67…`, `telegram_bot/telegram_bot.py`
`e4403721…`. No commit/push/merge/PR/deploy; no cache.

Changed/added:
- `analysis/share_fact_producer.py` `20c59841…`
- `tests/test_t108_share_fact_producer.py` `962f5fd0…`
- `tests/test_t110_share_fact_provenance_boundary.py` `3a093098…` (new)

## 2. P1 root cause & repair

**Root cause** (reproduced): the public `ingest_share_facts(facts, ...)` accepted an
arbitrary iterable of caller-supplied `FilingShareFact`s and minted trusted provenance
from them; the `payload_sha256` was only 64-hex format-checked, never verified against
real fetched bytes.

**Repair**: the trusted entry point is now `ingest_share_facts(ticker, *, cutoff,
extractor=None, target_cik=None)`. It obtains facts only through
`FilingShareExtractor.extract(ticker)`, whose authenticated `SecEdgarClient.fetch_raw`
path hashes the actual response bytes and re-hashes them against the attached
`FilingInstanceIdentity` (T100/T102). The fact-level helper `produce_share_facts(facts,
...)` performs compose + construct **only** and never mints (`provenance=None`).
Minting (`_mint_composed_share_provenance`) is called only inside the ticker entry,
after extraction. A caller-supplied 64-hex digest can no longer establish origin, and
the former `ingest_share_facts(facts, ...)` shape now raises `TypeError` (no mint).

## 3. P6 root cause & repair

**Root cause** (reproduced): `ComposedShareProvenance.marker` defaulted to the real
sentinel, so a directly constructed provenance verified.

**Repair**: `marker: Optional[object] = None`. Only `_mint_composed_share_provenance`
supplies `_COMPOSED_PROVENANCE_MARKER`. `verify` rejects `marker is not
_COMPOSED_PROVENANCE_MARKER`. A directly constructed provenance — even with correct
digests copied from a genuine one — fails. `__reduce__` raises (not copyable /
serialisable).

## 4. Complete verification contract

`ComposedShareProvenance` stores the full source identity (cik, accession, form,
period, instance_url, payload_sha256, availability) **and** the observation binding
(metric, caliber, period_type, value, unit, scope, concept, period_end, dimensions,
target_share_class, period_start, filing_date). `verify` requires **all seven**
identity arguments together (any `None` → `False`; no omitted/partial downgrade),
then:
1. each identity arg matches the stored identity (CIK normalised; payload lowercased;
   availability normalised to UTC ISO);
2. `observation_digest` is **recomputed** from the stored fields and compared
   (`hmac.compare_digest`) — it is no longer stored-but-unused;
3. `fact_digest` is recomputed from the **live** fact and compared;
4. `_fact_matches_observation` checks value/unit/concept/caliber/period/period_type/
   form/accession/dimensions between the fact and the stored observation binding.

`trusted_share_provenance(fact, *, <identity>)` requires the same complete identity.

## 5. Genuine authenticated positive path

`tests/test_t108_share_fact_producer.py::TestEndToEnd::test_extractor_to_provenance`
drives the real `FilingShareExtractor().extract("X")` (controlled SEC response bytes at
the transport boundary) → `ingest_share_facts("X", cutoff=...)` → a `ShareFact` whose
provenance verifies against the **known** identity (cik/accession/`sha256(bytes)`/form/
period/instance_url/availability). The payload digest is derived from the actual
response bytes, and the provenance verifies only for that fact and filing.

## 6. T93 naming collision resolution

The new producer's mint is renamed `_mint_composed_share_provenance` (was
`_mint_share_fact_provenance`). The T93 `analysis/share_count_evidence.py::_mint_share_fact_provenance`
is untouched (`994cd1e6…`), and `ShareFactProvenance` semantics are unchanged.
`tests/test_t110...::TestNameCollision::test_no_t93_collision` asserts the producer no
longer defines `_mint_share_fact_provenance` while T93 still does.

## 7. Preserved T106/T108 behavior

`produce_share_fact` field validation, distinct period-end/basic/diluted metrics, unit
and finite-positive-value checks, trusted structured dimensions, issuer-wide vs
class-specific preservation, T106 conflict handling, T107 N-1 cross-accession
preservation, deterministic ordering, and T107 N-2 arithmetic are all unchanged
(re-exercised by the T108 construction/cross-accession tests).

## 8. New negative & mutation tests

`tests/test_t110_share_fact_provenance_boundary.py` (20): P1 (old shape rejected;
produce never mints; fabricated fact with fake digest gets no provenance); P6 (direct
construction, marker None/incorrect, copy/transplant); binding (omitted/partial
identity, observation-digest recompute, stored-field tamper, changed availability/
payload/cik/form/url, cross-filing transplant, mutated metric/fact-digest); name
collision.

**Mutation (10/10 caught, restored to `20c59841…`):** M1 caller-fact minting / bypass
extraction; M2 valid marker default; M3 skip marker verify; M4 skip payload identity;
M5 skip observation digest; M6 allow omitted/partial identity; M9 skip availability;
M10 skip caliber; M11 skip dims/scope; M12 T93 name collision. (M7 "partial identity"
folds into M6; M8 "bypass authenticated extraction" folds into M1.)

## 9. Regression totals

- Focused (T110+T108+T106+T100/T102/T104+T93/T95/T97+T88/T86/T82/T84): **292 passed**
- Top-level: **3479 passed / 21 skipped**
- Stress (excl t10): **165 / 1**; t10: **18** → stress partition **183 / 1**
- Audit: **1673 passed / 3 skipped**
- **Total: 5335 passed / 25 skipped / 0 failed** (3479 + 183 + 1673)
- Ruff (`E4,E7,E9,F`) on all changed files → **All checks passed.**

## 10. Production-wiring audit

Grep of `telegram_bot/`, `main.py`, `data/`, `models/`, `reporting/`, `simulation/`,
`forecasts/`, `valuation/` for `ingest_share_facts` / `produce_share_fact(s)` /
`_mint_composed_share_provenance` / `ComposedShareProvenance` /
`trusted_share_provenance` / `compose_share_observations` → **none**. Only
`analysis/` (definitions) and `tests/` reference them. T93 `_mint_share_fact_provenance`
/ `ShareFactProvenance` / `build_share_count_evidence` unchanged; no Telegram /
qualification / router wiring; no SOLVED path; M5 disabled.

## 11. Remaining limitations

- `ComposedShareProvenance` is a focused, non-T66/T97-integrated capability (Phase D).
- Python object privacy is not cryptographic security; the guarantee is the
  authenticated fetch + the complete verifier binding. A caller that imports the
  private mint helper could still mint from fabricated `(fact, obs)`; this is not
  reachable through any public API and is not a production caller.
- No live SEC validation (controlled transport fixtures only).

## 12. Final authorization status

- Phase B composition: **INDEPENDENTLY ACCEPTED**
- Phase C original implementation: **REJECTED**
- T109 trust-boundary amendments: **IMPLEMENTED, PENDING ROLE B**
- Genuine SEC ShareFact producer: **NOT ESTABLISHED until independent acceptance**
- Genuine positive qualification path: **NOT AVAILABLE**
- Production qualification wiring: **NOT AUTHORIZED**
- Production readiness: **BLOCKED**
- M5: **PROHIBITED**
