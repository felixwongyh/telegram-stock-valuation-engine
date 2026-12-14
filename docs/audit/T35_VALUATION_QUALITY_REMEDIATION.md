# T35 — Reverse DCF Valuation Quality Remediation

**Governing principle:** 宁可少一只 SOLVED，也不能多一只错误的 SOLVED。
UNQUALIFIED beats an unsupported SOLVED; REFUSED beats an economically invalid
valuation; DATA_ERROR beats silently accepting inconsistent statements.

**Status:** Production qualification readiness remains **BLOCKED**. Role B
independent review is **required** and has not been performed in this session.
No commit / push / merge / PR / deploy / M5 was performed.

> **Superseding status taxonomy (T37 R-3 → T39 A-2).** The single
> `Data Quality Error (Non-Finite Projection)` / `Data Inconsistent (FCF Caliber)`
> label used in this document has been split. Current statuses:
> `NON_FINITE_PROJECTION` (genuine inf/nan only), `EVIDENCE_MISMATCH`
> (digest/attestation/bound-input/identity mismatch), `HISTORICAL_INPUT_UNVERIFIED`
> (missing or unreconciled annual/material history), `FCF_RECONCILIATION_UNCERTAINTY`,
> and `NEGATIVE_BASE_FCF_CAPEX_CYCLE`. All map to `DATA_ERROR` at final
> qualification. **Reconciliation is semantic, not provenance:** it checks
> caller-supplied metadata consistency and does not prove an accession exists in
> SEC; the trust boundary is the attestation signer, which is absent in production.
> The T38 F-3 test-signer forgery remains a residual risk. See
> `docs/audit/T39_ROLE_A_ANNUAL_FINANCIAL_EVIDENCE_BINDING_AND_STATUS_CORRECTION.md`.

---

## 1. Baseline repository state

| Item | Value |
|---|---|
| Branch | `agent/t18-a03-m5-phase1a-fix2` |
| HEAD | `7ca4ef4` — "Merge origin/main into T35 branch; resolve benchmark collector conflict" |
| Prior T35 commit | `6b96b75` — "fix(t35): bind reverse DCF valuation to complete evidence snapshot" |
| Working tree at start | clean |
| Shallow clone | yes (`git fetch --unshallow` not performed) |
| Python | 3.13.15, `.venv` (pytest 9.2.0) |
| T34 review document | `docs/audit/T34_ROLE_B_INDEPENDENT_T33_ACCEPTANCE_REVIEW.md` is **not present** in this checkout; the T34 findings were taken from the T35 task brief and independently reproduced (see §9). |

The prior T35 commit already implemented the core remediation (annual/market
binding, authority lifecycle, snapshot fail-closed, serialization). This session
**independently re-verified every T34 finding with fresh probes** rather than
trusting the committed tests, added adversarial coverage for gaps, re-ran the
50-stock trial on the current code, and corrected the prior report's
overstatement that "SOLVED remains 20" (that was the *solver* status, not final
qualification — see §10).

Files inspected for the data-flow trace: `analysis/evidence_context_builder.py`,
`analysis/final_qualification.py`, `analysis/valuation_input_identity.py`,
`analysis/valuation_qualification.py`, `models/base.py`, `models/reverse_dcf.py`,
`models/solved_eligibility.py`, `data/providers.py`, `data/filing_facts.py`,
`data/sec_concept_resolver.py`, `data/sec_edgar_client.py`,
`data/filing_evidence.py`, `benchmark/collector.py`, `benchmark/report.py`,
`telegram_bot/telegram_bot.py`, `reporting/dashboard.py`,
`analysis/expectation.py`.

---

## 2. T34 finding → fix mapping

