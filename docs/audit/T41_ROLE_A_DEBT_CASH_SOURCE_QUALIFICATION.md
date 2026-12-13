# T41 — Role A Debt/Cash Source Qualification and M5 Provenance Boundary

**Status:** implementation complete; **independent Role B review required**.
**Production Readiness: BLOCKED** (unchanged — no production M1–M4 SEC ingestion,
no production attestation signer, M5 not started).

**Governing principle:** 宁可少一只 SOLVED，也不能多一只错误的 SOLVED。

**Inputs:** `docs/audit/T40_ROLE_B_INDEPENDENT_T39_ACCEPTANCE_REVIEW.md`
(verdict: ACCEPT WITH REQUIRED AMENDMENTS — RA-1, RA-2, RA-3, RA-4 standing).

---

## 1. Baseline repository and working-tree state

- Branch: `agent/t18-a03-m5-phase1a-fix2`
- HEAD: `3d34e014e21e709a14678f70414755e921e21cbb`
  (`test(fixtures): align frozen snapshot cache schema with provider v6`)
- Working tree: dirty (T36–T39 uncommitted work + the T41 edits below). Nothing
  was committed, pushed, merged, deployed, or opened as a PR.
- Baseline test evidence before T41: the T39 suite (`tests/test_t39_annual_evidence_binding.py`,
  40 tests) and the T18 evidence fixture (`tests/audit/test_t18_a04_valuation_qualification.py`,
  49 tests) were green. The **full** suite was **not** green at baseline — see §10.

## 2. T40 finding-by-finding remediation

### RA-1 — Debt/cash source qualification (MANDATORY before M5) — IMPLEMENTED

T40 reproduced a **forgery-free latent false-SOLVED**: mutating the provider
`market.total_debt`/`market.cash_and_equivalents` **consistently** (identity
`net_debt = debt − cash` preserved) shifts the EV→equity bridge and therefore the
implied CAGR, yet the context digest matches the mutated data and no gate fires.
The implied-CAGR shift was measured at **+0.15–0.95 pp on the AAPL fixture**
(larger for levered names).

T41 closes this by independently reconciling the two bridge inputs to consolidated
SEC balance-sheet facts **inside the existing evidence context**, before the model
runs. The reconciliation is semantic (issuer/period/currency/unit/concept/dimension)
and fail-closed: a missing or unreconciled input is a refusal, never a pass.

### RA-2 — M5 provenance boundary (MANDATORY M5 design constraint) — RECORDED, NOT IMPLEMENTED

RA-2 is an M5 constraint: the annual/balance-sheet reconciliation is only
meaningful if the context's SEC facts come from **SEC**, not from the same provider
snapshot the forecast consumes. T40 demonstrated that deriving facts from the
mutated provider data yields SOLVED. T41 does **not** start M5 and does **not**
claim production SEC verification. The boundary is recorded as a code comment at
the reconciliation entry point and in §9 below. M5 ingestion must fetch
ticker→CIK→filing→fact from SEC and must never populate context facts from the
provider object the forecast reads.

### RA-3 — `EVIDENCE_MISMATCH` label (LOW) — IMPLEMENTED

The parenthetical "(Bound Input Changed)" was also applied to an invalid
attestation or identity mismatch, where nothing changed. The label is now neutral
and a `evidence_mismatch_kind` sub-reason (`ATTESTATION` / `SOURCE_IDENTITY` /
`DIGEST` / `BOUND_INPUT`) is surfaced in the breakdown.

### RA-4 — Production ingestion + production signer (STANDING) — UNCHANGED

No ticker→CIK→filing→fact orchestration and no production signer exist. Production
still returns `UNAVAILABLE_NO_EVIDENCE` → `UNQUALIFIED`. This is the reason
Production Readiness remains BLOCKED.

## 3. Exact files and functions changed (T41-specific)

