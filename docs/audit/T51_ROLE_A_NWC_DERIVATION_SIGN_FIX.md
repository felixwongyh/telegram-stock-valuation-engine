# T51 — ROLE A TARGETED NWC DERIVATION SIGN-CONSISTENCY FIX

**Task:** T51 — Role A targeted NWC derivation sign-consistency fix (T50 finding RA-A).
**Scope:** the single remaining T50 acceptance defect — sign-blind `change_in_nwc`
derivation fallback. No other scope.
**Governing rule:** 宁可少一只 SOLVED，也不能多一只错误的 SOLVED (no weakened gates, no
relaxed thresholds, no fallback values).
**Execution boundary:** implementation only. No commit, push, PR, merge, deploy, M5.
Production Readiness remains **BLOCKED** pending independent Role B review.

---

## 1. Root cause and exact affected function

`analysis/evidence_context_builder.py::reconcile_annual_history_for_context` derives
`change_in_nwc` (`_derive_annual_nwc` → `data.nwc_utils.infer_change_in_nwc`) when the SEC
payload carries **no** `change_in_nwc` fact, then verified it with:

```python
def _values_close(a, b, *, tolerance=0.01, abs_floor=1e6):
    denom = max(abs(a), abs(b), abs_floor)
    return abs(abs(a) - abs(b)) / denom <= tolerance   # sign-blind
```

`_values_close` compared absolute magnitudes (`|a| == |b|`), so a provider `change_in_nwc`
that was the **sign flip** of its derivation (`+X` vs `−X`, inflow vs outflow) reconciled.
`_values_close` was used only at this one call site (grep: definition + single use; no test
referenced it). The T49 fix made the SEC-fact-present path sign-aware (`reconcile_metric`)
but left this derivation fallback untouched — the exact T50 RA-A residual.

---

## 2. Implementation changes

`analysis/evidence_context_builder.py` only (no other production module):

1. Imported the documented tolerance constants
   `DEFAULT_RECONCILIATION_TOLERANCE` (1%) and `DEFAULT_RECONCILIATION_ABS_FLOOR` ($1e6)
   from `analysis.metric_reconciliation`.
2. **Removed** `_values_close` (the sign-blind helper).
3. **Added** `_reconcile_derived_nwc(provider_value, derived, period_end) -> Optional[MetricReconciliation]`,
   a signed reconciliation policy:
   - `derived is None` → `None` (caller then refuses via `reconcile_metric(provider, None)` → `UNAVAILABLE`).
   - malformed derived (non-numeric) → `UNAVAILABLE` (`ANNUAL_METRIC_MALFORMED`).
   - non-finite derived or provider → `UNAVAILABLE` (`ANNUAL_METRIC_NON_FINITE`).
   - opposite non-zero signs → `SIGN_MISMATCH` (controlled refusal; `|magnitude|` is never agreement).
   - zero vs non-zero → `SIGN_MISMATCH` (zero handled explicitly and conservatively).
   - same sign (or both zero) → the documented tolerance is applied **only after** sign
     consistency: `|p−d|/max(|p|,|d|,1e6) > 1%` → `MATERIAL_DIVERGENCE`, else `RECONCILED`.
4. The fallback now calls `_reconcile_derived_nwc(raw_f, derived, p_end)` and appends its
   row; when it returns `None` the code falls through to `reconcile_metric(provider, None)`.

No change to `reconcile_metric`, the `_SIGN_POLICY` map, the CapEx-only `MAGNITUDE` policy,
or any other metric. No model, solver, WACC, bridge, routing, ingestion, signer, or
dashboard code changed.

---

## 3. NWC sign convention and accounting formula

Convention (documented in `data/nwc_utils.py`): `change_in_nwc` is the cash **outflow into
working capital** — positive = uses cash, negative = releases cash. Capex is stored as a
negative outflow (`capex_cash_outflow = -abs(capex)`).

Derivation (`infer_change_in_nwc`), a pure algebraic inversion of the FCF identity:

```
FCF        = NOPAT + D&A + capex_outflow − change_in_nwc
change_in_nwc = NOPAT + D&A + capex_outflow − FCF
NOPAT      = operating_income × (1 − effective_tax_rate)
```

The derivation is the exact algebraic inversion of the provider's own bound inputs, so its
sign convention is correct; the defect was purely the **comparison**. No formula was
changed and the derived value was **not** forced to match the provider — a sign-flipped
provider is now refused, not coerced.

---

## 4. Positive and negative regression results

New file `tests/test_t51_nwc_derivation_sign_consistency.py` — **30 passed**.