| # | T34 finding (reproduced independently) | Fix (code) | Independent result |
|---|---|---|---|
| P0-1 | Annual revenue/op-inc/D&A/CapEx/ΔNWC/tax mutated **after** a valid context still `SOLVED` | Complete `valuation_input_digest` over the whole `FinancialData` snapshot + explicit `_historical_quality_issues()` + value binding in `_qualification_gate` | 12/12 annual-field mutations → `DATA_ERROR`; period/currency mutation → `DATA_ERROR` |
| P0-2 | Importing private APIs (`_begin_result_execution` + `_finalize_result`, `_new_execution_record` + `_attach_result_final_qualification(_execution=…)`) could authorize a fabricated `999999` result | Process-local provenance registry (`_issue_execution_provenance`), one-shot `_ExecutionLease`, `TrustedQualification` bound to the exact result object; public `attach_result_final_qualification` cannot mint authority | deep copy / shallow copy / fabricated result → `PermissionError`; diagnostic attach → `DATA_ERROR`, `_qualification_authority is None` |
| P1-3 | `current_price`, `beta`, `risk_free_rate`, `total_debt`, `net_debt`, `market_cap` changed while `SOLVED` | Market fields inside the digest + `_market_input_issues()` (finite, `net_debt==debt-cash`, `market_cap==price×TTM shares` ±10%, future/stale timestamp) | 7/7 numeric + currency + timestamp mutations → not `SOLVED` |
| P1-4 | Forged `QualifiedSnapshot` caused `AttributeError`; importable issuance token | `validate_snapshot_values()` + controlled `DATA_QUALITY_ERROR`; no production issuance helper | forged snapshot → `DATA_ERROR`, **no exception** |
| P1-5 | `ValuationResult.__getstate__` left `_final_qualification` in serialized state | `__getstate__` strips all authority attributes and demotes `breakdown["final_status"]`/`final_qualification`; `__setstate__` sets `_authorized=False`, untrusted identity | `pickle.loads(pickle.dumps(live))` → `UNQUALIFIED`, authority `None`; `validate_current_result_qualification` → `UNQUALIFIED` |

---

## 3. Annual data inventory and source mapping

Every field below is inside the canonical valuation-data identity
(`analysis/valuation_input_identity.py::build_valuation_data_identity`), so a
mutation changes the digest and is refused before the solver runs.

**Statement-level (TTM + annual + quarterly income):** revenue, gross_profit,
operating_income, ebit, ebitda, net_income, operating_cash_flow, capex,
free_cash_flow, depreciation_amortization, change_in_nwc, income_tax,
interest_expense, stock_based_compensation, eps, shares_outstanding,
period_end, currency. (`source_timestamp` is deliberately excluded — it is an
ingestion clock, not a valuation input.)

**Balance sheet / cash-flow series:** `annual_balance_sheet`,
`quarterly_balance_sheet`, `annual_cashflow`, `quarterly_cashflow` (full
objects), `reconciliation`, `reconciliation_overrides`, `revenue_composition`.

**Market observations:** current_price, beta, risk_free_rate, total_debt,
cash_and_equivalents, net_debt, market_cap, shares, currency, exchange,
listing, instrument_type, security_identifier, price_timestamp, as_of.

**Provenance / identity:** ticker, cik, market ticker/cik, security_identifier,
plus the evidence-context provenance (accession, filed, period_end, concept,
unit, sha256, taxonomy, CIK) validated record-by-record.

**Historical quality checks (`_historical_quality_issues`):** ≥2 annual periods;
parseable `period_end`; positive revenue; presence of operating_income, D&A,
capex, change_in_nwc, income_tax, OCF, FCF, shares; `OCF + capex == FCF` (±1%);
single currency; no duplicate periods; no >400-day fiscal gap; annual/TTM shares
within 10%. Missing values are **never** replaced with zero and history is
**never** interpolated — a missing required field refuses the solve.

**Value binding:** `_qualification_gate` additionally requires the qualified
`revenue`, `shares_outstanding` and every qualified FCF component to equal the
TTM values the model will read. Evidence that authorizes X while the statement
carries Y is itself a refusal (`DATA_QUALITY_ERROR`).

---

## 4. SEC EDGAR / EdgarTools evaluation

**Decision: do not add `edgartools`. The existing pipeline already retrieves
official SEC data with provenance; adding a dependency would be redundant.**

Existing official-SEC components:

- `data/sec_edgar_client.py::SecEdgarClient` — `data.sec.gov` `submissions`,
  `companyfacts`, `companyconcept`; explicit User-Agent, throttling, raw-evidence
  store keyed by SHA-256 with a manifest.
