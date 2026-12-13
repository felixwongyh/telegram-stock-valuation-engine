# T43 — Role A Debt Concept Overlap Remediation

**Status:** implementation complete; **independent Role B review required**.
**Production Readiness: BLOCKED** (unchanged — no production M1–M4 SEC ingestion,
no production attestation signer, M5 not started).

**Governing principle:** 宁可少一只 SOLVED，也不能多一只错误的 SOLVED。

**Inputs:** `docs/audit/T42_ROLE_B_INDEPENDENT_T41_ACCEPTANCE_REVIEW.md`
(verdict: **REJECT** — RA-1a blocking debt-component overlap false-SOLVED).

---

## 1. T42 root-cause analysis

T41 reconciled `market.total_debt` against the **sum of all same-period SEC facts**
for three metric buckets (`SHORT_TERM_BORROWINGS`, `CURRENT_PORTION_LONG_TERM_DEBT`,
`LONG_TERM_DEBT`). Those buckets were **not mutually exclusive**:

- `DebtCurrent` (total current debt = short-term borrowings **+** current LTD) sat in
  the current-portion bucket alongside `ShortTermBorrowings`.
- `LongTermDebt` (total long-term debt **including** current maturities) sat in the
  long-term bucket alongside `LongTermDebtCurrent`.

Summing a total with its own component double-counts the same liability. Because the
gate compared the *sum* to the provider `total_debt` with a 1% tolerance, a provider
`total_debt` that **also** double-counted (e.g. a naive balance-sheet assembler that
summed the same overlapping lines) reconciled to the double-counted SEC sum and
yielded `SOLVED` on an overstated net debt (hence a wrong target EV / implied CAGR).

T42 reproductions:

| Case | SEC facts | Provider `total_debt` | True debt | T41 gate sum | T41 result |
|---|---|---:|---:|---:|---|
| A | `ShortTermBorrowings=10`, `DebtCurrent=15`, `LongTermDebtNoncurrent=85` | 110 | 100 | 110 | **SOLVED** (false) |
| B | `ShortTermBorrowings=10`, `LongTermDebtCurrent=5`, `LongTermDebt=90` | 105 | 100 | 105 | **SOLVED** (false) |

The fix must not rely on the provider being right, and must not treat numerical
agreement as proof that two concepts are independent.

## 2. Concept-family and overlap rules

Each us-gaap debt concept is mapped to exactly one semantic family
(`analysis/metric_reconciliation.py::DEBT_CONCEPT_FAMILY`):

| Family | Concepts | Meaning |
|---|---|---|
| `CURRENT_TOTAL` | `DebtCurrent` | total current debt (contains ST borrowings + current LTD) |
| `SHORT_TERM` | `ShortTermBorrowings`, `ShortTermDebt`, `CommercialPaper`, `OtherShortTermBorrowings`, `ShortTermBankLoansAndNotesPayable` | short-term borrowings / CP |
| `CURRENT_LTD` | `LongTermDebtCurrent`, `CurrentPortionOfLongTermDebt`, `LongTermDebtAndCapitalLeaseObligationsCurrent` | current portion of long-term debt |
| `LT_TOTAL` | `LongTermDebt`, `LongTermDebtAndCapitalLeaseObligations`, `LongTermDebtAndCapitalLeaseObligationsIncludingCurrentMaturities`, `DebtInstrumentCarryingAmount`, `DebtLongtermAndShorttermCombinedAmount`, `DebtAndCapitalLeaseObligations` | a *total* long-term/total-debt concept (may include current) — **refused** |
| `LT_NONCURRENT` | `LongTermDebtNoncurrent` | noncurrent long-term debt only |

Mutually exclusive representations (`DEBT_REPRESENTATIONS`):

- **A** — `CURRENT_TOTAL` + `LT_NONCURRENT` (total current debt + noncurrent LTD).
- **B** — `SHORT_TERM` + `CURRENT_LTD` + `LT_NONCURRENT` (three disjoint components).

`LT_TOTAL` is never accepted: a total concept is semantically ambiguous across filers
and is refused rather than added to anything.

## 3. Exact debt selection algorithm (`select_mutually_exclusive_debt`)

