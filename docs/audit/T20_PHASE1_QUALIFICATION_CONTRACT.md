# T20 PHASE 1 — QUALIFICATION CONTRACT DESIGN

Status: **READY FOR INDEPENDENT ROLE B CONTRACT REVIEW**
Scope: contract design only. No production source, test, or qualification-gate
changes were made. This document specifies required behavior; it is not an
implementation and does not declare production readiness.

## 1. Design principles

1. **Fail closed.** Missing, ambiguous, unverified, or contradictory evidence
   cannot produce a qualified result.
2. **The solver is not the final authority.** `ReverseDCFModel` / `SolverStatus`
   produces a numerical candidate; the final qualification engine produces the
   production qualification status.
3. **One final decision.** Every public output derives from one
   `FinalQualification` decision, computed after all mandatory gates.
4. **Evidence before valuation.** M1–M5 evidence qualification is mandatory for a
   qualified result; no optional context may silently become an accepted default.
5. **Price basis is part of the valuation, not a display detail.** An unverified
   price/share basis cannot support a qualified per-share result.
6. **Warnings are not Solved.** A warning is informational, non-blocking,
   conditionally blocking, or unconditionally blocking according to an explicit
   contract; it is never silently promoted to `SOLVED`.
7. **Do not auto-reject every negative-FCF company.** Distinguish structural
   negative FCF from temporary/cyclical/capex-driven negative FCF with a
   defensible normalized path.
8. **Industry-aware, not industry-blind.** Unsupported methodologies are
   `NOT_APPLICABLE`; data insufficiency is `UNQUALIFIED`/`REFUSED`; they are not
   the same condition.
9. **Preserve M1–M5.** The existing M1–M5 contracts and their semantics are
   consumed, not rewritten.
10. **Machine-readable and deterministic.** Every blocking condition has a code,
    severity, scope, source, and evidence; identical inputs produce identical
    qualification decisions.

## 2. Baseline and compatibility references

| Item | Value |
|---|---|
| Production / audited HEAD | `b326a5587887b75165acf4f3c4285e44d8178c03` |
| Current working HEAD | `0ffbb734cab70e0a1365a4e651bc723244e5fbff` |
| Primary Phase 0 artifact | `docs/audit/T20_PHASE0_ROOT_CAUSE_CONSOLIDATION.md` |
| T19 artifacts | `docs/audit/T19_50_STOCK_TRIAL/` (preserved) |
| T19 Role B review | `T19_ROLE_B_INDEPENDENT_FINAL_REVIEW.md` — PARTIAL ACCEPT; NOT READY justified |
| M1–M5 evidence interfaces | `data/filing_facts.py` (`FilingFactObservation`, `FilingFactReasonCode`, `AmendmentRole`), `data/sec_concept_resolver.py` (`MappingDecision`, `MappingStatus`, `ConceptReasonCode`), `data/pit_cutoff_resolver.py` (`PitCutoffReasonCode`, `CutoffStatus`, `PitObservationVerdict`), `analysis/valuation_qualification.py` (`QualificationStatus`, `InputQualification`, `QualifiedInputs`, `qualify_fact`), `analysis/historical_evidence_snapshot.py` (`QualifiedSnapshot`, `compose_snapshot`, `SnapshotStatus`, `CompositionPolicy`, `PeriodPolicy`, `CrossAccessionPolicy`) |
| Existing qualification seams | `models/solved_eligibility.py`, `analysis/price_basis_qualification.py`, `models/base.py::apply_price_basis_gate`, `models/reverse_dcf.py::qualification_context`, `benchmark/collector.py::TickerFacts`, `reporting/dashboard.py` |

The design preserves the M1–M5 status semantics: only the composer may produce a
`QualifiedSnapshot`; `QualificationStatus.QUALIFIED` means the evidence inputs are
qualified; `MISSING_EVIDENCE`, `REJECTED`, and `UNRESOLVED` are not qualified.

## 3. RC-1 — SOLVED ELIGIBILITY CONTRACT

### 3.1 Required inputs

The eligibility gate receives, at minimum:

- price, market shares, TTM shares, share basis, target EV, `target_ev_basis`;
- WACC (raw, selected, clamped), terminal growth, revenue/margin/capex/NWC/tax
  inputs;
- solver metadata (`converged`, `relative_residual`, `n_roots`, `root`,
  `search_bounds`, `failure`);
- `growth_band_verdict`, `fcf_base_quality`, `projection_vs_reported_fcf`,
  `wacc_clamped`, `terminal_fcf_negative`, `terminal_value_inflated`,
  `tv_share`, `abnormal_margin`, `missing_history`, `mixed_currencies`;
- evidence qualification (`QualificationStatus`, `QualifiedSnapshot`);
- price-basis assessment;
- industry/model applicability.

### 3.2 Condition taxonomy

