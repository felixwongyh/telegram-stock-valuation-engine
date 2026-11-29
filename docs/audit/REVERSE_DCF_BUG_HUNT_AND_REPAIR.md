# Reverse DCF — Bug Hunter / Self-Repair / Validation Report

**Scope:** `models/reverse_dcf.py` and its projection, expectation and reporting dependencies.
**Baseline:** `main` @ `5e0a5653ce1cc2164de76de556a9ac6e3cd8a866` (dirty tree inherited from prior work, not touched).
**Method:** code deep-dive → real-data matrix on the frozen 123-ticker cache → reproduce → root-cause → minimal repair → regression tests → mutation validation.

## Verdict

Two genuine defects found, repaired and regression-tested. The solver core is sound: the
things most likely to be wrong (input validation, root bracketing, false-`SOLVED`, terminal
value suppression) all held up under adversarial probing. Both defects live *above* the
solve — in how the solved path is summarised and how its derived numbers are reported.

Baseline suite: `1720 passed, 3 skipped`. After repair: `1728 passed, 3 skipped`. Zero
regressions, zero golden-file drift.

---

## Defect 1 (SEV-2) — `implied_fcf_cagr` understated by the factor `(h-1)/h`

**Where:** `forecasts/fcf_projection.py::fcf_cagr_from_projection`

**What was wrong.** The projection returns one FCF per forecast year (`fcf_by_year[0]` is
year 1, `[-1]` is year *h*). The span between the first and last element is therefore
`h - 1` compounding periods, but the function divided the log-ratio by `horizon`:

```python
return (end / start) ** (1 / horizon) - 1        # h periods over a (h-1)-period span
```

**Reproduction.** Feed a constant 10% growth path at a 5-year horizon:

| quantity | value |
|---|---|
| input growth | 10.000% |
| reported | 8.957% |
| error | −1.043 pp (−10.43% relative) |

The scale of the error is exactly `(h-1)/h`, which `log1p(reported)/log1p(g) = 0.8` confirms
analytically rather than by inspection.

**Real-data impact** (corrected values in brackets):

| ticker | horizon | reported | correct | delta |
|---|---|---|---|---|
| MSFT | 5 | 19.32% | **24.71%** | −5.40 pp |
| AVGO | 5 | 27.93% | **36.05%** | −8.12 pp |
| JNJ | 7 | 3.15% | **3.68%** | −0.53 pp |
| UPS | 7 | 2.46% | **2.88%** | −0.42 pp |

The bias is largest exactly where it matters most — a 5-year horizon on a high-growth name
understates by more than 8 percentage points.

**Why it is not cosmetic.** The value is surfaced as **市场隐含 FCF CAGR** and is compared
against **历史 FCF CAGR** and **基础预测 FCF CAGR** in the same block
(`reporting/dashboard.py:1143-1145`). The sibling `ExpectationAnalyzer.forecast_cagr` uses
`(end/start)**(1/n) - 1` over the same kind of series, i.e. a true period CAGR. Two numbers
printed side by side were on different bases, so the reader's comparison — "implied FCF
growth vs forecast FCF growth" — was systematically biased toward "the market is not
demanding much growth".

**Repair.** Divide by the span of the series actually measured, and guard the degenerate
one-element case:

```python
if not fcf_list or horizon < 2 or len(fcf_list) < 2:
    return None
...
return (end / start) ** (1 / (len(fcf_list) - 1)) - 1
```

`horizon < 2` is retained as a span guard (a single year has no period to measure);
the exponent reads the list because the list is what is measured.

---

## Defect 2 (SEV-2) — `implied_operating_margin` presented as market evidence, but is a tautology

**Where:** `models/reverse_dcf.py::_implied_expectations`

**What was wrong.** Every one-at-a-time implied driver is solved with growth *anchored* at
the revenue CAGR that already reproduces the target EV, projected along the DCF's own margin
path centred on `hist_om`. With growth, WACC and terminal growth all fixed, margin is the
only free variable left on a path that is **already at target** — so the solver returns
`hist_om` itself.

