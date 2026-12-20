# T147 Progress — FCF→qualification adapter audit (read-only)

## Status
Read-only audit complete. **No source/test changes.** Verdict: **READY WITH REQUIRED UPSTREAM
AMENDMENTS.**

## Findings
- `qualify_derived_fcf` requires a dict of **raw `FilingFactObservation`s** (per component), each
  qualified via `qualify_fact`; one rejected source poisons the metric.
- `FCFResult` retains values + a **union** of accessions + latest availability + CIK/period/unit, but
  **not** the per-component raw facts / concepts / source hashes → cannot feed qualification alone.
- Trust: `FilingFactObservation` is created only by the real SEC parser; `qualify_fact` validates
  provenance fields but does not re-fetch SEC. The adapter must consume genuine facts, never fabricate
  them.

## Required upstream amendments (minimum)
1. Expose raw `FilingFactObservation`s (quarterly + NWC snapshots) from T139/T140 to the adapter (or
   receive them directly from genuine ingestion).
2. Optional: retain per-component concept + accessions on `FCFResult` for cross-check.
3. Production blocker: wire quarterly SEC ingestion + production signer.

## Integration
Implemented+tested (isolated): T139/T140/T142/T143/T144/T146/T137/D1–D4/PIT. Unwired: SEC ingestion→T139,
ΔNWC, FCF→qualify_derived_fcf, context builder. Missing: quarterly SEC ingestion exposing raw facts.
Blocked: production signing key (ops).

## Status line
Read-only · 2 docs added · no source/test change · protected/branch/HEAD unchanged · no
commit/push/merge/PR/deploy.
