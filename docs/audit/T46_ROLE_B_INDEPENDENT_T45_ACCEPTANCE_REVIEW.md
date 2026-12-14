# T46 — Role B Independent T45 Acceptance Review

**Reviewer:** Role B (independent financial-data / Reverse DCF / adversarial reviewer).
Not the implementation author.

**Governing rule:** 宁可少一只 SOLVED，也不能多一只错误的 SOLVED。

**Verdict: ACCEPT.**
RA-6 (signed debt validation) is independently reproduced: negative provider debt and
every negative / non-finite selected SEC debt component are refused **before** summation,
the provider-vs-sum comparison is now **signed**, zero is distinguished from missing,
valid Representations A and B still solve, and every T42 overlap/duplicate/competing
representation is still refused. The refusal is fail-closed through solver → final
qualification → revalidation → serialization → report → dashboard. No invalid debt input
I could construct produces a final qualified SOLVED. **Production Readiness remains
BLOCKED** (separately: no M1–M4 SEC ingestion, no production signer, M5 not started).

No production source was modified. No commit/push/merge/PR/deploy/M5. RA-5 (34 stale
assertions) investigated, not repaired.

---

## 1. Repository integrity

| Item | Value |
|---|---|
| Branch | `agent/t18-a03-m5-phase1a-fix2` |
| HEAD | `3d34e01` — "test(fixtures): align frozen snapshot cache schema with provider v6" (unchanged) |
| Shallow clone | yes |
| Working tree | dirty: T36–T45 uncommitted (nothing committed/pushed/merged/deployed) |
| M5 started | **no** |

**T45 production diff (inspected directly, not just the report):**

- `analysis/metric_reconciliation.py` — new `MetricReconciliationStatus.IMPLAUSIBLE_VALUE`
  (`verified` is `True` only for `RECONCILED`, so `IMPLAUSIBLE_VALUE` drives refusal).
- `analysis/evidence_context_builder.py` (`reconcile_balance_sheet_for_context`) —
  `import math`; a local `_finite_non_negative()`; per-selected-component validation
  **before** `component_sum += value`; finance-lease validation; provider finite/non-negative
  gate; **signed** `rel = abs(provider − component_sum) / denom` (no `abs()` on either side).

**T45 tests / audit:** `tests/test_t43_debt_concept_overlap.py` grew 22 → **38** (16 new
RA-6/RA-7 tests); `docs/audit/T45_ROLE_A_SIGNED_DEBT_VALIDATION_REMEDIATION.md`;
`docs/audit/T45_SIGNED_DEBT_TRIAL/`. No unrelated production module was touched; the
`models/reverse_dcf.py` / `final_qualification.py` / `report.py` / `dashboard.py` status
plumbing is T41 (unchanged) and routes the new codes to `DEBT_CASH_SOURCE_UNVERIFIED` →
`DATA_ERROR`.

---

## 2. Source inspected

- `analysis/evidence_context_builder.py::reconcile_balance_sheet_for_context`
  (lines ~955–1090): `_finite_non_negative`, per-component loop, finance-lease block,
  `provider_ok`, signed comparison.
- `analysis/metric_reconciliation.py`: `MetricReconciliationStatus` (+ `IMPLAUSIBLE_VALUE`),
  `verified` property, `select_mutually_exclusive_debt` (T43), `DEBT_CONCEPT_FAMILY`,
  `DEBT_REPRESENTATIONS`.
- `analysis/final_qualification.py`, `benchmark/report.py::_STATUS_MAP`,
  `reporting/dashboard.py::_MODEL_STATUS_LABELS`, `models/base.py::__getstate__`.
- `analysis/valuation_input_identity.py` (`_canonical` raises `IdentityError` on non-finite).

---

## 3. Independent methodology

I rebuilt evidence contexts from the real fixture helpers
(`tests/audit/test_t18_a04_valuation_qualification.py`: `_model_data`, `_profile`,
`_context`, `_obs`, `FLOOR`, `PERIOD_END`, `CUTOFF`) and ran the **real**
`ReverseDCFModel.run(..., qualification_context=...)`, then the real
`evaluate_final_qualification`, `validate_current_result_qualification`, pickle
round-trip, `benchmark.report._STATUS_MAP`, `reporting.dashboard._MODEL_STATUS_LABELS`.
I did not rely on the T45 tests' assertions. (Balance-sheet keys must carry a valid
`CanonicalMetric` second segment or the fact is dropped by
`_balance_sheet_sec_observations`; probes used valid keys.)

