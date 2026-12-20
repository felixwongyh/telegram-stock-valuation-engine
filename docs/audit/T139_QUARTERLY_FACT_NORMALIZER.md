# T139 — Quarterly/YTD Financial Fact Normalizer (pure, fail-closed)

Role A. Pure, isolated, independently testable. **No TTM composer, no wiring, no signing, no
SOLVED.**

## Integrity
- Branch `agent/t18-a03-m5-phase1a-fix2`; HEAD `fd99f4f` before **and** after (unchanged).
- Protected unchanged: `filing_facts` `b847cdd2`, `sec_evidence_ingestion` `c20f994c`, T137 adapter
  `279614f0`, D4 `57638118`, PIT gate `003eb0d4`.
- Files added (only two): `analysis/quarterly_fact_normalizer.py` (`375cf515`),
  `tests/test_t139_quarterly_fact_normalizer.py` (`d03a40d2`). No existing file modified.

## Contract
`normalize_quarters(observations, *, now=None) -> NormalizationResult(quarters, refusals)`
- Input: a **homogeneous** set of **duration** `FilingFactObservation` facts (one CIK/concept/unit/
  taxonomy/dimensions) for a single metric.
- Output: `NormalizedQuarter(cik, fiscal_year, fiscal_quarter, period_start, period_end, value,
  concept, unit, calculation_method, source_accessions, availability, derived, reasons)`.

## Supported transformations
- Q1 = 3-month standalone YTD (method `reported_standalone`, `derived=False`).
- Q2 = 6-month YTD − 3-month YTD (`ytd_difference`, derived).
- Q3 = 9-month YTD − 6-month YTD (`ytd_difference`, derived).
- Q4 = annual − 9-month YTD (`annual_minus_ytd`, derived).
Each quarter's period boundaries are derived from the actual `period_start/period_end` chain.

## Fiscal-year handling
- The **annual** fact = the single period ≥ 300 days; **exactly one** is required (two ~annual
  periods → `PERIOD_BOUNDARY_MISMATCH:ANNUAL_AMBIGUOUS`). `fiscal_year` = annual `period_end.year`
  (not calendar year). YTD facts must share the annual `period_start`; the ends must form a strictly
  increasing 3m<6m<9m<annual chain (else `PERIOD_BOUNDARY_MISMATCH`).

## Duplicate / amendment handling
- One fact per `(period_start, period_end)`; identical repeats are deduped. For conflicting values:
  prefer a **strictly-later `/A` amendment**; otherwise `AMBIGUOUS_PERIOD` (never sum original +
  amendment, never pick arbitrarily).

## Unit / currency enforcement
- All facts must share CIK, concept, unit, taxonomy, dimensions (else `CIK_MISMATCH` /
  `CONCEPT_MISMATCH` / `UNIT_MISMATCH` / `TAXONOMY_MISMATCH` / `DIMENSION_MISMATCH`). For monetary
  facts the unit is the currency, so `UNIT_MISMATCH` enforces currency consistency. Sign is
  **preserved** (arithmetic subtraction; negative CapEx/ΔNWC stay negative).

## ΔNWC treatment
- **Unsupported** by this duration normalizer. An **instant** fact (no `period_start`, e.g.
  balance-sheet ΔNWC components) → `UNSUPPORTED_PERIOD_TYPE`. ΔNWC must be derived separately from
  balance-sheet observations (future task); no ΔNWC observation/formula is invented here.

## Provenance
- No provenance is minted and no `ProvenanceAttestation` created; the normalizer only re-labels
  existing facts. Derived quarters carry the **source accession lineage** of their inputs and are
  flagged `derived=True`, never presented as directly reported by SEC.

## Tests (13 passed)
Valid Q1/Q2/Q3/Q4 derivation; negative-sign preservation; no-false-provenance; missing prior YTD;
fiscal-year mismatch; period-boundary mismatch (ambiguous annual); CIK mismatch; unit mismatch;
unsupported instant/ΔNWC period type; future filing; duplicate-accession dedupe; amendment preferred;
ambiguous conflict refused. Isolated synthetic `FilingFactObservation` fixtures (not production
Evidence).

## Regression / quality
- T139 + filing/provenance/amendment/mapping: **137 + 192 passed** (explicit suites).
- Full suite (partitioned): top-level **3657 / 21**, stress **183 / 1**, audit **1673 / 3** →
  **5513 passed / 25 skipped / 0 failed**.
- Ruff `E4,E7,E9,F`: **All checks passed**.

## Distinctions
- **Directly reported quarterly facts:** Q1 (`reported_standalone`).
- **Derived quarterly facts:** Q2/Q3/Q4 (`derived=True`, YTD arithmetic).
- **Test-only normalization:** all 13 tests use synthetic facts.
- **Production SEC Evidence:** none produced — this is a pure component, not production evidence.

## Remaining TTM dependencies
TTM composer (4-quarter selection/aggregation), TTM period alignment (`data.ttm.period_end` binding),
ΔNWC derivation from balance-sheet observations, FCF derivation from normalized components,
qualification integration + signing (ops key).

## Readiness
The normalizer is **ready to be consumed by an independent TTM composer** (pure, typed, fail-closed,
provenance-preserving). It does **not** by itself establish SEC-derived TTM readiness.

No commit/push/merge/PR/deploy.
