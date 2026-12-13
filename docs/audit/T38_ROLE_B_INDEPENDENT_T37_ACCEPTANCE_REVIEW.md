# T38 — Role B Independent T37 Acceptance Review

**Reviewer:** Role B (independent financial-data / Reverse DCF / adversarial
reviewer). Not the implementation agent.

**Governing principle:** 宁可少一只 SOLVED，也不能多一只错误的 SOLVED。

**Formal verdict: ACCEPT WITH REQUIRED AMENDMENTS.**
No *production* false-SOLVED path was found (production fails closed; it has no
evidence signer or SEC ingestion). However, there are identifiable coverage and
taxonomy gaps that must be fixed before M5. **Production Readiness remains
BLOCKED.** No production source was modified; no commit/push/PR/merge/deploy/M5
was performed by this review.

---

## 1. Repository integrity

| Item | Value |
|---|---|
| Repo | `telegram-stock-valuation-engine` |
| Branch | `agent/t18-a03-m5-phase1a-fix2` |
| HEAD | `3d34e01` — "test(fixtures): align frozen snapshot cache schema with provider v6" |
| origin/main | `b326a55` |
| Local-only commits | `3d34e01` (also on branch `fix/fixture-schema-v6`); **not pushed** |
| Shallow clone | yes |
| Interpreter | Python 3.13.15, pytest 9.2.0 (`.venv`) |

**Working tree (T37 production work is uncommitted):**

- Modified (production): `analysis/evidence_context_builder.py`,
  `analysis/final_qualification.py`, `benchmark/report.py`, `config.py`,
  `forecasts/fcf_projection.py`, `forecasts/forecast.py`,
  `models/reverse_dcf.py`, `reporting/dashboard.py`.
- New (production): `analysis/metric_reconciliation.py`.
- Modified (tests/docs, from T35/T37): `tests/audit/test_t18_a04_valuation_qualification.py`,
  `tests/audit/test_t35_valuation_quality_remediation.py`, `CHANGELOG.md`,
  `docs/audit/T35_*.md`.
- New (tests/docs): `tests/test_t37_*.py` (5 files), `docs/audit/T36_*.md`,
  `docs/audit/T37_*.md`.

**Integrity findings:**

1. **A commit exists** (`3d34e01`) that the T37 report did not list (it claimed
   HEAD `7ca4ef4`). It is **tests-only** (50 fixture JSON files + MANIFEST;
   no production source) and is **not pushed**. Not a production change, but the
   T37 baseline table is inaccurate.
2. The T37 production code is **uncommitted** in the working tree (consistent
   with "no production commit").
3. No push / PR / merge / deployment was performed.

---

## 2. Formal verdict and dimension matrix

| Dimension | Verdict |
|---|---|
| 1. Code correctness (T33/T35 authority, serialization, copy) | **ACCEPT** — intact, independently re-run |
| 2. R-1 operating-income reconciliation (TTM) | **ACCEPT** — catches all four T36 cases; pretax substitution refused |
| 3. R-1 annual-history coverage | **ACCEPT WITH REQUIRED AMENDMENTS** — annual drivers are not SEC-reconciled (F-1) |
| 4. R-2 D&A provenance | **ACCEPT** — XOM demoted; provenance recorded; gate effective |
| 5. R-3 refusal taxonomy | **ACCEPT WITH REQUIRED AMENDMENTS** — economic causes split; data-integrity label still conflated (F-2) |
| 6. R-4 SBC/FCF disclosure | **ACCEPT** — raw vs adjusted disclosed; basis named |
| 7. Provenance independence | **ACCEPT WITH AMENDMENTS** — validator is structural, not independent; test signer can forge (F-3, residual) |
| 8. Production ingestion | **BLOCKED** — no M1–M4 fetch orchestration; no production signer |

---

## 3. R-1 — operating-income reconciliation (independent)

### 3.1 Pure validator (T36 numbers)

