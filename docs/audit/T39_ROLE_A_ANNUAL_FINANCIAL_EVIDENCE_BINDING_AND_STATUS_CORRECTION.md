# T39 — Role A Annual Financial Evidence Binding and Status Correction

**Task:** T39 — implement the mandatory amendments from the T38 Role B review.
**Governing principle:** 宁可少一只 SOLVED，也不能多一只错误的 SOLVED.
**T38 verdict:** ACCEPT WITH REQUIRED AMENDMENTS (A-1…A-5).
**This document is implementation evidence only.** An independent Role B review
must verify the changes before any acceptance decision or M5 work.

---

## 1. Baseline repository and working-tree state

| Item | Value |
|---|---|
| Repository | `telegram-stock-valuation-engine` |
| Branch | `agent/t18-a03-m5-phase1a-fix2` |
| HEAD | `3d34e014e21e709a14678f70414755e921e21cbb` — "test(fixtures): align frozen snapshot cache schema with provider v6" |
| Shallow clone | yes (`git rev-parse --is-shallow-repository` → `true`) |
| Interpreter | `.venv/bin/python` (Python 3.13), `pytest 9.2.0` |
| Baseline trial | T36, snapshot `20261212`, cutoff `2026-12-12T23:59:59Z` |

The working tree already carried the uncommitted T36/T37/T38 work
(`analysis/metric_reconciliation.py`, the `test_t37_*` suites, the T36/T38 review
documents, `forecasts/*` and `docs/audit/T35_*` edits). Those are **pre-existing**
to T39 and are not claimed here. T39 touched only the files listed in §3.

Nothing was committed, pushed, deployed, or merged. No historical audit evidence
was deleted or rewritten.

---

## 2. T38 finding-by-finding remediation

### A-1 (MANDATORY) — reconcile annual history, not TTM only

*Finding:* `reconcile_material_metrics_for_context` read `data.ttm` only. The
forecast consumes **annual** history; a pre-context mutation of
`data.annual_income[*].revenue *= 1.5` produced `SOLVED` with implied CAGR 46.27%
(baseline 33.16%).

*Remediation:* annual material-metric reconciliation is now wired into
`_validate_context`, covering every annual driver the forecast reads:

| Canonical metric | SEC concept |
|---|---|
| revenue | `Revenues` |
| operating_income | `OperatingIncomeLoss` |
| depreciation_amortization | `DepreciationDepletionAndAmortization` |
| income_tax | `IncomeTaxExpenseBenefit` |
| capex | `PaymentsToAcquirePropertyPlantAndEquipment` |
| change_in_nwc | `IncreaseDecreaseInOperatingCapital` |

`ANNUAL_MATERIAL_METRICS` drives selection via `select_annual_observation`
(period-end match) and `reconcile_provider_against_observations`. If any annual
driver is missing, has no matching SEC fact, or diverges materially, the context
is rejected and the solver returns `HISTORICAL_INPUT_UNVERIFIED` — never
`SOLVED`. `change_in_nwc` is verified by its SEC fact when present, otherwise by
the documented derivation `NOPAT + D&A + capex − FCF`.

**Status: DONE.** All six drivers are refused when mutated before the context
(`ANNUAL_METRIC_UNVERIFIED:*`), and refused when mutated after the context
(`VALUATION_INPUT_DIGEST_MISMATCH`).

### A-2 (MANDATORY) — finish the R-3 taxonomy

*Finding:* `NON_FINITE_PROJECTION` was defined but never emitted; digest/evidence
mismatches still emitted `DATA_QUALITY_ERROR = "Data Quality Error (Non-Finite
Projection)"`.

*Remediation:* `_qualification_gate` now classifies refusals into three distinct
statuses:

* `NON_FINITE_PROJECTION` — only when the projection genuinely overflows to
  inf/nan (e.g. non-finite target EV at the solver).
* `EVIDENCE_MISMATCH` — digest / attestation / source-record / bound-value /
  bound-identity (CIK, ticker, security) mismatch.
* `HISTORICAL_INPUT_UNVERIFIED` — missing or unreconciled annual/material
  historical inputs.

`analysis/final_qualification.py`, `benchmark/report.py` and
`reporting/dashboard.py` map all three to `DATA_ERROR`. The conflated
`DATA_QUALITY_ERROR` is no longer emitted at evidence sites.

**Status: DONE.**

### A-3 (RECOMMENDED) — cover change-in-NWC and debt/cash

*Remediation:*

* `change_in_nwc` added to `ANNUAL_MATERIAL_METRICS`; reconciled to
  `IncreaseDecreaseInOperatingCapital` when present, otherwise verified by the
  documented derivation. A mutated `change_in_nwc` with no SEC fact is refused
  (`ANNUAL_METRIC_UNVERIFIED:CHANGE_IN_NWC:UNAVAILABLE`).
