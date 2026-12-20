# T154 — Role B Independent Security Re-Audit of T153

**Role:** Independent adversarial security auditor (Role B). Read-only. No source/test/doc changes.
**Governing rule:** It is better to refuse a valid valuation than to emit an incorrect SOLVED valuation.

---

## 1. Repository integrity
- Branch `agent/t18-a03-m5-phase1a-fix2`; **HEAD `fd99f4f`** (unchanged before/after).
- Hashes **match expected T153**: `analysis/valuation_qualification.py` **`f1a21f00…`**; `tests/test_valuation_qualification.py` **`46aeb9e1…`**. Unchanged: `analysis/fcf_evidence_bundle.py` `cf50fa75…`, `tests/test_t149_fcf_evidence_bundle.py` `1d1e559c…`, `analysis/nwc_derivation.py` `2a36c253…`.
- Worktree carries the accumulated T-series `M` baseline. No source/test/doc modified by this audit; no commit/push.

## 2. Overall verdict: **ACCEPT WITH REQUIRED AMENDMENTS**
Both T152 false-accept vulnerabilities are **CLOSED** and independently reproduced as refused; no demonstrated false QUALIFIED remains. Remaining items are bounded coverage gaps (no false-accept).

## 3. Area A — NWC fixed concept→role allowlist: **CLOSED**
- **Code:** `_TTM_NWC_ASSETS/_LIABILITIES/_ROLE/_OVERLAP/_CORE_ASSET/_CORE_LIABILITY` (L585-600) and `_ttm_reconstruct_nwc` (L663-700). Roles come from the fixed `_TTM_NWC_ROLE`; the total is computed from the **observations** (`total += v if fixed=="asset" else -v`), never from caller `included_concepts` (which is validated for support + role consistency only).
- **Allowlist equivalence vs `analysis/nwc_derivation.py`** — verified member-by-member: `_OP_ASSETS` (ARNet/ARGross/ReceivablesNet/InventoryNet/PrepaidExpenseCurrent) = `_TTM_NWC_ASSETS`; `_OP_LIABILITIES` (AP/APTrade/AccruedLiabilities/ContractWithCustomerLiability/DeferredRevenue) = `_TTM_NWC_LIABILITIES`; 3 overlap groups (AMBIGUOUS_AR/AP/CONTRACT_LIABILITY) identical; `_CORE_ASSET`/`_CORE_LIABILITY` identical. **Exact match.**
- **Attack reproductions (independently executed):**
  | Attack | Result | Code |
  |---|---|---|
  | P0 baseline | QUALIFIED | — |
  | A1 AP role flipped liability→asset | REJECTED | `NWC_ROLE_MISMATCH:AccountsPayableCurrent` |
  | A2 AP observation removed | REJECTED | `NWC_MISSING_CORE_LIABILITY` |
  | A3 unsupported cash (with mapping) | REJECTED | `NWC_CONCEPT_UNSUPPORTED:CashAndCashEquivalentsAtCarryingValue` |
  | A4 duplicate AR observation | REJECTED | `NWC_DUPLICATE_COMPONENT:AccountsReceivableNetCurrent` |
  | A4b AR net+gross alias (mapped) | REJECTED | `AMBIGUOUS_AR` |
- **Extra defense:** T153 added `NWC_CURRENT_MISMATCH`/`NWC_PREVIOUS_MISMATCH` (L804-809) reconciling the reconstructed current/previous NWC against the caller's `current_nwc`/`previous_nwc` — a self-consistent delta+fcf alone cannot authorize a manipulated NWC.

## 4. Area C/E — T150C lineage re-check: **CLOSED (demonstrated)**
- **Code:** `_ttm_component_total` (L611-661) now re-applies the T150C invariants: duplicate `period_end` → `DUPLICATE_SOURCE_PERIOD`; `required_ends` set → `UNRELATED_SOURCE`; Q1 `period_start`/duration; Q2/Q3/Q4 exact prior boundary (`q.period_start-1day`), `period_start` consistency, Q4 `≥350` / Q2/Q3 `0<dur<350`.
- **Demonstrated on a post-builder-mutated bundle** (simulating direct construction / object mutation, Area E):
  | Mutation | Result | Code |
  |---|---|---|
  | Wrong Q1 raw `period_start` | REJECTED | `EBIT_Q1_PERIOD_START_MISMATCH` |
  | Duplicate `period_end` | REJECTED | `EBIT_DUPLICATE_SOURCE_PERIOD` |
