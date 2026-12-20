# T149 — Immutable FCF Evidence Bundle

Role A. Additive, isolated. **Verdict: ACCEPT.**

> Isolated, synthetic-tested provenance-retention structure. Not an attestation, not production
> evidence, not qualification, not SOLVED readiness.

## Integrity
- Branch `agent/t18-a03-m5-phase1a-fix2`; HEAD `fd99f4f` (unchanged).
- Added: `analysis/fcf_evidence_bundle.py` (`bbb84fc3`), `tests/test_t149_fcf_evidence_bundle.py` (`0c9af2a1`). No existing source/test modified.
- Protected unchanged: T139 `375cf515`, T140 `70865b50`, T142/T143 `2a36c253`, T144/T146 `82a2c51a` / `cc873c58`, `filing_facts` `b847cdd2`, `sec_evidence_ingestion` `c20f994c`, `valuation_qualification` `598730d4`.

## Bundle structure & immutability
`build_fcf_evidence_bundle(*, fcf, components: Mapping[str, ComponentInput], nwc: NWCInput, as_of)` returns a
frozen `EvidenceBundleResult(ok, bundle: FCFEvidenceBundle, reasons)`. All bundle dataclasses are
`frozen=True`; collections are tuples; the builder holds **references** to the caller-supplied
`FilingFactObservation`s (never copies/mutates). Tests assert `FrozenInstanceError` on mutation and
object identity (`bundle...raw_observations[0] is input`) — no synthetic facts created.

## Component-level provenance (A)
For EBIT / D&A / CapEx / income tax / pretax: the raw `FilingFactObservation`s (4 YTD/annual facts per
component) are retained, plus the `TTMAggregate` and the four `NormalizedQuarter`s. Four quarters are
never collapsed into one synthetic observation.

## Quarterly derivation lineage (B)
Each `ComponentEvidence.derivation` preserves the per-quarter `calculation_method`
(`reported_standalone` for Q1 vs `ytd_difference`/`annual_minus_ytd` for derived quarters), so a derived
quarter stays distinguishable from an originally reported one; fiscal year/quarter identity is checked
against `TTMAggregate.fiscal_quarters`.

## TTM lineage (C) / NWC (D) / FCF linkage (E)
TTM: exactly four quarters, fiscal identities, period, raw observations, aggregation method, accessions
and availability are validated. NWC: current/previous snapshots each carry their genuine instant facts
+ dates; ΔNWC is validated against the `NWCResult` but **no** observation is manufactured for computed
NWC/ΔNWC. FCF: cross-checked against the supplied `FCFResult` (value/period/CIK/unit/ΔNWC).

## Validation (fail-closed) & refusal reasons
CIK, concept, unit/currency, exact TTM period, four-quarter count + identity, per-component FCF value
match, accession linkage (raw accession ∈ TTM source_accessions), availability ≤ as_of, missing raw
evidence, NWC current/previous snapshot alignment + component CIK/unit/period + availability, NWC delta
match. Codes e.g. `EBIT_CIK_MISMATCH`, `EBIT_RAW_CONCEPT_MISMATCH`, `EBIT_ACCESSION_NOT_LINKED`,
`MISSING_EBIT_RAW`, `NWC_PREVIOUS_PERIOD_MISMATCH`, `NWC_DELTA_MISMATCH`, `EBIT_FCF_VALUE_MISMATCH`.

## Tests / Ruff
- `tests/test_t149_fcf_evidence_bundle.py` — **20 passed** (valid bundle, derivation distinction, NWC
  snapshots, no synthetic creation, immutability, no trust minted, missing component/quarter, wrong
  CIK/concept/unit/period, missing raw, incorrect accession, future availability, FCF value mismatch,
  NWC current/previous mismatch, missing NWC evidence, NWC delta mismatch).
