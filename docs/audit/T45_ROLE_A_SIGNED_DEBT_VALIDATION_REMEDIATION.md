# T45 — Role A Signed Debt Validation Remediation (RA-6)

**Status:** implementation complete; **independent Role B review required**.
**Production Readiness: BLOCKED** (unchanged — no production M1–M4 SEC ingestion,
no production attestation signer, M5 not started).

**Governing principle:** 宁可少一只 SOLVED，也不能多一只错误的 SOLVED。

**Inputs:** `docs/audit/T44_ROLE_B_INDEPENDENT_T43_ACCEPTANCE_REVIEW.md`
(verdict: **ACCEPT WITH REQUIRED AMENDMENTS**, RA-6 blocking).

---

## 1. T44 RA-6 root cause

`analysis/evidence_context_builder.py::reconcile_balance_sheet_for_context`
compared the provider total debt to the SEC component sum by **absolute
magnitude**:

```python
rel = abs(abs(float(debt_provider)) - abs(component_sum)) / denom
```

Consequences:

- Provider `total_debt = -100`, SEC components sum `+100` → `abs(-100) − abs(100)
  = 0` → `RECONCILED` → `SOLVED` on a **negative gross debt** (inflates equity,
  shifts implied CAGR).
- `ShortTermBorrowings = -10`, other components `+90` → sum `80`; provider `80`
  reconciles → `SOLVED` on an **under-counted debt**.
- A negative and a positive component could **cancel** before the comparison.

This was **pre-existing T41 code**, not a T43 regression; T43's family selection
was correct and is preserved.

## 2. Exact code changes

### `analysis/metric_reconciliation.py`
- Added `MetricReconciliationStatus.IMPLAUSIBLE_VALUE` (not `verified`) for a
  negative/non-finite gross-debt amount.

### `analysis/evidence_context_builder.py` (`reconcile_balance_sheet_for_context`)
- Added `import math`.
- Provider debt is validated **before** any comparison:
  - missing / non-numeric / non-finite (`nan`, `±inf`) → `TOTAL_DEBT:UNAVAILABLE`;
  - `total_debt < 0` → `TOTAL_DEBT:IMPLAUSIBLE_VALUE` (never `abs()`-normalised).
- Each **selected SEC debt component** is validated individually **before**
  summing (`_finite_non_negative`): non-finite or negative → the component's own
  `IMPLAUSIBLE_VALUE` refusal (e.g. `SHORT_TERM_BORROWINGS:IMPLAUSIBLE_VALUE`,
  `CURRENT_DEBT_TOTAL:IMPLAUSIBLE_VALUE`, `LONG_TERM_DEBT:IMPLAUSIBLE_VALUE`),
  and `components_ok=False` (no aggregate comparison).
- The finance-lease component is validated the same way when
  `leases_in_debt is True`.
- The provider-vs-sum comparison is now **signed**:
  `rel = |provider − component_sum| / denom`, with `denom = max(|provider|,
  |sum|, 1_000_000.0)` and the existing 1% tolerance. No `abs()` on either side.

The 1% tolerance is unchanged; it only applies **after** sign/validity checks and
cannot override a negative/non-finite/missing/overlap/identity refusal.

## 3. Signed comparison behaviour

| Provider | SEC sum | Before (abs) | After (signed) |
|---:|---:|---|---|
| +100 | +100 | RECONCILED | RECONCILED |
| −100 | +100 | RECONCILED (bug) | `IMPLAUSIBLE_VALUE` (provider negative) |
| +100 | −100 | RECONCILED (bug) | refused (negative component) |
| +80 | −10+10+80 = 80 | RECONCILED (bug) | `IMPLAUSIBLE_VALUE` (negative component) |
| +90 | 0+10+80 = 90 | RECONCILED | RECONCILED (zero is valid) |

## 4. Negative provider debt tests

- **Test A** — SEC components sum `+100`, provider `total_debt = -100` →
  `TOTAL_DEBT:IMPLAUSIBLE_VALUE`; solver `DEBT_CASH_SOURCE_UNVERIFIED`; final
  `DATA_ERROR`; never SOLVED.
- **Non-finite provider** (`nan`, `+inf`, `-inf`) → `TOTAL_DEBT:UNAVAILABLE`.
- **End-to-end** (`TestRA6FinalQualificationAcceptance`) proves negative provider
  debt cannot reach a final qualified SOLVED through solver, final
  qualification, revalidation, pickle round-trip, `benchmark.report._STATUS_MAP`
  and `reporting.dashboard._MODEL_STATUS_LABELS`.

## 5. Negative SEC component tests