Commands (abridged, `.venv/bin/python`, `UVE_SKIP_FIXTURE_SEED=1`):
`/tmp/t46_probe.py` (A–J + positives), `/tmp/t46_prop.py` (propagation),
`/tmp/t46_post.py` (post-context mutations), `/tmp/t46_overlap.py` (T43 controls),
`/tmp/t46_ra7.py` (unknown concept), `/tmp/t46_nonfinite.py`, `/tmp/t46_nonfinite2.py`,
`/tmp/t46_trial.py` (frozen trial).

---

## 4. RA-6 reproduction — Cases A–J (real model + final-qualification path)

| Case | Input | Observed final | Solver status |
|---|---|---|---|
| A | provider `total_debt=-100`, SEC sum `+100` | **DATA_ERROR** | `Debt/Cash Source Unverified` |
| B | `ShortTermBorrowings=-10`, LTDCurrent `10`, LTDNon `80`, provider `80` | **DATA_ERROR** | `Debt/Cash Source Unverified` |
| C | `DebtCurrent=-15`, LTDNon `85`, provider `70` | **DATA_ERROR** | `Debt/Cash Source Unverified` |
| D | `ShortTermBorrowings=10`, LTDCurrent `5`, LTDNon `-85`, provider `-70` | **DATA_ERROR** | `Debt/Cash Source Unverified` |
| F | negative finance lease `-20` (`leases_in_debt=True`), provider `100` | **DATA_ERROR** | `Debt/Cash Source Unverified` |
| G | zero `ShortTermBorrowings=0` + LTDCurrent `10` + LTDNon `80`, provider `90` | **SOLVED** | `Solved` |
| H | only `DebtCurrent=15` (missing LTDNon), provider `15` | **DATA_ERROR** | `Debt/Cash Source Unverified` |
| I (mismatch) | A sum `100`, provider `120` | **DATA_ERROR** | `Debt/Cash Source Unverified` |
| I (within 1%) | A sum `100`, provider `100.5` | **SOLVED** | `Solved` |
| J (provider) | `nan` / `+inf` / `-inf` | refused | `TOTAL_DEBT:UNAVAILABLE` (gate) |
| J (component) | `DebtCurrent=nan` | refused | `CURRENT_DEBT_TOTAL:UNAVAILABLE` (gate) |
| Pos A | `DebtCurrent=15` + LTDNon `85`, provider `100` | **SOLVED** | `Solved` |
| Pos B | STB `10` + LTDCurrent `5` + LTDNon `85`, provider `100` | **SOLVED** | `Solved` |

Mechanism confirmed by reading the code: each selected component passes
`_finite_non_negative()` **before** `component_sum += value`; a negative/non-finite
value emits `<metric>:IMPLAUSIBLE_VALUE` and sets `components_ok=False` (no aggregate
comparison). The provider gate rejects non-finite (`TOTAL_DEBT:UNAVAILABLE`) and
negative (`TOTAL_DEBT:IMPLAUSIBLE_VALUE`) **before** the signed comparison. The
comparison is signed (`|provider − sum|`), so a negative amount can never match a
positive countervalue. The 1% tolerance applies only after all validity checks.

**Non-finite note (LOW):** when the context's valuation-input identity / provenance
digest is computed over a non-finite value, `analysis/valuation_input_identity.py`
raises `IdentityError` at **context construction** (before the gate). This is
fail-closed (no model run, no SOLVED) but is an exception rather than a controlled
`DATA_ERROR`. The gate's controlled `TOTAL_DEBT:UNAVAILABLE` / `IMPLAUSIBLE_VALUE`
branches are reached when the gate is invoked directly with a non-finite provider /
component (verified). Both paths refuse; neither accepts.

---

## 5. Post-context mutation (revalidation)

Built a valid positive A context (→ `SOLVED`), then mutated after construction:

| Mutation (post-context) | Result |
|---|---|
| `market.total_debt = nan` | `DATA_ERROR` (`Evidence Mismatch`) |
| `market.total_debt = -100` | `DATA_ERROR` (`Evidence Mismatch`) |
| context fact `DebtCurrent = nan` | `DATA_ERROR` (`Evidence Mismatch`) |

The digest binds the consumed values; post-context mutation (including non-finite and
negative) is caught before/inside the solve. Fail-closed.

---

## 6. T43 representation controls (regression)

| Probe | Result |
|---|---|
| T42 Case A (`DebtCurrent`+`ShortTermBorrowings`+LTDNon, prov 110) | `DATA_ERROR` |
| T42 Case B (`LongTermDebt`+`LongTermDebtCurrent`, prov 105) | `DATA_ERROR` |
| Mixed A/B (`DebtCurrent`+LTDNon+`ShortTermBorrowings`+LTDCur) | `DATA_ERROR` |
| Duplicate `ShortTermBorrowings` (10,10) | `DATA_ERROR` |
| Alias duplicate `ShortTermBorrowings`+`ShortTermDebt` | `DATA_ERROR` |
| Partial A (only `DebtCurrent`) | `DATA_ERROR` |

