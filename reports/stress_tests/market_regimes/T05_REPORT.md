# T05 — Market-Regime / Rate Sensitivity

TEST ID: T05
TEST NAME: Risk-free-rate stress + WACC-clamp disclosure
TEST DATE: 2026-12-03
GIT COMMIT: 7e30b5e (+ this suite)
FILE: `tests/stress/test_t05_market_regime.py`

TEST OBJECTIVE:
The risk-free rate is the largest macro input to the discount rate. Prove that
(a) within the accepted band a higher rate raises the discount rate and the
implied growth coherently, (b) an out-of-band rate is rejected, and (c) when the
raw WACC is forced onto its guard-rail the report *discloses* the clamp.

RESULT: `8 passed`.

COVERAGE:
- Monotonicity: rf in {2,4,6,8,10,12}% -> WACC and implied CAGR both strictly
  increasing (MSFT).
- Out-of-band rejection: rf in {0.1%, 16%, 25%, 0} must NOT become the resolved
  rate (the 0.5%..15% acceptance window in `valuation/wacc.py`).
- Clamp disclosure on real data: `O` (Realty Income) has raw WACC 5.93% < 6.00%
  floor at the frozen snapshot. `breakdown["wacc_clamped"]` is True, `wacc_raw`
  is recorded, and `TickerReport.wacc_clamped` is True.
- Clamp is additive: the disclosed clamp does NOT demote the SOLVED status.
- Rate stress never produces a within-band false SOLVED.

## BUG DISCOVERED & FIXED - KI-03 (MEDIUM): WACC clamp computed but never disclosed

`valuation/wacc.py` clamps raw WACC into `[min_wacc, max_wacc]` and computes
`wacc_clamped` / `wacc_raw` / `wacc_clamp_reason`, with a docstring stating the
clamp "is a guard-rail, NOT a result" that must not be presented as a model
output. A repo-wide grep showed ZERO consumers: `wacc_clamp_note()` and
`wacc_clamped` were dead. The reverse-DCF breakdown exposed only the clamped
`wacc`, so a reader could not tell the discount rate was a band edge.

Incidence (measured, frozen snapshot): 5 of 49 tickers clamp - BRK-B (raw
4.51%), DUK (5.75%), NEE (5.82%), O (5.93%), SO (5.72%). Three of them (BRK-B,
DUK, O) are reported SOLVED, i.e. valuations driven by the 6% floor with no
disclosure.

Fix: `ReverseDCFModel.calculate` now captures the WACC breakdown once and
writes `wacc_clamped`, `wacc_raw`, `wacc_clamp_reason` into `breakdown`;
`benchmark/collector.py` carries them on `Facts`; `benchmark/report.py` exposes
`TickerReport.wacc_clamped/wacc_raw/wacc_clamp_reason`. Disclosure only - no
status logic changed.

Negative control: removing the disclosure makes T05 fail with
`KeyError: 'wacc_clamped'`, so the test guards the fix.

FALSE SOLVED COUNT: 0 (statuses unchanged; this was a transparency gap, not a
wrong verdict).

REMAINING RISKS: the clamp bounds themselves (6%..25%) are policy, not derived;
T05 verifies disclosure, not that 6% is the right floor.

NEXT ACTION: T07 - evidence quality (the 4 DATA_QUALITY_WARNING names).
