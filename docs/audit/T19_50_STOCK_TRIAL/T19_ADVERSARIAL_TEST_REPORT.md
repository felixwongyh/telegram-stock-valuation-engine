# T19 — ADVERSARIAL AND NEGATIVE TEST REPORT

## Method

Baseline: frozen `MSFT` snapshot (`20261123`), loaded through the production
provider → normalizer → validator → classifier. Each case deep-copies the
baseline, applies **exactly one** mutation, and runs the production
`ReverseDCFModel().run(..., valuation_cutoff=2026-11-24T00:00:00Z)` public API.
A fresh model instance is used per case; the baseline is re-run after all cases to
prove no state contamination.

Reproduce with:

```bash
cd /tmp/t19_merged
T19_REPO=/tmp/t19_merged T19_OUT=.../docs/audit/T19_50_STOCK_TRIAL \
PYTHONPATH=. python .../docs/audit/T19_50_STOCK_TRIAL/run_adversarial.py
```

Raw results: `T19_ADVERSARIAL_RESULTS.csv` / `.json`.

## Results

| Case | Expected | Observed status | PPS | False Solved? | Assessment |
|---|---|---|---:|---|---|
| baseline | solved_ok | Solved | 484.52 | no | control |
| missing_ttm | not_solved | Insufficient Data | — | no | PASS |
| missing_market | not_solved | **AttributeError** | — | no | FAIL (unexpected exception) |
| missing_price | not_solved | Insufficient Data | — | no | PASS |
| zero_shares | not_solved | **Solved** | 484.52 | **YES** | **P0** |
| zero_revenue | not_solved | Insufficient Data | — | no | PASS |
| negative_fcf | not_solved | **Solved** | 484.52 | **YES** | **P0** |
| heavy_capex | not_solved | **Solved** | 484.52 | **YES** | **P0** |
| stale_price | blocked | Price Basis Unverified | — | no | PASS |
| future_price | blocked | Price Basis Unverified | — | no | PASS |
| hostile_price_tz | blocked | Price Basis Unverified | — | no | PASS |
| invalid_cutoff (naive) | blocked | CutoffError | — | no | PASS |
| currency_mismatch (EUR vs USD) | quality_demoted | **Solved** | 484.52 | **YES** | **P0** |
| missing_history | not_solved | **Solved** | 484.52 | **YES** | **P1** |
| missing_operating_income | not_solved | Insufficient Data | — | no | PASS |
| abnormal_margin (OI = 5× revenue) | not_solved | **Solved** | 484.52 | **YES** | **P0/P1** |
| provenance_mutation | evidence_blocked | **Solved** | 484.52 | **YES** | **P1** |

Hostile serialization seam (A13 collector helpers):

- `_serialize_price_timestamp(hostile isoformat)` → `(None, True)`.
- `_capture_price_timestamp(hostile property)` → `(None, True)`.
- No state contamination: `True` (baseline status/PPS unchanged after all cases).

## Confirmed adversarial failures

### P0 — zero market shares still Solved

`market.shares_outstanding = 0` produced `Solved` with PPS 484.52. The model’s
per-share denominator is the TTM statement share count, not the market share
count; the price-basis gate treats invalid price/shares as
`UNVERIFIABLE`/`PRICE_OR_SHARES_INVALID` with `blocks_per_share=false`. The
`solved_eligibility` condition 1 checks the model’s TTM shares, so it passes.
A zero/invalid market denominator must not yield a usable per-share Solved.

### P0 — negative FCF still Solved

Setting `ttm.free_cash_flow = -|TTM FCF|` produced `Solved`. The model records
`fcf_base_quality.reason = negative_base_fcf` and a `DATA_QUALITY_WARNING`, but
`solved_eligibility.passed = true` because condition 5 receives only
`mixed_currencies`. This reproduces the stock-level DUK/GOOGL/ORCL P0.

### P0 — heavy capex still Solved

Setting `capex = 0.90 × OCF` produced `Solved` with
`fcf_base_quality.reason = heavy_capex`; the gate again passed. This reproduces
the META P0.

### P0 — currency mismatch still Solved