- Negative controls (must refuse), all refused: positive provider / negative derived (same
  magnitude); negative / positive (same magnitude); positive / negative within the old 1%
  magnitude tolerance; negative / positive within tolerance; non-finite provider; non-finite
  derived; missing derivation inputs; malformed derivation inputs.
- Positive controls (must behave): positive/positive within tolerance → `RECONCILED`;
  negative/negative within tolerance → `RECONCILED`; zero/zero → `RECONCILED`; small
  difference within tolerance → `RECONCILED`; direct SEC `change_in_nwc` observation
  (same sign) → `RECONCILED`; CapEx magnitude convention → `RECONCILED` (unchanged).
- End-to-end: SEC fact selection → derivation fallback → metric reconciliation → annual
  evidence reconciliation (`report.ok`) → ingestion (`ingest_sec_evidence`) →
  `build_qualification_context`. A sign flip yields `SIGN_MISMATCH`, `ok=False`,
  `RECONCILIATION_REFUSED`, `qualified=False`.

---

## 5. Mutation test results

- **Mutation A** — remove the NWC sign-consistency check: **4 T51 tests fail** (direct +
  annual sign-flip cases become `MATERIAL_DIVERGENCE` instead of `SIGN_MISMATCH`).
- **Mutation B** — restore the old absolute-magnitude comparison (no sign check +
  `abs(abs(p)−abs(d))`): **3 T51 tests fail** (sign flips reconcile).
- Both mutations were reverted; files verified against the intended implementation
  (sign-check line and signed `rel = abs(p - d) / denom` present); **no `MUTATION` markers
  remain** in production or test files.

---

## 6. T49/T48 and historical regression results

Consolidated batch (T51 + T49 + accepted controls): **384 passed**
= T51 30 + T49/accepted 354. Covers T33 (evidence authority/signer isolation), T35,
T37×4 (metric / material / D&A fallback / FCF-SBC), T39 (annual evidence), T41 (debt/cash
source), T43/T45/T46 (debt concept overlap / signed debt), T47×3 (ingestion / signer /
identity error), T18-a04 (qualification), and T49 (RA-A/RA-B). Currency, identity, period,
unit and provenance controls remain green. No existing test was weakened or reclassified.

---

## 7. Full-suite result vs the 34-failure baseline

**34 failed / 4756 passed / 26 skipped.**

- 4756 passed = T49 baseline 4726 + 30 (T51). **Zero new failures.**
- The 34 failures are the **identical** pre-existing RA-5 set
  (`stress/test_t02…t11` 12, `test_false_solved_prevention` 3, `test_mutation_guards` 1,
  `test_non_finite_chain` 15, `test_reporting_integrity_repair` 1,
  `test_share_class_basis_gate` 2). None are in any T51 or touched suite. The RA-5 baseline
  was not modified or reclassified.

---

## 8. Changed-file list and diff summary

| File | Change |
|---|---|
| `analysis/evidence_context_builder.py` | import 2 tolerance constants; remove `_values_close`; add `_reconcile_derived_nwc` (signed policy); route NWC fallback through it. Net small, localized (~+90 / −10 lines). This file also still carries the earlier **uncommitted** T47/T49 work. |
| `tests/test_t51_nwc_derivation_sign_consistency.py` | New — 30 tests. |
| `docs/audit/T51_ROLE_A_NWC_DERIVATION_SIGN_FIX.md` | New — this report. |
| `docs/audit/T51_PROGRESS.md` | New — recovery/progress note. |
| `CHANGELOG.md` | New T51 entry. |

No unrelated module was modified; no file was reformatted or split.

---

## 9. Remaining production blockers

Unchanged and out of T51 scope: M3 annual-concept mapping composer; TTM and balance-sheet
SEC extraction; production ingestion wiring; production signer provisioning; the 34
pre-existing RA-5 failures. T51 does not claim production SEC verification.

---

## 10. Did any production qualification path change?

**No.** T51 only tightens the **annual reconciliation refusal** for the `change_in_nwc`
derivation fallback (a sign flip now refuses instead of reconciling on magnitude). The
production qualification path is unchanged and remains fail-closed:

- `SecIngestionResult.qualified` is structurally `False`; a reconciled ingestion still ends
  at `EVIDENCE_READY_UNQUALIFIED`.
- `build_qualification_context` without an independently verified, signed evidence context
  still returns `UNAVAILABLE_NO_EVIDENCE`.
- No test fixture, mock, or test signer manufactures production qualification.

**Production Readiness: BLOCKED. M5 remains prohibited.** No commit, push, merge, PR or
deployment was performed.

**T51 implementation complete — pending independent Role B review.**
