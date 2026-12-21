# T98 — Role B Independent Review: T95 + T97 Dimensions Trust Closure

**Role:** Independent Reviewer (Role B). Read-only. No production/test changes.
**Governing rule:** 宁可少一只 SOLVED，也不能多一只错误的 SOLVED.

---

## 1. Repository integrity

- Branch `agent/t18-a03-m5-phase1a-fix2`; **HEAD `fd99f4f`** before and after (matches expected).
- **T97 changed-file hashes match**: `analysis/share_count_evidence.py` `994cd1e6…` (was T95 `51babc4f…`), `tests/test_t97_dimensions_trust_gate.py` `095c2fe7…`, `tests/test_t95_dimensions_trust.py` `41830700…` (was T95 `f8879232…`).
- **T95 tagged representation intact**: `data/share_count_engine.py` `ed19a68a…` (unchanged).
- **T66 unchanged**: `analysis/sec_evidence_ingestion.py` `c20f994c…` (`_EvidenceProvenance` and `_composition_digest` untouched).
- **T93 bridge test unchanged**: `tests/test_t93_sharefact_provenance_bridge.py` `07bc2b99…`.
- No commit/push/merge/PR/deploy; no cache contamination; working tree unchanged by this review.

## 2. R-A1 — legacy / structured distinction (T95): CLOSED

`data/share_count_engine.py` (unchanged by T97):
- `canonical_dimensions`: `None`→`None`; mapping/iterable → `"xbrl-dims/v1:" + canonical-sorted-JSON` (EMPTY_STRUCTURED for none); legacy `str` → `"xbrl-dims/legacy:" + raw`; already-tagged idempotent; non-string/malformed → `_DIMENSIONS_INVALID`.
- `parse_dimensions`: MISSING / EMPTY_STRUCTURED / STRUCTURED / LEGACY_OPAQUE / INVALID; only an **exact** `v1:` + canonical body is STRUCTURED; untagged string → LEGACY_OPAQUE.
- **No strip/lower/casefold**; axis/member preserved exactly.
- Probe: `parse_dimensions(canonical_dimensions('[[...]]'))` → **legacy_opaque** — a legacy string resembling canonical JSON is **not** upgraded. MISSING/EMPTY_STRUCTURED/STRUCTURED/LEGACY_OPAQUE/INVALID remain distinct. Downstream consumers use the tagged value; the tag is preserved into `ShareFact.dimensions` and `_fact_binding_payload`.

## 3. R-B1 — missing-dimension rejection (T97): CLOSED

`analysis/share_count_evidence.py::_dimensions_trust_ok` now:
```
return parse_dimensions(_get(fact, "dimensions")).is_trusted
```
`DimensionInfo.is_trusted` = `kind in (STRUCTURED, EMPTY_STRUCTURED)`. So it **rejects** MISSING, LEGACY_OPAQUE, INVALID; accepts STRUCTURED, EMPTY_STRUCTURED.

Call sites gated (all three): `verify` (L268), `_mint_share_fact_provenance` (L434), `_trusted_provenance` (L469) — each `if not _dimensions_trust_ok(fact): … return False` (or refuse). No path bypasses.

Probe: MISSING→False; LEGACY→False; INVALID→False; EMPTY_STRUCTURED (`xbrl-dims/v1:[]`)→**True**; STRUCTURED→True. `None` rejected; legacy empty string → LEGACY_OPAQUE → False; no fallback converts MISSING→EMPTY_STRUCTURED (`parse_dimensions(None)` returns MISSING, distinct from EMPTY_STRUCTURED). Classification preserved through `_fact_binding_payload` (dimensions included) and `verify`.

## 4. Exact-prefix forgery (Part 5)

Probe: a caller-crafted `xbrl-dims/v1:[[...]]` string → `parse_dimensions` = structured / `_dimensions_trust_ok` = True, **but** `build_share_count_evidence(...)` → **`qualified=False`** for every variant (missing/legacy/empty/structured/crafted-v1). The string-level prefix is **not** source authentication; the real boundary is provenance:
- `_trusted_provenance` requires a `ShareFactProvenance` whose `verify` re-derives the fact digest, re-verifies the **genuine T66 upstream** (`verify_production_provenance`), checks the composition digest, and requires exactly one matching accepted observation.
- `_mint` raises `ValueError` without `verify_production_provenance(upstream)`; the `_EvidenceProvenance` marker is minted only by controlled ingestion and is non-serializable.

