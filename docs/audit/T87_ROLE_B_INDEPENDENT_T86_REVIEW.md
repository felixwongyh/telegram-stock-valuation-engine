# T87 — Role B Independent Review: T86 ShareFact Fact-Level Binding

**Role:** Independent Reviewer (Role B). Read-only. No source/test changes.
**Governing rule:** 宁可少一只 SOLVED，也不能多一只错误的 SOLVED.

---

## 1. Repository integrity

- Branch `agent/t18-a03-m5-phase1a-fix2`; **HEAD `fd99f4f`** (matches expected), before and after review.
- **T76/T78/T80/T82/T84 hashes unchanged**: `historical_evidence_snapshot.py` `40fd7df0…`, `evidence_context_builder.py` `b1cdfa67…`, `reverse_dcf.py` `12da38e4…`, `final_qualification.py` `62991e6d…`, `test_t78…` `68fefd14…`, `security_identity.py` `c7e0e5b6…`, `data/models.py` `b6ccc3c9…`, `data/providers.py` `19730368…`, `data/share_count_engine.py` `f205029a…`, `test_t84…` `0e27979e…`.
- **T86 footprint**: only `analysis/share_count_evidence.py` (`f4dd8038…`, was T84 `ead57f12…`) + `tests/test_t86_sharefact_binding.py` (`11ca604c…`) + docs. No unexpected source/test changes. No commit/push/merge/PR/deploy.

## 2. T66 provenance integrity (Part A)

`_EvidenceProvenance` (analysis/sec_evidence_ingestion.py) is minted only by the controlled production ingestion path; `__reduce__` raises (non-serialisable). `verify()` requires: marker identity (`is _PROVENANCE_MARKER`), `status is EVIDENCE_READY_UNQUALIFIED`, `independent is True`, non-None composition, `composition_digest == _composition_digest(composition)`, and `(cik, accession, payload_sha256)` equality. `verify_production_provenance(result)` calls `prov.verify(result.composition, cik, accession, payload_sha256)`. **T86 does not weaken these**: `ShareFactProvenance.verify` and `_mint_share_fact_provenance` both call `verify_production_provenance(upstream)` unchanged. The M3 composition carries **no accepted share-count observation** (`CanonicalMetric` has no shares), and **no real ingestion path creates a `ShareFact`**.

## 3. Canonical ShareFact payload (Part B)

`_fact_binding_payload` includes: canonical `value`, `unit`, `basis`, `scope`, `concept`, `cik`, `accession`, `period_start`, `period_end`, `availability` (falls back to `filing_date` when absent), `target_ticker`, `target_share_class`, `composition_digest`. `_canonical_number` rejects bool / non-numeric / NaN / +inf / -inf (`None`), collapses `-0.0`→`0.0`, uses `repr(f)`. `_fact_digest` = sha256 of `json.dumps(payload, sort_keys=True, separators=(",",":"))` — **deterministic**. Verified: digest stable; changes with value / unit / concept / period / ticker / composition.

**Bounded gap (R-1):** the `ShareFact.dimensions` string (the XBRL class member — which drives `ISSUER_SCOPE_IS_CLASS` / `CLASS_SCOPE_UNSUPPORTED` / `CLASS_MEMBER_MISMATCH`) is **not** in the canonical payload. Verified: `dimensions='ClassA'` vs unset yields the **same** digest. Two facts differing only by `dimensions` are not distinguished by the digest. This is mitigated by the semantic layer (scope↔dimensions is validated) and moot today (provenance fail-closed), but it is a content-binding incompleteness that should be closed before the positive path is enabled.

## 4. Accepted-observation matching (Part C)

`_composition_has_matching_share_obs` matches an accepted observation on **concept + cik + accession + value** only (not unit / basis / scope / period / dimensions / target). **Partial matching (R-2)** — though it is a **fail-closed anchor**: the M3 composition has **no share-count `CanonicalMetric`**, so `accepted` contains no share observation and the function returns **`False` for every fact today**. So no genuine (non-share) upstream can validate an arbitrary `ShareFact`, and the partial-match weakness is not reachable. Before enabling the positive path, the matcher must compare the full relevant dimension set (unit/basis/scope/period/dimensions/target).

## 5. Capability creation boundary (Part D)

`_mint_share_fact_provenance` (private, but Python-callable) refuses unless `verify_production_provenance(upstream)` is a genuine T66 result — **verified: minting with a fake upstream raises `ValueError`**. It binds `fact_digest` + `composition_digest`. The security property comes from the **upstream capability + content verification**, not the underscore. `ShareFactProvenance.verify` re-derives the digest from the **live** fact content, re-verifies the upstream, re-checks the composition digest, and requires a matching accepted observation — so a capability bound to fact A does not verify for fact B (digest differs), and a forged capability fails `verify_production_provenance`.