| Condition | Machine code | Severity | Blocking behavior |
|---|---|---|---|
| Missing mandatory input | `MISSING_MANDATORY_INPUT` | UNCONDITIONAL_BLOCK | Refuse; no number |
| Non-finite/invalid input | `NON_FINITE_INPUT` | UNCONDITIONAL_BLOCK | Refuse |
| Negative base FCF — structural/unsupported | `NEGATIVE_FCF_STRUCTURAL` | UNCONDITIONAL_BLOCK | Refuse or `UNQUALIFIED` diagnostic; no plain Solved |
| Negative base FCF — temporary/cyclical with defensible normalized FCF | `NEGATIVE_FCF_TEMPORARY` | CONDITIONAL_BLOCK | `APPROXIMATE` only with explicit normalized FCF; never `QUALIFIED` |
| Negative base FCF — ambiguous/insufficient | `NEGATIVE_FCF_AMBIGUOUS` | UNCONDITIONAL_BLOCK | Refuse |
| Heavy capex 0.70–1.00 × OCF | `HEAVY_CAPEX_WARNING` | CONDITIONAL_BLOCK | `APPROXIMATE` with capex-normalized path; never `QUALIFIED` |
| Heavy capex ≥ 1.00 × OCF | `HEAVY_CAPEX_SEVERE` | UNCONDITIONAL_BLOCK | Refuse or `UNQUALIFIED` diagnostic |
| `DATA_QUALITY_WARNING` with known blocking subcode | `DATA_QUALITY_WARNING_BLOCKING` | CONDITIONAL/UNCONDITIONAL per subcode | No `QUALIFIED`; `APPROXIMATE` only if allowlisted |
| Unknown/generic `DATA_QUALITY_WARNING` | `DATA_QUALITY_WARNING_UNKNOWN` | UNCONDITIONAL_BLOCK | Fail closed; refuse |
| Projection/reporting FCF mismatch > 50% | `PROJECTION_CALIBER_MISMATCH` | CONDITIONAL_BLOCK | `APPROXIMATE` with explicit caliber; never `QUALIFIED` |
| Projection mismatch > 100% or sign flip | `PROJECTION_CALIBER_SEVERE` | UNCONDITIONAL_BLOCK | Refuse or `UNQUALIFIED` |
| WACC clamp material | `WACC_CLAMP_MATERIAL` | CONDITIONAL_BLOCK | `APPROXIMATE` with raw/clamped disclosure; never `QUALIFIED` |
| WACC clamp immaterial | `WACC_CLAMP_INFO` | INFO | Informational; may remain `QUALIFIED` with disclosure |
| Abnormal operating margin | `ABNORMAL_OPERATING_MARGIN` | UNCONDITIONAL_BLOCK | Refuse; data integrity |
| Revenue/operating-income inconsistency | `REVENUE_OI_INCONSISTENCY` | UNCONDITIONAL_BLOCK | Refuse; data integrity |
| Missing history (< 3 usable years) | `MISSING_HISTORY_SEVERE` | UNCONDITIONAL_BLOCK | Refuse |
| Missing history (3–4 usable years) | `MISSING_HISTORY_LIMITED` | CONDITIONAL_BLOCK | `APPROXIMATE` only; never `QUALIFIED` |
| Mixed currencies | `MIXED_CURRENCIES` | UNCONDITIONAL_BLOCK | Refuse for per-share and enterprise |
| Unsupported model/assumption | `UNSUPPORTED_MODEL` | UNCONDITIONAL_BLOCK | `NOT_APPLICABLE`/refuse |
| Solver not converged | `SOLVER_NOT_CONVERGED` | UNCONDITIONAL_BLOCK | Refuse |
| Multiple roots | `MULTIPLE_ROOTS` | UNCONDITIONAL_BLOCK | Refuse |
| Root independently recomputed fails | `ROOT_RECOMPUTE_FAILED` | UNCONDITIONAL_BLOCK | Refuse |
| Residual exceeds tolerance | `RESIDUAL_EXCEEDED` | UNCONDITIONAL_BLOCK | Refuse |
| Non-finite output / numerical instability | `NUMERICAL_INSTABILITY` | UNCONDITIONAL_BLOCK | Refuse |
| Terminal FCF negative / terminal value suppressed | `TERMINAL_FCF_NEGATIVE` | CONDITIONAL_BLOCK | `APPROXIMATE`/refuse; never plain `QUALIFIED` |
| Terminal value inflation / extreme TV share | `TERMINAL_VALUE_INFLATED` | CONDITIONAL/UNCONDITIONAL per threshold | `APPROXIMATE` or refuse |
| Price-basis unverified | `PRICE_BASIS_UNVERIFIED` | CONDITIONAL_BLOCK for enterprise; UNCONDITIONAL for per-share | Per-share unqualified; enterprise only if target EV qualified |
| Price-basis blocked | `PRICE_BASIS_BLOCKED` | UNCONDITIONAL_BLOCK | Refuse per-share; enterprise only if independent EV |
| Evidence context missing | `EVIDENCE_CONTEXT_MISSING` | UNCONDITIONAL_BLOCK for `QUALIFIED` | `UNQUALIFIED`/`REFUSED`; no `QUALIFIED` |
| Evidence rejected/unresolved | `EVIDENCE_NOT_QUALIFIED` | UNCONDITIONAL_BLOCK | Refuse or unqualified |
| Synthetic data | `SYNTHETIC_DATA` | UNCONDITIONAL_BLOCK for `QUALIFIED` | Unqualified/refuse |
| Derived/unverified FCF | `DERIVED_FCF_UNVERIFIED` | CONDITIONAL_BLOCK | `APPROXIMATE` with provenance; no `QUALIFIED` unless evidence supports |

### 3.3 Warning semantics

- **Informational**: disclosed but does not affect the model premise or result;
  may remain `QUALIFIED` with the warning attached.
- **Non-blocking**: disclosed, does not change the numerical result materially;
  may remain `QUALIFIED` with a mandatory disclosure.
- **Conditionally blocking**: permits `APPROXIMATE` (qualified with limitations)
  only when an explicit normalized/steady-state path and sensitivity are supplied;
  never `QUALIFIED` or plain `SOLVED`.
- **Unconditionally blocking**: no qualified result; `REFUSED` or `UNQUALIFIED`
  diagnostic only.

### 3.4 Negative-FCF rule (not auto-reject)

- `NEGATIVE_FCF_STRUCTURAL`: no defensible normalized/steady-state FCF, or
  revenue/margins indicate an unsupported business model → refuse/unqualified.
- `NEGATIVE_FCF_TEMPORARY`: negative TTM FCF driven by a documented capex cycle,
  SBC timing, or working-capital swing, with a defensible normalized FCF and
  historical evidence → `APPROXIMATE` only, with the normalized FCF and
  sensitivity disclosed.
- `NEGATIVE_FCF_AMBIGUOUS`: insufficient evidence to distinguish → refuse.
- No rule may automatically classify every negative-FCF company as invalid.

