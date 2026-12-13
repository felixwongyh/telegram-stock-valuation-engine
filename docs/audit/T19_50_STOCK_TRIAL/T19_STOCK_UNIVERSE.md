# T19 — FROZEN 50-STOCK UNIVERSE

## Source and freeze rule

The universe is the repository’s authoritative 50-ticker Reverse DCF benchmark
registry: `benchmark/registry.py::ENTRIES` / `tickers()`. It is frozen **before
execution**; no ticker was replaced because of a rejection, failure, or
unfavorable result. The registry also encodes expected applicability, route,
accepted statuses, and forbidden statuses.

The execution used the frozen `20261123` snapshot. `AMD` is in the registry but
absent from the frozen fixture; it is retained in the denominator and classified
as `frozen_miss` rather than removed.

## GICS sector allocation

The registry’s sector labels are not exact GICS labels; for T19, `GOOGL` and
`META` are classified under **Communication Services** (GICS), moving them out of
the registry’s “Technology” label. This yields:

| GICS sector | Count | Tickers |
|---|---:|---|
| Information Technology | 6 | NVDA, MSFT, AVGO, ORCL, CRM, AMD |
| Financials | 6 | JPM, BAC, GS, V, CB, BRK-B |
| Health Care | 5 | LLY, JNJ, PFE, ISRG, MRNA |
| Consumer Discretionary | 5 | AMZN, TSLA, MCD, NKE, BKNG |
| Industrials | 5 | CAT, GE, UPS, BA, UNP |
| Communication Services | 4 | GOOGL, META, NFLX, VZ |
| Consumer Staples | 4 | PG, KO, WMT, COST |
| Energy | 4 | XOM, CVX, SLB, COP |
| Materials | 3 | LIN, FCX, NUE |
| Utilities | 4 | NEE, DUK, CEG, SO |
| Real Estate | 4 | PLD, O, AMT, VICI |
| **Total** | **50** | |

### Target-allocation deviation

The requested target was Materials 4 / Real Estate 3. The frozen snapshot has
Materials 3 / Real Estate 4. No fourth Materials ticker exists in the frozen
fixture; adding a live ticker would mix a current fetch into a frozen point-in-time
snapshot and break reproducibility. The deviation is retained and disclosed; it is
a sampling limitation, not a silent substitution.

## Per-ticker selection rationale

| Ticker | GICS | Registry focus / why included |
|---|---|---|
| NVDA | Information Technology | AI high growth, margin, CapEx |
| MSFT | Information Technology | Cloud, mature growth, large cash flow |
| AVGO | Information Technology | Semiconductor + software + M&A |
| ORCL | Information Technology | Cloud transition, debt, CapEx |
| CRM | Information Technology | SaaS, SBC |
| AMD | Information Technology | Semiconductor cycle, high growth; **frozen miss** |
| JPM | Financials | Bank; must route out of FCF DCF |
| BAC | Financials | Bank, rate sensitive; must route out |
| GS | Financials | Investment bank; must route out |
| V | Financials | Payments, asset-light; must remain FCF-applicable |
| CB | Financials | Insurance; must route out |
| BRK-B | Financials | Conglomerate/insurance; SOTP/NAV, must route out |
| LLY | Health Care | High-growth pharma |
| JNJ | Health Care | Mature pharma/medtech |
| PFE | Health Care | Patent cycle, revenue decline |
| ISRG | Health Care | High-growth medtech |
| MRNA | Health Care | Biotech, negative-FCF risk |
| AMZN | Consumer Discretionary | Retail + AWS; mixed business |
| TSLA | Consumer Discretionary | High growth, cyclical, volatile; negative FCF |
| MCD | Consumer Discretionary | Mature franchising |
| NKE | Consumer Discretionary | Brand, recovery cycle |
| BKNG | Consumer Discretionary | Asset-light, buybacks |
| CAT | Industrials | Industrial cycle, capital goods |
| GE | Industrials | Aerospace, orders, cash flow |
| UPS | Industrials | Transport, CapEx, working capital |
| BA | Industrials | Negative FCF, debt, recovery |
| UNP | Industrials | Rail, capital intensive |
| GOOGL | Communication Services | Advertising, Cloud, cash; SBC/CapEx |
| META | Communication Services | Advertising, AI CapEx; SBC |
| NFLX | Communication Services | Subscriptions, content spend/amortization |
| VZ | Communication Services | Telecom, low growth, high debt |
| PG | Consumer Staples | Mature consumer staples |
| KO | Consumer Staples | Brand, stable cash flow |
| WMT | Consumer Staples | Low margin, high turnover |
| COST | Consumer Staples | Low margin, membership |
| XOM | Energy | Oil cycle, integrated |
| CVX | Energy | Oil cycle, CapEx |
| SLB | Energy | Oil-services cycle |
| COP | Energy | Upstream, commodity sensitivity |
| LIN | Materials | Industrial gases |
| FCX | Materials | Copper cycle |
| NUE | Materials | Steel cycle |
| NEE | Utilities | Utility growth, CapEx, debt |
| DUK | Utilities | Stable utility; negative TTM FCF in snapshot |
| CEG | Utilities | Power/energy growth |
| SO | Utilities | Traditional utility; negative TTM FCF in snapshot |
| PLD | Real Estate | Logistics REIT; must route to NAV/FFO |
| O | Real Estate | REIT; must route to NAV/FFO |
| AMT | Real Estate | Tower REIT; must route to NAV/FFO |
| VICI | Real Estate | Gaming REIT; must route to NAV/FFO |

## Business-model coverage

The universe includes profitable, unprofitable/negative-FCF, high-growth, mature,
cyclical, capital-intensive, asset-light, leveraged, and cash-rich businesses;
banks, insurers, a conglomerate, four REITs, biotech, utilities, energy, materials,
and consumer franchises. It also includes known accounting complexities (SBC and
CapEx at GOOGL/META, content amortization at NFLX, debt/CapEx at ORCL, negative
FCF at BA/MRNA/TSLA/AMZN/SO/DUK, bank/REIT accounting).

## Sampling bias and limitations

- **Large-cap, US-listed**: no small/mid caps and no non-US exchanges in the frozen
  snapshot. The trial does not establish multi-country coverage.
- **Frozen 2026-11-23 snapshot**: current-snapshot test with a point-in-time
  cutoff, not a historical backtest; no realized-outcome accuracy is measured.
- **Materials/Real Estate allocation**: 3/4 instead of 4/3, as disclosed above.
- **AMD**: registry member missing from the frozen fixture; retained and classified.
- **Famous/high-quality tilt**: the registry is mostly large, well-known companies;
  this is a sampling limitation for generalization.
- No stock was replaced after seeing a rejection or failure.
