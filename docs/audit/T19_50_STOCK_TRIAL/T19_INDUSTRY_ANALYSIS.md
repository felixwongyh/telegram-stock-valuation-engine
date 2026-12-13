# T19 — CROSS-INDUSTRY ANALYSIS

## Sector outcome matrix

| GICS sector | n | Solved | No Solution | Routed out | Fetch fail | Economic fit |
|---|---:|---:|---:|---:|---:|---|
| Information Technology | 6 | 5 | 0 | 0 | 1 | A/B |
| Financials | 6 | 1 | 0 | 5 | 0 | A for payments; **C for banks/insurers/conglomerate** |
| Health Care | 5 | 3 | 2 | 0 | 0 | A/B |
| Consumer Discretionary | 5 | 3 | 2 | 0 | 0 | A/B |
| Industrials | 5 | 4 | 1 | 0 | 0 | A/B |
| Communication Services | 4 | 4 | 0 | 0 | 0 | A/B |
| Consumer Staples | 4 | 4 | 0 | 0 | 0 | A |
| Energy | 4 | 4 | 0 | 0 | 0 | B |
| Materials | 3 | 2 | 1 | 0 | 0 | B |
| Utilities | 4 | 1 | 3 | 0 | 0 | B/C |
| Real Estate | 4 | 0 | 0 | 4 | 0 | **C** |
| **Total** | **50** | **31** | **9** | **9** | **1** | |

“Solved” is the production solver status, not by itself a qualified valuation.
All 31 Solved results carry `price_qualification=unverifiable` and
`evidence_qualification=UNAVAILABLE_NO_EVIDENCE`; four are confirmed P0 false
Solved (DUK, GOOGL, ORCL, META).

## Information Technology — A/B

- 6 names: NVDA, MSFT, AVGO, ORCL, CRM, AMD. AMD is a frozen-snapshot miss.
- NVDA/AVGO/CRM/MSFT solve with plausible-to-high implied growth; MSFT is outside
  the MatureTech band (37.7%) and has a 133% projection-vs-reported FCF gap.
- ORCL is a P0 false Solved: negative base FCF (-$33.53B), `DATA_QUALITY_WARNING`,
  131% projection gap, yet `Solved` and `solved_eligibility.passed=True`.
- GOOGL/META are P0 false Solved: negative/heavy-capex FCF and 1037%/3139%
  projection gaps.
- Economic fit: A for asset-light software/SaaS with defensible FCF; B for
  semis/cloud with SBC and capex cycles. The data-quality gate must block
  negative/heavy-capex FCF, not just mixed currency.

## Financials — A for payments, C for banks/insurers/conglomerate

- JPM, BAC, GS (banks), CB (insurance), and BRK-B (conglomerate) are correctly
  routed out: `ReverseDCF` is not applicable; the direct probe returns
  `Model Not Applicable (Eligibility)`. This is the right economic behavior.
- V (payments) is FCF-applicable and Solved; the routing distinguishes a payment
  network from a balance-sheet lender. Its price basis and evidence remain
  unverified.
- Economic fit: **C** for banks/insurers/BRK-B (use Bank DDM/RIM, NAV/SOTP);
  **A/B** for payment networks. The router passes the negative case.

## Health Care — A/B

- LLY (high-growth pharma) and MRNA (biotech/negative FCF) are No Solution;
  JNJ, PFE, ISRG solve.
- PFE’s low implied growth is plausible for a patent-cycle mature pharma; JNJ is
  a mature medtech/pharma; ISRG is high-growth medtech outside the base band.
- Economic fit: A for mature pharma/medtech; B for high-growth/biotech where
  pipeline/patent risk and negative FCF require refusal or scenario analysis.
  The model correctly refuses MRNA/LLY; it does not establish pipeline value.

## Consumer Discretionary — A/B

- AMZN and TSLA are No Solution with negative base FCF; MCD, NKE, BKNG solve.
- NKE has a 206% projection-vs-reported FCF gap; MCD/ BKNG are more stable.
- Economic fit: A/B for mature franchises and asset-light booking; B for
  high-growth/cyclical/negative-FCF names. The negative-FCF refusals are correct.

