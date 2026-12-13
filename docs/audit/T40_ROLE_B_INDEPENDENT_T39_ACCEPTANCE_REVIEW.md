# T40 — Role B Independent T39 Acceptance Review

**Reviewer:** Role B (independent financial-data / Reverse DCF / adversarial
reviewer). Not the implementation agent.

**Governing principle:** 宁可少一只 SOLVED，也不能多一只错误的 SOLVED。

**Formal verdict: ACCEPT WITH REQUIRED AMENDMENTS.**
The core T38 amendment (A-1, annual evidence binding) is correctly implemented and
independently verified; A-2, A-4, A-5 are correct; A-3 NWC is correct. No
**production** false-SOLVED is reproducible (production fails closed). One
material residual — **debt/cash are integrity-bound but not source-qualified** —
creates a latent, forgery-free false-SOLVED once M5 supplies a production signer,
and must be closed before M5. **Production Readiness remains BLOCKED.**

No production source was modified. No commit/push/PR/merge/deploy/M5 was
performed by this review.

---

## 1. Repository integrity

| Item | Value |
|---|---|
| Branch | `agent/t18-a03-m5-phase1a-fix2` |
| HEAD | `3d34e01` — "test(fixtures): align frozen snapshot cache schema with provider v6" |
| origin/main | `b326a55` |
| Local-only commit | `3d34e01` (also on `fix/fixture-schema-v6`); tests-only, **not pushed** |
| Shallow clone | yes |
| Interpreter | Python 3.13.15, pytest 9.2.0 (`.venv`) |

**Working tree (T39 production work uncommitted):**

- Modified (production): `analysis/evidence_context_builder.py` (+304),
  `analysis/final_qualification.py`, `benchmark/report.py`, `config.py`,
  `forecasts/fcf_projection.py`, `forecasts/forecast.py`,
  `models/reverse_dcf.py`, `reporting/dashboard.py`.
- New (production): `analysis/metric_reconciliation.py`.
- Modified (tests): `tests/audit/test_t18_a04_valuation_qualification.py`,
  `tests/audit/test_t35_valuation_quality_remediation.py`,
  `tests/test_status_matrix.py`, `tests/test_t29_final_qualification_architecture.py`.
- New (tests/docs): `tests/test_t39_annual_evidence_binding.py`,
  `docs/audit/T39_*.md` (and the T36/T37/T38 docs).

**Historical HEAD discrepancy:** T37's report recorded HEAD `7ca4ef4`; the actual
HEAD is `3d34e01` (a tests-only fixture commit). T38 recorded this; T39 §1 records
the correct HEAD. The T37 report was **not rewritten** (correct — historical audit
records are preserved). The discrepancy is documented in T38/T39.

**Scope check:** the T39 production diff matches its declared scope (annual
reconciliation, status taxonomy, CIK derivation, docs). No unrelated production
modules were changed. No push/PR/merge/deploy.

---

## 2. Formal verdict and dimension matrix

| Dimension | Verdict |
|---|---|
| 1. A-1 annual reconciliation (six drivers) | **ACCEPT** — all six refused pre/post context; exact values bound |
| 2. A-2 status taxonomy | **ACCEPT** — five distinct statuses; non-finite only for genuine inf/nan |
| 3. A-3 NWC | **ACCEPT** — SEC fact or documented derivation; mutated NWC refused |
| 4. A-3 debt/cash source authenticity | **ACCEPT WITH REQUIRED AMENDMENTS** — integrity-bound, not source-qualified (latent, forgery-free) |
| 5. A-4 CIK derivation | **ACCEPT** |
| 6. A-5 semantic-vs-provenance docs | **ACCEPT** |
| 7. T33/T35/T37 protections | **ACCEPT** — intact |
| 8. Production ingestion | **BLOCKED** — no M1–M4; no production signer |

---

## 3. A-1 — annual historical reconciliation (independent)

Implementation: `ANNUAL_MATERIAL_METRICS` (revenue, operating_income,
depreciation_amortization, income_tax, capex, change_in_nwc) reconciled in
`analysis/evidence_context_builder.py::reconcile_annual_history_for_context`,
wired into `_validate_context`, using `select_annual_observation` (period-end +
fiscal-year match) and `reconcile_metric`.

**Independent reproduction (SEC facts captured BEFORE the provider mutation, i.e.
an independent source; provider then mutated):**

