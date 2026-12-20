# T91 — Role B Independent Review: T90 G1/G2 Test-Coverage Amendments

**Role:** Independent Reviewer (Role B). Read-only. No production/test changes.
**Governing rule:** 宁可少一只 SOLVED，也不能多一只错误的 SOLVED.

---

## 1. Repository integrity

- Branch `agent/t18-a03-m5-phase1a-fix2`; **HEAD `fd99f4f`** before and after review (matches expected).
- **`analysis/share_count_evidence.py` identical to T89**: `62ed5ac6f027…` (unchanged — T90 did not touch production).
- **`analysis/sec_evidence_ingestion.py` (T66) unchanged**: `bdd8f375…`, not in `git status` (clean).
- **T76/T78/T80/T82/T84/T86 hashes unchanged**: `40fd7df0…`, `b1cdfa67…`, `12da38e4…`, `62991e6d…`, `c7e0e5b6…`, `b6ccc3c9…`, `19730368…`, `f205029a…`, `0e27979e…`, `11ca604c…`.
- **T90 footprint**: only `tests/test_t88_sharefact_binding_r1r2.py` (`d84dc09c…`, was T88 `ce0dd476…`) + docs. No production or unrelated test change. No commit/push/merge/PR/deploy. No cache contamination.

## 2. T90 changed-file verification

Only the test file changed. 18 → 26 `def test_`; collected 35 → **43**. New classes: `TestR1DimensionsExactness` (5) + `TestG2DecisionFingerprintBinding` (3) = 8 new tests. Production `_canonical_dimensions`, `_fact_binding_payload`, `_observation_matches_share_fact`, `_composition_has_matching_share_obs`, `_composition_digest` all unchanged.

## 3. G1 — dimensions exactness: **PASS**

`TestR1DimensionsExactness` exercises the **real** `_fact_digest` (canonical payload path, not a duplicate helper):
- `test_case_folding_is_not_applied`: `"ClassA"` ≠ `"classa"` digest → fails on `.lower()`/`.casefold()`.
- `test_leading_whitespace_is_not_stripped`: `"ClassA"` ≠ `" ClassA"` → fails on `.strip()`/`.lstrip()`.
- `test_trailing_whitespace_is_not_stripped`: `"ClassA"` ≠ `"ClassA "` → fails on `.rstrip()`.
- `test_surrounding_whitespace_preserved_exactly`: `"  ClassA "` ≠ `"ClassA"` and ≠ `"ClassA  "`.
- `test_case_and_whitespace_are_distinct`: `" ClassA"` ≠ `"classa"`.
- Existing `None`/empty/distinct-class and `test_non_string_dimensions_fail_closed` retained.

**Mutation proof:** **M2 (add `.strip().lower()` in `_canonical_dimensions`) → 5 failed** (caught). The previous T89 gap is closed.

## 4. G2 — decision fingerprint binding: **PASS**

`TestG2DecisionFingerprintBinding` exercises the **real** `_composition_digest` (the same function T66 `verify_production_provenance` → `ShareFactProvenance.verify` uses):
- `test_fingerprint_value_changes_composition_digest`: `fp1` ≠ `fp2`.
- `test_composition_digest_is_deterministic`: `fp1` == `fp1`.
- `test_replacing_fingerprint_invalidates_composition_identity`: mutate `decision.fingerprint` in place → digest changes.

**Digest chain (verified in source):** `decision.fingerprint()` → included as `decision_fingerprint` in `_composition_digest`'s `accepted` payload (alongside metric/concept/unit/period_end/accession/cik/value/provenance) → hashed (salted sha256) → `ShareFactProvenance.verify` compares `self.composition_digest == _composition_digest(composition)` before matching. A substituted accepted decision therefore changes the composition digest and fails verification — the matcher need not duplicate the fingerprint comparison.

**Mutation proof:** **M5 (drop `decision_fingerprint` from `_composition_digest`) → 2 failed** (caught).

