# T314 — Atomic F-2/F-3 Remediation

## Verdict: PARTIAL

F-2 public production authorization is removed. F-3 Gate-time source re-derivation is
implemented through the trusted `data.filing_facts.extract_facts` extractor and the
trusted `analysis.sec_ttm_composition.compose_ttm` composer.

Formal F-2/F-3 closure still requires an independent Role-B audit. Production
readiness remains BLOCKED and M5 must not start.

## Baseline

- Branch: `agent/t18-a03-m5-phase1a-fix2`
- Initial HEAD / remote: `9c579e05664dc75bb8f90a62ec7fc8d510c040b9`
- Tracked worktree: clean
- Untracked files: 61 preserved

## F-2 removal inventory

Removed across production code:

- `analysis/ttm_production_identity.py`: public `allow_test_capability`.
- `analysis/sec_evidence_gate.py`: both Gate signatures and forwarding calls.
- `analysis/expectation.py`: analyzer parameters and forwarding.
- `models/reverse_dcf.py`: kwargs extraction and forwarding.
- `models/router.py`: parameter and `model_kwargs` forwarding.
- `telegram_bot/telegram_bot.py`: Pipeline/report-builder parameters and forwarding.

A defensive `TypeError` guard remains in `ReverseDCFModel.calculate` so the removed
keyword cannot be silently ignored. It is not an authorization path.

No environment flag, global switch, public boolean/string/sentinel, or production
test opt-in exists.

### Test authorization architecture

Production capabilities remain bound to `ProductionIssuanceContext` (nonce,
acquisition token, acquirer identity, request identity). Test-only capabilities are
accepted only when the Gate receives a context whose `test_only` field is true.

The five migrated source files attach a test-only context through test fixtures:

- `tests/test_t281_requirement_mutation_guard.py`
- `tests/test_t304_ttm_fact_verification.py`
- `tests/test_t306_ttm_identity_digest.py`
- `tests/test_t308_ttm_capability_source.py`
- `tests/test_t310_issuance_boundary.py`
- `tests/test_t312_issuance_context.py`

Limitation: this is test isolation, not an external trust boundary. A same-process
caller that imports private symbols can construct an object with `test_only=True`.
The production Pipeline creates a production context and never sets this flag.

## F-3 source re-derivation

At Gate time, production capabilities now:

1. Verify exact source bytes and digest.
2. Parse the retained Company Facts JSON.
3. Call the trusted `extract_facts(payload, source_evidence_id=..., source_sha256=..., expected_cik=..., policy=CONSERVATIVE_NEXT_UTC_DAY)`.
4. Build the extracted observation identity set.
5. Reject duplicate extracted facts as `TTM_SOURCE_AMBIGUOUS_FACT`.
6. Compare each selected observation against the extracted set using nine fields:
   CIK, accession, concept, unit, dimensions, period start, period end, value,
   source digest.
7. Re-run trusted `compose_ttm` with the composition metric and cutoff and compare
   the recomposed TTM value with the selected composition value.

Refusal codes:

- `TTM_SOURCE_OBSERVATION_MISMATCH`
- `TTM_SOURCE_AMBIGUOUS_FACT`
- `TTM_SOURCE_BYTES_INVALID` (malformed)
- `TTM_SOURCE_FACTS_MISSING` (no facts)
- `TTM_SOURCE_BYTES_MISMATCH` (digest/bytes)

All refusals suppress numeric TTM and downstream valuation output.

Limitation: the Gate recomposes the TTM value but does not compare the full
recomposed constituent tuple object-for-object against the selected constituent
tuple; the selected observations themselves are independently matched by all nine
fields.

## Tests

```text
T304 + T306 + T308 + T310 + T312 + T314: 114 passed
Focused production/SEC/pipeline suites: 155 passed
Full top-level suite: 5123 passed, 21 skipped
Audit suite: 1690 passed, 3 skipped
Ruff changed Python files: All checks passed
git diff --check: clean
```

T314 adds:

- `tests/test_t314_f2_removed.py`: signature removal, direct/kwargs/Router/Pipeline
  removed-keyword rejection, and test-only capability refusal under a production
  context with no numeric Reverse DCF value.
- `tests/test_t314_f3_rederivation.py`: valid production-shaped control plus
  value, concept, accession, CIK, unit, dimensions, period start/end, source digest,
  composition, TTM, ambiguous fact, missing fact, malformed source and digest
  mismatch cases.

## Remaining limitations

- F-3 production ingestion was exercised with a production-shaped test capability,
  not a live SEC download. The same Gate code consumes builder-issued capabilities,
  but the live acquisition path is not claimed as tested here.
- F-4 remains out of scope: `_fiscal_progression_ok` is still a boolean predicate,
  not a verified proof object.
- F-6 private context construction remains possible in-process.
- F-8 remains: the process-local signer has no external SEC trust anchor.
- Test isolation is not an external trust boundary.

## Git

- One implementation commit follows this record.
- Do not claim formal F-2/F-3 closure before independent Role-B review.
- Production readiness is BLOCKED.
