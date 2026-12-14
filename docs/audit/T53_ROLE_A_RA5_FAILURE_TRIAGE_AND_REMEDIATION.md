# T53 — Role A RA-5 Failure Triage and Targeted Remediation

**Role:** Role A (implementation). This report is for independent Role B review.
**Governing rule:** 宁可少一只 SOLVED，也不能多一只错误的 SOLVED.

**Status:** T53 implementation and triage complete — pending independent Role B review.
**Production Readiness:** BLOCKED (unchanged). **M5:** prohibited.

**Outcome:** all **34** RA-5 failures resolved — **0** production defects, **0** regressions.
Every one is **Category C** (stale test expectation after the legitimate T37 R-3
refusal-taxonomy split). **No production source changed.** Behaviour is unchanged (still
refusals, no SOLVED change); only the tests' expected status *labels* were corrected to the
current contract. Full suite: **4790 passed / 0 failed / 26 skipped**.

---

## 1. Baseline

| Item | Value |
|---|---|
| Repository | `felixwongyh/telegram-stock-valuation-engine` |
| Branch | `agent/t18-a03-m5-phase1a-fix2` |
| HEAD | `4f617bc` (unchanged) |
| Shallow clone | yes |
| Working tree at start | T47+T49+T51 uncommitted; T48/T50/T52 reviews untracked; no T53 changes |
| M5 started | no |

The 34 RA-5 failures are exactly the T42/T44/T46/T48/T50/T52 baseline set (unchanged names).

---

## 2. Root cause (single, shared)

The **T37 R-3 refusal-taxonomy split** (`models/reverse_dcf.py::classify_economic_refusal`,
documented in `config.py`) replaced two conflated statuses with specific ones:

- `DATA_QUALITY_ERROR` (retained only for backward compat; **never emitted**) →
  `NON_FINITE_PROJECTION` (numerical domain) / `EVIDENCE_MISMATCH` (evidence).
- `DATA_INCONSISTENT` (FCF caliber) → `FCF_RECONCILIATION_UNCERTAINTY` /
  `NEGATIVE_BASE_FCF_CAPEX_CYCLE` / `HISTORICAL_INPUT_UNVERIFIED` / `NON_FINITE_PROJECTION`.

Verified: `grep` shows **no production module emits** `DATA_QUALITY_ERROR` or
`DATA_INCONSISTENT` (`DATA_INCONSISTENT` survives only as a dead label in
`reporting/dashboard.py:45`). The **newer** T37/T39/T41 tests assert the split statuses and
pass. The **older** pre-T37 tests assert the retired labels and fail. This is stale-test debt,
not a behavioural regression.

**Behaviour is unchanged.** Every affected case is still a refusal (non-SOLVED); only the
status label differs. Verified per case below.

---

## 3. Classification of all 34 failures

All **Category C** (outdated test expectation; production contract legitimately changed and
documented). Sub-classes:

- **C1** — `DATA_QUALITY_ERROR` → `NON_FINITE_PROJECTION` (non-finite numerical domain).
- **C2** — `DATA_INCONSISTENT` → the specific economic-gate refusal
  (`NEGATIVE_BASE_FCF_CAPEX_CYCLE` / `FCF_RECONCILIATION_UNCERTAINTY` /
  `HISTORICAL_INPUT_UNVERIFIED`).
- **C3** — report-layer explanation label (t11).
- **C4** — consequence: t10's baseline-copy runs the t02/t05/t06 subset.

