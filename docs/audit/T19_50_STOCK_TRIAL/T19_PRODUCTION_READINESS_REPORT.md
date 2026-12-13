# T19 — PRODUCTION READINESS REPORT

## Verdict

# C. NOT READY

A single confirmed false Solved blocks production acceptance. This trial found
**four stock-level P0 false Solved** and **five adversarial P0 false-Solved cases**,
plus systemic P1 evidence/price-basis gaps. The engine is **not production ready**
for qualified Reverse DCF valuations in its current production path.

## Repository baseline and tested SHA

| Item | Value |
|---|---|
| Current working branch | `agent/t18-a03-m5-phase1a-fix2` |
| Current working HEAD | `0ffbb734cab70e0a1365a4e651bc723244e5fbff` |
| Audited production HEAD | `b326a5587887b75165acf4f3c4285e44d8178c03` (merged `main`) |
| Execution worktree | detached `/tmp/t19_merged` at `b326a55` |
| FIX1 backup | `05830ac` (untouched) |
| Frozen snapshot | `20261123` |
| Valuation cutoff | `2026-11-24T00:00:00Z` |
| Test type | Current-snapshot test with point-in-time cutoff; not historical backtest |

The current branch is the pre-merge FIX2 branch; the production `main` includes the
merged FIX2 and A13 collector fix. The trial used the production `main` in a
detached worktree. No production source or existing test was modified.

## Stock universe and selection methodology

The universe is the repository’s authoritative 50-ticker benchmark registry
(`benchmark/registry.py`), frozen before execution. It covers all 11 GICS sectors
after classifying GOOGL/META as Communication Services. It includes banks,
insurers, a conglomerate, four REITs, negative-FCF companies, high-growth, mature,
cyclical, capital-intensive, asset-light, leveraged, and cash-rich businesses.

Known universe limitations: large-cap US-listed only; no small/mid caps or non-US
exchanges; Materials/Real Estate allocation is 3/4 rather than the requested 4/3;
AMD is absent from the frozen fixture but retained in the denominator. No stock was
replaced after seeing a rejection or failure. See `T19_STOCK_UNIVERSE.md`.

## Execution coverage

| Metric | Count |
|---|---:|
| Universe | 50 |
| Fetched successfully | 49 |
| Technical failure (AMD frozen miss) | 1 |
| Solved (solver status) | 31 |
| No Solution In Range | 9 |
| Routed out (bank/insurer/REIT) | 9 |
| Strictly qualified Solved (price basis + evidence + data quality) | **0 / 31** |
| Stock-level P0 false Solved | **4** |
| Adversarial P0 false-Solved cases | **5** |

The 9 routed-out names are JPM, BAC, GS, CB, BRK-B (banks/insurer/conglomerate) and
PLD, O, AMT, VICI (REITs). Their direct probes return
`Model Not Applicable (Eligibility)`; the router’s exclusions are economically
correct. The 9 No Solution names are AMZN, BA, CEG, FCX, LLY, MRNA, NEE, SO, TSLA;
most are negative-FCF or no-root cases. AMD is a frozen-snapshot miss.

## Results by stock and industry

Per-stock raw output: `T19_EXECUTION_RESULTS.csv` and `raw_facts.json`.
Sector analysis: `T19_INDUSTRY_ANALYSIS.md`.

Sector summary:

| Sector | n | Solved | No Solution | Routed out | Fetch fail |
|---|---:|---:|---:|---:|---:|
| Information Technology | 6 | 5 | 0 | 0 | 1 |
| Financials | 6 | 1 | 0 | 5 | 0 |
| Health Care | 5 | 3 | 2 | 0 | 0 |
| Consumer Discretionary | 5 | 3 | 2 | 0 | 0 |
| Industrials | 5 | 4 | 1 | 0 | 0 |
| Communication Services | 4 | 4 | 0 | 0 | 0 |
| Consumer Staples | 4 | 4 | 0 | 0 | 0 |
| Energy | 4 | 4 | 0 | 0 | 0 |
| Materials | 3 | 2 | 1 | 0 | 0 |
| Utilities | 4 | 1 | 3 | 0 | 0 |
| Real Estate | 4 | 0 | 0 | 4 | 0 |

