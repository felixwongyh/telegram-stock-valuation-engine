# T127 — Minimal T125-1 Correction (issued ≠ outstanding)

Role A. Owner-authorized T127. Rule: **宁可少一只 SOLVED，也不能多一只错误的 SOLVED.**

## Integrity

- Branch `agent/t18-a03-m5-phase1a-fix2`; HEAD `fd99f4f` (unchanged).
- T125 originals: composer `df02e9f5`, test `10300ce5`.
- Protected (unchanged): bridge `06bf8b71`, `share_count_evidence` `b69e123e`, D2 adapter
  `d95c0d8f`, D2 test `da50fc7b`, producer `cc834614`, `share_observation_composer`
  `4d6d5919`, extractor `eb474a27`, `evidence_context_builder` `b1cdfa67`, telegram
  `e4403721`. No destructive git ops; nothing committed.

## Changed files (only the two authorized)

- `analysis/share_mapping_composer.py`: `df02e9f5` → **`0ffa3ab3`**.
- `tests/test_t125_d3_share_mapping_composer.py`: `10300ce5` → **`44b26416`**.

## Correction

T126 finding: `us-gaap:CommonStockSharesIssued` must **not** map to
`SHARES_OUTSTANDING_PERIOD_END` — issued shares may include treasury shares and are not
outstanding shares. The authoritative catalog (`evidence_context_builder._SHARE_BASIS_CONCEPTS`)
does not include it (period-end set is `{EntityCommonStockSharesOutstanding,
CommonStockSharesOutstanding, SharesOutstanding}`).

- Removed `CommonStockSharesIssued` from `_CONCEPT_TAXONOMY`.
- Added an explicit positive allow-list `_ACCEPTED_CONCEPTS` = the four concepts that are
  also in the authoritative catalog:
  `{EntityCommonStockSharesOutstanding, CommonStockSharesOutstanding,
  WeightedAverageNumberOfSharesOutstandingBasic, WeightedAverageNumberOfDilutedSharesOutstanding}`.
- `compose_share_mapping` now refuses any concept not in `_ACCEPTED_CONCEPTS` with
  `UNSUPPORTED_CONCEPT` (fail-closed) — so `CommonStockSharesIssued` returns
  `ok=False`, `mapping_decision=None`, `share_metric=None`.
- **Did not** modify `_SHARE_BASIS_CONCEPTS` or `_CONCEPT_SHARE_METRIC` (authoritative
  catalogs untouched). No new `ShareMetric`.
- Documented in the module's D4 contract: D4 must reject issued-share concepts for
  outstanding-share inputs.

`CommonStockSharesIssued` now appears only in **comments** (D4 note + allow-list rationale);
it is absent from `_CONCEPT_TAXONOMY` and refused in code.

## Regression tests added

- `test_common_stock_shares_issued_cannot_map_to_period_end`: `CommonStockSharesIssued` +
  period-end basis → `ok is False`, `"UNSUPPORTED_CONCEPT"`, `mapping_decision is None`,
  `share_metric is not SHARES_OUTSTANDING_PERIOD_END`.
- `test_accepted_concepts_align_with_authoritative_catalog`: `_ACCEPTED_CONCEPTS ⊆
  union(_SHARE_BASIS_CONCEPTS.values())` and `CommonStockSharesIssued ∉ _ACCEPTED_CONCEPTS`.
- `test_other_four_concepts_still_map`: the four retained concepts map to their correct
  `ShareMetric` unchanged.

## Results

- Focused T125: **31 passed** (28 + 3 new).
- D1+D2+Phase C+T93+T66: **263 passed** (was 260; +3).
- Qualification: **214 passed**.
- Full suite (partitioned): top-level **3570 / 21**, stress **183 / 1** (165 + 18),
  audit **1673 / 3** → **5426 passed / 25 skipped / 0 failed** (baseline 5423 + 3).
- Ruff `E4,E7,E9,F` on both files: **All checks passed.**

## Confirmations

- **Other four supported concepts unchanged** — same taxonomy/metric/period semantics
  (`test_other_four_concepts_still_map`).
- **D1/D2/Phase C unchanged** — protected hashes identical; no production caller of
  `compose_share_mapping` (isolated).
- Authoritative catalogs (`_SHARE_BASIS_CONCEPTS`, `_CONCEPT_SHARE_METRIC`) unchanged.

## Remaining D4 requirements (unchanged, NOT implemented)

- D4 must implement explicit read-side verification (A2) re-binding source concept,
  `source_evidence_id`/`source_sha256`, target `ShareMetric`, accession, CIK, period, unit,
  dimensions, basis, caliber, scope, availability/PIT.
- D4 must reject issued-share mappings for outstanding-share inputs.
- D4 must not accept caller-constructed mappings; must pass `target_share_basis` explicitly
  (no `"ttm"` default); must reconcile share availability (00:00) vs M2 (04:00) PIT.

## Final status

- **T125-1: COMPLETE.**
- **CommonStockSharesIssued: REJECTED for outstanding-share mapping.**
- D3: awaiting Role B independent re-review.
- D4 verification: REQUIRED, NOT IMPLEMENTED.
- Financial Evidence production wiring: ABSENT.
- Production Qualification / SOLVED: NOT AUTHORIZED.
- M5: PROHIBITED.