- **Test B** — `ShortTermBorrowings=-10`, current LTD `10`, noncurrent LTD `80`,
  provider `80` → `SHORT_TERM_BORROWINGS:IMPLAUSIBLE_VALUE` (refused **before**
  aggregation).
- **Test C** — negative `DebtCurrent` (Representation A) →
  `CURRENT_DEBT_TOTAL:IMPLAUSIBLE_VALUE`.
- **Test D** — negative noncurrent LTD → `LONG_TERM_DEBT:IMPLAUSIBLE_VALUE`.
- **Test E** — Representation A with negative total current debt →
  `CURRENT_DEBT_TOTAL:IMPLAUSIBLE_VALUE`.
- **Test F** — `-10 + 10 + 90 = 90` matches provider `90`, but the negative
  component is rejected (negative values cannot cancel).
- **Test H** — positive provider vs negative SEC aggregate **and** negative
  provider vs positive SEC aggregate — both refused.
- **End-to-end** — negative component cannot reach a final qualified SOLVED
  (same six-path check as §4).

## 6. Zero-value behaviour

- **Test G** — `ShortTermBorrowings=0` + current LTD `10` + noncurrent LTD `80`
  (sum `90`, provider `90`) → **accepted** (`RECONCILED` → `SOLVED`).
- A missing component is still refused (no representation → `UNAVAILABLE`); zero
  is never inferred from absence. `0` is a valid explicit filing value.

## 7. T42 overlap regression results

T42 Case A (`ShortTermBorrowings=10`, `DebtCurrent=15`, `LongTermDebtNoncurrent=85`;
provider 110) → `TOTAL_DEBT:CONCEPT_OVERLAP`; Case B (`ShortTermBorrowings=10`,
`LongTermDebtCurrent=5`, `LongTermDebt=90`; provider 105) →
`LONG_TERM_DEBT_TOTAL:AMBIGUOUS_SELECTION`. Both still `DEBT_CASH_SOURCE_UNVERIFIED`
→ `DATA_ERROR`, never SOLVED. The full T43 overlap/duplicate/alias/competing/
total-plus-component suite is unchanged and green.

## 8. End-to-end qualification propagation

For negative provider debt and negative components, the actual application path
was exercised:

1. build evidence context → 2. `ReverseDCFModel.calculate` →
3. `evaluate_final_qualification` (`DATA_ERROR`) → 4.
`validate_current_result_qualification` (not SOLVED) → 5.
`benchmark.report._STATUS_MAP` (`DATA_ERROR`) → 6.
`reporting.dashboard._MODEL_STATUS_LABELS` (non-SOLVED) → 7. pickle round-trip →
8. revalidate after deserialization (not SOLVED).

No path restores final qualified SOLVED. Serialization and downstream report
handling remain fail-closed.

## 9. RA-7 unknown-concept review

- Unknown debt concepts (not in `DEBT_CONCEPT_FAMILY`, e.g.
  `NotesPayableCurrent`) are **skipped** (`if family is None: continue`); they
  never enter Representation A/B and never alter the selected sum. Verified:
  valid A + unknown → sum stays `100`, `SOLVED`; deterministic (same codes on
  repeated runs).
- An unknown component that the provider **includes** but the selected
  representation omits still fails the signed reconciliation
  (`TOTAL_DEBT:MATERIAL_DIVERGENCE`, realistic magnitudes) → refusal.
- **Limitation recorded:** if a filer tags an unknown debt component and the
  provider total also omits it, both agree on an understated debt; this is not
  detectable without a total concept. Future concept additions require explicit
  semantic review (no automatic acceptance). This is LOW severity (RA-7), not
  blocking.

## 10. T41 / T43 regression results

- `tests/test_t41_debt_cash_source_qualification.py` — 30 passed (cash concept
  restriction, restricted cash, short-term investments, finance-lease treatment,
  lease double-count, CIK/period/currency/unit/dimensional, distinct terminal
  status, post-context mutation).
- `tests/test_t43_debt_concept_overlap.py` — **38 passed** (22 original T43 +
  16 new RA-6/RA-7 tests).
- Consolidated evidence/qualification batch (T43/T41/T18/T39/T37×5/T35/T33/T31/
  T29/T27/T25/status_matrix) — **388 passed**.
- Reverse-DCF/forecast/report/golden/T23/scenario + model batch (dcf/bridge/
  special/sbc/provenance) — **243 passed / 2 skipped** (golden zero drift).

No T33–T43 control was weakened.

## 11. RA-5 status

