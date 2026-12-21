# T148 Progress — TTM evidence retention design audit (read-only)

## Status
Read-only design audit complete. **No source/test changes.** Verdict: **READY WITH REQUIRED
QUALIFICATION API AMENDMENT.**

## Findings
- `qualify_derived_fcf` takes `components: Dict[str, FilingFactObservation]` — **one observation per
  name**; no four-quarter TTM, no YTD-derivation awareness, no arithmetic validation. A derived TTM
  cannot be represented as a single qualified component.
- T139 `NormalizedQuarter` / T140 `TTMAggregate` retain accessions (union) + `calculation_method` /
  `fiscal_quarters` / `derived` flags but **not** the raw `FilingFactObservation`s (only strings).
- T142 `NWCResult` retains union accessions + concepts + availability but not per-snapshot raw facts.
- T144 `FCFResult` retains values + union accessions + latest availability; loses component-level
  provenance.

## Recommendation
- **Option B** (recommended): additive, pure **evidence bundle** carrying genuine raw
  `FilingFactObservation`s + derivation descriptors (quarter←YTD, four-quarter set, NWC snapshots);
  outputs unchanged.
- **Option C** (conceptual, separate task): qualification API amendment to accept derived-TTM evidence
  (group of raw observations + derivation) and validate the derivation — not implemented, not weakened.
- Production blocker: wire quarterly SEC ingestion so raw observations exist; production signer.

## Status line
Read-only · 2 docs added · no source/test change · protected/branch/HEAD unchanged · no
commit/push/merge/PR/deploy.
