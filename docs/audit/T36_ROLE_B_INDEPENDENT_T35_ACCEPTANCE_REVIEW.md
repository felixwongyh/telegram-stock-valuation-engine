# T36 — Role B Independent T35 Acceptance Review

**Reviewer role:** Role B (independent financial-data auditor, Reverse DCF reviewer,
adversarial Python reviewer). Not the implementation agent.

**Governing principle:** 宁可少一只 SOLVED，也不能多一只错误的 SOLVED。

**Verdict (summary): ACCEPT WITH REQUIRED AMENDMENTS.**
No reproducible false-SOLVED path was found, so this is not a REJECT. However,
**Production Readiness remains BLOCKED** (no M1–M4 evidence ingestion), and the
financial-data dimension has material SEC divergences that must be remediated
before M5. No production source code was modified. No commit / push / merge / PR
/ deploy / M5 was performed.

---

## 1. Repository baseline and commit

| Item | Value |
|---|---|
| Branch | `agent/t18-a03-m5-phase1a-fix2` |
| HEAD | `7ca4ef4` — merge of `origin/main` into the T35 branch |
| T35 commit | `6b96b75` — "fix(t35): bind reverse DCF valuation to complete evidence snapshot" |
| origin/main | `b326a55` |
| Shallow clone | yes |
| Working tree at review start | 3 uncommitted files: `CHANGELOG.md`, `docs/audit/T35_VALUATION_QUALITY_REMEDIATION.md`, `tests/audit/test_t35_valuation_quality_remediation.py` (test/doc only; **no production source**) |
| Python / pytest | 3.13.15 / 9.2.0 (`.venv`) |

Production files changed by `6b96b75` (verified via `git show --stat`):
`analysis/evidence_context_builder.py`, `analysis/final_qualification.py`,
`analysis/valuation_input_identity.py`, `analysis/valuation_qualification.py`,
`analysis/expectation.py`, `models/base.py`, `models/reverse_dcf.py`,
`models/router.py`, `benchmark/collector.py`, `benchmark/report.py`,
`reporting/dashboard.py`, `telegram_bot/telegram_bot.py`, `data/providers.py`,
`config.py`.

**Verification method:** every T34 finding was re-reproduced with an independent
probe (`/tmp/t36_probe.py`), not by re-running the committed T35 tests. Live SEC
`companyfacts`/`companyconcept` were fetched from `data.sec.gov` (HTTP 200) for an
independent financial-data audit.

---

## 2. T34 reproduction results (independent)

Probe used `ReverseDCFModel().run(...)` and the real `final_qualification`
pipeline. Test-signed evidence was used **only** to exercise the production
validation path (production itself has no signer; see §8).

| Attack | Result |
|---|---|
| Production path, no evidence context | final `UNQUALIFIED` (solver `Solved`) — fail-closed |
| Positive control (test-signed context) | final `SOLVED`, `is_formal_evidence() == True` |
| Annual fields ×1.5 (revenue, gross_profit, operating_income, net_income, OCF, capex, FCF, D&A, ΔNWC, income_tax, interest_expense, shares, eps, ebit, ebitda, SBC) | 16/16 → `DATA_ERROR` |
| Annual `period_end` / `currency` mutation | `DATA_ERROR` |
| Market `current_price`/`beta`/`risk_free_rate`/`total_debt`/`net_debt`/`market_cap`/`shares` ×1.1 | 7/7 → `DATA_ERROR` |
| Market `currency` / stale `price_timestamp` / `exchange` / `security_identifier` | `DATA_ERROR` |
| Deep copy → `_begin_result_execution` / `_new_execution_record` | `PermissionError` |
| Shallow copy → `_begin_result_execution` | `PermissionError` |
| Fabricated `999999` result → `_finalize_result` | `PermissionError` |
| Fabricated result → public `_attach_result_final_qualification` | `DATA_ERROR`, authority `None` |
| `pickle` round-trip of a live SOLVED | `UNQUALIFIED`, authority `None`; revalidation `UNQUALIFIED` |
| Fresh valid result revalidation | `SOLVED` (positive control) |
| Changed price revalidation | `UNQUALIFIED` |
| Forced `value_per_share` payload mutation | `UNQUALIFIED` |
| Forged `QualifiedSnapshot` | controlled `DATA_ERROR`, **no exception** |