## Industrials — A/B

- BA is No Solution with negative base FCF; CAT, GE, UPS, UNP solve.
- CAT is outside the Industrial band (30.2%); GE has a 57% projection gap.
- Economic fit: A/B for mature industrial cash generators; B for long-cycle,
  backlog-heavy, or negative-FCF names. The model refuses BA correctly.

## Communication Services — A/B

- GOOGL/META are P0 false Solved (negative/heavy-capex FCF); NFLX is Solved but
  outside the Media band with a -15.7% implied revenue CAGR and a 146% projection
  gap; VZ is low-growth/high-debt and Solved.
- Economic fit: A/B for subscription/advertising franchises, but content
  amortization (NFLX) and AI capex (GOOGL/META) make the FCF bridge caliber a
  first-order issue. The current gate does not block it.

## Consumer Staples — A

- PG, KO, WMT, COST all solve. WMT is flagged `SOLVED_EXTREME_GROWTH` (37.4%)
  with a 79% projection gap; PG/KO/COST are outside/within band.
- Economic fit: A for mature, stable cash-flow franchises. The extreme WMT result
  is a data-quality/caliber warning, not a normal growth conclusion.

## Energy — B

- XOM, CVX, SLB, COP all solve; implied growth is modest (0.8%–9.3%).
- Economic fit: B. Commodity cycles, maintenance vs growth capex, and reserve
  depletion make a single normalized FCF path conditional; the model does not
  model the commodity cycle explicitly.

## Materials — B

- FCX is No Solution; LIN and NUE solve. LIN is outside the Materials band
  (37.8%) with a 79% projection gap; NUE is outside the band (30.5%).
- Economic fit: B. Commodity cycles and capacity utilization require normalized
  mid-cycle assumptions; the model’s single historical margin path is fragile.

## Utilities — B/C

- NEE, CEG, SO are No Solution; DUK is a P0 false Solved: negative base FCF
  (-$5.16B), `DATA_QUALITY_WARNING`, WACC clamped, 216% projection gap, yet
  `Solved` and `solved_eligibility.passed=True`.
- Economic fit: B for regulated utilities with stable allowed returns and
  capex-driven rate base; **C** when TTM FCF is negative and the model has no
  regulatory/rate-base methodology. DUK should not be a Solved FCF result.

## Real Estate — C

- PLD, O, AMT, VICI are all correctly routed out; the direct probe returns
  `Model Not Applicable (Eligibility)`.
- Economic fit: **C** for the FCF Reverse DCF. REITs require NAV/FFO/AFFO and
  property-level valuation; the router correctly declines. This is a positive
  result for economic appropriateness.

## Systematic observations

1. The router’s bank/insurer/REIT exclusions work and are economically correct.
2. Negative-FCF operating companies (AMZN, TSLA, BA, MRNA, SO, etc.) are mostly
   refused; the exceptions are DUK, GOOGL, ORCL, and META, where the data-quality
   warning does not block `Solved`.
3. Outside-band/extreme-growth Solved results are common in mature/staples/
   industrial names (MSFT, CAT, COST, ISRG, KO, LIN, NUE, PG, WMT, NFLX). They are
   explicitly warned but still carry the `Solved` status; this is a P2 limitation.
4. Projection-vs-reported FCF gaps above 50% are widespread (MSFT, NFLX, NKE,
   LIN, GE, MCD, COST, etc.); the model discloses the caliber mismatch but does
   not withhold `Solved`. This is a P1 valuation-integrity limitation.
5. The price basis is unverified for all 49 processed names; the frozen snapshot
   has no genuine quote timestamp. This is a P1 data condition, not a stock-level
   model error.
6. The production path does not supply the M1–M4 evidence qualification context;
   all 31 Solved results are `UNAVAILABLE_NO_EVIDENCE`. This is a systemic P1.
