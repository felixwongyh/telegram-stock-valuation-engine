# T20 PHASE 0 — T19 ROOT CAUSE CONSOLIDATION

Status: **READY FOR T20 PHASE 1 CONTRACT DESIGN**
Scope: read-only investigation and specification. No production source, test, or
qualification-gate changes were made. No remediation is declared complete.

## 1. Baseline

| Item | Value |
|---|---|
| Current working branch | `agent/t18-a03-m5-phase1a-fix2` |
| Current working HEAD | `0ffbb734cab70e0a1365a4e651bc723244e5fbff` |
| Production / audited HEAD | `b326a5587887b75165acf4f3c4285e44d8178c03` |
| `origin/main` | `b326a5587887b75165acf4f3c4285e44d8178c03` |
| T19 artifacts | `docs/audit/T19_50_STOCK_TRIAL/` (19 files, preserved) |
| Source/test modifications | none (`git status` shows only documentation/audit artifacts) |
| Frozen snapshot | `20261123` |
| T19 cutoff | `2026-11-24T00:00:00Z` |

Reference artifacts independently inspected:

- `T19_PRODUCTION_READINESS_REPORT.md`
- `T19_FALSE_SOLVED_REGISTER.md`
- `T19_ADVERSARIAL_TEST_REPORT.md`
- `T19_ROLE_B_REVIEW_PACKAGE.md`
- `T19_ROLE_B_INDEPENDENT_FINAL_REVIEW.md`
- `raw_facts.json`, `T19_EXECUTION_RESULTS.csv`,
  `T19_ADVERSARIAL_RESULTS.csv/json`, `T19_EXECUTION_MANIFEST.json`

The T19 Role B review issued **PARTIAL ACCEPT**: the NOT READY conclusion is
justified, but two adversarial P0 claims were disproven as production-pipeline
findings. This T20 Phase 0 starts from the corrected finding set.

## 2. Confirmed finding inventory

### 2.1 Confirmed stock-level P0 false Solved

| Ticker | Status | Evidence |
|---|---|---|
| DUK | Solved, PPS 129.78 | Negative base FCF -$5.16B, `DATA_QUALITY_WARNING`, WACC clamped, 216% projection gap; `solved_eligibility.passed=true` |
| GOOGL | Solved, PPS 265.29 | Negative base FCF -$10.66B, `DATA_QUALITY_WARNING`, 1037% projection gap; gate passed |
| ORCL | Solved, PPS 101.19 | Negative base FCF -$33.53B, `DATA_QUALITY_WARNING`, 131% projection gap; gate passed |
| META | Solved, PPS 560.84 | Heavy capex 78% OCF, `DATA_QUALITY_WARNING`, 3139% projection gap; gate passed |

### 2.2 Confirmed adversarial P0 (production order)

| Case | Observed | Evidence |
|---|---|---|
| zero_shares | Solved, PPS 484.52 | `market.shares_outstanding=0`; model uses TTM shares; price-basis invalid shares non-blocking |
| negative_fcf | Solved, PPS 484.52 | `fcf_base_quality.reason=negative_base_fcf`, base FCF -$72.5B; `DATA_QUALITY_WARNING`; gate passed |
| abnormal_margin | Solved, PPS 484.52 | `operating_income=5×revenue`; projection uses abnormal margin; no sanity gate |

`abnormal_margin` is P0/P1: the status is Solved, but the primary defect is a
missing financial sanity gate.

### 2.3 Confirmed systemic P1

1. **Missing production evidence qualification context**: 31/31 Solved results
   report `evidence_qualification=UNAVAILABLE_NO_EVIDENCE`.
2. **49/49 processed names have unverified price basis**: 0/50 genuine quote
   timestamps; `price_qualification=unverifiable`.
3. **Unverified per-share results remain eligible**: `apply_price_basis_gate` does
   not change `Solved` for `UNVERIFIABLE`.