1. Keep only same-period (within 5 days of `ttm.period_end`) facts whose concept is a
   recognised debt concept; group them by family.
2. Per family:
   - more than one **distinct concept** → `CONCEPT_OVERLAP` (possible double count);
   - more than one fact for the **same concept** → `AMBIGUOUS_SELECTION` (duplicate).
3. Any `LT_TOTAL` fact → `AMBIGUOUS_SELECTION` (total concept, refused).
4. Accept only when the present families **exactly equal** representation A or B.
   - A fully-present representation **with an extra family** (e.g. total + component)
     → `CONCEPT_OVERLAP`.
   - No representation → report the missing families of the closest representation
     (`UNAVAILABLE`) and any extra families (`CONCEPT_OVERLAP`).
5. Each selected fact still passes the T41 identity check (CIK / period / currency /
   unit / dimensional context / accession role).
6. Sum the selected families; add the finance-lease liability **only** when
   `market.leases_in_debt is True` (a lease fact when leases are deducted separately
   is a double-count refusal). Compare the sum to `market.total_debt` (1% tolerance).

A total is **never** added to a component of itself, and the provider value is never
used to choose between overlapping concepts.

## 4. Ambiguity and refusal behaviour

New refusal statuses (`MetricReconciliationStatus`):

- `CONCEPT_OVERLAP` — a total and its own component (or two alternative
  representations) selected together.
- `AMBIGUOUS_SELECTION` — duplicate facts, an ambiguous total concept, or no unique
  representation.

Both surface as `DEBT_CASH_SOURCE_UNVERIFIED:<METRIC>:<STATUS>` in the context
validation reasons, map to `SolverStatus.DEBT_CASH_SOURCE_UNVERIFIED`, and are in
`_DATA_ERROR_SOLVER_STATUSES` (terminal `DATA_ERROR`). Cash/lease/identity checks are
unchanged from T41.

## 5. T42 Case A and Case B reproduction results (after T43)

| Case | Reason codes | Solver status | Final status | SOLVED? |
|---|---|---|---|---|
| A | `TOTAL_DEBT:CONCEPT_OVERLAP` | `DEBT_CASH_SOURCE_UNVERIFIED` | `DATA_ERROR` | **no** |
| B | `LONG_TERM_DEBT_TOTAL:AMBIGUOUS_SELECTION`, `LONG_TERM_DEBT:UNAVAILABLE` | `DEBT_CASH_SOURCE_UNVERIFIED` | `DATA_ERROR` | **no** |

Both are reproduced by the real model path (`ReverseDCFModel.calculate` with a
qualification context), not a helper-only unit test.

## 6. Additional duplicate/overlap tests (all pass)

`tests/test_t43_debt_concept_overlap.py` (22 tests):

- duplicate `ShortTermBorrowings` fact → `SHORT_TERM_BORROWINGS:AMBIGUOUS_SELECTION`;
- duplicate `DebtCurrent` fact → `CURRENT_DEBT_TOTAL:AMBIGUOUS_SELECTION`;
- two distinct concepts in one family (`ShortTermBorrowings` + `CommercialPaper`) →
  `SHORT_TERM_BORROWINGS:CONCEPT_OVERLAP`;
- total current + short-term component → `TOTAL_DEBT:CONCEPT_OVERLAP`;
- total current + current LTD → `TOTAL_DEBT:CONCEPT_OVERLAP`;
- total long-term + current LTD → `LONG_TERM_DEBT_TOTAL:AMBIGUOUS_SELECTION`;
- total-debt-incl-current + components → `LONG_TERM_DEBT_TOTAL:AMBIGUOUS_SELECTION`;
- two alternative representations → `TOTAL_DEBT:CONCEPT_OVERLAP`;
- missing required component → `LONG_TERM_DEBT:UNAVAILABLE`;
- wrong period → `LONG_TERM_DEBT:UNAVAILABLE`; dimensional context →
  `LONG_TERM_DEBT:DIMENSIONAL_CONTEXT_INVALID`;
