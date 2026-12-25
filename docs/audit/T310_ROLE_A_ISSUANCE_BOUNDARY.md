# T310 — Production Issuance Boundary and Gate Context

## Verdict: IMPLEMENTED

T310 removes the T309 public capability-issuance path and requires the
Pipeline-owned request context at production Gate calls.

This is implementation work. F-3 TTM remains OPEN pending independent T311
review. Production readiness remains BLOCKED.

## Baseline

- Branch: `agent/t18-a03-m5-phase1a-fix2`
- HEAD before changes: `e267066476e043529eb4cb4eb8f12fe411d849df`
- Tracked worktree: clean
- Existing untracked files: 61 preserved

## Issuance boundary

- `_issue_capability` and `_issue_production_capability` are absent.
- The production builder issues the production capability inline after:
  - exact `SecOutcome.body` bytes;
  - digest verification against those bytes;
  - JSON parsing from those bytes;
  - extraction and TTM composition;
  - fiscal progression evaluation;
  - acquisition-context state.
- The builder issues a **test-only** capability whenever a caller supplies a
  test `client`; test-only capabilities are refused by the production Gate.
- `_issue_test_capability` is explicitly test-only and carries `test_only=True`.
- No module-level production issuer remains.

## Request context

- `enforce_production_sec_evidence` requires `expected_request_identity` for
  production capabilities. Missing context returns
  `TTM_REQUEST_CONTEXT_MISSING`.
- `ReverseDCFModel.calculate` accepts `sec_request_context`; production
  capabilities without it cannot qualify.
- `ModelRouter` and `ValuationPipeline` pass the Pipeline-owned identity to
  pre-verification, the model gate, expectation analysis and final Gate.
- Test-only capabilities require an explicit test opt-in and are never accepted
  by default.

## Fiscal and acquisition binding

- The capability payload binds `fiscal_progression_ok` and a stable acquirer
  state.
- Gate verification compares both against the live requirement.
- Changing the fiscal boolean, replacing the acquirer, or replacing the
  requirement without reissuance fails closed with deterministic codes:
  `TTM_FISCAL_PROOF_MISMATCH`, `TTM_ACQUIRER_MISMATCH`.

## Source bytes

- Production capabilities require non-empty exact source bytes.
- `source_bytes=None` is refused with `TTM_SOURCE_BYTES_MISSING`.
- Source-byte mutation is refused with `TTM_SOURCE_BYTES_MISMATCH`.
- The builder parses the exact bytes it binds; it does not hash a reconstructed
  JSON representation.

## T309 exploit closure

| T309 exploit | T310 result |
|---|---|
| Import `_issue_capability` and mint arbitrary production capability | Symbol removed |
| Import `_issue_production_capability` | Symbol absent |
| Test-only capability at production Gate | `TTM_CAPABILITY_TEST_ONLY` |
| Fake client through production builder | Test-only capability; refused |
| Production capability without request context | `TTM_REQUEST_CONTEXT_MISSING` |
| Fiscal boolean toggle | `TTM_FISCAL_PROOF_MISMATCH` |
| Acquirer replacement | `TTM_ACQUIRER_MISMATCH` |
| Production source bytes `None` | `TTM_SOURCE_BYTES_MISSING` |
| Source-byte mutation | `TTM_SOURCE_BYTES_MISMATCH` |
| Cross-request identity | `TTM_CAPABILITY_REQUEST_MISMATCH` |

## Tests

```text
T310 tests:                         10 passed
T304 + T306 + T308 + T310:          85 passed
Focused T269–T310 selection:        647 passed, 2 skipped
Full top-level suite:               5094 passed, 21 skipped
Audit suite:                        1690 passed, 3 skipped
Ruff on changed Python files:       All checks passed
git diff --check:                   clean
```

## Remaining limitations

- Process-local attestation is not SEC-origin authentication.
- The T267 signer remains process-local; arbitrary same-process code that
  reaches private signer internals is outside the stated trust boundary.
- The test-only opt-in is explicit and is not used by production call sites.
- T310 does not close F-3; T311 must independently reproduce the T309 exploits.