**Conclusion:** all five T34 findings are genuinely closed in the merged code.
No false-SOLVED reproducer was found through the supported production pipeline.

---

## 3. Annual financial audit (independent, live SEC)

I fetched official `data.sec.gov` `companyfacts` and compared the **annual
values the engine actually consumes** (`.cache/yahoo_finance/{TICKER}_20261212.json`
`annual_income[0]`) against the matching 10-K/FY fact, taking the **latest filed**
fact for the period (restatement-aware). Periods matched within ±20 days.

**Matches (rel ≈ 0):** AAPL revenue/OI/NI/OCF/D&A/tax; MSFT revenue/NI/OCF/tax;
NVDA revenue/NI/OCF/D&A/tax; XOM NI/OCF/tax; KO revenue/NI/OCF/D&A/tax; CAT
revenue/OCF/D&A/tax; NFLX revenue/NI/OCF/tax; JPM revenue/NI/OCF/D&A/tax; PLD
NI/OCF/D&A/tax.

**Material divergences (reproduced):**

| Ticker | Field | Provider | SEC concept | SEC value | Δ |
|---|---|---|---|---|---|
| MSFT | operating_income | 168.985B | `OperatingIncomeLoss` | 155.237B | **+8.86%** |
| NVDA | operating_income | 141.709B | `OperatingIncomeLoss` | 130.387B | **+8.68%** |
| CAT | operating_income | 12.043B | `OperatingIncomeLoss` | 11.151B | **+8.00%** |
| KO | operating_income | 17.652B | `OperatingIncomeLoss` | 13.762B | **+28.27%** |
| XOM | depreciation_amortization | **None** | `DepreciationDepletionAndAmortization` | 25.993B | missing |
| XOM | revenue | 323.905B | `Revenues` | 332.238B | −2.51% |
| CAT | capex (magnitude) | 4.286B | `PaymentsToAcquirePropertyPlantAndEquipment` | 2.821B | concept/definition |
| NFLX | depreciation_amortization | 16.756B | `DepreciationDepletionAndAmortization` | 0.333B | content-amortization concept split |
| PLD | revenue | 8.790B | `Revenues` | 2.251B | REIT revenue concept (routed out) |

Notes:
- Provider `capex` is stored as a **negative** cash outflow; SEC `PaymentsToAcquire…`
  is a positive magnitude. The −2.0 relative for capex is the **sign convention**,
  not an error, for AAPL/MSFT/NVDA/XOM/KO/NFLX. CAT is the exception: the
  magnitudes differ (4.286B vs 2.821B), i.e. a genuine definition difference.
- **NVDA operating_income (141.709B) is closer to SEC pre-tax income**
  (`IncomeLossFromContinuingOperationsBeforeIncomeTaxes…` = 141.450B) than to
  `OperatingIncomeLoss` (130.387B). The provider's "operating income" appears to
  include non-operating/pre-tax items for some issuers.
- The qualification evidence binds only `revenue`, `shares_outstanding`,
  `free_cash_flow` (§8). `operating_income`, `depreciation_amortization`,
  `income_tax`, `capex`, `change_in_nwc` are **not** individually SEC-qualified.
  The T35 digest prevents post-hoc mutation of these fields but cannot detect a
  consistently-wrong provider value.

**Materiality (measured):** rescaling NVDA annual `operating_income` from the
provider value to the SEC `OperatingIncomeLoss` (×0.9201) moves the implied
revenue CAGR from **30.07% → 33.10% (+3.03 pp)**. This is a first-order effect on
the headline Reverse DCF output.

---