| Case | Provider OI | SEC `OperatingIncomeLoss` | Result |
|---|---|---|---|
| MSFT | 168.985B | 155.237B | `MATERIAL_DIVERGENCE` (8.14%) |
| NVDA | 141.709B | 130.387B | `MATERIAL_DIVERGENCE` (7.99%) |
| CAT | 12.043B | 11.151B | `MATERIAL_DIVERGENCE` (7.41%) |
| KO | 17.652B | 13.762B | `MATERIAL_DIVERGENCE` (22.04%) |
| AAPL (control) | 158.063B | 158.063B | `RECONCILED` |

NVDA pretax substitution (provider OI 141.709B vs SEC pretax 141.450B, concept =
`IncomeLossFromContinuingOperationsBeforeIncomeTaxes…`) → `CONCEPT_SUBSTITUTION`.
`detect_operating_income_substitution` names the NVDA pattern explicitly.

Metadata attacks all refuse: `ISSUER_MISMATCH`, `ACCESSION_MISMATCH`,
`AMENDED_FILING_MISMATCH`, `CURRENCY_MISMATCH`, `UNIT_MISMATCH`,
`DIMENSIONAL_CONTEXT_INVALID`, `PERIOD_MISMATCH` (annual vs quarterly, period-end,
fiscal year), `UNAVAILABLE` (no SEC fact).

### 3.2 End-to-end through `ReverseDCFModel.run` (production gate)

| Scenario | Final status |
|---|---|
| Positive control (test-signed) | `SOLVED` |
| Operating-income fact replaced by SEC **pretax** concept+value, re-signed | `DATA_ERROR` |
| Operating-income SEC value +20% divergence | `DATA_ERROR` |
| Operating-income fact removed | `DATA_ERROR` |

**R-1 (TTM) is correctly implemented and fails closed.**

### 3.3 Coverage gap (F-1) — annual history is NOT reconciled

`reconcile_material_metrics_for_context` reads **`data.ttm`** only
(`_material_metric_provider_value`). The Reverse DCF projection, however, is
driven by **annual** history (`ForecastEngine._extract_history`:
`rev_cagr`, `gross_margin`, `operating_margin`, `da_ratio`, `capex_ratio`,
`nwc_ratio`, `tax_rate` are all averaged over `data.annual_income[:5]`).

I mutated annual history **before** building the context (so the
`valuation_input_digest` is self-consistent with the mutated data) and ran the
production model path with a test-signed context:

| Annual field ×1.5 (pre-context) | Final | Implied revenue CAGR |
|---|---|---|
| baseline | **SOLVED** | 33.16% |
| revenue | **SOLVED** | **46.27%** (+13.1 pp) |
| depreciation_amortization | **SOLVED** | 30.22% (−2.9 pp) |
| income_tax | **SOLVED** | 35.80% (+2.6 pp) |
| change_in_nwc | **SOLVED** | 34.47% (+1.3 pp) |
| operating_income | `DATA_ERROR` | — (caught via FCF reconciliation) |
| capex | `DATA_ERROR` | — (non-finite projection) |
| operating_cash_flow | `DATA_ERROR` | — (non-finite projection) |

**Conclusion:** annual revenue, D&A, income tax and change-in-NWC are
digest-bound but **not SEC-reconciled**; they can change the implied CAGR by up
to 13 pp while the result stays `SOLVED`. Operating income is caught only
*indirectly* (the projection FCF then diverges from reported FCF). This is a
**latent production false-SOLVED** that becomes reachable the moment M5 supplies
a production signer and a provider has a correct TTM but a wrong annual history.

---

## 4. `analysis/metric_reconciliation.py` — code review