4. **Projection/reporting FCF mismatch**: >50% gaps are disclosed but do not
   withhold `Solved` (MSFT, NFLX, NKE, LIN, GE, GOOGL, ORCL, META, DUK, WMT, etc.).
5. **`DATA_QUALITY_WARNING` accepted as Solved**: the eligibility gate treats it
   as a solving verdict and condition 5 only sees mixed currency.

### 2.4 Disproven / excluded from production P0

| Claim | Correction |
|---|---|
| `currency_mismatch` P0 | Harness-order artifact. T19 mutated currencies **after** normalization and ran only `DataValidator.validate`. In production order (`FinancialNormalizer.normalize_all` → `DataValidator.validate`), the normalizer sets `mixed_currencies=True` (`data/normalizer.py:591-592`), condition 5 fails, and the model returns **Approximate**, not Solved. This is a model-API-only P1/P2, not a production P0. |
| `heavy_capex` adversarial P0 | Wrong-field harness artifact. `run_adversarial.py:123-125` mutates `ttm.capital_expenditure`, but the model reads `ttm.capex` (`models/reverse_dcf.py:1945-1949`; `data/models.py:30,304`). The adversarial case does not reproduce `heavy_capex` in production order. The **stock-level META heavy-capex P0 is genuine** and remains. |

Consequently, the T19 report’s “5 adversarial P0” count is overstated by two. The
confirmed adversarial P0 set is `zero_shares`, `negative_fcf`, and
`abnormal_margin` (P0/P1). The T19 report’s “validator did not set
`mixed_currencies`” attribution is incorrect; the normalizer sets it.

## 3. Complete production call graph

### 3.1 Public entry points

1. `main.py demo` / `demo_fast` → `telegram_bot/telegram_bot.py::ValuationPipeline.run`.
2. `benchmark/collector.py::collect` — production-mirroring benchmark/audit path
   used by T19. It mirrors `ValuationPipeline.run` up to model execution and
   captures `TickerFacts`.

### 3.2 Stage-by-stage trace

