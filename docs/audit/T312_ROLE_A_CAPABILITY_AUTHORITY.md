# T312 — Capability Authority and Source/Proof Binding

## Verdict: PARTIAL

T312 closes the T311 private-signer exploit by binding production capabilities to a
Pipeline-owned issuance nonce and acquisition identity. It does not claim that
every T311 finding is fully closed. The remaining direct test-only authorization
path and observation-level source derivation are documented below.

F-3 TTM remains OPEN pending an independent T313 review.

## Baseline

- Branch: `agent/t18-a03-m5-phase1a-fix2`
- HEAD before changes: `be709a72f12d984cc9942cd15ba25fb55576fd73`
- Tracked worktree: clean
- Existing untracked files: 61 preserved

## F-1 — private-signer capability reconstruction

Implemented:

- `ProductionIssuanceContext` carries a per-request nonce and acquisition token.
- The nonce is **not stored in `ProductionTtmCapability`**.
- The capability MAC payload includes the context nonce and acquisition token hash.
- Production Gate verification requires the live context nonce.
- A capability reconstructed from `_payload` + `_sign` + `ProductionTtmCapability`
  without the Pipeline context now fails `TTM_REQUEST_CONTEXT_MISSING`.
- Direct `ReverseDCFModel.calculate` without context returns no numeric value.
- Production source bytes must parse as JSON and contain a non-empty `facts`
  mapping; otherwise `TTM_SOURCE_BYTES_INVALID` or `TTM_SOURCE_FACTS_MISSING`.

Regression: `tests/test_t312_issuance_context.py`
`test_private_signer_without_context_cannot_qualify`.

## F-2 — public test-only authorization

Partially addressed:

- Test-only capabilities require the explicit test flag and are rejected by
  default.
- The real Pipeline with a production issuance context cannot reuse a test-only
  capability: the context request identity differs.
- The real Pipeline test fixtures use a test-only issuance context.

Remaining:

- `allow_test_capability=True` is still a public argument on the direct Gate and
  model APIs. A caller can pass a test-only capability directly with that flag.
- The test-only path is not fully isolated behind a test harness at the direct
  API boundary.

## F-3 — acquirer same-state substitution

Implemented:

- The issuance context carries the authorized acquirer identity (`id(acquirer)`).
- The capability MAC binds the acquirer identity hash/token.
- Gate verification compares the live acquirer identity.
- A same-state but different acquirer now fails closed.

Regression:
`tests/test_t312_issuance_context.py::test_same_state_acquirer_replacement_is_refused`.

## F-4 — fiscal progression proof

Partially implemented:

- Production capabilities must resolve `_fiscal_progression_ok(composition)` at
  Gate time.
- A capability with a missing/invalid proof fails `TTM_FISCAL_PROOF_MISMATCH`.
- The builder only issues production capabilities after `_fiscal_progression_ok`.

Remaining:

- The Gate re-runs the existing composition proof predicate; it does not retain
  and re-evaluate a full independent `FiscalProgressionProof` object with a
  separately authenticated verifier.
- Test-only paths bypass the production fiscal proof predicate by design.

## F-5 — source-byte derivation

Partially implemented:

- Production source bytes must be exact non-empty bytes with a matching digest.
- Production bytes are parsed at Gate time as JSON with a non-empty `facts`
  mapping.
- Arbitrary bytes with a matching digest are refused.

Remaining:

- The Gate does not yet re-extract facts from the bytes and compare every selected
  observation's CIK/accession/concept/unit/dimensions/period/value to the parsed
  payload.
- A structurally valid alternate payload with fabricated observations remains a
  HIGH source-derivation gap.

## F-6 — builder request identity

Implemented:

- `build_production_sec_evidence_requirement` no longer accepts
  `request_identity`.
- The Pipeline creates the issuance context and identity.
- The builder returns no issuance context to the caller.

Remaining:

- The builder still accepts an optional `issuance_context` for the Pipeline. An
  ordinary caller importing private context construction can supply one. This is
  outside the stated ordinary public-API boundary but should be removed or
  guarded in a follow-up.

## F-7 — test capability issuance reachability

Partially addressed:

- `_issue_test_capability` remains importable but issues only `test_only=True`.
- Production Gate rejects test-only capabilities by default.
- The direct test flag remains a public opt-in.

## Production call chain

```text
ValuationPipeline.run()
  → new_production_issuance_context()          # nonce + acquirer token
  → build_production_sec_evidence_requirement(..., issuance_context=context)
      → exact bytes, digest, parse, extract, compose, fiscal proof
      → capability MAC includes context nonce + acquirer identity
  → pre-verification(..., request_context=context)
  → ReverseDCFModel(..., sec_request_context=context)
  → expectation(..., sec_request_context=context)
  → final Gate(..., request_context=context)
  → report
```

The context is Pipeline-local and is not returned by the builder.

## Tests

```text
T312 tests:                         6 passed
T304 + T306 + T308 + T310 + T312:  91 passed
Focused T269–T312 selection:       653 passed, 2 skipped
Full top-level suite:              5100 passed, 21 skipped
Audit suite:                       1690 passed, 3 skipped
Ruff on changed Python files:      All checks passed
git diff --check:                  clean
```

## Remaining trust limitations

- Python same-process code that reaches private module internals is outside the
  stated ordinary-caller boundary.
- The direct test-only flag remains a public opt-in.
- Source observations are not yet re-derived and compared field-by-field at Gate.
- The full fiscal proof object is not re-evaluated independently at Gate.

T312 is implementation work only. A fresh independent Role-B audit is required.
