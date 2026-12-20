# T94 — Role B Independent Review: T93 SEC ShareFact Provenance Bridge

**Role:** Independent Reviewer (Role B). Read-only. No production/test changes.
**Governing rule:** 宁可少一只 SOLVED，也不能多一只错误的 SOLVED.

---

## 1. Repository integrity

- Branch `agent/t18-a03-m5-phase1a-fix2`; **HEAD `fd99f4f`** before and after review (matches expected).
- **T88–T90 `analysis/share_count_evidence.py` unchanged**: `62ed5ac6…`.
- **T91 audit files intact** (not touched by T93).
- **T93 changed files (tracked, `M`)**: `data/share_count_engine.py` (`ac8aa847…`), `data/sec_edgar_client.py` (`ca970f00…`), `data/filing_facts.py` (`b847cdd2…`), `analysis/sec_concept_mapping_composer.py` (`cfb4784e…`), `analysis/sec_evidence_ingestion.py` (`c20f994c…`); new test `tests/test_t93_sharefact_provenance_bridge.py` (`cc802c16…`).
- T76/T78/T80/T82/T84/T86/T88 hashes unchanged. No commit/push/merge/PR/deploy; no cache contamination.

## 2. Canonical dimensions (`data/share_count_engine.py`)

`canonical_dimensions`:
- `None` → `None` (missing); distinct from `""` and `"[]"`.
- legacy plain string → **returned unchanged** (opaque; bound exactly).
- dict (`.items()`) or iterable of `(axis, member)` pairs → `[[axis, member], ...]` **sorted** → `json.dumps(..., separators=(",",":"), ensure_ascii=False)` — deterministic, order-independent, axis/member association preserved.
- non-string axis/member or any malformed structure → `_DIMENSIONS_INVALID` (fail closed).
- **No strip/lower/casefold** (pairs preserved exactly).
- Used in `_enrich_from_filing_xbrl`: `canonical_dimensions(ff.dimensions) if ff.dimensions else ""`, where `ff.dimensions` is a `Tuple[Tuple[str,str],...]` (structured), so the ShareFact `dimensions` is the canonical JSON.

**Legacy passthrough verdict — ACCEPT WITH AMENDMENT (R-A1):** the legacy-string branch returns the string unchanged, so a legacy string whose value is *literally* the canonical JSON (e.g. `"[[\"Axis\",\"Member\"]]"`) is **indistinguishable by value** from `canonical_dimensions({"Axis":"Member"})`. Per the task this must be recorded: a legacy string cannot be distinguished from canonical structured dimensions purely by value. This is **not** exploitable into a false-qualified result — reaching `qualified=True` requires a genuine `ShareFactProvenance` minted from T66, which no caller/legacy string can produce — but the origin ambiguity should be closed (e.g. tag legacy strings distinctly, or reject strings that parse as canonical JSON) before any production wiring.

## 3. Filing-instance raw payload identity (`data/sec_edgar_client.py`)

`fetch_raw(url)` → `_fetch(url, source_id=..., raw=True)`. In `_fetch`, `raw=True` returns `_finish(..., body, ...)` with `body = resp.content` (the **exact bytes**, no JSON parse). `_finish` computes `sha = hashlib.sha256(body).hexdigest()` from those **original bytes** — no reserialization, no text normalization. Invalid URL / empty body / non-200 fail closed (`_invalid` / `EMPTY_BODY` / `_classify_success` error). The caller supplies the URL and `source_id` but **cannot inject a trusted hash** (it is computed from the bytes).

