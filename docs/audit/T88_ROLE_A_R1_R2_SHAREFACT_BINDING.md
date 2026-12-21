# T88 — Role A: Close T87 R-1 / R-2 ShareFact Binding Gaps

Two bounded fixes to the T86 fact-level binding. No production route wired; no
signer; no M5. Baseline `agent/t18-a03-m5-phase1a-fix2` @ `fd99f4f`. Only
`analysis/share_count_evidence.py` amended (plus a new test file); all other
T76/T78/T80/T82/T84/T86 files unchanged.

Governing rule: **宁可少一只 SOLVED，也不能多一只错误的 SOLVED.**

## R-1 — `dimensions` bound into the canonical payload — PASS

**Change:** `_fact_binding_payload` now includes a `dimensions` key computed by a new
`_canonical_dimensions(value)`:
- `None` → `None` (missing),
- `""` → `""` (explicitly empty),
- `str` → the **exact** string (no strip/case/whitespace normalisation),
- any other type → `_DIMENSIONS_INVALID` sentinel → the payload returns `None`
  (fail closed).

JSON distinguishes `null` / `""` / `"ClassA"`, so missing, empty, and non-empty are
never collapsed. Class identity is **not** inferred from the string.

**Payload before → after:** the dict gained one field:
`"dimensions": <None | "" | "ClassA" | ...>` (invalid → whole payload `None`).

Tests (`TestR1DimensionsBinding`, 7): ClassA≠ClassB; missing≠ClassA; missing≠empty;
empty≠ClassA; `"ClassA"`≠`"Class A"` (no normalisation); non-string → `None`; a
bound digest changes when dimensions change.

## R-2 — full-dimension accepted-observation matching — PASS (fail closed)

**Observation schema actually available** (`ComposedObservation`,
`analysis/sec_concept_mapping_composer.py`): `metric`, `fact` (`.value`),
`decision` (`.accepted`, `.fingerprint()`), `concept`, `namespace`, `unit`,
`period_end`, `accession_number`, `cik`, `form`, `rule_id`, `rule_rationale`,
`priority`.

**Fields the schema does NOT carry:** `dimensions`, `caliber`/`basis`, `scope`,
`period_start`, `availability`, `target_ticker`, `target_share_class`.

**Change:** replaced the shallow (concept/CIK/accession/value) matcher with:
- `_observation_matches_share_fact(obs, fact, ...)` — compares **every** dimension,
  reading each value from the **observation** (never filled from the fact):
  concept, canonical value, unit, period_end, period_start, accession, cik,
  dimensions (canonical), caliber, scope, availability, target ticker, target share
  class; plus the mapping `decision` must be accepted and carry a `fingerprint`.
  Any required share field **absent** from the observation → **no match**.
- `_composition_has_matching_share_obs(...)` — returns `True` only if **exactly one**
  accepted observation matches (duplicate/ambiguous → no match).

Because `ComposedObservation` lacks `period_start`/`dimensions`/`caliber`/`scope`/
`availability`/`target_*`, a real observation is rejected by the required-field gate →
**no match** → the builder stays fail-closed. A non-share observation never matches.
`ShareFactProvenance.verify` passes the full context to the matcher (so a future
share observation must match every dimension).

**Remaining unverifiable (schema limitation):** dimensions, caliber/basis, scope,
period_start, availability, target ticker, target share class. Until a genuine SEC
share-count observation carries these, the positive path is unavailable.

Tests (`TestR2FullDimensionMatching`, 26): correct match; wrong concept/value/unit/
caliber/scope/dimensions/cik/accession/period_start/period_end/availability/
target_ticker/target_share_class; rejected mapping decision; each missing required
observation field; non-share (real-like) observation; duplicate candidates; empty
composition; wrong composition digest changes the fact digest.

**Separation (explicit):** these are *pure matching* probes (duck-typed stand-ins).
They are **not** T66 provenance, **not** a fact-level capability, and **not**
production qualification. No test-only signer or fake trusted capability was created.

## Fail-closed preserved

- `_mint_share_fact_provenance` still refuses without a genuine upstream.
- `ShareFactProvenance.verify` stays `False` for caller facts.
- `build_share_count_evidence` returns `qualified=False` + `UNTRUSTED_PROVENANCE` for
  a semantically valid but untrusted fact.
- No caller metadata substitutes for absent upstream evidence.

Tests (`TestFailClosedPreserved`, 2).

## Mutation (4/4 caught, restored)

- M1 drop `dimensions` from payload → ClassA-vs-ClassB test fails.
- M2 drop the dimensions comparison → wrong-dimensions test fails.
- M3 `count == 1` → `count >= 1` → duplicate test fails.
- M4 drop the decision-accepted check → rejected-decision test fails.

## Regression (vs T86 baseline 5112)

| Group | T86 | T88 |
|---|---|---|
| Top-level | 3256 / 21 | **3291 / 21** (+35) |
| Stress (excl t10) | 165 / 1 | **165 / 1** |
| Stress t10 | 18 | **18** |
| Audit | 1673 / 3 | **1673 / 3** |

**Total: 5147 passed / 25 skipped / 0 failed** (5112 + 35). No regression.

## Ruff

`ruff check --select E4,E7,E9,F` on touched files → **All checks passed.**

## Files changed (SHA256)

| File | sha256 |
|---|---|
| `analysis/share_count_evidence.py` (amended) | `62ed5ac6…` |
| `tests/test_t88_sharefact_binding_r1r2.py` (new) | `ce0dd476…` |

All other T82/T84/T86 files unchanged; T76/T78/T80 hashes all `OK`.

## Integrity

- Branch `agent/t18-a03-m5-phase1a-fix2`; HEAD `fd99f4f` (unchanged; no commit).
- No `/val`, pipeline, router, ingestion, signer, report, dashboard, or M5 wiring;
  `security_identity`/`share_count_evidence` not imported by `models/`,
  `telegram_bot/`, `reporting/`.
- No `.cache` contamination.

## Genuine SEC ShareFact producer

Still **NOT AVAILABLE**: no production ingestion path produces a trusted `ShareFact`,
and the M3 composition has no share-count observation carrying the required share
dimensions. The contract is complete and fail-closed; production wiring was not
performed.

## Final status

- **R-1 dimensions binding: PASS**
- **R-2 full-dimension observation matching: PASS** (matcher complete; real schema
  lacks dimensions/caliber/scope/period_start/availability/target → no match, fail
  closed)
- **T66 provenance integrity: PASS**
- **Fact-level binding: PASS**
- **Positive genuine SEC ShareFact path: NOT AVAILABLE**
- **Caller/fixture/mock fail-closed behavior: PASS**
- **Production SEC integration: NOT AUTHORIZED**
- **Live qualification wiring: NOT AUTHORIZED**
- **Production readiness: BLOCKED**
- **M5: PROHIBITED**
