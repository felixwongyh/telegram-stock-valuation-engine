# T156 — Role B Independent Final Re-Audit of T155

**Role:** Independent adversarial security auditor (Role B). Read-only. No source/test/doc changes.
**Governing rule:** It is better to refuse a valid valuation than to emit an incorrect SOLVED valuation.

---

## 1. Repository integrity
- Branch `agent/t18-a03-m5-phase1a-fix2`; **HEAD `fd99f4f`** (unchanged before/after).
- Hashes **match expected T155**: `analysis/valuation_qualification.py` **`c3ed1aa0…`**; `tests/test_valuation_qualification.py` **`0ac1aadb…`**. Upstream unchanged: `fcf_evidence_bundle.py` `cf50fa75…`, `nwc_derivation.py` `2a36c253…`, `quarterly_fact_normalizer.py` `375cf515…`, `ttm_composer.py` `70865b50…`.
- Worktree carries the accumulated T-series `M` baseline. No source/test/doc modified by this audit; no commit/push.

## 2. Overall verdict: **ACCEPT**
Both T154 findings are genuinely addressed; T153's critical NWC and lineage protections remain intact; no T152 exploit is possible again. Remaining items are LOW coverage/diagnostic notes only.

## 3. MEDIUM — fiscal-calendar positive controls (verified independently)
`tests/test_valuation_qualification.py::TestT155` builds internally-consistent raw `FilingFactObservation`s via `_mk_component`/`_qualify_calendar`, uses the **real builder** `build_fcf_evidence_bundle`, then invokes `qualify_ttm_fcf_evidence()` and asserts `QualificationStatus.QUALIFIED`. The fixtures include the exact required raw period-end set (current quarter ends + `period_start-1day` priors), correct Q1/Q2/Q3/Q4 methods, exact prior-period boundaries, and valid FY-start relationships.

| Test | Construction | Result (independently run) |
|---|---|---|
| `test_valid_cross_fiscal_year` | FY2023 Q2/Q3/Q4 + FY2024 Q1 (spans two FYs; Q2 prior = FY2023 Q1 end) | **QUALIFIED** |
| `test_valid_non_calendar_fiscal_year` | FY2023 starts 2023-02-01, ends 2024-01-31 | **QUALIFIED** |
| `test_valid_52_week_fiscal_year` | annual 2023-01-01 → 2023-12-30 (**363 days**) | **QUALIFIED** |
| `test_valid_53_week_fiscal_year` | annual 2023-01-01 → 2024-01-06 (**370 days**) | **QUALIFIED** |

- **Cross-FY** genuinely spans FY2023 + FY2024 (not just relabelled quarters): the FY2023 Q2 prior boundary resolves to the FY2023 Q1 period end.
- **Non-calendar** FY start 2023-02-01 is consistent across all raw `period_start` and the derivation (the implementation uses actual period boundaries, not calendar assumptions).
- **52-/53-week durations** (363 / 370 days) both satisfy the actual `_TTM_ANNUAL_DAYS = 350` Q4 threshold and the `< 350` Q1/Q2/Q3 thresholds. An **exact 371-day** year (the true 53-week) is representable and independently **QUALIFIED** in my probe (coverage note only; the 370-day fixture is a close proxy — not a false-accept).

## 4. LOW — q.value arithmetic consistency (verified independently)
`_ttm_component_total` (L611-661) now recomputes each quarter from raws and compares to the normalized `q.value`:
- Q1: `qv = float(cur.value)`; `abs(q.value − qv) > 1e-6` → `Q1_NORMALIZED_QUARTER_VALUE_MISMATCH`.
- Q2/Q3/Q4: `qv = float(cur.value) − float(prior.value)` (exact prior boundary); mismatch → `Q{fq}_NORMALIZED_QUARTER_VALUE_MISMATCH`.
- `total += qv` — the **recomputed raw value**, not `q.value`, remains the TTM source.

