# T126 — Role B Independent Audit: T125 D3 Share Mapping Composer

**Role:** Independent reviewer (Role B). Read-only. No source/test/config/CHANGELOG changes.
**Governing rule:** 宁可少一只 SOLVED，也不能多一只错误的 SOLVED.

---

## 1. Repository integrity

- Branch `agent/t18-a03-m5-phase1a-fix2`; **HEAD `fd99f4f`**.
- T125 new files **match**: `analysis/share_mapping_composer.py` `df02e9f5…`; `tests/test_t125_d3_share_mapping_composer.py` `10300ce5…`.
- T125 added **only** those two files (`??`). Protected baseline **intact**: D1 bridge `06bf8b71…`, D2 adapter `d95c0d8f…`, D1 Evidence `b69e123e…`, share observation composer `4d6d5919…`, `sec_concept_resolver` `0a9fbdf8…`, producer `cc834614…`, extractor `eb474a27…`, engine `ed19a68a…`, evidence-context-builder `b1cdfa67…`. No destructive git; no commit/push.

## 2. A1 — ShareMetric reuse: **PASS**
The composer imports `ShareMetric` **and** `_CONCEPT_SHARE_METRIC` from `analysis.share_observation_composer` (`share_mapping_composer.py:40`); no duplicate/parallel enum; no circular import (composer imports `share_count_evidence`, `share_observation_composer`, `data.filing_facts`, `data.sec_concept_resolver`, `data.share_count_engine`). The three primary metrics retain distinct semantics.

## 3. Five-concept semantic review
| Concept | Taxonomy | Metric | Period type | Verified |
|---|---|---|---|---|
| EntityCommonStockSharesOutstanding | dei | SHARES_OUTSTANDING_PERIOD_END | instant | ✓ |
| CommonStockSharesOutstanding | us-gaap | SHARES_OUTSTANDING_PERIOD_END | instant | ✓ |
| CommonStockSharesIssued | us-gaap | SHARES_OUTSTANDING_PERIOD_END | instant | **⚠ semantic (see §4)** |
| WeightedAverageNumberOfSharesOutstandingBasic | us-gaap | WEIGHTED_AVG_SHARES_BASIC | duration | ✓ |
| WeightedAverageNumberOfDilutedSharesOutstanding | us-gaap | WEIGHTED_AVG_SHARES_DILUTED | duration | ✓ |

Enforced fail-closed (probes): period-end-as-weighted → `BASIS_MISMATCH`; basic↔diluted swap → `BASIS_MISMATCH`; unsupported concept → `UNSUPPORTED_CONCEPT`; instant/duration mismatch → `PERIOD_TYPE_MISMATCH`; bad unit → `UNIT_INCOMPATIBLE`; non-finite/negative value → `VALUE_INVALID`; scope↔dimensions mismatch → `SCOPE_MISMATCH`; missing/blank `source_evidence_id` or malformed/missing `source_sha256` → `IDENTITY_INVALID:MAPPING_PROVENANCE_INVALID` (via `ConceptIdentity.issues()`). All 14 mutations rejected for the intended reason.

## 4. Required amendment T125-1 (issued ≠ outstanding)
`CommonStockSharesIssued` (shares **issued**) is accepted by the composer as `SHARES_OUTSTANDING_PERIOD_END` (`ok=True`; probe-confirmed). Issued ≥ outstanding (issued includes treasury), so treating issued as outstanding overstates the share count — a genuine valuation impact. The **authoritative** period-end catalog `_SHARE_BASIS_CONCEPTS` (`evidence_context_builder.py:493`) deliberately **excludes** `CommonStockSharesIssued`, so the composer is more permissive than the authoritative set (the extra concept is inherited from `_CONCEPT_SHARE_METRIC`, but T125 also re-declares it in `_CONCEPT_TAXONOMY`). This is the only "additional period-end variant" that introduces ambiguity.
**Smallest correction:** refuse `CommonStockSharesIssued` in the share composer (align with `_SHARE_BASIS_CONCEPTS`), or map it to a distinct metric (e.g. `SHARES_ISSUED_PERIOD_END`) — and D4 must reject `period_end_issued` for an outstanding-share input. (No false-trust path; the value is a genuine share count of the wrong basis.)