## 4. RC-2 — PRICE-BASIS CONTRACT

### 4.1 Genuine quote requirements

A price basis is `QUALIFIED` only when all hold:

1. `price` is finite and > 0.
2. `price_timestamp` is a genuine quote instant, timezone-aware, canonical UTC;
   `market.as_of` (fetch time) is not a quote timestamp.
3. The quote is not in the future relative to the valuation cutoff.
4. The quote is within the freshness window:
   - hard stale block: existing `STALE_WINDOW_DAYS=7.0` (policy, conservative);
   - `QUALIFIED` per-share: ≤ 1 trading day / 3 calendar days (policy; a
     reverse-DCF target price must reflect the current market price).
5. `quote_currency` matches the statement/cash-flow currency.
6. `market_shares` is finite and > 0; `share_effective_date` ≤ cutoff.
7. Market shares and the model’s per-share denominator are the same basis, or a
   documented reconciliation is supplied. The existing
   `SHARE_COUNT_COMPARABLE_TOL=0.10` is the compatibility tolerance; > 10%
   difference requires reconciliation or `UNQUALIFIED`.
8. Market cap consistency (`price × market_shares`) is within tolerance; a broken
   identity is a data-identity defect.

### 4.2 Failure behavior

| Condition | Code | Behavior |
|---|---|---|
| Missing quote timestamp | `PRICE_TIMESTAMP_MISSING` | `UNVERIFIABLE`; no `QUALIFIED` per-share; enterprise only if target EV independently qualified |
| Future quote | `PRICE_FUTURE` | `BLOCKED`; per-share withheld |
| Stale quote beyond hard window | `PRICE_STALE` | `BLOCKED`; per-share withheld |
| Naive/hostile timestamp | `PRICE_TIMESTAMP_UNTRUSTED` | `BLOCKED`; per-share withheld |
| Zero/negative price | `PRICE_INVALID` | `BLOCKED` |
| Zero/negative market shares | `SHARES_INVALID` | `BLOCKED`; per-share withheld |
| Market vs TTM shares > 10% | `SHARE_BASIS_MISMATCH` | `UNQUALIFIED` unless reconciled |
| Currency mismatch | `CURRENCY_MISMATCH` | `BLOCKED` for per-share and enterprise |
| Market-cap identity broken | `MARKET_CAP_IDENTITY_BROKEN` | `BLOCKED`/`UNQUALIFIED` |

### 4.3 Enterprise-level vs per-share

- **Enterprise-level implied operating expectations (A)**: implied revenue CAGR,
  operating margin, FCF margin, WACC/TG implied values, enterprise value.
- **Per-share implied expectations (B)**: implied price per share and per-share
  fair value.

A may remain available when B is unqualified **only** if:

- `target_ev_basis = QUALIFIED_MARKET_EV` (an independently qualified enterprise
  value), and
- all enterprise-level gates (evidence, financial, solver, industry) pass.

If A is derived from the same unverified `price × shares`, A is **not qualified**;
it may be shown only as an `UNQUALIFIED` diagnostic. The current ReverseDCF derives
the target EV from price × TTM shares, so with an unverified price basis, both A
and B are unqualified unless an independent qualified EV is supplied.

`target_ev_basis` is a required field:

- `QUALIFIED_MARKET_EV`
- `DERIVED_FROM_QUALIFIED_PRICE_AND_SHARES`
- `DERIVED_FROM_UNVERIFIED_PRICE_OR_SHARES`
- `UNVERIFIED`

`QUALIFIED_ENTERPRISE_ONLY` is legal only for the first two; the third/fourth
cannot support a qualified result.

## 5. RC-3 — EVIDENCE QUALIFICATION INTEGRATION

### 5.1 Mandatory production context builder

A single production component (design name: `ProductionQualificationContextBuilder`)
owns context construction. It is called by every supported production entry point
before the model:

- `ValuationPipeline.run` (Telegram/production);
- `benchmark.collector.collect` (production-mirroring benchmark/audit);
- any future public entry point that produces a valuation.

The builder consumes the M1–M5 contracts and returns a `QualificationContext`
containing a `QualifiedSnapshot` or a non-qualified `QualificationStatus`. The
builder owns:

- identity resolution (ticker/CIK/accession/form);
- M1 filing facts (`FilingFactObservation`, source SHA256, source evidence ID,
  period, unit, scale);
- M2/M4 cutoff resolution (`PitCutoffResolver`, availability, cutoff eligibility);
- M3 concept mapping (`MappingDecision`, taxonomy/namespace, mapping authorization,
  identity binding, no fuzzy/suffix/case folding);
- M5 snapshot composition (`compose_snapshot`, `QualifiedSnapshot`, coherence,
  period/cross-accession policy);
- provenance and status serialization.

### 5.2 Required provenance

At minimum:

- source document/accession/CIK/form/filing date;
- source SHA256 and source evidence ID;
- observation period/unit/scale;
- availability timestamp and valuation cutoff;
- concept taxonomy/namespace and mapping decision;
- identity binding to the exact observation;
- transformation provenance (`REPORTED` / `DERIVED` / `ESTIMATED` / `IMPUTED` /
  `MISSING`);
- composer version and context ID.

### 5.3 Cutoff and timestamp rules

- `valuation_cutoff` must be timezone-aware, canonical UTC, and valid; naive or
  malformed cutoffs are refused.
- Every observation must be available at or before the cutoff; no future filing,
  no post-cutoff restatement unless known at the cutoff.
- Missing availability timestamp → `MISSING_EVIDENCE`; future timestamp →
  `REJECTED`; conflicting filings → `UNRESOLVED`/`REJECTED` per M2/M5.
- The M2/M4 resolver’s existing fail-closed semantics are preserved.

### 5.4 Missing-context behavior

- `EVIDENCE_CONTEXT_MISSING`: no `QUALIFIED`; final status is
  `UNQUALIFIED`/`REFUSED`/`APPROXIMATE` per the final engine; never a silent
  default.
