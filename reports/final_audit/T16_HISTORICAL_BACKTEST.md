# T16 Phase 5 — T09 Historical Backtest Claim

AUDIT DATE: 2026-12-03
BASE COMMIT: `ac9aad8`

## 1. What T09 actually is

`tests/stress/test_t09_solved_eligibility.py` does **not** backtest anything. It
drives `check_solved_eligibility` with a fully-passing baseline and breaks one of
the ten clauses at a time, requiring the gate to fail and name the clause. That is
an **eligibility gate** test. It is a good test; it is not a historical backtest.

## 2. Is this honestly disclosed? Partly — and the stated reason is wrong

`docs/agent_state/TASK_QUEUE.md` and `CURRENT_STATE.md` both say a true backtest
"remains NOT DONE", which is honest about the *gap*. But both give the reason as:

> "no historical price series exists in the frozen snapshot" /
> "the frozen snapshot contains one point in time per ticker, so there is no price
> history to backtest against."

**That reason is factually false.** Measured across the 49 tickers in the frozen
snapshot:

| Series | Depth |
|---|---|
| `historical_prices` (monthly) | min 59, median 121, max 121 — **present for all 49** |
| `annual_income` / `balance_sheet` / `cashflow` | min 4, median 4, max 5 periods |

So the snapshot is *not* single-point-in-time. It carries roughly ten years of
monthly prices and four to five annual fundamental periods per ticker.

## 3. What a real backtest would actually require

A genuine point-in-time backtest needs, for each as-of date `t`:

1. price at `t` — **available** (monthly series);
2. fundamentals that were *known* at `t` — annual statements are present, but they
   are the **latest restated** values, not a point-in-time vintage. Using FY2025
   figures to value a 2019 decision is look-ahead bias;
3. a mapping from fiscal period end to "publicly available" date — **absent**.

So the blocker is (2)+(3): **point-in-time fundamental vintages**, not prices. The
project's conclusion (no true backtest) is right; its stated reason (no price
history) is wrong, and wrong reasons are how a gap quietly becomes permanent.

## 4. Additional finding — the eligibility gate does not close T16-01

T09's premise is that `check_solved_eligibility` is "the last line of defence
against a false SOLVED". Measured directly:

| `growth_band_verdict` | `ok` |
|---|---|
| `SOLVED_WITHIN_BASE_BAND` | True |
| `SOLVED_OUTSIDE_BASE_BAND` | True |
| `SOLVED_EXTREME_GROWTH` | True |
| `DATA_QUALITY_WARNING` | True |
| `NEGATIVE_BASE_FCF_NO_VALID_ROOT` | True |
| `NO_ROOT_IN_EXPANDED_RANGE` | True |
| `None` | **False** |

Clause 10 (`band_and_root_recorded`) only requires the verdict to be **not None**.
Every non-None verdict passes, including the two "no valid root" verdicts. So the
gate cannot catch the T16-01 hole; it is not the independent backstop the T09
docstring claims. This reinforces T16-01: the only thing standing between a
`NO_ROOT_IN_EXPANDED_RANGE` verdict and a SOLVED report is the solver's own
promotion logic, not an independent check.

## 5. Classification

- **T09 scope substitution:** disclosed, but with an incorrect justification.
  Reclassified as **documentation defect (LOW)**, not a silent overclaim.
- **No historical backtest exists:** confirmed. T09 cannot substitute for it.
- **Eligibility gate is weaker than its docstring claims:** **T16-05 (MEDIUM)** —
  clause 10 does not verify the verdict is a *solving* verdict.

## 6. Bottom line

T09 does what it does correctly, and the project does not claim a backtest was
performed. But the written justification for skipping the backtest is wrong
(prices exist; point-in-time fundamentals do not), and the eligibility gate it
offers as the substitute does not actually block the false-SOLVED class from
Phase 3. Both are recorded so the gap is not mistaken for "nothing more could be
done".
