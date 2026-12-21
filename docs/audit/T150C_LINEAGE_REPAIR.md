# T150C — Repair T150B False-Accept Lineage Paths

Role A. Narrow, fail-closed amendment to the T149 FCF evidence bundle. **Verdict: ACCEPT.**

> Isolated, synthetic-tested provenance-retention logic. No numerical change, no qualification, no trust
> minting, no production integration.

## Integrity
- Branch `agent/t18-a03-m5-phase1a-fix2`; HEAD `fd99f4f` (unchanged).
- Changed (authorized only): `analysis/fcf_evidence_bundle.py` (`cf50fa75`, was `40d8d084`),
  `tests/test_t149_fcf_evidence_bundle.py` (`1d1e559c`, was `0f818003`).
- Protected unchanged: T139 `375cf515`, T140 `70865b50`, T142/T143 `2a36c253`, T144/T146 `82a2c51a` /
  `cc873c58`, `filing_facts` `b847cdd2`, `sec_evidence_ingestion` `c20f994c`, `valuation_qualification`
  `598730d4`. T150B audit docs present and untouched. No qualification/signing symbols in the module.

## Raw period validation rules
Per component, raw `FilingFactObservation`s are indexed by `period_end` (duplicate `period_end` →
`*_DUPLICATE_SOURCE_PERIOD`). For each normalized quarter (sorted by fiscal year/quarter):
- **Q1** (`reported_standalone`): the current raw's `period_start` must equal the quarter's
  `period_start` (the fiscal-year start) → else `*_Q1_PERIOD_START_MISMATCH`; duration must be a
  sub-annual length (0 < d < 350) → else `*_Q1_DURATION_MISMATCH`; value must equal the raw.
- **Q2/Q3/Q4** (`ytd_difference` / `annual_minus_ytd`): the prior YTD end is **derived exactly** as
  `quarter.period_start − 1 day` (the T139 contract: a derived quarter starts the day after the prior
  YTD end), not "closest earlier". The prior raw must exist (`*_Q{n}_MISSING_PRIOR_SOURCE`), its
  `period_start` must equal the current raw's `period_start` (same fiscal-year start →
  `*_Q{n}_PERIOD_START_MISMATCH`), and Q4 additionally requires a full-year duration (≥ 350) →
  `*_Q4_DURATION_MISMATCH`. Arithmetic is independently recomputed: `quarter.value == cur − prior`.

## Fiscal-year / fiscal-period pairing rules
- The required source set is exactly `{q.period_end}` ∪ `{q.period_start − 1d for derived q}`; any raw
  observation outside it is `*_UNRELATED_SOURCE` (an intervening stub can never be selected, and extra
  observations are rejected).
- Within a fiscal year all YTD raws must share one `period_start` (the FY start); Q1's `period_start`
  is the FY start, next-FY Q1 carries its own FY start. A prior source with a different FY start →
  `*_PRIOR…PERIOD_START_MISMATCH` (same code path).

## P1 / P1b / P2c (T150B findings)
- **P1 — wrong Q1 period_start** → `EBIT_Q1_PERIOD_START_MISMATCH` (refused; previously accepted).
- **P1b — wrong Q2 YTD period_start** → `EBIT_Q2_PERIOD_START_MISMATCH` (refused).
- **P2c — intervening value-preserving stub between Q1 and Q2 YTD** → `EBIT_UNRELATED_SOURCE`
  (refused; the genuine 3-month YTD is selected only at the exact `period_start − 1d`, never the stub).

## Cross-FY behavior
The next-FY Q1 is validated against its own FY evidence (`period_start` = next-FY start); the prior-FY
chain is not applied to it. A cross-FY TTM with a wrong prior-FY start on the Q2 prior →
`*_Q2_PERIOD_START_MISMATCH`; an intervening observation in a cross-FY TTM → `*_UNRELATED_SOURCE`.

## Exact refusal codes
`*_DUPLICATE_SOURCE_PERIOD`, `*_UNRELATED_SOURCE`, `*_Q{n}_MISSING_SOURCE`,
`*_Q{n}_MISSING_PRIOR_SOURCE`, `*_Q{n}_METHOD_MISMATCH`, `*_Q1_PERIOD_START_MISMATCH`,
`*_Q{n}_PERIOD_START_MISMATCH`, `*_Q1_DURATION_MISMATCH`, `*_Q4_DURATION_MISMATCH`,
`*_Q{n}_DURATION_MISMATCH`, `*_Q{n}_ARITHMETIC_MISMATCH` (n ∈ {1,2,3,4}).

## Tests / Ruff
- `tests/test_t149_fcf_evidence_bundle.py` — **38 passed** (incl. P1, P1b, P2c, wrong duration, wrong
  Q3/Q4 pairing, cross-FY wrong prior FY, cross-FY intervening, valid original accepted).
- Focused regression (T149+T144/T146+T142/T143+T139/T140+T137+T61+T93+filing): **210 passed**.
- Full suite: top-level **3780 / 21**, stress **183 / 1**, audit **1673 / 3** → **5636 passed / 25
  skipped / 0 failed**. Ruff `E4,E7,E9,F`: **All checks passed**.

No numerical change (FCF formulas, TTM arithmetic, NWC, T139 untouched); no qualification API change; no
trust minted; no production integration. No commit/push/merge/PR/deploy.
