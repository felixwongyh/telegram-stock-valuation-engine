# T141 — ΔNWC Balance-Sheet Evidence Architecture Audit (read-only)

Role A. Read-only. **No source/test changes.** Verdict: **READY WITH REQUIRED DESIGN RESTRICTIONS.**

## 1. Integrity
- Branch `agent/t18-a03-m5-phase1a-fix2`; HEAD `fd99f4f` (unchanged).
- Unchanged: T139 `375cf515`/`d03a40d2`, T140 `70865b50`/`96160475`, T137 `279614f0`, D1 `06bf8b71`,
  D2 `d95c0d8f`, D3 `0ffa3ab3`, D4 `57638118`, PIT gate `003eb0d4`, ingestion `c20f994c`,
  `filing_facts` `b847cdd2`. No source/test modified by this audit.

## 2. Instant-fact extraction capability
- `SecProvenance` carries `cik, accession_number, form, filed, period_end, concept, unit,
  source_evidence_id, source_sha256, taxonomy, fiscal_year, fiscal_period, period_start (Optional),
  frame, dimensions`. **Instant** balance-sheet facts are represented with `period_start = None`
  (confirmed: the T139 normalizer refuses `period_start is None` as `UNSUPPORTED_PERIOD_TYPE`, so the
  parser does emit instant facts). So the observation contract **supports** instant facts with CIK,
  concept, value, unit, period_end, accession, form, filed/availability, source hash, taxonomy,
  dimensions, amendment (form `/A`).
- `data.filing_facts.extract_facts` is form-agnostic and emits both duration and instant facts.
- **Conclusion:** SEC extraction of instant balance-sheet facts is **supported**.

## 3. Operating working-capital components — **mapping gap**
- `MATERIAL_INPUTS` = {REVENUE, OPERATING_INCOME, D&A, INCOME_TAX, CAPEX} — **no NWC**.
- The concept map (`sec_concept_mapping_composer`) contains **only** the **duration** ΔNWC facts
  `IncreaseDecreaseInOperatingCapital` / `IncreaseDecreaseInWorkingCapital` (cash-flow lines), plus
  cash/investments/debt families. It contains **no** operating-NWC component concepts
  (AccountsReceivable, Inventory, AccountsPayable, ContractLiability/DeferredRevenue, Prepaid,
  OtherCurrent*).
- So the **raw** instant component facts exist in extraction, but the **concept classification**
  for operating current assets/liabilities is **absent** → a future ΔNWC derivation needs **new,
  explicit concept mappings** (with taxonomy/unit/dimension). The duration ΔNWC line is
  **company-specific** (some include cash/debt) → **not** a reliable standard; prefer the
  balance-sheet derivation.

## 4. Accounting contract (proposed)
- `OperatingNWC = Σ(AR, Inventory, OtherOperatingCurrentAssets, Prepaid?) − Σ(AP, AccruedOperatingLiab,
  DeferredRevenue/ContractLiabilities, OtherOperatingCurrentLiabilities)`.
- **Exclude** cash, ST investments, marketable/available-for-sale securities, ST debt, current LTD,
  commercial paper, finance leases, other financing liabilities.
- **Optional** components (Prepaid, OtherCurrent*) may be omitted; **core** components (AR, AP) must be
  present. **Missing core → refuse** (never zero-fill; **no** `AssetsCurrent`/`LiabilitiesCurrent`
  broad fallback — those embed financing/cash and are unsafe).
- `ΔNWC = OperatingNWC(current snapshot) − OperatingNWC(previous snapshot)`. Signs preserved; the FCF
  formula subtracts ΔNWC.
- Classification changes (reclassification between periods) reduce comparability → must be surfaced;
  if the component set differs between the two snapshots → refuse.

## 5. Snapshot pairing / cutoff / amendments
- Two snapshots: same CIK, same currency/unit, same taxonomy (or explicitly justified mapping), same
  dimensions, correct **instant** `period_end`, availability ≤ as-of cutoff, no future leakage,
  original/amended resolved (prefer the later `/A`; never mix original + amendment), no arbitrary
  choice among conflicting facts.
- Pairing: **consecutive fiscal period-ends** (e.g., current quarter-end vs prior quarter-end) or a
  common fiscal-year basis; both snapshots must share the same basis. Restatements replace the whole
  snapshot (both component sets re-pulled from the amended filing).

## 6. Provenance / derived evidence (future contract, not implemented)
- A future ΔNWC result must carry: CIK, current/previous snapshot dates, current/previous component
  values + concepts, source accessions, availability dates, units/currency, formula, exclusions,
  missing-component status, and a **derived** flag (aggregation/mapping derived). No trust/attestation/
  signature minted. It must be passed to FCF qualification as a **derived** `change_in_nwc` component
  (via `qualify_derived_fcf`, which requires **every** component qualified) — never claimed as
  directly SEC-reported.

## 7. Integration compatibility
- The derived FCF in `evidence_context_builder` already lists `change_in_nwc` as a component, so a
  derived ΔNWC can feed it **if** every component is qualified.
- Instant (ΔNWC) and duration (Revenue/OpInc/D&A/Tax/CapEx TTM) evidence can coexist **provided** the
  ΔNWC snapshots' `period_end` aligns with the TTM endpoint (or the builder's period check passes).
  Required alignment: Revenue/OpInc/D&A/Tax/CapEx TTM endpoint == ΔNWC current snapshot `period_end`;
  market cutoff ≥ latest filing availability; the T134 PIT gate enforces the combined max (currently
  standalone/unwired). No builder-contract change required or weakened.

## 8. Unresolved risks / blockers
- Operating-NWC **component concept mappings** do not exist yet (must be added, taxonomy-verified).
- Duration ΔNWC line is company-specific (unreliable standard).
- Component reclassification and missing-core handling must be explicit (refuse, not zero-fill).
- Some issuers report no clean AR/AP split → refuse.

## 9. Recommended T142 scope
An **isolated, pure, fail-closed** ΔNWC derivation: a small **operating-NWC component classifier**
(concept → operating current asset/liability, explicit taxonomy) + a **pure function** that takes two
instant `FilingFactObservation` snapshots (same CIK/unit/taxonomy/dimensions, availability ≤ as_of)
and returns `OperatingNWC` + `ΔNWC` with the inclusion/exclusion/missing rules above, marked
**derived**, minting no trust. Independently testable with synthetic instant facts; **no** SEC
ingestion wiring, **no** qualification/signing/SOLVED. This is the smallest dependency the FCF
qualification will consume.

## 10. Verdict
**READY WITH REQUIRED DESIGN RESTRICTIONS.** SEC extraction **can** emit instant balance-sheet facts;
the operating-NWC component **classification** and the derivation rules must be added and constrained
(refuse on missing core / cross-classification). Not production SEC evidence, not qualification
readiness, not SOLVED readiness.

No commit/push/merge/PR/deploy.