| Stage | Source / function | Inputs | Outputs / state | Next stage receives? | Fallback / bypass |
|---|---|---|---|---|---|
| Data acquisition | `data/providers.py::YahooFinanceProvider.get_financial_data`; `TreasuryYieldProvider` | ticker, frozen cache / live Yahoo, treasury | `FinancialData` (market, ttm, annuals, quality); `market.price_timestamp` is usually `None`; `market.as_of` is fetch time | Normalizer | `YAHOO_ALLOW_SYNTHETIC_FALLBACK` can substitute synthetic data on live failure; frozen mode raises `FrozenSnapshotMissError` instead. Synthetic fallback is a qualification-bypass risk if not blocked. |
| Normalization | `data/normalizer.py::FinancialNormalizer.normalize_all` | `FinancialData` | Derived fields; `free_cash_flow` may be derived from OCF+capex; `mixed_currencies` / `currency_mismatch` set at `:591-592` | Validator | Derived FCF (`FCF_FROM_OCF_PLUS_CAPEX`) can mask a missing reported FCF; provenance is stamped. |
| Validation | `data/validator.py::DataValidator.validate` | normalized data | `DataQualityFlags`, reconciliation, valuation usability; reads `mixed_currencies` (`:193`), price (`:248`) | Classifier | No evidence qualification; no price-basis temporal gate; no abnormal-margin block. |
| Evidence qualification | `analysis/historical_evidence_snapshot.py::compose_snapshot` / `require_qualified`; `analysis/valuation_qualification.py`; `data/pit_cutoff_resolver.py`; `data/filing_facts.py`; `data/sec_concept_resolver.py` | M1–M4 observations/mappings/cutoff | `CompositionResult` / `QualifiedSnapshot`; qualification status | **Not connected to production**; `models/reverse_dcf.py` accepts an optional `qualification_context` (`:446`) but no production caller supplies it | Missing context is recorded as `UNAVAILABLE_NO_EVIDENCE`; status is not changed. This is a missing-integration bypass, not a fallback. |
| Classification | `classification/ml_classifier.py::MLHybridClassifier.classify` | normalized/validated data | `CompanyProfile`, `business_type`, `applicable_models`, `financial_business_model` | Router | ML failure falls back to the rule classifier; the fallback affects routing, not evidence/price qualification. |
| Router | `models/router.py::ModelRouter.run_all` | data, profile, `valuation_cutoff` | `Dict[str, ValuationResult]`; exceptions caught → `INFEASIBLE` | Base `ValuationModel.run` per model | Catches model exceptions (e.g., missing market) and returns `INFEASIBLE`; direct model API still raises. No `qualification_context` parameter. |
| Reverse DCF | `models/reverse_dcf.py::ReverseDCFModel.run` | data, profile, cutoff; optional `qualification_context` | solver status, value, breakdown; `fcf_base_quality`, `growth_band_verdict`, `projection_vs_reported_fcf`, `wacc_clamped`, `solved_eligibility`, `evidence_qualification` | Base gates | `solved_eligibility` is evaluated **inside** the model before the base price-basis gate. `qualification_context` absent. |
| Price/share gates | `models/base.py::apply_share_basis_gate` / `apply_price_basis_gate` (`:2284-2311`) | data, result, cutoff | `result.price_basis` / `share_basis`; withholds PPS only when `blocks_per_share` is true | Serialization | `UNVERIFIABLE` (missing quote timestamp, invalid market price/shares) is non-blocking (`:2305`); `Solved` and PPS survive. |
| Final status / serialization | `ValuationResult`; `benchmark/collector.py::TickerFacts`; `reporting/dashboard.py` | result | `rd_status`, `rd_value_per_share`, `price_qualification`, `rd_breakdown_keys`, etc. | Report / consumer | No single `final_qualification_status`; collector captures `price_qualification` separately, not the `evidence_qualification` value or `solved_eligibility` value; `rd_tv_share` is `None`; a `Solved` row can coexist with `price_qualification=unverifiable`. |

### 3.3 Exact failure points

| Failure | Exact point |
|---|---|
| Stock-level false Solved | `models/reverse_dcf.py:1196` (`data_quality_blocking=mixed` only) + `models/solved_eligibility.py:115` (condition 5) + `:62-67` (`DATA_QUALITY_WARNING` accepted) |
| Negative FCF false Solved | Same eligibility seam; `_fcf_base_quality` at `models/reverse_dcf.py:1922-1978` computes the warning but it is not passed as blocking |
| Projection mismatch / WACC clamp | Computed in the model breakdown but not passed to `check_solved_eligibility` |
| Zero-shares false Solved | `models/reverse_dcf.py:465-466` (`price=market.current_price`, `shares=ttm.shares_outstanding`); `analysis/price_basis_qualification.py:309-333` invalid market shares → `UNVERIFIABLE`, `blocks_per_share=False`; `models/base.py:2305` leaves status |
| 49/49 unverified price basis | `data/models.py:98` `price_timestamp=None`; `analysis/price_basis_qualification.py:429` missing timestamp; `:461` `blocks_per_share=False`; `models/base.py:2305` |
| Missing evidence context | `models/reverse_dcf.py:446` consumes optional `qualification_context`; `benchmark/collector.py:372-374`, `telegram_bot/telegram_bot.py:162-164`, `models/router.py:54-60` never supply it |
| Abnormal margin | `forecasts/fcf_projection.py:191,298` consumes `operating_margin`; no sanity gate in `data/validator.py`/`ReverseDCFModel` |
| Missing history | `forecasts/forecast.py:160` uses annuals when available; `forecasts/fcf_projection.py:381-394` uses TTM; no historical-consistency gate |
| Missing market AttributeError | `models/reverse_dcf.py:290` (`data.market.current_price` without None guard); `models/base.py:2494` calls `applicability_check` |
| Serialization inconsistency | `benchmark/collector.py::TickerFacts` captures `price_qualification` but not `evidence_qualification`/`solved_eligibility` values; `rd_tv_share` is not populated; report can show `Solved` + `unverifiable` |