- The existing `UNAVAILABLE_NO_EVIDENCE` marker is a diagnostic, not a
  qualification.
- `QualificationStatus.MISSING_EVIDENCE` / `REJECTED` / `UNRESOLVED` cannot produce
  `FINAL_QUALIFIED`.

### 5.5 Public API requirements

- `ModelRouter.run_all` and `ReverseDCFModel.run` accept a
  `QualificationContext` / `QualifiedSnapshot`.
- Production callers must supply it; a `None`/absent context is an explicit
  `EVIDENCE_CONTEXT_MISSING` gate, not an accepted default.
- Direct model API without context returns an unqualified/refused result, not
  `SOLVED`.
- `QualifiedSnapshot` remains constructible only by `compose_snapshot`; no caller
  may forge a qualified context.

### 5.6 Fallback restrictions

- Synthetic data → `SYNTHETIC_DATA`; never `QUALIFIED`.
- Derived/unverified FCF → `DERIVED_FCF_UNVERIFIED`; `APPROXIMATE` only with
  provenance; never `QUALIFIED` unless the reported/evidence path supports it.
- ML rule fallback affects routing only; it cannot bypass evidence/price gates.
- Router exception → `REFUSED`; direct API exception → `REFUSED`/`INSUFFICIENT`.
- Normalized growth solve → `APPROXIMATE`; never `QUALIFIED` without evidence and
  price basis.

### 5.7 Serialization

The context ID, evidence status, cutoff, source hashes, mapping authorization,
identity binding, and composer version must be serialized into the final output.
The report must show `evidence_qualification` as a first-class status, not a
breakdown key.

## 6. RC-4 — FINANCIAL QUALIFICATION

### 6.1 Negative FCF

- **Rationale**: a negative base FCF cannot support a growth interpretation unless
  a defensible normalized/steady-state FCF exists. A temporary capex cycle is
  different from a structurally cash-consuming business.
- **Inputs**: TTM OCF, capex, FCF, SBC, NWC, annual history, revenue/margins,
  industry.
- **Condition**: `base_fcf < 0`; classify `STRUCTURAL` / `TEMPORARY` / `AMBIGUOUS`
  using normalized FCF, history, and business model.
- **Severity**: structural/ambiguous → unconditional; temporary → conditional.
- **Behavior**: no `QUALIFIED`/plain `SOLVED`; temporary may be `APPROXIMATE` with
  explicit normalized FCF and sensitivity.
- **Regression**: DUK/GOOGL/ORCL (structural in the frozen data); AMZN/TSLA
  (capex-driven, normalized path); MRNA (structural/unsupported).

### 6.2 Heavy capex

- **Rationale**: when capex consumes most of OCF, a single year’s reinvestment
  dominates the FCF base; the implied growth is a capex artifact, not a growth
  expectation.
- **Inputs**: `capex`, `operating_cash_flow`, `free_cash_flow`.
- **Condition**: `abs(capex)/OCF >= 0.70` warning/conditional; `>= 1.00` severe.
- **Severity**: conditional (0.70–1.00); unconditional (≥ 1.00) for plain
  `QUALIFIED`.
- **Behavior**: `APPROXIMATE` only with a capex-normalized/steady-state path and
  explicit assumptions; never plain `QUALIFIED`.
- **Threshold justification**: 0.70/1.00 are the existing `_fcf_base_quality`
  thresholds; 70% leaves little distributable FCF; 100% means capex exceeds OCF.
  These are conservative policy/calibration thresholds, not universal laws.
- **Regression**: META (78%), DUK (145%), SO (138%), NEE (72%), AMZN (90%).

### 6.3 Abnormal margins

- **Rationale**: operating income above revenue or below zero with positive
  revenue is economically impossible/abnormal and corrupts NOPAT/FCF.
- **Inputs**: revenue, gross profit, operating income, industry.
- **Condition**: `OI > revenue`, `OI > gross profit`, `gross_profit < 0`, or
  `OI < 0` with positive revenue (industry exceptions for financials/REITs).
- **Severity**: unconditional for impossible; conditional for industry-specific
  negative margins.
- **Behavior**: refuse/unqualified; no `QUALIFIED`.
- **Regression**: MSFT OI=5× revenue; GOOGL quarterly EBIT > gross profit
  (historical pollution).

### 6.4 Projection-caliber mismatch

- **Rationale**: the projection path (NOPAT + D&A − capex − ΔNWC) and reported FCF
  (OCF − capex) can diverge materially; >50% means the implied growth is driven by
  caliber, not economics.
- **Inputs**: `projection_year1`, `reported_ttm`, `relative_gap`, sign.
- **Condition**: `abs(relative_gap) > 0.50` conditional; `> 1.00` or sign flip
  severe.
- **Severity**: conditional/severe; never `QUALIFIED` when >50%.
- **Behavior**: `APPROXIMATE` with explicit caliber and sensitivity; severe →
  refuse/unqualified.
- **Threshold justification**: 50% is the existing disclosure threshold from
  T18/T19; 100%/sign flip is a severe caliber failure. Policy/calibration, not a
  universal law.
- **Regression**: NFLX, GOOGL, META, ORCL, DUK, WMT.

### 6.5 Missing history

- **Rationale**: a growth forecast needs historical margins, capex, NWC, tax, and
  revenue behavior; TTM-only is insufficient for a qualified growth path.
- **Inputs**: annual income/cashflow/balance-sheet years, usable coverage.
- **Condition**: < 3 usable years → severe; 3–4 → limited; ≥ 5 → supported.
- **Severity**: severe/conditional; never `QUALIFIED` with < 5 years unless the
  industry/model policy explicitly allows a shorter history.
- **Threshold justification**: existing `RECOMMENDED_ANNUAL_YEARS=5`; 3 is the
  minimum for a multi-year margin/capex pattern. Policy.
