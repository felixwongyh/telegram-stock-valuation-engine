# T93 — Genuine SEC ShareFact Provenance Bridge (implementation)

Production-data-lineage implementation of the **bridge components**. The genuine
end-to-end positive path is **NOT claimed** — see §7/§9. No `/val` wiring, no SOLVED
change, no M5. Baseline `agent/t18-a03-m5-phase1a-fix2` @ `fd99f4f` (unchanged).

Governing rule: **宁可少一只 SOLVED，也不能多一只错误的 SOLVED.**

## 1. Files changed (SHA256)

| File | sha256 | Change |
|---|---|---|
| `data/share_count_engine.py` | `ac8aa847…` | `canonical_dimensions` (structured, deterministic) + used in `_enrich_from_filing_xbrl` (replaces lossy `str(dict)`) |
| `data/filing_facts.py` | `b847cdd2…` | `SecProvenance.dimensions` field + `as_dict()` (additive) |
| `analysis/sec_concept_mapping_composer.py` | `cfb4784e…` | `ComposedObservation` share fields + `as_dict()` (additive) |
| `analysis/sec_evidence_ingestion.py` | `c20f994c…` | `_composition_digest` covers the share-observation fields (additive) |
| `data/sec_edgar_client.py` | `ca970f00…` | `fetch_raw` — verbatim payload fetch (XBRL XML) + `sha256`, no JSON requirement |
| `tests/test_t93_sharefact_provenance_bridge.py` | `cc802c16…` | new (23 tests) |

`analysis/share_count_evidence.py` = `62ed5ac6…` **unchanged** (T88–T90 preserved).
No `telegram_bot/`, `reporting/`, `models/router`, `main.py` changes. No cache.

## 2. Actual source payload identity

- **companyfacts** (T66): `SecOutcome.sha256` = sha256 of the fetched `companyfacts`
  JSON bytes; bound by `_EvidenceProvenance.payload_sha256`.
- **filing-instance XBRL**: fetched verbatim via the new `SecEdgarClient.fetch_raw`
  (bytes preserved, `sha256` computed) — the real filing-instance payload identity.
  **Not yet wired into `ingest_sec_evidence`** (see §7).

## 3. Companyfacts vs filing-instance binding (no `_EvidenceProvenance` change)

`_composition_digest` hashes, per accepted observation, `provenance.as_dict()` (which
now includes `dimensions`) and `decision.fingerprint()`. `_EvidenceProvenance` verifies
`composition_digest` + `(cik, accession, payload_sha256)`. Therefore a share
observation whose `provenance.source_sha256` is the **filing-instance** payload hash
would be authenticated by the **composition digest** — the filing-instance payload is
bound via the composition, **not** via the companyfacts `payload_sha256` (which we do
**not** claim authenticates it). **No `_EvidenceProvenance` change is required**; this
is the architectural finding that makes the bridge feasible.

## 4. Canonical dimensions design

`canonical_dimensions(dims)` (`data/share_count_engine.py`):
- mapping / iterable of `(axis, member)` pairs → `json.dumps` of the pairs **sorted by
  (axis, member)**, tight separators (deterministic, order-independent);
- `None` → `None` (missing) — distinct from `""` (legacy empty) and `"[]"` (explicit
  empty set);
- a legacy plain string → returned unchanged (opaque; bound exactly);
- non-string axis/member or any malformed structure → `_DIMENSIONS_INVALID` (fail
  closed, no silent migration);
- **no strip / lower / casefold** of axis/member identities.

`share_count_engine._enrich_from_filing_xbrl` now sets
`dimensions=canonical_dimensions(ff.dimensions)` (was `str(ff.dimensions)` — a lossy,
order-dependent Python dict repr). The same string is what `_fact_binding_payload`
binds exactly, so extraction representation == digest representation.

## 5. Composition schema changes (additive)

- `SecProvenance.dimensions: Tuple[Tuple[str,str], ...] = ()` → `as_dict()` adds
  `"dimensions": [[axis, member], ...]` (so the composition digest covers dimensions).
- `ComposedObservation` gains `period_start`, `availability`, `dimensions`, `caliber`,
  `scope`, `target_ticker`, `target_share_class` (defaults; financial metrics unchanged).
- `_composition_digest` adds `availability`, `caliber`, `scope`, `target_ticker`,
  `target_share_class` per observation (dimensions/period_start already covered via
  `provenance.as_dict()`).

