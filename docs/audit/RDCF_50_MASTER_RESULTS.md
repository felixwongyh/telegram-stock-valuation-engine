# RDCF-50 — MASTER RESULTS

Campaign date: 2026-12-12 (UTC)
Branch: `agent/t18-a03-m5-phase1a-fix2`
HEAD: `0ffbb734cab70e0a1365a4e651bc723244e5fbff`
Production changes: NONE

## 1. Executive summary

| Metric | Result |
|---|---:|
| Tickers in universe | 50 |
| Provider responses | 50/50 |
| Complete provider data | **0/50** — revenue missing from live Yahoo `TotalRevenue` |
| Routed to Reverse DCF | 41 |
| Not routed (banks/payment networks/REITs) | 9 |
| Engine-level solved | 32/41 (78.0%) |
| Engine-level honest no-solution | 9/41 (22.0%) |
| Solver finite outputs + terminal growth < WACC | 32/32 |
| Solver relative residual ≤ 1e-4 | 32/32 (max 1.16e-10) |
| Live user-facing Reverse DCF available | **0/50** |
| Final engine-level verdicts | 20 PASS, 21 PASS WITH WARNING, 9 NOT APPLICABLE |
| Industry suitability | 25 Suitable, 18 Limited, 7 Unsuitable |

**Critical distinction:** Layer A (live application) fails for all 50 because TTM
revenue is missing. Layer B (engine-level, with yfinance revenue repair) runs 32
solves. Layer B proves the solver can work; it does not make the live application
usable.

## 2. Data source and periods

- Source: Yahoo Finance (Real) via `YahooFinanceProvider`.
- Retrieval: 2026-12-12 04:53–04:58 UTC (cache `*_20261212.json`).
- Currency: USD for all 50.
- TTM periods: 39 × 2026-09-30; 4 × 2026-08-31; 3 × 2026-07-31; 3 × 2026-03-31;
  1 × 2026-10-31.
- Missing field in every live record: `ttm.revenue` (provider requested
  `TotalRevenue`; Yahoo returns `OperatingRevenue`).
- Engine-level repair: missing revenue filled from yfinance `Operating Revenue`
  only. All other provider fields unchanged.

## 3. Master table

| Ticker | Company | Sector | Data | Reverse DCF | Implied rev CAGR | Suitability | Final |
|---|---|---|---|---|---:|---|---|
| AAPL | Apple Inc. | Information Technology | Medium | No Solution In Range | — | Suitable | PASS WITH WARNING |
| MSFT | Microsoft Corporation | Information Technology | Medium | Solved | 46.1% | Suitable | PASS |
| NVDA | NVIDIA Corporation | Information Technology | Medium | Solved | 30.1% | Suitable | PASS |
| AVGO | Broadcom Inc. | Information Technology | Medium | Solved | 47.6% | Suitable | PASS |
| ORCL | Oracle Corporation | Information Technology | Medium | Solved | 79.2% | Suitable | PASS |
| CRM | Salesforce, Inc. | Information Technology | Medium | Solved | 8.1% | Suitable | PASS |
| AMD | Advanced Micro Devices, Inc. | Information Technology | Medium | Solved | 73.1% | Suitable | PASS |
| ADBE | Adobe Inc. | Information Technology | Medium | Solved | -2.7% | Suitable | PASS |
| LLY | Eli Lilly and Company | Healthcare | Medium | No Solution In Range | — | Limited | PASS WITH WARNING |
| JNJ | Johnson & Johnson | Healthcare | Medium | Solved | 8.4% | Limited | PASS WITH WARNING |
| ABBV | AbbVie Inc. | Healthcare | Medium | Solved | 10.9% | Limited | PASS WITH WARNING |
| MRK | Merck & Co., Inc. | Healthcare | Medium | Solved | 11.5% | Limited | PASS WITH WARNING |
| UNH | UnitedHealth Group Incorpora | Healthcare | Medium | Solved | -0.2% | Limited | PASS WITH WARNING |
| ABT | Abbott Laboratories | Healthcare | Medium | Solved | 17.3% | Limited | PASS WITH WARNING |
| ISRG | Intuitive Surgical, Inc. | Healthcare | Medium | Solved | 38.8% | Limited | PASS WITH WARNING |
| JPM | JPMorgan Chase & Co. | Financials | Medium | NOT ROUTED | — | Unsuitable | NOT APPLICABLE |
| BAC | Bank of America Corporation | Financials | Medium | NOT ROUTED | — | Unsuitable | NOT APPLICABLE |
| GS | The Goldman Sachs Group, Inc | Financials | Medium | NOT ROUTED | — | Unsuitable | NOT APPLICABLE |
| MS | Morgan Stanley | Financials | Medium | NOT ROUTED | — | Unsuitable | NOT APPLICABLE |
| V | Visa Inc. | Financials | Medium | NOT ROUTED | 6.0% | Limited | NOT APPLICABLE |
| MA | Mastercard Incorporated | Financials | Medium | NOT ROUTED | 10.0% | Limited | NOT APPLICABLE |
| AMZN | Amazon.com, Inc. | Consumer Discretionary | Medium | No Solution In Range | — | Suitable | PASS WITH WARNING |
| TSLA | Tesla, Inc. | Consumer Discretionary | Medium | No Solution In Range | — | Suitable | PASS WITH WARNING |
| HD | The Home Depot, Inc. | Consumer Discretionary | Medium | Solved | 26.3% | Suitable | PASS |
| MCD | McDonald's Corporation | Consumer Discretionary | Medium | Solved | 24.0% | Suitable | PASS |
| NKE | NIKE, Inc. | Consumer Discretionary | Medium | Solved | 4.6% | Suitable | PASS |
| PG | The Procter & Gamble Company | Consumer Staples | High | Solved | 17.6% | Suitable | PASS |
| KO | The Coca-Cola Company | Consumer Staples | Medium | Solved | 15.7% | Suitable | PASS |
| PEP | PepsiCo, Inc. | Consumer Staples | Medium | No Solution In Range | — | Suitable | PASS WITH WARNING |
| COST | Costco Wholesale Corporation | Consumer Staples | Medium | Solved | 24.0% | Suitable | PASS |
| CAT | Caterpillar Inc. | Industrials | Medium | Solved | 31.1% | Suitable | PASS |
| GE | GE Aerospace | Industrials | Medium | Solved | 22.4% | Suitable | PASS |
| HON | Honeywell International Inc. | Industrials | Medium | No Solution In Range | — | Suitable | PASS WITH WARNING |
| UPS | United Parcel Service, Inc. | Industrials | Medium | Solved | 9.7% | Suitable | PASS |
| RTX | RTX Corporation | Industrials | Medium | Solved | 19.4% | Suitable | PASS |
| XOM | ExxonMobil Holdings Corporat | Energy | Medium | Solved | 3.8% | Limited | PASS WITH WARNING |
| CVX | Chevron Corporation | Energy | Medium | Solved | 1.4% | Limited | PASS WITH WARNING |
| COP | ConocoPhillips | Energy | Medium | Solved | 7.8% | Limited | PASS WITH WARNING |
| SLB | SLB N.V. | Energy | Medium | Solved | -0.4% | Limited | PASS WITH WARNING |
| LIN | Linde plc | Materials | Medium | Solved | 37.8% | Limited | PASS WITH WARNING |
| APD | Air Products and Chemicals,  | Materials | Medium | No Solution In Range | — | Limited | PASS WITH WARNING |
| NEM | Newmont Corporation | Materials | Medium | No Solution In Range | — | Limited | PASS WITH WARNING |
| NEE | NextEra Energy, Inc. | Utilities | Medium | No Solution In Range | — | Limited | PASS WITH WARNING |
| DUK | Duke Energy Corporation | Utilities | Medium | Solved | 48.6% | Limited | PASS WITH WARNING |
| PLD | Prologis, Inc. | Real Estate | Medium | NOT ROUTED | 9.0% | Unsuitable | NOT APPLICABLE |
| AMT | American Tower Corporation | Real Estate | Medium | NOT ROUTED | 9.5% | Unsuitable | NOT APPLICABLE |
| O | Realty Income Corporation | Real Estate | Medium | NOT ROUTED | -10.4% | Unsuitable | NOT APPLICABLE |
| GOOGL | Alphabet Inc. | Communication Services | Medium | Solved | 43.0% | Suitable | PASS |
| META | Meta Platforms, Inc. | Communication Services | Medium | Solved | 64.1% | Suitable | PASS |
| NFLX | Netflix, Inc. | Communication Services | Medium | Solved | -14.2% | Suitable | PASS |