* Debt and cash are provider-only (no SEC balance-sheet fact is wired). They are
  bound into `valuation_input_digest`; any change after the context is built is
  refused (`EVIDENCE_MISMATCH`). A pre-context change to debt/cash is **not**
  independently detectable without SEC balance-sheet facts — documented as a
  residual limitation in §12.

**Status: DONE (NWC reconciliation + digest binding). SEC balance-sheet
debt/cash facts remain a documented limitation.**

### A-4 (LOW) — `build_qualification_context` target-CIK asymmetry

*Remediation:* `build_qualification_context` now derives `target_cik` from
`data.cik` when the caller does not supply one, and **rejects a conflict** between
a caller-supplied `target_cik` and `data.cik` (`TARGET_CIK_CONFLICT`). Missing CIK
→ `TARGET_CIK_MISSING`.

**Status: DONE.**

### A-5 (DOCUMENTATION) — reconciliation is semantic, not provenance

*Remediation:* this document records explicitly (§4, §12) that
`analysis/metric_reconciliation.py` checks **consistency of caller-supplied
metadata**, not that an accession exists in SEC. The trust boundary is the
attestation signer, which is absent in production. The T38 F-3 test-signer
forgery is recorded as a residual risk. A superseding note was added to
`docs/audit/T35_VALUATION_QUALITY_REMEDIATION.md`.

**Status: DONE.**

---

## 3. Exact files and functions changed

| File | Change |
|---|---|
| `analysis/metric_reconciliation.py` | `_select_observation`, `select_*` helpers, `reconcile_provider_against_observations`, `ANNUAL_MATERIAL_METRICS`, `PRODUCTION_MATERIAL_METRICS` (A-1/A-3). |
| `analysis/evidence_context_builder.py` | `reconcile_material_metrics_for_context` wired into `_validate_context` (A-1); `target_cik` derived from `data.cik` with conflict rejection + `_values_close` (A-4). |
| `config.py` | `SolverStatus.EVIDENCE_MISMATCH`, `SolverStatus.NON_FINITE_PROJECTION` (A-2); `HISTORICAL_INPUT_UNVERIFIED` label broadened to "(Unreconciled or Missing)". |
| `models/reverse_dcf.py` | `_qualification_gate` refusal classification (historical / evidence / insufficient); non-finite sites → `NON_FINITE_PROJECTION`; evidence sites → `EVIDENCE_MISMATCH`; identity prefixes (CIK/ticker/security) → `EVIDENCE_MISMATCH`. |
| `analysis/final_qualification.py` | `_DATA_ERROR_SOLVER_STATUSES` / `_STATUS_MAP` include the new statuses; label string updated. |
| `benchmark/report.py` | Status→report mapping for `EVIDENCE_MISMATCH`, `NON_FINITE_PROJECTION`, broadened `HISTORICAL_INPUT_UNVERIFIED`. |
| `reporting/dashboard.py` | Chinese labels for the new statuses. |
| `tests/audit/test_t18_a04_valuation_qualification.py` | Shared positive-control fixture now supplies annual SEC facts (`_annual_facts`, `_build_source_records`); three evidence-mismatch assertions updated to `EVIDENCE_MISMATCH`. |
| `tests/test_t29_final_qualification_architecture.py` | Cross-CIK test accepts the earlier `TARGET_CIK_CONFLICT` rejection. |
| `tests/test_status_matrix.py` | Stale `EXPECTED` tally (pre-T37 labels) updated to the current taxonomy. |
| `tests/test_t39_annual_evidence_binding.py` | **New** — 40 adversarial/regression tests (§8). |
| `docs/audit/T35_VALUATION_QUALITY_REMEDIATION.md` | Superseding status-taxonomy note (A-5). |
| `CHANGELOG.md` | T39 entry. |

---

## 4. Operating-income reconciliation methodology

Operating income is never silently substituted. `reconcile_metric` requires the
SEC fact's concept to belong to the metric's allowed concept set. A pretax-income
concept
(`IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest`)
is classified `CONCEPT_SUBSTITUTION`, never `RECONCILED`. The same rule applies to
net income, EBITDA, adjusted operating income and other look-alikes: an
alternative metric cannot be represented as SEC operating income.

`analysis/metric_reconciliation.py` validates **consistency of the supplied
metadata** (CIK, accession, period, concept, unit, currency, dimensional
context). It does **not** prove the accession exists in SEC — that is the
attestation signer's job, and the signer is absent in production (A-5).

---

## 5. SEC concept and period matching rules

A fact reconciles only when all of the following match:

* **Issuer/security:** `cik` equals the target CIK.
* **Concept:** the concept is in the metric's allowed set (else
  `CONCEPT_SUBSTITUTION` / `CONCEPT_UNRECOGNISED`).