## 4. SEC EDGAR / EdgarTools findings

- Official SEC retrieval **exists** and works: `data/sec_edgar_client.py`
  (`submissions`/`companyfacts`/`companyconcept`, SHA-256 raw-evidence store),
  `data/filing_facts.py` (`SecProvenance`: cik, accession, form, filed,
  period_end, concept, unit, sha256, taxonomy), `data/sec_concept_resolver.py`
  (fail-closed EXACT/ACCEPTED mapping), `data/filing_evidence.py` (10-K/20-F
  instance XBRL segments). Live `companyfacts` fetch returned HTTP 200.
- **Production does NOT reconcile valuation observations against SEC.**
  `analysis/evidence_context_builder.py` returns `UNAVAILABLE_NO_EVIDENCE`
  (`PRODUCTION_EVIDENCE_INGESTION_NOT_IMPLEMENTED`). Both production callers —
  `telegram_bot/telegram_bot.py:166` and `benchmark/collector.py:342` — call
  `build_qualification_context(...)` with **no `observations=`/`mappings=`**.
  Verified by grep: no production caller supplies observations.
- **EdgarTools is not installed and not connected.** I did not add it; the
  existing official-SEC client already retrieves equivalent data. Adding it would
  be a redundant dependency without changing the (missing) ingestion wiring.
- **I do not claim SEC verification of production.** The comparisons in §3 are my
  own independent spot-check against live SEC; they demonstrate that production
  data *can* diverge materially from SEC, not that production reconciles to it.

---

## 5. FCF-caliber and CapEx-surge findings

For each DATA_ERROR name I separated the cause. `reported_ttm` in the engine's
`projection_vs_reported_fcf` is the **SBC-adjusted** FCF, not `OCF − capex`.

| Ticker | TTM capex/rev (vs FY history) | Reported TTM FCF (raw / engine) | Cause |
|---|---|---|---|
| META | 43.9% (35.1%, 22.9%, 20.2%) | 28.65B / 1.71B | **legitimate AI capex surge** + SBC caliber |
| MSFT | 39.2% (34.9%, 22.9%, 18.1%) | 59.96B / 47.40B | legitimate capex surge; projection uses lower historical capex ratio |
| GOOGL | 33.9% (22.7%, 15.0%, 10.5%) | 19.75B / −10.66B | capex surge + SBC ⇒ negative SBC-adjusted FCF |
| DUK | 49.4% (43.5%, 40.5%) | −5.16B / −5.16B | utility build-out ⇒ negative FCF |
| NFLX | 1.9% | 11.38B / 10.83B | content-amortization D&A caliber (projection adds back content amortization) |
| XOM | 7.1% | 42.96B / 42.96B | within tolerance (6% gap) |
| CAT | 5.9% | 9.62B / 9.62B | within tolerance (7% gap) |

**Determination (Part 4 categories):**
- The DATA_ERROR refusals are **conservative and correct** (no SOLVED is produced).
- The dominant cause is **C (reported-vs-reconstructed FCF mismatch)**, driven by
  **B (legitimate change in investment intensity / AI capex surge)** and by the
  **SBC normalization** (projection expenses SBC in NOPAT; reported FCF adds it
  back). There is **no evidence of A (invalid data) or D (missing/mismapped
  component)** for these names.
- **Finding:** the status text `Data Inconsistent (FCF Caliber)` and
  `Data Quality Error (Non-Finite Projection)` **conflate** a legitimate capex
  cycle and an SBC caliber difference with "corrupted/inconsistent data". The
  refusal is right; the **label is misleading**. This must be reclassified into
  distinct causes (financial-data invalidity vs FCF-reconciliation uncertainty vs
  legitimate capex volatility vs structurally unsuitable FCF valuation) **without
  weakening the SOLVED gate**.

---

## 6. Market-input audit

