# T44 — Role B Independent T43 Acceptance Review

**Reviewer:** Role B (independent financial-data / Reverse DCF / adversarial reviewer).
Not the implementation agent.

**Governing rule:** no provably non-overlapping, independently qualified debt
components, no final qualified SOLVED. 宁可少一只 SOLVED，也不能多一只错误的 SOLVED。

**Verdict: ACCEPT WITH REQUIRED AMENDMENTS.**
The central T42 debt-component overlap false-SOLVED is **independently and
definitively closed**: every overlap / duplicate / competing / total-plus-component
combination is refused, both positive representations solve, and the refusal is
fail-closed through every end-to-end path. The concept selection is semantically
sound. One **bounded, pre-existing (T41)** hardening remains: the reconciliation
compares debt by **absolute magnitude**, so a negative provider `total_debt` (or a
negative component sum) can match a positive countervalue and still yield `SOLVED`.
This is a required amendment (RA-6) before M5; it does not weaken the central fix
and, once implemented, only tightens. **Production Readiness remains BLOCKED**
(separately and independently).

No production source was modified. No commit/push/merge/PR/deploy/M5 was performed.
RA-5 (34 stale assertions) was investigated, not repaired.

---

## 1. Repository integrity

| Item | Value |
|---|---|
| Branch | `agent/t18-a03-m5-phase1a-fix2` |
| HEAD | `3d34e01` — "test(fixtures): align frozen snapshot cache schema with provider v6" (unchanged) |
| Shallow clone | yes |
| Working tree | dirty: T36–T43 uncommitted (nothing committed/pushed/merged/deployed) |
| M5 started | **no** (no production SEC ingestion, no production signer) |

**T43 production changes (working tree, inspected directly):**

- `analysis/metric_reconciliation.py` — `DebtConceptFamily`, `DEBT_CONCEPT_FAMILY`,
  `DEBT_FAMILY_METRIC`, `DEBT_REPRESENTATIONS` (A/B), `debt_concept_family`,
  `DebtSelection`, `select_mutually_exclusive_debt`, `CONCEPT_OVERLAP` /
  `AMBIGUOUS_SELECTION` statuses, `CURRENT_DEBT_TOTAL` / `LONG_TERM_DEBT_TOTAL`
  metrics; `concept_metric` consults the family map; overlapping debt concept sets
  removed from `ALLOWED_SEC_CONCEPTS`; `BALANCE_SHEET_DEBT_COMPONENTS` removed.
- `analysis/evidence_context_builder.py` — `reconcile_balance_sheet_for_context`
  now consumes `select_mutually_exclusive_debt`; lease addition guarded by
  `components_ok`.
- Tests/docs: `tests/test_t43_debt_concept_overlap.py` (22), `docs/audit/T43_*`,
  `docs/audit/T43_DEBT_OVERLAP_TRIAL/`.

No unrelated production modules were touched. `models/reverse_dcf.py`,
`analysis/final_qualification.py`, `benchmark/report.py`, `reporting/dashboard.py`
carry the T41 status plumbing (unchanged by T43) and route the new reason codes to
`DEBT_CASH_SOURCE_UNVERIFIED` → `DATA_ERROR`.

---

## 2. Independent review methodology

I rebuilt balance-sheet evidence contexts directly from the real fixture helpers
(`tests/audit/test_t18_a04_valuation_qualification.py`: `_model_data`, `_profile`,
`_context`, `_obs`, `FLOOR`, `PERIOD_END`, `CUTOFF`) and ran the **real**
`ReverseDCFModel.run(...)` with `qualification_context=...`, then the real
`evaluate_final_qualification`, `validate_current_result_qualification`, pickle
round-trip, `benchmark.report._STATUS_MAP` and `reporting.dashboard._MODEL_STATUS_LABELS`.
I did not rely on the T43 tests' assertions. (One subtlety I verified: the
`balance_sheet:<metric>:` key's second segment must be a valid `CanonicalMetric`
value, else the fact is dropped by `_balance_sheet_sec_observations` — early probes
using arbitrary keys were silently empty and were discarded as invalid.)

Commands (abridged; all `.venv/bin/python`):

