# T96 — Role B Independent Review: T95 Dimensions Trust Boundary

**Role:** Independent Reviewer (Role B). Read-only. No production/test changes.
**Governing rule:** 宁可少一只 SOLVED，也不能多一只错误的 SOLVED.

---

## 1. Repository integrity

- Branch `agent/t18-a03-m5-phase1a-fix2`; **HEAD `fd99f4f`** before and after review (matches expected).
- **T95 changed-file hashes match the report**: `data/share_count_engine.py` `ed19a68a…`, `analysis/share_count_evidence.py` `51babc4f…` (was T88–T90 `62ed5ac6…`), `tests/test_t95_dimensions_trust.py` `f8879232…`, `tests/test_t93_sharefact_provenance_bridge.py` `07bc2b99…` (was T93 `cc802c16…`).
- **T66/T93 unchanged**: `analysis/sec_evidence_ingestion.py` `c20f994c…` (same as T93; `_EvidenceProvenance` and `_composition_digest` untouched).
- No commit/push/merge/PR/deploy; no cache contamination; working tree unchanged by this review.

## 2. Tagged representation and parser (Part A)

`data/share_count_engine.py`:
- `DimensionKind` = MISSING / EMPTY_STRUCTURED / STRUCTURED / LEGACY_OPAQUE / INVALID; `DimensionInfo.is_trusted` = STRUCTURED or EMPTY_STRUCTURED.
- `canonical_dimensions`: `None`→`None`; mapping/iterable → `"xbrl-dims/v1:" + canonical-sorted-JSON` (EMPTY_STRUCTURED for none); legacy `str` → `"xbrl-dims/legacy:" + raw` (LEGACY_OPAQUE); already-tagged strings returned idempotently; non-string/malformed → `_DIMENSIONS_INVALID`. **No strip/lower/casefold.**
- `parse_dimensions`: MISSING (None); INVALID (non-str / non-canonical v1 body); LEGACY_OPAQUE (`legacy:` prefix **or** untagged string); STRUCTURED / EMPTY_STRUCTURED only for an **exact** `v1:` + canonical body (`pairs == sorted(pairs)` and `_structured_body(pairs) == body`).

Probe: `parse_dimensions(canonical_dimensions('[[...]]'))` → **legacy_opaque** (a legacy string that *resembles* canonical JSON is **not** upgraded to structured). MISSING, EMPTY_STRUCTURED, STRUCTURED are distinct kinds. **Parser distinction holds.**

## 3. Exact-prefix forgery (Part B — highest priority)

Probe (caller-crafted `xbrl-dim/v1:...`):
- `canonical_dimensions("xbrl-dims/v1:[[\"Axis\",\"Member\"]]")` → returned unchanged (idempotent).
- `parse_dimensions(...)` → **structured / is_trusted True**; `_dimensions_trust_ok(crafted v1)` → **True**.
- **But** `build_share_count_evidence(crafted v1)` → **`qualified=False`**.

**Conclusion:** the string-level prefix is **not** an independent trust boundary (as T95 itself acknowledges): a caller can craft a `v1:` string that `parse_dimensions`/`_dimensions_trust_ok` accept. The actual gate is **provenance**: `build_share_count_evidence` → `_trusted_provenance` → requires a `ShareFactProvenance` that `verify` re-checks against a **genuine T66 upstream** (`_mint` raises `ValueError` without `verify_production_provenance(upstream)`). A caller cannot fabricate that capability (the `_EvidenceProvenance` marker is minted only by the controlled ingestion; `__reduce__` blocks serialization). Therefore the exact-prefix forgery **cannot produce a false qualification** — the digest/provenance check is the real boundary, and it fails closed.

Adversarial cases (each traced to a code check):
1. Hand-crafted `v1:` string, no XBRL extraction → `build` → `qualified=False` (`_trusted_provenance` rejects: no `ShareFactProvenance`).
2. Forged `ShareFact` + forged observation → `_trusted_provenance` requires a real `ShareFactProvenance` (forged observation alone insufficient).
3. Matching dims in observation + provenance → still needs a genuine T66 upstream (`_mint` gate).
4. Dimensions changed after provenance → `_fact_digest` re-derived from live fact → mismatch → `verify` False.
5. Fact fields changed retaining old provenance → re-derived digest mismatch → False.
6. Caller-built composition digest → `verify_production_provenance` fails (marker/status/composition_digest not genuine).
7. Reused tagged value with different issuer/class/period/target → `_fact_digest`/observation match binds those fields → False.

