# T19 — ROLE B INDEPENDENT REVIEW PACKAGE

## Purpose

This package supports an independent Role B review of the T19 50-stock Reverse DCF
production-readiness trial. Role B must not accept the Role A report as proof.
It must inspect the tested revision, reproduce the critical findings, verify the
qualification decisions and cutoff behavior, challenge industry compatibility, and
confirm the frozen universe was not selectively altered.

## Tested revision

| Item | Value |
|---|---|
| Audited production HEAD | `b326a5587887b75165acf4f3c4285e44d8178c03` (merged `main`) |
| Current working branch | `agent/t18-a03-m5-phase1a-fix2` at `0ffbb73` |
| Execution worktree | detached `/tmp/t19_merged` at `b326a55` |
| Frozen snapshot | `20261123` |
| Cutoff | `2026-11-24T00:00:00Z` |
| Production entry point | `benchmark.collector.collect` (mirrors `ValuationPipeline.run`) |
| Model API for adversarial cases | `models.reverse_dcf.ReverseDCFModel.run` |

The current branch is pre-merge FIX2; the production main contains the merged FIX2
and A13 collector fix. Role B should review `b326a55`, not the pre-merge branch.

## Evidence package

- `T19_EXECUTION_MANIFEST.json` — repo HEAD, snapshot, cutoff, hashes, command.
- `raw_facts.json` — full 50-row production output.
- `T19_EXECUTION_RESULTS.csv` — per-stock summary.
- `T19_ADVERSARIAL_RESULTS.csv/json` — controlled mutation results.
- `T19_50_STOCK_TEST_PLAN.md`, `T19_STOCK_UNIVERSE.md`,
  `T19_INDUSTRY_ANALYSIS.md`, `T19_DATA_QUALITY_REPORT.md`,
  `T19_ADVERSARIAL_TEST_REPORT.md`, `T19_FALSE_SOLVED_REGISTER.md`,
  `T19_PRODUCTION_READINESS_REPORT.md`.
- `run_t19.py`, `run_adversarial.py`.
- `*_attempt0_env_failure.*` — preserved first attempt that failed because `numpy`
  was absent; not a valid trial result.

## Reproduction

1. Create a detached worktree at `b326a55`; copy the repository `.cache` (50 frozen
   `*_20261123.json` files) and `.env`.
2. Set `UVE_SNAPSHOT_ID=20261123`, `UVE_FREEZE_CACHE=1`.
3. Run `run_t19.py` and `run_adversarial.py` as documented in the production
   readiness report.
4. Compare `raw_facts.json`/CSV to the reported 31 Solved / 9 No Solution /
   9 routed-out / 1 fetch-fail counts.
5. Reproduce the P0 cases below.

## P0 reproductions Role B must independently verify

### Stock-level P0

| Ticker | Verify |
|---|---|
| DUK | `rd_status=Solved`; `fcf_base_quality.reason=negative_base_fcf`; base FCF -$5.16B; `growth_band_verdict=DATA_QUALITY_WARNING`; `rd_wacc_clamped=true`; `solved_eligibility.passed=true`; `price_qualification=unverifiable`; `evidence_qualification=UNAVAILABLE_NO_EVIDENCE`. |
| GOOGL | Same pattern; base FCF -$10.66B; projection gap 1037%; gate passed. |
| ORCL | Same pattern; base FCF -$33.53B; projection gap 131%; gate passed. |
| META | `heavy_capex` (78% OCF); base FCF $1.71B; projection gap 3139%; gate passed. |

Use the production router (`ModelRouter.run_all`) or the collector; inspect
`result.breakdown["solved_eligibility"]`, `fcf_base_quality`,
`growth_band_verdict`, `projection_vs_reported_fcf`, `evidence_qualification`, and
`result.price_basis`.

### Adversarial P0

Run `run_adversarial.py`; verify these remain `Solved` on the baseline MSFT data:

- `zero_shares`: `market.shares_outstanding=0`.
- `negative_fcf`: `ttm.free_cash_flow=-|TTM FCF|`.
- `heavy_capex`: `capex=0.90×OCF`.
- `currency_mismatch`: market EUR, TTM USD.
- `abnormal_margin`: `operating_income=5×revenue`.

Also verify the passing controls: missing TTM/price, zero revenue, missing
operating income, stale/future/hostile price, naive cutoff, and hostile
serialization.

## Claims to challenge

1. **31 Solved, 0 strictly qualified.** The report claims all 31 have
   `price_qualification=unverifiable` and `evidence_qualification=UNAVAILABLE_NO_EVIDENCE`.
   Verify this is a data/contract condition, not an artifact of the harness.
2. **`solved_eligibility` condition 5.** The report claims it receives only
   `mixed_currencies` and therefore passes negative/heavy-capex FCF and
   `DATA_QUALITY_WARNING`. Inspect `models/reverse_dcf.py` around the
   `check_solved_eligibility` call and `models/solved_eligibility.py`.
3. **Price-basis non-blocking.** The report claims invalid price/shares and a
   missing quote timestamp are `UNVERIFIABLE` with `blocks_per_share=false`, so
   per-share `Solved` survives. Verify with `analysis/price_basis_qualification.py`.
4. **No evidence gate in production.** The report claims the production path never
   supplies `qualification_context`; verify `models/reverse_dcf.py` and
   `benchmark/collector.py`.
5. **Currency mismatch.** The report claims the validator did not set
   `mixed_currencies` in the tested mutation; reproduce and inspect.
6. **Missing market AttributeError.** The report claims the direct model API raises
   instead of returning a status; verify.
7. **Universe integrity.** Verify `benchmark/registry.py` has the 50 tickers; no
   ticker was replaced after execution; AMD is a frozen miss; the
   Materials/Real Estate allocation is 3/4, not 4/3.
8. **Report overstatement.** Check whether any P0/P1 is actually an artifact of the
   frozen snapshot, the ML version mismatch, or the harness. If a finding cannot be
   reproduced, document why.

## Expected Role B output

Role B must independently issue its own verdict on the tested revision, not simply
approve this package. It should record:

- Whether each P0/P1 is reproduced, not reproduced, or not proven.
- Whether the 31 Solved results are truly unqualified under the production
  contract.
- Whether the router’s bank/insurer/REIT exclusions are correct.
- Whether the universe was selectively altered.
- Whether the report overstates or understates the findings.

**Do not self-certify independent acceptance.**