RA-5 (34 stale T37/T39 status-string assertions) is **not repaired** (out of
scope). Full suite: **4645 passed / 34 failed / 26 skipped**; the 34 failures are
the same 10 pre-existing files (`test_non_finite_chain.py` 15,
`stress/test_t02` 7, `test_false_solved_prevention.py` 3,
`test_share_class_basis_gate.py` 2, `stress/test_t05` 2,
`test_reporting_integrity_repair.py` 1, `test_mutation_guards.py` 1,
`stress/test_t11` 1, `stress/test_t10` 1, `stress/test_t06` 1). None of them
references `qualification_context` / `build_qualification_context` /
`reconcile_balance_sheet` / `ValuationEvidenceContext` (grep = 0), so the T45
gate cannot execute in them. Their fail-closed terminal behaviour is preserved.
RA-5 remains a separate outstanding cleanup item.

## 12. Frozen 50-stock comparison

Snapshot `20261212`, cutoff `2026-12-12T23:59:59Z`, same universe/provider/config.
Harness: `docs/audit/T45_SIGNED_DEBT_TRIAL/run_t45.py` → `t45_trial.json`.

| Solver status | T43 | T45 |
|---|---:|---:|
| Solved | 19 | **19** |
| FCF Reconciliation Uncertainty | 9 | **9** |
| No Solution In Range | 9 | **9** |
| Routed out (None) | 9 | **9** |
| Negative Base FCF | 3 | **3** |
| Historical Input Unverified | 1 | **1** |

- **Status diffs vs T43: 0**; `total_debt`/`cash` present 50/50; final qualified
  SOLVED = 0.
- The production path builds no evidence context, so the trial does **not**
  exercise the debt/cash gate; it confirms the production path is unchanged. The
  gate is proven by §4–§8.

## 13. Remaining limitations

1. **RA-2 / RA-4 / M5 (blocking):** no production SEC ingestion (ticker→CIK→
   filing→fact) and no production attestation signer; production returns
   `UNAVAILABLE_NO_EVIDENCE` → `UNQUALIFIED`. M5 not started.
2. **RA-7 (LOW):** unknown debt concepts are skipped; a jointly-omitted component
   is not detectable without a total concept (documented; explicit semantic
   review required for new concepts).
3. **RA-5 (standing):** 34 stale T37/T39 assertions remain.
4. **Tolerance floor:** the 1% tolerance has a `$1M` absolute floor; for
   sub-million dollar probes the effective tolerance is dominated by the floor
   (pre-existing, unchanged; not a sign issue).
5. **The 50-stock trial does not exercise the gate** (no production evidence
   context).

## 14. Production readiness verdict

**BLOCKED.** RA-6 is implemented and independently reproducible: negative
provider debt and negative/non-finite SEC debt components are refused
(`IMPLAUSIBLE_VALUE`) before aggregation and before the signed comparison, and
cannot reach a final qualified SOLVED through any path; valid nonnegative
Representations A/B and all T42 overlap protections remain intact. RA-2/RA-4
(M5 SEC ingestion + production signer) are still absent, so production cannot
produce a qualified SOLVED. A fresh independent Role B review must reproduce
RA-6 before any acceptance decision or M5 work.

---

## Changed files and test commands

**Production:**
- `analysis/metric_reconciliation.py` — `IMPLAUSIBLE_VALUE` status.
- `analysis/evidence_context_builder.py` — `import math`; signed debt
  validation (provider finite/non-negative, per-component finite/non-negative,
  finance-lease check, signed `|provider − sum|` comparison).

**Tests / audit:**
- `tests/test_t43_debt_concept_overlap.py` — +16 tests (RA-6 A–J, non-finite,
  2 end-to-end, RA-7 ×3) → 38 total.
- `docs/audit/T45_SIGNED_DEBT_TRIAL/run_t45.py` + `t45_trial.json`.

**Commands (`.venv/bin/python`, `UVE_SKIP_FIXTURE_SEED=1`):**

```
pytest tests/test_t43_debt_concept_overlap.py                              -> 38 passed
pytest tests/test_t41_debt_cash_source_qualification.py                    -> 30 passed
pytest tests/audit/test_t18_a04_valuation_qualification.py                 -> 49 passed
pytest tests/test_t39_annual_evidence_binding.py                           -> 40 passed
pytest <consolidated evidence/qualification batch>                         -> 388 passed
pytest <reverse/forecast/report/golden/t23/scenario + model batch>         -> 243 passed / 2 skipped
python docs/audit/T45_SIGNED_DEBT_TRIAL/run_t45.py                         -> 19/9/9/9/3/1, 0 status diffs vs T43, 0 final SOLVED
pytest tests/                                                              -> 4645 passed / 34 failed / 26 skipped (34 = RA-5)
```

**Report SHA256:** computed below and recorded in the session summary.

---

**Report SHA256 (of the body above):** `aa5defb0be64b3869f01a18c0c563ed2ac6e423b65b563e58cecfc15f59c2a78`
