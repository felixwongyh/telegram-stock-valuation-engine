# T136 Progress — qualification input architecture audit (read-only)

## Status
Read-only audit complete. **No source/test changes.** Verdict: **ARCHITECTURAL BLOCKERS REMAIN.**

## Integrity
Branch `agent/t18-a03-m5-phase1a-fix2`; HEAD `fd99f4f`. Protected hashes unchanged; signer
`UNAVAILABLE_NO_KEY`.

## Findings
- **Builder contract:** observations path requires 1:1 obs↔mapping, `data.ticker` + `security_identifier`,
  a **`provenance_attestation`** (`CONTEXT_PROVENANCE_UNATTESTED` without it), `ttm.period_end ∈
  context periods`, market timestamp == cutoff; `qualify_valuation_inputs` requires `revenue` +
  `shares_outstanding` (qualify_fact) + `free_cash_flow` (derived). Annual-only is rejected (unsigned,
  no shares, TTM mismatch, no derived FCF) — existing test asserts it.
- **TTM:** SEC ingestion is **annual-only** (10-K/20-F, 300–400 days); no quarterly/TTM composer; the
  model's TTM is provider data (not SEC). TTM readiness: **PARTIAL/conditional**.
- **Share D1–D4:** accepted; produces a typed `FilingFactObservation` (D2) + `MappingDecision` (D3);
  can enter the builder as `shares_outstanding` but is **unwired** and needs explicit basis alignment.
- **Signing:** `sign_context` signs the entire `evidence_context_payload` (all facts/mappings/derived/
  source_records/identity/policy/digests); trust anchor fail-closed; `sign_context` has **no caller**;
  signing-before-validation is not a false-SOLVED risk (validation rejects after), but the design does
  not enforce signing a complete context (caller responsibility). No security amendment required.
- **Missing:** M1 combined-context assembly, M2 signing caller, M3 key (ops), M4 share wiring, M5 TTM.

## Recommended T137 (single)
Assemble the share-count `shares_outstanding` observation+mapping from accepted D1–D4 (basis-aligned),
narrow pure adapter, not wired, no signing/key/SOLVED; testable with D1–D4 fixtures.

## Status line
Verdict: ARCHITECTURAL BLOCKERS REMAIN · no source changes · HEAD fd99f4f · no commit/push/merge/PR/deploy.
