# T89 — Role B Independent Review: T88 ShareFact Binding (R-1 / R-2)

**Role:** Independent Reviewer (Role B). Read-only. No production/test changes.
**Governing rule:** 宁可少一只 SOLVED，也不能多一只错误的 SOLVED.

---

## 1. Repository integrity and exact HEAD

- Branch `agent/t18-a03-m5-phase1a-fix2`; **HEAD `fd99f4f`** before and after review (matches expected).
- **T76/T78/T80/T82/T84/T86 hashes unchanged**: `historical_evidence_snapshot.py` `40fd7df0…`, `evidence_context_builder.py` `b1cdfa67…`, `reverse_dcf.py` `12da38e4…`, `final_qualification.py` `62991e6d…`, `security_identity.py` `c7e0e5b6…`, `data/models.py` `b6ccc3c9…`, `data/providers.py` `19730368…`, `data/share_count_engine.py` `f205029a…`, `test_t84…` `0e27979e…`, `test_t86…` `11ca604c…`.
- **T88 footprint**: only `analysis/share_count_evidence.py` (`62ed5ac6…`, was T86 `f4dd8038…`) + `tests/test_t88_sharefact_binding_r1r2.py` (`ce0dd476…`, 35 collected) + docs. No unrelated modifications. No commit/push/merge/PR/deploy. No cache contamination.

## 2. T88 changed-file verification

- `_canonical_dimensions` added; `_fact_binding_payload` now includes `"dimensions"`; `_observation_matches_share_fact` added (full-dimension); `_composition_has_matching_share_obs` rewritten to full-dimension + exact-one; `_REQUIRED_OBS_SHARE_FIELDS` anchor added; `ShareFactProvenance.verify` threads the new match args. No change to `_mint_share_fact_provenance`'s genuine-upstream gate, nor to `_composition_digest`/`verify_production_provenance` (T66).

## 3. R-1 — dimensions binding: **PASS (implementation), test gap**

Evidence (independent probe):
- `_canonical_dimensions(None)=None`, `('')=''`, `('ClassA')='ClassA'` — distinct; non-string → `_DIMENSIONS_INVALID` → payload `None` (fail closed).
- No strip/lower: `_canonical_dimensions('  ClassA ') == '  ClassA '`.
- Digests: `None ≠ '' ≠ 'ClassA' ≠ 'ClassB'` (all distinct); non-string fact → `None`.
- Deterministic JSON (`sort_keys`, `separators`), `dimensions` in payload → different dimensions change the fact digest.
- `ShareFact` frozen; `dataclasses.replace`/`as_dict` drop provenance (T85/T86 behavior retained); changing dimensions after mint → different re-derived digest → verification fails.

**Test gap (bounded):** mutation **M2 (add `.strip().lower()` in `_canonical_dimensions`) was NOT caught** — the T88 suite still passed 35/35. The `test_semantically_different_strings_not_collapsed` compares `"ClassA"` vs `"Class A"` (internal space), which stays distinct under strip/lower, so the no-case-folding / no-leading-strip property is unprotected. The implementation is correct; the test does not guard it.

## 4. R-2 — accepted-observation matching: **PASS WITH LIMITATIONS**

Evidence (independent probe on the real functions):
- `_observation_matches_share_fact` requires `obs.metric is not None`; requires all of `period_start, dimensions, caliber, scope, availability, target_ticker, target_share_class` present on the observation; requires `decision.accepted` and a callable `decision.fingerprint`; then compares concept, canonical value, unit, period_end, period_start, accession, cik, dimensions, caliber, scope, availability, target_ticker, target_share_class — **all read from the observation**, never filled from the fact.
- Probe: full match → True; wrong unit / wrong dimensions / wrong value / rejected decision / non-share (`metric=None`) → False.
- `_composition_has_matching_share_obs`: `count == 1` (exactly one). Probe: exactly-one → True; duplicate → False; empty → False.

**Critical checks:**
- **A. Mapping decision identity:** the matcher requires `accepted` + a `fingerprint` callable (not merely `accepted=True`); the **decision fingerprint value is bound by the T66 `_composition_digest`** (`decision_fingerprint` is hashed in the composition digest). A different accepted decision changes the composition digest → `verify` fails before matching. Acceptable.
- **B. Composition identity:** the matched observation is taken from `upstream.composition` (the T66-verified composition); `self.composition_digest == _composition_digest(composition)` is checked before matching. Cross-composition substitution fails.
- **C. Exact-one rule:** implemented (`count == 1`); zero/duplicate reject.
- **D. Non-share observations:** rejected (`metric is None`, and the missing required share fields).
- **E. Missing schema fields:** the **real `ComposedObservation` lacks all of** `dimensions`, `caliber`, `scope`, `target_ticker`, `target_share_class`, `period_start`, `availability` → `_REQUIRED_OBS_SHARE_FIELDS` missing → the real positive path is **unavailable** (fail-closed anchor). No synthetic defaults were added.

