# RDCF-50 — FINAL VERDICT

Campaign: 50-stock real-world Reverse DCF validation
Branch: `agent/t18-a03-m5-phase1a-fix2`
HEAD: `0ffbb734cab70e0a1365a4e651bc723244e5fbff`
Production changes: NONE

## Overall verdict

# C. NOT READY

Material data and interpretation defects prevent reliable personal use of the live
Reverse DCF workflow. The solver itself is numerically stable, and the engine can
produce implied growth when revenue is present, but the current application path
does not populate revenue for any of the 50 stocks.

## Why this is NOT READY

1. **Live provider defect (critical):** Yahoo now returns
   `annualOperatingRevenue` / `quarterlyOperatingRevenue`; the application requests
   `TotalRevenue`. All 50 live records have `ttm.revenue = None`.
2. **User-facing workflow failure:** `main.py demo_fast AAPL/MSFT/JPM/PLD` shows
   `营收 N/A`; eligible companies show `Reverse DCF 不可用`.
3. **Misleading failure reason:** reports say `缺 operating_income` when the actual
   missing field is revenue.
4. **Caliber mismatch:** projection FCF (NOPAT + D&A − CapEx − ΔNWC) can differ from
   reported FCF by +144% to +3289%; implied growth is not reported-FCF growth.
5. **Negative-FCF “Solved” cases:** ORCL, DUK and GOOGL have negative reported FCF
   but positive implied growth (79.2%, 48.6%, 43.0%) with only a warning.

These are not enterprise-architecture complaints. They directly affect whether the
owner can trust a number.

## What works

- The Reverse DCF solver is numerically stable: 32/32 solved cases have finite
  outputs, terminal growth < WACC, and relative residual ≤ 1.16e-10.
- Honest refusal works: 9 eligible companies return named no-solution reasons
  instead of fabricated growth.
- Routing works for banks and REITs: banks go to Bank DDM/RIM/P/E/P/B; REITs go to
  REIT NAV/P/E/EV/EBITDA/P/B; neither is forced through conventional Reverse DCF.
- Engine-level, with revenue repair: 32/41 routed companies solve (78.0%).
- All 50 provider responses returned usable price, market cap, debt, cash, shares,
  EBITDA and FCF fields; only revenue was missing.

## What the owner can rely on

- Directional implied-growth diagnostics for ordinary operating companies **after**
  the revenue mapping is fixed.
- Honest “no solution” outputs for companies whose cash-flow path cannot explain
  the price.
- Industry routing that avoids conventional Reverse DCF for banks and REITs.
- Solver sensitivity to WACC, terminal growth and growth assumptions.

## What the owner should avoid relying on

- Any live Reverse DCF output until D-01 is fixed.
- Implied growth for companies with negative reported FCF (ORCL, DUK, GOOGL).
- Implied growth for companies with a large projection/reporting FCF gap
  (META, GOOGL, AAPL, HON, MSFT).
- Reverse DCF as an intrinsic value or buy/sell recommendation.
- Banks, REITs, utilities, energy and materials without industry-specific
  normalization.

## Practical personal-use assessment

1. **Can the owner analyze ordinary listed companies?** Not through the live
   Reverse DCF workflow today; the engine works only with repaired revenue.
2. **Can the owner understand embedded expectations?** Partially, once revenue is
   fixed; the implied-growth output is informative but caliber-sensitive.
3. **Are calculations mathematically reliable?** The solver is stable; the cash-flow
   definition is not always the reported FCF, so the economic interpretation is not
   equally reliable.
4. **Are inputs sufficiently accurate?** No: live revenue is missing for 50/50.
5. **Does it distinguish industries?** Yes at routing level; not at accounting
   normalization level.
6. **Does it identify unsuitable companies?** Yes for banks and REITs; less so for
   utilities/energy/materials.
7. **Are outputs informative?** Yes as diagnostics; not as standalone valuations.
8. **Which defects prevent practical use?** D-01/D-02 (live revenue), D-04/D-05
   (caliber/negative-FCF interpretation).
9. **Which limitations are acceptable?** No Telegram test, rule fallback classifier,
   no commodity/R&D/FFO normalization, no intrinsic-value claim.
10. **Top five improvements:**
    1. Map `OperatingRevenue` / `quarterlyOperatingRevenue` into the provider.
    2. Add an end-to-end regression that asserts revenue + Reverse DCF availability.
    3. Add a hard `CALIBER_MISMATCH` guard when projected FCF diverges from reported
       FCF beyond a threshold.
    4. Treat negative reported FCF as not solvable (or require explicit override).
    5. Fix the report reason to name the actual missing field.

## Final authorization status

- Test campaign: COMPLETE.
- Production fixes: NOT AUTHORIZED / NOT PERFORMED.
- Reverse DCF live use: NOT READY.
- Re-test after a narrowly scoped provider mapping fix is recommended.