Tests `test_q1/q2/q3/q4_normalized_value_mismatch` mutate the corresponding `q.value` and assert `REJECTED` with the exact quarter-specific code — independently reproduced (all 4 pass). The valid positive control still `QUALIFIED`.

**Tolerance:** the `1e-6` absolute comparison is consistent with the existing conventions (`_ttm_component_total`, `qualify_ttm_fcf_evidence`, T149 bundle all use `1e-6`). For supported USD magnitudes (millions/billions) `1e-6` is effectively exact and cannot conceal a material difference; for near-zero values a `>1e-6` deviation is a genuine mismatch (refused). No precision change required.

## 5. Regression — T153 critical protections intact
Independently re-ran: baseline `_q()` → **QUALIFIED**; A1 AP role flip → **REJECTED** (`NWC_ROLE_MISMATCH`). The fixed allowlist (`_TTM_NWC_ROLE`), duplicate/overlap/core checks, `NWC_CURRENT/PREVIOUS_MISMATCH`, and the `_ttm_component_total` lineage re-checks (period_start/duration/prior-boundary/required-ends/unrelated/duplicate) are unchanged. T153 tests (`test_nwc_*`, `test_lineage_*`) remain in `TestT153` and pass (focused 35 passed).

## 6. Full FCF integrity
All component + both NWC snapshot raws still pass `qualify_fact` (concept/cik/unit/period/accession/availability); FCF is recomputed from raw TTM totals and reconciled (`TTM_MISMATCH`, `FCF_MISMATCH`); ΔNWC recomputed and reconciled (`NWC_CURRENT/PREVIOUS/DELTA_MISMATCH`); tax/capex/NaN/inf/bool guards present; no synthetic observation; no default tax rate or sign rescue; no attestation minted.

## 7. Backward compatibility
`qualify_fact` / `qualify_derived_fcf` / `build_qualification_context` / `qualify_valuation_inputs` unchanged; `qualify_ttm_fcf_evidence` only gains the stricter q.value reconciliation (additive fail-closed). Full suite 0 failed confirms no regression.

## 8. Test evidence
- Fiscal-calendar qualification positive controls: 4 (cross-FY, non-calendar, 52-week, 53-week) — all `QUALIFIED`.
- q.value mismatch rejection: 4 (Q1-Q4) — all `REJECTED` with exact codes.
- T153 NWC regression tests (`test_nwc_ap_role_substitution_refused`, `_omission_`, `_unsupported_concept_`, `_duplicate_component_`, `_declared_unsourced_`, `_valid_positive_control`) — present.
- T153 direct-construction lineage tests (`test_lineage_*`) — present.
- Focused `tests/test_valuation_qualification.py`: **35 passed**. Full suite: `[a-m]` 772/19 + `[n-z]` 3043/2 → **3815 passed / 21 skipped / 0 failed**. Ruff `E4,E7,E9,F` clean.
- **Remaining coverage note (LOW):** the exact 371-day (53-week) annual is not in the committed tests (the 370-day fixture passes; 371-day independently QUALIFIED) — not a false-accept.

## 9. Production readiness
**Not production-ready.** Remaining limitations: `MappingDecision` provenance is an upstream trust assumption; no production SEC ingestion wired into the qualification path; no demonstrated independent SEC authenticity chain; no production signing key; no valuation/Telegram/dashboard consumption; no demonstrated final SOLVED path. A qualified FCF input ≠ SOLVED.

## 10. Minimal next step
1. (LOW) Optionally add an exact 371-day (53-week) qualification positive control for completeness.
2. Proceed only when production SEC ingestion + authenticity chain are wired; do not treat this bounded repair as production authorization.

No source/test/doc changes; T152/T153/T154/T155 documents untouched; no production integration authorized.

**Report SHA256:** `1b2b09bacf0c47545887501972a3be84d70328c5e2533988ec354deac65b26d8`