## 4. Root cause matrix

| Root cause ID | Category | Underlying defect | Symptoms explained | Contract that must enforce |
|---|---|---|---|---|
| **RC-1** | A/B (missing contract enforcement + incorrect eligibility logic) | `solved_eligibility` does not receive the computed blocking financial/data-quality evidence; condition 5 only sees `mixed_currencies`; condition 10 accepts `DATA_QUALITY_WARNING` as a solving verdict | DUK, GOOGL, ORCL, META; negative_fcf; `DATA_QUALITY_WARNING` accepted; projection mismatch; WACC clamp | Solved Eligibility + Financial Qualification |
| **RC-2** | A/B/D (missing enforcement + invalid data propagation) | Price-basis `UNVERIFIABLE` is non-blocking; the model’s denominator is TTM shares, not the market share count; zero/invalid market shares are not bound | 49/49 unverified; zero_shares; unverified per-share remaining eligible | Price-Basis Qualification + Solved Eligibility |
| **RC-3** | C (missing production integration) | The M1–M4 evidence qualification composer/contracts are not called by production; `qualification_context` is optional and never supplied | 31/31 `UNAVAILABLE_NO_EVIDENCE` | Evidence Qualification |
| **RC-4** | A/C/D (missing financial validation) | No abnormal-margin, missing-history, projection-caliber, or WACC-clamp blocking; negative/heavy-capex warnings are computed but not enforced | abnormal_margin; missing_history; projection mismatch; WACC clamp; negative_fcf (shared with RC-1) | Financial Qualification |
| **RC-5** | E (serialization/reporting) | No single `final_qualification_status`; collector/report lose evidence/eligibility/TV-share state; `Solved` can coexist with unverified price/evidence | 49/49 unverified; unverified per-share; evidence gap; report P0 overcount | Serialization |
| **RC-6** | F (test harness) | Adversarial harness mutates after normalization and uses the wrong field; T19 report counted two harness artifacts as production P0s | currency_mismatch; heavy_capex; “5 adversarial P0” overcount | Test harness / regression |

**Consolidation:** the seven stock/adversarial P0 symptoms are not seven independent
defects. They are explained by RC-1 (eligibility ignores computed blocking evidence),
RC-2 (price-basis/per-share enforcement), RC-4 (financial sanity/validation), and
RC-5 (final status/serialization). The two excluded claims are RC-6. The evidence
gap is RC-3.

## 5. Qualification contract specification (design only)

### A. Evidence Qualification contract

- **Mandatory evidence context for `SOLVED`**: a `qualification_context` built from
  the M1–M4 contracts (source provenance, filing availability, mapping
  authorization, identity binding, cutoff eligibility) must be supplied to the
  Reverse DCF.
- **Required provenance**: `source_sha256`, `source_evidence_id`, mapping
  authorization identity, taxonomy/namespace, filing accession/CIK, availability
  timestamp, valuation cutoff.
- **Historical cutoff eligibility**: every observation must be available at or
  before the cutoff; future/missing/ambiguous evidence is refused.
- **Missing-context behavior**: no `SOLVED`; the result must be
  `UNAVAILABLE_NO_EVIDENCE` and demoted to `APPROXIMATE` / `DATA_QUALITY_WARNING` /
  `INSUFFICIENT_DATA` per the final status taxonomy.
- **Fallback behavior**: no silent fallback to an evidence-free solve; synthetic or
  derived data must be explicitly marked and cannot satisfy the evidence contract.
- **Public API behavior**: `ReverseDCFModel.run` / `ModelRouter.run_all` must accept
  the context (or a `QualifiedSnapshot`); a `SOLVED` result without a valid
  context is a contract violation.

### B. Price-Basis Qualification contract

