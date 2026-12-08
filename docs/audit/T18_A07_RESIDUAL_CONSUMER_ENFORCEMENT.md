# T18-A07 — Residual market-data consumer enforcement & cross-model integrity

Baseline: `98149e8` (T18-A06). Branch: `agent/t18-a03-m4-remediation`.
Parent of baseline: `b81e64e`. `main` (`730702d`) is untouched.

## 1. Problem

T18-A06 hardened the *named* price surfaces — the dashboard market section, the
scenario/sensitivity entry points, the benchmark status map and model agreement.
It did not touch the consumers that quietly read `data.market.current_price` and
turned it into a price-relative **verdict**:

| # | Consumer | What it did with an untrusted price |
|---|----------|--------------------------------------|
| D6 | `build_valuation_verdict` | Emitted a 高估/低估 headline and a "中位估值 vs 当前价" comparison |
| D5 | `ExpectationAnalyzer.implied_expectations` | Inverted the price into implied growth/margin/WACC |
| V7 | `MonteCarloSimulator.run` / `run_bank` | Reported `P(intrinsic > price)` and over/under-valuation probabilities |
| D3 | `ModelAgreementAnalyzer` | Printed "当前价格 vs 中位估值" and used `market.as_of` (fetch time) as the valuation date |
| O4 | `benchmark/collector.py` / `report.py` | Captured no price-basis provenance; could report SOLVED for a blocked price |

A reverse DCF solves for the growth that justifies the *price*. If the price is
provably future-dated or stale, every one of the outputs above is a number built
on a target we refused to trust — yet each was rendered as if verified. This is
the exact failure the governing principle forbids: 宁可少一只 SOLVED，也不能多一只错误的
SOLVED.

## 2. Root cause found during remediation

The four new consumer call sites initially called
`output_qualification(data)` **without a valuation cutoff**. With
`valuation_cutoff=None`, `assess_price_basis` skips *every* temporal check (there
is no "now" to compare against), so a future-dated quote silently returned
`QUALIFIED`. The gate was present but toothless.

Fix: `analysis/price_basis_qualification.py` gains `output_qualification_now(data)`,
which pins the cutoff to the real clock — the same default
`models.base.price_basis_gate` already uses. All four consumers now call it.
This keeps a single source of truth for the rule (no re-derivation) while making
it actually bite on live output surfaces.

## 3. Changes

- `analysis/price_basis_qualification.py`: `output_qualification_now()` (cutoff
  defaults to `datetime.now(utc)`); exported.
- `reporting/verdict_intuition.py`: `_apply_price_qualification()` closure invoked
  on **both** return paths of `build_valuation_verdict`. BLOCKED replaces the
  price-relative headline/comparison with an explicit "当前价基准不可信" refusal;
  UNVERIFIABLE flags the card.
- `analysis/expectation.py`: `implied_expectations` consults
  `result.is_price_basis_blocked` / `price_basis.blocks_per_share` and returns an
  `ImpliedExpectations` with the implied numbers withheld, mirroring the existing
  share-basis refusal.
- `simulation/monte_carlo.py`: `MonteCarloResult.qualification` +
  `.price_timestamp`; `_price_basis(data)` resolves the four-state qualification
  once; `run`/`run_bank` return an explicit refusal (`n_simulations=0`) on
  BLOCKED; probability notes carry an "未核实 / 无法确认" marker.
- `reporting/dashboard.py`: MC probability blocks annotate qualification; a
  refused (n=0) non-bank MC states "已撤下" with the reason instead of falling
  silent; `_gap_section` gains a `pq` parameter (BLOCKED withholds the implied
  gap, UNVERIFIABLE flags it); `_implied_section` already threaded `pq`.
- `analysis/model_agreement.py`: `_comparability_gate` uses the genuine quote
  timestamp (not fetch time) as the valuation date; the price-vs-median note is
  withheld on BLOCKED and flagged on UNVERIFIABLE.
- `benchmark/collector.py`: `TickerFacts.price_timestamp` +
  `.price_qualification`, captured from the market snapshot.
- `benchmark/report.py`: `TickerReport.price_timestamp` + `.price_qualification`;
  `_final_status` demotes a `price_qualification == "blocked"` row to
  `DATA_ERROR` regardless of upstream status — the same defence-in-depth shape as
  the existing `currency_mismatch` guard.

## 4. What is NOT changed

- No weakening of A01–A06. SOLVED semantics are unchanged for a *qualified*
  price. Only a **blocked** price (a definite temporal violation) demotes a
  solve; an **unverifiable** price is carried on the row and flagged, never
  silently demoted (under-claiming is preferred to a false demotion that would
  erase a legitimate solve).
- `main` (`730702d`) is untouched. No reset / force-push / history rewrite.

## 5. Tests

`tests/audit/test_t18_a07_residual_consumer_enforcement.py` — 24 adversarial
tests exercising the real production paths:

- D6 verdict: blocked withholds comparison; unverifiable flags; qualified clean.
- D5 implied expectations: blocked withholds numbers; qualified not refused.
- V7 MC: `run`/`run_bank` refuse on block; qualification carried; helper records
  timestamp.
- D3 agreement: comparability reference date is the quote instant; blocked omits
  the price note.
- O4 benchmark: collector fields exist; report demotes blocked→DATA_ERROR;
  allows SOLVED when qualified; `build_report` tally reflects the demotion.
- Dashboard MC annotation (unverifiable/blocked/qualified) + gap section.
- Two mutation tests proving the MC gate and the verdict gate are load-bearing
  (removing them leaks probabilities / a price-relative headline).

## 6. Residual limitations

- A **blocked** price is the only state that demotes a solve. A missing quote
  timestamp (UNVERIFIABLE) is flagged but non-blocking by design — a live quote
  is legitimately timestamp-less in this repo, and demoting it would erase
  legitimate solves. This is a deliberate under-claim trade-off, not an oversight.
- The §14 benchmark report is a JSON row set (`asdict`); there is no separate
  markdown table renderer, so the new fields surface as row fields rather than
  table columns. Verified end-to-end via `build_report`.
