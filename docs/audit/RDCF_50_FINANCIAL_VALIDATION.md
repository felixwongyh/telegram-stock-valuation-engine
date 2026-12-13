# RDCF-50 — FINANCIAL VALIDATION

Status: COMPLETE
Campaign: 50-stock real-world Reverse DCF validation
HEAD: `0ffbb734cab70e0a1365a4e651bc723244e5fbff`
Production changes: NONE

## 1. What the application actually computes

Reverse DCF solves for the revenue CAGR that makes the forward DCF's projected
enterprise value equal the current market enterprise value. It is not an intrinsic
value model; it answers: **what revenue growth is implied by today's price, holding
the other assumptions at the base case?**

The implemented path is:

- Target equity = current price × TTM shares.
- Target EV = equity + net debt + minority + preferred + leases − non-operating assets.
- Projection: `FCF_t = revenue_t × operating_margin × (1−tax) + D&A − CapEx − ΔNWC`.
- Terminal value: Gordon growth, with terminal FCF ≤ 0 suppressed.
- Solver: Brent/bisection over revenue CAGR.
- Output: implied revenue CAGR, implied FCF CAGR, bounds and solver metadata.

The solver does **not** use reported FCF as the projection base. It uses revenue ×
operating margin. Reported FCF is a reference/display field only.

## 2. Formula checks

| Check | Result |
|---|---|
| Target EV finite and positive | 32/32 solved |
| Implied revenue CAGR finite | 32/32 |
| WACC finite and > terminal growth | 32/32 |
| Terminal growth < WACC | 32/32 |
| Solver relative residual ≤ 1e-4 | 32/32; max 1.16e-10 |
| Multiple roots reported | 0/32 |
| Non-finite user-facing value | 0/32 |

The solver arithmetic is internally consistent. The material problem is the
caliber of the cash flow being projected.

## 3. Independent flat-FCF sanity comparison

A separate flat-FCF Gordon model was built using the reported SBC-normalized FCF
(`base_fcf`), the same WACC, terminal growth and 5-year horizon. It is not the same
model as the application's revenue × margin path, so differences are expected.
They measure sensitivity to the FCF definition.

| Ticker | Engine implied | Flat reported-FCF implied | Delta |
|---|---:|---:|---:|
| MSFT | 46.1% | 50.2% | −4.1 pp |
| NVDA | 30.1% | 24.5% | +5.6 pp |
| AVGO | 47.6% | 40.1% | +7.6 pp |
| CRM | 8.1% | 0.5% | +7.5 pp |
| AMD | 73.1% | 76.1% | −3.0 pp |
| ADBE | −2.7% | −7.6% | +4.9 pp |
| JNJ | 8.4% | 9.7% | −1.3 pp |
| ABBV | 10.9% | 11.0% | −0.1 pp |
| MRK | 11.5% | 7.8% | +3.7 pp |
| UNH | −0.2% | −3.8% | +3.5 pp |
| ABT | 17.3% | 21.1% | −3.9 pp |
| ISRG | 38.8% | 27.1% | +11.7 pp |
| HD | 26.3% | 29.4% | −3.2 pp |
| MCD | 24.0% | 22.6% | +1.3 pp |
| NKE | 4.6% | 28.2% | **−23.5 pp** |
| PG | 17.6% | 20.0% | −2.3 pp |
| KO | 15.7% | 9.3% | +6.3 pp |
| COST | 24.0% | 28.7% | −4.8 pp |
| CAT | 31.1% | 23.0% | +8.1 pp |
| GE | 22.4% | 27.5% | −5.2 pp |
| UPS | 9.7% | 9.9% | −0.2 pp |
| RTX | 19.4% | 21.8% | −2.4 pp |
| XOM | 3.8% | −2.1% | +5.9 pp |
| CVX | 1.4% | −7.5% | +8.9 pp |
| COP | 7.8% | 3.4% | +4.4 pp |
| SLB | −0.4% | 0.3% | −0.7 pp |
| LIN | 37.8% | 39.0% | −1.2 pp |
| NFLX | −14.2% | 7.2% | **−21.3 pp** |

Summary: median absolute delta **4.27 pp**; maximum **23.52 pp** (NKE, NFLX).
This is not a proof of arithmetic error; it is evidence that the implied growth is
highly sensitive to which cash flow definition is used.

## 4. Projection vs reported FCF mismatches

The engine itself discloses these gaps. Examples:

| Ticker | Projected first-year FCF | Reported SBC-normalized FCF | Gap |
|---|---:|---:|---:|
| MSFT | $115.8B | $47.4B | +144% |
| HON | $5.49B | $1.30B | +324% |
| APD | −$2.01B | $0.43B | −570% |
| GOOGL | $94.3B | −$10.7B | +984% |
| META | $57.8B | $1.7B | +3289% |

When D&A is much larger than CapEx, the NOPAT + D&A − CapEx path can be far above
reported FCF. The implied growth then describes the projection path, not the
company's reported free cash flow. The report says this in notes, but the headline
“Solved” and the implied growth number are still easy to misread.

## 5. Negative reported FCF that still “Solved”

| Ticker | Reported SBC-normalized FCF | Implied revenue CAGR | Status |
|---|---:|---:|---|
| ORCL | −$33.5B | 79.2% | Solved + DATA_QUALITY_WARNING |
| DUK | −$5.2B | 48.6% | Solved + DATA_QUALITY_WARNING |
| GOOGL | −$10.7B | 43.0% | Solved + DATA_QUALITY_WARNING |

This is the most dangerous output pattern in the campaign. A company with negative
reported FCF can receive a positive implied growth because the solver projects
positive operating profit and adds back D&A. The warning is present, but a user
scanning the headline can still read “Solved 79%” as a market expectation. For
personal use, these should be treated as **not interpretable** unless the projection
caliber is explicitly accepted.

## 6. Honest no-solution cases

| Reason | Tickers |
|---|---|
| `NO_ROOT_IN_EXPANDED_RANGE` | AAPL, LLY, PEP, HON, APD, NEM, NEE |
| `NEGATIVE_BASE_FCF_NO_VALID_ROOT` | AMZN, TSLA |

These are preferable to fabricated growth. AAPL is notable: the model's EV peaks
below the target EV even at high growth, so the engine correctly refuses to invent
a CAGR.

## 7. Data quality

- Live provider: all 50 records missing `ttm.revenue`; data quality Medium (75).
- After yfinance revenue repair: engine can run, but the provider defect remains in
  the application path.
- TTM/annual/quarterly mixing: the repair used quarterly TTM revenue where available
  and annual fallback otherwise. This is recorded per ticker in `repair_notes`.
- Currencies: USD for all 50.

## 8. Financial validation conclusion

- The solver is numerically stable and respects WACC > terminal growth.
- The model's cash-flow caliber is not the reported FCF caliber; implied growth is
  sensitive to that difference by a median 4.3 pp and up to 23.5 pp in the flat-FCF
  comparison.
- Negative reported FCF can still produce a positive “Solved” implied growth.
- Therefore the engine is useful as a **directional expectations tool**, not as a
  reliable intrinsic-value or standalone buy/sell signal.