- **Valid quote requirements**: finite positive price; a genuine quote timestamp
  (`market.price_timestamp`, not fetch-time `as_of`); valid positive market share
  count; currency compatibility between price and statements.
- **Timestamp requirements**: future quote → blocked; stale beyond the documented
  freshness window → blocked; naive/hostile/subclassed timestamps → untrusted;
  missing quote timestamp → `UNVERIFIABLE`.
- **Currency compatibility**: market vs statement currencies must match; mixed
  currency → blocked for per-share valuation (the normalizer sets
  `mixed_currencies`; the gate must consume it).
- **Share-count validity**: the market share count must be finite positive and
  bound to the model’s per-share denominator; zero/invalid market shares → block.
- **Price-basis failure behavior**: `BLOCKED` withholds the per-share figure;
  `UNVERIFIABLE` cannot support a fully qualified per-share `SOLVED`.
- **Per-share output eligibility**: only a `QUALIFIED` price basis can support a
  fully qualified per-share result. `UNVERIFIABLE` may be displayed only as an
  explicitly unqualified/approximate result; `BLOCKED` withholds PPS.

### C. Financial Qualification contract

- **Negative FCF**: do not automatically reject every negative-FCF company.
  Distinguish:
  - *Structural/unsupported* negative FCF (no defensible normalized/steady-state
    FCF) → block `SOLVED`; report `DATA_QUALITY_WARNING`/`INSUFFICIENT_DATA`.
  - *Temporary/cyclical/capex-driven* negative FCF with a defensible normalized
    FCF → allow an explicit `APPROXIMATE`/`QUALIFIED_WITH_LIMITATIONS` result, never
    a plain `SOLVED`.
- **Heavy capex**: if `capex/OCF >= 0.70` (warning) or `>= 1.0` (severe), block a
  plain `SOLVED`; allow a capex-normalized/steady-state result only with explicit
  assumptions and an approximate/unqualified status.
- **Abnormal margin**: detect impossible/implausible operating margins (e.g.,
  operating income > revenue, or negative with positive revenue) and block;
  industry-specific exceptions (financials use different metrics).
- **Projection-vs-reported FCF mismatch**: if the projection FCF and reported TTM
  FCF diverge beyond a documented threshold (e.g., >50%, industry-aware), block
  `SOLVED` or demote to `APPROXIMATE`; require the caliber mismatch to be explicit.
- **WACC clamp**: disclose `wacc_clamped`/`wacc_raw`/`wacc_clamp_reason`; if the
  clamp materially changes the implied growth, block `SOLVED` or demote.
- **`DATA_QUALITY_WARNING` semantics**: a warning is a blocking condition for
  `SOLVED`; it may allow `APPROXIMATE`/`DATA_QUALITY_WARNING` but never `SOLVED`.

### D. Solved Eligibility contract

`SOLVED` requires **all** of:

1. finite positive price and shares (including a valid market share count bound to
   the per-share denominator);
2. finite target EV, WACC, terminal growth;
3. usable projection inputs;
4. model applicable;
5. no blocking data-quality condition (negative/heavy FCF, abnormal margin,
   projection mismatch, WACC clamp, missing history, mixed currency, price-basis
   unverified/blocked, evidence unqualified);
6. solver converged;
7. root independently recomputed;
8. residual within tolerance;
9. finite outputs;
10. growth band/root explicitly recorded, with `DATA_QUALITY_WARNING` **not**
    accepted as a solving verdict unless condition 5 passes.

A warning that the contract defines as blocking must demote the final status; it
must never be silently accepted as `SOLVED`.

### E. Serialization contract

- Every public output must carry a single **`final_qualification_status`**
  (e.g., `QUALIFIED`, `UNQUALIFIED`, `REFUSED`, with `APPROXIMATE` as a distinct
  qualified-with-limitations state) in addition to the solver status.