| # | Requirement | Finding |
|---|---|---|
| 1 | Canonical metric identity explicit | ✅ `CanonicalMetric` enum + closed `ALLOWED_SEC_CONCEPTS` |
| 2 | SEC concept allow-lists economically correct | ✅ `OPERATING_INCOME = {OperatingIncomeLoss}` only; pretax/net separate |
| 3 | Aliases cannot admit pretax as OI | ✅ pretax concept under OI → `CONCEPT_SUBSTITUTION`; verified |
| 4 | Units/scale correct | ⚠️ Only exact unit-string match; **no explicit scale (thousands vs millions) normalisation** — relies on the SEC extractor's unit. No scale test. |
| 5 | Annual/quarterly/YTD/TTM not confused | ✅ `period_type` must match; TTM↔annual only when ends within 5 days |
| 6 | Amended vs original distinguished | ✅ `AMENDED_FILING_MISMATCH`; but `amended` is caller-supplied metadata (`form` contains "amend") |
| 7 | Dimensional facts excluded | ✅ `DIMENSIONAL_CONTEXT_INVALID`; but `dimensional` is derived from caller `frame` metadata |
| 8 | CIK/accession cannot be caller-forged into trusted evidence | ⚠️ Checks are **conditional**: issuer checked only if both CIKs non-empty; accession only if `expected_accession` supplied. Metadata is trusted, not independently sourced. |
| 9 | Divergence threshold appropriate / not bypassable | ✅ 1% relative + $1M floor; far below the T36 8–28% cases. Hard-coded, not caller-overridable via the production gate. |
| 10 | Missing/unknown metadata fails closed | ⚠️ **Partially.** Missing provider CIK **skips** the issuer check (does not fail); missing SEC concept → `CONCEPT_UNRECOGNISED` (fails). `UNAVAILABLE` for no fact (fails). |
| 11 | Duplicate/conflicting facts deterministic | ✅ `_select_observation` prefers exact period, then latest period_end |
| 12 | Accepted metric bound to valuation input | ⚠️ TTM only; annual inputs not bound (F-1) |

**Overall:** the validator is a sound *semantic* consistency check for TTM facts,
but it is **not** a provenance source (F-3) and it does not cover annual history
(F-1). Its tolerance and concept map are appropriate.

---

## 5. Evidence-context coverage matrix

| Input | Actual source | SEC-verified? | Digest-bound? | Gate |
|---|---|---|---|---|
| Revenue (TTM) | provider TTM | ✅ `qualify_valuation_inputs` | ✅ | `EVIDENCE_VALUE_MISMATCH` |
| Shares (TTM) | provider TTM | ✅ | ✅ | `CONTEXT_SHARE_*` |
| FCF (derived) | OCF + capex | ✅ derived qualification | ✅ | `EVIDENCE_COMPONENT_MISMATCH` |
| Operating income (TTM) | provider TTM | ✅ **T37 new** | ✅ | `MATERIAL_METRIC_UNVERIFIED` |
| D&A (TTM) | provider TTM | ✅ **T37 new** | ✅ | `MATERIAL_METRIC_UNVERIFIED` |
| Income tax (TTM) | provider TTM | ✅ **T37 new** | ✅ | `MATERIAL_METRIC_UNVERIFIED` |
| Capex (TTM) | provider TTM | ✅ **T37 new** | ✅ | `MATERIAL_METRIC_UNVERIFIED` |
| **Annual** revenue/OI/D&A/tax/capex/NWC | provider annual | ❌ **not reconciled** | ✅ (digest) | `ANNUAL_FIELD_MISSING` only if absent |
| Change in NWC (TTM) | provider | ❌ not in material set | ✅ | — |
| Debt / cash | market snapshot | ❌ (provider; net-debt identity only) | ✅ | `MARKET_*` |
| Currency | both | consistency only | ✅ | `CURRENCY:*` |
| Security identity | market | ✅ | ✅ | `CONTEXT_SECURITY_*` |
| Period metadata | annual | structural only | ✅ | `ANNUAL_*` |
| Market price + timestamp | market | provider (no SEC) | ✅ | price-basis + `MARKET_*` |

The T37 additions correctly cover the **TTM** material drivers. Annual drivers,
change-in-NWC, and debt/cash remain unverified by SEC (F-1, F-4).

---

## 6. R-2 — D&A provenance and every SOLVED exit

Independently reproduced on the frozen XOM snapshot:

- `breakdown["historical_input_provenance"]["da_to_revenue"]` =
  `{origin: "model_default:missing", verified: false, value: 0.05,
  periods: [2025-12-31, 2024-12-31, 2023-12-31, 2022-12-31]}`.
- XOM solver status = **`Historical Input Unverified (Missing D&A)`** (demoted
  from T36 `Solved`).