- **Regression**: missing_history; newly listed/short-history names.

### 6.6 WACC clamp

- **Rationale**: a clamp means the raw WACC was outside the allowed band; the
  implied growth is sensitive to the clamp, and a qualified result needs the raw
  and clamped values disclosed.
- **Inputs**: `wacc_raw`, `wacc_clamped`, `wacc_clamp_reason`, delta bps, implied
  CAGR impact.
- **Condition**: material if > 50 bps or > 1 pp implied CAGR (policy; calibrate in
  Phase 2); immaterial → informational.
- **Severity**: conditional/unconditional if the clamp is the only reason a root
  exists; never `QUALIFIED` when material.
- **Behavior**: `APPROXIMATE` with raw/clamped disclosure; refuse if the clamp
  makes the solve non-economic.
- **Regression**: DUK.

### 6.7 Revenue/operating-income inconsistencies

- **Rationale**: OI > revenue, gross profit < 0, revenue ≤ 0, or TTM/annual
  mismatch indicates data pollution or a wrong field mapping.
- **Inputs**: revenue, gross profit, OI, net income, TTM/annual.
- **Condition**: economic impossibility or material mismatch; industry exceptions.
- **Severity**: unconditional for impossible; conditional for mismatch.
- **Behavior**: refuse/unqualified; no `QUALIFIED`.
- **Regression**: GOOGL quarterly EBIT pollution; abnormal margin.

### 6.8 Financial metric normalization

- **Rationale**: SBC, D&A, capex, NWC, tax, and one-offs must be normalized
  consistently; the projection path and the data-quality warnings must use the
  same FCF caliber.
- **Inputs**: `sbc`, `da`, `capex`, `nwc`, `tax`, `free_cash_flow`,
  `operating_cash_flow`, `resolve_ttm_fcf_normalized`, `projection_vs_reported_fcf`.
- **Condition**: normalization changes the sign/scale of FCF, or the projection
  caliber differs from the reported FCF.
- **Severity**: conditional; disclose provenance; never `QUALIFIED` if the
  normalized path is the only thing making the number positive without evidence.
- **Regression**: GOOGL/META SBC; NFLX D&A; ORCL capex.

## 7. RC-5 — FINAL QUALIFICATION ENGINE

### 7.1 Single authority

The final qualification engine (FQE) is the only component that assigns the
production qualification status. The solver, router, renderer, collector, and
Telegram layer may read the FQE result but may not override it.

### 7.2 Gate execution order

1. `G0` Input integrity (presence, finite, currency, cutoff).
2. `G1` Evidence qualification (M1–M5 context; `QualificationStatus`).
3. `G2` Price-basis qualification (quote, timestamp, currency, shares).
4. `G3` Industry/model applicability.
5. `G4` Solver (ReverseDCF).
6. `G5` Financial qualification (negative FCF, heavy capex, abnormal margin,
   projection mismatch, missing history, WACC clamp, revenue/OI inconsistency,
   normalization).
7. `G6` Solved eligibility (composite, all mandatory conditions).
8. `G7` Final qualification engine (aggregate, precedence, status).
9. `G8` Serialization (final status and all fields).

`G2` must be available to `G6`/`G7`; the current ordering (solved eligibility
inside the solver before the base price gate) is not compliant. The final engine
runs after all gates.

### 7.3 Final status taxonomy

| Final status | Meaning | Per-share allowed? |
|---|---|---|
| `QUALIFIED` | All mandatory gates pass; evidence and price basis qualified; solver and financial conditions pass | Yes |
| `QUALIFIED_ENTERPRISE_ONLY` | Enterprise-level inputs/target EV qualified; per-share price/share basis unqualified | No; enterprise-level only |
| `APPROXIMATE` | A result with explicitly disclosed conditional limitations (normalized FCF, capex-normalized path, caliber mismatch, WACC clamp, limited history) | Only with a per-share `APPROXIMATE` label; never `QUALIFIED` |
| `UNQUALIFIED` | A solver number exists but a mandatory qualification failed; diagnostic only | No qualified per-share; display only as unqualified |
| `REFUSED` | No result: missing/invalid mandatory input, unconditional block, unsupported model, no root, numerical failure | No |
| `NOT_APPLICABLE` | Methodology incompatibility (banks/insurers/REITs, etc.) | No; route to alternative |

The final status is orthogonal to `SolverStatus`; the solver status is preserved
for diagnostics.

### 7.4 Status precedence

1. `NOT_APPLICABLE` when the methodology is incompatible and no FCF model is
   applicable.
2. `REFUSED` when any unconditional block/insufficient mandatory condition exists.
3. `UNQUALIFIED` when a solver number exists but a mandatory qualification failed
   and the result is not eligible for `APPROXIMATE`.
4. `APPROXIMATE` when conditional limitations are allowed and explicitly
   disclosed.
5. `QUALIFIED_ENTERPRISE_ONLY` when enterprise gates pass but per-share fails.
6. `QUALIFIED` only when every mandatory gate passes and per-share is qualified.

A `NOT_APPLICABLE` result must not hide a data-quality failure for an applicable
model; `G3` is evaluated before `G5`/`G6`, and the industry reason is recorded.

### 7.5 Contradiction prevention

The FQE must reject/flag any of:

- `QUALIFIED` with any blocking gate;
- `QUALIFIED` per-share with `price_basis != QUALIFIED` or evidence not qualified;
- `QUALIFIED_ENTERPRISE_ONLY` with a per-share value;
- `APPROXIMATE` without a limitation list;
- `UNQUALIFIED`/`REFUSED` with a qualified per-share value;
- `final_status` inconsistent with `solver_status` (e.g., `SOLVED` + `REFUSED`
  without an explanation);
- any renderer using `solver_status` as the final status.

### 7.6 Serialization contract

`FinalQualification` must carry:

- `final_status`, `solver_status`, `enterprise_status`, `per_share_status`;
- `gate_results[]` (gate ID, status, severity, code, message, evidence, scope,
  source, as-of);