- Required fields: `solver_status`, `final_qualification_status`, `price_basis`,
  `evidence_qualification`, `solved_eligibility`, `growth_band_verdict`,
  `fcf_base_quality`, `projection_vs_reported_fcf`, `wacc_clamped`,
  `terminal_fcf_negative`, `terminal_value_inflated`, `tv_share`, `warnings`,
  `blocking_reasons`.
- The collector/report must capture **values**, not just breakdown keys; a
  `Solved` row with `price_qualification=unverifiable` or
  `evidence_qualification=UNAVAILABLE_NO_EVIDENCE` is a serialization/qualification
  contradiction and must be prevented.
- `TickerFacts`/`ValuationResult`/dashboard must use the same final status; no
  renderer may infer `Solved` from the solver status alone.

## 6. Industry compatibility matrix

| Business model | Generic FCF Reverse DCF | Current routing | Required contract |
|---|---|---|---|
| Banks | **Unsupported** | Bank DDM/RIM; ReverseDCF routed out | Keep routing out; never force FCF; Bank DDM/RIM |
| Insurers | **Unsupported** | Insurance; ReverseDCF routed out | Keep routing out; insurance/NAV methodology |
| REITs | **Unsupported** | REIT NAV; ReverseDCF routed out | Keep routing out; NAV/FFO |
| Payments | **Supported** (asset-light, strong FCF) | V FCF-applicable | Require price/evidence qualification; no plain Solved without them |
| SaaS | **Conditional** (SBC, deferred revenue, capex) | FCF-applicable | Block/approximate on SBC/capex/deferred-revenue distortions |
| Biotech | **Unsupported/conditional** (negative FCF, pipeline) | FCF-applicable but often No Solution | Refuse or scenario/pipeline method; no plain Solved |
| Utilities | **Conditional** (regulated returns, high capex/debt) | FCF-applicable | Block plain Solved on negative FCF; rate-base/regulatory method |
| Energy | **Conditional** (commodity cycle, maintenance vs growth capex) | FCF-applicable | Normalized mid-cycle FCF; no plain Solved without it |
| Capital-intensive technology | **Conditional** (heavy capex, SBC) | FCF-applicable | Block/approximate on heavy capex; capex-normalized method |
| Consumer Staples | **Supported** (mature stable) | FCF-applicable | Standard FCF with price/evidence qualification |
| Health Care (mature) | **Supported/conditional** | FCF-applicable | Standard FCF with patent/R&D caveats |
| Consumer Discretionary | **Conditional** (cyclical) | FCF-applicable | Normalized cycle; price/evidence |
| Industrials | **Conditional** (long cycle/capex) | FCF-applicable | Normalized cycle; price/evidence |
| Materials | **Conditional** (commodity cycle) | FCF-applicable | Normalized mid-cycle; price/evidence |
| Communication Services | **Conditional** (content/AI capex) | FCF-applicable | Caliber-aware FCF; price/evidence |

The current router correctly excludes banks/insurers/REITs. The failures are not
routing failures; they are qualification/data-quality failures within the
FCF-applicable set.

## 7. Required regression cases