- finance lease included in debt (`leases_in_debt=True`) → passes (debt + lease);
- finance lease separately deducted → `FINANCE_LEASE_LIABILITY:CONCEPT_SUBSTITUTION`;
- restricted cash → `CASH_AND_EQUIVALENTS:CONCEPT_SUBSTITUTION`;
- post-context debt mutation / cash mutation → not SOLVED (digest refusal).

## 7. Positive controls

- **Representation A** (`DebtCurrent=15` + `LongTermDebtNoncurrent=85`, provider 100)
  → reconciles → `SOLVED`.
- **Representation B** (`ShortTermBorrowings=10` + `LongTermDebtCurrent=5` +
  `LongTermDebtNoncurrent=85`, provider 100) → reconciles → `SOLVED`.

These are test-only signer paths (not production provenance) and do not claim
production readiness.

## 8. End-to-end final-qualification acceptance

For **both** T42 cases, `tests/test_t43_debt_concept_overlap.py::TestFinalQualificationAcceptance`
asserts through the real path:

1. `result.status is DEBT_CASH_SOURCE_UNVERIFIED`; `value_per_share` and
   `implied_revenue_cagr` are `None` (the bridge never consumed the ambiguous amount);
2. `evaluate_final_qualification({"rd_status": status}).final_status == DATA_ERROR`
   and `!= SOLVED`;
3. `validate_current_result_qualification(result, data).final_status != SOLVED`
   (revalidation);
4. pickle round-trip preserves `DEBT_CASH_SOURCE_UNVERIFIED` and never yields SOLVED;
5. `benchmark.report._STATUS_MAP[status] == DATA_ERROR`;
6. `reporting.dashboard._MODEL_STATUS_LABELS[status]` is a non-SOLVED label.

## 9. T41 regression results

- `tests/test_t41_debt_cash_source_qualification.py` — **30 passed** (cash restricted
  to `CashAndCashEquivalentsAtCarryingValue`, restricted-cash / short-term-investment
  refusals, finance-lease treatment, CIK/period/currency/unit/dimensional checks,
  `DEBT_CASH_SOURCE_UNVERIFIED` distinct terminal status, post-context mutation).
- `tests/audit/test_t18_a04_valuation_qualification.py` — 49 passed.
- `tests/test_t39_annual_evidence_binding.py` — 40 passed.
- Consolidated evidence/qualification batch — 372 passed.

No previously accepted T33–T41 control was weakened.

## 10. Frozen 50-stock comparison

Snapshot `20261212`, cutoff `2026-12-12T23:59:59Z`, same universe/provider/config.
Harness: `docs/audit/T43_DEBT_OVERLAP_TRIAL/run_t43.py` → `t43_trial.json`.

| Solver status | T41 | T43 |
|---|---:|---:|
| Solved | 19 | **19** |
| FCF Reconciliation Uncertainty | 9 | **9** |
| No Solution In Range | 9 | **9** |
| Routed out (None) | 9 | **9** |
| Negative Base FCF | 3 | **3** |
| Historical Input Unverified | 1 | **1** |

- **Status diffs vs T41: 0.** `total_debt`/`cash` present 50/50; final qualified 0.
- The trial runs the **production path** (no evidence context), so it does not reach
  the balance-sheet gate; it confirms the production path is unchanged. The gate is
  proven by §5–§8, not by the trial.

## 11. Full-suite results and RA-5

- Full suite: **4629 passed / 34 failed / 26 skipped** (T41 baseline 4605 + 2 T41
  tests + 22 T43 tests).
- The 34 failures are the **same 10 pre-existing T37/T39 stale status-string files**
  that T42 independently classified (RA-5): `test_non_finite_chain.py` (15),
  `stress/test_t02` (7), `test_false_solved_prevention.py` (3),
  `test_share_class_basis_gate.py` (2), `stress/test_t05` (2),
  `test_reporting_integrity_repair.py` (1), `test_mutation_guards.py` (1),
  `stress/test_t11` (1), `stress/test_t10` (1), `stress/test_t06` (1).
- None of those files references `qualification_context` /
  `build_qualification_context` / `reconcile_balance_sheet` /
  `ValuationEvidenceContext` (grep = 0), so the T43 gate cannot execute in them.
  They are **not** T43 regressions and conceal no SOLVED/refusal inversion.
