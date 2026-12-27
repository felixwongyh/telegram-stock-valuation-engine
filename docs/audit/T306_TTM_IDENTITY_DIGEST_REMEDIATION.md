# T306 — TTM Identity and Source-Digest Remediation

## Verdict: FIXED

T306 closes the T305 HIGH concept/dimension substitution bypass and the MEDIUM
optional source-digest bypass. Production readiness remains BLOCKED pending the
separate T307 independent Role-B audit. F-3 TTM is not claimed formally closed.

## Baseline and final state

- Branch: `agent/t18-a03-m5-phase1a-fix2`
- Initial HEAD: `6d3175bc89ceb6028fb41a727217ea689e20fee8`
- Initial tracked worktree: clean
- Initial untracked files: 61 preserved
- Final HEAD: recorded by the T306 commit
- Remote: recorded after push

## HIGH remediation — bind identity to the intended TTM metric

### Authoritative composition identity

`TtmComposition` now retains:

- `concept`
- `taxonomy`
- `dimensions`

`TtmConstituent` now also retains `concept`, `taxonomy` and `dimensions` from
the authoritative composition observation.

### Gate-time identity checks

`analysis.ttm_fact_verification._selection_identity_matches` now requires:

- selected observation local concept equals the selection’s requested concept;
- requested taxonomy, when present, equals the selected taxonomy;
- selected unit equals the requested unit;
- selected CIK and periods equal the selection issuer/period identity;
- selected concept, taxonomy, unit and dimensions equal the composition’s
  authoritative identity;
- selected dimensions are empty and equal the composition dimensions;
- the composition concept is in `ALLOWED_SEC_CONCEPTS` for the composition
  metric;
- the selected and requested concepts are also in that same authoritative
  policy.

This is independently checked against the composition record, not solely
against the mutable selected observation or requested selection.

### Simultaneous selected/requested concept substitution

Mutating both `selected.provenance.concept` and
`AccessionSelection.requested_concept` no longer changes the expected metric:
the composition’s own `concept` remains the authoritative identity and the gate
refuses the mismatch.

### Dimensions

A selected observation is refused if it carries dimensions, even when a
matching dimensioned fact exists in the acquired instance. The TTM composition
is consolidated and requires empty dimensions.

## MEDIUM remediation — mandatory Company Facts source digest

When selection records are present:

- `fact_source_sha256` is mandatory;
- it must be exactly 64 lowercase hexadecimal characters;
- every selected observation and every constituent must carry the same digest;
- missing, empty, malformed, mismatched and uniformly forged digests are
  refused;
- the production evidence builder raises
  `ProductionSecEvidenceUnavailable(SEC_SOURCE_DIGEST_MISSING)` when
  `outcome.sha256` is absent and
  `ProductionSecEvidenceUnavailable(SEC_SOURCE_DIGEST_INVALID)` when malformed.

Legacy lower-level compositions with no selection records remain explicit
non-production paths and do not qualify as production SEC evidence.

## LOW remediation — requirement state and decimals contract

- `ValuationPipeline._requirement_state()` now includes `fact_source_sha256`.
- The Pipeline snapshot reconstruction preserves `fact_source_sha256`.
- Changing only the source digest after pre-verification is refused by
  `SEC_EVIDENCE_REQUIREMENT_MUTATED`.
- `_values_equal` is documented as exact `Decimal` equality with no
  `Fact.decimals` equivalence. Differing values remain refused even with coarse
  XBRL decimals. False refusals are possible; false acceptance is not.

## New regression coverage

`tests/test_t306_ttm_identity_digest.py` covers:

- genuine positive control;
- same-value selected concept substitution;
- simultaneous selected + requested concept substitution;
- different-value concept substitution with a matching instance fact;
- concept not allowed for the composition metric;
- dimension substitution with a matching dimensioned instance fact;
- taxonomy substitution;
- requested-unit substitution;
- missing and malformed concept identity;
- malformed dimension identity;
- missing, empty and malformed source digest;
- observation and constituent digest mismatch;
- all selected records forged to one digest;
- production builder missing/invalid digest;
- valid production digest binding;
- requirement-state source mutation;
- real Pipeline positive, concept, dimension, source-omission and
  source-mutation controls;
- exact Decimal negative/zero/equality boundaries.

## Validation

- T306 tests: **27 passed**
- T304 tests: **24 passed**
- T304 + T306: **51 passed**
- Focused TTM/SEC/Pipeline/Tier-2/SOTP/Reverse-DCF selection:
  **613 passed, 2 skipped**
- Full top-level suite: **5060 passed, 21 skipped**
- Audit suite: **1690 passed, 3 skipped**
- Ruff on changed files: **All checks passed**
- `git diff --check`: clean

## Real Pipeline controls

- Genuine positive control: real report rendered.
- Concept substitution: refusal, no report.
- Dimension substitution: refusal, no report.
- Source-digest omission: refusal, no report.
- Source-digest mutation after pre-verification: requirement mutation refusal,
  no report.
- No numeric TTM, Reverse DCF, implied expectation, FCF CAGR anchor or GVA
  value survives a failed fact qualification.

## Remaining limitations

T306 still does not authenticate SEC origin, provide an external trust anchor,
resist same-process malicious code, or resolve F-2. T307 must independently
review these changes before any closure or M5 work.
