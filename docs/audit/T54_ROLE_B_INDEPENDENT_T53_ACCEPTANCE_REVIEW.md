# T54 — ROLE B INDEPENDENT T53 ACCEPTANCE AUDIT

**Task:** T54 — independent audit of T53 (RA-5 failure triage: nine test files retargeted from
obsolete refusal-status expectations to the T37 R-3 split statuses).
**Mode:** read-only independent acceptance audit. No production source or test was modified;
mutations were applied to test files only, immediately reverted and hash-verified.
**Governing rule:** 宁可少一只 SOLVED，也不能多一只错误的 SOLVED.

---

## 1. Repository integrity

- Repository: `telegram-stock-valuation-engine`; branch `agent/t18-a03-m5-phase1a-fix2`.
- HEAD: `4f617bc848ddb6f7145b5c481961d43c5872fde1` (shallow clone; unchanged by T53/T54).
- Working tree (uncommitted, carried from prior tasks): `M CHANGELOG.md`,
  `M analysis/evidence_context_builder.py`, `M analysis/metric_reconciliation.py`, and the
  **9 T53 test files**; untracked T47–T53 source/tests/docs.
- T53 modified files (verified via `git diff --stat`): exactly the nine test files —
  `tests/stress/test_t02_reverse_correctness.py`, `tests/stress/test_t05_market_regime.py`,
  `tests/stress/test_t06_extreme_inputs.py`, `tests/stress/test_t11_regression.py`,
  `tests/test_false_solved_prevention.py`, `tests/test_mutation_guards.py`,
  `tests/test_non_finite_chain.py`, `tests/test_reporting_integrity_repair.py`,
  `tests/test_share_class_basis_gate.py` — **9 files, +45 / −21**.
- T53 report: `docs/audit/T53_ROLE_A_RA5_FAILURE_TRIAGE_AND_REMEDIATION.md`.
  Full-file sha256 `33361a22…`; body sha256 (file minus last 2 lines) `763af3d8…` —
  **matches the report's own claimed body hash exactly**.
- **Production source not modified by T53 (verified by md5):**
  `analysis/evidence_context_builder.py` md5 `6b49d8b85890404bbb7968c31e823afa`
  and `analysis/metric_reconciliation.py` md5 `c1cd3ed41b24bab3a2e49872ce6c2583`
  — both equal the unchanged T51/T49 states T53 claimed. The two production `M` files are
  prior-task work, not T53.

No commit / push / merge / PR / deploy; no key provisioned; no M3/M5 started.

---

## 2. Critical audit A — all 34 historical failures