| # | Test (file::test) | Class | Old expected | Actual (verified) |
|---|---|---|---|---|
| 1-3 | `test_non_finite_chain.py::test_solver_never_runs_on_non_finite_wacc[nan/pos_inf/neg_inf]` | C1 | DATA_QUALITY_ERROR | NON_FINITE_PROJECTION |
| 4-6 | `…::test_solver_never_runs_on_non_finite_terminal_growth[nan/pos_inf/neg_inf]` | C1 | DATA_QUALITY_ERROR | NON_FINITE_PROJECTION |
| 7-9 | `…::test_solver_never_runs_on_non_finite_target[nan/pos_inf/neg_inf]` | C1 | DATA_QUALITY_ERROR | NON_FINITE_PROJECTION |
| 10 | `…::test_residual_gate_rejects_nan_residual_directly` | C1 | DATA_QUALITY_ERROR | NON_FINITE_PROJECTION |
| 11 | `…::test_residual_gate_catches_interior_overflow_with_finite_endpoints` | C1 | DATA_QUALITY_ERROR | NON_FINITE_PROJECTION |
| 12 | `…::test_overflowing_product_of_finite_inputs_is_refused` | C1 | DATA_QUALITY_ERROR | NON_FINITE_PROJECTION |
| 13-14 | `…::test_finite_input_overflowing_projection_is_data_quality_error[1e308/1e307]` | C1 | DATA_QUALITY_ERROR | NON_FINITE_PROJECTION |
| 15 | `…::test_zero_base_fcf_is_refused_by_the_economic_gate` | C2 | DATA_INCONSISTENT | NEGATIVE_BASE_FCF_CAPEX_CYCLE |
| 16 | `test_false_solved_prevention.py::test_zero_revenue_has_no_root` | C1 | {DATA_QUALITY_ERROR, NO_SOLUTION_IN_RANGE, INSUFFICIENT_DATA} | NON_FINITE_PROJECTION |
| 17 | `…::test_solver_refuses_non_finite_target` | C1 | DATA_QUALITY_ERROR | NON_FINITE_PROJECTION |
| 18 | `…::test_solver_refuses_non_finite_wacc` | C1 | DATA_QUALITY_ERROR | NON_FINITE_PROJECTION |
| 19 | `test_mutation_guards.py::test_mutation_non_finite_wacc_rejected` | C1 | DATA_QUALITY_ERROR | NON_FINITE_PROJECTION |
| 20-21 | `test_share_class_basis_gate.py::…test_healthy_counts_still_produce_implied_expectations[MSFT/GOOGL]` | C2 | {Solved, Data Inconsistent} | FCF Reconciliation Uncertainty (MSFT) / Negative Base FCF (GOOGL) |
| 22 | `test_reporting_integrity_repair.py::…test_reverse_dcf_charges_sbc_exactly_once` | C2 | {SOLVED, DATA_INCONSISTENT} | FCF Reconciliation Uncertainty |
| 23-29 | `stress/test_t02_reverse_correctness.py::test_non_finite_target_is_data_quality_error[nan/inf/-inf/None/x]` (5) + `test_non_finite_wacc_or_tg_is_data_quality_error[nan-0.03/0.09-inf]` (2) | C1 | DATA_QUALITY_ERROR | NON_FINITE_PROJECTION |
| 30 | `stress/test_t06_extreme_inputs.py::test_overflowing_market_cap_is_data_quality_error` | C1 | DATA_QUALITY_ERROR | NON_FINITE_PROJECTION |
| 31 | `stress/test_t05_market_regime.py::test_clamped_wacc_is_disclosed_in_breakdown_and_report` | C2 | {Solved, Data Inconsistent} | Negative Base FCF |
| 32 | `stress/test_t05_market_regime.py::test_clamp_does_not_change_solved_status` | C2 | {Solved, Approximate, No Solution In Range, Data Inconsistent} | FCF Reconciliation Uncertainty |
| 33 | `stress/test_t11_regression.py::test_data_errors_are_explained_by_the_economic_gate` | C3 | reason ∈ {"Data Inconsistent","Data Quality Error"} | reason = `SOLVER_DATA_ERROR(Negative Base FCF …)` / `SOLVER_DATA_ERROR(FCF Reconciliation Uncertainty …)` |
| 34 | `stress/test_t10_mutation.py::test_unmutated_copy_passes_baseline` | C4 | baseline copy exit 0 | failed only because the copy's subset (t02/t05/t06) carried the same stale tests |