| Annual driver ×1.5 | Final | Solver status |
|---|---|---|
| revenue | `DATA_ERROR` | Historical Input Unverified (Unreconciled or Missing) |
| operating_income | `DATA_ERROR` | Historical Input Unverified |
| depreciation_amortization | `DATA_ERROR` | Historical Input Unverified |
| income_tax | `DATA_ERROR` | Historical Input Unverified |
| capex | `DATA_ERROR` | Historical Input Unverified |
| change_in_nwc | `DATA_ERROR` | Historical Input Unverified |

**Post-context mutation (same six):** all → `DATA_ERROR` /
`Evidence Mismatch (Bound Input Changed)`.

**Positive control:** correctly reconciled annual evidence → `SOLVED`.

**Exact-binding check:** `reconcile_annual_history_for_context` reads
`data.annual_income[:N]`, and `ForecastEngine._extract_history` reads the same
`data.annual_income` object; `_validate_context` runs before the solve. So the
reconciled annual values are the consumed values. Verified.

**Critical dependency (M5 design constraint):** the annual reconciliation only
catches a wrong provider value if the SEC facts are **independently sourced**. I
reproduced the self-consistent case — build the context's annual facts *from the
mutated provider data* (no independent source) → `SOLVED` with a materially
different implied CAGR. This is the documented provenance boundary, **not** a
production scenario, but M5 must fetch SEC facts from SEC, never derive them from
the provider snapshot, or A-1 is bypassed (see RA-2).

---

## 4. A-2 — status taxonomy (independent)

| Probe | Emitted status |
|---|---|
| Genuine NaN target EV (`_solve_revenue_cagr(..., nan, ...)`) | `Non-Finite Projection (Numerical Domain)` |
| Invalid attestation (`provenance_attestation=None`) | `Evidence Mismatch (Bound Input Changed)` |
| Missing annual facts | `Historical Input Unverified (Unreconciled or Missing)` |
| Negative base FCF | `Negative Base FCF (CapEx/Investment Cycle)` |
| FCF caliber mismatch | `FCF Reconciliation Uncertainty (Projection vs Reported)` |
| Post-context annual mutation | `Evidence Mismatch (Bound Input Changed)` |

- All five statuses are distinct.
- `DATA_QUALITY_ERROR` is **no longer referenced** in
  `models/`, `analysis/`, `benchmark/`, `reporting/` (only defined in `config.py`,
  retained for other conditions).
- `analysis/final_qualification.py::_DATA_ERROR_SOLVER_STATUSES` and
  `benchmark/report.py::_STATUS_MAP` map every new status to `DATA_ERROR`;
  `reporting/dashboard.py` has labels for all.
- **Minor wording nit:** the single `EVIDENCE_MISMATCH` label
  "(Bound Input Changed)" is also used for an invalid attestation / identity
  mismatch, where nothing "changed" — the category is correct, the parenthetical
  is narrower than the category (RA-3, cosmetic).

No taxonomy change promotes a refused result to `SOLVED`.

---

## 5. A-3 — change-in-NWC source and derivation

- NWC is in `ANNUAL_MATERIAL_METRICS`; verified by SEC
  `IncreaseDecreaseInOperatingCapital` when present, otherwise by the documented
  derivation `infer_change_in_nwc(stmt)` (NOPAT + D&A + capex − FCF) over the
  already-reconciled inputs.
- **Independent probes:** NWC mutated with the SEC NWC fact removed → `DATA_ERROR`
  / Historical Input Unverified (derivation no longer matches). NWC intact with no
  SEC NWC fact → `SOLVED` (derivation matches). So a mutated NWC is refused even
  without an SEC NWC fact.
- The derivation is a deterministic function of reconciled statement fields; the
  formula itself is not separately attested (acceptable; the inputs are bound).

---

## 6. A-3 — debt/cash source and EV-to-equity bridge

Three distinct properties, tested separately:

| Property | Status |
|---|---|
| Input integrity (cannot change after context) | ✅ — post-context debt/cash mutation → `Evidence Mismatch`; debt/cash are in `valuation_data_digest` |
| Source authenticity (values come from an independent source) | ❌ — **no SEC balance-sheet fact**; provider-only |
| Financial correctness (fields represent debt/cash for the bridge) | ⚠️ — provider `total_debt`/`cash_and_equivalents`; net-debt identity checked (`net_debt == debt − cash`) |

**Independent probe (the decisive one):** a **consistent** debt/cash mutation
before context construction (identity `net_debt = debt − cash` preserved, so the
market-input consistency check passes) is **not detected**:

