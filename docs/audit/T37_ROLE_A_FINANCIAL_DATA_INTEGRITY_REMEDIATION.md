# T37 — Role A Financial Data Integrity & Production Evidence Remediation

**Status:** Implementation complete for R‑1…R‑4 (code + tests). **Production
Readiness remains BLOCKED** (M1–M4 SEC ingestion is still not wired into the
production qualification path).

**Governing principle:** 宁可少一只 SOLVED，也不能多一只错误的 SOLVED — never
trade a correct refusal for an extra SOLVED.

**Input:** `docs/audit/T36_ROLE_B_INDEPENDENT_T35_ACCEPTANCE_REVIEW.md`
(verdict: ACCEPT WITH REQUIRED AMENDMENTS).

---

## 1. Baseline repository and working-tree state

| Item | Value |
|---|---|
| Repo | `telegram-stock-valuation-engine` |
| Branch | `agent/t18-a03-m5-phase1a-fix2` |
| HEAD | `7ca4ef4` (Merge origin/main into T35 branch; resolve benchmark collector conflict) |
| Prior relevant commits | `6b96b75 fix(t35): bind reverse DCF valuation to complete evidence snapshot`, `b326a55` |
| Pre-existing uncommitted edits | `CHANGELOG.md`, `docs/audit/T35_VALUATION_QUALITY_REMEDIATION.md`, `tests/audit/test_t35_valuation_quality_remediation.py` (T35 re-verification, not T37) |
| Untracked at start | `docs/audit/T36_ROLE_B_INDEPENDENT_T35_ACCEPTANCE_REVIEW.md` |
| Interpreter | Python 3.13.15; `pytest 9.2.0` in `.venv` only (system python has no pytest) |

**Baseline test results (before T37 changes):** the qualification core
(`tests/audit/`, `tests/test_t2*`/`t3*`) was green. T37 preserves every existing
gate; see §10 for the post-change runs.

**Baseline 50-stock trial (T36, snapshot `20261212`) — solver-status tally:**
`Solved 20, Data Inconsistent (FCF Caliber) 12, No Solution In Range 9, None
(routed out) 9` — total 50. Final-qualification tally: `LEGACY_UNQUALIFIED 15,
DATA_ERROR 12, NO_SOLUTION_MATHEMATICAL 9, MODEL_NOT_APPLICABLE 9,
SOLVED_OUTSIDE_ECONOMIC_BAND 5` — **SOLVED = 0**.

> Note on the T36 review's headline "SOLVED remains 20": that is the *solver*
> status (`rd_status = Solved`), not the *final qualification*. Under the T35
> evidence-binding architecture no benchmark row reaches final SOLVED without a
> production-attested evidence context, so the true final SOLVED count is 0.

---

## 2. T36 finding-by-finding remediation

### R‑1 — Operating income must be independently reconciled  ✅ addressed

* **New general validator** `analysis/metric_reconciliation.py`:
  * Canonical metric identity (`CanonicalMetric`) with an explicit, closed
    allow-list of SEC concepts per metric (`ALLOWED_SEC_CONCEPTS`).
  * `reconcile_metric(provider, sec)` fails closed on, in order: metric mismatch,
    **concept substitution** (pretax/net income attested as operating income),
    unrecognised concept, issuer/CIK mismatch, accession mismatch, amended-vs-
    original filing, currency mismatch, unit mismatch, dimensional (segment)
    context, period mismatch (annual vs quarterly/YTD, period-end, fiscal year),
    and material value divergence.
  * `detect_operating_income_substitution(...)` names the NVDA pattern: provider
    OI matches SEC *pretax* income while differing from `OperatingIncomeLoss`.
  * `reconcile_provider_against_observations(...)` is the reusable production
    **validation** step (offline, pure).
* **Wired into qualification**: `analysis/evidence_context_builder.py` now runs
  `reconcile_material_metrics_for_context(data, context)` inside
  `_validate_context`. Every material metric the provider actually carries
  (operating income, D&A, income tax, capex) must be attested by a matching SEC
  fact and reconcile to it. Missing/substituted/divergent ⇒
  `REJECTED` with `MATERIAL_METRIC_UNVERIFIED:<METRIC>:<CODE>`.