* **Period type:** annual vs quarterly must match (`PERIOD_MISMATCH`).
* **Period end:** the annual observation is selected by exact `period_end`
  (fiscal-year boundary; non-calendar fiscal years supported — the positive
  control ends 2023-09-30).
* **Unit / currency:** must match (`UNIT_MISMATCH` / `CURRENCY_MISMATCH`).
* **Dimensional context:** consolidated facts only
  (`DIMENSIONAL_CONTEXT_INVALID`).
* **Amended vs original:** an amended filing is rejected when the original is
  expected (`AMENDED_FILING_MISMATCH`).
* **Accession:** an `expected_accession` mismatch is `ACCESSION_MISMATCH`.

TTM, YTD, standalone-quarter and annual figures are never compared against each
other.

---

## 6. D&A fallback behavior

Unchanged from T37 R-2 and preserved: when annual D&A is missing and not derivable
from `EBITDA − EBIT`, the forecast uses a documented 5% placeholder
(`model_default:missing`) and the result is `HISTORICAL_INPUT_UNVERIFIED`, never
`SOLVED`. The fallback origin, value, reason and affected periods are recorded in
the assumptions/audit output. A missing provider field is not automatically fatal
if an independently verified source or defensible derivation exists; only an
unverifiable material D&A fails closed. `tests/test_t37_depreciation_fallback.py`
remains green.

---

## 7. FCF / SBC methodology and disclosure

Unchanged from T37 R-4 and preserved: raw OCF, reported capex, raw FCF, the SBC
adjustment and the SBC-adjusted FCF are distinguished. Adjusted FCF is never
labelled raw reported FCF; both values are disclosed when the source permits. The
Reverse DCF solves on the "revenue × operating margin" path (operating margin
already includes SBC expense), so the SBC-adjusted FCF is a bridge/display value
and is not double-deducted. The chosen definition is reflected in the evidence
context, assumptions, report and qualification. `tests/test_t37_fcf_sbc_disclosure.py`
remains green.

---

## 8. Updated status taxonomy

| Status | Meaning |
|---|---|
| `NON_FINITE_PROJECTION` | Genuine inf/nan projection overflow. |
| `EVIDENCE_MISMATCH` | Digest / attestation / source-record / bound-value / bound-identity mismatch. |
| `HISTORICAL_INPUT_UNVERIFIED` | Missing or unreconciled annual/material historical input. |
| `FCF_RECONCILIATION_UNCERTAINTY` | Projection FCF does not reconcile with reported FCF. |
| `NEGATIVE_BASE_FCF_CAPEX_CYCLE` | Negative base FCF from a legitimate capex/investment cycle. |
| `DATA_QUALITY_ERROR` | Retained for other data-quality conditions; **no longer emitted at evidence sites**. |

All of the above map to `DATA_ERROR` at final qualification.

---

## 9. Production ingestion architecture and actual execution trace

**The production path is unchanged and remains fail-closed.**

```
YahooFinanceProvider → FinancialNormalizer → DataValidator → Classifier
  → ModelRouter → ReverseDCFModel.run(valuation_cutoff=…)
  → build_qualification_context(...)  → UNAVAILABLE_NO_EVIDENCE  (no M1–M4 evidence)
  → final qualification: UNQUALIFIED
```

There is **no production SEC ingestion** (ticker→CIK→filing→fact) and **no
production attestation signer**. `build_qualification_context` returns
`UNAVAILABLE_NO_EVIDENCE` for all 50 tickers; final `SOLVED = 0`. The annual
reconciliation and the new statuses only take effect on the evidence-qualified
path, which today is reachable only through the test-only signer. This is the
intended behaviour: the latent annual-history false-SOLVED is closed *before* a
production signer exists.

A successful SEC HTTP request is not a qualified fact; a downloaded filing is not
a reconciled value; a reconciled value is not a production-attested observation.
Each step is exercised independently by the T37/T39 suites.

---

## 10. Tests executed and results

Consolidated command (logged):

```
UVE_SKIP_FIXTURE_SEED=1 .venv/bin/python -m pytest -q -p no:cacheprovider \
  tests/test_t39_annual_evidence_binding.py \
  tests/test_t37_fcf_sbc_disclosure.py tests/test_t37_material_metric_qualification.py \
  tests/test_t37_metric_reconciliation.py tests/test_t37_depreciation_fallback.py \
  tests/test_t37_refusal_taxonomy.py \
  tests/audit/test_t18_a04_valuation_qualification.py \
  tests/audit/test_t35_valuation_quality_remediation.py \
  tests/test_t33_complete_evidence_binding.py \
  tests/test_t25_trusted_qualification.py tests/test_t27_trusted_qualification.py \
  tests/test_t29_final_qualification_architecture.py \
  tests/test_t31_false_solved_remediation.py \
  tests/test_status_matrix.py tests/test_snapshot_freeze.py \
  tests/test_provenance_four_tickers.py \
  tests/test_reverse_dcf.py tests/test_golden_report.py tests/test_forecast.py \
  tests/test_report_status.py tests/test_benchmark_coverage.py \
  tests/audit/test_t16_adversarial_solved.py tests/audit/test_t17_collector_plumbing.py \
  tests/audit/test_t17_fail_closed_status.py tests/audit/test_t17_eligibility_clause10.py \
  tests/audit/test_t17_currency_guard.py tests/audit/test_t16_mutation_audit.py
```