| File | Change |
|---|---|
| `analysis/metric_reconciliation.py` | `CanonicalMetric` + `SHORT_TERM_BORROWINGS`, `CURRENT_PORTION_LONG_TERM_DEBT` (incl. `DebtCurrent`), `LONG_TERM_DEBT`, `FINANCE_LEASE_LIABILITY`, `CASH_AND_EQUIVALENTS`, `SHORT_TERM_INVESTMENTS`; concept sets `BALANCE_SHEET_DEBT_COMPONENTS`, `CASH_CONCEPTS_UNSUPPORTED`; `select_balance_sheet_observations()`; `reconcile_provider_against_observations()`; `__all__`. |
| `analysis/evidence_context_builder.py` | `_balance_sheet_sec_observations()`, `reconcile_balance_sheet_for_context()`, `_BALANCE_SHEET_FACT_PREFIX`; wired into `_validate_context()` **after** annual reconciliation, with `ANNUAL_*` / `DEBT_CASH_SOURCE_UNVERIFIED` reason prefixes. |
| `models/reverse_dcf.py` | `_validate_context` failure branch: a `DEBT_CASH_SOURCE_UNVERIFIED` / balance-sheet reason maps to `SolverStatus.DEBT_CASH_SOURCE_UNVERIFIED` (distinct from evidence-mismatch / historical / non-finite). |
| `config.py` | New `SolverStatus.DEBT_CASH_SOURCE_UNVERIFIED`; `EVIDENCE_MISMATCH` value neutralised (RA-3). |
| `analysis/final_qualification.py` | `DEBT_CASH_SOURCE_UNVERIFIED` added to `_DATA_ERROR_SOLVER_STATUSES`; comment/status string updated (RA-3). |
| `benchmark/report.py` | `_STATUS_MAP` maps `DEBT_CASH_SOURCE_UNVERIFIED` → `DATA_ERROR`. |
| `reporting/dashboard.py` | Status label for the new category. |
| `tests/audit/test_t18_a04_valuation_qualification.py` | Fixture `_context` now builds balance-sheet facts (`_balance_sheet_facts`) so the positive control exercises the new gate; `balance_sheet_facts=` override for adversarial tests. |
| `tests/test_t41_debt_cash_source_qualification.py` | **New** 30-test adversarial suite (§8). |
| `benchmark/collector.py` | Audit-only fix: `facts.cash` reads `market.cash_and_equivalents` (was `market.cash`, always `None`), so the trial reports real cash. No valuation/qualification impact. |
| `docs/audit/T41_DEBT_CASH_TRIAL/run_t41.py` + `t41_trial.json` | **New** frozen 50-stock harness + output. |

## 4. Operating-income reconciliation methodology

Unchanged by T41 (T37/T39). Operating income is reconciled to
`OperatingIncomeLoss` on the matching annual 10-K period; pretax income is not a
valid substitute (T37 R-1). T41 does not touch that path.

## 5. SEC concept and period matching rules

- **Cash** — `CashAndCashEquivalentsAtCarryingValue` only. The combined
  restricted+unrestricted concept and `CashCashEquivalentsAndShortTermInvestments`
  are recognised but **refused** (`CONCEPT_SUBSTITUTION`).
- **Debt** — reconstructed from the SEC debt components and the component **sum**
  must reconcile to `market.total_debt` (1% tolerance):
  - short-term: `ShortTermBorrowings`, `ShortTermDebt`, `CommercialPaper`, `OtherShortTermBorrowings`, `ShortTermBankLoansAndNotesPayable`;
  - current portion: `LongTermDebtCurrent`, `DebtCurrent`, `LongTermDebtAndCapitalLeaseObligationsCurrent`, `CurrentPortionOfLongTermDebt`, `LongTermDebtAndCapitalLeaseObligationsIncludingCurrentMaturities`;
  - long-term: `LongTermDebtNoncurrent`, `LongTermDebt`, `LongTermDebtAndCapitalLeaseObligations`, `DebtInstrumentCarryingAmount`.
- **Finance lease** — `FinanceLeaseLiability*`. If `leases_in_debt is True` the
  lease must be present and is added to debt; if `leases_in_debt is not True` a
  lease fact is a **double-count** refusal.
