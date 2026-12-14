# T49 — ROLE A TARGETED ANNUAL RECONCILIATION HARDENING

**Task:** T49 — ROLE A TARGETED ANNUAL RECONCILIATION HARDENING
**Scope:** T48 findings **RA-A** (sign-blind annual metric reconciliation) and **RA-B**
(non-finite provider annual values silently skipped). No other scope.
**Governing rule:** 宁可少一只 SOLVED，也不能多一只错误的 SOLVED (no weakened gates,
no relaxed thresholds, no fallback values).
**Execution boundary:** implementation only. No commit, push, PR, merge, deploy, M5.
Production Readiness remains **BLOCKED** pending independent Role B review.

---

## 1. Baseline and repository integrity

- Branch: `agent/t18-a03-m5-phase1a-fix2`
- HEAD: `4f617bc848ddb6f7145b5c481961d43c5872fde1`
- Working tree at start: T47 changes uncommitted (M `CHANGELOG.md`,
  M `analysis/evidence_context_builder.py`; ?? `analysis/production_signer.py`,
  ?? `analysis/sec_evidence_ingestion.py`, ?? T47 tests/reports) plus the untracked
  T48 review. T49 builds on that tree without reverting any of it.
- No commit / push / PR / merge / deploy was performed.

Preserved intact (not modified by T49): complete evidence-context attestation,
financial input integrity checks, currency/security identity hard gates, execution
authority and one-shot lifecycle, result serialization/revalidation, dashboard/report
qualification revalidation, fail-closed behavior, and all T33/T35/T37/T39/T41/T43/T45/
T46/T47 accepted controls.

---

## 2. T48 finding → remediation

### RA-A — sign-blind annual metric reconciliation (FIXED)

**Root cause.** `analysis/metric_reconciliation.py::reconcile_metric`, step 8, compared
`abs(provider) − abs(sec)` for **every** metric. Absolute comparison is only correct for
capex (the provider stores the outflow negative, SEC as a positive payment magnitude).
Applied to operating income / NWC / tax it made a sign flip reconcile: `+30B` (provider)
vs `−30B` (SEC) passed because `|30B| == |−30B|`. A profit-to-loss substitution was
therefore indistinguishable from verification.

**Fix.**
- New status `MetricReconciliationStatus.SIGN_MISMATCH`.
- New metric-specific sign policy `_SignPolicy {SIGNED, NON_NEGATIVE, MAGNITUDE}` with an
  exhaustive `_SIGN_POLICY` map and `sign_policy(metric)` accessor.
- Step 8 is now policy-aware:
  - `SIGNED` → a sign disagreement (profit↔loss) is `SIGN_MISMATCH` (refused). Equal-sign
    values (both profit, or both loss) reconcile on `|Δ|/max(|p|,|s|)`.
  - `NON_NEGATIVE` → a negative provider **or** SEC value is `IMPLAUSIBLE_VALUE` (refused).
  - `MAGNITUDE` → absolute comparison, **capex only** (documented sign convention). It never
    loosens revenue / operating income / tax / NWC.
  - Unmapped metric → `CONCEPT_UNRECOGNISED` (refuse rather than guess).

**Metric sign semantics.**

| Metric | Policy | Rationale |
|---|---|---|
| revenue | NON_NEGATIVE | Revenue ≥ 0 |
| operating_income | SIGNED | Profit or loss |
| pretax_income | SIGNED | Profit or loss |
| net_income | SIGNED | Profit or loss |
| depreciation_amortization | NON_NEGATIVE | D&A ≥ 0 |
| income_tax | SIGNED | Expense (+) or benefit (−) |
| capex | MAGNITUDE | Provider outflow negative vs SEC positive payment |
| change_in_nwc | SIGNED | Inflow (+) or outflow (−) |
| short_term_borrowings / current_portion_long_term_debt / long_term_debt / current_debt_total / long_term_debt_total / finance_lease_liability / cash_and_equivalents / short_term_investments / total_debt | NON_NEGATIVE | Gross amounts ≥ 0 |