**Result: 560 passed, 3 skipped, 0 failed.** Golden report fingerprints:
**no drift** (not regenerated).

New T39 suite: `tests/test_t39_annual_evidence_binding.py` — **40 passed**,
covering A-1 (six annual drivers pre/post context, missing annual facts, wrong
period, non-calendar fiscal year, pure validator period/currency/unit/concept/
issuer/accession/amended/dimensional), A-2 (genuine non-finite vs digest vs
historical vs invalid attestation, distinctness, final mapping), A-3 (NWC
derivation, debt/cash digest binding), A-4 (valid/missing/conflicting CIK, ticker
mismatch, CIK mutation), and production fail-closed.

The two non-T39 test edits are justified:
* `tests/test_t29_…` — A-4 now rejects a conflicting CIK earlier; the test accepts
  the earlier, stronger rejection.
* `tests/test_status_matrix.py` — its `EXPECTED` tally predated the T37 taxonomy
  split (a pre-existing failure); updated to the current taxonomy on its pinned
  `20261123` snapshot (Solved 21, No Solution 9, FCF Reconciliation 7, Negative
  Base 3).

---

## 11. Frozen 50-stock comparison (snapshot `20261212`)

Same snapshot (`UVE_SNAPSHOT_ID=20261212`, `UVE_FREEZE_CACHE=1`), pinned cutoff
`2026-12-12T23:59:59Z`, same routing/model configuration.

| Solver status | T38 | T39 |
|---|---:|---:|
| Solved | 19 | **19** |
| FCF Reconciliation Uncertainty | 9 | 9 |
| Negative Base FCF (CapEx/Investment Cycle) | 3 | 3 |
| Historical Input Unverified | 1 | 1 (XOM; label broadened) |
| No Solution In Range | 9 | 9 |
| None (routed out) | 9 | 9 |

The 19 solver-Solved names are identical to T38:
AVGO, BKNG, CAT, COP, CRM, CVX, ISRG, JNJ, KO, MCD, NUE, NVDA, PFE, PG, SLB, UNP,
UPS, V, VZ.

Evidence-build status: `UNAVAILABLE_NO_EVIDENCE` for **50/50** → **final
`SOLVED = 0`**. No stock became newly SOLVED. No false SOLVED. The only visible
change is the XOM label, broadened from "Historical Input Unverified (Missing
D&A)" to "Historical Input Unverified (Unreconciled or Missing)" — same refusal,
same `DATA_ERROR` final status, more accurate label (A-2/A-3).

The trial uses the **production** path (no evidence), so it cannot claim
production readiness.

---

## 12. Remaining limitations and blockers

1. **Production M1–M4 SEC ingestion is not operational.** No ticker→CIK→filing→
   fact orchestration; no production attestation signer. Production returns
   `UNAVAILABLE_NO_EVIDENCE` → `UNQUALIFIED`; final `SOLVED = 0`.
2. **Reconciliation is semantic, not provenance (A-5).** It checks
   caller-supplied metadata consistency; it does not prove an accession exists in
   SEC. The trust boundary is the attestation signer.
3. **F-3 residual risk.** A caller who can mint an attestation can forge a
   self-consistent accession/CIK/source record and obtain `SOLVED` (demonstrated
   with the test-only signer). Not reachable through the supported production
   pipeline today, because the signer is absent from the production import graph.
4. **Debt/cash have no SEC balance-sheet fact.** They are provider-only and
   digest-bound; a pre-context mutation cannot be independently detected. This is
   an explicit A-3 limitation, not a silent pass.
5. **The annual SEC facts are supplied by the caller** in the test path; they are
   reconciled but not independently fetched in production.

---

## 13. Production readiness verdict

**BLOCKED.**

A-1 (annual reconciliation) and A-2 (status taxonomy) are implemented and green;
A-3 (NWC reconciliation + digest binding; debt/cash documented) and A-4 (CIK
derivation) are implemented; A-5 is documented. No production false-SOLVED is
reproducible today, and the 50-stock trial yields 0 qualified SOLVED.

Production Readiness remains **BLOCKED** because production M1–M4 SEC ingestion
and a production attestation signer are **not operational**. Do not start M5
until an independent Role B review verifies these changes.