```
/tmp/t44_probe.py    # Case A/B, positive A/B, unknown concept, negative component, overlaps, duplicate
/tmp/t44_probe2.py   # competing A+B, total+component, zero component, partial A/B, wrong period
/tmp/t44_probe3.py   # alias duplicate (ShortTermBorrowings+ShortTermDebt), negative total_debt
/tmp/t44_prop.py     # end-to-end propagation (solver/evaluate/validate/pickle/report/dashboard)
/tmp/t44_trial.py    # frozen 50-stock reproduction (snapshot 20261212)
```

---

## 3. Concept-family completeness and alias analysis

`DEBT_CONCEPT_FAMILY` (inspected):

| Family | Concepts | Semantic role |
|---|---|---|
| `CURRENT_TOTAL` | `DebtCurrent` | total current debt (contains short-term + current LTD) |
| `SHORT_TERM` | `ShortTermBorrowings`, `ShortTermDebt`, `CommercialPaper`, `OtherShortTermBorrowings`, `ShortTermBankLoansAndNotesPayable` | short-term borrowings / CP |
| `CURRENT_LTD` | `LongTermDebtCurrent`, `CurrentPortionOfLongTermDebt`, `LongTermDebtAndCapitalLeaseObligationsCurrent` | current portion of LTD |
| `LT_TOTAL` | `LongTermDebt`, `LongTermDebtAndCapitalLeaseObligations`, `LongTermDebtAndCapitalLeaseObligationsIncludingCurrentMaturities`, `DebtInstrumentCarryingAmount`, `DebtLongtermAndShorttermCombinedAmount`, `DebtAndCapitalLeaseObligations` | **total** long-term/total-debt — **refused** |
| `LT_NONCURRENT` | `LongTermDebtNoncurrent` | noncurrent LTD only |

Representations: **A** = `CURRENT_TOTAL + LT_NONCURRENT`; **B** = `SHORT_TERM +
CURRENT_LTD + LT_NONCURRENT`. Each is disjoint; the only overlap risk (a total plus
its own component) is structurally excluded because A uses `CURRENT_TOTAL` (never
with `SHORT_TERM`/`CURRENT_LTD`) and `LT_TOTAL` is always refused.

The aliases within each family are **alternative names for the same family**, and the
selection refuses **more than one distinct concept in a family** (`CONCEPT_OVERLAP`)
and **duplicate facts of one concept** (`AMBIGUOUS_SELECTION`). So aliases cannot be
silently summed. Verified: `ShortTermBorrowings` + `ShortTermDebt` → `DATA_ERROR`
(§6).

**Unknown concepts** (not in the map, e.g. `NotesPayableCurrent`) are **skipped**
(`if family is None: continue`) — they are not added as independent components.
Because representations A/B already cover all current and noncurrent LTD (and the
common total concepts are mapped to `LT_TOTAL` and refused), skipping an unknown is
correct when it is a component of a recognised total or a non-debt item. This is
not a false-SOLVED path in practice; see RA-7 (low) for an audit-note recommendation.

---

## 4. Representation A analysis — PASS

`CURRENT_TOTAL` (`DebtCurrent`) + `LT_NONCURRENT` (`LongTermDebtNoncurrent`) are
genuinely disjoint (current total vs noncurrent LTD). Both facts must pass the T41
identity check (CIK / period / currency / unit / dimensional context / accession
role). Short-term borrowings and current LTD are **not** re-added (A does not include
`SHORT_TERM`/`CURRENT_LTD`; an A set plus either of those is refused as overlap — §6).
Positive A (`DebtCurrent=15` + `LongTermDebtNoncurrent=85`, provider 100) → `SOLVED`.

## 5. Representation B analysis — PASS

`SHORT_TERM` + `CURRENT_LTD` + `LT_NONCURRENT` are three disjoint components (short-term
borrowings; current LTD; noncurrent LTD). Within each family only one distinct concept
and one fact are allowed. Positive B (`ShortTermBorrowings=10` + `LongTermDebtCurrent=5`
+ `LongTermDebtNoncurrent=85`, provider 100) → `SOLVED`.

---

## 6. T42 Case A and Case B reproduction — PASS (both refused)

Real model path, valid keys:

| Case | SEC facts | Provider | Result |
|---|---|---:|---|
| A | `ShortTermBorrowings=10`, `DebtCurrent=15`, `LongTermDebtNoncurrent=85` | 110 | `DATA_ERROR` / `Debt/Cash Source Unverified` |
| B | `ShortTermBorrowings=10`, `LongTermDebtCurrent=5`, `LongTermDebt=90` | 105 | `DATA_ERROR` / `Debt/Cash Source Unverified` |

