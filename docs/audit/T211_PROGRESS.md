# T211 Progress — Production-Independent Client for Submissions Verification

## Status
**FIXED.** `verify_submissions=True` accepts only the internally constructed production client (`independent=True`);
caller-injected clients (real or fake) are refused before any fetch.

## Baseline
Branch `agent/t18-a03-m5-phase1a-fix2`; HEAD `e520d739dbaab2939abdf3df073549b1f22f628f`
(parent `f3ee89d99a20f62fd8d04642285d96608cf19ebb`).

## Changes
- `analysis/sec_evidence_ingestion.py`: in the `verify_submissions` guard (after client resolution, before CIK/fetch),
  added `if not independent → SOURCE_NOT_INDEPENDENT` with
  `SUBMISSIONS_VERIFICATION_REQUIRES_PRODUCTION_INDEPENDENCE`. Kept the real-client type check as a secondary guard.
- `tests/test_t210_submissions_production_wiring.py`: replaced the old "caller client returns EVIDENCE_READY" test with
  `test_caller_client_with_verify_is_refused_before_any_fetch` (real client + injected transport refused, no fetch) and
  added `test_generic_fake_client_with_verify_without_real_client_check_refused`.

## Refusal behavior
`SOURCE_NOT_INDEPENDENT`, reason `SUBMISSIONS_VERIFICATION_REQUIRES_PRODUCTION_INDEPENDENCE`, `independent False`,
`provenance None`, `submissions_binding None`, zero transport calls (no Company Facts, no Submissions).

## Production preserved
Pilot still passes `verify_submissions=True` with `client=None` (`independent=True`) → guard passes → binder runs.
Default-off (`verify_submissions=False`) caller clients keep legacy test-seam behavior.

## Results
- T210: 21 passed. T64/T169/T202–T205: 136 passed. Broader focused: 241 passed.
- Full suite: 4195/21 + 183/1 + 1673/3 → **6051 passed / 25 skipped, 0 failed** (one unrelated audit flake failed once,
  passes in isolation/in-file/on re-run). Ruff clean.

## Boundaries preserved
T64 isolation; T66 provenance; `verify_production_provenance`; bridge attestation; T207 binder; T210 pilot wiring;
signer readiness. No financial logic changed.