**Independent data verification (proves the new statuses are correct, not a data defect):**
- MSFT: `ttm_fcf=59.957B`, `base_fcf=47.401B` (positive) → `FCF_RECONCILIATION_UNCERTAINTY` (caliber mismatch, not a negative base).
- GOOGL: `base_fcf=−10.662B` (**genuinely negative** after SBC normalization) → `NEGATIVE_BASE_FCF_CAPEX_CYCLE` (correct).
- DUK: `final_status_reason` = `SOLVER_DATA_ERROR(Negative Base FCF (CapEx/Investment Cycle)); …` — the report names the contract.

---

## 4. Production impact

**None.** All 34 cases are refusals before and after; no case changed from refused→SOLVED or
SOLVED→refused. The change is purely which refusal **label** a test expects. Confirmed:
- The frozen 50-stock trial is **identical** to T45/T47/T48/T50/T52: 19 Solved / 9 FCF
  Reconciliation Uncertainty / 9 No Solution / 3 Negative Base FCF / 1 Historical Input
  Unverified / 9 routed-out, 0 errors.
- No production module was modified (`analysis/evidence_context_builder.py` md5 `6b49d8b8…`
  and `analysis/metric_reconciliation.py` md5 `c1cd3ed4…` are the unchanged T51/T49 states).

---

## 5. Changes made (tests only; 9 files, +45 / −21)

| File | Change |
|---|---|
| `tests/test_non_finite_chain.py` | 7× `DATA_QUALITY_ERROR`→`NON_FINITE_PROJECTION`; 1× `DATA_INCONSISTENT`→`NEGATIVE_BASE_FCF_CAPEX_CYCLE` |
| `tests/test_false_solved_prevention.py` | 3× `DATA_QUALITY_ERROR`→`NON_FINITE_PROJECTION` (incl. the acceptable-set) |
| `tests/test_mutation_guards.py` | 1× `DATA_QUALITY_ERROR`→`NON_FINITE_PROJECTION` |
| `tests/test_share_class_basis_gate.py` | accepted-set: retired `Data Inconsistent` → the 3 split statuses |
| `tests/test_reporting_integrity_repair.py` | accepted-set: `DATA_INCONSISTENT` → the 3 split statuses (SBC-once assertion preserved) |
| `tests/stress/test_t02_reverse_correctness.py` | 2× `DATA_QUALITY_ERROR`→`NON_FINITE_PROJECTION` |
| `tests/stress/test_t06_extreme_inputs.py` | 1× `DATA_QUALITY_ERROR`→`NON_FINITE_PROJECTION` |
| `tests/stress/test_t05_market_regime.py` | 2 accepted-sets: retired `Data Inconsistent` → the 3 split statuses |
| `tests/stress/test_t11_regression.py` | "explained DATA_ERROR" now accepts every named refusal contract (8 labels); still flags an unexplained DATA_ERROR |

**No assertion weakened:** every strict `==`/`is` was retargeted to the **exact** current
status; every `in (...)` set replaced the retired conflated label with its **exact** splits
(the sets already permitted `Solved` by design, so SOLVED-acceptance is unchanged). No test
deleted, no `skip`/`xfail` added, no tolerance changed, no production boundary touched.

---

## 6. Tests before / after

| Suite | Before | After |
|---|---|---|
| RA-5 non-stress (5 files) | 22 failed / 200 passed | **222 passed / 0 failed** |
| RA-5 stress (t02+t06+t05+t11) | 11 failed / 42 passed | **53 passed / 0 failed** |
| RA-5 t10 | 1 failed / 17 passed | **18 passed / 0 failed** |
| **RA-5 total** | **34 failed** | **0 failed** |
| Accepted controls (T51+T49+T33/T35/T37×5/T39/T41/T43/T47×3/T18) | 384 passed | **384 passed** |
| Full suite — top-level (excl. stress/audit) | — | **2934 passed / 22 skipped / 0 failed** |
| Full suite — `tests/audit/` | — | **1673 passed / 3 skipped / 0 failed** |
| Full suite — `tests/stress/` (excl. t10) | — | **165 passed / 1 skipped / 0 failed** |
| Full suite — t10 (run separately) | — | **18 passed** |
| **Full suite total** | 34 failed / 4756 passed / 26 skipped | **4790 passed / 0 failed / 26 skipped** |