**Limitation:** the positive match path can only be exercised by duck-typed observations; the real production schema cannot express the required share dimensions. This is the deliberate fail-closed anchor, not a defect — but it means R-2's positive path is **not** reachable in production.

## 5. T66 provenance and fact-level capability

- `_mint_share_fact_provenance` still requires `verify_production_provenance(upstream)`; a fake upstream raises `ValueError` (verified).
- `ShareFactProvenance.verify` re-derives the digest from the live fact, re-verifies the upstream T66 capability, re-checks the composition digest, and requires exactly one matching accepted observation.
- Fact mutation / dimensions mutation → re-derived digest differs → verification fails.
- No public/alternate API bypasses the provenance checks (only `_trusted_provenance` gates `build_share_count_evidence`).

## 6. Adversarial test coverage and gaps

Covered by the 35 collected T88 tests: dimensions None/""/A/B distinct; missing vs class; empty vs class; semantically different strings; non-string fail closed; changing dimensions invalidates digest; full match; per-field mismatch; wrong value; rejected decision; missing required field; non-share; duplicate; empty composition; wrong composition digest; mint refuses fake upstream; builder unqualified.

**Gaps (material, bounded):**
- **G1 (R-1):** no test fails when case-folding or leading/trailing strip is introduced (M2 survived). Add `"ClassA"` vs `"classa"` and `"ClassA"` vs `" ClassA"` assertions.
- **G2 (R-2):** decision-fingerprint *value* substitution within the same composition is not directly asserted at the matcher (it is only bound indirectly via the composition digest); a targeted test would strengthen it. The real-schema positive path is intentionally unreachable (no genuine producer), so no end-to-end positive test is possible without a fake signer (prohibited).

## 7. Regression results (independently rerun)

| Group | Result |
|---|---|
| T88 collected | **35 passed** |
| T86 + T88 focused | 69 passed |
| `tests/test_[a-m]*.py` | 772 passed / 19 skipped |
| `tests/test_[n-z]*.py` | 2519 passed / 2 skipped |
| `tests/stress/` | 183 passed / 1 skipped |
| `tests/audit/` | 1673 passed / 3 skipped |
| **Full suite** | **5147 passed / 25 skipped / 0 failed** |
| Ruff (E4,E7,E9,F) on T88 files | clean |

Matches the T88 baseline (5147 / 25 / 0).

**Mutation checks (independently run, reversible, restored to `62ed5ac6…`):**
- M1 drop `dimensions` from payload → **6 failed (caught)**.
- M2 `_canonical_dimensions` `.strip().lower()` → **35 passed (NOT caught)** — see G1.
- M3 drop the unit comparison → **1 failed (caught)**.
- M4 exact-one → `>= 1` → **1 failed (caught)**.

So independently **3/4** caught (not 4/4): the strip/lower mutation survives.

## 8. Material residual risks

- **R-1 test gap (G1):** the no-case-folding / no-leading-strip property is correct in code but not protected by a failing test; a future regression could silently collapse distinct class identities.
- **R-2 positive path unavailable:** the real `ComposedObservation` cannot express the required share dimensions, so no genuine positive qualification path exists; `build_share_count_evidence` remains fail-closed for every real caller. This is by design but means the positive path is untested end-to-end.
- No false-positive / false-qualified / false-SOLVED path was found: all caller/fixture/mock paths remain `qualified=False`/`UNTRUSTED_PROVENANCE`.

## 9. Verdict

**ACCEPT WITH REQUIRED AMENDMENTS.**

- **Implementation correctness:** R-1 and R-2 are correctly implemented; the T66 provenance boundary is intact; the fail-closed anchor (real schema lacks share fields) is preserved; no false-positive path.
- **Pure matcher test coverage:** strong, but with **G1** (strip/lower mutation survives) and **G2** (decision-fingerprint value substitution only indirectly bound).
- **T66 provenance integrity:** intact.
- **Fact-level binding:** value/unit/basis/scope/concept/cik/accession/period/availability/target/**dimensions**/composition digest all bound; decision fingerprint bound via composition digest.
- **Genuine production SEC ShareFact availability:** **NOT AVAILABLE** (no producer; real `ComposedObservation` lacks the share fields).
- **Positive genuine SEC ShareFact path:** **NOT AVAILABLE.**
- **Caller/fixture/mock fail-closed:** enforced.
- **Production SEC integration:** **NOT AUTHORIZED.**
- **Live qualification wiring:** **NOT AUTHORIZED.**
- **Production readiness:** **BLOCKED.**
- **M5:** **PROHIBITED.**

**Required amendments:** (1) add R-1 tests that fail on case-folding / leading-strip (close G1); (2) add a matcher test asserting decision-fingerprint-value substitution fails within the same composition (close G2). Neither is a current false-positive; both are bounded coverage gaps. The positive qualification path remains unavailable until a genuine SEC `ShareFact` producer is wired to T66.

No production code or tests were modified by Role B; nothing committed.

**Report SHA256:** `7e810a5e153fc0cc50e7364c651f89eaa1bda46c9b1205c5338718e4146a0ec5`