| Case (pre-context, consistent) | Final | Implied revenue CAGR |
|---|---|---|
| baseline | `SOLVED` | 0.331556 |
| `total_debt ×1.5` (net_debt adjusted) | `SOLVED` | 0.333083 (+0.15 pp) |
| `cash ×0.5` (net_debt adjusted) | `SOLVED` | 0.341041 (+0.95 pp) |
| `net_debt = +300B` (levered, consistent) | `DATA_ERROR` | — (solver range) |

Debt/cash enter the target EV (`target_equity + net_debt`), so a wrong value moves
the implied CAGR. For the AAPL fixture (net cash) the shift is +0.15–0.95 pp; for a
levered name (net debt a large fraction of EV) it is larger. **This mutation
requires no forgery** — an ordinary provider data error on debt/cash plus a
legitimate SEC-attested context would qualify. It is not reachable in production
today (no context/signer), but it becomes reachable when M5 lands. This is the
documented T39 limitation #4; T39 characterized it accurately, but it is a
**material latent false-SOLVED** (see RA-1).

---

## 7. A-4 — CIK derivation

| Probe | Result |
|---|---|
| Valid `data.cik`, caller omits `target_cik` | `QUALIFIED` (derived) |
| Missing `data.cik` | `REJECTED` (`TARGET_CIK_MISSING`) |
| Caller `target_cik` conflicts with `data.cik` | `REJECTED` (`TARGET_CIK_CONFLICT`) |
| CIK mutated after context construction | `DATA_ERROR` / `Evidence Mismatch` |

CIK is normalised (zero-stripped) and bound (facts carry `provenance.cik`; the
canonical context/attestation include it). No arbitrary caller-supplied identifier
overrides the actual security identity. **Correct.**

---

## 8. A-5 — semantic validation vs provenance

- `docs/audit/T35_VALUATION_QUALITY_REMEDIATION.md` carries a **superseding note**
  (lines 11–22) stating: the taxonomy split, and that **reconciliation is
  semantic, not provenance**.
- The T39 report §4 and §12 state explicitly: `metric_reconciliation.py` validates
  consistency of caller-supplied metadata; it does **not** prove an accession
  exists in SEC; the trust boundary is the attestation signer, absent in
  production.
- I re-confirmed the F-3 boundary: a fully self-consistent fabricated context
  (fake accession + matching source records) signed with the **test-only** signer
  still yields `SOLVED`. The test-only signer is outside the production import
  graph; production cannot mint an attestation. This is an accepted
  test-boundary limitation, correctly documented — **not** production provenance.

---

## 9. T33/T35/T37/T38 regression preservation

Independent runs (`.venv/bin/python -m pytest -q -p no:cacheprovider`,
`UVE_SKIP_FIXTURE_SEED=1`):

| Batch | Suites | Result |
|---|---|---|
| 1 | T39, T37 (×5), T18, T35, T33, T25, T27, T29, T31, status_matrix | **320 passed** |
| 2a | reverse_dcf, forecast, report_status | **76 passed** |
| 2b | golden_report, benchmark_coverage | **11 passed** |
| 2c | T16 adversarial + mutation, T17 collector/fail-closed/clause10/currency | **121 passed, 3 skipped** |

Total **528 passed, 3 skipped, 0 failed**. Golden report **zero drift** (not
regenerated). The 3 skips are the `A1-report-allowlist`, `A2-convergence-unrecorded`,
`A10-multiple-roots` mutation tests, **superseded by T25** (serialized facts are
always UNQUALIFIED); the trusted-proof boundary is covered by
`tests/test_t23_final_qualification.py`, which passed in batch 1. **Non-material to
T39.**

Authority/copy/serialization (T33/T35), currency hard gate, security-identity
binding, D&A fallback, SBC binding, and production no-evidence fail-closed all
remain green.

---

## 10. Frozen 50-stock comparison (snapshot `20261212`, cutoff `2026-12-12T23:59:59Z`)

Independently re-run; reproduces T38/T39.

| Solver status | T38 | T39 (independent) |
|---|---:|---:|
| Solved | 19 | **19** |
| FCF Reconciliation Uncertainty | 9 | 9 |
| Negative Base FCF (CapEx/Investment Cycle) | 3 | 3 |
| Historical Input Unverified | 1 | 1 (XOM; label broadened to "Unreconciled or Missing") |
| No Solution In Range | 9 | 9 |
| None (routed out) | 9 | 9 |

| Final status | T38 | T39 (independent) |
|---|---:|---:|
| DATA_ERROR | 13 | 13 |
| MODEL_NOT_APPLICABLE | 9 | 9 |
| NO_SOLUTION_MATHEMATICAL | 9 | 9 |
| UNQUALIFIED | 14 | 14 |
| SOLVED_OUTSIDE_ECONOMIC_BAND | 5 | 5 |
| **SOLVED** | **0** | **0** |

