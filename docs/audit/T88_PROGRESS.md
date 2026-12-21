# T88 Progress — Close T87 R-1 / R-2 ShareFact Binding Gaps

## Completed
- **R-1 dimensions binding (PASS):** `_fact_binding_payload` includes a `dimensions`
  key via `_canonical_dimensions` (missing `None` ≠ empty `""` ≠ `"ClassA"`; exact
  string, no normalisation; non-string → fail closed). 7 tests.
- **R-2 full-dimension matching (PASS, fail closed):** replaced the shallow matcher
  with `_observation_matches_share_fact` (concept/value/unit/period_start/period_end/
  accession/cik/dimensions/caliber/scope/availability/target_ticker/target_share_class
  + accepted mapping decision; each value read from the **observation**) and
  `_composition_has_matching_share_obs` (exactly-one match; duplicates → no match).
  The real `ComposedObservation` lacks dimensions/caliber/scope/period_start/
  availability/target → **no match**; a non-share observation never matches.
  `ShareFactProvenance.verify` passes the full context. 26 tests.
- Fail-closed preserved: `_mint` refuses without genuine upstream; builder returns
  `UNTRUSTED_PROVENANCE`. 2 tests.
- Mutation **4/4 caught** (drop dimensions payload / drop dimensions compare /
  allow duplicates / drop decision check); restored, hash verified.

## Regression (vs T86 5112)
- Top-level **3291 / 21** (+35); stress **165/1 + 18**; audit **1673/3**.
- **Total 5147 passed / 25 skipped / 0 failed.**
- Ruff on touched files: **All checks passed.**

## Integrity
- HEAD `fd99f4f`; only `analysis/share_count_evidence.py` changed (necessary R-1/R-2
  amendment) + new test file; all other T82/T84/T86 files unchanged; T76/T78/T80
  hashes **OK**; no cache contamination; no production wiring/signer/M5.

## Schema limitation (explicit)
`ComposedObservation` cannot express dimensions, caliber/basis, scope, period_start,
availability, or target identity. R-2 is implemented and verified, but the **positive
genuine SEC ShareFact path remains NOT AVAILABLE** until an independently validated
share-count producer supplies those fields. The matcher and builder stay fail-closed.

## Final status
- R-1 dimensions binding: **PASS** · R-2 full-dimension matching: **PASS** (positive
  path unavailable) · T66 provenance integrity: **PASS** · Fact-level binding:
  **PASS** · Positive genuine SEC ShareFact path: **NOT AVAILABLE** · Caller/fixture/
  mock fail-closed: **PASS** · Production SEC integration: **NOT AUTHORIZED** · Live
  qualification wiring: **NOT AUTHORIZED** · Production readiness: **BLOCKED** · M5:
  **PROHIBITED**.