- **RA-5 remains an outstanding cleanup item** (not repaired here — out of scope).
  Future repair must preserve the correct terminal classifications
  (`NON_FINITE_PROJECTION`, `NEGATIVE_BASE_FCF`, `FCF_RECONCILIATION_UNCERTAINTY`, …).

## 12. Remaining limitations

1. **RA-2 / RA-4 / M5 (blocking):** no production SEC ingestion (ticker→CIK→filing→
   fact) and no production attestation signer. Production returns
   `UNAVAILABLE_NO_EVIDENCE` → `UNQUALIFIED`. M5 must fetch facts from SEC and never
   from the provider object.
2. **Single-total-concept filers are refused (fail-closed):** a filer that tags only a
   total concept (`LongTermDebt`, `DebtLongtermAndShorttermCombinedAmount`, …) without
   a noncurrent split is refused rather than guessed. This reduces SOLVED count; it is
   the intended fail-closed behaviour.
3. **The 50-stock trial does not exercise the gate** (no production evidence context);
   the gate is proven by the T43 suite.
4. **RA-5 (34 stale assertions)** remains; recorded, not repaired.

## 13. Production readiness verdict

**BLOCKED.** RA-1a (mutually exclusive debt selection) is implemented and both T42
false-SOLVED reproductions are prevented through the actual final qualification path.
RA-1b (overlap tests) is implemented. RA-5 is recorded as outstanding. RA-2/RA-4 (M5
SEC ingestion + production signer) remain absent, so production cannot produce a
qualified SOLVED. A fresh independent Role B review must reproduce RA-1a/RA-1b before
any acceptance decision or M5 work.

---

## Changed files and test commands

**Production:**
- `analysis/metric_reconciliation.py` — `DebtConceptFamily`, `DEBT_CONCEPT_FAMILY`,
  `DEBT_FAMILY_METRIC`, `DEBT_REPRESENTATIONS`, `debt_concept_family`,
  `DebtSelection`, `select_mutually_exclusive_debt`, `CONCEPT_OVERLAP` /
  `AMBIGUOUS_SELECTION` statuses, `CURRENT_DEBT_TOTAL` / `LONG_TERM_DEBT_TOTAL`
  metrics; `concept_metric` consults the family map; overlapping debt concept sets
  removed from `ALLOWED_SEC_CONCEPTS`; `BALANCE_SHEET_DEBT_COMPONENTS` removed.
- `analysis/evidence_context_builder.py` — `reconcile_balance_sheet_for_context`
  uses `select_mutually_exclusive_debt`; lease addition guarded so a failed selection
  is never rescued by a lease.

**Tests / audit:**
- `tests/test_t43_debt_concept_overlap.py` (new, 22 tests).
- `docs/audit/T43_DEBT_OVERLAP_TRIAL/run_t43.py` + `t43_trial.json`.

**Commands (all executed, `.venv/bin/python`, `UVE_SKIP_FIXTURE_SEED=1`):**

```
pytest tests/test_t43_debt_concept_overlap.py                              -> 22 passed
pytest tests/test_t41_debt_cash_source_qualification.py                    -> 30 passed
pytest tests/audit/test_t18_a04_valuation_qualification.py                 -> 49 passed
pytest tests/test_t39_annual_evidence_binding.py                           -> 40 passed
pytest <consolidated evidence/qualification batch>                         -> 372 passed
pytest <reverse/forecast/report/golden/t23/scenario>                       -> 172 passed / 2 skipped
pytest <dcf/bridge/special/sbc/provenance>                                 -> 69 passed
python docs/audit/T43_DEBT_OVERLAP_TRIAL/run_t43.py                        -> 19/9/9/9/3/1, 0 status diffs, 0 final SOLVED
pytest tests/                                                              -> 4629 passed / 34 failed / 26 skipped
```

**Report SHA256:** computed below and recorded in the session summary.

---

**Report SHA256 (of the body above):** `cd6ae914484a66185c1cb0af7c848552ce2b114d7ca595c8ef2eb3ef9d31b246`