Both valid representations A and B still solve (§4). The provider value is never used
to choose which SEC concepts are selected. No T43 protection was weakened.

---

## 7. End-to-end qualification propagation (negative provider, Case A)

| Surface | Result |
|---|---|
| `ReverseDCFModel.run` | `Debt/Cash Source Unverified (No Reconciled SEC Balance Sheet)` |
| `value_per_share` / `implied_revenue_cagr` | `None` / `None` |
| `evaluate_final_qualification` | `DATA_ERROR` |
| `validate_current_result_qualification` | `DATA_ERROR` |
| pickle round-trip | status preserved; `final_status == "UNQUALIFIED"` |
| `benchmark.report._STATUS_MAP` | `DATA_ERROR` |
| `reporting.dashboard._MODEL_STATUS_LABELS` | non-SOLVED (Chinese) label |

No supported path restores a final qualified SOLVED from the invalid input.

---

## 8. RA-7 — unknown debt concept review

- Unknown concepts (not in `DEBT_CONCEPT_FAMILY`, e.g. `NotesPayableCurrent`) are
  **skipped**; they never enter A/B and never alter the selected sum (verified: valid
  A + unknown → sum `100` → `SOLVED`, deterministic across repeats).
- A provider total that **includes** an omitted component is rejected: valid A + unknown
  `50`, provider `150` → `DATA_ERROR` (`MATERIAL_DIVERGENCE`).
- The documented **jointly-omitted** limitation reproduces: valid A + unknown `50`,
  provider `100` → `SOLVED` (the provider also omits the liability). This is accurately
  documented in T45 §9/§13.
- **Severity: LOW.** Realistic us-gaap "debt" concepts that are unknown to the family map
  are **components of a recognised total** (`DebtCurrent` or `LongTermDebtNoncurrent`), so
  skipping them is correct (no under-count); a truly separate omitted liability requires
  the provider total to omit the same amount (contrived). It cannot produce a realistic
  false SOLVED under the supported input/qualification path. New concepts still require
  explicit semantic review before acceptance (no automatic acceptance).

---

## 9. Regression results (independent)

| Batch | Result |
|---|---|
| `test_t43_debt_concept_overlap.py` + `test_t41_debt_cash_source_qualification.py` + `test_t39_annual_evidence_binding.py` + `audit/test_t18_a04_valuation_qualification.py` | **157 passed** |
| Consolidated evidence/qualification batch (T18/T25/T27/T29/T31/T33/T35/T37×5/T39/T41/T43/status_matrix) | **388 passed** |
| Model/golden/report batch (`test_reverse_dcf`/`test_dcf`/`test_equity_bridge`/`test_special_models`/`test_sbc`/`test_golden_report`/`test_report_status`/`test_scenario_sensitivity_consistency`/`test_forecast`/`test_providers_provenance`) | **141 passed** (golden zero drift) |

T45 did not weaken cash source qualification, annual history reconciliation, six annual
drivers, currency gate, CIK/filing identity, digest binding, post-context mutation
detection, or final-qualification fail-closed behaviour.

---

## 10. RA-5 full-suite failures (separate; not repaired)

Independently reproduced (batches):

| Batch | Result |
|---|---|
| non-stress (non_finite_chain, false_solved_prevention, share_class_basis_gate, reporting_integrity_repair, mutation_guards) | **22 failed / 200 passed** |
| stress t02 + t06 + t05 | **10 failed / 37 passed** |
| stress t10 + t11 | **2 failed / 22 passed** |

Total **34 failed** — identical to the T42/T44 baseline. Exact names match the stale
T37/T39 set (e.g. `test_non_finite_chain.py::test_solver_never_runs_on_non_finite_*`,
`test_false_solved_prevention.py::test_solver_refuses_non_finite_*`,
`stress/test_t02::test_non_finite_target_is_data_quality_error`,
`stress/test_t05::test_clamp_does_not_change_solved_status`,
`stress/test_t06::test_overflowing_market_cap_is_data_quality_error`,
`stress/test_t11::test_data_errors_are_explained_by_the_economic_gate`,
`stress/test_t10::test_unmutated_copy_passes_baseline`). A grep of all 10 files for
`qualification_context` / `build_qualification_context` / `reconcile_balance_sheet` /
`ValuationEvidenceContext` / `evidence_context` returns **0** — the T45 gate cannot
execute in them. They are stale expectations, not T45 regressions, and conceal no
SOLVED/refusal inversion. RA-5 remains an outstanding cleanup item.