`_market_input_issues` (run in `_validate_context`, also invoked directly by
`_qualification_gate`) blocks on: non-finite/non-positive price; non-finite
beta/Rf/debt/cash/net_debt/market_cap; `net_debt ≠ debt−cash`; `market_cap ≠
price×TTM shares` (±10%); future/stale timestamps. Independent probe confirmed
7/7 numeric mutations, currency, stale timestamp, exchange and security-identifier
mutations all yield `DATA_ERROR`. Market fields are also inside the valuation-data
digest. No bypass found.

---

## 7. Reverse DCF model review

- **Solver accuracy:** relative residual on all 20 solver-Solved names is
  1e-11–1e-16 (NVDA 1.9e-15, AVGO 1.6e-16). The solver genuinely inverts its
  projection; no fabricated root.
- **EV→equity bridge:** independent round-trip `EV 100 → Equity 90 → EV 100`
  exact; minority/preferred/non-operating handled; `enterprise_to_equity` returns
  an `EquityBridge` with `status`/`net_debt_verified`.
- **Terminal value:** `gordon_terminal_value` suppresses negative terminal FCF
  (no sign flip); `tests/test_terminal_growth.py`/`test_sbc.py`/`test_equity_bridge.py`
  → **49 passed**.
- **Sector applicability:** banks/insurers/REITs → `MODEL_NOT_APPLICABLE`
  (JPM, BAC, GS, CB, BRK-B, PLD, O, AMT, VICI). No generic FCF reverse DCF forced.
- **Implied CAGR interpretation:** out-of-band growth → `SOLVED_OUTSIDE_ECONOMIC_BAND`
  (CAT 31.1%, ISRG 38.8%, NUE 32.0%, PG 17.6%, KO 15.7%), not SOLVED.
- **Model-quality defect (silent fallback):** when annual
  `depreciation_amortization` is missing (XOM: None for all years, and also None
  in `annual_cashflow`), `ForecastEngine._extract_history` silently substitutes
  `DEFAULT_FORECAST_HISTORY.da_to_revenue = 0.05`. XOM's actual D&A/revenue is
  **7.82%** (25.993B/332.238B), so the projection uses **5.0%** — a ~36% relative
  understatement of the D&A add-back. The fallback is **not recorded** in the
  solver provenance. It is currently guarded on the qualified path:
  `_historical_quality_issues` flags `ANNUAL_FIELD_MISSING:depreciation_amortization`
  for XOM (verified), so a supplied evidence context would refuse it; in the
  no-evidence production path the solver runs on the default but the final status
  is `UNQUALIFIED`. **Finding:** the silent interpolation violates the "do not
  silently interpolate missing financial statements" rule and biases diagnostic
  implied CAGR.

---

## 8. Qualification and production evidence review

**Trace:** source → ingestion → normalization → validation → evidence context →
model → final qualification → report.

- **Available in production:** provider statements (Yahoo/cache), market snapshot,
  normalization, validation, price-basis gate, final qualification engine.
- **Missing in production:** M1–M4 SEC evidence ingestion and attestation. The
  builder returns `UNAVAILABLE_NO_EVIDENCE`; `context` and `snapshot` are `None`.
  Therefore every production valuation is `UNQUALIFIED` at the evidence gate.
- **Evidence categories actually qualified:** only `revenue`,
  `shares_outstanding`, `free_cash_flow` (derived). Operating income, D&A, tax,
  capex, ΔNWC are **not** evidence-qualified.
- **Test signer:** `tests/support/t33_provenance.py` holds the private exponent
  and is **outside the production import graph** (verified: no production module
  imports `tests.support`). Production has only the public verification key. The
  signer must not be confused with production provenance.
- **Positive controls (2):** (1) `test_positive_control_still_solves` creates a
  SOLVED via a test-signed context; (2) a fresh result revalidates to SOLVED via
  `validate_current_result_qualification`. **Both use test-signed evidence.** They
  prove the qualification logic is not vacuously refusing everything; they do
  **not** prove production can mint evidence or reach SOLVED.