Adversarial cases (rejection point):
1. Hand-crafted `v1:` string → `build` → `qualified=False` (`_trusted_provenance`: no `ShareFactProvenance`).
2. Forged `ShareFact` + forged observation → needs a real `ShareFactProvenance` (`_trusted_provenance`).
3. Matching dims in obs + provenance → still needs genuine T66 upstream (`_mint`/`verify`).
4. Dimensions changed after mint → `_fact_digest` re-derived → mismatch → `verify` False.
5. Fact fields changed retaining old provenance → re-derived digest mismatch → False.
6. Caller-built composition digest → `verify_production_provenance` fails.
7. Reused value with another issuer/class/period/target → `_fact_digest`/observation match binds those → False.
8. MISSING dims + otherwise valid fields → `_dimensions_trust_ok` False → refused.

**A string classified STRUCTURED is never treated as proof of genuine SEC provenance** — genuine authority derives only from the T66 ingestion boundary.

## 5. T88–T90 invariants

- `_fact_binding_payload` still binds `dimensions` (and value/unit/basis/scope/concept/cik/accession/period/availability/target/composition_digest); `None`/empty-structured/legacy remain distinct.
- Observation matching requires independently supplied required fields; exactly one matching observation required; decision-fingerprint bound via the T93 composition digest; CIK/accession/payload identity intact. Unchanged by T97 (only `_dimensions_trust_ok` changed).

## 6. Tests and mutations

- Focused (T97 + T95 + T93 + T88): **108 passed**.
- Full suite: `[a-m]` 772/19 skip; `[n-z]` 2592/2 skip; stress 183/1 skip; audit 1673/3 skip → **5220 passed / 25 skipped / 0 failed**.
- Ruff `E4,E7,E9,F` on T97 files: **clean**.

**T97 mutations (independently executed, restored):**
| Mutation | Result |
|---|---|
| M1 accept MISSING | **1 failed (caught)** |
| M2 accept every non-legacy | **9 failed (caught)** |
| M3 accept INVALID | **8 failed (caught)** |
| M4 reject EMPTY_STRUCTURED | **1 failed (caught)** |
| M5 bypass `is_trusted` (`return True`) | **11 failed (caught)** |

Restored: `share_count_evidence.py` `994cd1e6…` (matches T97), `share_count_engine.py` `ed19a68a…` (T95). **5/5 caught.**

**T95 mutation evidence:** the T95 legacy-tagging / canonical-representation protections are still covered by `test_t95_dimensions_trust.py` (`41830700…`, updated) and the R-A1 probe (legacy-resembles-v1 → legacy_opaque). Not independently re-run as full mutation replay, but exercised via the probe.

## 7. Scope control

T95/T97 did not: wire `compose_share_observations`; fetch filing-instance XBRL in `ingest_sec_evidence`; add a share `CanonicalMetric`/`MappingDecision`; mint a production `ShareFactProvenance`; change `/val`/router/report/dashboard/Telegram/SOLVED qualification; authorize production SEC integration or M5. `build_share_count_evidence` remains fail-closed.

## 8. Verdict

**ACCEPT.**

- **R-A1 (legacy-dimension ambiguity): CLOSED** — legacy strings tagged `legacy:`, parse to LEGACY_OPAQUE; canonical-JSON-resembling legacy not upgraded.
- **R-B1 (missing-dimension rejection): CLOSED** — `_dimensions_trust_ok` = `is_trusted` (STRUCTURED/EMPTY_STRUCTURED only); MISSING/LEGACY_OPAQUE/INVALID rejected; no MISSING→EMPTY_STRUCTURED fallback; 3 call sites gated.
- **Exact-prefix forgery resistance: BOUNDED but non-exploitable** — string-level `v1:` passes the dimensions gate, but the provenance gate (`_trusted_provenance`/`_mint`/`verify`) independently requires a genuine T66 capability; `build` → `qualified=False` for all variants.
- **T66 provenance integrity: INTACT.**
- **T88–T90 binding integrity: INTACT.**
- **Genuine SEC ShareFact producer: NOT AVAILABLE.**
- **Genuine positive production path: NOT AVAILABLE.**
- **Production readiness: BLOCKED.**

No false-positive / false-qualified / false-SOLVED path identified. Production SEC integration NOT AUTHORIZED; Live qualification wiring NOT AUTHORIZED; M5 PROHIBITED.

No production code or tests were modified by Role B; nothing committed.

**Report SHA256:** `430eb6d10542593402339094a8f00649f7cb7ebc003c88704f049dc527c3a7c5`