- `data/filing_facts.py::SecProvenance` — cik, accession_number, form, filed,
  period_end, concept, unit, source_sha256, taxonomy, availability policy.
- `data/sec_concept_resolver.py` — fail-closed `EXACT`/`ACCEPTED` concept mapping
  (never guesses synonyms; refuses unknown/malformed namespaces).
- `data/filing_evidence.py` / `data/sec_segment_xbrl.py` — 10-K/20-F
  filing-instance XBRL segment extraction.

**Gap (explicitly out of scope):** the M1–M4 evidence extraction is **not wired
into production qualification**. `analysis/evidence_context_builder.py` exports
`PRODUCTION_EVIDENCE_INGESTION_NOT_IMPLEMENTED`, and every production caller
(`telegram_bot`, `benchmark/collector`) passes no observations, so the builder
returns `UNAVAILABLE_NO_EVIDENCE`. This is the M5 boundary and was **not
started**. Consequently production cannot mint a `SOLVED` (fail-closed), and a
live SEC-vs-provider reconciliation is not performed in production today.

---

## 5. Market-input validation changes

`analysis/evidence_context_builder.py::_market_input_issues` (inside
`_validate_context`, which runs both in the production builder and directly in
`ReverseDCFModel._qualification_gate`) enforces:

- finite, strictly positive `current_price`;
- finite `beta`, `risk_free_rate`, `total_debt`, `cash_and_equivalents`,
  `net_debt`, `market_cap` when present;
- `net_debt == total_debt − cash` (±1% or $1M);
- `market_cap == price × TTM shares` (±10% or $1M);
- `price_timestamp` / `as_of` must be timezone-aware and **not after** the
  valuation cutoff.

These are **blocking** (they map to `DATA_QUALITY_ERROR`), not warnings. The
market snapshot is also inside the valuation-data digest, so any post-context
change invalidates the binding. A stale/absent timestamp is refused rather than
silently accepted.

---

## 6. QualifiedSnapshot changes

- Every producer/consumer of `QualifiedSnapshot` was inspected; the only
  qualification-influencing consumer is `build_qualification_context` /
  `_attach_result_final_qualification`.
- `validate_snapshot_values()` validates ticker, CIK, security identifier,
  cutoff, periods, currency, shares and source provenance against the live
  `FinancialData`.
- A forged/mismatched snapshot now yields a controlled
  `DATA_QUALITY_ERROR` (`fcf_source="snapshot_unqualified"`), never an
  `AttributeError`. Confirmed by `test_forged_snapshot_is_controlled_refusal_not_exception`
  and the independent probe (§9).
- No new snapshot architecture was introduced; no M5 work.

---

## 7. Serialization and reporting changes

- `ValuationResult.__getstate__` clears `_final_qualification`,
  `_qualification_authority`, `_qualification_execution`,
  `_qualification_context`, `_qualified_snapshot`, `_qualification_evidence`,
  `_qualification_cutoff`, `_execution_lease_token`, `_execution_provenance`,
  demotes `breakdown["final_status"]` to `UNQUALIFIED` and removes
  `breakdown["final_qualification"]`.
- `__setstate__` sets `_authorized=False` and an untrusted identity; a
  deserialized result must be revalidated.
- `validate_current_result_qualification()` rebuilds the complete input identity
  from the *current* data and requires it to equal the executed record; a fresh
  valid result revalidates to `SOLVED`, any changed input or payload demotes it.
- `ValuationResult` forbids rewriting verdict-bearing fields after finalization
  (`AttributeError`); a forced mutation still fails revalidation.
- Consumers: `reporting/dashboard.py` calls
  `validate_current_result_qualification` and prints “未通过当前输入复核” when
  the stored SOLVED no longer matches current inputs; `benchmark/report.py`
  derives `final_status` solely from `evaluate_final_qualification` (never from
  `rd_status`); `analysis/expectation.py` treats non-`SOLVED` final status as
  unqualified. Telegram and benchmark route through the same builder/model path.

---

## 8. Financial model quality findings

Reviewed: base FCF construction, FCF reconciliation, margin/growth history,
working-capital treatment, CapEx/D&A, tax, WACC, terminal growth/TV, EV→equity
bridge, shares, negative FCF, sector applicability, implied-CAGR interpretation.