- Focused regression (T149+T144/T146+T142/T143+T139+T140+T137+T61+T93+filing): **192 passed**.
- Full suite (partitioned): top-level **3762 / 21**, stress **183 / 1**, audit **1673 / 3** →
  **5618 passed / 25 skipped / 0 failed**.
- Ruff `E4,E7,E9,F`: **All checks passed**.

## Remaining qualification API incompatibility
`qualify_derived_fcf` still takes one `FilingFactObservation` per component and cannot represent a
four-quarter derived TTM; the bundle now supplies the genuine per-quarter evidence + derivation lineage
for a separately designed qualification API amendment (T148 Option C). No qualification change made.

## No production integration
No SEC ingestion wiring, no qualification builder, no signing, no valuation/Telegram/dashboard, no
attestation/trust minted.

No commit/push/merge/PR/deploy.

---

# T150A — Hardened derivation lineage (amendment to T149)

Narrow lineage amendment; no numerical change, no qualification, no trust minting.

## Integrity
- HEAD `fd99f4f`; bundle `40d8d084` (was `bbb84fc3`), test `0f818003` (was `0c9af2a1`). Protected unchanged
  (T139 `375cf515`, T140 `70865b50`, T142/T143 `2a36c253`, T144 `82a2c51a`/`cc873c58`, `filing_facts`
  `b847cdd2`, `sec_evidence_ingestion` `c20f994c`, `valuation_qualification` `598730d4`).

## Explicit Q1/Q2/Q3/Q4 relationships
For every component the builder now indexes the raw `FilingFactObservation`s by `period_end` and verifies,
per normalized quarter (sorted by fiscal year/quarter):
- **Q1** (`reported_standalone`): quarter value == the original 3-month observation (period_end = Q1 end).
- **Q2** (`ytd_difference`): quarter value == 6-month YTD − 3-month YTD (closest earlier raw period).
- **Q3** (`ytd_difference`): quarter value == 9-month YTD − 6-month YTD.
- **Q4** (`annual_minus_ytd`): quarter value == Annual − 9-month YTD.
The expected `calculation_method` is enforced (a contradicting label → `*_Q{n}_METHOD_MISMATCH`); a
caller-supplied label that contradicts the source periods/arithmetic is rejected. Arithmetic is
independently recomputed from the raw observations (tolerance 1e-6).

## Cross-fiscal-year TTM
The sort key is `(fiscal_year, fiscal_quarter)`; Q1 of the next fiscal year is treated as reported
standalone (its own 3-month raw), so a `(FY Q2,Q3,Q4, next-FY Q1)` TTM validates (`test_cross_fiscal_year_ttm`).

## Duplicate / conflicting evidence
A duplicate `period_end` among a component's raw observations → `*_DUPLICATE_SOURCE_PERIOD` (no silent
selection; upstream T139 duplicate-resolution is not reimplemented). Unrelated observation with a matching
accession is caught by the concept/period checks. Missing source → `*_Q{n}_MISSING_SOURCE`.

## Immutability distinction
The bundle is **structurally** immutable (frozen dataclasses + tuple collections) and holds **references**
to the original observations without mutating them. It does **not** guarantee deep immutability of the
referenced upstream `FilingFactObservation` objects, does **not** prove source authenticity, and mints no
attestation or trust.

## Tests / Ruff
- `tests/test_t149_fcf_evidence_bundle.py` — **29 passed** (Q1–Q4 relationships; Q1/Q2/Q3/Q4 arithmetic
  mismatch; method mismatch; missing source; duplicate period; cross-fiscal-year; plus the prior 20).
- Focused regression (T149+T144/T146+T142/T143+T139+T140+T137+T61+T93+filing): **201 passed**.
- Full suite: top-level **3771 / 21**, stress **183 / 1**, audit **1673 / 3** → **5627 passed / 25 skipped /
  0 failed**. Ruff `E4,E7,E9,F`: **All checks passed**.

No trust minted; no production integration; no qualification API change.