- **Residual risk (non-blocking for personal use):** the private exponent `_D` is
  committed in the repo, so anyone with repo access could mint an attestation.
  This is outside the supported production path and outside the task's threat
  model, but should be acknowledged.

---

## 9. 50-stock trial assessment (independent re-run)

Universe: `benchmark/registry.py` 50 tickers (unchanged). Data: frozen snapshot
`UVE_SNAPSHOT_ID=20261212`, `UVE_FREEZE_CACHE=1`. Cutoff `2026-12-13T09:00:00Z`.
All 50 fetched offline from cache. Re-run reproduced the exact distribution:

| Final status | Count |
|---|---|
| DATA_ERROR | 12 |
| MODEL_NOT_APPLICABLE | 9 |
| NO_SOLUTION_MATHEMATICAL | 9 |
| UNQUALIFIED | 15 |
| SOLVED_OUTSIDE_ECONOMIC_BAND | 5 |
| **SOLVED** | **0** |

Solver status: Solved 20 · Data Inconsistent (FCF Caliber) 12 · No Solution 9 ·
routed-out 9.

**Per-classification justification:**
- **9 MODEL_NOT_APPLICABLE** — JPM, BAC, GS, CB, BRK-B (financials/insurance),
  PLD, O, AMT, VICI (REITs). Correct.
- **12 DATA_ERROR** — AMD, COST, DUK, GE, GOOGL, LIN, META, MSFT, NFLX, NKE, ORCL,
  WMT. Conservative refusals; causes are legitimate capex surges / SBC-caliber /
  negative base FCF (§5), **not** proven data invalidity. The refusal is correct;
  the label overstates "corruption".
- **9 NO_SOLUTION_MATHEMATICAL** — AMZN, BA, CEG, FCX, LLY, MRNA, NEE, SO, TSLA.
  No root in the expanded range; plausible (non-monotone EV / growth above range).
- **15 UNQUALIFIED** — solver-Solved but no production evidence (NVDA, AVGO, CRM,
  VZ, MCD, BKNG, XOM, CVX, SLB, COP, UPS, UNP, JNJ, PFE, V). Correct fail-closed.
- **5 SOLVED_OUTSIDE_ECONOMIC_BAND** — CAT, ISRG, KO, NUE, PG. Implied growth
  outside the business band. Correct.

**Assessment:** zero final SOLVED is acceptable given missing evidence, and it is
reproducible. It is **not** evidence of correctness; the positive controls are
test-signed only. Every solver-Solved name was inspected; none retained SOLVED.

---

## 10. Test results (independent run)

| Suite | Result |
|---|---|
| qualification/authority stack (T23/T25/T27/T29/T31/T33 + T35 file) | **193 passed** |
| reverse DCF + report + adversarial (T16/T17, economic gate) | **201 passed** |
| equity bridge / SBC / terminal growth | **49 passed** |
| T35 file alone | 38 passed (subset of the 193) |

No failures. (Full-suite execution was not completed because several tests spawn
nested pytest subprocesses and the run is very slow; the targeted suites above
cover every changed subsystem.)

---

## 11. Reproduced defects with exact evidence

**R-1 (financial data, high impact): provider `operating_income` diverges from
SEC `OperatingIncomeLoss` and is not evidence-qualified.**
- MSFT 168.985B vs 155.237B (+8.86%, accession `0001193125-26-323660`);
  NVDA 141.709B vs 130.387B (+8.68%, `0001045810-26-000021`);
  CAT 12.043B vs 11.151B (+8.00%, `0000018230-26-000008`);
  KO 17.652B vs 13.762B (+28.27%, `0001628280-26-010047`).
- NVDA provider OI ≈ SEC pre-tax income (141.450B), i.e. it includes non-operating
  items.
- Impact: NVDA implied revenue CAGR **30.07% → 33.10% (+3.03 pp)** when SEC OI is
  used. Not caught by any gate (OI is not a qualified fact; NVDA FCF gap 34% <
  50% tolerance).