- T153 tests also cover: `test_lineage_wrong_q1_period_start`, `test_lineage_wrong_prior_boundary` (`Q2_MISSING_PRIOR_SOURCE`), `test_lineage_unrelated_intervening` (`UNRELATED_SOURCE`), `test_lineage_duplicate_constituent`, `test_lineage_wrong_fy_start`.

## 5. Area B/D/F — raw completeness, arithmetic, numeric safety: **PASS**
- Every component/NWC raw fact is qualified via `qualify_fact` (concept/cik/unit/period/accession/availability); FCF is recomputed from the raw TTM totals and reconciled (`TTM_MISMATCH`, `FCF_MISMATCH`); NWC reconciled (`NWC_CURRENT/PREVIOUS/DELTA_MISMATCH`). Tax (pretax>0, tax≥0, rate∈[0,1]), CapEx (allowlist/sign/zero-unsourced) guards present. NaN/±inf/bool rejected per raw (`FilingFactObservation.issues()`).

## 6. Findings (severity)
- **LOW — `_ttm_component_total` does not re-check the normalized-quarter `q.value` arithmetic** (`q.value == cur.value` for Q1; `q.value == cur-prior` for Q2-Q4). The FCF is computed from the raw `cur/prior` values (not `q.value`), and the component TTM value is reconciled against the raw sum, so a wrong `q.value` cannot change the FCF — coverage/diagnostic only, not a false-accept.
- **MEDIUM — no qualification-layer positive control for cross-FY / non-calendar / 52-/53-week FYs.** The `_ttm_component_total` logic is shared with T150C (bundle-layer tested) and uses actual period boundaries, but the task requires the *qualification layer* to be tested independently.

## 7. Test evidence
- T151/T153 focused (`tests/test_valuation_qualification.py`): **27 passed** (up from 14). T153 tests assert `QualificationStatus.REJECTED` with exact codes (not merely a code string): `test_nwc_ap_role_substitution_refused`, `test_nwc_ap_omission_refused`, `test_nwc_unsupported_concept_refused`, `test_nwc_duplicate_component_refused`, `test_nwc_declared_unsourced_refused`, `test_nwc_valid_positive_control`, `test_lineage_*`.
- Full suite: `[a-m]` 772/19 + `[n-z]` 3035/2 → **3807 passed / 21 skipped / 0 failed**. Ruff `E4,E7,E9,F` clean.
- **Missing:** qualification-layer cross-FY / non-calendar / 52-/53-week positive control; explicit `q.value`-arithmetic re-check test.

## 8. Mapping & authenticity boundary (unchanged limitations)
`qualify_fact` is structural-only (no SEC refetch/rehash); `mappings` is a caller-supplied per-concept `MappingDecision` (upstream trust assumption). Observations + source records can still be co-manipulated (structural provenance ≠ authenticity). No attestation minted; no production signer; FCF qualification cannot cause SOLVED. T153 makes no false authenticity claim.

## 9. Backward compatibility
`qualify_fact` / `qualify_derived_fcf` / `build_qualification_context` / `qualify_valuation_inputs` behavior unchanged (T153 is additive: new `_TTM_*` constants + `_ttm_reconstruct_nwc`/`_ttm_component_total` hardening + `NWC_CURRENT/PREVIOUS_MISMATCH`). Full suite 0 failed confirms no regression.

## 10. Production readiness
**Not production-ready.** Remaining limitations: MappingDecision provenance is an upstream trust assumption; no production SEC ingestion wired into the qualification path; no demonstrated independent SEC authenticity chain; no production signing key; no valuation/Telegram/dashboard consumption; no demonstrated final SOLVED path. A qualified FCF input ≠ SOLVED.

## 11. Minimal next step
1. (MEDIUM) Add qualification-layer positive controls for cross-FY, non-calendar, and 52-/53-week FYs (assert `QUALIFIED`).
2. (LOW) Optionally re-check normalized-quarter `q.value` arithmetic in `_ttm_component_total` (defense-in-depth).

No source/test/doc changes; T152/T153 documents untouched; no production integration authorized.

**Report SHA256:** `9a04a3c1d44bcd5e5d5b9284b0fe2e01c6960ca65feb73f6cdee5fde1a61b1bc`