* **SEC matching rules** (see §5): issuer, accession, period type, period end
  (≤5-day slack; TTM↔annual allowed only when period ends match), fiscal year,
  currency, unit, XBRL concept, dimensional context, amendment role.

### R‑2 — Missing D&A must not silently become a 5% assumption  ✅ addressed

* `forecasts/forecast.py::ForecastEngine` now records provenance for the D&A
  ratio via `_extract_history_with_provenance`, exposed as
  `engine.last_history_provenance` and carried on `DcfPathInputs.history_provenance`
  / `FcfProjectionResult.history_provenance`.
* Three explicit origins:
  * `reported` — averaged reported D&A / revenue (verified).
  * `derived:ebitda_minus_ebit` — reported D&A missing on every period but a
    defensible EBITDA − EBIT derivation exists (verified).
  * `model_default:missing` — no reported D&A and no derivation (unverified
    placeholder; value/reason/periods recorded).
* **Fail-closed gate**: `_economic_solved_gate` adds
  `depreciation_fallback_unverified`; a SOLVED result resting on the placeholder
  is demoted to `Historical Input Unverified (Missing D&A)`. The provenance and
  a reader-facing note are written to `breakdown["historical_input_provenance"]`.

### R‑3 — Correct the refusal and data-quality taxonomy  ✅ addressed

New `SolverStatus` members (refusal behaviour unchanged; only the label/cause is
corrected), classified by `classify_economic_refusal`:

| Old label | New cause-specific label |
|---|---|
| `Data Inconsistent (FCF Caliber)` | `FCF Reconciliation Uncertainty (Projection vs Reported)` — caliber/SBC/capex-intensity gap |
| `Data Inconsistent (FCF Caliber)` | `Negative Base FCF (CapEx/Investment Cycle)` — legitimate build-out, e.g. utilities |
| (none) | `Historical Input Unverified (Missing D&A)` — R‑2 |
| `Data Quality Error (Non-Finite Projection)` | `Non-Finite Projection (Numerical Domain)` — numeric-domain failure, distinct from a missing input |

Precedence: D&A-missing > negative-base (capex cycle) > caliber mismatch. All
four map to final `DATA_ERROR` in `analysis/final_qualification.py`,
`benchmark/report.py` and the dashboard labels. **No threshold was raised and no
refusal was converted to SOLVED.**

### R‑4 — Disclose SBC-adjusted FCF methodology  ✅ addressed

* `models/reverse_dcf.py` writes `breakdown["fcf_methodology"]`:
  `definition` (`operating_cash_flow - capital_expenditure (TTM)`),
  `reported_operating_cash_flow`, `reported_capex`, `raw_reported_fcf`,
  `sbc_method`, `sbc_applied`, `sbc_deduction`, `sbc_adjusted_fcf`, `used_for`,
  `solve_basis`.
* `breakdown["projection_vs_reported_fcf"]` now carries `reported_ttm_basis`
  (`sbc_adjusted` | `raw_reported`), `reported_ttm_raw`,
  `reported_ttm_sbc_adjusted`, `sbc_adjustment` — an SBC-adjusted figure is never
  labelled raw reported FCF.
* The valuation-input fingerprint already binds SBC (via the data snapshot), so a
  changed SBC treatment cannot reuse an attestation bound to a different input
  (tested).

---

## 3. Exact files and functions changed