`market.currency = EUR` while the TTM statement is USD produced `Solved` with
PPS 484.52. The validator did not set `mixed_currencies`, and the model’s
`solved_eligibility` condition 5 only reads that flag. Invalid currency must not
produce a usable per-share Solved.

### P0/P1 — abnormal margin still Solved

`operating_income = 5 × revenue` produced `Solved`. The model does not reject an
economically impossible operating margin; the forecast path inherits it. This is
a data-integrity failure.

### P1 — missing historical evidence still Solved

Removing all annual statements (`annual_income`, `annual_cashflow`,
`annual_balance_sheet`) produced `Solved`. The forecast path uses TTM data and
does not require historical consistency; the production result has no
`qualification_context`, so the missing history is not blocked.

### P1 — provenance mutation still Solved

Mutating `ttm.raw_fields["source_sha256"]` / `source_evidence_id` produced
`Solved`. The production Reverse DCF does not consume provenance or the M1–M4
evidence gate; every Solved result records
`evidence_qualification = UNAVAILABLE_NO_EVIDENCE`. A provenance conflict cannot
be represented or blocked at this boundary.

### P1/P2 — missing market raises AttributeError

`data.market = None` caused `AttributeError: 'NoneType' object has no attribute
'current_price'` from the direct model API. The production `ModelRouter` catches
model exceptions and returns `INFEASIBLE`, so the router path is fail-closed, but
the direct model API is not. A missing market should return
`INSUFFICIENT_DATA`, not an unexpected `AttributeError`.

## Passing controls

- Missing TTM / missing price / zero revenue / missing operating income →
  `Insufficient Data`; no per-share Solved.
- Stale price, future price, hostile timezone → `Price Basis Unverified`, PPS
  withheld; no Solved.
- Naive invalid cutoff → `CutoffError`; no valuation.
- Hostile serialization → `(None, True)`; no crash.
- Baseline before/after → identical; no state contamination.

## Root causes

1. `models/solved_eligibility.py` condition 5 (`no_blocking_data_quality`) is
   passed only `data.quality.mixed_currencies`; it does not receive
   `fcf_base_quality`, `growth_band_verdict=DATA_QUALITY_WARNING`,
   `projection_fcf_caliber_mismatch`, `wacc_clamped`, `terminal_fcf_negative`, or
   `terminal_value_inflated`.
2. `_SOLVING_VERDICTS` includes `DATA_QUALITY_WARNING`, so condition 10 treats a
   data-quality-warning record as a valid solved root.
3. The price-basis gate treats invalid price/shares as `UNVERIFIABLE`
   (non-blocking) and the model’s denominator is the TTM share count, not the
   market share count; zero market shares do not block.
4. Currency mismatch between market and statements is not detected by the
   validator’s `mixed_currencies` flag in this mutation.
5. The production path never supplies `qualification_context`; the M1–M4
   evidence/provenance gate is absent.
6. Missing market raises `AttributeError` in the direct model API.
7. Missing annual history and abnormal operating margins are not required/rejected.

## Remediation proposals (not implemented in this validation)

- Expand `data_quality_blocking` to include negative/heavy-capex FCF,
  `DATA_QUALITY_WARNING`, projection-caliber mismatch, WACC clamp, terminal FCF
  suppression, and terminal-value inflation.
- Remove `DATA_QUALITY_WARNING` from the “solving verdicts” accepted by condition
  10, or require condition 5 to pass for it.
- Treat price-basis `UNVERIFIABLE` as non-qualifying for per-share Solved; at
  minimum, do not call such a result fully qualified. Bind the model share count
  to the market snapshot and block zero/invalid market shares.
- Detect market-vs-statement currency mismatch and set `mixed_currencies`.
- Return `INSUFFICIENT_DATA` for missing market/statements instead of raising.
- Require historical evidence for the forecast, and reject abnormal margins.
- Require a valid M1–M4 `qualification_context` for `Solved`, or demote to
  `APPROXIMATE`/`DATA_QUALITY_WARNING`.
- Add regression tests for every case above.

No production source or existing test was modified.