## 4. Status counts

| Reverse DCF status | Count |
|---|---:|
| Solved | 32 |
| No Solution In Range | 9 |
| NOT ROUTED | 9 |

The five direct “Model Not Applicable (Eligibility)” results (V, MA, PLD, AMT, O)
are not routed to Reverse DCF by the application. They are reported as NOT
APPLICABLE, not as calculation failures.

## 5. No-solution reasons (eligible companies)

| Reason | Tickers |
|---|---|
| `NO_ROOT_IN_EXPANDED_RANGE` | AAPL, LLY, PEP, HON, APD, NEM, NEE |
| `NEGATIVE_BASE_FCF_NO_VALID_ROOT` | AMZN, TSLA |

These are honest refusals: the model cannot explain the current price under its
own cash-flow path. They are not counted as successful implied-growth outputs.

## 6. Extreme / suspicious solved outputs

| Ticker | Implied revenue CAGR | Concern |
|---|---:|---|
| ORCL | 79.2% | Reported FCF is negative (−$33.5B); solved via projection path |
| AMD | 73.1% | Extreme growth; outside plausibility band |
| META | 64.1% | Projection first-year FCF $57.8B vs reported $1.7B (3289%) |
| DUK | 48.6% | Reported FCF negative (−$5.2B); utility capex distortion |
| AVGO | 47.6% | High; projection/reporting caliber gap |
| MSFT | 46.1% | Projection first-year FCF 144% above reported |
| GOOGL | 43.0% | Reported FCF negative after SBC; projection $94.3B |
| ISRG | 38.8% | High; limited healthcare comparability |
| LIN | 37.8% | High; commodity/industrial mix |

## 7. Scoring

- Technical execution success (solved / routed): **32/41 = 78.0%**.
- Financial methodology suitability: **25/50 Suitable**, **18/50 Limited**,
  **7/50 Unsuitable**.
- Warnings: all 32 solved cases emitted at least one warning; all 9 no-solution
  cases named a reason.
- Critical defects: **1** (provider revenue field).
- Reproducible user-facing failures: **50/50** live workflow.

## 8. Artifacts

- `docs/audit/RDCF_50_MASTER_RESULTS.csv` — machine-readable master table.
- `docs/audit/RDCF_50_MASTER_RESULTS.json` — full structured records.
