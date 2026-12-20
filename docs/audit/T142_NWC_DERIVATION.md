# T142 — Isolated, Fail-Closed Operating NWC / ΔNWC Derivation

Role A. Pure, isolated. **Verdict: ACCEPT.**

> T142 is an isolated, synthetic-tested calculation component. It does not establish genuine
> production ΔNWC evidence, qualification readiness, or SOLVED readiness. It is not wired into
> production.

## Integrity
- Branch `agent/t18-a03-m5-phase1a-fix2`; HEAD `fd99f4f` before **and** after (unchanged).
- Protected unchanged: T139 `375cf515`, T140 `70865b50`, T137 `279614f0`, `filing_facts` `b847cdd2`,
  `sec_evidence_ingestion` `c20f994c`, `sec_concept_mapping_composer` `cfb4784e`, D1 `06bf8b71`,
  D2 `d95c0d8f`, D3 `0ffa3ab3`, D4 `57638118`, PIT gate `003eb0d4`.
- Files added (only two): `analysis/nwc_derivation.py` (`5a0e927e`),
  `tests/test_t142_nwc_derivation.py` (`e888c28f`). No existing module modified; no production caller.

## Public API
`derive_delta_nwc(current_observations, previous_observations, *, target_cik, target_currency, as_of)
-> NWCResult(ok, current_nwc, previous_nwc, delta_nwc, current_period_end, previous_period_end,
currency, unit, included_concepts, excluded_concepts, source_accessions, availability,
calculation_method="operating_nwc_current_minus_previous", derived=True, reasons)`.

## Supported taxonomy mappings (us-gaap)
- **Operating assets:** `AccountsReceivableNetCurrent`, `AccountsReceivableGrossCurrent`,
  `ReceivablesNetCurrent`, `InventoryNet`, `PrepaidExpenseCurrent`, `OtherAssetsCurrent`.
- **Operating liabilities:** `AccountsPayableCurrent`, `AccountsPayableTradeCurrent`,
  `AccruedLiabilitiesCurrent`, `ContractWithCustomerLiabilityCurrent`, `DeferredRevenueCurrent`,
  `OtherLiabilitiesCurrent`.
- **Excluded (financing/non-operating):** `CashAndCashEquivalentsAtCarryingValue`, `ShortTermInvestments`,
  `MarketableSecuritiesCurrent`, `AvailableForSaleSecuritiesCurrent`, `DebtCurrent`,
  `ShortTermBorrowings`, `ShortTermDebt`, `CommercialPaper`, `LongTermDebtCurrent`,
  `FinanceLeaseLiabilityCurrent`.
- **Broad aggregates refused as fallback:** `AssetsCurrent`, `LiabilitiesCurrent`.

## Missing-component policy
Core = Accounts Receivable + Accounts Payable. Missing AR → `MISSING_AR`; missing AP → `MISSING_AP`.
Unknown concept → `UNKNOWN_COMPONENT` (never silently dropped). Broad aggregate → refused. No zero-fill,
no cross-statement inference, no cash-flow duration substitution. Optional components (Inventory,
Prepaid, Other*, Accrued, DeferredRevenue) are included only when present.

## Snapshot / amendment handling
Each snapshot: instant facts only (`period_start is None`); same CIK; same unit/currency; availability
≤ `as_of`; no dimensions; one consistent `period_end`. Duplicate identical facts deduped; a single
strictly-later `/A` supersedes; otherwise `AMBIGUOUS_AMENDMENT`. Original + amendment are never summed.
Current/previous must share CIK/unit and have distinct, ordered period ends (`SAME_PERIOD_END`,
`PERIOD_ORDER_INVALID` otherwise). The two snapshots must use comparable component definitions and
dimensions (a differing component set is refused).

## Validation / calculation
`OperatingNWC = Σ(operating current assets) − Σ(operating current liabilities)`; `ΔNWC = current −
previous`; source signs preserved (no per-component sign flip); no unit conversion (same unit
enforced). Availability = latest included source fact. No trust/attestation/signature minted; the
result is `derived=True` and distinguishable from directly reported SEC facts.

## FCF boundary (documented, not wired)
FCF = `EBIT × (1 − tax) + D&A − CapEx − ΔNWC`. A future adapter must pass this result as a **derived**
`change_in_nwc` component to `qualify_derived_fcf` (which requires every component qualified); the FCF
composer subtracts ΔNWC exactly once. T142 does not call `qualify_derived_fcf` and does not compute FCF.

## Tests and Ruff
- `tests/test_t142_nwc_derivation.py` — **22 passed**: valid NWC/ΔNWC; negative sign preservation;
  excluded items not counted; lineage/availability; duplicate dedupe; amended preferred; missing AR;
  missing AP; unknown extension; broad AssetsCurrent/LiabilitiesCurrent refused; conflicting duplicate;
  CIK/currency/unit mismatch; future availability; period-end inconsistency; duration fact refused;
  dimension incompatible; same period end; missing target CIK; no trust minted.
- Focused regression (T142+T139+T140+T137+T61+T93+filing evidence): **126 passed**.
- Full suite (partitioned): top-level **3696 / 21**, stress **183 / 1**, audit **1673 / 3** →
  **5552 passed / 25 skipped / 0 failed**.
- Ruff `E4,E7,E9,F`: **All checks passed**.

## Known limitations
- Component allowlist is intentionally narrow; concepts not listed are refused (some issuers use
  custom extensions or `ReceivablesNetCurrent`/`AccountsPayableAndAccruedLiabilitiesCurrent` variants).
- No consecutive-period enforcement beyond distinct/ordered ends; caller supplies the two snapshots.
- No FCF, no qualification, no signing, no SEC ingestion wiring, no dashboard/Telegram.

## Remaining work before FCF and production qualification
Operating-NWC concept coverage expansion (taxonomy-verified); snapshot pairing policy (consecutive
period ends); ΔNWC→`qualify_derived_fcf` adapter; TTM period alignment with ΔNWC snapshots; combined
context assembly + `sign_context` caller + production key (ops); unified PIT gate; qualification
integration.

No commit/push/merge/PR/deploy.