All additive: financial compositions gain keys but the mint+verify stay consistent
(no digest is pinned in any test); the full suite is green.

## 6. Trusted raw fetch

`SecEdgarClient.fetch_raw(url, *, source_id=None)` → `_fetch(url, raw=True)`: on HTTP
200 returns the **verbatim bytes** + `sha256` **without** JSON validation (the normal
`fetch_companyfacts`/`fetch_submissions` path still requires JSON — unchanged). Empty
body → `EMPTY_BODY` (not OK). This lets the ingestion bind the real XBRL payload hash.

## 7. Provenance sequence (target) and what remains

Target (proposed) sequence inside the single `ingest_sec_evidence` minting site:
1. `fetch_companyfacts` → `extract_facts` → `compose_metric_observations` (exists).
2. **Fetch filing-instance XBRL** via `fetch_raw` (exists) → parse share facts
   (`filing_share_extractor.parse_share_facts_from_xbrl`, exists) → build share
   observations with `source_sha256` = filing-instance hash.
3. **`compose_share_observations`** → append to `composition.accepted`.
4. Mint `_EvidenceProvenance` over the extended composition (unchanged code).
5. Build `ShareFact` + mint `ShareFactProvenance` (`_mint_share_fact_provenance`) and
   attach — **inside** the boundary.

**Steps 2 (wiring) and 3–5 are NOT implemented in this task.** They require: a share
`CanonicalMetric` + a share `MappingDecision` (M3 rule), a `compose_share_observations`
function, and the ingestion fetch/append/mint. This is a larger, multi-file ingestion
change whose **genuine positive path can only be verified against real SEC ingestion**,
which is unavailable offline. Per §13, a positive path is not claimed.

## 8. Tests and mutation

`tests/test_t93_sharefact_provenance_bridge.py` (23): canonical dimensions
(determinism, order-independence, missing/empty/`"[]"`, no case/whitespace
normalization, malformed → sentinel, round-trip); `SecProvenance.dimensions`;
`ComposedObservation` share fields; `_composition_digest` covers
caliber/scope/availability/target/dimensions; `fetch_raw` (verbatim XML + sha, JSON
path still rejects non-JSON, empty body); fail-closed (`UNTRUSTED_PROVENANCE`).

Mutation (10/10 caught, restored + hash-verified): canonical_dimensions `.lower()` /
no-sort; digest drop `caliber`; `fetch_raw` forced JSON; `SecProvenance.as_dict` drop
dimensions; (T88) drop dimensions from fact payload; (T88) drop unit comparison;
(T88) `count==1`→`count>=1`; (T90) drop `decision_fingerprint`; (T88) always-trust gate.

## 9. Regression

| Group | T90 | T93 |
|---|---|---|
| Top-level | 3299 / 21 | **3322 / 21** (+23) |
| Stress (excl t10) | 165 / 1 | **165 / 1** |
| Stress t10 | 18 | **18** |
| Audit | 1673 / 3 | **1673 / 3** |

**Total: 5178 passed / 25 skipped / 0 failed.** Ruff (`E4,E7,E9,F`) on touched files →
**All checks passed.** Qualification behavior unchanged (no `/val`/router/report/
dashboard edits; `_composition_digest` change is additive and internal to mint/verify).

## 10. Fields still unavailable / blockers

- `compose_share_observations` + ingestion fetch/append/mint (steps 2-wiring, 3–5).
- A share `CanonicalMetric` + share `MappingDecision` (M3 rule).
- `ShareFact` still has no `cik` field (the builder takes `cik=` as a parameter).
- Share-class `target_share_class` must be derived from the class dimension member (not
  from ticker/CIK/exchange) once the share observation exists.

## 11. Final status

- T88–T90 ShareFact binding: **CLOSED**
- T91 independent review: **ACCEPTED**
- T66 provenance boundary: **INTACT** (no `_EvidenceProvenance` change; digest additive)
- Genuine SEC ShareFact producer: **NOT AVAILABLE** (bridge components implemented;
  end-to-end ingestion wiring not implemented)
- Positive genuine SEC ShareFact path: **NOT AVAILABLE** (not verified with real SEC
  ingestion)
- Production SEC integration: **NOT AUTHORIZED**
- Live qualification wiring: **NOT AUTHORIZED**
- Production readiness: **BLOCKED**
- M5: **PROHIBITED**