- `_economic_solved_gate(..., da_fallback_unverified=True)` returns
  `["depreciation_fallback_unverified"]`.
- `_historical_quality_issues(XOM)` returns
  `ANNUAL_FIELD_MISSING:depreciation_amortization`, so a supplied context would
  also refuse XOM at the historical-quality gate.
- Serialization/copy: `ValuationResult.__getstate__`/`_clone` strip authority and
  demote `final_status` (T35 tests pass, §11). No path found where a
  `model_default:missing` projection regains SOLVED.

**R-2 is correctly implemented.** The placeholder is recorded (value, origin,
reason, periods) and is not presented as reported history.

---

## 7. R-4 — SBC / FCF methodology

Independently reproduced on META:

| Field | Value |
|---|---|
| `fcf_methodology.definition` | `operating_cash_flow - capital_expenditure (TTM)` |
| `raw_reported_fcf` | 28.649B |
| `sbc_method` / `sbc_applied` | expense / true |
| `sbc_deduction` | 26.943B |
| `sbc_adjusted_fcf` | 1.706B |
| `projection_vs_reported_fcf.reported_ttm_basis` | `sbc_adjusted` |
| `reported_ttm_raw` / `reported_ttm_sbc_adjusted` | 28.649B / 1.706B |
| `solve_basis` | margin-built projection; SBC inside operating expense (not double-counted) |

The adjusted figure is never labelled raw reported FCF; both are disclosed. The
valuation-input fingerprint binds the data snapshot, so a changed SBC treatment
cannot reuse an attestation bound to different inputs (tested by T37). **R-4 is
correctly implemented.**

---

## 8. Provenance / adversarial results (F-3)

- **Production builder, no evidence:** `UNAVAILABLE_NO_EVIDENCE`; production run
  → final `UNQUALIFIED`.
- **Caller-created observations (no attestation):** `REJECTED`
  (`CURRENCY:EVIDENCE_CURRENCY_MISSING`; the observations branch sets no
  currency, derived FCF, or attestation, so it cannot reach `QUALIFIED`).
- **Wrong target CIK:** `REJECTED`.
- **Fully forged, self-consistent context** (fake accession
  `9999999999-99-999999` propagated to every fact + derived FCF + source record,
  `provenance_digest` recomputed, **re-signed with the test-only signer**):
  → **`SOLVED`**.

**Finding F-3:** the validator and `_validate_context` check **structural
self-consistency**, not independent provenance. A caller who can mint an
attestation can forge an accession/CIK/source record and obtain SOLVED. The only
real provenance boundary is the attestation signer. In production that signer
does not exist and the signer module is outside the production import graph, so
this is **not reachable through the supported production pipeline** today. It is
a residual risk and must not be presented as independent SEC verification.

---

## 9. Production call-graph findings

| Step | Present in production? |
|---|---|
| 1. Ticker → CIK resolution | ❌ (helper exists in `data/industry_resolver`, not wired to qualification) |
| 2. SEC filing discovery | ❌ |
| 3. Filing/accession retrieval | ❌ (client exists; not orchestrated into qualification) |
| 4. Financial fact retrieval | ❌ (extractor exists; not wired) |
| 5. Concept/period normalisation | ✅ (`metric_reconciliation`, `filing_facts`) |
| 6. Provider→SEC reconciliation | ✅ (wired into `_validate_context`; TTM only) |
| 7. Evidence-context construction | ⚠️ Only with caller-supplied observations; production supplies none |
| 8. Production evidence attestation | ❌ (only test-only RSA signer exists) |
| 9. Reverse DCF consumption | ✅ |
| 10. Final qualification + revalidation | ✅ |

`telegram_bot/telegram_bot.py:166` and `benchmark/collector.py:342` call
`build_qualification_context(...)` with **no observations** → `UNAVAILABLE_NO_EVIDENCE`.
**M1–M4 production ingestion remains incomplete. Production Readiness BLOCKED.**

---

## 10. Frozen 50-stock comparison (snapshot `20261212`)