## False-Solved investigation

### Stock-level P0 (confirmed)

| Ticker | Why false |
|---|---|
| **DUK** | `Solved` despite negative base FCF (-$5.16B), `DATA_QUALITY_WARNING`, WACC clamp, 216% projection gap; `solved_eligibility.passed=true`. |
| **GOOGL** | `Solved` despite negative base FCF (-$10.66B), `DATA_QUALITY_WARNING`, 1037% projection gap; gate passed. |
| **ORCL** | `Solved` despite negative base FCF (-$33.53B), `DATA_QUALITY_WARNING`, 131% projection gap; gate passed. |
| **META** | `Solved` despite heavy capex (78% OCF), `DATA_QUALITY_WARNING`, 3139% projection gap; gate passed. |

Root cause: `models/solved_eligibility.py` condition 5
(`no_blocking_data_quality`) is passed only `data.quality.mixed_currencies`; it
does not receive `fcf_base_quality`, `DATA_QUALITY_WARNING`,
`projection_fcf_caliber_mismatch`, `wacc_clamped`, `terminal_fcf_negative`, or
`terminal_value_inflated`. Condition 10’s `_SOLVING_VERDICTS` accepts
`DATA_QUALITY_WARNING` as a valid solved verdict. The model’s own warning text says
the implied growth “should not be read as a growth expectation”, yet the status is
`Solved`.

### Systemic P1

- **Price basis unverified for every processed name**: 49/50 `unverifiable`, 0/50
  genuine quote timestamps. The frozen payload exposes only `market.as_of` (fetch
  time). All per-share Solved results are price-basis unverified.
- **Evidence gate absent**: all 31 Solved/Approximate results record
  `evidence_qualification=UNAVAILABLE_NO_EVIDENCE`; the production path does not
  supply the M1–M4 `qualification_context`.
- **Projection-vs-reported FCF gaps >50%**: MSFT, NFLX, NKE, LIN, GE, GOOGL, ORCL,
  META, DUK, WMT, etc. The mismatch is disclosed but does not withhold `Solved`.
- **Outside-band/extreme-growth Solved**: MSFT, CAT, COST, ISRG, KO, LIN, NUE, PG,
  WMT, NFLX. The warnings are explicit but the status remains `Solved`.

See `T19_FALSE_SOLVED_REGISTER.md` for the full register.

## Adversarial results

`run_adversarial.py` exercised the production `ReverseDCFModel` public API with one
controlled mutation per case. **Passing controls**: missing TTM/price, zero revenue,
missing operating income → `Insufficient Data`; stale/future/hostile price
timestamps → `Price Basis Unverified` with PPS withheld; naive cutoff →
`CutoffError`; hostile serialization → `(None, True)`; no state contamination.

**Failing cases (false Solved)**:

- `zero_shares` → Solved.
- `negative_fcf` → Solved.
- `heavy_capex` → Solved.
- `currency_mismatch` (EUR vs USD) → Solved.
- `abnormal_margin` (OI = 5× revenue) → Solved.
- `missing_history` → Solved (P1).
- `provenance_mutation` → Solved (P1; no evidence gate).
- `missing_market` → `AttributeError` in the direct model API (P1/P2; router
  catches it).

See `T19_ADVERSARIAL_TEST_REPORT.md` and `T19_ADVERSARIAL_RESULTS.csv/json`.

## Unresolved defects

1. `solved_eligibility` condition 5 under-scoped (data-quality warnings do not
   block).
2. `DATA_QUALITY_WARNING` accepted as a solving verdict (condition 10).
3. Price-basis `UNVERIFIABLE` is non-blocking for per-share `Solved`; zero/invalid
   market shares are not bound to the model denominator.
