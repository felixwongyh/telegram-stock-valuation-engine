# T103 — Role B Independent Review: T102 (Closure of R-C1, R-C2, R-C3)

**Role:** Independent Reviewer (Role B). Read-only. No production/test changes.
**Governing rule:** 宁可少一只 SOLVED，也不能多一只错误的 SOLVED.

---

## 1. Repository integrity

- Branch `agent/t18-a03-m5-phase1a-fix2`; **HEAD `fd99f4f`** before and after (matches expected).
- **T102 changed-file hashes match**: `data/filing_share_extractor.py` `06fe77bf…`, `tests/test_t102_t101_amendments.py` `87516461…`.
- **T66/T93/T95/T97 trust-boundary files unchanged**: `analysis/sec_evidence_ingestion.py` `c20f994c…`, `data/share_count_engine.py` `ed19a68a…`, `analysis/share_count_evidence.py` `994cd1e6…`, `tests/test_t93_sharefact_provenance_bridge.py` `07bc2b99…`.
- **T100/T101/T102 audit + progress docs present**. No unexpected prod/test changes; no cache contamination; no mutation left in tree (restored `06fe77bf…`). No commit/push/merge/PR/deploy.

## 2. R-C1 — structural FilingFact ↔ FilingInstanceIdentity — PASS

Source: `data/filing_share_extractor.py`.
- `FilingShareFact` is `@dataclass(frozen=True)` with additive `identity: Optional[FilingInstanceIdentity] = None` (L111-129).
- Control flow in `extract` (L678-744): per `filing` → `fetch_filing_instance_authenticated(record=filing, instance_name=instance_name)` → `xml_bytes, _identity = fetched` → `if _identity is None: continue` (drop, no guess) → `parse_share_facts_from_xbrl(xml_text, ...)` → `all_facts.extend(replace(f, identity=_identity) for f in facts)`.
- The attached `_identity` is the **exact identity returned for the current filing** (loop-local, reassigned each iteration; not stale/positional). Facts are structurally rebound per filing.
- Missing identity → filing dropped (no fact emitted without a valid identity).
- Frozen `FilingShareFact` + frozen `FilingInstanceIdentity` → cannot be mutated after association via ordinary reference (`dataclasses.replace` returns a new instance).
- `_raw_bytes` (L675) is **per-ticker audit state** (`self._raw_bytes[ticker] = raw_store`, a list of `(identity, bytes)`), overwritten on repeated `extract`; it is **not** the authoritative binding — the per-fact `identity` attribute is. **Bounded limitation (R-D3):** `_raw_bytes`/`_identities` are mutable per-ticker extractor state (shared-instance/concurrency caveats), acceptable for Phase A.

## 3. R-C2 — strict UTF-8 decoding — PASS

`extract` (L726-730): `xml_text = xml_bytes.decode("utf-8")` (strict) inside `try/except UnicodeDecodeError: continue`. No `errors="replace"`/lossy fallback on the authenticated path; a decode failure drops the filing (no plausible fact emitted, no reuse of prior filing facts/identity). The digest is taken over raw bytes before decoding (`fetch_filing_instance_authenticated`); the same bytes are decoded. No alternate unauthenticated text path feeds `parse_share_facts_from_xbrl` (`_fetch_text` is not on the authenticated path).

## 4. R-C3 — missing SEC contact fail-closed — PASS

`_default_sec_client()` (L356-361): `try: SecEdgarClient() except Exception: return None`. Missing contact → client `None` → `fetch_filing_instance_authenticated` returns `None` → filing dropped; no text fallback; no filing-derived fact. No alternate branch instantiates a default client.

## 5. Mutation evidence (independently replayed)

| Mutation | Source change | Result |
|---|---|---|
| **M7 skip independent re-hash** | removed `if hashlib.sha256(body).hexdigest() != digest: return None` in `fetch_filing_instance_authenticated` | **14 passed — NOT caught** (T102 test) |
| **M10 accept missing contact** | `_default_sec_client` `except → SecEdgarClient()` | **2 failed — caught** |

Restored: `06fe77bf…` (matches T102). M8 (`_fetch_text` fallback) and M9 (companyfacts digest substitution) were **not** independently replayed as full mutations; source inspection shows `_fetch_text` is off the authenticated path and companyfacts/filing-instance keep separate identities, but these are **not independently confirmed executed**.