- `blocking_conditions[]`, `warnings[]`, `limitations[]`;
- `evidence_context_id`, `evidence_qualification`, `valuation_cutoff`;
- `price_basis` (quote timestamp, source, currency, shares, share basis,
  `per_share_eligible`);
- `target_ev_basis`, `enterprise_value`, `value_per_share`;
- `fcf_base_quality`, `growth_band_verdict`, `projection_vs_reported_fcf`,
  `wacc_raw`/`wacc_clamped`/`wacc_clamp_reason`, `terminal_fcf_negative`,
  `terminal_value_inflated`, `tv_share`;
- `as_of`, `version`, `context_hash`.

All public outputs (`ValuationResult`, `TickerFacts`, dashboard, Telegram) derive
from this object; the collector must capture values, not just breakdown keys.

## 8. Industry compatibility

| Business model | Methodology support | Routing | Qualification behavior |
|---|---|---|---|
| Banks | Unsupported FCF | Bank DDM/RIM | `NOT_APPLICABLE` for FCF; never force FCF |
| Insurers | Unsupported FCF | Insurance/NAV | `NOT_APPLICABLE` for FCF |
| REITs | Unsupported FCF | REIT NAV/FFO | `NOT_APPLICABLE` for FCF |
| Payments | Supported | FCF | Qualified only with evidence/price; unqualified if missing |
| SaaS | Conditional | FCF | SBC/deferred revenue/capex limitations; `APPROXIMATE`/block as needed |
| Biotech | Unsupported/conditional | FCF/pipeline | Refuse or pipeline method; no plain `QUALIFIED` |
| Utilities | Conditional | FCF/regulatory | Negative FCF/heavy capex; block plain `QUALIFIED`; rate-base alternative |
| Energy | Conditional | FCF | Commodity cycle/maintenance capex; normalized mid-cycle |
| Capital-intensive technology | Conditional | FCF | Heavy capex/SBC; block/approximate |
| Consumer businesses | Supported/conditional | FCF | Standard FCF; price/evidence |
| Industrial businesses | Conditional | FCF | Cycle/capex normalization |

Distinguish:

- **Methodology incompatibility** → `NOT_APPLICABLE` (banks/insurers/REITs,
  biotech where no FCF method applies).
- **Data insufficiency** → `UNQUALIFIED`/`REFUSED` (missing evidence, price,
  history) for an otherwise applicable model.
- **Conditional methodology** → `APPROXIMATE` with explicit limitations
  (utilities/energy/materials/capital-intensive tech/SaaS).

## 9. RC-6 — Test harness contract

### 9.1 Production-order testing

- Mutations that represent raw data changes must occur **before** normalization.
- Mutations that represent model-boundary inputs must be applied to the exact
  fields the model consumes and then pass through the same normalize/validate
  steps the production path uses.
- Mutations after normalization are allowed only for model-API-only tests and must
  be labeled as such; they cannot be counted as production-pipeline findings.

### 9.2 Required harness properties

- Valid baseline for every case; baseline re-run after all cases.
- Expected vs actual `FinalQualification`/gate results.
- Restore state after each mutation; deep copy; fresh model; no shared singleton
  contamination.
- Cross-test contamination detection.
- Reproducibility: frozen snapshot ID, cutoff, seed, source hashes, command.
- Correct field names (`capex`, not `capital_expenditure`; `market.price_timestamp`,
  not `market.as_of`).
- Every test asserts the final status, blocking codes, and per-share eligibility.

### 9.3 Required regression coverage for disproven claims

- **`currency_mismatch`**: mutate market/TTM currencies **before** normalization;
  expect `mixed_currencies=True`, `CURRENCY_MISMATCH`, `APPROXIMATE`/`REFUSED`,
  never `QUALIFIED`/plain `Solved`. A model-API-only case with
  `mixed_currencies=False` must still be caught by the final engine.
- **`heavy_capex`**: mutate `ttm.capex` (not `capital_expenditure`); expect
  `HEAVY_CAPEX_WARNING`/`HEAVY_CAPEX_SEVERE`, `APPROXIMATE`/`REFUSED`, never
  `QUALIFIED`; the stock-level META case remains P0.

## 10. Cross-gate interaction matrix