### RA-B — non-finite provider annual values silently skipped (FIXED)

**Root cause.** `analysis/evidence_context_builder.py::reconcile_annual_history_for_context`
used `if not _finite(raw): continue`. A present-but-non-finite value (NaN/±inf) was treated
exactly like an omission, so an all-NaN snapshot produced an empty reconciliation and
`all([]) == True` → a vacuous `ok=True`.

**Fix.** The annual loop no longer skips. For each of the six required drivers, per consumed
period:
- `None` → refusal row `ANNUAL_METRIC_MISSING:<metric>`.
- non-numeric / bool → `ANNUAL_METRIC_MALFORMED:<metric>`.
- non-finite (NaN/±inf) → `ANNUAL_METRIC_NON_FINITE:<metric>`.
- finite → reconciled (sign-aware, see RA-A).

Additional fail-closed guards:
- `< 2` annual periods → `ANNUAL_HISTORY_INSUFFICIENT` refusal (was a vacuous empty `ok`).
- `len(annuals) >= 2` but zero rows → `ANNUAL_EVIDENCE_INCOMPLETE` refusal (never `ok`).
- New helper `_annual_refusal(metric, detail)` builds an `UNAVAILABLE` row.

All six drivers (`revenue`, `operating_income`, `depreciation_amortization`, `income_tax`,
`capex`, `change_in_nwc`) are required — no metric is inferred optional from a missing or
invalid value. The change only tightens; nothing was relaxed.

---

## 3. Files and functions changed

| File | Change |
|---|---|
| `analysis/metric_reconciliation.py` | `MetricReconciliationStatus.SIGN_MISMATCH`; `_SignPolicy` enum; `_SIGN_POLICY` map; `sign_policy()`; policy-aware step 8 in `reconcile_metric` |
| `analysis/evidence_context_builder.py` | `_annual_refusal()`; `reconcile_annual_history_for_context` loop: explicit missing/malformed/non-finite refusals, vacuity guard, `<2` refusal |
| `tests/test_t49_annual_reconciliation_hardening.py` | New — 54 tests (RA-A direct + annual E2E, RA-B per-driver, full-path boundaries) |

No model, solver, WACC, bridge, routing, dashboard, ingestion or signer code was changed.

---

## 4. SEC concept and period matching rules (unchanged)

RA-A/RA-B reuse the existing period-correct `select_annual_observation` and the existing
`reconcile_metric` preconditions (concept identity, issuer CIK, accession, period_type,
period_end, fiscal_year, currency, unit, dimensional context, amended filing). T49 only
tightens the final value comparison (sign) and the input-validity gate (finite/missing).

---

## 5. Tests executed

### Targeted T49 suite — `tests/test_t49_annual_reconciliation_hardening.py` (54 passed)
- RA-A direct (12): OI sign flip (both directions) refused; OI both-positive and both-loss
  accepted; revenue sign disagreement → IMPLAUSIBLE_VALUE; NWC sign flip → SIGN_MISMATCH;
  tax sign flip → SIGN_MISMATCH; tax benefit both-negative accepted; capex magnitude
  convention reconciles; capex contradictory magnitude → MATERIAL_DIVERGENCE; magnitude
  beyond tolerance refused; within tolerance accepted.
- RA-A annual end-to-end (3): aligned ok; sign-flipped OI refused; sign-flipped NWC refused.
- RA-B (35): valid six-driver control; all-six NaN; each of six drivers NaN / +inf / −inf /
  None / malformed; non-finite SEC fact; empty input; partial drivers.
