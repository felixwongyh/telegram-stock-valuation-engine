# T19 — 50-STOCK CROSS-INDUSTRY REVERSE DCF PRODUCTION-READINESS TRIAL — TEST PLAN

## Governing principle

**FALSE SOLVED IS WORSE THAN NOT SOLVED.** A legitimate refusal, rejection, or
insufficient-evidence result is preferable to an incorrect `Solved`. This principle
overrides coverage and numerical performance targets.

## Repository baseline and execution base

| Item | Value |
|---|---|
| Current working branch | `agent/t18-a03-m5-phase1a-fix2` |
| Current working HEAD | `0ffbb734cab70e0a1365a4e651bc723244e5fbff` |
| Production / audited execution HEAD | `b326a5587887b75165acf4f3c4285e44d8178c03` (merged `main`) |
| Execution worktree | detached `/tmp/t19_merged` at `b326a55` |
| FIX1 backup | `05830acda6f1289a44101f74c9822726d290f6dc` (untouched) |
| Frozen snapshot | `20261123` (`UVE_SNAPSHOT_ID=20261123`, `UVE_FREEZE_CACHE=1`) |
| Valuation cutoff | `2026-11-24T00:00:00+00:00` |

The current working branch is the pre-merge FIX2 branch; the production `main`
contains the merged FIX2 plus the A13 collector timestamp fix. The T19 execution
therefore uses the merged `main` in a detached worktree, not the pre-merge branch.
The FIX1 backup and `main` were not modified.

## Authoritative production entry points

- `telegram_bot/telegram_bot.py::ValuationPipeline.run` — production orchestration.
- `benchmark/collector.py::collect` — production-mirroring benchmark path:
  `YahooFinanceProvider → FinancialNormalizer → DataValidator → MLHybridClassifier
  → ModelRouter.run_all → ReverseDCFModel`. It keeps objects instead of rendering
  text and captures the audit fields.
- `models/router.py::ModelRouter.run_all` — applies the profile’s applicable
  models and passes one `valuation_cutoff` to every model.
- `models/reverse_dcf.py::ReverseDCFModel.run` — the Reverse DCF public model API.

The T19 harness calls `benchmark.collector.collect`; it does not invoke internal
solver functions to manufacture results.

## Supported models and fallbacks

`DCF`, `ReverseDCF`, `P/E`, `EV/EBITDA`, `EV/Sales`, `P/B`, `FCF Yield`,
`Historical Multiples`, `SOTP`, `REIT NAV`, `Replacement NAV`,
`EV/Sales (Unit Econ)`, `Bank DDM`, `Bank RIM`. Banks, insurers, and REITs are
routed out of the FCF Reverse DCF; the collector also directly probes
`ReverseDCFModel` to verify that the decline is for the right reason.

## Qualification gates and evidence controls

- Price-basis gate (`analysis/price_basis_qualification.py`): future/stale quote,
  future share count, untrusted timestamp, missing quote timestamp (UNVERIFIABLE,
  non-blocking by design).
- Share-basis gate (`data/share_class.py` / `models/base.py`).
- `solved_eligibility` 10-condition gate (`models/solved_eligibility.py`).
- Growth-band verdict (`GrowthBandVerdict`), WACC clamp disclosure, FCF base
  quality (`negative_base_fcf` / `heavy_capex`), projection-vs-reported FCF
  caliber disclosure.
- Evidence qualification (`qualification_context`) is **opt-in**; the production
  path does not supply it and records `UNAVAILABLE_NO_EVIDENCE`.

## Data and cutoff protocol

- Frozen `20261123` snapshot: 50 tickers, saved `2026-11-23T10:48:17Z`; TTM period
  ends `2026-09-30`.
- Cutoff `2026-11-24T00:00:00Z` is after the snapshot save and the TTM period; no
  future financials or prices are admitted.
- This is a **current-snapshot test with a point-in-time cutoff**, not a
  historical backtest. Price `as_of` is fetch time, not a genuine quote time;
  the price-basis gate correctly records UNVERIFIABLE.
- `UVE_FREEZE_CACHE=1` prevents live fetches into the frozen snapshot.

## Execution phases

1. Repository/environment verification (done).
2. Universe construction and freeze (`benchmark/registry.py`).
3. Data integrity and evidence qualification.
4. 50-stock end-to-end execution (`run_t19.py`).
5. Controlled adversarial mutations (`run_adversarial.py`).
6. Cross-industry analysis.
7. False-Solved investigation and production-readiness verdict.

## Deliverables in this directory

`T19_50_STOCK_TEST_PLAN.md`, `T19_STOCK_UNIVERSE.md`,
`T19_EXECUTION_RESULTS.csv`, `T19_INDUSTRY_ANALYSIS.md`,
`T19_DATA_QUALITY_REPORT.md`, `T19_ADVERSARIAL_TEST_REPORT.md`,
`T19_FALSE_SOLVED_REGISTER.md`, `T19_PRODUCTION_READINESS_REPORT.md`,
`T19_ROLE_B_REVIEW_PACKAGE.md`, `T19_EXECUTION_MANIFEST.json`,
`raw_facts.json`, `T19_ADVERSARIAL_RESULTS.csv/json`, `run_t19.py`,
`run_adversarial.py`, and the preserved `*_attempt0_env_failure.*` evidence.

## Boundaries

No production source or existing test was modified; no stock was replaced after
seeing its result; no market data or financial evidence was fabricated; no
qualification gate was weakened. Defects are documented with reproducible cases
and proposed remediation; they were not fixed in this validation assignment.