Cutoff `2026-12-12T23:59:59Z`, `UVE_SNAPSHOT_ID=20261212`, `UVE_FREEZE_CACHE=1`.
Independently re-run; reproduces the T37 report exactly.

**Solver tally**

| Status | T36 | T37 (independent) |
|---|---|---|
| Solved | 20 | **19** |
| FCF Reconciliation Uncertainty | — | 9 |
| Negative Base FCF (CapEx/Investment Cycle) | — | 3 |
| Historical Input Unverified (Missing D&A) | — | 1 |
| Data Inconsistent (FCF Caliber) | 12 | — |
| No Solution In Range | 9 | 9 |
| None (routed out) | 9 | 9 |

**Final qualification**

| Status | T36 | T37 (independent) |
|---|---|---|
| DATA_ERROR | 12 | **13** |
| MODEL_NOT_APPLICABLE | 9 | 9 |
| NO_SOLUTION_MATHEMATICAL | 9 | 9 |
| UNQUALIFIED | 15 | **14** |
| SOLVED_OUTSIDE_ECONOMIC_BAND | 5 | 5 |
| **SOLVED** | **0** | **0** |

**Every difference explained:** XOM moved `Solved` → `Historical Input Unverified`
(R-2), so final `UNQUALIFIED` → `DATA_ERROR` (net +1 DATA_ERROR / −1 UNQUALIFIED).
The 9 caliber relabels (MSFT, AMD, META, NFLX, NKE, WMT, COST, LIN, GE) and 3
negative-base relabels (ORCL, GOOGL, DUK) are label corrections with unchanged
refusal. **No stock became newly SOLVED; no false SOLVED.**

19 solver-Solved names: NVDA, AVGO, CRM, VZ, MCD, BKNG, PG, KO, CVX, SLB, COP,
NUE, CAT, UPS, UNP, JNJ, PFE, ISRG, V. All have final `UNQUALIFIED` (no evidence)
or `SOLVED_OUTSIDE_ECONOMIC_BAND` (CAT, ISRG, KO, NUE, PG). All 19 solver
residuals ≤ 1e-4 (most 1e-11–1e-16).

---

## 11. Test results and skipped tests

Independently run (`.venv/bin/python -m pytest -q -p no:cacheprovider`):

| Suite | Result |
|---|---|
| `tests/test_t37_*.py` (5 files) | **53 passed** |
| `tests/audit/test_t35_*`, `tests/test_t33_complete_evidence_binding`, `tests/test_reverse_dcf`, `tests/test_golden_report` | **126 passed** |
| `tests/audit/test_t18_a04_valuation_qualification`, `test_t23`, `test_t25`, `test_t27`, `test_t29`, `test_t31` | **179 passed** |
| `tests/test_forecast`, `tests/test_report_status`, `tests/test_benchmark_coverage`, `tests/audit/test_t16_adversarial_solved`, `test_t17_collector_plumbing` | **60 passed** |

Total **418 passed, 0 failed, 0 skipped** in the suites I ran. The T37 report
cites 1673 passed / 3 skipped for the full `tests/audit/` directory; I did not run
the entire directory (several tests spawn nested pytest subprocesses and are very
slow). **Skipped-test materiality:** I observed **no skips** in the suites that
cover the changed subsystems (qualification, authority, reconciliation, D&A, SBC,
report, benchmark). Golden report: **zero drift** (not regenerated). EV→equity
bridge round-trip exact (`EV 100 → Equity 90 → EV 100`).

---

## 12. False-SOLVED reproduction results

| Probe | Result |
|---|---|
| Annual OI ×1.5 (pre-context) | `DATA_ERROR` (caught) |
| **Annual revenue ×1.5 (pre-context)** | **`SOLVED`**, implied 33.16%→**46.27%** |
| **Annual D&A ×1.5 (pre-context)** | **`SOLVED`**, implied →30.22% |
| **Annual income_tax ×1.5 (pre-context)** | **`SOLVED`**, implied →35.80% |
| **Annual change_in_nwc ×1.5 (pre-context)** | **`SOLVED`**, implied →34.47% |
| Annual capex / OCF ×1.5 (pre-context) | `DATA_ERROR` (non-finite) |
| Fully forged accession + test signer | `SOLVED` |
| Forged accession without re-signing | `REJECTED` |
| Caller observations, no attestation | `REJECTED` |
| Production, no evidence | `UNAVAILABLE_NO_EVIDENCE` → `UNQUALIFIED` |