**Verdict:** `fetch_raw` is a genuine **raw-fetch primitive** (verbatim bytes + sha256). It is **not** production ingestion: it performs no CIK/accession identity check (that is the caller/ingestion boundary's job), and no code path currently uses it to compose share observations. Do not treat `fetch_raw`'s existence as completed ingestion.

## 4. Schema and composition digest

- `SecProvenance.dimensions: Tuple[Tuple[str,str],...] = ()` and `as_dict()` emits `[list(pair) ...]`. ✓
- `ComposedObservation` gains `period_start/availability/dimensions/caliber/scope/target_ticker/target_share_class` (defaults empty) and `as_dict()` emits them. ✓
- `_composition_digest` adds `availability/caliber/scope/target_ticker/target_share_class` (per-observation `getattr(..., None)`); `dimensions`/`period_start` are already covered via `provenance.as_dict()`; `decision_fingerprint` still bound. `None`/empty handled consistently; serialization deterministic (`sort_keys`, `separators`). Changing any new field changes the digest (verified by `TestCompositionDigestCoversShareFields`).
- **Caller-controlled optional:** the new fields are defaults (`()`, `None`); **no trusted code currently populates them** (no share extraction / `compose_share_observations`). They are available-but-unpopulated, as expected for an additive bridge.

## 5. T66 provenance integrity

- `_EvidenceProvenance` **unchanged** (the `sec_evidence_ingestion.py` diff touches only `_composition_digest`'s payload). No new signer or parallel authority.
- T66 verification (`verify_production_provenance`, marker/status/independent/composition_digest/cik/accession/payload_sha256) intact; the enriched composition digest is still verified through the same genuine path.
- No caller can authenticate a fabricated filing payload by supplying its hash (the hash is computed by `_finish`, and the composition digest is verified by the T66 capability). No fixture/mock creates a genuine positive capability.

## 6. Missing implementation boundary (confirmed absent)

`compose_share_observations`, share `CanonicalMetric` / `SHARES_OUTSTANDING`, trusted extraction into composition, share `MappingDecision`, genuine `ShareFact` provenance minting inside ingestion, and genuine end-to-end positive SEC verification are **absent**. `fetch_raw` exists only in `sec_edgar_client.py`; `filing_xbrl` only in `share_count_engine.py`. These are **remaining implementation work**, not completed functionality.

## 7. Mutation and regression

Representative mutations independently applied to the intended production functions, then restored:

| Mutation | Result |
|---|---|
| M-a strip/lower pairs in `canonical_dimensions` | **4 failed (caught)** |
| M-b drop `pairs.sort()` | **1 failed (caught)** |
| M-c drop non-str fail-closed | **1 failed (caught)** |
| M-d drop `caliber` from `_composition_digest` | **1 failed (caught)** |
| M-e drop `dimensions` from `SecProvenance.as_dict` | **2 failed (caught)** |
| M-f `fetch_raw` → JSON path | **1 failed (caught)** |

All restored: `ac8aa847…`, `ca970f00…`, `b847cdd2…`, `cfb4784e…`, `c20f994c…` (unchanged from pre-mutation). T93 reports 10/10 mutations; I independently reproduced 6 representative mutations, all caught.

Regression (independently rerun):
- T93 focused: **23 passed**; collected **23**.
- `[a-m]` 772/19 skip; `[n-z]` 2550/2 skip; stress 183/1 skip; audit 1673/3 skip → **full suite 5178 passed / 25 skipped / 0 failed** (matches baseline).
- Ruff `E4,E7,E9,F` on all T93 files: **clean**.

## 8. Remaining risks

- **R-A1 (bounded):** legacy-string passthrough cannot be distinguished from canonical structured dimensions by value; close before production wiring (no false-qualified reachable today).
- **No genuine SEC ShareFact producer:** the new fields are unpopulated; the positive qualification path is unreachable and fail-closed (`TestFailClosedPreserved` confirms a valid ShareFact still `qualified=False`).

## 9. Verdict

**ACCEPT WITH REQUIRED AMENDMENTS.**

- **Implementation correctness:** the additive bridge components (`canonical_dimensions`, `fetch_raw`, `SecProvenance.dimensions`, `ComposedObservation` share fields, `_composition_digest` coverage) are correct; deterministic and fail-closed.
- **Legacy passthrough:** acceptable as opaque-but-bound, but the canonical-JSON-resembling legacy string is value-indistinguishable → **required amendment R-A1**.
- **Composition-digest binding:** real (new share fields + decision fingerprint hashed).
- **T66 provenance verification:** intact (`_EvidenceProvenance` untouched).
- **Genuine SEC ShareFact positive-path availability:** **NOT AVAILABLE** (no extraction/minting; `compose_share_observations` absent).
- **Caller/fixture/mock fail-closed:** **ENFORCED.**
- **Production SEC integration:** **NOT AUTHORIZED.**
- **Live qualification wiring:** **NOT AUTHORIZED.**
- **Production readiness:** **BLOCKED.**
- **M5:** **PROHIBITED.**

No false-positive / false-qualified / false-SOLVED path exists in the reviewed scope. Production readiness is not granted on the basis of passing tests.

No production code or tests were modified by Role B; nothing committed.

**Report SHA256:** `92fbe474169fb31e13608408aaa1521509c85a12b8eaea7116eb1673cab7ea4c`