| File | Change |
|---|---|
| `analysis/metric_reconciliation.py` **(new)** | `CanonicalMetric`, `ALLOWED_SEC_CONCEPTS`, `concept_metric`, `MetricObservation`, `MetricReconciliation(Status)`, `reconcile_metric`, `detect_operating_income_substitution`, `observation_from_fact`, `reconcile_provider_against_observations`, `MaterialMetricReport` |
| `analysis/evidence_context_builder.py` | `_MATERIAL_METRICS`/`_PROVIDER_FIELD`; `reconcile_material_metrics_for_context`, `_material_metric_provider_value`, `_material_metric_fact`, `_parse_date`; gate added in `_validate_context` |
| `forecasts/forecast.py` | `_extract_history` → `_extract_history_with_provenance`; `_derive_da_ratio`; `last_history_provenance` |
| `forecasts/fcf_projection.py` | `DcfPathInputs.history_provenance`, `FcfProjectionResult.history_provenance`; `project_enterprise_value_from_data` attaches provenance |
| `models/reverse_dcf.py` | `classify_economic_refusal`; D&A provenance capture + note + `historical_input_provenance`; `_economic_solved_gate(da_fallback_unverified=...)`; `fcf_methodology`; `projection_vs_reported_fcf` raw/adjusted split |
| `config.py` | `SolverStatus`: `FCF_RECONCILIATION_UNCERTAINTY`, `NEGATIVE_BASE_FCF_CAPEX_CYCLE`, `HISTORICAL_INPUT_UNVERIFIED`, `NON_FINITE_PROJECTION` |
| `analysis/final_qualification.py` | `_DATA_ERROR_SOLVER_STATUSES` extended |
| `benchmark/report.py` | `_STATUS_MAP` extended (all new statuses → `DATA_ERROR`) |
| `reporting/dashboard.py` | `_MODEL_STATUS_LABELS` extended |
| `tests/audit/test_t18_a04_valuation_qualification.py` | `_material_facts`; `_context` supplies material SEC facts bound to the same data snapshot |
| `tests/test_t37_*.py` **(new)** | R‑1 module + wiring, R‑2 D&A, R‑3 taxonomy, R‑4 FCF/SBC tests |

No unrelated modules were modified. No qualification/evidence/authority gate was
weakened.

---

## 4. Operating-income reconciliation methodology

For each material metric the provider carries, the context's SEC fact is turned
into a `MetricObservation` (concept, period type/end, fiscal year, currency,
unit, CIK, accession, dimensional flag, amendment flag) and compared to the
provider observation. The validator reasons only over **SEC concept identity and
fact metadata** — it never keys off a ticker list, so the four T36 examples are
regression cases, not the mechanism. A provider value equal to SEC *pretax* income
is refused as `CONCEPT_SUBSTITUTION` even though the numbers match exactly.

---

## 5. SEC concept and period matching rules

* **Concept** (local name after `:`): operating income = `OperatingIncomeLoss`
  only; pretax = `IncomeLossFromContinuingOperationsBeforeIncomeTaxes*`; net =
  `NetIncomeLoss`/`ProfitLoss`; D&A = `DepreciationDepletionAndAmortization`/
  `DepreciationAndAmortization`/`Depreciation`; tax = `IncomeTaxExpenseBenefit*`;
  capex = `PaymentsToAcquirePropertyPlantAndEquipment`/`PaymentsForCapitalImprovements`.
* **Issuer**: normalised CIK equality.
* **Accession**: equality when an expected accession is supplied.
* **Amendment**: an amended/restated filing is refused when the original was
  expected.
* **Period**: period type must match (annual/quarterly/ttm/ytd); TTM↔annual is
  compatible **only** when period ends match (≤5 days); period end and fiscal
  year must match.
* **Currency / unit**: exact match; capex reconciles on magnitude (provider sign
  convention differs).
* **Dimensional context**: a segment/dimensional fact is refused (not a
  consolidated total).

---

## 6. D&A fallback behaviour

| Provider D&A | Derivation available | Origin | Verified | SOLVED? |
|---|---|---|---|---|
| reported | — | `reported` | ✅ | allowed |
| missing | EBITDA − EBIT > 0 | `derived:ebitda_minus_ebit` | ✅ | allowed |
| missing | none | `model_default:missing` | ❌ | **refused** (`Historical Input Unverified`) |

The placeholder is never presented as reported history; its value, origin, reason
and the affected fiscal periods are recorded in
`breakdown["historical_input_provenance"]` and in the notes.