**R-2 (model quality, medium): silent D&A default.**
- XOM annual `depreciation_amortization` = None (income and cashflow); actual
  SEC D&A 25.993B = 7.82% of revenue; `_extract_history` substitutes
  `da_to_revenue = 0.05` silently. Guarded by
  `ANNUAL_FIELD_MISSING:depreciation_amortization` only when a context is
  supplied; production (no context) runs the solver on 5.0%.

**R-3 (semantics, low but misleading): status labels conflate causes.**
- `DATA_QUALITY_ERROR = "Data Quality Error (Non-Finite Projection)"` is applied
  to annual/market mutations, snapshot forgery and evidence mismatch — none of
  which are "non-finite projections".
- `DATA_INCONSISTENT = "Data Inconsistent (FCF Caliber)"` is applied to
  legitimate AI-capex surges (META/MSFT/GOOGL/DUK) and content-amortization
  (NFLX). Refusal is correct; the wording implies data corruption.

**R-4 (caliber disclosure, low): SBC-adjusted "reported_ttm" is not disclosed.**
- META engine `reported_ttm` 1.71B vs raw TTM FCF 28.65B; GOOGL −10.66B vs 19.75B.
  The gap is SBC normalization; the report should label it.

No false-SOLVED defect was reproduced.

---

## 12. Required remediation (before M5 / before any Production-Ready claim)

1. **Qualify or reconcile `operating_income` (and D&A, income_tax, capex,
   change_in_nwc) against SEC**, or explicitly document the provider-vs-SEC
   concept mapping and its bias. R-1 shows a first-order (+3.03 pp) effect.
2. **Split the status taxonomy** so legitimate capex surges and SBC-caliber
   differences are not reported as "data corruption" — e.g. distinct codes for
   `FCF_RECONCILIATION_UNCERTAINTY`, `NEGATIVE_FCF_CAPEX_CYCLE`,
   `EVIDENCE_MISMATCH`, `NON_FINITE_PROJECTION`. **Do not weaken the SOLVED
   gate**; only correct the label/classification.
3. **Record the D&A default fallback** in solver provenance and qualification
   (origin, default value, actual-vs-default), instead of silently substituting
   5%.
4. **Disclose the SBC normalization** effect on reported-vs-projected FCF in the
   Reverse DCF output.
5. **Wire production M1–M4 evidence ingestion (M5)** before any production SOLVED
   claim; until then production final status is correctly `UNQUALIFIED`.
6. **Acknowledge the committed test signing key** (`tests/support/t33_provenance.py`)
   as a personal-use residual risk; it is outside the production import graph.

None of the above requires relaxing an economic threshold.

---

## 13. Final verdict

**ACCEPT WITH REQUIRED AMENDMENTS.**

| Dimension | Verdict |
|---|---|
| 1. Code correctness (false-SOLVED authority / data binding) | **ACCEPT** — all T34 findings closed, independently reproduced; no false-SOLVED path found |
| 2. Financial data correctness | **ACCEPT WITH REQUIRED AMENDMENTS** — production does not reconcile to SEC; material `operating_income` divergence (R-1) |
| 3. Model correctness | **ACCEPT WITH AMENDMENTS** — solver/bridge/TV sound; silent D&A fallback (R-2) and SBC-caliber disclosure (R-4) |
| 4. Qualification correctness | **ACCEPT** — fail-closed; 0 false SOLVED; positive controls non-vacuous (test-signed) |
| 5. Production readiness | **BLOCKED** — M1–M4 evidence ingestion absent; production SOLVED = 0 |

A reproducible false-SOLVED path would have forced REJECT; none was found. The
blockers are data-reconciliation and ingestion, not qualification logic. Role A's
claim that all T34 findings are closed is **confirmed**; Role A's earlier
"SOLVED remains 20" was correctly re-labelled as solver status (final SOLVED = 0).
Production must remain **BLOCKED** until R-1 through R-5 are addressed and a
follow-up independent review reproduces them.
