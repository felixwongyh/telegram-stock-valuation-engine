# T188 Progress — Original-Filing-Only Balance-Sheet Snapshot

## Status
**COMPLETE — FIXED — ORIGINAL-FILING-ONLY SNAPSHOT ENFORCED.** Committed to `agent/t18-a03-m5-phase1a-fix2`.

## Baseline
Branch `agent/t18-a03-m5-phase1a-fix2`; parent HEAD `c0935af99a9c94a9465373562eb1cac335922b3a`; protected hashes
unchanged.

## Implementation
- `analysis/metric_reconciliation.py`:
  - New status `FILING_ROLE_NOT_ORIGINAL`.
  - `MetricObservation.amendment_role: Optional[str] = None` (typed; propagated, never defaulted to ORIGINAL).
  - `observation_from_fact` populates `amendment_role` via `_amendment_role_value(prov)` (reads
    `SecProvenance.amendment_role`).
  - `_original_filing_role` reuses `classify_form` (uppercased) and refuses AMENDMENT/UNKNOWN/missing/contradictory.
  - `select_balance_sheet_snapshot` enforces ORIGINAL-only on the retained accession after the exact-period check.

## Metadata path
`SecProvenance.amendment_role` (`classify_form`) → `FilingFactObservation.amendment_role` →
`MetricObservation.amendment_role` (via `observation_from_fact`) → `select_balance_sheet_snapshot`.
`MetricObservation.amended` (unreliable for `/A`) is not used.

## Refusal semantics
`FILING_ROLE_NOT_ORIGINAL` for AMENDMENT, UNKNOWN, missing role metadata (blank form + no role), and contradictory
form-vs-role. No inference from a default boolean, accession chronology, or an unclassified non-`/A` string. No
supersession, no newest-accession pick, no merging, no backfill.

## Tests
- New `tests/test_t188_original_filing_only.py`: 18 passed.
- T183/T185 `_mo` fixtures completed with `form="10-K"`/`amendment_role="ORIGINAL"` (assertions unchanged).
- Focused regression: 307 passed.
- Full suite: top-level 4002/21, stress 183/1, audit 1673/3 → **5858 passed / 25 skipped**.
- Ruff E4,E7,E9,F on changed files: All checks passed.

## False-SOLVED
Amendment/unknown/missing/contradictory cannot enter a snapshot; amended cannot replace one metric; cross-accession,
mixed-period, post-cutoff, missing-availability all still refuse; no backfill/supersession; no new SOLVED/QUALIFIED.

## Isolation
T179/T180 target-date, T183 single-accession, T185 exact-period, T174 D&A, T41 debt/cash, T43 overlap, T49 annual
selection, T47/T76/T104 qualification — unchanged and passing. Annual income-statement selection is not gated by the
balance-sheet role rule.

## Remaining blockers
Amendment lineage/supersession (not implemented; amended periods refused); production `balance_sheet:` producer; SEC
authenticity/signing. No merge/PR/deploy/signing.

## Repo
Only T188-authorized files staged; pre-existing untracked T161–T187 docs preserved.