---

## 7. FCF / SBC methodology and disclosure

`base_fcf` is the **SBC-adjusted** reference (`OCF − CapEx`, SBC charged once via
`resolve_ttm_fcf_normalized`). The raw reported FCF and the adjustment are
disclosed separately (`fcf_methodology`, `projection_vs_reported_fcf`). The
reverse-DCF solve itself runs on a **margin-built projection** (revenue ×
operating margin, SBC inside operating expense), so SBC is not double-counted —
`fcf_methodology.solve_basis` states this explicitly.

---

## 8. Updated status taxonomy

See §2 R‑3. Categories now distinguished: (1) source/data corruption, (2)
financial statement inconsistency, (3) missing/unverified evidence
(`Historical Input Unverified`), (4) invalid model input, (5) legitimate capex/
investment cycle (`Negative Base FCF (CapEx/Investment Cycle)`), (6) non-finite
projection (`Non-Finite Projection`), (7) genuine economic out-of-band
(`SOLVED_OUTSIDE_ECONOMIC_BAND`, unchanged). Every refusal carries a reason and
diagnostic evidence in `breakdown`.

---

## 9. Production ingestion architecture and actual execution trace

**Trace (production):**

1. `telegram_bot/telegram_bot.py` → `build_qualification_context(data, ticker,
   cutoff)` **with no SEC source**, so it returns an explicit `UNQUALIFIED`
   result (the code comment says exactly this).
2. `benchmark/collector.py::collect` → `build_qualification_context(...,
   qualification_context=None)` → `UNQUALIFIED`.
3. `models/reverse_dcf.py` consumes `qualification_context`; with none it returns
   `LEGACY_UNQUALIFIED`/`UNQUALIFIED` at the final layer.

**What exists vs. what is missing:**

| Step | Exists? |
|---|---|
| SEC fact extraction from a `companyfacts` payload (`data/filing_facts.extract_facts`) | ✅ |
| Material provider-vs-SEC **reconciliation** (`analysis/metric_reconciliation.py`, wired into `_validate_context`) | ✅ (this task) |
| Production SEC **fetch orchestration** (ticker → CIK → fetch latest filing → extract) into the qualification context | ❌ |
| Production **attestation signer** (the only signer is the test-only RSA signer in `tests/support/t33_provenance.py`) | ❌ |

**Conclusion:** a successful SEC HTTP request is *not* wired to a qualified fact,
and a downloaded filing is *not* automatically a production-attested observation.
The validated portion (reconciliation + fail-closed gates) is implemented and
production-capable; the ingestion/binding is the explicit blocker (§12).

---

## 10. Tests executed and results

| Suite | Result |
|---|---|
| `tests/audit/` (full qualification / authority / attestation / copy / serialization / revalidation) | **1673 passed, 3 skipped** |
| Focused: `test_reverse_dcf`, `test_forecast`, `test_dcf`, `test_golden_report` + all `test_t37_*` | **130 passed** |
| Qualification set: `test_t18_a04`, `test_t23`, `test_t25`, `test_t27`, `test_t29`, `test_t31`, `test_t33`, `test_t35` + `test_t37_*` | **291 passed** |

New T37 test files (43 tests total):

* `tests/test_t37_metric_reconciliation.py` — 26 (concept identity, T36 MSFT/NVDA/
  CAT/KO divergences, NVDA pretax substitution, wrong issuer/accession/period/
  currency/unit, amended-vs-original, dimensional context, capex sign, production
  reconciliation).
* `tests/test_t37_material_metric_qualification.py` — 7 (real
  `build_qualification_context`: positive control, pretax substitution, material
  divergence, missing metric, wrong period/issuer/currency → `REJECTED`).
* `tests/test_t37_depreciation_fallback.py` — 6 (reported / derived / placeholder
  provenance; projection carries provenance; placeholder cannot SOLVE; reported
  D&A still solves).