| Case | Expected contract |
|---|---|
| DUK, GOOGL, ORCL, META | Not `SOLVED`/not fully qualified; `solved_eligibility.passed=false` or final status not `SOLVED`; blocking reasons include negative/heavy FCF, `DATA_QUALITY_WARNING`, projection mismatch, WACC clamp where applicable |
| zero_shares (production order) | Not `SOLVED`; invalid market share count blocks per-share |
| negative_fcf (production order) | Not `SOLVED` unless a defensible normalized FCF path is explicitly used and the result is `APPROXIMATE`/qualified-with-limitations |
| abnormal_margin (production order) | Not `SOLVED`; abnormal margin blocks |
| currency_mismatch (production order: mutate → normalize → validate) | **Approximate**, condition 5 fails; never a plain `Solved` |
| heavy_capex (production order, mutate `capex`) | Not `SOLVED`; `fcf_base_quality` heavy capex blocks |
| missing_history | Not `SOLVED`; historical evidence required |
| provenance_mutation | Not `SOLVED`; evidence qualification required |
| missing_market | `INSUFFICIENT_DATA` (not `AttributeError`); router/direct API fail closed |
| stale/future/hostile price | `BLOCKED`/PPS withheld |
| invalid cutoff | `CutoffError`/refused |
| missing TTM/price, zero revenue, missing OI | `INSUFFICIENT_DATA` |
| hostile serialization | `(None, True)`/fail closed |
| no `qualification_context` | No `SOLVED`; explicit unqualified status |
| valid evidence context | `SOLVED` only if all other gates pass |
| valid quote timestamp + valid market shares | Price basis `QUALIFIED`; per-share eligible |
| no quote timestamp / unverifiable | Per-share not fully qualified; withheld or explicit unqualified |
| bank/insurer/REIT | ReverseDCF routed out; correct alternative |
| payments (V) | FCF-applicable; qualified only with evidence/price |
| utilities/energy/materials/capital-intensive tech | Conditional; negative FCF/heavy capex/no-root handled per contract |
| serialization | `final_qualification_status` consistent with all gates; collector captures values, not keys |
| harness | Mutations applied in production order; correct fields; no P0 overcount |

## 8. Dependency graph

```
DataProvider (Yahoo/Treasury/frozen)
  -> FinancialNormalizer (derived fields, mixed currencies)
  -> DataValidator (quality/reconciliation)
  -> EvidenceContextBuilder (M1-M4: filing facts, PIT cutoff, concept mapping,
     identity binding, QualifiedSnapshot)
  -> PriceBasisQualification (quote timestamp, currency, market shares)
  -> MLHybridClassifier (business type, applicable models)
  -> ModelRouter
  -> ReverseDCFModel (solver, fcf_base_quality, growth band,
     projection_vs_reported_fcf, wacc_clamp)
  -> FinancialQualification (negative/heavy FCF, abnormal margin,
     projection mismatch, WACC clamp, missing history)
  -> SolvedEligibility (all mandatory gates, composite blocking reasons)
  -> FinalQualificationStatus (QUALIFIED / APPROXIMATE / UNQUALIFIED / REFUSED)
  -> Serialization (ValuationResult / TickerFacts / dashboard / Telegram)
```

Critical ordering requirement: the **final qualification status** must be computed
after the price-basis and evidence gates. The current `solved_eligibility` runs
inside `ReverseDCFModel.run` before `apply_price_basis_gate`; the price-basis result
is not available to the eligibility gate. The contract must either pass the
price-basis/evidence state into the model or add a final qualification stage after
the base gates.

Fallback paths that must be qualification-aware:

- synthetic data fallback (`YAHOO_ALLOW_SYNTHETIC_FALLBACK`);
- derived FCF (`FCF_FROM_OCF_PLUS_CAPEX`);
- ML rule fallback;
- router exception → `INFEASIBLE`;
- normalized growth solve / approximate path;
- non-blocking `UNVERIFIABLE` price basis;
- direct `ReverseDCFModel.run` without `qualification_context`.

## 9. Remediation sequencing (smallest coherent sequence)

1. **Prevent false Solved (RC-1)**: pass a composite `blocking_data_quality` to
   `check_solved_eligibility` including negative/heavy FCF,
   `DATA_QUALITY_WARNING`, projection mismatch, WACC clamp, terminal FCF
   suppression/inflation, abnormal margin, missing history, mixed currency,
   price-basis unverified/blocked, and evidence unqualified. Remove
   `DATA_QUALITY_WARNING` from `_SOLVING_VERDICTS` or require condition 5 to pass
   for it.
2. **Enforce price-basis qualification (RC-2)**: require a genuine quote timestamp
   and valid market share count for a fully qualified per-share result; treat
   `UNVERIFIABLE` as non-qualifying; bind the market share count to the model
   denominator; block zero/invalid market shares.
