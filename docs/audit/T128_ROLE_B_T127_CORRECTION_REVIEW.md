# T128 — Role B Independent Re-Audit: T127 Issued-vs-Outstanding Correction

**Role:** Independent reviewer (Role B). Read-only. No production source/test/config/CHANGELOG changes.
**Governing rule:** 宁可少一只 SOLVED，也不能多一只错误的 SOLVED.

---

## 1. Repository integrity
- Branch `agent/t18-a03-m5-phase1a-fix2`; **HEAD `fd99f4f`**.
- T127 files **match**: `analysis/share_mapping_composer.py` `0ffa3ab3…`; `tests/test_t125_d3_share_mapping_composer.py` `44b26416…`. Only these two (authorized) files changed in T127.
- Protected baseline **intact**: D1 bridge `06bf8b71…`, D2 adapter `d95c0d8f…`, D1 Evidence `b69e123e…`, obs-composer `4d6d5919…`, `sec_concept_resolver` `0a9fbdf8…`, producer `cc834614…`, extractor `eb474a27…`, engine `ed19a68a…`, evidence-context-builder `b1cdfa67…`. No destructive git; no commit/push.

## 2. Issued-share correction — **CLOSED**
`CommonStockSharesIssued` is removed from `_CONCEPT_TAXONOMY` and excluded from the new `_ACCEPTED_CONCEPTS` allow-list; `compose_share_mapping` refuses `local not in _ACCEPTED_CONCEPTS` (L132). Probe: `compose_share_mapping(_obs('CommonStockSharesIssued'), POINT_IN_TIME_OUTSTANDING, ISSUER_WIDE)` → `ok=False`, `mapping_decision=None`, `share_metric=None`, `reasons=('UNSUPPORTED_CONCEPT',)`. No alias/taxonomy-normalization/fallback path admits it.

## 3. Positive allow-list review — **PASS**
`_ACCEPTED_CONCEPTS` = {EntityCommonStockSharesOutstanding, CommonStockSharesOutstanding, WeightedAverageNumberOfSharesOutstandingBasic, WeightedAverageNumberOfDilutedSharesOutstanding}; `_CONCEPT_TAXONOMY` keys == `_ACCEPTED_CONCEPTS`. Relationship to authoritative `_SHARE_BASIS_CONCEPTS`:
- `_ACCEPTED_CONCEPTS ⊆ _SHARE_BASIS_CONCEPTS` (no expansion; `ACCEPTED − AUTH = ∅`);
- `AUTH − ACCEPTED = {SharesOutstanding}` — the bare `SharesOutstanding` is **not in `_CONCEPT_SHARE_METRIC` and not extracted** (`filing_share_extractor`), i.e. **not mappable**; excluding it is correct (fail-closed, not a coverage loss the composer could serve).
All 4 accepted concepts map to their correct metric (probe: period-end/period-end/weighted-basic/weighted-diluted).

## 4. Mutation probes (isolated monkeypatch, no repo edits)
| Mutation | Result |
|---|---|
| M0 baseline issued | `UNSUPPORTED_CONCEPT` (ok=False) |
| M1 reintroduce issued into `_CONCEPT_TAXONOMY` only | still `UNSUPPORTED_CONCEPT` (allow-list gate) |
| M2 add issued to `_ACCEPTED_CONCEPTS` only | still refused — `TAXONOMY_UNKNOWN` (taxonomy gate) |
| M3 patch BOTH module constants (code change, not a runtime input) | would accept — inherent to any code-level gate |
| M4 restored | `UNSUPPORTED_CONCEPT` |

**Defense-in-depth:** D3 has two independent gates (`_ACCEPTED_CONCEPTS` + `_CONCEPT_TAXONOMY`); a runtime caller cannot bypass either. **D4 remains responsible** for rejecting issued shares for outstanding-share inputs (defense-in-depth) and for the full read-side re-binding.

## 5. Regression (independently verified)
- Focused T125/T127 + D1/D2/Phase C/T93/T66: **196 passed**.
- Full suite: `[a-m]` 772/19; `[n-z]` 2798/2 (=3570 top-level, +3 for the T127 issued test); stress 183/1; audit 1673/3 → **5426 passed / 25 skipped / 0 failed**.
- Ruff `E4,E7,E9,F` clean on both D3 files.

## 6. D4 mandatory requirements (recorded, not implemented)
Explicit read-side verification re-binding a `MappingDecision` to the original observation: source concept; source evidence id+SHA256; target `ShareMetric`; accession+CIK; exact period; unit+dimensions; basis/caliber/scope; availability/PIT. Reject manually constructed/substituted mappings. **Reject issued shares for outstanding-share inputs.** Require explicit `target_share_basis`. Reconcile share 00:00 vs M2 04:00 under one explicit PIT policy with no silent availability advancement. **D4: NOT IMPLEMENTED.**

## 7. Production boundary
No D3 production caller; D1/D2/Phase C unchanged (hashes match); no Qualification/Router/Telegram/Dashboard wiring; `bridge_sec_evidence` still has no production caller (Financial Evidence production wiring ABSENT); no production SOLVED path authorized.

## 8. Verdict: **ACCEPT**
The T127 correction completely closes the T126 finding: `CommonStockSharesIssued` cannot produce a successful mapping (ok=False, no mapping, no usable metric, `UNSUPPORTED_CONCEPT`), via two independent code-level gates. The other four concepts preserve their taxonomy/metric/basis/period semantics. The allow-list is a correct subset of the authoritative catalog with no expansion. No regressions (5426 passed / 0 failed). No production wiring; D4 still required.

## 9. Final status
- **T127 correction: ACCEPT.**
- **Issued-share false mapping: CLOSED.**
- **Other four concepts: unchanged.**
- **D1/D2/Phase C: unchanged.**
- **D4: NOT IMPLEMENTED.**
- **Financial Evidence production wiring: ABSENT.**
- **Production Qualification / SOLVED: NOT AUTHORIZED.**
- **M5: PROHIBITED.**
- **Production readiness: BLOCKED.**
- **Recommended next task:** authorize D4 (explicit read-side verification function) — not before, since D3 is now accepted.

**Report SHA256:** `d77b51b3c59eed79490d6926041676ce0d53e16f59d43e14b61797754f8feff4`
