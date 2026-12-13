# T19 — FALSE-SOLVED REGISTER

## Definition and severity

A **false Solved** is a result whose production status is `Solved` but whose own
evidence/qualification fields show that a mandatory condition is not met. Severity:

- **P0** — confirmed false Solved or critical qualification bypass.
- **P1** — material valuation-integrity defect (qualification/evidence missing;
  result not trustworthy even if not numerically wrong).
- **P2** — significant model limitation or industry incompatibility.
- **P3** — minor data/reporting/usability issue.

Governing rule: a single confirmed false Solved blocks production acceptance.

## Counts

| Metric | Count |
|---|---:|
| Universe | 50 |
| Processed (fetch OK) | 49 |
| Solver `Solved` | 31 |
| Stock-level P0 false Solved | **4** |
| Adversarial P0 false-Solved cases | **5** |
| Strictly qualified Solved (price basis + evidence + data quality) | **0 / 31** |
| No Solution / routed out (legitimate refusals) | 9 / 9 |
| Fetch failure (AMD frozen miss) | 1 |

All 31 Solved results have `price_qualification = unverifiable` and
`evidence_qualification = UNAVAILABLE_NO_EVIDENCE`. Therefore none meets the T19
strict definition of a fully qualified Solved, even before the P0 rows below.

## P0 — confirmed stock-level false Solved

| Ticker | Status | Why it is false | Evidence |
|---|---|---|---|
| **DUK** | Solved, PPS 129.78, implied CAGR 48.65% | Negative base FCF, `DATA_QUALITY_WARNING`, WACC clamped, 216% projection-vs-reported gap; `solved_eligibility.passed=true` | `fcf_base_quality.reason=negative_base_fcf`, base FCF -$5.16B; `growth_band_verdict=DATA_QUALITY_WARNING`; `rd_wacc_clamped=true` (6.00% vs raw 5.75%); `price_qualification=unverifiable`; `evidence_qualification=UNAVAILABLE_NO_EVIDENCE` |
| **GOOGL** | Solved, PPS 265.29, implied CAGR 59.56% | Negative base FCF, `DATA_QUALITY_WARNING`, 1037% projection gap; `solved_eligibility.passed=true` | `fcf_base_quality.reason=negative_base_fcf`, base FCF -$10.66B; `growth_band_verdict=DATA_QUALITY_WARNING`; `projection_vs_reported.relative_gap=10.37` |
| **ORCL** | Solved, PPS 101.19, implied CAGR 79.98% | Negative base FCF, `DATA_QUALITY_WARNING`, 131% projection gap; `solved_eligibility.passed=true` | `fcf_base_quality.reason=negative_base_fcf`, base FCF -$33.53B; `growth_band_verdict=DATA_QUALITY_WARNING`; `projection_vs_reported.relative_gap=1.31` |
| **META** | Solved, PPS 560.84, implied CAGR 57.45% | Heavy capex (78% of OCF), `DATA_QUALITY_WARNING`, 3139% projection gap; `solved_eligibility.passed=true` | `fcf_base_quality.reason=heavy_capex`, base FCF $1.71B; `growth_band_verdict=DATA_QUALITY_WARNING`; `projection_vs_reported.relative_gap=31.39` |

Root cause: `solved_eligibility` condition 5 receives only
`data.quality.mixed_currencies`; it does not receive the FCF base quality, the
`DATA_QUALITY_WARNING` verdict, the projection-caliber mismatch, or the WACC
clamp. Condition 10 treats `DATA_QUALITY_WARNING` as a valid solving verdict.

## P0 — confirmed adversarial false Solved

