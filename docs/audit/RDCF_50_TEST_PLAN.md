# RDCF-50 — TEST PLAN

Status: COMPLETE
Campaign: 50-stock real-world Reverse DCF validation
Branch: `agent/t18-a03-m5-phase1a-fix2`
HEAD: `0ffbb734cab70e0a1365a4e651bc723244e5fbff`
Production changes: NONE

## 1. Objective

Determine whether the existing Reverse DCF application is useful and reliable for a
personal single-user owner across 11 GICS sectors. This is a functional validation,
not an enterprise architecture review.

## 2. Baseline

- Repository: `felixwongyh/telegram-stock-valuation-engine`
- Entry point: `main.py demo_fast <ticker>` → `ValuationPipeline.run()`
- Provider: `data.providers.YahooFinanceProvider`
- Normalization: `FinancialNormalizer.normalize_all()`
- Validation: `DataValidator.validate()`
- Classifier: `MLHybridClassifier` (rule fallback if LightGBM absent)
- Reverse DCF: `models.reverse_dcf.ReverseDCFModel`
- Existing tests: `tests/test_reverse_dcf.py` (60 tests), full `tests/` suite.

## 3. Universe

50 tickers across 11 GICS sectors:

Information Technology (8): AAPL, MSFT, NVDA, AVGO, ORCL, CRM, AMD, ADBE.
Healthcare (7): LLY, JNJ, ABBV, MRK, UNH, ABT, ISRG.
Financials (6): JPM, BAC, GS, MS, V, MA.
Consumer Discretionary (5): AMZN, TSLA, HD, MCD, NKE.
Consumer Staples (4): PG, KO, PEP, COST.
Industrials (5): CAT, GE, HON, UPS, RTX.
Energy (4): XOM, CVX, COP, SLB.
Materials (3): LIN, APD, NEM.
Utilities (2): NEE, DUK.
Real Estate (3): PLD, AMT, O.
Communication Services (3): GOOGL, META, NFLX.

## 4. Method

1. Retrieve each ticker through the application's existing Yahoo provider.
2. Normalize and validate using the application's existing normalizer/validator.
3. Run the existing Reverse DCF model with the application's classifier.
4. Capture status, implied revenue CAGR, implied FCF CAGR, WACC, terminal growth,
   base FCF, target EV, bounds, solver residual, warnings and data quality.
5. Test the actual user-facing workflow with `main.py demo_fast` on representative
   tickers (AAPL, MSFT, JPM, PLD).
6. Re-run existing tests:
   - `python -m pytest tests/test_reverse_dcf.py -q`
   - `python -m pytest -q`
7. Independently compare solved implied growth against a separate flat-FCF
   Gordon model using reported SBC-normalized FCF, with the same WACC, terminal
   growth and horizon. This is a sanity comparison, not an identity check.

## 5. Data-source finding during Phase 2

The live provider returned `revenue = None` for all 50 tickers. Raw Yahoo
timeseries shows `annualTotalRevenue` has no values, while
`annualOperatingRevenue` / `quarterlyOperatingRevenue` are populated. The
application requests `TotalRevenue`, so the field is absent.

To separate the provider defect from engine behavior, the campaign ran two layers:

- **Layer A — live application workflow:** provider data as-is. Result: TTM revenue
  N/A and Reverse DCF unavailable in user-facing reports.
- **Layer B — engine-level validation:** missing revenue only was filled from
  yfinance `Operating Revenue` (same Yahoo underlying data), clearly recorded in
  each result's `repair_notes`. No other field was changed.

Layer B is not a production fix and does not make Layer A pass.

## 6. Classification rules

- PASS — solved, suitable industry, finite outputs, terminal growth < WACC.
- PASS WITH WARNING — solved with caveats, or honest no-solution with a named reason.
- NOT APPLICABLE — not routed to Reverse DCF (banks, payment networks, REITs).
- FAIL — calculation/data error that produces a wrong result.
- BLOCKED — infrastructure/provider prevents meaningful validation.

## 7. Known environment limitations

- Telegram credentials were not available; Telegram delivery was not tested.
- LightGBM was not installed; classification used the rule fallback. This does not
  change the Reverse DCF formula, but may reduce classification quality.
- Full pytest had 2 failures and 1 error in test-environment isolation modules
  (`tests/test_c_f2_env_isolation.py`, `scripts/test_phase1_refactoring.py`).
  These are reported separately and are not counted as Reverse DCF defects.

## 8. Reproduction artifacts

- `docs/audit/RDCF_50_MASTER_RESULTS.csv`
- `docs/audit/RDCF_50_MASTER_RESULTS.json`
- `docs/audit/RDCF_50_MASTER_RESULTS.md`
