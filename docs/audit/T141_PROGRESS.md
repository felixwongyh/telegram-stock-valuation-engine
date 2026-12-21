# T141 Progress — ΔNWC architecture audit (read-only)

## Status
Read-only audit complete. **No source/test changes.** Verdict: **READY WITH REQUIRED DESIGN
RESTRICTIONS.**

## Integrity
Branch `agent/t18-a03-m5-phase1a-fix2`; HEAD `fd99f4f`. Unchanged: T139 `375cf515`/`d03a40d2`,
T140 `70865b50`/`96160475`, T137 `279614f0`, D1 `06bf8b71`, D2 `d95c0d8f`, D3 `0ffa3ab3`, D4
`57638118`, PIT `003eb0d4`, ingestion `c20f994c`, `filing_facts` `b847cdd2`.

## Findings
- **Instant facts supported:** `SecProvenance` carries CIK/accession/form/filed/period_end/concept/
  unit/source_sha256/taxonomy/dimensions/period_start(Optional); instant = `period_start is None`
  (parser emits them; T139 refuses them as duration-only).
- **NWC mapping gap:** `MATERIAL_INPUTS` has no NWC; the concept map has only duration
  `IncreaseDecreaseInWorkingCapital`/`IncreaseDecreaseInOperatingCapital` (company-specific) — **no**
  operating-NWC component concepts (AR/Inventory/AP/DeferredRevenue/etc.).
- **Derived FCF** already lists `change_in_nwc` as a component (`qualify_derived_fcf` requires every
  component qualified).

## Contract (proposed)
`OperatingNWC = Σ(AR, Inventory, OtherOpCA, Prepaid?) − Σ(AP, Accrued, DeferredRev, OtherOpCL)`;
exclude cash/ST-investments/marketable/ST-debt/current-LTD/finance-leases; missing core (AR/AP) →
**refuse** (no zero-fill, no broad `AssetsCurrent`/`LiabilitiesCurrent` fallback); ΔNWC = current −
previous; derived, no trust minted.

## Recommended T142
Isolated pure ΔNWC derivation: operating-NWC component classifier + a pure function over two instant
`FilingFactObservation` snapshots → OperatingNWC + ΔNWC (inclusion/exclusion/missing rules, marked
derived); synthetic tests; no wiring/signing/SOLVED.

## Status line
Verdict: READY WITH REQUIRED DESIGN RESTRICTIONS · no source changes · HEAD fd99f4f · no
commit/push/merge/PR/deploy.