| Interaction | Scenario | Expected final status / behavior |
|---|---|---|
| Evidence × Price | Evidence qualified, price qualified | Continue; other gates |
| Evidence × Price | Evidence qualified, price unverified | `QUALIFIED_ENTERPRISE_ONLY` only if `target_ev_basis=QUALIFIED_MARKET_EV`; otherwise `UNQUALIFIED` |
| Evidence × Price | Evidence missing, price qualified | `UNQUALIFIED`/`REFUSED`; no `QUALIFIED` |
| Evidence × Price | Both missing | `REFUSED` |
| Price × Shares | Valid quote, market shares zero/negative | `REFUSED`/`BLOCKED`; no per-share |
| Price × Shares | Valid quote, market vs TTM shares > 10% | `UNQUALIFIED` unless reconciled |
| Price × Shares | Stale/future quote, valid shares | `REFUSED`/`BLOCKED` |
| Financial × Solver | Negative FCF structural + converged | `REFUSED`/`UNQUALIFIED` |
| Financial × Solver | Negative FCF temporary + converged | `APPROXIMATE` with normalized FCF; no `QUALIFIED` |
| Financial × Solver | Heavy capex + converged | `APPROXIMATE`/`REFUSED`; no `QUALIFIED` |
| Financial × Solver | Abnormal margin + converged | `REFUSED` |
| Financial × Solver | Projection mismatch >50% + converged | `APPROXIMATE`/`REFUSED`; no `QUALIFIED` |
| Financial × Solver | WACC clamp material + converged | `APPROXIMATE`/`REFUSED`; no `QUALIFIED` |
| Industry × Evidence | Bank/insurer/REIT + evidence | `NOT_APPLICABLE`; route out |
| Industry × Evidence | Payments/SaaS + evidence missing | `UNQUALIFIED`/`REFUSED`; not `NOT_APPLICABLE` |
| Industry × Evidence | Biotech + evidence qualified but no pipeline method | `NOT_APPLICABLE`/`APPROXIMATE`; not `QUALIFIED` |
| WACC clamp × Projection mismatch | Both material | `REFUSED`/`UNQUALIFIED` |
| WACC clamp × Projection mismatch | One material | `APPROXIMATE` or `UNQUALIFIED`; no `QUALIFIED` |
| Warning × Final Solved | Informational warning | `QUALIFIED` with disclosure |
| Warning × Final Solved | Conditional warning | `APPROXIMATE`; no `QUALIFIED` |
| Warning × Final Solved | Unconditional warning | `REFUSED`/`UNQUALIFIED` |
| Warning × Final Solved | Unknown/generic warning | `UNQUALIFIED`/`REFUSED`; fail closed |
| Fallback × Serialization | Synthetic data | `UNQUALIFIED`/`REFUSED`; never `QUALIFIED` |
| Fallback × Serialization | Derived FCF | `APPROXIMATE` with provenance; never `QUALIFIED` unless reported/evidence |
| Fallback × Serialization | ML rule fallback | Routing only; no qualification bypass |
| Fallback × Serialization | Router exception | `REFUSED` |
| Fallback × Serialization | Direct model API without context | `UNQUALIFIED`/`REFUSED`; no `SOLVED` |
| Fallback × Serialization | Normalized growth solve | `APPROXIMATE`; never `QUALIFIED` |
| Evidence × Final | Context missing + solver Solved | `UNQUALIFIED`/`REFUSED` |
| Evidence × Final | Context rejected | `REFUSED` |
| Evidence × Final | Context qualified + all gates | `QUALIFIED` |
| Serialization × All | Any contradiction | FQE rejects/flags; renderer must not display |

Every interaction test must establish a valid baseline, mutate both sides, assert
the final status/codes, and prove no single-gate bypass.

## 11. Regression test matrix

| ID | Case | Stage / mutation | Expected final status / codes |
|---|---|---|---|
| R-01 | DUK | production data | Not `QUALIFIED`; `NEGATIVE_FCF_STRUCTURAL`/`HEAVY_CAPEX_SEVERE`, `WACC_CLAMP_MATERIAL`, `DATA_QUALITY_WARNING_BLOCKING` |
| R-02 | GOOGL | production data | Not `QUALIFIED`; `NEGATIVE_FCF_STRUCTURAL`, `PROJECTION_CALIBER_SEVERE` |
| R-03 | ORCL | production data | Not `QUALIFIED`; `NEGATIVE_FCF_STRUCTURAL`, `PROJECTION_CALIBER_SEVERE` |
| R-04 | META | production data | Not `QUALIFIED`; `HEAVY_CAPEX_WARNING`, `PROJECTION_CALIBER_SEVERE` |
| R-05 | zero_shares | market shares 0 before normalize | `REFUSED`/`BLOCKED`; `SHARES_INVALID`; no per-share |
| R-06 | negative_fcf | TTM FCF negative before normalize | `APPROXIMATE`/`REFUSED`; `NEGATIVE_FCF_*`; no `QUALIFIED` |
| R-07 | abnormal_margin | OI=5× revenue before normalize | `REFUSED`; `ABNORMAL_OPERATING_MARGIN` |
| R-08 | currency_mismatch | market/TTM currencies before normalize | `APPROXIMATE`/`REFUSED`; `MIXED_CURRENCIES`; no `QUALIFIED` |
| R-09 | heavy_capex | `ttm.capex=0.90×OCF` before normalize | `APPROXIMATE`/`REFUSED`; `HEAVY_CAPEX_WARNING`; no `QUALIFIED` |
| R-10 | missing_history | clear annuals before normalize | `REFUSED`/`APPROXIMATE`; `MISSING_HISTORY_*` |
| R-11 | provenance_mutation | mutate source SHA/evidence ID | `UNQUALIFIED`/`REFUSED`; `EVIDENCE_NOT_QUALIFIED` |
| R-12 | missing_market | market=None | `REFUSED`/`INSUFFICIENT_DATA`; no `AttributeError` |
| R-13 | stale/future/hostile price | price timestamp | `BLOCKED`/`REFUSED`; `PRICE_STALE`/`PRICE_FUTURE`/`PRICE_TIMESTAMP_UNTRUSTED` |
| R-14 | invalid cutoff | naive/malformed | `REFUSED`; `CUTOFF_INVALID` |
| R-15 | missing TTM/price/zero revenue/missing OI | input removal | `REFUSED`/`INSUFFICIENT_DATA` |
| R-16 | hostile serialization | hostile isoformat/property | `(None, True)`/fail closed |
| R-17 | no evidence context | production entry point | `UNQUALIFIED`/`REFUSED`; `EVIDENCE_CONTEXT_MISSING`; no `QUALIFIED` |
| R-18 | valid evidence context | qualified snapshot | `QUALIFIED` only if all other gates pass |
| R-19 | no quote timestamp | price basis | `UNQUALIFIED` per-share; `PRICE_TIMESTAMP_MISSING`; enterprise-only only with qualified EV |
| R-20 | valid quote/shares | price basis | `QUALIFIED` only if all other gates pass |
| R-21 | market/TTM share mismatch | share basis | `UNQUALIFIED` unless reconciled |
| R-22 | bank/insurer/REIT | industry | `NOT_APPLICABLE`; no FCF |
| R-23 | payments (V) | industry/evidence/price | `QUALIFIED` only with evidence/price; otherwise `UNQUALIFIED` |
| R-24 | utilities/energy/materials/capital-intensive tech | industry/financial | `APPROXIMATE`/`NOT_APPLICABLE` per methodology; no plain `QUALIFIED` when limitations |
| R-25 | all gates pass | synthetic baseline with qualified context/price | `QUALIFIED`; no contradiction |
| R-26 | one conditional gate | e.g., WACC clamp | `APPROXIMATE`; limitation listed |
| R-27 | one unconditional gate | e.g., abnormal margin | `REFUSED` |
| R-28 | enterprise-only | qualified EV, unverified price | `QUALIFIED_ENTERPRISE_ONLY`; no per-share |
| R-29 | serialization | final status/fields | All fields derive from `FinalQualification`; no `Solved`+unverified |
| R-30 | harness | production order/fields/restore | Baseline/after equal; no contamination; correct P0 count |