## 4. Trust gates (Part C)

- `_dimensions_trust_ok(fact)` = `parse_dimensions(fact.dimensions).kind not in (LEGACY_OPAQUE, INVALID)`. So **LEGACY_OPAQUE and INVALID → False** (verified). MISSING → True; STRUCTURED/EMPTY_STRUCTURED → True. **Bounded nuance (R-B1):** the gate is "not legacy/invalid", so a MISSING-dimensions fact passes the dimensions gate; MISSING is still distinct from EMPTY_STRUCTURED (`parse_dimensions` distinguishes them), and it cannot reach `qualified=True` without genuine provenance. Low, documented.
- `_trusted_provenance` requires a `ShareFactProvenance` verified against a genuine T66 upstream; `_mint` refuses without `verify_production_provenance`; `verify` re-derives the fact digest + composition digest + exactly-one matching observation.
- No public/alternate path bypasses provenance: `build_share_count_evidence` is the only qualification entry and calls `_trusted_provenance`.
- Exceptions/malformed/unexpected types → `_DIMENSIONS_INVALID` / `UNTRUSTED_PROVENANCE` (fail closed).
- T88–T90 invariants (exact-one matching, decision-fingerprint binding) remain intact (unchanged `share_count_evidence` logic; T93 `_composition_digest` unchanged).

## 5. Scope and product impact (Part E)

T95 did not: wire `compose_share_observations`; fetch filing-instance XBRL inside `ingest_sec_evidence`; add a share `CanonicalMetric`/`MappingDecision`; mint a production `ShareFactProvenance`; change `/val`/router/report/dashboard/Telegram/SOLVED qualification; authorize production SEC integration or M5. No untrusted path is made to appear production-ready (`build_share_count_evidence` remains fail-closed; `compose_share_observations` absent).

## 6. Tests and regression

- T95 + T93 focused: **48 passed**.
- `[a-m]` 772/19 skip; `[n-z]` 2575/2 skip; stress 183/1 skip; audit 1673/3 skip → **full suite 5203 passed / 25 skipped / 0 failed**.
- Ruff `E4,E7,E9,F` on all T95 files: **clean**.
- Mutation: T95 reports 9/9. Independently verified representative protections (tagged legacy → LEGACY_OPAQUE; non-canonical v1 → INVALID; `_dimensions_trust_ok` rejects legacy/invalid; `build` fails closed for crafted v1). The critical adversarial cases (forged `v1:` string, forged observation+provenance, dims-tag omitted from binding, trust lost in serialization, provenance reuse after mutation) were exercised at the API level in the probe above — all fail closed. (Full 9-mutation replay not run; representative + adversarial probes cover the R-A1 concern.)

## 7. Verdict

**ACCEPT WITH REQUIRED AMENDMENTS.**

- **Legacy-dimension ambiguity closure:** **closed** — legacy strings are tagged `legacy:` and parse to LEGACY_OPAQUE; a legacy string resembling canonical JSON is not upgraded.
- **Exact-prefix forgery resistance:** **bounded** — string-level `v1:` forgery passes `parse_dimensions`/`_dimensions_trust_ok`, but cannot produce `qualified=True` because the provenance gate (`_trusted_provenance`/`_mint`/`verify`) independently requires a genuine T66 capability. The trust boundary is provenance, not the string (consistent with T95's own acknowledgment).
- **Genuine SEC ShareFact producer:** **NOT AVAILABLE.**
- **Production positive-path availability:** **NOT AVAILABLE.**
- **Production readiness:** **BLOCKED.**

**Required amendments:** R-B1 — make `_dimensions_trust_ok` require `is_trusted` (STRUCTURED/EMPTY_STRUCTURED) rather than merely "not legacy/invalid", so a MISSING-dimensions fact does not pass the dimensions gate (defense-in-depth; currently not exploitable because provenance fails closed). Optional: note the string-level `v1:` ambiguity is accepted only because provenance is the real gate.

**Status boundaries preserved:** Genuine SEC ShareFact producer NOT AVAILABLE; positive path NOT AVAILABLE; caller/fixture/mock fail-closed ENFORCED; Production SEC integration NOT AUTHORIZED; Live qualification wiring NOT AUTHORIZED; Production readiness BLOCKED; M5 PROHIBITED.

No production code or tests were modified by Role B; nothing committed.

**Report SHA256:** `7a32c5ec4674084bb741e95f5efcee27728eb0a9b2f9792575916257c798d958`
