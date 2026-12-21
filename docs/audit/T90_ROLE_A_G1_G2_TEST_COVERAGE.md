# T90 — Role A: Close T89 G1 / G2 Test Coverage Gaps

Test-only. No production source changed. No production route wired; no signer; no
M5. Baseline `agent/t18-a03-m5-phase1a-fix2` @ `fd99f4f`. T88/T89 preserved.

Governing rule: **宁可少一只 SOLVED，也不能多一只错误的 SOLVED.**

## Files changed (SHA256)

| File | sha256 | Note |
|---|---|---|
| `tests/test_t88_sharefact_binding_r1r2.py` (amended) | `d84dc09c…` | only change |
| `analysis/share_count_evidence.py` (production) | `62ed5ac6…` | **UNCHANGED** (T89) |

`analysis/share_count_evidence.py`, `models/reverse_dcf.py`,
`analysis/evidence_context_builder.py` all `sha256sum -c` **OK** (unchanged).
No cache tracked; no `/val`, router, report, dashboard, ingestion, signer, or M5
changes. HEAD `fd99f4f` (no commit).

## G1 — dimensions exactness (no case-fold / no strip)

New `TestR1DimensionsExactness` (5 tests) asserts `_fact_digest` differs for:
- `"ClassA"` vs `"classa"` (case-fold),
- `"ClassA"` vs `" ClassA"` (leading whitespace),
- `"ClassA"` vs `"ClassA "` (trailing whitespace),
- `"  ClassA "` vs `"ClassA"` and vs `"ClassA  "` (surrounding preserved exactly),
- `" ClassA"` vs `"classa"` (case + whitespace distinct).

Existing distinctions remain covered by `TestR1DimensionsBinding`
(`None`≠`""`, `""`≠`"ClassA"`, `"ClassA"`≠`"ClassB"`), and non-string → `None`
(fail closed) remains covered.

**Mutations these catch (each fails the suite):**
- `.strip()` (leading/trailing) → `test_leading_whitespace_is_not_stripped` /
  `test_trailing_whitespace_is_not_stripped` fail.
- `.lower()` / `.casefold()` → `test_case_folding_is_not_applied` fails.
- Any equivalent normalisation → `test_surrounding_whitespace_preserved_exactly` /
  `test_case_and_whitespace_are_distinct` fail.

## G2 — decision fingerprint value bound by the composition digest

`_observation_matches_share_fact` only requires a **callable** `decision.fingerprint`
— it does **not** compare the fingerprint value. The fingerprint *value* is bound by
the T66 `_composition_digest` (which hashes `o.decision.fingerprint()`). Per T90, the
honest test targets the **composition identity boundary**, not the matcher.

New `TestG2DecisionFingerprintBinding` (3 tests) on duck-typed compositions whose
accepted decision differs only in `fingerprint()`:
- `_composition_digest(comp("fp1")) != _composition_digest(comp("fp2"))` — the
  fingerprint value contributes to the digest.
- `_composition_digest` is deterministic.
- Replacing `decision.fingerprint` on an otherwise identical composition changes the
  digest vs the previously computed value (invalidates the expected identity).

**Exact guarantee:** these prove **composition-digest sensitivity** to the
fingerprint value. They do **not** prove a genuine T66 production provenance path.

**D (verification boundary) / E (end-to-end positive):** exercising
`ShareFactProvenance.verify`'s composition-digest comparison with a substituted
fingerprint requires a genuine `_EvidenceProvenance` from a real
`ingest_sec_evidence` result. No genuine SEC `ShareFact` producer exists, and
constructing one would be a prohibited test-only signer / fake capability.
Therefore end-to-end positive verification remains **unavailable** and is **not**
asserted. The digest-sensitivity tests are the strongest honest coverage.

## Mutation results (individually, restored + hash-verified)

| # | Mutation | Target test | Result |
|---|---|---|---|
| M1 | drop `dimensions` from `_fact_binding_payload` | `test_class_a_vs_class_b_differ` | **CAUGHT** |
| M2 | add `.strip().lower()` in `_canonical_dimensions` | `test_case_folding_is_not_applied` | **CAUGHT** |
| M3 | drop the `unit` comparison in the matcher | `test_field_mismatch_no_match[unit-thousand_shares]` | **CAUGHT** |
| M4 | `count == 1` → `count >= 1` | `test_duplicate_candidates_no_match` | **CAUGHT** |
| M5 | drop `decision_fingerprint` from `_composition_digest` | `test_fingerprint_value_changes_composition_digest` | **CAUGHT** |

All five executed and caught; both source files restored and `sha256sum` verified
(`share_count_evidence.py` = `62ed5ac6…`, `sec_evidence_ingestion.py` unchanged).

## Regression (vs T89 baseline 5147)

| Group | T89 | T90 |
|---|---|---|
| T88 collected | 35 | **43** (+8) |
| T86 + T88 | 69 | **77** |
| Top-level | 3291 / 21 | **3299 / 21** |
| Stress (excl t10) | 165 / 1 | **165 / 1** |
| Stress t10 | 18 | **18** |
| Audit | 1673 / 3 | **1673 / 3** |

**Total: 5155 passed / 25 skipped / 0 failed** (5147 + 8). Ruff
(`E4,E7,E9,F`) on the touched file → **All checks passed.**

## Remaining limitations

- Decision-fingerprint value binding is proven only at the composition-digest level;
  the matcher does not (and should not) compare a fingerprint value.
- End-to-end `ShareFactProvenance.verify` positive path is unavailable (no genuine
  T66 upstream / SEC `ShareFact` producer). No fake capability was created.

## Final status (unchanged)

- T66 provenance boundary: **intact**
- Caller/fixture/mock fail-closed behavior: **enforced**
- Genuine SEC ShareFact producer: **NOT AVAILABLE**
- Positive genuine SEC ShareFact path: **NOT AVAILABLE**
- Production SEC integration: **NOT AUTHORIZED**
- Live qualification wiring: **NOT AUTHORIZED**
- Production readiness: **BLOCKED**
- M5: **PROHIBITED**