---

## 11. Frozen 50-stock trial (snapshot `20261212`, cutoff `2026-12-12T23:59:59Z`)

Independently re-run (`/tmp/t46_trial.py`; committed artifact untouched):

| Solver status | Count |
|---|---:|
| Solved | **19** |
| FCF Reconciliation Uncertainty | 9 |
| No Solution In Range | 9 |
| Routed out (None) | 9 |
| Negative Base FCF (CapEx/Investment Cycle) | 3 |
| Historical Input Unverified | 1 |

Fetch errors: 0. Matches the committed `t45_trial.json` and T43. **Evidence-gate
coverage: none** — the production trial builds no evidence context, so it does not
exercise the debt gate. Solver output (19 Solved) is **not** final qualification output
(final qualified SOLVED = 0). This trial is **not** proof of RA-6; RA-6 is proven by
§4–§7.

---

## 12. Production-readiness boundary

- Production M1–M4 SEC ingestion: **not operational**.
- Production attestation signer: **unavailable**.
- Production evidence: `UNAVAILABLE_NO_EVIDENCE` → **`UNQUALIFIED`**.
- Test-only signing/fixtures: not production provenance.
- **Production Readiness: BLOCKED.** M5 must not start regardless of this acceptance;
  M5 must fetch issuer/filing/facts from SEC, never from provider snapshots.

---

## 13. Required Role A remediation

**None blocking.** Two LOW-severity, non-blocking follow-ups:

- **RA-6-obs (LOW):** non-finite inputs are refused, but when the valuation-input
  identity/provenance digest is computed over a non-finite value the refusal is an
  `IdentityError` exception at context construction rather than a controlled
  `DATA_ERROR`. The production entry point should catch `IdentityError` and map it to a
  controlled `DATA_ERROR` (the gate's `TOTAL_DEBT:UNAVAILABLE` / `IMPLAUSIBLE_VALUE`
  branches already handle it when reached). Fail-closed either way.
- **RA-7 (LOW, documented):** jointly-omitted unknown debt component is undetectable
  when no usable total concept exists and the provider also omits it. Documented; LOW;
  explicit semantic review required for any new debt concept.
- **RA-5 (standing):** 34 stale T37/T39 assertions (separate cleanup).

---

## 14. Final verdict

**ACCEPT.**

All ten ACCEPT criteria are independently reproduced:

1. Negative provider debt rejected (`DATA_ERROR`) — §4 Case A.
2. Every negative selected SEC component rejected before summation — §4 Cases B/C/D/F.
3. Non-finite and missing handled conservatively — §4 Case H/I/J; §5.
4. Signed comparison used correctly (`|provider − sum|`) — §4 Case I (mismatch refused,
   within-1% accepted).
5. Zero distinguished from missing — §4 Case G (zero SOLVED) vs H (missing refused).
6. Valid Representations A and B remain usable — §4 positives.
7. T42 overlapping/duplicate/competing representations remain rejected — §6.
8. Complete qualification/report/dashboard/serialization path fail-closed — §7.
9. RA-7 limitation accurately documented and cannot silently produce a realistic false
   SOLVED — §8 (LOW).
10. No T45 regression weakens previously accepted evidence controls — §9 (157 + 388 +
    141 passed; 34 stale failures unchanged).

**Production Readiness: BLOCKED.** M5 must not start; RA-2/RA-4 remain.

---

### Test commands and results

```
pytest tests/test_t43_debt_concept_overlap.py tests/test_t41_debt_cash_source_qualification.py \
       tests/test_t39_annual_evidence_binding.py tests/audit/test_t18_a04_valuation_qualification.py  -> 157 passed
pytest <consolidated evidence/qualification batch>                                              -> 388 passed
pytest <model/golden/report batch>                                                              -> 141 passed
pytest <5 non-stress failing files>                                                             -> 22 failed / 200 passed
pytest tests/stress/test_t02 tests/stress/test_t06 tests/stress/test_t05                        -> 10 failed / 37 passed
pytest tests/stress/test_t10 tests/stress/test_t11                                              -> 2 failed / 22 passed
/tmp/t46_trial.py (frozen 50)  -> 19 Solved / 9 FCF Recon / 9 No Solution / 3 Neg Base / 1 Hist / 9 None; 0 fetch errors
```

**Report SHA256:** recorded below (of the body above).

**Report SHA256 (of the body above):** `fa7b35a7aa3a7ab00e7c5619a6510c0d4bc5fea05f48386c88a7b1d5ec6960a0`