19 solver-Solved (identical to T38): AVGO, BKNG, CAT, COP, CRM, CVX, ISRG, JNJ,
KO, MCD, NUE, NVDA, PFE, PG, SLB, UNP, UPS, V, VZ. Evidence-build status
`UNAVAILABLE_NO_EVIDENCE` for 50/50 → final `SOLVED = 0`. **No newly SOLVED; no
false SOLVED.** The only change is the XOM label (broadened); same refusal, same
`DATA_ERROR`. Solver residuals on sampled names: NVDA 1.9e-15, VZ 3.1e-14,
JNJ 1.9e-12, KO 5.5e-16, AVGO 1.6e-16 (all ≤ 1e-4). EV→equity round-trip exact
(`100 → 90 → 100`).

---

## 11. False-SOLVED reproductions

| Probe | Result |
|---|---|
| Six annual drivers ×1.5, independent SEC (pre-context) | refused (`DATA_ERROR`) |
| Six annual drivers ×1.5, post-context | refused (`Evidence Mismatch`) |
| Self-consistent annual facts from mutated data + test signer | `SOLVED` (provenance boundary, not production) |
| Fully forged accession + test signer | `SOLVED` (F-3, test-boundary) |
| **Consistent debt/cash mutation (pre-context, no forgery) + valid context** | **`SOLVED`**, implied CAGR shifted (latent; needs M5) |
| Production, no evidence | `UNAVAILABLE_NO_EVIDENCE` → `UNQUALIFIED` |

**No production-reachable false-SOLVED path was found.** The two `SOLVED` results
above (self-consistent forgery, consistent debt/cash) require the test-only signer
and are latent until M5. The debt/cash one is the most concerning because it needs
no forgery — only a provider data error plus a legitimate context.

---

## 12. Exact required amendments

**RA-1 (MANDATORY before M5) — SEC balance-sheet source verification for
debt/cash.** A consistent provider `total_debt`/`cash_and_equivalents` error
(identity `net_debt = debt − cash` preserved) currently yields `SOLVED` with a
shifted implied CAGR (measured +0.15–0.95 pp on the AAPL fixture; larger for
levered names) and requires **no forgery**. Files:
`analysis/evidence_context_builder.py` (add balance-sheet material metrics to the
reconciliation), `analysis/metric_reconciliation.py` (concepts
`CashAndCashEquivalentsAtCarryingValue`, `LongTermDebt`/`LongTermDebtNoncurrent`,
`DebtCurrent`, `ShortTermInvestments`), `models/reverse_dcf.py` (bind the bridge
inputs to the reconciled values). Until implemented, debt/cash are **integrity-bound
but not source-qualified**, and the SOLVED path must not treat them as verified.

**RA-2 (MANDATORY M5 design constraint) — SEC facts must be independently
fetched.** The annual reconciliation is effective only if the context's SEC facts
come from SEC, not from the provider snapshot. I demonstrated that deriving the
annual facts from the mutated provider data yields `SOLVED`. M5 ingestion must
fetch from SEC (ticker→CIK→filing→fact) and must never populate the context's
facts from the same provider object the forecast consumes.

**RA-3 (LOW) — `EVIDENCE_MISMATCH` label.** "(Bound Input Changed)" is also used
for an invalid attestation / identity mismatch, where nothing changed. The
category is correct; consider a neutral parenthetical or distinct sub-reasons.

**RA-4 (STANDING) — production ingestion + production attestation signer.** No
ticker→CIK→filing→fact orchestration and no production signer exist. This is
unchanged and is the reason production cannot produce a qualified SOLVED.

---

## 13. Production Readiness decision

**BLOCKED.** A-1 (annual evidence binding), A-2 (status taxonomy), A-3 NWC,
A-4 (CIK) and A-5 (documentation) are implemented and independently verified; no
production false-SOLVED is reproducible today, and the 50-stock trial yields
**0 qualified SOLVED**. Production M1–M4 SEC ingestion and a production
attestation signer remain absent, so production returns `UNAVAILABLE_NO_EVIDENCE`
→ `UNQUALIFIED`.

The one material residual is debt/cash source authenticity (RA-1): it is
forgery-free and would qualify a wrong-but-consistent net debt once M5 exists. It
must be closed (SEC balance-sheet reconciliation, or gate debt/cash out of the
SOLVED path until source-verified) **before** M5, together with RA-2 (independently
fetched SEC facts). Do not start M5 until RA-1 and RA-2 are implemented and a
fresh independent Role B review reproduces them.