Case A refuses because `DebtCurrent` (CURRENT_TOTAL) + `ShortTermBorrowings`
(SHORT_TERM) is a total-plus-component overlap (`TOTAL_DEBT:CONCEPT_OVERLAP`).
Case B refuses because `LongTermDebt` (LT_TOTAL) is ambiguous (`AMBIGUOUS_SELECTION`).
Neither produces `SOLVED`. **Both T42 false-SOLVED cases are closed.**

---

## 7. Additional adversarial results

| Probe | Expected | Actual | SOLVED? |
|---|---|---|---|
| DebtCurrent + ShortTermBorrowings + LTDNoncurrent (prov 110) | refuse | `DATA_ERROR` | no |
| DebtCurrent + LongTermDebtCurrent + LTDNoncurrent (prov 105) | refuse | `DATA_ERROR` | no |
| LongTermDebt + LongTermDebtCurrent (total + component) | refuse | `DATA_ERROR` | no |
| Competing A+B (DebtCurrent+LTDNon + STB+LTDCur) | refuse | `DATA_ERROR` | no |
| Total+component (LongTermDebt + LTDCur + LTDNon) | refuse | `DATA_ERROR` | no |
| Duplicate `ShortTermBorrowings` (10, 10) | refuse | `DATA_ERROR` | no |
| Alias duplicate `ShortTermBorrowings`+`ShortTermDebt` (same family) | refuse | `DATA_ERROR` | no |
| Partial A (only DebtCurrent) | refuse | `DATA_ERROR` | no |
| Partial B (STB+LTDCur, no LTDNon) | refuse | `DATA_ERROR` | no |
| DebtCurrent on a wrong period + LTDNon right | refuse | `DATA_ERROR` (`Evidence Mismatch`) | no |
| Zero short-term (`STB=0`+LTDCur+LTDNon, prov 90) | accept (zero is valid) | `SOLVED` | yes (correct) |
| Unknown concept `NotesPayableCurrent=50` + valid A (prov 100) | skip component | `SOLVED` | yes (see RA-7) |
| **Negative component** `STB=-10`+LTDCur 5+LTDNon 85 (sum 80, prov 80) | refuse (implausible) | `SOLVED` | **yes (RA-6)** |
| **Negative total_debt** −100 with valid A (sum +100) | refuse (sign mismatch) | `SOLVED` | **yes (RA-6)** |

All overlap / duplicate / competing / total / partial / wrong-period combinations are
refused. The two `SOLVED` cases that are not obviously correct are RA-6 (negative
debt); see §8.

---

## 8. Finding RA-6 — sign-blind debt comparison (bounded; required amendment)

**Severity:** Medium. **File/function:** `analysis/evidence_context_builder.py::reconcile_balance_sheet_for_context`, the `total_debt vs component sum` block:
`rel = abs(abs(float(debt_provider)) - abs(component_sum)) / denom`.

The comparison uses **absolute magnitudes**, so it is sign-blind:

- Provider `total_debt = -100`, SEC components sum `+100` → `abs(-100) - abs(100) = 0`
  → `RECONCILED` → **`SOLVED`** (the model then uses `total_debt = -100`, a negative
  gross debt, inflating equity and shifting the implied CAGR).
- A negative component (`ShortTermBorrowings = -10`) reduces the component sum to 80;
  a provider total of 80 then reconciles → `SOLVED` with an under-counted debt.

**Expected:** refuse (a gross debt is non-negative; provider and SEC must agree in
**sign** as well as magnitude). **Actual:** `SOLVED`.

**Is this a T43 regression?** No. The `abs()` comparison is **T41** code
(`reconcile_balance_sheet_for_context`), unchanged by T43. T43's selection correctly
selects the families; the sign-blindness is in the subsequent provider-vs-sum
comparison. It was surfaced by the T44 §5 #18 "negative debt component" probe.

**Final qualified SOLVED possible:** yes (demonstrated), but only with a negative
provider `total_debt` or a negative component sum — an unusual/sign-error input.

**Remediation:** compare **signed** values (`rel = |provider - sum| / denom`) and
reject a negative provider `total_debt` or any negative debt component (or a
sign-flipped `net_debt`). This only tightens (cannot create a new incorrect SOLVED).

---

## 9. Positive-control results