**Limitation (stated, not a defect):** these tests prove **digest sensitivity**, not a genuine end-to-end T66 positive path — no genuine `_EvidenceProvenance`/upstream producer exists, so the composition digest cannot be minted by a real ingestion result. The binding is real cryptography over the composition content; the end-to-end positive path remains untestable without a fabricated signer (prohibited).

## 5. Mutation verification (independently applied to the intended production functions, then restored)

| Mutation | Target | Result |
|---|---|---|
| M1 drop `dimensions` from `_fact_binding_payload` | `share_count_evidence.py` | **11 failed (caught)** |
| M2 `.strip().lower()` in `_canonical_dimensions` | `share_count_evidence.py` | **5 failed (caught)** |
| M3 drop unit comparison in matcher | `share_count_evidence.py` | **1 failed (caught)** |
| M4 `count == 1` → `count >= 1` | `share_count_evidence.py` | **1 failed (caught)** |
| M5 drop `decision_fingerprint` from `_composition_digest` | `sec_evidence_ingestion.py` | **2 failed (caught)** |

Restored: `share_count_evidence.py` = `62ed5ac6…` (matches T89); `sec_evidence_ingestion.py` = `bdd8f375…` (clean, not in `git status`). **5/5 caught**; no mutation artifacts remain.

## 6. T66 provenance boundary (unchanged)

- `_mint_share_fact_provenance` still requires `verify_production_provenance(upstream)`; fake upstream → `ValueError`.
- `ShareFactProvenance.verify` still re-derives the fact digest, re-verifies upstream T66, checks the composition digest, and requires exactly one matching accepted observation.
- Caller/fixture/mock/duck-typed compositions cannot establish production provenance; no synthetic positive path introduced. T90 is tests-only.

## 7. Regression (independently rerun)

| Group | Result |
|---|---|
| T88 collected | **43 passed** |
| T86 + T88 focused | **77 passed** |
| `tests/test_[a-m]*.py` | 772 passed / 19 skipped |
| `tests/test_[n-z]*.py` | 2527 passed / 2 skipped |
| `tests/stress/` | 183 passed / 1 skipped |
| `tests/audit/` | 1673 passed / 3 skipped |
| **Full suite** | **5155 passed / 25 skipped / 0 failed** |
| Ruff (E4,E7,E9,F) on T88 test | clean |

Matches the T90 baseline (5155 / 25 / 0); 0 regressions.

## 8. Remaining limitations

- **Genuine SEC ShareFact producer: NOT AVAILABLE.** The real `ComposedObservation` still lacks the required share dimensions; no production ingestion path creates a `ShareFact` with a `ShareFactProvenance`. The positive qualification path is unreachable and fail-closed.
- **G2 end-to-end:** composition-digest binding is proven by digest-sensitivity tests + source inspection; a genuine positive T66 path cannot be exercised without a fabricated signer (prohibited).

## 9. Verdict

**ACCEPT.**

- **Test coverage closure:** G1 and G2 are genuinely closed — the previously surviving mutations (M2 strip/lower, M5 fingerprint-drop) are now caught; independently **5/5 mutations** caught.
- **Production implementation correctness:** unchanged (T90 is tests-only; `share_count_evidence.py` and `sec_evidence_ingestion.py` identical to T89).
- **Composition-digest binding:** real (decision fingerprint is hashed into the salted `_composition_digest`).
- **T66 provenance verification:** intact.
- **Genuine SEC ShareFact positive-path availability:** **NOT AVAILABLE.**
- **Caller/fixture/mock fail-closed:** **ENFORCED.**
- **Production SEC integration:** **NOT AUTHORIZED.**
- **Live qualification wiring:** **NOT AUTHORIZED.**
- **Production readiness:** **BLOCKED.**
- **M5:** **PROHIBITED.**

No false-positive / false-qualified / false-SOLVED path exists; T90 adds tests only and weakens nothing. Production readiness is **not** granted on the basis of passing tests — it remains BLOCKED pending a genuine SEC ShareFact producer wired to T66.

No production code or tests were modified by Role B; nothing committed.

**Report SHA256:** `19051c219e2d63da89f52c021507a0f1779eba9255e80be4cbd8c0778069eda1`