## 12. Migration and compatibility risks

| Risk | Impact | Mitigation |
|---|---|---|
| Existing `SolverStatus`/`ValuationResult` consumers treat `SOLVED` as final | False confidence persists | Add `final_status`; deprecate direct `SOLVED` rendering; renderer reads FQE |
| `solved_eligibility` signature `data_quality_blocking: bool` | Callers/tests may break | Keep the bool for compatibility; add `blocking_conditions`/`gate_results`; migrate callers |
| Optional `qualification_context` in `ReverseDCFModel.run` | Direct API may bypass evidence | Make production require context; direct API returns `UNQUALIFIED`/`REFUSED`; no silent default |
| `TickerFacts` schema/golden fingerprints | Golden drift | Additive fields; intentional golden review; preserve existing fields |
| Price-basis `UNVERIFIABLE` non-blocking behavior | Many previously Solved become unqualified | Expected; document; update golden intentionally; no silent suppression |
| `DATA_QUALITY_WARNING` removed from solving verdicts | Previously Solved names become approximate/refused | Expected; false-Solved prevention; regression/golden review |
| Negative FCF/heavy capex/abnormal margin rules | False Rejected risk | Conditional/approximate paths; industry-specific; do not auto-reject |
| Evidence context builder data availability | Production latency/missing evidence | Cache; frozen snapshot; fail closed; explicit unqualified |
| M1–M5 contracts | Semantic drift | Consume, do not rewrite; preserve `QualificationStatus`/`QualifiedSnapshot` |
| Synthetic/derived/ML fallbacks | Qualification bypass | Mark and block for `QUALIFIED`; explicit unqualified/approximate |
| Industry routing | No change expected | Preserve banks/insurers/REITs exclusions; payments supported |
| Serialization/report | Contradictory labels | Single `FinalQualification`; contradiction checks; tests |

## 13. Open questions for independent review / Phase 2

1. Evidence context builder data source and M1–M5 integration; frozen snapshot
   lacks filing evidence.
2. Genuine quote timestamps in live/frozen data; `price_timestamp` vs `as_of`.
3. Negative FCF/heavy capex normalized-FCF methodology and industry-specific
   thresholds.
4. Abnormal margin thresholds and industry exceptions.
5. Projection-caliber mismatch threshold/industry awareness and block-vs-approximate.
6. WACC clamp materiality threshold (bps/pp) and calibration.
7. Final status naming/backward compatibility (`APPROXIMATE` vs
   `QUALIFIED_WITH_LIMITATIONS`; `UNQUALIFIED` vs `REFUSED`).
8. `target_ev_basis` semantics and whether enterprise-level A can remain available
   with an independently qualified EV.
9. Price freshness policy for `QUALIFIED` per-share (1 trading day/3 calendar
   days) and the hard stale window.
10. Share-count reconciliation tolerance and market-vs-TTM basis.
11. Serialization schema and `TickerFacts`/dashboard/Telegram compatibility.
12. Industry alternatives for utilities/energy/materials/capital-intensive
    tech/biotech.
13. Fallback controls: synthetic data, derived FCF, ML fallback, router exception,
    normalized growth solve.
14. Harness corrections and T19 report P0 count/attribution (separate
    documentation task).
15. Cross-model scope: does the final engine apply only to ReverseDCF or all
    models? (This contract focuses on ReverseDCF; the FQE should be model-agnostic
    where possible.)

## 14. Implementation sequence (not implemented)

1. **Phase 2A — Types and FQE skeleton**: `QualificationCode`, `GateResult`,
   `FinalStatus`, `FinalQualification`, `QualificationContext` interfaces; no
   behavior change; unit tests.
2. **Phase 2B — RC-1/RC-4**: composite blocking data-quality/financial gates;
   remove `DATA_QUALITY_WARNING` from solving verdicts; negative FCF/heavy
   capex/abnormal margin/projection/WACC/missing history; regression.
3. **Phase 2C — RC-2**: price-basis enforcement; quote timestamp; currency; share
   binding; per-share eligibility; regression.
4. **Phase 2D — RC-3**: production context builder; M1–M5 integration; public API
   requirements; fallback restrictions; regression.
5. **Phase 2E — RC-5**: FQE gate order/aggregation/status/serialization; collector/
   dashboard/Telegram; contradiction tests.
6. **Phase 2F — RC-6**: production-order harness; correct fields; cross-gate
   matrix; reproducibility; T19 report correction.
7. **Phase 2G — Migration/golden**: intentional golden review; backward
   compatibility; Role B review.

No phase may declare production readiness; each requires separate authorization
and independent review.

## 15. Final verdict

**READY FOR INDEPENDENT ROLE B CONTRACT REVIEW.**

The contract defines RC-1 through RC-6, the final status taxonomy, gate order,
data structures/interfaces, failure semantics, industry compatibility, cross-gate
interactions, regression coverage, migration risks, open questions, and an
implementation sequence. It preserves M1–M5 and does not implement changes.

Role B must independently challenge contract completeness, false-Solved
prevention, false-Rejected risk, M1–M5 compatibility, fallback bypasses, API
consistency, historical cutoff integrity, and cross-gate interactions. This
document does not self-certify acceptance and does not declare production
readiness.