Findings (no gate was loosened):

1. **Positive base FCF + FCF reconciliation gate** (`_economic_solved_gate`,
   tolerance 0.50). A converged root proves only that *some* cash-flow path was
   inverted; these clauses revoke SOLVED when the base is non-positive or the
   projection path diverges >50% from reported TTM FCF.
2. **Terminal-FCF suppression** (`gordon_terminal_value`) never flips a negative
   terminal FCF positive; a suppressed TV downgrades to APPROXIMATE.
3. **Growth-band verdict** classifies out-of-band implied growth as
   `SOLVED_OUTSIDE_ECONOMIC_BAND`, not SOLVED.
4. **Sector applicability**: banks, insurers and REITs are routed to
   `MODEL_NOT_APPLICABLE` (9 names: JPM, BAC, GS, CB, BRK-B, PLD, O, AMT, VICI).
   No generic FCF reverse DCF is forced onto them.
5. **FCF-caliber mismatch is the dominant DATA_ERROR cause (12/50).** The
   projection uses multi-year historical capex/D&A ratios; reported TTM FCF
   reflects the current capex cycle. During AI capex surges the two diverge
   massively: e.g. META projection-Y1 $57.7B vs reported TTM $1.7B (32.8×),
   MSFT $115.8B vs $47.4B (1.44×), NFLX 1.50×; GOOGL and ORCL have *negative*
   TTM FCF. These are refused as `DATA_ERROR`, not silently solved. This is a
   documented limitation, not a calculation error; changing the capex basis
   would move every solved valuation and is out of scope without an independent
   economic justification and regression baseline.
6. **EV→equity bridge, shares basis, WACC and TV** were already hardened in
   T27/T29/T31/T33; this review found no new material calculation defect.

---

## 9. Tests added and results

T34 findings are reproduced by `tests/audit/test_t35_valuation_quality_remediation.py`.
This session added coverage for gaps not previously asserted:

- security-identity mutation (`exchange`, `security_identifier`, `listing`,
  `instrument_type`) must never SOLVE;
- shallow copy cannot obtain execution authority;
- a finalized result forbids payload rewrite, and a forced mutation fails
  revalidation.

Results (`.venv/bin/python -m pytest -q -p no:cacheprovider`):

| Suite | Result |
|---|---|
| `tests/audit/test_t35_valuation_quality_remediation.py` | **38 passed** (was 34; +4 new) |
| qualification/authority stack (T23/T25/T27/T29/T31/T33) | **187 passed** |
| reverse DCF + report + adversarial (T16/T17) | **193 passed** |
| reporting/expectation/benchmark/dashboard slice | **159 passed** |
| consolidated T35+T33+T31+economic-gate+report | **99 passed** |

Independent probe (`/tmp`, not committed) reproduced: positive control SOLVED;
12/12 annual mutations refused; period/currency refused; 7/7 market mutations
refused; deep/shallow copy and fabricated result `PermissionError`; forged
snapshot controlled `DATA_ERROR`; serialized result `UNQUALIFIED`; changed price
and forced payload mutation `UNQUALIFIED`.

`ruff` is **not installed** in this environment, so the changed test file was not
linted here (the prior commit reported a clean full-suite ruff run).

---

## 10. 50-stock trial results

Universe: the existing `benchmark/registry.py` 50 cross-industry tickers,
unchanged. Data: frozen local snapshot `UVE_SNAPSHOT_ID=20261212`,
`UVE_FREEZE_CACHE=1`. Valuation cutoff: `2026-12-13T09:00:00Z`. All 50 fetched
offline from cache.

**Solver status:** Solved 20 · Data Inconsistent (FCF Caliber) 12 ·
No Solution In Range 9 · routed-out 9.

**Final qualification (authoritative):**

| Final status | Count |
|---|---|
| DATA_ERROR | 12 |
| MODEL_NOT_APPLICABLE | 9 |
| NO_SOLUTION_MATHEMATICAL | 9 |
| UNQUALIFIED | 15 |
| SOLVED_OUTSIDE_ECONOMIC_BAND | 5 |
| **SOLVED** | **0** |