- **Short-term investments** — `ShortTermInvestments` / `MarketableSecuritiesCurrent`
  / `AvailableForSaleSecuritiesCurrent`; their presence is an explicit refusal
  (never part of the model's cash).
- **Identity** — every fact is matched by issuer CIK, balance-sheet period end,
  currency, unit and a single consolidated (non-dimensional) context. Mismatches
  produce `ISSUER_MISMATCH` / `CURRENCY_MISMATCH` / `UNIT_MISMATCH` /
  `DIMENSIONAL_CONTEXT_INVALID` / `CONCEPT_SUBSTITUTION`. Period-mismatched facts
  are not selected (→ `UNAVAILABLE`).

## 6. D&A fallback behavior

Unchanged by T41 (T37 R-2): a missing annual D&A that falls back to a model
assumption is recorded with its origin and cannot pass as reported history.
T41 does not touch the D&A path.

## 7. FCF/SBC methodology and disclosure

Unchanged by T41 (T37 R-4): raw FCF, SBC adjustment and SBC-adjusted FCF are
distinguished and disclosed; Reverse DCF uses one declared definition consistently.

## 8. Updated status taxonomy (RA-1)

`DEBT_CASH_SOURCE_UNVERIFIED` is a **distinct** terminal category:

- It is not `EVIDENCE_MISMATCH` (digest/attestation/identity) and not
  `HISTORICAL_INPUT_UNVERIFIED` (annual history) and not `NON_FINITE_PROJECTION`.
- It maps to the report layer's `DATA_ERROR` and is in
  `_DATA_ERROR_SOLVER_STATUSES`, so the final status is never `SOLVED`.
- The breakdown carries the per-metric reason codes, e.g.
  `CASH_AND_EQUIVALENTS:UNAVAILABLE`, `TOTAL_DEBT:MATERIAL_DIVERGENCE`.

RA-3: `EVIDENCE_MISMATCH` no longer says "(Bound Input Changed)"; the sub-reason is
`evidence_mismatch_kind ∈ {ATTESTATION, SOURCE_IDENTITY, DIGEST, BOUND_INPUT}`.

## 9. Production ingestion architecture and actual execution trace

**Actual production trace (unchanged by T41):**

```
ValuationPipeline / benchmark.collector.collect
  -> YahooFinanceProvider.get_financial_data      (provider snapshot)
  -> FinancialNormalizer / DataValidator
  -> ModelRouter -> ReverseDCFModel.calculate(data, profile)
       qualification_context = None
       -> _qualification_gate: "UNAVAILABLE_NO_EVIDENCE" -> UNQUALIFIED
```

There is **no** production SEC ingestion and **no** production attestation
signer. The balance-sheet gate therefore does not run in production today; it runs
on every **evidence-qualified** path (direct model with a context, the production
builder when a context exists, and result revalidation). This is why the frozen
50-stock trial's solver statuses are unchanged (§11) while the qualified SOLVED
count remains **0**.

**RA-2 boundary (recorded):** M5 must build the context's facts from SEC
(ticker→CIK→filing→fact), never from the provider object the forecast consumes.
Until then, no production result is source-qualified.

## 10. Tests executed and results

| Suite | Result |
|---|---|
| `tests/test_t41_debt_cash_source_qualification.py` (new) | **30 passed** |
| `tests/audit/test_t18_a04_valuation_qualification.py` | 49 passed |
| `tests/test_t39_annual_evidence_binding.py` | 40 passed |
| Consolidated evidence/qualification batch (T18/T25/T27/T29/T31/T33/T35/T37×5/T39/T41/status_matrix) | 350 passed |
| Reverse DCF / forecast / report / golden / benchmark coverage | 87 passed (golden zero drift) |
| T16/T17/T23 adversarial + eligibility + currency | 145 passed / 3 skipped |
| **Full suite** `pytest tests/` | **4605 passed / 34 failed / 26 skipped** (measured with the 28-test T41 suite; the final T41 suite is 30/30 and golden/reverse-DCF/T23 were re-verified at 99 passed after the last additive edit) |

**The 34 full-suite failures are pre-existing T37/T39 status-string debt, not
caused by T41.** Evidence:

- None of the 10 failing files constructs a `qualification_context` /
  `ValuationEvidenceContext` (`grep -c` = 0), so the T41 gate — reachable only
  when `qualification_context is not None` — never executes in them.
- Their assertions reference pre-T37/T39 statuses (`DATA_QUALITY_ERROR` vs
  `NON_FINITE_PROJECTION`, `DATA_INCONSISTENT` vs `NEGATIVE_BASE_FCF_CAPEX_CYCLE`,
  and the `test_t11` allow-list that does not recognise the new DATA_ERROR
  sub-reasons). Files: `test_non_finite_chain.py` (15), `stress/test_t02` (7),
  `test_false_solved_prevention.py` (3), `stress/test_t05` (2),
  `test_share_class_basis_gate.py` (2), `test_reporting_integrity_repair.py` (1),
  `test_mutation_guards.py` (1), `stress/test_t11` (1), `stress/test_t10` (1),
  `stress/test_t06` (1).
- T40's Role B audited a 528-test subset and reported 0 failed; these 34 live
  outside that subset. They are **out of T41 scope** (no unrelated modules were
  modified) and are recorded here for the next session.

## 11. Frozen 50-stock comparison (snapshot `20261212`, cutoff `2026-12-12T23:59:59Z`)

Same snapshot, cutoff, price basis, source policy, model config and routing as
T38/T39. Harness: `docs/audit/T41_DEBT_CASH_TRIAL/run_t41.py` →
`t41_trial.json`.

| Solver status | T39 | T41 |
|---|---:|---:|
| Solved | 19 | **19** |
| FCF Reconciliation Uncertainty | 9 | **9** |
| No Solution In Range | 9 | **9** |
| Routed out (None) | 9 | **9** |
| Negative Base FCF (CapEx/Investment Cycle) | 3 | **3** |
| Historical Input Unverified | 1 (XOM) | **1 (XOM)** |

- `total_debt` present: 50/50; `cash` present: 50/50; net-cash names: 5
  (AMD, TSLA, COST, ISRG, MRNA).
- **Debt/cash source qualification: `UNVERIFIED_NO_EVIDENCE` for all 50** (no
  production evidence context exists), so **final qualified SOLVED = 0**.
- Representative rows (debt / cash / net debt / implied CAGR):

| Ticker | Status | Debt | Cash | Net debt | Implied CAGR |
|---|---|---:|---:|---:|---:|
| NVDA | Solved | 11.0B | 10.6B | 0.4B | 30.07% |
| MSFT | FCF Reconciliation Uncertainty | 56.8B | 20.9B | 35.9B | — |
| META | FCF Reconciliation Uncertainty | 83.9B | 35.9B | 48.0B | — |
| GOOGL | Negative Base FCF | 59.3B | 30.7B | 28.6B | — |
| DUK | Negative Base FCF | 90.9B | 0.2B | 90.6B | — |
| XOM | Historical Input Unverified | 43.5B | 10.7B | 32.9B | — |
| JPM | Routed out | 500.0B | 343.3B | 156.6B | — |
| PLD | Routed out | 35.7B | 1.1B | 34.5B | — |

**Zero reproducible false-SOLVED.** The acceptance criterion is zero
false-SOLVED, not a higher SOLVED count; the count is unchanged and was not
optimised.

**This trial does not prove production readiness:** it uses the test-only signer
for the positive-control unit tests and has **no** production SEC ingestion. It
only shows the production path is unchanged and no qualified SOLVED is produced.

## 12. Remaining limitations and blockers

1. **RA-4 / RA-2 (BLOCKING M5):** no production SEC ingestion (ticker→CIK→filing→fact)
   and no production attestation signer. Production remains `UNAVAILABLE_NO_EVIDENCE`
   → `UNQUALIFIED`. M5 must fetch facts from SEC and never from the provider object.
2. **Zero/absent debt components:** the gate requires all three debt components.
   A filer that does not tag a component (e.g. zero short-term borrowings) is
   refused (`UNAVAILABLE`) even when economically fine. This is deliberate
   fail-closed behaviour; M5 must handle explicitly-reported zero components.
3. **50-stock trial is production-path only:** it does not exercise the new gate
   (no context). The gate is proven by the 30-test T41 suite, not by the trial.
4. **Pre-existing full-suite debt:** 34 stale status-string assertions from
   T37/T39 remain red (see §10). They are not T41 regressions and were left
   untouched to respect scope.

## 13. Production readiness verdict

**BLOCKED.** RA-1 (debt/cash source qualification) and RA-3 (label/sub-reason) are
implemented and unit-verified. RA-2 is recorded as an M5 constraint and RA-4
(production ingestion + signer) is unchanged, so production cannot produce a
qualified SOLVED. A fresh independent Role B review must reproduce RA-1/RA-3 and
confirm RA-2/RA-4 before any acceptance decision or M5 work.