| Control | Result |
|---|---|
| Representation A (`DebtCurrent=15` + `LongTermDebtNoncurrent=85`, prov 100) | `SOLVED` |
| Representation B (`ShortTermBorrowings=10` + `LongTermDebtCurrent=5` + `LongTermDebtNoncurrent=85`, prov 100) | `SOLVED` |

Each selected fact carries valid CIK/period/currency/unit/accession/dimensional
identity; the provider comparison happens only after family selection; the model
consumes the reconciled values; the test-only signer is isolated (not production).
These are **test-only** positive controls; they do not imply production readiness.

---

## 10. End-to-end qualification propagation — PASS

For T42 Case A (a `DEBT_CASH_SOURCE_UNVERIFIED` result), verified independently:

| Surface | Result |
|---|---|
| `ReverseDCFModel.run` status | `Debt/Cash Source Unverified (No Reconciled SEC Balance Sheet)` |
| `value_per_share` / `implied_revenue_cagr` | `None` / `None` (bridge never consumed the ambiguous amount) |
| `evaluate_final_qualification({"rd_status": status})` | `DATA_ERROR` |
| `validate_current_result_qualification(result, data)` | `DATA_ERROR` |
| pickle round-trip | status preserved; `breakdown["final_status"] == "UNQUALIFIED"` |
| `benchmark.report._STATUS_MAP[status]` | `DATA_ERROR` |
| `reporting.dashboard._MODEL_STATUS_LABELS[status]` | non-SOLVED Chinese label |

No supported path converts the refusal to `SOLVED` or restores a rejected result.

---

## 11. T41 regression findings — PASS

- `tests/test_t43_debt_concept_overlap.py` (22) + `tests/test_t41_debt_cash_source_qualification.py` (30) + `tests/test_t39_annual_evidence_binding.py` (40) + `tests/audit/test_t18_a04_valuation_qualification.py` (49) → **141 passed**.
- Consolidated evidence/qualification batch (T18/T25/T27/T29/T31/T33/T35/T37×5/T39/T41/T43/status_matrix) → **372 passed**.
- Cash restricted to `CashAndCashEquivalentsAtCarryingValue`; restricted cash and
  short-term investments refused; finance lease added only when `leases_in_debt is
  True` and a failed selection is never rescued by a lease; CIK/period/currency/unit/
  dimensional/accession identity intact; `DEBT_CASH_SOURCE_UNVERIFIED` distinct;
  post-context mutation → `EVIDENCE_MISMATCH`. No T41 control weakened.

---

## 12. RA-5 full-suite findings (unchanged, not repaired)

Independent reproduction:

| Batch | Result |
|---|---|
| non-stress (non_finite_chain, false_solved_prevention, share_class_basis_gate, reporting_integrity_repair, mutation_guards) | **22 failed / 200 passed** |
| stress t02 + t06 | **8 failed / 31 passed** |
| stress t05 | **2 failed / 6 passed** |
| stress t10 + t11 | **2 failed / 22 passed** |

Total **34 failed**, identical to T42. All are the pre-existing **stale T37/T39
status-string assertions** (`DATA_QUALITY_ERROR`→`NON_FINITE_PROJECTION`,
`DATA_INCONSISTENT`→`NEGATIVE_BASE_FCF`/`FCF_RECONCILIATION_UNCERTAINTY`). The 10
failing files are tracked and **unmodified** by T43; none constructs an evidence
context, so the T43 gate never executes in them; `test_t10` baseline fails only
because its `TEST_SUBSET` contains those stale tests. **No new failure, no
SOLVED/refusal inversion.** RA-5 remains an outstanding cleanup item (not repaired).

---

## 13. Frozen 50-stock comparison (snapshot `20261212`, cutoff `2026-12-12T23:59:59Z`)

Independently re-run (`/tmp/t44_trial.py`; committed artifact untouched):

| Solver status | Count |
|---|---:|
| Solved | **19** |
| FCF Reconciliation Uncertainty | 9 |
| No Solution In Range | 9 |
| Routed out (None) | 9 |
| Negative Base FCF (CapEx/Investment Cycle) | 3 |
| Historical Input Unverified | 1 (XOM) |

- 19 solver-Solved: AVGO, BKNG, CAT, COP, CRM, CVX, ISRG, JNJ, KO, MCD, NUE, NVDA, PFE, PG, SLB, UNP, UPS, V, VZ — identical to T41/T43.
- Fetch errors: 0. Matches the committed `t43_trial.json`.
- **The trial follows the production path (no evidence context), so it does not
  exercise the debt-component gate.** Unchanged trial output is **not** proof that
  RA-1a is fixed; the gate is proven by §6–§10.

