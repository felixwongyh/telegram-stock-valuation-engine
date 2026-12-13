# RDCF-50 — DEFECT REGISTER

Status: COMPLETE
Campaign: 50-stock real-world Reverse DCF validation
HEAD: `0ffbb734cab70e0a1365a4e651bc723244e5fbff`
Production changes: NONE

| ID | Severity | Ticker/Component | Evidence | Reproduction | Expected | Actual | Recommended correction |
|---|---|---|---|---|---|---|---|
| D-01 | CRITICAL | `data/providers.py` / Yahoo timeseries | All 50 live records have `ttm.revenue=None`; raw Yahoo returns `annualOperatingRevenue` and `quarterlyOperatingRevenue` but no `annualTotalRevenue` values. | `python main.py demo_fast MSFT`; inspect TTM overview; or call Yahoo timeseries for `annualTotalRevenue` vs `annualOperatingRevenue`. | Revenue populated; Reverse DCF available. | TTM revenue N/A; Reverse DCF unavailable in user-facing reports for 50/50. | Add `OperatingRevenue` fallback to the timeseries mapping; retain `TotalRevenue` for providers that still return it. Verify against all 50. |
| D-02 | CRITICAL | End-to-end workflow | `main.py demo_fast AAPL/MSFT/JPM/PLD` shows `营收 N/A`; AAPL/MSFT/PLD show `Reverse DCF 不可用`; JPM is correctly bank-routed. | Run the four demo commands; inspect lines with `TTM 总览` and `Reverse DCF`. | Reverse DCF executes for eligible companies. | Live workflow cannot run Reverse DCF for any eligible company. | Resolve D-01; add an end-to-end regression test that asserts revenue and Reverse DCF availability for a known ticker. |
| D-03 | HIGH | `reporting/dashboard.py` / `telegram_bot.py` | Report says `Reverse DCF 不可用（缺 operating_income）` for MSFT/PLD even though `operating_income` is populated; actual missing field is revenue. | `python main.py demo_fast MSFT`; compare report reason with `ttm.operating_income`. | Reason names `revenue`. | Reason misattributes the missing field to `operating_income`. | Derive the reason from `quality.missing_fields` / actual model notes, not a hard-coded label. |
| D-04 | HIGH | `models/reverse_dcf.py` / `forecasts/fcf_projection.py` | Projected first-year FCF vs reported SBC-normalized FCF: MSFT +144%, HON +324%, APD −570%, GOOGL +984%, META +3289%. | Inspect `breakdown["projection_vs_reported_fcf"]` and notes for these tickers. | Implied growth should be clearly tied to the projection caliber or suppressed when the gap is extreme. | Solver returns “Solved” with large implied growth despite the caliber gap; warning exists but headline remains. | Add a hard guard/status (e.g. `CALIBER_MISMATCH`) when projection/reporting FCF gap exceeds a threshold; do not show a normal implied growth. |
| D-05 | HIGH | `models/reverse_dcf.py` | ORCL reported FCF −$33.5B, DUK −$5.2B, GOOGL −$10.7B; all return positive implied revenue CAGR (79.2%, 48.6%, 43.0%) with `DATA_QUALITY_WARNING`. | Inspect `base_fcf`, `fcf_base_quality`, `status` for ORCL/DUK/GOOGL. | Negative reported FCF should not produce a normal positive implied growth. | Solved positive growth via revenue × margin projection; warning only. | Treat negative reported FCF as `NEGATIVE_BASE_FCF_NO_VALID_ROOT` or require explicit user override before showing growth. |
| D-06 | MEDIUM | `analysis/eligibility` / routing | Direct calls to `ReverseDCFModel` on V/MA/PLD/AMT/O return “Model Not Applicable (Eligibility)” but still carry `value` and `implied_rev_cagr`; application routing does not run Reverse DCF for them. | Direct model call vs `profile.applicable_models` for V/PLD. | Not-routed models should not expose a normal valuation number. | Stress call produces numbers; app routing is correct. | Ensure any direct/API caller sees `NOT APPLICABLE` with no implied value, or document the stress-only path. |
| D-07 | MEDIUM | `models/reverse_dcf.py` | `value_per_share` equals current price by construction (MSFT 439.91 = price; AVGO 350.80 = price). | Compare `value` and `price` in master CSV. | Output should be labeled as reconciliation, not intrinsic value. | Report may place Reverse DCF value beside intrinsic-value models. | Label Reverse DCF value explicitly as “current price reproduced by implied assumptions” and exclude from intrinsic-value consensus. |
| D-08 | MEDIUM | WACC/terminal growth notes | Notes repeatedly state per-type terminal growth (1.5–2.5%) differs from DCF actual (1.5–4.5%). | Inspect notes for MSFT/LLY/AMZN. | One terminal growth assumption per valuation. | Two reference values are shown; the DCF value is used but the discrepancy is noisy. | Suppress per-type reference when it differs, or explain it as a policy band only. |
| D-09 | MEDIUM | Data quality | `quality.missing_fields` still contains `ttm.revenue` after the engine-level repair; all 50 data-quality scores are Medium (75). | Inspect CSV `missing` and `quality`. | Data-quality flags should reflect repaired data or clearly state “provider missing, test-repaired”. | Flags remain from pre-repair validation. | Recompute quality after any repair, or label the record as test-repaired. |
| D-10 | LOW | ML classifier | `lightgbm` absent; log: `ML model load failed, will retrain: No module named 'lightgbm'`; rule fallback used. | Run any ticker with logging enabled. | ML classifier available or explicit optional-dependency skip. | Rule fallback; classification quality may be lower. | Install `requirements-ml.txt` for production validation; keep fallback explicit. |
| D-11 | LOW | Test environment | Full pytest: 2 failed, 4287 passed, 25 skipped, 1 error. Failures in `tests/test_c_f2_env_isolation.py`; error in `scripts/test_phase1_refactoring.py::test_share_count`. | `python -m pytest -q`. | Clean baseline. | Environment-isolation tests fail; historical script collection error remains. | Fix test env isolation separately; exclude scripts from pytest collection. |

## Critical defect summary

D-01 and D-02 are the same root cause at two layers: the provider does not map
Yahoo's `OperatingRevenue`, so live Reverse DCF cannot run. This is a one-field
mapping defect, not a solver defect, but it blocks personal use entirely.

## High-severity interpretation defects

D-04 and D-05 are more dangerous than a missing-data failure because they produce
plausible-looking positive implied growth for companies whose reported FCF is
negative or far below the projection. The engine warns, but the headline status is
still “Solved”. For personal investment research, these outputs should be treated
as model-path diagnostics, not market expectations.
