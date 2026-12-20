# T174 Progress — Conservative SEC D&A Concept Disambiguation

## Status
**COMPLETE — FIXED (CONSERVATIVE D&A SELECTION).** No merge/PR/deploy.

## What changed
- `analysis/sec_concept_mapping_composer.py` (only source change):
  - `_DA_COMBINED_CONCEPTS` / `_DA_COMPONENT_CONCEPTS` tiers.
  - `_select_depreciation_amortization(items)`: combined-preferred; component never substituted/summed;
    only-component → refuse `COMBINED_DA_MISSING`; conflicting combined → `AMBIGUOUS_SELECTION` (fail closed).
  - Dispatch routes D&A to the new selector; all other metrics unchanged.
- `tests/test_t174_da_concept_disambiguation.py` (new, 11 offline tests).
- Docs: this file + `T174_DA_CONCEPT_DISAMBIGUATION.md`.

## Root cause
`_select_non_debt` refused any period with two distinct values across the whole D&A candidate set
(combined 13.423B + pure `Depreciation` 8.7B) → `AMBIGUOUS_SELECTION` → `MISSING_MATERIAL`.

## Before → after (live read-only probe, AAPL)
- D&A: not selected → **selected 13,423,000,000** (accn 0000320193-26-000026).
- Ingestion: `INCOMPLETE_ANNUAL_FACTS` → **`RECONCILIATION_REFUSED`** (`ANNUAL_NOT_RECONCILED`,
  `DEBT_SELECTION_REFUSED`).
- Bridge: `NOT_RECONCILED` (still). Qualification: **UNQUALIFIED** (no signer; annual-only).
- Pure `Depreciation` excluded and not summed (13.423B, not 22.123B).

## Tests (actual counts)
- T174 focused: 11 passed.
- Focused regression: 296 passed.
- Full suite: top-level 3896/21, stress 183/1, audit 1673/3 → **5752 passed / 25 skipped**.
- Ruff E4,E7,E9,F: All checks passed.

## Protected hashes (unchanged)
c3ed1aa0 cf50fa75 2a36c253 375cf515 70865b50 1adc6f94.

## Next blocker (out of scope)
Debt family selection (`DEBT_SELECTION_REFUSED`). Then: no production signer; annual-only evidence; raw
filing document not retrieved; SEC authenticity not established.