---

## 14. Production-readiness status

**BLOCKED** (independent of the verdict). No production M1–M4 SEC ingestion and no
production attestation signer exist; production returns `UNAVAILABLE_NO_EVIDENCE` →
`UNQUALIFIED`; the trial yields 0 qualified SOLVED. M5 must fetch issuer/filing/facts
from SEC and never derive SEC evidence from provider snapshots. M5 has not started.
Accepting T43 does not authorize M5.

---

## 15. Required amendments

- **RA-6 (REQUIRED before M5, bounded):** make the debt comparison **sign-consistent
  and non-negative** in `analysis/evidence_context_builder.py::reconcile_balance_sheet_for_context`
  (compare signed `provider − sum`, reject negative `total_debt` and negative debt
  components). Reproduction: §8 (provider −100 vs sum +100 → `SOLVED`; `STB=-10` →
  `SOLVED`). This is a pre-existing T41 issue, not a T43 regression.
- **RA-7 (LOW):** explicitly document/handle unknown debt concepts (they are currently
  skipped). Because A/B are complete, skipping components/non-debt is safe; an audit
  note (or an "unknown debt-like concept" refusal) would improve transparency.
- **RA-5 (STANDING):** update the 34 stale T37/T39 status-string assertions so the
  full suite is green and the T10 mutation harness can run (not repaired here).
- **RA-2 / RA-4 (STANDING):** M5 independent SEC ingestion + production signer.

---

## 16. Final verdict

**T44 verdict: ACCEPT WITH REQUIRED AMENDMENTS.**

- **Closed (independently verified):** the T42 debt-component overlap false-SOLVED.
  Case A and Case B are refused; every overlap / duplicate / alias-duplicate /
  competing-representation / total-plus-component / partial / wrong-period
  combination is refused (`DEBT_CASH_SOURCE_UNVERIFIED` → `DATA_ERROR`); both
  positive representations solve; propagation is fail-closed through solver,
  final-qualification, revalidation, pickle, report and dashboard. The concept
  selection is semantically sound (disjoint families; A/B complete; `LT_TOTAL`
  refused; duplicates refused; deterministic; provider value never used to pick
  overlapping concepts).
- **Remaining (bounded, pre-existing T41):** the debt reconciliation is sign-blind
  (`abs()` magnitude), so a negative provider `total_debt` or a negative component
  sum can match a positive countervalue and yield `SOLVED`. This is a required
  amendment (RA-6) before M5; it only tightens and cannot create a new incorrect
  SOLVED once implemented.
- **34 full-suite failures:** unchanged pre-existing T37/T39 stale assertions; no
  T43 regression; no SOLVED/refusal inversion.
- **Frozen trial:** reproduced exactly (19/9/3/9/1/9, 0 fetch errors).

Because the central defect is closed and the only remaining amendment is bounded and
tightens (it cannot produce a new incorrect SOLVED), the verdict is **ACCEPT WITH
REQUIRED AMENDMENTS**, not REJECT. **Production Readiness: BLOCKED.** RA-6 must be
implemented and independently reproduced before M5, together with RA-2/RA-4.

---

### Test commands and results

```
pytest tests/test_t43_debt_concept_overlap.py tests/test_t41_debt_cash_source_qualification.py \
       tests/test_t39_annual_evidence_binding.py tests/audit/test_t18_a04_valuation_qualification.py  -> 141 passed
pytest <consolidated T18/T25/T27/T29/T31/T33/T35/T37×5/T39/T41/T43/status_matrix>            -> 372 passed
pytest <5 non-stress failing files>                                                          -> 22 failed / 200 passed
pytest tests/stress/test_t02 tests/stress/test_t06                                           -> 8 failed / 31 passed
pytest tests/stress/test_t05                                                                 -> 2 failed / 6 passed
pytest tests/stress/test_t10 tests/stress/test_t11                                           -> 2 failed / 22 passed
/tmp/t44_trial.py (frozen 50)  -> 19 Solved / 9 FCF Recon / 9 No Solution / 3 Neg Base / 1 Hist / 9 None; 0 fetch errors
```

**Report SHA256:** recorded below (of the body above).

**Report SHA256 (of the body above):** `feb171bcb65701d3b27ea8b7f530a813c90b0fca44a68121d5ea732a9c5a8524`