* `tests/test_t37_refusal_taxonomy.py` — 10 (each cause maps to its label;
  statuses distinct; report/final maps; legit D&A caliber surge ⇒ reconciliation
  uncertainty not corruption; negative base precedence; non-finite ≠ capex cycle).
* `tests/test_t37_fcf_sbc_disclosure.py` — 5 (raw vs adjusted, basis naming,
  no-SBC case, changed SBC changes bound identity, methodology states definition).

Golden report fingerprints: **no drift** (`tests/test_golden_report.py` passed;
not regenerated).

---

## 11. Frozen 50-stock comparison (snapshot `20261212`)

Same snapshot (`UVE_SNAPSHOT_ID=20261212`, `UVE_FREEZE_CACHE=1`), pinned cutoff
`2026-12-12T23:59:59Z`, same routing/model config.

**Solver-status tally:**

| | T36 | T37 |
|---|---|---|
| Solved | 20 | **19** |
| FCF Reconciliation Uncertainty | — | 9 |
| Negative Base FCF (CapEx/Investment Cycle) | — | 3 |
| Historical Input Unverified (Missing D&A) | — | 1 |
| Data Inconsistent (FCF Caliber) | 12 | — |
| No Solution In Range | 9 | 9 |
| None (routed out) | 9 | 9 |

**Every change (13):**

* **XOM**: `Solved` → `Historical Input Unverified (Missing D&A)` — R‑2 fail-closed
  (XOM annual D&A is `None` for all periods; no EBITDA−EBIT derivation).
* 9 caliber relabels (same refusal, corrected cause): MSFT, AMD, META, NFLX, NKE,
  WMT, COST, LIN, GE → `FCF Reconciliation Uncertainty`.
* 3 negative-base relabels: ORCL, GOOGL, DUK → `Negative Base FCF (CapEx/Investment Cycle)`.

**No new SOLVED. No false SOLVED.** Final-qualification tally: SOLVED = 0 in both;
XOM moved from a solved-but-unqualified legacy row to `DATA_ERROR` (fail closed).
The `LEGACY_UNQUALIFIED → UNQUALIFIED` shift for the remaining rows is a
schema-version artifact of comparing a stored old record against a freshly-built
one, not a code regression.

---

## 12. Remaining limitations and blockers

1. **Production M1–M4 SEC ingestion is NOT operational (BLOCKER).** There is no
   production ticker→CIK→filing→fact orchestration feeding
   `build_qualification_context`, and no production attestation signer (only the
   test-only RSA signer exists). Until both exist, the benchmark and the Telegram
   entry point remain `UNQUALIFIED`, and production readiness is BLOCKED.
2. **Reconciliation tolerance** defaults to 1% relative with a $1M floor. This is
   a documented policy, not a statistical constant; the T36 examples (+8%…+28%)
   are far outside it.
3. **Change in NWC** is not in the *mandatory* material set because it is usually
   derived (no single canonical concept); it is still covered indirectly by the
   derived-FCF attestation (OCF + capex).
4. **Non-finite projection** retains `DATA_QUALITY_ERROR` at the solver boundary
   (its value string already says "Non-Finite Projection"); the new
   `NON_FINITE_PROJECTION` member is the explicit taxonomy name. No behaviour
   change.
5. **Test harness re-seeds** `tests/fixtures/frozen_20261123/*` timestamps each
   pytest session (`tests/conftest.py::_seed_frozen_fixtures` →
   `scripts/seed_test_fixtures.py`). This is pre-existing and outside T37's scope;
   T37 restored the committed fixtures after test runs and did not modify the seed
   logic. (A future task should make seeding byte-stable.)
6. **50-stock trial uses the frozen cache, not live SEC ingestion**; it therefore
   proves solver/qualification behaviour, not production provenance.

---

## 13. Production readiness verdict

**BLOCKED.** R‑1…R‑4 are implemented, tested and green, and no false SOLVED was
introduced. But production SEC ingestion (fetch + fact binding + a production
attestation signer) is not operational, so the production qualification path still
cannot produce an evidence-attested SOLVED. An independent Role B review must
verify these changes before any acceptance decision or M5 work.
