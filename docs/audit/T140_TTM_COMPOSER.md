# T140 — Independent, Fail-Closed TTM Composer

Role A. Pure, isolated component. **Verdict: ACCEPT.**

> This is an isolated, synthetic-tested TTM component. It is not production SEC Evidence, not a
> signed qualification context, and not SOLVED readiness.

## Integrity
- Branch `agent/t18-a03-m5-phase1a-fix2`; HEAD `fd99f4f` before **and** after (unchanged).
- Protected hashes unchanged: T139 `375cf515` / test `d03a40d2`, T137 adapter `279614f0`, D1
  `06bf8b71`, D2 `d95c0d8f`, D3 `0ffa3ab3`, D4 `57638118`, PIT gate `003eb0d4`.
- Files added (only two): `analysis/ttm_composer.py` (`70865b50`),
  `tests/test_t140_ttm_composer.py` (`96160475`). No existing module modified.

## Public API and data contract
- `compose_ttm(quarters, *, target_period_end: date, as_of: datetime) -> TTMCompositionResult`.
- Consumes the actual T139 `NormalizedQuarter` objects (no parallel model, no duplicated normalizer
  logic). T139 has no taxonomy/dimensions field, so the composer checks CIK/concept/unit only.
- `TTMCompositionResult(ok, ttm: Optional[TTMAggregate], reasons)`.
- `TTMAggregate(cik, concept, unit, period_start, period_end, value, fiscal_quarters,
  source_accessions, availability, aggregation_method="sum_four_consecutive_quarters", derived,
  derived_quarters)`.
- Caller must supply `target_period_end` and `as_of` (no implicit latest-period selection).

## Four-quarter composition rules
- Exactly **four** consecutive fiscal quarters ending at `target_period_end`.
- Consecutive labels with correct fiscal-year rollover: `(fy, q+1)` within a year, or `(fy,4)→(fy+1,1)`.
- **Contiguity** via actual boundaries: each prior quarter's `period_end == current.period_start − 1d`.
- `final.period_end == target_period_end`.
- Homogeneous CIK/concept/unit; numeric values (bool rejected).
- TTM = sum of the four; **signs preserved**; no annualization / provider substitution.

## Fiscal-year rollover handling
`_precedes(prev, cur)` accepts `cf==pf and cq==pq+1`, or `pq==4 and cq==1 and cf==pf+1`. The composer
uses T139's `fiscal_year` (annual `period_end.year`), not calendar years; non-calendar fiscal years
and 52/53-week irregular lengths are supported because contiguity is checked on **actual** dates.

## Period-contiguity validation
Built by walking backward from `target_period_end` via exact `period_start − 1d` lookups. Missing
quarter → `MISSING_QUARTER_BEFORE`; an overlapping fact (start < cur.start and end ≥ cur.start) →
`OVERLAP`; non-consecutive labels → `NON_CONSECUTIVE_QUARTERS`.

## Availability / cutoff
Rejects any quarter whose `availability > as_of` (`FUTURE_AVAILABILITY`). The TTM `availability` is
the **latest** among the four constituents.

## Provenance lineage
`source_accessions` = deterministic (sorted, deduped) union of the four quarters' accessions.
`derived = any(input.derived)`; `derived_quarters` names the derived ones (Q1 reported vs Q2–Q4
derived remain distinguishable). The composer **mints nothing** — no SEC source records, attestation,
signature, trust, or qualification status.

## Refusals (machine-readable)
`NO_QUARTERS`, `TARGET_PERIOD_END_INVALID`, `AS_OF_INVALID`, `CIK_MISMATCH`, `CONCEPT_MISMATCH`,
`UNIT_MISMATCH`, `NON_NUMERIC_VALUE:*`, `FUTURE_AVAILABILITY:*`, `DUPLICATE_QUARTER:*`,
`AMBIGUOUS_PERIOD_END:*`, `TARGET_PERIOD_END_NOT_FOUND:*`, `MISSING_QUARTER_BEFORE:*`, `OVERLAP:*`,
`NON_CONSECUTIVE_QUARTERS:*`.

## Tests and Ruff
- `tests/test_t140_ttm_composer.py` — **17 passed**: within-FY; FY rollover; non-calendar FY;
  contiguous irregular lengths; missing quarter; non-consecutive labels; overlap; duplicate identity;
  ambiguous period end; CIK/concept/unit mismatch; future availability; incorrect target; negative
  signs preserved; accession lineage deterministic; availability = latest; derived lineage preserved;
  no attestation minted.
- Focused regression (T140 + T139 + T61 + T93 + T102): **96 passed**.
- Full suite (partitioned): top-level **3674 / 21**, stress **183 / 1**, audit **1673 / 3** →
  **5530 passed / 25 skipped / 0 failed**.
- Ruff `E4,E7,E9,F`: **All checks passed**.

## Uncovered limitations
- Single concept only (no ΔNWC, no FCF, no multi-concept/currency combination).
- No integration with SEC ingestion, qualification builder, signing, valuation, Telegram, dashboard.
- Contiguity relies on exact date adjacency; provider-specific "as-reported" frames are out of scope.

## Remaining work before production TTM/FCF qualification
TTM period alignment to `data.ttm.period_end`; ΔNWC derivation from balance-sheet observations; FCF
derivation from normalized+TTM components; wiring into a combined context; `sign_context` caller +
production key (ops); unified PIT gate across combined inputs; qualification integration.

No commit/push/merge/PR/deploy.