- Full-path boundary (4): ingest sign-flip → `RECONCILIATION_REFUSED`, `qualified=False`;
  ingest all-NaN → `RECONCILIATION_REFUSED`, `qualified=False`; ingest positive →
  `EVIDENCE_READY_UNQUALIFIED`, `qualified=False` (never QUALIFIED); `build_qualification_context`
  without evidence → `UNAVAILABLE_NO_EVIDENCE`.

### Mutation proof (tests are effective)
- RA-A: disabling the sign check made 2 T49 tests fail (direct + annual E2E); restored.
- RA-B: restoring the old silent-skip made all 6 `test_each_driver_nan_refused` cases fail;
  restored. Verified no `MUTATION` markers remain and both guard blocks are present.

### Consolidated accepted-control regression — 300 passed
`test_t33_complete_evidence_binding`, `audit/test_t35_valuation_quality_remediation`,
`test_t37_depreciation_fallback`, `test_t37_fcf_sbc_disclosure`,
`test_t37_material_metric_qualification`, `test_t37_metric_reconciliation`,
`test_t37_refusal_taxonomy`, `test_t39_annual_evidence_binding`,
`test_t41_debt_cash_source_qualification`, `test_t43_debt_concept_overlap` (T43/T45/T46),
`test_t47_identity_error`, `test_t47_production_signer`, `test_t47_sec_evidence_ingestion`,
`audit/test_t18_a04_valuation_qualification`.

Targeted total: **354 passed** (T49 54 + accepted controls 300).

### Full suite — 34 failed / 4726 passed / 26 skipped
- 4726 passed = T47 baseline 4672 + 54 (T49). **Zero new failures.**
- The 34 failures are the unchanged pre-existing RA-5 set
  (`stress/test_t02…t11`, `test_false_solved_prevention`, `test_mutation_guards`,
  `test_non_finite_chain`, `test_reporting_integrity_repair`, `test_share_class_basis_gate`).
  None are in any T49 or accepted-control suite.

---

## 6. Full-path verification

- Ingestion with sign-flipped / all-NaN provider annual → `RECONCILIATION_REFUSED`,
  `qualified=False`. A sign flip or corrupt snapshot cannot reach a qualified status.
- `SecIngestionResult.qualified` is structurally `False`; the positive path is
  `EVIDENCE_READY_UNQUALIFIED` (never QUALIFIED). Ingestion success ≠ qualification.
- `build_qualification_context` without an evidence context / snapshot / observations returns
  `UNAVAILABLE_NO_EVIDENCE` — no caller-supplied shortcut to a qualified context.
- No SOLVED count was increased; no gate, threshold or fallback was relaxed.

---

## 7. Financial model integrity

No model mathematics changed: solver accuracy, EV↔equity bridge, debt/cash treatment,
share-count basis, WACC/growth assumptions and industry routing are untouched. RA-A changes
only the **comparison** of provider vs SEC values; RA-B changes only whether an invalid input
is admitted. Neither alters an economic assumption.

---

## 8. Remaining limitations and blockers

Unchanged and still blocking production (not in T49 scope):

1. **M3** annual-concept mapping composer / complete point-in-time evidence composer.
2. **TTM extraction** (currently Q4 FY YTD) and **balance-sheet extraction** (T48 §7/§11).
3. **Production signer provisioning** and production evidence ingestion wiring — the real
   production path still does not build an independently verified, signed evidence context.
4. **RA-5**: 34 pre-existing failures in stress / stale-fixture / non-finite-chain /
   reporting-integrity suites (out of scope; recorded, not masked).

T49 does not claim production SEC verification and does not claim production readiness.

---

## 9. Production readiness verdict

**BLOCKED.** T49 fixes RA-A and RA-B only. Production Readiness remains blocked until M3,
TTM/balance-sheet extraction, production ingestion wiring and signer provisioning are
complete and independently reviewed. **M5 was not started.**

---

## 10. Report integrity

This report was written by the Role A agent for T49. It embeds no self-referential digest
(consistent with the T47 report convention). All numeric results above are reproducible with
the test commands listed in §5.