The code already knew this. WACC and terminal growth carry a `*_degenerate` flag for
precisely this reason (the comment cites "KR reported implied WACC 9.327% against a base
9.327%"). Operating margin — the driver most exposed to the problem — was omitted from that
loop.

**Measured on the frozen cache:** 34 of 44 solved `implied_operating_margin` values equal
the base margin *exactly*. The 10 that differ are precisely the names where growth has no
root and the normalized-economics path is used, i.e. the cases where margin is genuinely
informative. So the flag must be value-driven, not ticker-driven.

**Why it is not cosmetic.** `reporting/dashboard.py` renders these under
`_单变量隐含解（其余假设固定为基准）:_` ("one-at-a-time implied solves, all other assumptions
held at base"). A margin that merely echoes the DCF input reads as an independent finding —
"the market requires a 41.4% operating margin" — when it is a restatement of the model's own
assumption. That is fabricated evidence, and it is the same failure class the WACC/TG flags
were added to prevent.

**Repair.** Extract the existing marker into a reusable helper and include margin:

```python
def _mark_degenerate_solves(out, pairs):
    for key, base in pairs:
        solved = out.get(key)
        value = getattr(solved, "value", None)
        if value is None or base is None:
            continue
        if abs(value - base) <= max(1e-4, abs(base) * 1e-3):
            out[f"{key}_degenerate"] = True
```

called with all three drivers, and the flag is wired through
`analysis/expectation.py::ImpliedExpectations` so the existing generic renderer
(`getattr(implied, f"{attr}_degenerate", False)`) labels it with
*"与基准一致：当前增速已足以解释股价，该项不构成额外证据"*.

Verified discrimination on real data:

| ticker | implied OM | base OM | flagged | correct? |
|---|---|---|---|---|
| MSFT | 41.377% | 41.377% | True | yes — tautology |
| AVGO | 35.291% | 35.291% | True | yes — tautology |
| AAPL | 39.128% | 28.420% | False | yes — genuine solve |
| TSLA | 49.398% | 9.680% | False | yes — genuine solve |

---

## What was probed and found sound

These were attacked deliberately and did not yield a defect. Recording them matters as much
as the defects: it bounds where the remaining risk is.

**Solver input validation.** NaN / ±inf / negative / zero / 1e300 prices, share counts,
revenue and WACC are all refused with the correct status (`INSUFFICIENT_DATA`,
`DATA_QUALITY_ERROR (NON_FINITE_PROJECTION)`, or `NO_SOLUTION_IN_RANGE`) — never `SOLVED`.
The non-finite residual gate correctly blocks an overflowing projection.

**False `SOLVED`.** Unreachable targets, zero price, non-finite WACC and out-of-band growth
are never reported as solved. `solved_eligibility.py` independently recomputes the root, so a
converged-but-wrong answer fails.

**Multiple roots.** `_scan_roots` is a genuine diagnostic, and `benchmark/report.py`
downgrades a multi-root result to `MULTIPLE_ROOTS` rather than reporting one crossing as the
answer. No multi-root case exists in the 123-ticker cache, so this path is unexercised by
real data — but it is correct by construction and covered by unit tests.

**No missed interior roots.** For all 11 tickers in the `ev_decreasing_in_growth` branch, a
60-point rescan found zero interior roots beyond the reported `n_roots_detected: 0`. The
diagnostics are honest.

**Forward → reverse round trip (Gate D).** Injecting the forward DCF's own per-share value as
the market quote and re-solving recovers the implied CAGR and reconstructs the EV to
`1e-15`–`1e-11` relative error across MSFT, AVGO, JNJ, UPS, XOM, VZ, MCD, GE.

**Forward/reverse projection identity.** The reverse solver's projection at base assumptions
reproduces the forward DCF enterprise value to *exactly* `0.00e+00` on all 10 names tested —
the two models genuinely share one FCF path.

**Financial identities.** `EV = PV(explicit) + PV(TV)`, `Equity = EV − NetDebt`,
`PPS = Equity / Shares` all hold to `0.00e+00`.

**WACC.** Textbook-correct: CAPM `ke`, implied `kd` clamped against the resolved `Rf`,
after-tax `kd × (1−ETR)`, market-value weights, and the clamp kept separate from the raw
value so a floored result is never presented as computed.

**Gordon terminal value.** No silent sign flip on a non-positive terminal FCF (suppressed, not
fabricated); a single `WACC − g` floor; `inflated` flagged. Note: the `inflated` flag is not
propagated into the reverse DCF breakdown — but it is unreachable there, because
`TerminalGrowthCalculator` already caps `tg` at `wacc − 0.005`, and the forward DCF reports
the same condition. Recorded as a latent observation, not a defect.

**Industry gating.** Banks, insurers and REITs are correctly refused; Reverse DCF delegates
applicability to the forward DCF.

**Display-only safety.** `analysis/model_agreement.py` marks Reverse DCF `display_only`
(circular/derived = current price), so it cannot contaminate the consensus median.

---

## Regression and mutation coverage added

| file | test | purpose |
|---|---|---|
| `tests/test_reverse_dcf.py` | `TestImpliedFcfCagrPeriodBasis` (3 tests) | constant-growth recovery at h∈{1,2,5,7,10}, exact `(h-1)/h` exponent regression, agreement with a plain `(end/start)^(1/n)` CAGR |
| `tests/test_reverse_dcf.py` | `TestImpliedOperatingMarginDegeneracy` (3 tests) | flag present iff margin equals base; marker unit-tested for correct/incorrect and for `None`/missing |
| `tests/test_mutation_guards.py` | `test_mutation_fcf_cagr_horizon_basis_is_load_bearing` | reinjects the old `1/horizon` formula and asserts the guards see it |
| `tests/test_mutation_guards.py` | `test_mutation_degenerate_implied_solve_is_flagged` | asserts on the public breakdown, so neutering the call site is what it detects |

**Load-bearing proof.** Both fixes were temporarily reverted and the suite re-run: 6 tests
failed (3 CAGR, 1 margin, 2 mutation guards). Restored: all pass. The guards are not
tautological.

---

## Residual observations (not repaired — out of scope, no user-visible error)

1. **Caliber mismatch between adjacent report lines.** `implied_fcf_cagr` is anchored at
   *projection year 1*; `forecast_cagr` and `historical_cagr` are anchored at *TTM*. Year 1
   sits 7%–59% above the TTM bridge anchor on the names checked (COST 1.59×). This is a
   second, distinct discrepancy from Defect 1 and changing it would redesign the metric's
   meaning. Flagged for a decision rather than altered unilaterally.
2. **`inflated` TV flag not propagated by Reverse DCF.** Unreachable in practice (see above);
   worth propagating defensively if the `tg` clamp ever moves.

## Files changed

- `forecasts/fcf_projection.py` — Defect 1.
- `models/reverse_dcf.py` — Defect 2 (+ extracted `_mark_degenerate_solves`).
- `analysis/expectation.py` — Defect 2 plumbing to the renderer.
- `tests/test_reverse_dcf.py`, `tests/test_mutation_guards.py` — regression + mutation guards.

Golden files (`tests/golden/*.json`) are byte-identical to the pre-existing baseline.