4. Currency mismatch between market and statements is not detected in the tested
   mutation.
5. No M1–M4 evidence/provenance gate in the production path.
6. Missing market raises `AttributeError` in the direct model API.
7. Missing annual history and abnormal margins are not rejected.
8. Projection-vs-reported FCF caliber mismatch is disclosed but not blocking.
9. Outside-band/extreme-growth results remain `Solved`.
10. TV share is not exposed in the collector output (`rd_tv_share=None`).

## Unsupported business models

- **Banks, insurers, and BRK-B**: correctly routed out of FCF Reverse DCF; the
  engine should continue to use Bank DDM/RIM and SOTP/NAV. This is a positive
  result.
- **REITs**: correctly routed out; FCF Reverse DCF is economically inappropriate;
  NAV/FFO is required. Positive result.
- **Negative-FCF operating companies**: AMZN, BA, MRNA, TSLA, SO are refused; DUK,
  GOOGL, ORCL, META are **not** refused and are P0 false Solved. The negative-FCF
  guard is inconsistent.
- **Regulated utilities**: DUK’s negative TTM FCF is not a valid FCF-DCF premise;
  the engine lacks a rate-base/regulatory methodology. Utilities should be
  conditionally excluded or handled with a dedicated method.
- **Commodity/cyclical names**: Energy/Materials use a single historical margin
  path; cycle normalization is not modeled. Conditional support only.

## Known limitations

- Large-cap, US-listed, frozen 2026-11-23 snapshot; no small/mid caps or non-US
  exchanges.
- Current-snapshot test with point-in-time cutoff; no realized-outcome accuracy.
- Materials/Real Estate allocation 3/4 vs target 4/3; AMD frozen miss.
- ML artifacts trained under scikit-learn 1.9.1 loaded under 1.10.0; not a pinned
  ML environment.
- Price timestamps absent from the frozen snapshot; price basis unverified.
- No M1–M4 evidence context in production.
- TV share not exposed in the collector output.

## Reproducibility

1. Create a detached worktree at `b326a5587887b75165acf4f3c4285e44d8178c03`.
2. Copy the repository `.cache` (the 50 `*_20261123.json` frozen files) and `.env`
   into the worktree.
3. Set `UVE_SNAPSHOT_ID=20261123` and `UVE_FREEZE_CACHE=1`.
4. Run:
   ```bash
   T19_REPO=<worktree> T19_OUT=docs/audit/T19_50_STOCK_TRIAL \
   PYTHONPATH=. python docs/audit/T19_50_STOCK_TRIAL/run_t19.py
   T19_REPO=<worktree> T19_OUT=docs/audit/T19_50_STOCK_TRIAL \
   PYTHONPATH=. python docs/audit/T19_50_STOCK_TRIAL/run_adversarial.py
   ```
5. Inspect `T19_EXECUTION_MANIFEST.json` (repo HEAD, snapshot, cutoff, hashes),
   `raw_facts.json`, `T19_EXECUTION_RESULTS.csv`, and the adversarial results.
6. The failed first attempt (`*_attempt0_env_failure.*`) is preserved as evidence
   of the missing-numpy environment; it is not a valid trial result.

## Role B independent review

A separate package is provided at `T19_ROLE_B_REVIEW_PACKAGE.md`. Role B must
independently inspect the tested revision, reproduce selected Solved and all P0/P1
findings, verify the qualification decisions and cutoff behavior, challenge
industry compatibility, and verify the universe was not selectively altered. This
report does **not** self-certify independent acceptance.

## Final decision

**C. NOT READY.** The confirmed P0 false Solved results (DUK, GOOGL, ORCL, META;
plus adversarial zero-shares/negative-FCF/heavy-capex/currency/abnormal-margin
cases) and the systemic P1 price-basis/evidence gaps mean the current production
Reverse DCF cannot be trusted for qualified valuation. Remediation must be a
separate, explicitly authorized task; this validation did not modify production
source or tests.
