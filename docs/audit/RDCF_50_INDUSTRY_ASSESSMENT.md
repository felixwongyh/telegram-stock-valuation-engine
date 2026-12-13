# RDCF-50 — INDUSTRY ASSESSMENT

Status: COMPLETE
Campaign: 50-stock real-world Reverse DCF validation
HEAD: `0ffbb734cab70e0a1365a4e651bc723244e5fbff`
Production changes: NONE

## 1. Sector outcomes (engine-level, with revenue repair)

| Sector | Tickers | Solved | Suitability |
|---|---:|---:|---|
| Information Technology | 8 | 7 | 8 Suitable |
| Healthcare | 7 | 6 | 7 Limited |
| Financials | 6 | 0 | 4 Unsuitable (banks), 2 Limited (V/MA) |
| Consumer Discretionary | 5 | 3 | 5 Suitable |
| Consumer Staples | 4 | 3 | 4 Suitable |
| Industrials | 5 | 4 | 5 Suitable |
| Energy | 4 | 4 | 4 Limited |
| Materials | 3 | 1 | 3 Limited |
| Utilities | 2 | 1 | 2 Limited |
| Real Estate | 3 | 0 | 3 Unsuitable |
| Communication Services | 3 | 3 | 3 Suitable |

## 2. Sector-by-sector findings

### Information Technology (AAPL, MSFT, NVDA, AVGO, ORCL, CRM, AMD, ADBE)

- Conventional Reverse DCF is structurally applicable.
- 7/8 solved. AAPL honestly refuses: projected EV peaks below target.
- Extreme implied growth: ORCL 79.2%, AMD 73.1%, AVGO 47.6%, MSFT 46.1%.
- ORCL is especially unsafe: reported FCF is negative, but projection path yields
  a positive implied growth.
- Tech is where the projection/reporting FCF caliber gap is largest (META 3289%,
  GOOGL 984%). Implied growth should be read as a model-path expectation, not as
  reported-FCF growth.

### Healthcare (LLY, JNJ, ABBV, MRK, UNH, ABT, ISRG)

- R&D, patents, SBC and one-offs make the cash-flow base less comparable.
- 6/7 solved; LLY no solution.
- ISRG 38.8% is high; JNJ/ABBV/MRK 8–12% are more plausible.
- The engine does not normalize R&D capitalization or patent cliffs. Treat as
  limited suitability.

### Financials (JPM, BAC, GS, MS, V, MA)

- **Banks (JPM, BAC, GS, MS): NOT APPLICABLE.** The application routes them to
  Bank DDM / Bank RIM / P/E / P/B, not Reverse DCF. Conventional FCFF is unsuitable.
- **Payment networks (V, MA): not routed to Reverse DCF.** They are not banks, but
  the current routing sends them to P/E / P/B only. Their cash-flow economics could
  support a Reverse DCF, but that is not what the application currently does.
- No financial company should be evaluated with a conventional EV/FCFF conclusion
  from this campaign.

### Consumer Discretionary (AMZN, TSLA, HD, MCD, NKE)

- 3/5 solved (HD, MCD, NKE). AMZN and TSLA have negative reported FCF and are
  honestly refused.
- NKE is a major sensitivity case: engine 4.6% vs flat reported-FCF 28.2% (−23.5 pp).
- Cyclicality and demand sensitivity are not modeled explicitly.

### Consumer Staples (PG, KO, PEP, COST)

- 3/4 solved; PEP no solution.
- Stable cash flows are a good fit, but implied growth of 15–24% for KO/PG/COST is
  high for mature staples; treat as a market-expectation diagnostic, not a forecast.

### Industrials (CAT, GE, HON, UPS, RTX)

- 4/5 solved; HON no solution.
- Cyclicality and operating leverage are not explicitly modeled.
- HON's projection-vs-reported FCF gap is 324%, so its no-solution result is partly
  a caliber issue.

### Energy (XOM, CVX, COP, SLB)

- All 4 solved, but commodity prices are mid-cycle and not normalized.
- Implied growth of 1–8% is plausible-looking but not a commodity-normalized result.
- Limited suitability; do not treat as a through-cycle valuation.

### Materials (LIN, APD, NEM)

- Only LIN solved; APD and NEM no solution.
- APD has a 570% projection/reporting FCF gap and negative projected FCF; the model
  cannot explain the price.
- Commodity exposure and capital intensity require normalization.

### Utilities (NEE, DUK)

- NEE no solution; DUK solved at 48.6% despite negative reported FCF (−$5.2B).
- Regulated rate base, debt intensity and capex cycles are not modeled.
- DUK is the clearest example of a “Solved” number that should not be used as an
  implied growth expectation.

### Real Estate (PLD, AMT, O)

- **NOT APPLICABLE.** REITs require FFO/AFFO/NAV, not conventional FCFF Reverse DCF.
- The application correctly routes them to REIT NAV / P/E / EV/EBITDA / P/B.

### Communication Services (GOOGL, META, NFLX)

- 3/3 solved, but all three have severe projection/reporting FCF gaps.
- GOOGL and META have negative SBC-normalized reported FCF but positive implied
  growth; NFLX has a −14.2% implied growth and a 21.3 pp flat-FCF delta.
- Advertising/subscription economics are not separately modeled; treat as limited
  comparability despite “Suitable” classification.

## 3. Industry suitability conclusion

- Structurally suitable: Technology, Consumer Discretionary, Consumer Staples,
  Industrials, Communication Services (with caveats).
- Limited: Healthcare, Energy, Materials, Utilities.
- Unsuitable / not routed: Banks, REITs; payment networks currently not routed.

The application distinguishes industries at the routing level, but its Reverse DCF
does not normalize industry-specific accounting (R&D, commodities, rate base, FFO,
content amortization). The industry labels are therefore necessary but not
sufficient for reliable interpretation.