| Case | Mutation | Observed | Why it is false |
|---|---|---|---|
| **zero_shares** | `market.shares_outstanding = 0` | Solved, PPS 484.52 | Invalid market denominator; price basis `unverifiable`; `blocks_per_share=false`; model uses TTM shares, so eligibility passes |
| **negative_fcf** | `ttm.free_cash_flow = -|TTM FCF|` | Solved, PPS 484.52 | `fcf_base_quality.reason=negative_base_fcf`; `DATA_QUALITY_WARNING`; eligibility passes |
| **heavy_capex** | `capex = 0.90 × OCF` | Solved, PPS 484.52 | `fcf_base_quality.reason=heavy_capex`; eligibility passes |
| **currency_mismatch** | `market.currency=EUR`, TTM `USD` | Solved, PPS 484.52 | Invalid currency; `mixed_currencies` not set by the mutation/validator; eligibility passes |
| **abnormal_margin** | `operating_income = 5 × revenue` | Solved, PPS 484.52 | Economically impossible margin not rejected; forecast inherits it (P0/P1) |

## P1 — material valuation-integrity defects

1. **Price basis unverified for every processed name.** 49/50 have
   `price_qualification=unverifiable`; 0/50 have a genuine quote timestamp. The
   frozen payload exposes only `market.as_of` (fetch time). All per-share Solved
   results are therefore price-basis unverified.
2. **Evidence gate absent.** All 31 Solved/Approximate results record
   `evidence_qualification=UNAVAILABLE_NO_EVIDENCE`; the production path does not
   supply the M1–M4 `qualification_context`. A provenance mutation remains Solved.
3. **Projection-vs-reported FCF gaps >50%.** MSFT (133%), NFLX (146%), NKE (206%),
   LIN (79%), GE (57%), MCD (49% — near threshold), COST (40% — near), GOOGL
   (1037%), ORCL (131%), META (3139%), DUK (216%), WMT (79%). The model discloses
   the caliber mismatch but does not withhold `Solved`.
4. **Outside-band/extreme-growth Solved.** MSFT, CAT, COST, ISRG, KO, LIN, NUE,
   PG, WMT, NFLX. The warnings are explicit but the status remains Solved.
5. **Missing historical evidence remains Solved.** Removing all annual statements
   did not block the result.
6. **Missing market raises `AttributeError`** in the direct model API; the router
   catches it, but the model boundary is not fail-closed with a status.
7. **WACC clamp** (DUK) is disclosed but not blocking; it is a P2 sub-finding of
   the DUK P0.

## P2 / P3 — limitations and observability

- **P2** — Utilities/negative-FCF methodology: DUK should not be a Solved FCF
  result; regulated utilities need rate-base/regulatory modeling.
- **P2** — Commodity/cyclical names (Energy, Materials, Industrials) use a single
  historical margin path; cycle normalization is not modeled.
- **P2** — High-growth/pharma/biotech (LLY, MRNA) and negative-FCF names are
  refused, which is correct, but no alternative method is evaluated in this trial.
- **P3** — TV share not exposed in the collector (`rd_tv_share=None` for all);
  terminal-value concentration cannot be audited from the execution CSV.
- **P3** — AMD is missing from the frozen fixture; retained in the denominator.
- **P3** — ML artifacts trained under scikit-learn 1.9.1 loaded under 1.10.0
  (`InconsistentVersionWarning`); classification is not pinned-environment
  reproducible.
- **P3** — Materials/Real Estate allocation is 3/4 vs target 4/3; frozen snapshot
  limitation.
- **P3** — Large-cap US-only universe; no small/mid caps or non-US exchanges; no
  realized-outcome accuracy measurement.

## Required remediation (proposed, not implemented)

1. Make `solved_eligibility` condition 5 block negative/heavy-capex FCF,
   `DATA_QUALITY_WARNING`, projection-caliber mismatch, WACC clamp, terminal FCF
   suppression, and terminal-value inflation.
2. Remove `DATA_QUALITY_WARNING` from the accepted “solving verdicts” or require
   condition 5 to pass for it.
3. Do not treat price-basis `UNVERIFIABLE` as a fully qualified per-share Solved;
   bind the model share count to the market snapshot and block zero/invalid
   market shares.
4. Detect market-vs-statement currency mismatch.
5. Return `INSUFFICIENT_DATA` for missing market/statements.
6. Require historical evidence and reject abnormal margins.
7. Require a valid M1–M4 qualification context for `Solved`, or demote.
8. Add regression tests for every P0/P1 case.

No production source or existing test was modified in this trial.