**Transplantation (Part D.8):** the **positive** transplant path is **NOT TESTABLE** — no genuine `ShareFactProvenance` can be minted today (no `ShareFact` producer is wired to T66; `_composition_has_matching_share_obs` is always `False`). Per the task, no test-only signer / fake production authority was introduced. The **negative** paths are all verified fail-closed: forged upstream → `ValueError`; `ShareFact` frozen (provenance immutable in place); `dataclasses.replace` drops provenance; `as_dict` excludes it; a copied fact carries no verifiable capability.

## 6. Fail-closed behavior (Part E)

Verified (all `qualified=False` / `UNTRUSTED_PROVENANCE`): direct `ShareFact` construction; `source="SEC"` string; string/enum provenance; fabricated `_EvidenceProvenance`; fabricated digest; fixture-derived; mock-derived; modified; serialised/deserialised; facts from a composition with no share observation; `_mint` with fake upstream → `ValueError`. A semantic pass is never confused with a provenance pass — the `UNTRUSTED_PROVENANCE` gate runs **after** the semantic checks and refuses.

## 7. Semantic integrity (Part F)

Unchanged from T84 (re-verified conceptually; T86 did not modify the semantic rules): basis↔caliber (`BASIS_MISMATCH`), weighted-avg vs point-in-time, issuer-wide vs class-specific scope, CIK, accession, availability cutoff, raw-share unit, positive value, target identity. Combinations of mismatches are rejected; none reach `qualified=True` without trusted provenance.

## 8. Genuine SEC ShareFact producer availability (Part G)

**None.** No production ingestion path creates a `ShareFact` carrying a `ShareFactProvenance`; the M3 composition has no share-count accepted observation. So the positive qualification path cannot be exercised — the builder is fail-closed for every currently reachable caller path. **This limitation is stated explicitly and is the missing link between "semantic pass" and "trusted SEC provenance."**

## 9. Production integration status (Part G)

No SEC production ingestion wiring; no `/val`, pipeline, router, report, or dashboard qualification wiring from T86; no production signer; no M5 activation. `analysis/share_count_evidence.py` is imported only by tests. T76/T78/T80 protections unchanged (hashes match); no cache contamination.

## 10. Regression

| Group | Result |
|---|---|
| T86 focused (collected) | **34 passed** |
| T82 + T84 + T86 focused | **81 passed** |
| Top-level `[a-m]` | 772 passed / 19 skipped |
| Top-level `[n-z]` | 2484 passed / 2 skipped |
| Stress | 183 passed / 1 skipped |
| Audit | 1673 passed / 3 skipped |
| **Full suite total** | **5112 passed / 25 skipped / 0 failed** |
| Ruff (E4,E7,E9,F) on T86 files | clean |

Matches the T86 reported baseline exactly (5112 / 25 / 0); 0 new failures.

## 11. Verdict

**ACCEPT WITH REQUIRED AMENDMENTS.**

- **T66 provenance integrity:** intact; T86 reuses `verify_production_provenance` unchanged. ✓
- **Canonical payload:** complete for value/unit/basis/scope/concept/cik/accession/period/availability/target/composition; deterministic and NaN/inf-safe. **R-1 (required): `dimensions` is not bound** (digest unchanged by `dimensions`).
- **Accepted-observation matching:** **R-2 (required): partial** (concept/cik/accession/value only) — but a fail-closed anchor today (no share observation in M3 composition).
- **Capability creation boundary:** requires genuine T66 upstream (fake → `ValueError`); not name-based. ✓
- **Transplantation:** positive path **NOT TESTABLE** (no genuine capability mintable); all negative paths fail closed. ✓
- **Fail-closed:** all reachable caller/fixture/mock/serialised paths → `qualified=False`/`UNTRUSTED_PROVENANCE`. ✓
- **No genuine SEC `ShareFact` producer exists** — the missing link; the positive qualification path is unreachable and fail-closed.

No material provenance bypass, no false-qualified, and no false-SOLVED path exists in the reviewed scope. The two bounded amendments (R-1 `dimensions` binding; R-2 full-dimension observation matching) must be closed, and a genuine ShareFact producer wired to T66 must exist, before the positive qualification path can be enabled.

## 12. Status lines

1. T66 provenance integrity: **intact.**
2. Canonical ShareFact payload completeness: **complete except `dimensions` (R-1).**
3. Accepted-observation matching: **partial (R-2), fail-closed anchor today.**
4. Capability creation boundary: **requires genuine T66 upstream (fake → ValueError).**
5. Capability transplantation resistance: **negative paths fail closed; positive path NOT TESTABLE.**
6. Caller/fixture/mock fail-closed behavior: **confirmed (all `qualified=False`).**
7. Genuine SEC ShareFact producer availability: **none (missing link).**
8. Production integration status: **not wired.**
9. Production readiness: **BLOCKED.**
10. M5 status: **PROHIBITED.**

No source or test changes were made by Role B; nothing committed.

**Report SHA256:** `bc924d77c3e8b88d7447004ec1027c6632101fe4ef921492d3a8989800b9d1a6`