**R-C4 (test gap):** M7 survived — the `fetch_filing_instance_authenticated` re-hash is defense-in-depth (the authoritative digest is computed by `fetch_raw`/`_finish`) but is **not directly covered** by the T102 test. Add a test that feeds a client whose `fetch_raw` returns a body whose `sha256` ≠ the reported digest and asserts `None`/drop.

## 6. Tests, counts, arithmetic

- Focused (T102 + T100): **40 passed**.
- `[a-m]` 772 / 19 skip; `[n-z]` 2632 / 2 skip; stress 183 / 1 skip (the "165 + 18" = 183 total, included); audit 1673 / 3 skip.
- **Aggregate: 772 + 2632 + 183 + 1673 = 5260 passed; skips 19 + 2 + 1 + 3 = 25 skipped; 0 failed** — matches the T102 claim. Partitions are disjoint (test_[a-m]*, test_[n-z]*, stress/, audit/); no overlap/double-count.
- Ruff `E4,E7,E9,F` on `data/filing_share_extractor.py` + `tests/test_t102_t101_amendments.py`: **clean**.

## 7. Trust boundary and scope — PASS

T102 did **not**: mint `ShareFactProvenance`; change `_EvidenceProvenance`/`_composition_digest`/`_mint`/`_trusted_provenance`; wire `build_share_count_evidence` into production; introduce `compose_share_observations`; change qualification/SOLVED/UNQUALIFIED; change `/val`/router/report/dashboard/Telegram; activate M5. Confirmed: no `compose_share_observations`/`_mint_share_fact_provenance`/`build_share_count_evidence` consumers outside tests; production `ShareFact.provenance` default remains `None` (`share_count_engine.py:199`). The structural `FilingInstanceIdentity` is **not** proof of minted provenance or qualification.

## 8. Findings summary

- **Implementation defects:** none material for Phase A. R-C1/R-C2/R-C3 implemented correctly.
- **Test coverage gaps:** **R-C4** — M7 (skip re-hash) not caught by T102 tests.
- **Mutation evidence gaps:** M8 (`_fetch_text` fallback) and M9 (companyfacts digest substitution) not independently replayed.
- **Bounded architectural limitations:** **R-D2** — `as_dict()` excludes `identity` (serialization compatibility), so a future Phase C consumer must use the `FilingShareFact.identity` attribute, not `as_dict()`, or the structural identity is lost; **R-D3** — `_raw_bytes`/`_identities` are per-ticker mutable audit state, not the authoritative binding.
- **Repository integrity issues:** none.

## 9. Required amendments

1. **R-C4:** add a test that exercises `fetch_filing_instance_authenticated`'s independent re-hash (client returns body whose sha256 ≠ reported digest → `None`/drop).
2. **R-D2:** document/ensure Phase C consumes `FilingShareFact.identity` (not `as_dict()`) when minting provenance.

## 10. Verdict

**ACCEPT WITH REQUIRED AMENDMENTS.**

- **R-C1 (structural identity association): PASS** (per-fact `replace(f, identity=_identity)`, exact per-filing identity, missing → drop, frozen).
- **R-C2 (strict UTF-8): PASS** (strict decode, `UnicodeDecodeError` → drop, no lossy fallback).
- **R-C3 (missing contact fail-closed): PASS** (M10 caught).
- **Mutation evidence: M10 caught; M7 NOT caught (R-C4); M8/M9 not replayed.**
- **Trust boundary: INTACT** (no mint/compose/build wiring; `ShareFact.provenance=None`).
- **Genuine SEC ShareFact producer: NOT AVAILABLE. Genuine positive SEC ShareFact qualification path: NOT AVAILABLE. ShareFact provenance: NOT MINTED. Live qualification wiring: NOT AUTHORIZED. Production readiness: BLOCKED. M5: PROHIBITED.**

This ACCEPT WITH REQUIRED AMENDMENTS only closes the T100 Phase A amendments; it does **not** authorize Phase B/C, provenance minting, or production qualification wiring.

No production code or tests were modified by Role B; nothing committed.

**Report SHA256:** `80a59961721ef0746e16eee5cf97c97ae6537f3ebd12ded820f13c36b1708aa2`
