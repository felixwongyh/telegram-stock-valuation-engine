# T210 Progress — Narrow Production Submissions Integration

## Status
**FIXED.** Real pilot enables Tier-1 Submissions binding via the same controlled client; fail-closed; Tier-1 only; no
QUALIFIED/SOLVED.

## Baseline
Branch `agent/t18-a03-m5-phase1a-fix2`; HEAD `f3ee89d99a20f62fd8d04642285d96608cf19ebb` (parent `3942cb2…`).

## Changes
- `analysis/sec_evidence_ingestion.py`: new `verify_submissions: bool = False`; real-client guard
  (`SUBMISSIONS_VERIFICATION_REQUIRES_REAL_CLIENT`); `bind_observations` on the cutoff-filtered observation set (before
  composition, same client); failure → `SUBMISSIONS_BINDING_FAILED` (no provenance); `submissions_binding` attached on
  every attempted binding and threaded into NO_ANNUAL/INCOMPLETE/RECONCILIATION_REFUSED/EVIDENCE_READY results.
- `analysis/sec_evidence_pilot.py`: real default ingestion passes `verify_submissions=True` (never env/request
  controlled); injected test functions keep their signature; test-seam guard unchanged.
- `tests/test_t169_sec_evidence_pilot.py`: routing fake transport now also serves the Submissions endpoint (necessary to
  preserve pilot regression coverage under the new verification).
- `tests/test_t210_submissions_production_wiring.py`: new 20-test integration suite (real `SecEdgarClient` construction
  path + routing fake transport; companyfacts + submissions + shards).

## Call path
pilot → `ingest_sec_evidence(..., verify_submissions=True, client=None)` → companyfacts → extract → cutoff → binder
(submissions + relevant shards) → composition → reconciliation → `EVIDENCE_READY_UNQUALIFIED`.

## Fail-closed
Submissions/parse/binding failure → `SUBMISSIONS_BINDING_FAILED`; no provenance; no EVIDENCE_READY; `submissions_binding`
attached (failure result). Fake client + verify → `SOURCE_NOT_INDEPENDENT`.

## Results
- T210: 20 passed. Focused set: 397 passed.
- Full suite: 4194/21 + 183/1 + 1673/3 → **6050 passed / 25 skipped, 0 failed**; Ruff clean.

## Boundaries preserved
T64 default-off isolation; signer `UNAVAILABLE_NO_KEY`; `qualified` always False; Tier-1 metadata association only; no
Tier-2 verification; no production signer; no QUALIFIED/SOLVED.