Independently reconstructed from the pre-T53 failing distribution (7 `t02`, 2 `t05`,
1 `t06`, 1 `t10`, 1 `t11`, 3 `false_solved`, 1 `mutation_guards`, 15 `non_finite_chain`,
1 `reporting_integrity`, 2 `share_class` = 34) and the T53 diff. Every case is a refusal
before and after; only the label changed. All 34 now pass (see §7). Compact mapping
(grouped; each group's members independently confirmed by `git diff` and reproduction):

| # | Original test (group) | Old expectation | New expectation | Actual production result | Refusal preserved? |
|---|---|---|---|---|---|
| 1–15 | `non_finite_chain` (9 strict `==` non-finite + 5 overflow/residual + 1 zero-base-FCF) | `DATA_QUALITY_ERROR` (×14), `DATA_INCONSISTENT` (×1) | `NON_FINITE_PROJECTION` (×14), `NEGATIVE_BASE_FCF_CAPEX_CYCLE` (×1) | Non-finite → `NON_FINITE_PROJECTION`; FCF=0 → `NEGATIVE_BASE_FCF_CAPEX_CYCLE` | ✅ Yes (implied_cagr None) |
| 16 | `false_solved::test_zero_revenue_has_no_root` | set incl. `DATA_QUALITY_ERROR` | set incl. `NON_FINITE_PROJECTION` | `NON_FINITE_PROJECTION` | ✅ Yes (still a refusal set) |
| 17–18 | `false_solved::test_solver_refuses_non_finite_{target,wacc}` | `DATA_QUALITY_ERROR` | `NON_FINITE_PROJECTION` | `NON_FINITE_PROJECTION` | ✅ Yes (g None) |
| 19 | `mutation_guards::test_mutation_non_finite_wacc_rejected` | `DATA_QUALITY_ERROR` | `NON_FINITE_PROJECTION` | `NON_FINITE_PROJECTION` | ✅ Yes (g None) |
| 20–21 | `share_class::…[MSFT/GOOGL]` | {`Solved`, `DATA_INCONSISTENT`} | {`Solved`, FCF Uncertainty, Neg Base FCF, Hist Input} | MSFT `FCF_RECONCILIATION_UNCERTAINTY`; GOOGL `NEGATIVE_BASE_FCF_CAPEX_CYCLE` | ✅ Yes (refused; `Solved` was already allowed by design) |
| 22 | `reporting_integrity::test_reverse_dcf_charges_sbc_exactly_once` | {`SOLVED`, `DATA_INCONSISTENT`} | {`SOLVED`, 3 split statuses} | `FCF_RECONCILIATION_UNCERTAINTY` (SBC-once preserved) | ✅ Yes |
| 23–29 | `stress/t02` non-finite target/wacc/tg (7 params) | `DATA_QUALITY_ERROR` | `NON_FINITE_PROJECTION` | `NON_FINITE_PROJECTION` | ✅ Yes |
| 30 | `stress/t06::test_overflowing_market_cap_is_data_quality_error` | `DATA_QUALITY_ERROR` | `NON_FINITE_PROJECTION` | `NON_FINITE_PROJECTION` | ✅ Yes |
| 31 | `stress/t05::test_clamped_wacc_is_disclosed…` | {`Solved`, `DATA_INCONSISTENT`} | {`Solved`, 3 split statuses} | DUK `NEGATIVE_BASE_FCF_CAPEX_CYCLE` | ✅ Yes |
| 32 | `stress/t05::test_clamp_does_not_change_solved_status` | {`Solved`,`Approximate`,`NoSolution`,`DATA_INCONSISTENT`} | same + 3 split statuses | MSFT `FCF_RECONCILIATION_UNCERTAINTY` | ✅ Yes |
| 33 | `stress/t11::test_data_errors_are_explained_by_the_economic_gate` | reason ∈ {“Data Inconsistent”,“Data Quality Error”} | reason ∈ 8 named refusal contracts | `SOLVER_DATA_ERROR(<refusal>)` | ✅ Yes (DATA_ERROR) |
| 34 | `stress/t10::test_unmutated_copy_passes_baseline` | baseline copy exit 0 | (same; copy of t02/t05/t06 now green) | n/a (harness) | ✅ Yes |

Each case: the retired status is never emitted (see §3), so the old strict/`in` assertion
would fail and the new one passes. **No case changed from refused→SOLVED or SOLVED→refused.**

---

## 3. Critical audit B — refusal taxonomy correctness

`config.py` `SolverStatus` defines both retired labels (`DATA_QUALITY_ERROR`,
`DATA_INCONSISTENT`) and the split statuses. **Neither retired label is emitted anywhere in
production** (`grep` over non-test source: `DATA_QUALITY_ERROR` only the enum definition;
`DATA_INCONSISTENT` only the enum + a dead display mapping in `reporting/dashboard.py:45`).

`models/reverse_dcf.py::classify_economic_refusal` (verified by direct invocation):

| failure input | returns |
|---|---|
| `depreciation_fallback_unverified` | `HISTORICAL_INPUT_UNVERIFIED` |
| `positive_base_fcf` | `NEGATIVE_BASE_FCF_CAPEX_CYCLE` |
| `fcf_caliber_mismatch` / `fcf_reconciliation_unverified` | `FCF_RECONCILIATION_UNCERTAINTY` |
| (none) | `Approximate` (**never** `Solved`) |

`NON_FINITE_PROJECTION` is emitted at the non-finite guards (`models/reverse_dcf.py`
lines ~652/1375/1779/2061/2113/2126/2140), each a `return … status=NON_FINITE_PROJECTION`
(refusal).

`analysis/final_qualification.py::_DATA_ERROR_SOLVER_STATUSES` includes **all six** split
statuses (`FCF_RECONCILIATION_UNCERTAINTY`, `NEGATIVE_BASE_FCF_CAPEX_CYCLE`,
`HISTORICAL_INPUT_UNVERIFIED`, `NON_FINITE_PROJECTION`, `EVIDENCE_MISMATCH`,
`Debt/Cash Source Unverified`) plus the two retired labels → mapped to `DATA_ERROR`. Unknown
solver status → `DATA_ERROR` + `UNKNOWN_SOLVER_STATUS` (fail-closed). `SOLVED` requires a
process-local trusted qualification (`trusted_valid`), else `UNQUALIFIED`.

Therefore:
1. Non-finite inputs cannot become SOLVED. ✅
2. Negative base FCF cannot become SOLVED. ✅
3. FCF reconciliation uncertainty cannot become SOLVED. ✅
4. Unverified historical inputs cannot become SOLVED. ✅
5. Unexpected data errors are not silently converted: unknown status → `DATA_ERROR` +
   `UNKNOWN_SOLVER_STATUS`. ✅
6. Unknown refusal reasons fail closed (report-layer `_final_status` raises on unmapped
   `rd_status`; `evaluate_final_qualification` → `DATA_ERROR`). ✅

A correct label is not sufficient on its own — and the qualification layer independently
forces `DATA_ERROR` for every split status regardless of the label (verified below).

---

## 4. Critical audit C — nine-file assertion review

- **Category A (more accurate, equally strict)** — strict-equality retargets:
  `test_non_finite_chain.py` (14 `==`/`is`), `test_false_solved_prevention.py` (3),
  `test_mutation_guards.py` (1), `stress/t02` (2), `stress/t06` (1). Each `== DATA_QUALITY_ERROR`
  became `== NON_FINITE_PROJECTION`; `== DATA_INCONSISTENT` became
  `== NEGATIVE_BASE_FCF_CAPEX_CYCLE`. Same operator, exact current status.
- **Category B (broader but safely restrictive)** — accepted-set retargets:
  `test_share_class_basis_gate.py`, `test_reporting_integrity_repair.py`, `stress/t05` (2),
  `test_false_solved_prevention::test_zero_revenue_has_no_root`. The retired
  `Data Inconsistent` member was replaced by its **exact** split refusals; the sets already
  permitted `Solved`/`Approximate`/`No Solution` **by design** (these are mechanism tests —
  SBC-once, share-basis health, clamp disclosure — not refusal tests). No new non-refusal
  status beyond what was already there; every added member is a refusal.
- **Category B** — `stress/t11` (detailed in §5).
- **Category A** — `stress/t10` (baseline-copy; no assertion change; passes once the copied
  subset is green).
- **No Category C/D** found.

No test deleted, no `skip`/`xfail` added, no tolerance loosened. The false-SOLVED gate lives
in `final_qualification` + `non_finite_chain` + `t11`, none of which was weakened.

---

## 5. Detailed t11 review

`test_data_errors_are_explained_by_the_economic_gate` now accepts 8 `refusal_labels`:
`Data Inconsistent`, `Data Quality Error`, `FCF Reconciliation Uncertainty`,
`Negative Base FCF`, `Historical Input Unverified`, `Non-Finite Projection`,
`Evidence Mismatch`, `Debt/Cash Source Unverified`.

- Each is a legitimate refusal: the six non-legacy labels are real `SolverStatus` values
  (`config.py` `FCF_RECONCILIATION_UNCERTAINTY`, `NEGATIVE_BASE_FCF_CAPEX_CYCLE`,
  `HISTORICAL_INPUT_UNVERIFIED`, `NON_FINITE_PROJECTION`, `EVIDENCE_MISMATCH`,
  `Debt/Cash Source Unverified`); the two legacy strings are themselves refusals.
- The set contains **no** `SOLVED`/`QUALIFIED` label.
- The test only inspects entries with `final_status == "DATA_ERROR"`; any DATA_ERROR whose
  reason contains **none** of the labels is flagged → `assert not unexplained`. So an
  unexpected DATA_ERROR remains detectable and an unknown/blank reason cannot pass.
- Non-vacuous: the fixture runs all 49 tickers and yields ~10 DATA_ERROR entries (recorded
  distribution), so the assertion actually exercises real reasons.
- Mutation C (§8) confirms: replacing the accepted set with a bogus label makes every
  DATA_ERROR "unexplained" → the test fails. So the assertion genuinely detects an
  unaccepted label; it is not a broad "anything acceptable" check.
- The report layer cannot display a refused model as SOLVED: `benchmark/report.py::_final_status`
  delegates to `evaluate_final_qualification` (not a status→SOLVED map) and
  `qualified_outputs = (status == SOLVED)`.

Verdict for t11: **B (broader but safely restrictive)** — acceptable.

---

## 6. Critical audit D — representative reproductions (frozen snapshot 20261212)

Read-only probe (`/tmp`, no audit files rewritten):

| Case | Actual `rd_status` | base FCF | implied CAGR | Final qualification |
|---|---|---|---|---|
| MSFT | `FCF Reconciliation Uncertainty (Projection vs Reported)` | +47.401 B (positive) | None | `DATA_ERROR` |
| GOOGL | `Negative Base FCF (CapEx/Investment Cycle)` | −10.662 B (negative) | None | `DATA_ERROR` |
| DUK | `Negative Base FCF (CapEx/Investment Cycle)` | −5.162 B | None | `DATA_ERROR` |
| Non-finite projection | (unit `test_non_finite_chain`) | — | None | `DATA_ERROR` |
| Historical input unverified | (unit `test_t37_depreciation_fallback` + classifier) | — | None | `DATA_ERROR` |
| Report serialization | `SOLVER_DATA_ERROR(<refusal>)` | — | — | `DATA_ERROR` |

Direct `evaluate_final_qualification({"rd_status": s})` → `DATA_ERROR` for all six split
statuses (and even `"Solved"` with a bare dict does not mint SOLVED). The taxonomy is applied
consistently through model → qualification → report. No warning suppression, no silent
fallback, no SOLVED result.

---

## 7. Regression and test integrity (independently run)

| Batch | Result |
|---|---|
| RA-5 non-stress (5 files) | **222 passed** |
| RA-5 stress (t02/t05/t06/t11) | **53 passed** |
| RA-5 t10 | **18 passed** (205 s) |
| Accepted controls (T51+T49+T33/T35/T37×5/T39/T41/T43/T47×3/T18) | **384 passed** |
| Top-level (`tests/` excl stress+audit) | **2934 passed / 22 skipped** |
| `tests/audit/` | **1673 passed / 3 skipped** |
| `tests/stress/` excl t10 | **165 passed / 1 skipped** |

Aggregate: 2934 + 1673 + 165 + 18 = **4790 passed**; skipped 22 + 3 + 1 = **26**;
total **4816**; **0 failed**. This **exactly matches** T53's reported
4,790 / 0 / 26 / 4,816. Skipped are not counted as passed. No discrepancy.

---

## 8. Mutation and assertion-strength verification

- **A** — restored one obsolete expectation (`NON_FINITE_PROJECTION`→`DATA_QUALITY_ERROR`) in
  `test_non_finite_chain.py`: the affected cases **failed** (3 failed). Reverted; sha256
  verified; no marker.
- **B** — changed a valid refusal result to an incorrect status
  (`NEGATIVE_BASE_FCF_CAPEX_CYCLE`→`FCF_RECONCILIATION_UNCERTAINTY`) in
  `test_zero_base_fcf_is_refused_by_the_economic_gate`: **failed** (1). Reverted; sha256 verified.
- **C** — t11: replaced the accepted label set with `("__BOGUS_UNEXPECTED_LABEL__",)`:
  `test_data_errors_are_explained_by_the_economic_gate` **failed** (unexplained DATA_ERROR).
  Reverted; sha256 verified; 0 markers.

Post-mutation: no `MUTATION-A/B/C` markers remain (the only `MUTATION` strings in the tree are
pre-existing legitimate identifiers in `test_t18_a03_*` and `test_t10_mutation.py`), and the
9-file diff is unchanged at **+45 / −21**.

---

## 9. Remaining production blockers (independent assessment)

Confirmed still absent / blocking (T53 acceptance ≠ production readiness):

1. M3 annual-concept mapping composer — absent.
2. TTM SEC extraction and balance-sheet SEC extraction — not built.
3. Production evidence-ingestion wiring — `build_qualification_context` returns
   `UNAVAILABLE_NO_EVIDENCE` (`NO_EVIDENCE_CONTEXT`) without a verified evidence context.
4. Production signer provisioning — `ProductionSignerStatus.UNAVAILABLE_NO_KEY`.

`SecIngestionResult.qualified` is a property that **always returns `False`** ("ingestion
alone never qualifies a valuation"); `EVIDENCE_READY_UNQUALIFIED` **cannot** become
`QUALIFIED`.

---

## 10. Findings

| ID | Severity | Location | Expected | Actual | False-SOLVED impact | Correction |
|---|---|---|---|---|---|---|
| F1 | Informational | T53 §7 wording | retired labels appear only in comments | They also appear in a few **negative** assertions (`!=`, `is not`) and as input strings / legacy-acceptable labels | None (all such tests pass; none asserts a retired status is *emitted*) | Optional wording precision in a future report; no code change |
| F2 | Informational | t05/share_class/reporting_integrity accepted-sets | sets remain refusal-restrictive | Sets include `Solved` (already permitted before T53) + exact split refusals | None — `Solved` acceptance is unchanged; real gate is `final_qualification`/t11/non_finite_chain | None |

No blocking findings.

---

## 11. Required verdict

- **T53 implementation acceptance:** **ACCEPT** — the nine retargets are accurate (A) or
  safely-restrictive (B); no production source changed; the refusal taxonomy is correctly and
  consistently applied.
- **RA-5 historical failure closure:** **CLOSED** — all 34 reproduced as passing and remain
  non-SOLVED refusals.
- **Test assertion integrity:** **PASS** — no Category C/D; mutations A/B/C detected.
- **Production readiness:** **BLOCKED** — M3 composer, TTM/BS extraction, ingestion wiring and
  signer provisioning outstanding; `qualified` structurally false.
- **M5 authorization:** **PROHIBITED.**

**Overall verdict: ACCEPT.**

---

**Report SHA256:** recorded below (of the body above).

**Report SHA256 (of the body above):** `d181c39dc80103c2cb1080c6a43a19aa05c06189ab8ca95429b897a527e3695a`