## 5. Identity / provenance boundary
- The composer derives `ConceptIdentity.source` from the **observation's** `source_evidence_id`/`source_sha256` (not a display label) and validates them (sha256 format, non-blank) via `ConceptIdentity.issues()`.
- D3 does **not** mint provenance, does **not** claim `MappingDecision` is a capability, and `accepted=True` alone establishes no trust: a hand-constructed `MappingDecision` is a valid dataclass with `accepted=True` (probe-confirmed) — so D4 must re-verify. The composer docstring states this explicitly.
- Fields D3 binds: source concept (local+taxonomy), source_evidence_id/sha256, target metric, period type, unit, dimensions↔scope, basis↔caliber. Fields **D4 must independently rebind**: accession, CIK, exact period_end/period_start, availability/PIT, and confirmation that the mapping belongs to the *original* observation (the composer does not carry accession/CIK).

## 6. Mutation results (isolated monkeypatch/probe, no repo edits)
Basis/caliber, scope/dimensions, instant/duration, unit, non-finite/negative value, unsupported concept, missing/malformed source evidence — all **rejected by D3**. Structurally **permitted, must be caught by D4**: source-evidence-id/sha swap (D3 copies them, does not re-bind to the observation), accession/CIK mismatch, period drift, availability/PIT, and a caller-constructed/substituted `MappingDecision`. No plausible false-trust route originates in D3 itself (it produces a concept-level mapping, not a qualified input).

## 7. Independent test results
- Focused D3: **28 passed**. D3+D2+D1+Phase C+T93/T66: **193 passed**. Ruff `E4,E7,E9,F` clean on both T125 files.
- Full suite: `[a-m]` 772/19; `[n-z]` 2795/2 (=3567 top-level, +28 for D3); stress 183/1; audit 1673/3 → **5423 passed / 25 skipped / 0 failed**.

## 8. D4 mandatory requirements (recorded, not implemented)
D4 must implement an explicit narrow read-side verification that re-binds a `MappingDecision` to the **original observation**: source concept (local+taxonomy/namespace), `source_evidence_id`+`source_sha256`, target `ShareMetric`, accession+CIK, period (period_end/period_start/instant-vs-duration), unit, dimensions, share basis, caliber, scope, availability/PIT. D4 must not trust a `MappingDecision` merely for correct type or `accepted=True`. D4 must reconcile share availability (00:00) vs M2 floor (04:00) under one explicit PIT policy with **no silent advancement**. **D4 verification: REQUIRED / NOT IMPLEMENTED.**

## 9. Production boundary
No production caller of `share_mapping_composer`/`compose_share_mapping` (module only). D1/D2/Phase C unchanged (hashes match). No Qualification/Router/Telegram/Dashboard integration; no production SOLVED path. Revenue/FCF production Evidence (`bridge_sec_evidence`) still has **no production caller** — a separate blocker; D3 cannot make positive Qualification achievable.

## 10. Verdict: **ACCEPT WITH REQUIRED AMENDMENTS**
The D3 composer correctly implements the T124-approved isolated structural design: A1 PASS; genuine `MappingDecision` derived from the observation; all primary share semantics distinct; fail-closed on all tested mutations; no minting/capability claim; no production wiring; honest D4 deferral. **Required amendment T125-1** (issued ≠ outstanding) is bounded and must be resolved (refuse `CommonStockSharesIssued` or give it a distinct metric; D4 rejects `period_end_issued` for outstanding inputs) before D4 builds on this catalog.

## 11. Final status
- **D3: ACCEPT WITH REQUIRED AMENDMENTS** (T125-1).
- **A1: PASS.**
- **D4 verification: REQUIRED / NOT IMPLEMENTED.**
- **D1/D2/Phase C: unchanged** (hashes match).
- **Financial Evidence production wiring: ABSENT.**
- **Production Qualification / SOLVED: NOT AUTHORIZED.**
- **M5: PROHIBITED.**
- **Recommended next owner action:** authorize a bounded T125-1 correction (align `CommonStockSharesIssued` with the authoritative period-end catalog) before authorizing D4.

No source, tests, config, or CHANGELOG modified; nothing committed.

**Report SHA256:** `00d6cf299ec52534c7664217761a756e52fd21d12dea9761cec8979b1fadd652`