The 20 solver-Solved names: NVDA, AVGO, CRM, VZ, MCD, BKNG, PG, KO, XOM, CVX,
SLB, COP, NUE, CAT, UPS, UNP, JNJ, PFE, ISRG, V.

**Manual review of every solver-Solved candidate:**

- **15 UNQUALIFIED** — solver produced a value, but production carries **no
  M1–M4 evidence context** (`UNAVAILABLE_NO_EVIDENCE`), so the evidence gate
  refuses to promote it. Correct fail-closed.
- **5 SOLVED_OUTSIDE_ECONOMIC_BAND** — implied revenue CAGR outside the
  business band: CAT 31.1%, ISRG 38.8%, NUE 32.0%, PG 17.6%, KO 15.7%. Reported
  as out-of-band, not SOLVED.

No solver-Solved name retained a SOLVED final status. The 12 DATA_ERROR rows are
FCF-caliber refusals (§8.5); the 9 NO_SOLUTION rows have no root in the expanded
search range; the 9 MODEL_NOT_APPLICABLE rows are banks/insurers/REITs.

> **Correction to the prior T35 report.** It stated “SOLVED remains exactly the
> previous 20 names”. That was the *solver* status. On the current code the
> **final-qualified SOLVED count is 0**, because production evidence ingestion is
> not implemented. This is the intended fail-closed posture, not a regression.

---

## 11. Remaining limitations

1. **No production evidence ingestion (M5).** `build_qualification_context`
   returns `UNAVAILABLE_NO_EVIDENCE` in production, so no real valuation can be
   finally SOLVED today. This is the primary blocker.
2. **Positive control depends on the test-support attestation signer.** The
   validation/gating code exercised is production code, but production has no
   signing key, so a genuinely valid *live* SOLVED cannot be demonstrated until
   M5.
3. **FCF-caliber mismatch during capex surges** rejects otherwise healthy
   companies (MSFT/GOOGL/META/NVDA/NFLX/ORCL/WMT/COST/NKE/LIN/GE/AMD). Fail-closed
   by design; a capex-basis change would move solved valuations and needs its own
   justification + baseline.
4. **Annual history is structurally validated, not per-value reconciled to SEC**
   in production (the digest binds the values but does not prove they equal the
   SEC facts). Per-value SEC reconciliation requires M1–M4 ingestion.
5. **Frozen-snapshot trial** proves determinism, not live vendor freshness.
6. `edgartools` intentionally not added; official SEC retrieval exists but is not
   wired into qualification.

---

## 12. Production qualification readiness

**BLOCKED.** The false-SOLVED authority and data-binding paths are closed and
independently reproduced as closed, but production cannot yet issue a genuine
SOLVED because M1–M4 evidence ingestion (M5) is unimplemented. Role B independent
review is required and must independently reproduce the T34 findings, the annual
and market mutation attacks, the snapshot/serialization attacks, the positive
control, and the frozen 50-stock trial before any M5 work begins.

---

## T37 follow-up (Role A amendments from the T36 Role B review)

The T36 independent review returned **ACCEPT WITH REQUIRED AMENDMENTS** (R-1…R-4)
and kept Production Readiness BLOCKED. The Role A remediation is recorded in
`docs/audit/T37_ROLE_A_FINANCIAL_DATA_INTEGRITY_REMEDIATION.md`. In brief:

- **R-1** material financial metrics (operating income, D&A, income tax, capex)
  are now independently reconciled against SEC facts inside the evidence builder;
  pretax/net-income substituted for operating income is refused as concept
  substitution.
- **R-2** a missing D&A that falls back to the model default is recorded with
  provenance and can no longer produce a SOLVED result.
- **R-3** the conflated `Data Inconsistent (FCF Caliber)` label is split into
  cause-specific statuses (reconciliation uncertainty vs legitimate capex cycle),
  plus an explicit missing-D&A and non-finite-projection status; all still refuse.
- **R-4** the SBC-adjusted FCF is disclosed separately from raw reported FCF.

The frozen 50-stock trial keeps final SOLVED at 0 and introduces **no new SOLVED**
(XOM is demoted for missing D&A). Production M1–M4 SEC ingestion and a production
attestation signer remain the explicit blocker; **Production Readiness is still
BLOCKED** pending independent Role B review.
