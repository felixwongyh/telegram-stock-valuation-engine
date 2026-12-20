# T145 — CapEx Sign Semantics & FCF Integration Readiness Audit (read-only)

Role A. Strictly read-only. **No source/test changes.** Verdict: **ACCEPT WITH REQUIRED AMENDMENTS.**

## 1. Integrity
- Branch `agent/t18-a03-m5-phase1a-fix2`; HEAD `fd99f4f` (unchanged).
- Unchanged: `fcf_composer` `bc7eb35f` / test `1707a053`, `ttm_composer` `70865b50`,
  `quarterly_fact_normalizer` `375cf515`, `nwc_derivation` `2a36c253`, `filing_facts` `b847cdd2`,
  `sec_evidence_ingestion` `c20f994c`. No worktree change from this audit; only two docs added.

## 2. CapEx source concepts and sign
- Ingestion allowlist (`sec_concept_mapping_composer` `_CONCEPT_SPECS`): `PaymentsToAcquirePropertyPlantAndEquipment`,
  `PaymentsToAcquireProductiveAssets`, `PaymentsForCapitalImprovements`,
  `PaymentsToAcquireOtherPropertyPlantAndEquipment` — all `(duration, debit)`.
- These are **cash-outflow** facts; XBRL reports the **positive cash-paid magnitude**. `filing_facts`
  has **no** `abs()`/sign flip; `sec_evidence_ingestion` has **no** `abs()`/negation. So the
  ingestion layer **preserves** the SEC-reported (positive-magnitude) sign.
- `sec_concept_mapping_composer` also carries `IncreaseDecreaseInOperatingCapital`/`IncreaseDecreaseInWorkingCapital`
  (duration) — cash-flow NWC movements, **not** CapEx and **not** balance-sheet instant facts.

## 3. Contract trace (metadata + sign)
`FilingFactObservation(value, provenance.period_start/period_end, unit, concept, …)` →
`T139 normalize_quarters` (arithmetic differences; sign preserved; `calculation_method`/`derived`) →
`T140 compose_ttm` (sum; sign preserved; `concept`, `source_accessions`, `derived`) →
`T144 compose_ttm_fcf` (`− capex.value`). **Sign is preserved at every stage; no stage flips CapEx.**
The `TTMAggregate` carries `concept` (so a future check can validate the CapEx concept), but T144
does **not** currently inspect it.

## 4. FCF equation vs source semantics
`FCF = NOPAT + D&A − CapEx − ΔNWC`. The **safe input contract** is `capital_expenditure = positive
cash-paid magnitude` — which matches the `PaymentsToAcquire*` facts and T144's literal `− capex`.
ΔNWC is subtracted exactly once (from `NWCResult.delta_nwc`, aligned to the TTM interval); no upstream
stage already folds ΔNWC into FCF.
- **Risk:** if a caller supplies a CapEx `TTMAggregate` built from a **different** concept (net
  investing cash flow, a custom extension, or a negative cash-flow line), T144's literal `− capex`
  would misinterpret it. T144 does **not** validate the CapEx concept or sign.

## 5. Other FCF components
- EBIT concept = `OperatingIncomeLoss`-family (operating income), not pretax/net — correct identity.
- D&A = `Depreciation*` family (add-back); tax = `IncomeTaxExpenseBenefit` / pretax = pretax-income
  family (tax rate = tax/pretax, T144 refuses loss-makers/benefits/out-of-band rates).
- T139/T140 require homogeneous CIK/unit/period, so TTM aggregation does not mix units/periods.

## 6. T144 test adequacy
- **Tested:** positive CapEx magnitude; negative CapEx sign preserved (arithmetic); missing CapEx;
  TTM period/CIK/unit mismatch; lineage; ΔNWC alignment incl. quarter-to-quarter refusal.
- **Missing:** wrong CapEx **concept** (e.g. net investing cash flow) refused; **disposal proceeds**
  / mixed-sign convention refused; explicit positive-magnitude concept assertion.

## 7. Integration readiness
- **Implemented & tested (isolated):** T139, T140, T142/T143, T144, T137, D1–D4, PIT gate.
- **Implemented but unwired:** `sec_evidence_ingestion` → T139/T140; T142 ΔNWC; T144 FCF →
  `qualify_derived_fcf`; combined context assembly.
- **Missing:** production SEC ingestion feeding T139 (ingestion selection is annual-only per T138;
  no quarterly path wired); FCF→qualification adapter; `sign_context` caller.
- **Blocked:** production signing key (`UNAVAILABLE_NO_KEY`, ops); genuine production SEC evidence
  availability.

## 8. Recommendation
- **Narrow T144 amendment required** before production FCF: validate that the CapEx `TTMAggregate`
  concept is in the `PaymentsToAcquire*` allowlist **and** the value is a **positive magnitude**;
  otherwise refuse (`CAPEX_CONCEPT_UNSUPPORTED` / `CAPEX_SIGN_AMBIGUOUS`). No `abs()`, no silent flip;
  explicit, concept-specific, tested. Keep the literal `− capex` for the positive-magnitude contract.
- Next task: **T146 — T144 CapEx concept/sign fail-closed validation** (isolated, additive), then the
  FCF→`qualify_derived_fcf` adapter (still unwired from production).

## 9. Final verification
- Only `docs/audit/T145_CAPEX_SIGN_SEMANTICS.md` and `docs/audit/T145_PROGRESS.md` added; no source/test
  modified; protected hashes, branch and HEAD unchanged; no pre-existing worktree change disturbed;
  no commit/push/merge/PR/deploy. No tests run for this audit (read-only).

No commit/push/merge/PR/deploy.