Total test count unchanged (4816): the 34 failures became 34 passes; no test added/removed.
Skipped are reported separately (not counted as passed). The full suite was run in chunks to
avoid the memory-restart harness behaviour; each chunk completed (`exit 0`), and t10 was run
alone and completed in 196 s.

---

## 7. Remaining unresolved failures

**None.** 0 failed across the full suite. `DATA_QUALITY_ERROR` / `DATA_INCONSISTENT` now
appear in tests only in docstrings/comments (and one unrelated API test string that passes),
never as a live assertion on a retired status.

---

## 8. Modularization assessment

No modularization performed (per task scope; no directly demonstrated need in T53 — the t10
harness completed in 196 s without a restart this round). The large files remain candidates
for a **future, separate** task: `analysis/final_qualification.py` (1728), 
`analysis/evidence_context_builder.py` (1612), `analysis/metric_reconciliation.py` (1115).
Any split must preserve public import paths and pass behaviour-equivalence tests; the
existing `wacc.py` lazy-import workaround shows the circular-import risk is real. **Not
recommended within T53.**

---

## 9. Production readiness assessment

**BLOCKED (unchanged).** T53 is test-maintenance only; it changes no production behaviour and
removes no blocker. Still blocking production:
1. M3 annual-concept mapping composer — absent.
2. TTM SEC extraction + balance-sheet SEC extraction — not built.
3. Production evidence-ingestion wiring — not wired (`UNAVAILABLE_NO_EVIDENCE`).
4. Production signer provisioning — `UNAVAILABLE_NO_KEY`.
(RA-5 is now closed.)

Acceptance of T53 is **not** production readiness. **M5 remains prohibited.**

---

## 10. Files inspected / changed

- **Inspected:** `models/reverse_dcf.py` (`classify_economic_refusal`), `config.py`
  (`SolverStatus`), `benchmark/report.py` (`_STATUS_MAP`, `_final_status`),
  `analysis/final_qualification.py` (`reason_text`), `data/nwc_utils.py`, and the 9 RA-5 test
  files.
- **Changed:** the 9 RA-5 test files listed in §5. **No production source changed.**
- **New:** this report + `docs/audit/T53_PROGRESS.md`.

---

## 11. Confirmations

No commit / push / merge / PR / deploy; no key provisioned; no M3/TTM/BS/M5 work; frozen
trial inputs unchanged. No production source or qualification boundary modified.

---

### Test commands and results

```
pytest tests/test_non_finite_chain.py test_false_solved_prevention.py test_share_class_basis_gate.py \
       test_reporting_integrity_repair.py test_mutation_guards.py                 -> 222 passed
pytest tests/stress/test_t02 t06 t05 t11                                          -> 53 passed
pytest tests/stress/test_t10_mutation.py                                          -> 18 passed
pytest <T51+T49+T33/T35/T37×5/T39/T41/T43/T47×3/T18>                              -> 384 passed
pytest tests/ --ignore=tests/stress --ignore=tests/audit                          -> 2934 passed / 22 skipped
pytest tests/audit/                                                               -> 1673 passed / 3 skipped
pytest tests/stress/ --ignore=t10                                                 -> 165 passed / 1 skipped
/tmp/t53_trial.py (frozen 50)   -> 19 Solved / 9 FCF / 9 NoSolution / 3 NegBase / 1 Hist / 9 None; 0 errors
```

**Report SHA256:** recorded below (of the body above).

**Report SHA256 (of the body above):** `763af3d83b7810aef415bafaebbb270e725d05b7b3e9cb5d2e3dfc7348594e3e`