**No production-reachable false-SOLVED path was found** (production has no signer
and no ingestion). The annual-history and forged-accession reproductions require
the **test-only signer**. The annual-history gap is nevertheless a **latent
production false-SOLVED** that becomes reachable once M5 provides a production
signer.

---

## 13. Exact required amendments

**A-1 (MANDATORY before M5) — reconcile annual history, not TTM only.**
Files: `analysis/evidence_context_builder.py::reconcile_material_metrics_for_context`
(reads `data.ttm`), `analysis/metric_reconciliation.py` (annual observation
selection), `forecasts/forecast.py` (consume attested annual ratios).
Repro: mutate `data.annual_income[*].revenue *= 1.5` **before**
`tests.audit.test_t18_a04_valuation_qualification._context(data=data)`, then
`ReverseDCFModel().run(...)` → `SOLVED` with implied CAGR 46.27% (baseline 33.16%).
Required: reconcile each annual driver (revenue, operating_income, D&A,
income_tax, capex, change_in_nwc) against the matching SEC 10-K fact
(period_end/fiscal-year match) and refuse if any annual driver is unverified.
Do not loosen any gate.

**A-2 (MANDATORY) — finish the R-3 taxonomy.**
`SolverStatus.NON_FINITE_PROJECTION` is defined but never emitted; tamper /
evidence-mismatch still emits `DATA_QUALITY_ERROR = "Data Quality Error
(Non-Finite Projection)"`. Files: `models/reverse_dcf.py` (`_qualification_gate`),
`config.py`, `analysis/final_qualification.py`, `benchmark/report.py`,
`reporting/dashboard.py`.
Repro: mutate `data.annual_income[0].revenue` **after** context build → solver
status `"Data Quality Error (Non-Finite Projection)"` (it is a digest mismatch,
not a non-finite projection). Required: emit `NON_FINITE_PROJECTION` only for
genuine non-finite projections; add a distinct `EVIDENCE_MISMATCH`/`DATA_INTEGRITY`
status for digest/evidence mismatches. Final status stays `DATA_ERROR`.

**A-3 (RECOMMENDED) — cover change-in-NWC and debt/cash.**
`change_in_nwc` is not in the material set and debt/cash are provider data with
only the net-debt identity check. Add `IncreaseDecreaseInOperatingCapital`
reconciliation and SEC balance-sheet debt/cash facts (or explicitly document that
they are provider-only and bind them to the digest).

**A-4 (LOW) — `build_qualification_context` target-CIK asymmetry.**
It derives `target_ticker` from `data` but not `target_cik`; a caller supplying a
context without `target_cik` gets `TARGET_CIK_MISSING` (the model path derives it
from `data.cik`). Derive `target_cik` from `data.cik` for consistency.

**A-5 (DOCUMENTATION) — state that reconciliation is semantic, not provenance.**
`analysis/metric_reconciliation.py` checks consistency of caller-supplied
metadata; it does not verify that an accession exists in SEC. The trust boundary
is the attestation signer (absent in production). Record the test-signer forgery
(F-3) as a residual risk.

---

## 14. Production Readiness decision

**BLOCKED.** Production M1–M4 SEC ingestion (ticker→CIK→filing→fact
orchestration) and a production attestation signer are **not operational**.
Production returns `UNAVAILABLE_NO_EVIDENCE` → final `UNQUALIFIED`; the 50-stock
trial yields **0 SOLVED**. The T37 TTM reconciliation, R-2 D&A gate and R-4
disclosure are correct and green, and no production false-SOLVED is reproducible
today. However, the annual-history coverage gap (A-1) and the incomplete R-3
taxonomy (A-2) must be closed **before** M5 supplies a production signer;
otherwise A-1 becomes a production false-SOLVED and the verdict must be **REJECT**.
Do not start M5 until A-1 and A-2 are implemented and independently re-reviewed.
