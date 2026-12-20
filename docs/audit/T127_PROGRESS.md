# T127 Progress — T125-1 issued-shares correction

## Status
**T125-1: COMPLETE.** CommonStockSharesIssued: **REJECTED** for outstanding-share mapping.

## Changed files (only the two authorized)
- `analysis/share_mapping_composer.py`: `df02e9f5` → `0ffa3ab3`.
- `tests/test_t125_d3_share_mapping_composer.py`: `10300ce5` → `44b26416`.

## Change
- Removed `CommonStockSharesIssued` from `_CONCEPT_TAXONOMY`; added explicit allow-list
  `_ACCEPTED_CONCEPTS` = {EntityCommonStockSharesOutstanding, CommonStockSharesOutstanding,
  WeightedAverageNumberOfSharesOutstandingBasic, WeightedAverageNumberOfDilutedSharesOutstanding}
  (the four concepts also in the authoritative `_SHARE_BASIS_CONCEPTS`).
- `compose_share_mapping` refuses any concept outside `_ACCEPTED_CONCEPTS` with
  `UNSUPPORTED_CONCEPT` (ok=False, mapping_decision=None, share_metric=None).
- Authoritative catalogs (`_SHARE_BASIS_CONCEPTS`, `_CONCEPT_SHARE_METRIC`) untouched;
  no new `ShareMetric`; D4 issued-share rejection documented.

## Tests
- Added: issued-shares cannot map to period-end (+ no usable MappingDecision); allow-list ⊆
  authoritative catalog & excludes issued; other four concepts still map.
- T125: 31 passed. D1+D2+Phase C+T93+T66: 263 passed. Qualification: 214 passed.
- Full suite: top-level 3570/21, stress 183/1, audit 1673/3 → 5426 passed / 25 skipped / 0 failed.
- Ruff E4,E7,E9,F: All checks passed.

## Integrity
HEAD `fd99f4f`; D1/D2/Phase C protected hashes unchanged; no production caller; nothing committed.

## Status line
T125-1: COMPLETE · CommonStockSharesIssued: REJECTED · D3: awaiting Role B re-review ·
D4: NOT IMPLEMENTED · Financial wiring: ABSENT · Production Qualification/SOLVED: NOT AUTHORIZED ·
M5: PROHIBITED.
