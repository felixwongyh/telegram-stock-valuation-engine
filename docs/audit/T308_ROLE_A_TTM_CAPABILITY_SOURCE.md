# T308 — TTM Production Capability and Exact Source Bytes

## Verdict: FIXED

T308 adds a production-issued process-local capability that binds the TTM
composition and the exact Company Facts source bytes to the original production
request. It closes the T307 ordinary `dataclasses.replace`, metric substitution,
whole-requirement replacement and self-asserted source-digest attacks on the
production path.

T308 is implementation work only. F-3 TTM is not formally closed until the
independent T309 Role-B audit. Production readiness remains BLOCKED.

## Git baseline

- Branch: `agent/t18-a03-m5-phase1a-fix2`
- Initial HEAD: `399d4f6edb59cea20ec00c6c014e9a6affe6ecb9`
- Initial tracked worktree: clean
- Initial untracked files: 61 preserved

## Trusted production request boundary

The earliest trusted point is `ValuationPipeline.run()` after ticker,
valuation cutoff and Reverse DCF applicability are established. The Pipeline
creates one `ProductionRequestIdentity` for that request and passes it to the
production evidence builder. The identity is retained by the Pipeline and is
not reconstructed from the returned requirement.

The builder is the only production issuance path. It obtains exact Company
Facts bytes from `SecOutcome.body`, parses those same bytes, builds the
composition from the resulting observations, and issues the capability.

## Capability design

`analysis/ttm_production_identity.py` adds:

- `ProductionRequestIdentity(request_id, ticker, cutoff, metric)`
- `ProductionTtmCapability(mac, epoch, request_identity, source_bytes,
  source_sha256)`
- private `_issue_capability(...)`
- `verify_capability(...)`

The capability MAC is issued by the existing T267 process-local HMAC signer.
The canonical payload covers:

- request identity (ID, ticker, cutoff, requested metric);
- composition metric, concept, taxonomy, unit, dimensions, TTM value and
  start/end;
- every constituent role, accession, form, filing date, period, value, unit,
  CIK, concept, taxonomy, dimensions and source digest;
- every selection's requested concept/unit/issuer/period and selected
  observation;
- Company Facts source digest, actual byte digest and byte length.

Verification recomputes the payload from live objects and refuses missing,
non-exact, stale, substituted or mismatched capabilities. A copied MAC cannot
authorize altered composition, metric, selection or source bytes.

## Public construction and replacement resistance

- A public `SecEvidenceRequirement` with selection records but no capability
  fails with `TTM_CAPABILITY_MISSING`.
- `dataclasses.replace` of the composition while retaining the original
  capability fails with `TTM_CAPABILITY_INVALID`.
- Metric/concept substitution with the original capability fails with
  `TTM_CAPABILITY_INVALID`.
- Whole-requirement replacement with a capability issued for another request
  fails with `TTM_CAPABILITY_REQUEST_MISMATCH` (or the Pipeline's
  `SEC_REQUEST_IDENTITY_MISMATCH` if the builder returns a different identity).
- Signer rotation invalidates previously issued capabilities.
- `deepcopy` of a genuine requirement remains valid.
- The Pipeline owns and compares the original request identity at pre-verification
  and final Gate.

## Source-byte binding

The production builder now:

1. requires `SecOutcome.body` exact bytes;
2. rejects missing or empty bytes with `SEC_SOURCE_BYTES_MISSING`;
3. recomputes SHA-256 and rejects mismatch with `SEC_SOURCE_DIGEST_MISMATCH`;
4. parses JSON from those exact bytes, not from a second serialization;
5. binds the bytes and digest into the capability;
6. stores the bytes in the capability.

Gate-time verification recomputes the byte digest and rejects changed bytes,
changed digest, or a requirement digest that disagrees with the capability.
The digest proves byte identity only; it does not prove SEC-origin
authenticity.

## Required adversarial coverage

`tests/test_t308_ttm_capability_source.py` adds 24 cases covering:

- positive capability control;
- alternate metric request;
- public construction without capability;
- whole-requirement replacement with another request;
- composition replacement with original capability;
- metric/concept replacement;
- source byte mutation;
- source digest mutation;
- requirement source digest mutation;
- stale capability after signer rotation;
- genuine deepcopy;
- public composition without capability;
- exact source bytes retained by the builder;
- missing raw bytes and body/digest mismatch;
- forged source digest on all records;
- forged bytes plus forged digest;
- observation source digest mismatch;
- real Pipeline positive control;
- real Pipeline composition replacement;
- real Pipeline source-byte mutation;
- real Pipeline whole-requirement replacement;
- real Pipeline metric substitution;
- exact Decimal contract.

## Validation

```text
T308 tests:                         24 passed
T304 + T306 + T308:                 75 passed
Focused T269–T308 selection:        637 passed, 2 skipped
Full top-level suite:               5084 passed, 21 skipped
Audit suite:                        1690 passed, 3 skipped
Ruff on changed Python files:       All checks passed
git diff --check:                   clean
```

## Remaining trust limitations

- Process-local attestation is not SEC-origin authentication.
- The digest is not an external trust anchor.
- Process restart or signer rotation invalidates capabilities.
- Same-process arbitrary malicious code that reaches private issuer internals is
  outside the stated trust boundary.
- Public API misuse is now prevented on the production Gate; it is not
  equivalent to arbitrary same-process memory corruption.
- F-2 and external trust-anchor verification remain separate unresolved
  workstreams.
- F-3 TTM remains open until T309 independently attempts the T307 attacks.
