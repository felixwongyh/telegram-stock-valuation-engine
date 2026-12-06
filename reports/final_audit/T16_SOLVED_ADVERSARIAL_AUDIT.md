# T16 Phase 3 — Independent SOLVED Adversarial Audit

AUDIT DATE: 2026-12-03
BASE COMMIT: `78fa76c`
SUITE: `tests/audit/test_t16_adversarial_solved.py` — **18 passed, 6 xfailed**
METHOD: an independent **allowlist** oracle written from the requirement, not from
production code. A case is expected SOLVED only if every positive condition holds;
anything else must not be SOLVED. Production is then compared against it.

## 1. The oracle (independent of production)

`oracle_is_solved()` returns True only when **all** hold:
no fetch error; `rd_status == "Solved"`; `converged is True`; not `multiple_roots`;
finite residual `<= 1e-4`; `rd_growth_band_verdict == WITHIN_BASE_BAND`; finite
implied CAGR.

This is the opposite shape to production's `_final_status`, which is a blacklist
with `return SOLVED` as the default. The oracle fails closed; production fails open.

## 2. Report-layer cases (17)

| Case | Expected | Production | Verdict |
|---|---|---|---|
| correct solved | SOLVED | SOLVED | true SOLVED |
| no root on negative base | not | NO_SOLUTION_MATHEMATICAL | true unsolved |
| out of band | not | SOLVED_OUTSIDE_ECONOMIC_BAND | true unsolved |
| extreme growth | not | SOLVED_OUTSIDE_ECONOMIC_BAND | true unsolved |
| data quality warning | not | DATA_QUALITY_WARNING | true unsolved |
| not converged | not | NON_CONVERGENT | true unsolved |
| residual above bar (not converged) | not | NON_CONVERGENT | true unsolved |
| nan residual | not | DATA_ERROR | true unsolved |
| multiple roots | not | MULTIPLE_ROOTS | true unsolved |
| convergence unrecorded | not | NON_CONVERGENT | true unsolved |
| fetch error | not | DATA_ERROR | true unsolved |
| no rd_status, no routing | not | DATA_ERROR | true unsolved |
| **no root in expanded range** | not | **SOLVED** | **FALSE SOLVED** |
| **missing band verdict** | not | **SOLVED** | **FALSE SOLVED** |
| **unknown band verdict** | not | **SOLVED** | **FALSE SOLVED** |
| **nan cagr** | not | **SOLVED** | **FALSE SOLVED** |
| **inf cagr** | not | **SOLVED** | **FALSE SOLVED** |

The last five are **T16-01**: `_final_status` does not validate the implied CAGR's
finiteness, and does not handle `NO_ROOT_IN_EXPANDED_RANGE` or an absent/unknown
verdict. All five fall through to `return SOLVED`. They are recorded as strict
`xfail` so the moment they are fixed the audit suite fails and forces an update.

## 3. Pipeline cases (6) — corrupted real snapshots through the real pipeline

Control: a patch that only `deepcopy`s reproduces the baseline exactly
(16.3647% → 16.3647%, same status), so the harness is sound and mutations are real.

| Corruption | Baseline | Result | Verdict |
|---|---|---|---|
| stale financial data (period_end 2019) | OUTSIDE 16.36% | OUTSIDE 16.36% | **no staleness guard** — identical |
| missing shares outstanding | OUTSIDE | DATA_ERROR | correctly blocked |
| missing net debt | OUTSIDE 16.36% | OUTSIDE 15.68% | solved anyway (no-debt assumption) |
| **currency mismatch (fin USD, market EUR)** | OUTSIDE 16.36% | **SOLVED 14.70%** | **FALSE SOLVED** |
| share count 1000x | OUTSIDE | NO_SOLUTION | correctly blocked |
| price 1000x (unit error) | OUTSIDE | NO_SOLUTION | correctly blocked |

Two real problems:

**T16-03 (HIGH) — no currency guard.** Changing only `market.currency` to EUR
moves implied growth 16.36% → 14.70% and flips the verdict from OUTSIDE to SOLVED.
There is no FX conversion and no currency-consistency check anywhere
(`grep -rn currency models/reverse_dcf.py` → no logic; no `fx_rate`/`exchange_rate`
symbol exists). The current 49-ticker universe is all-USD so it is latent here, but
any ADR, or any vendor record whose financial statements and quote differ in
currency, produces a confidently wrong SOLVED.

**T16-04 (MEDIUM) — no staleness guard.** Setting the financial period end to
2019 changes nothing: same 16.36% CAGR, same status. `data_as_of` is hashed into a
snapshot id but never compared against a freshness limit. Stale fundamentals are
indistinguishable from current ones.

## 4. Real universe — oracle vs production (49 tickers)

| Metric | Count |
|---|---|
| tickers audited | 49 |
| production SOLVED | 17 |
| oracle SOLVED | 17 |
| **disagreements** | **0** |
| true SOLVED | 17 |
| false SOLVED | **0** |
| true unsolved (not SOLVED, and oracle agrees) | 32 |
| false unsolved (oracle SOLVED, production not) | **0** |

Status distribution: SOLVED 17, OUTSIDE_ECONOMIC_BAND 10, NO_SOLUTION 9,
MODEL_NOT_APPLICABLE 9, DATA_QUALITY_WARNING 4.

**False-SOLVED count on the frozen universe: 0 / 49.** The adversarial defects in
§2–§3 are latent on this dataset: the report-layer holes need a `Solved` raw status
paired with an unhandled verdict (no ticker has that today), and the currency bug
needs a non-USD mismatch (none exists today).

## 5. Evidence and data failures (not counted as SOLVED)

- **Evidence failures:** 5 report-layer cases (missing/unknown verdict) — T16-01.
- **Data failures:** stale fundamentals accepted silently — T16-04; currency
  mismatch accepted — T16-03.
- **Model failures:** none found; non-convergence, multiple roots, residual, and
  non-finite residual are all correctly refused.
- **Reporting failures:** T16-01 default-allow; plus the skipped whole-run tests
  from Phase 1 (A-01/A-02).

## 6. Method notes (errors I made and corrected)

1. First pipeline harness mutated a dict; the data is a `FinancialData` object, so
   every mutation was a silent no-op and all six cases returned the baseline. Caught
   because a 100%-identical result set is not credible. Fixed to mutate attributes,
   with an in-harness assertion that each mutation applied.
2. First KI-03 test asserted a substring was present in the serialized blob — would
   pass with a `None` value. Rewritten to typed assertions.
3. The `residual above bar` case was mis-specified (`converged=True` with a large
   residual), which production legitimately resolves to SOLVED. It was my spec bug,
   not a defect; corrected to `converged=False`.

## 7. Counts and denominators (explicit)

| Denominator | n |
|---|---|
| report-layer adversarial cases | 17 |
| pipeline corruption cases | 6 |
| frozen tickers audited | 49 |
| **total independent cases** | **72** |
| confirmed false-SOLVED (latent, synthetic) | 6 (5 report-layer + 1 currency) |
| confirmed false-SOLVED on real data | **0** |