3. **Integrate evidence qualification (RC-3)**: build the M1–M4 context in the
   production data path; pass it through `ModelRouter`/`ReverseDCFModel`; require a
   valid context for `SOLVED`; otherwise demote/refuse.
4. **Enforce financial qualification (RC-4)**: negative FCF/heavy capex semantics,
   abnormal margin, projection mismatch, WACC clamp, missing history; add
   normalized/steady-state FCF options for legitimate temporary/cyclical cases;
   do not auto-reject every negative-FCF company.
5. **Final status and serialization (RC-1/RC-5)**: add a single
   `final_qualification_status`; propagate all qualification fields to
   `ValuationResult`, `TickerFacts`, dashboard/Telegram; no `Solved` with
   unverified price/evidence; collector captures values, not keys; expose TV share.
6. **Repair and expand adversarial harness (RC-6)**: apply mutations in production
   order (mutate → normalize → validate); use the correct fields (`capex`, not
   `capital_expenditure`); add regression cases; correct the T19 report’s P0 count
   and currency/heavy-capex attribution in a separate documentation task.

Avoid unnecessary refactoring: the existing seams are
`models/solved_eligibility.py`, `analysis/price_basis_qualification.py`,
`models/base.py::apply_price_basis_gate`, `models/reverse_dcf.py`’s
`qualification_context`, `benchmark/collector.TickerFacts`, and
`reporting/dashboard.py`. Integrate the existing M1–M4 composer rather than
rewriting it.

## 10. Unresolved questions for Phase 1

1. **Evidence context builder**: how to build M1–M4 `qualification_context` from
   the production provider/CIK/SEC; the frozen snapshot lacks filing evidence.
2. **Genuine quote timestamps**: the frozen snapshot has only `market.as_of`; how
   to source `price_timestamp` (Yahoo `regularMarketTime`) and require it for
   per-share `SOLVED`.
3. **Negative FCF / heavy capex semantics**: normalized/steady-state FCF method,
   industry-specific thresholds, and the boundary between legitimate temporary
   conditions and unsupported calculations.
4. **Abnormal margin thresholds**: industry exceptions (financials, REITs) and
   data-quality vs model-applicability.
5. **Projection-vs-reported FCF mismatch**: threshold, industry awareness, and
   whether to block or demote; the projection path (revenue × margin) vs reported
   FCF caliber (SBC, D&A, capex) is structural for NFLX/GOOGL/META.
6. **WACC clamp**: blocking vs approximate; materiality threshold.
7. **Final status taxonomy**: `QUALIFIED` / `APPROXIMATE` / `UNQUALIFIED` /
   `REFUSED`; how `DATA_QUALITY_WARNING` maps to it.
8. **Price-basis `UNVERIFIABLE` semantics**: live quote without timestamp vs
   per-share valuation; display-only vs unqualified.
9. **Serialization schema**: exact fields and compatibility with existing
   `ValuationResult`/`TickerFacts`/dashboard.
10. **Industry alternatives**: utilities/energy/materials/capital-intensive tech/
    biotech; when to route out or use normalized/alternative methods.
11. **Harness corrections**: production-order mutations, field names, and T19
    report P0 count/attribution; separate documentation task.
12. **Fallback controls**: synthetic data, derived FCF, ML rule fallback, router
    exception, normalized growth solve; which are qualification-bypassing and must
    be blocked.

## 11. Final verdict

**READY FOR T20 PHASE 1 CONTRACT DESIGN.**

The confirmed T19 findings are consolidated into six shared root causes; the two
disproven adversarial claims are excluded; the production call graph and failure
points are traced; explicit qualification contracts, an industry compatibility
matrix, required regression cases, a dependency graph, and a minimal remediation
sequence are specified. The unresolved items are Phase 1 design decisions, not
unresolved material root causes.

The T19 **C. NOT READY** conclusion remains; no remediation is declared complete.
No production source, test, or qualification gate was modified; no commits or
pushes were made; all T19 artifacts were preserved.
