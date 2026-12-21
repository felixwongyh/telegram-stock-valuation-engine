# T125 — D3 Share Mapping Composer (Implementation)

Role A. Owner-authorized D3. Isolated composer; no production wiring. Rule:
**宁可少一只 SOLVED，也不能多一只错误的 SOLVED.**

## Baseline / integrity

- Branch `agent/t18-a03-m5-phase1a-fix2`; HEAD `fd99f4f` (unchanged).
- Protected hashes verified before/after (unchanged): bridge `06bf8b71`,
  `share_count_evidence` `b69e123e`, T115 test `3b4047ad`, D2 adapter `d95c0d8f`,
  D2 test `da50fc7b`, producer `cc834614`, composer `4d6d5919`, extractor `eb474a27`,
  context `b1cdfa67`, telegram `e4403721`.

## Changed files (only these two)

- `analysis/share_mapping_composer.py` — **new** (`df02e9f5`).
- `tests/test_t125_d3_share_mapping_composer.py` — **new** (`10300ce5`).
- No other source/test/config modified. No CHANGELOG change. No production wiring.

## Implementation summary

`compose_share_mapping(observation, share_basis, share_scope) -> ShareMappingResult`

- Input: a share `FilingFactObservation` (D2 output) + **explicit** `ShareBasis` and
  `ShareScope` (never inferred/defaulted).
- Output: `ShareMappingResult(ok, mapping_decision, share_metric, basis, scope, reasons)`.

Checks (fail-closed, in order):
1. Real `FilingFactObservation` (`OBSERVATION_INVALID`).
2. `share_basis` is a `ShareBasis` (`BASIS_REQUIRED`); `share_scope` is a `ShareScope`
   (`SCOPE_REQUIRED`).
3. Concept → `(caliber, ShareMetric, period_type)` via the existing `_CONCEPT_SHARE_METRIC`
   (`UNSUPPORTED_CONCEPT`).
4. Declared basis ↔ concept caliber via `_BASIS_TO_CALIBER` (`BASIS_MISMATCH`) — period-end
   never satisfies a weighted basis; basic ≠ diluted.
5. Instant vs duration (`period_start` presence) matches the concept (`PERIOD_TYPE_MISMATCH`).
6. Unit ∈ raw share units (`UNIT_INCOMPATIBLE`); value finite > 0 (`VALUE_INVALID`).
7. Scope ↔ dimensional context (`SCOPE_MISMATCH`).
8. Concept → taxonomy (dei / us-gaap) + namespace; a present-but-conflicting observation
   taxonomy is refused (`TAXONOMY_MISMATCH`).
9. `ConceptIdentity` built from the observation (concept + `source_evidence_id` +
   `source_sha256`); `identity.issues()` empty (`IDENTITY_INVALID:*`).

Produces a genuine, **structural** `MappingDecision` (source `ConceptIdentity` = the
observation's concept/taxonomy/namespace/source ids; identity rule; `MappingStatus.EXACT`).
It does **not** mint provenance, is **not** a trusted capability, and is **not** wired into
Qualification / Router / Telegram / Dashboard / SOLVED.

## A1 — reuse `ShareMetric` (PASS)

`ShareMetric` is imported from `analysis.share_observation_composer` (only definition in
the repo); `_CONCEPT_SHARE_METRIC` is reused. No duplicate enum / parallel definition.

## Share metric semantics preserved

| Concept | Taxonomy | ShareMetric | Basis | Period |
|---|---|---|---|---|
| `EntityCommonStockSharesOutstanding` | dei | SHARES_OUTSTANDING_PERIOD_END | point_in_time_outstanding | instant |
| `WeightedAverageNumberOfSharesOutstandingBasic` | us-gaap | WEIGHTED_AVG_SHARES_BASIC | weighted_avg_basic | duration |
| `WeightedAverageNumberOfDilutedSharesOutstanding` | us-gaap | WEIGHTED_AVG_SHARES_DILUTED | weighted_avg_diluted | duration |

(`_CONCEPT_SHARE_METRIC` also carries two period-end variants — `CommonStockSharesOutstanding`,
`CommonStockSharesIssued` — all mapping to PERIOD_END; a superset, still distinct.)

## D4 verification boundary — REQUIRED, NOT IMPLEMENTED

A `MappingDecision` is a plain dataclass, not a capability. **D4 MUST independently verify
the mapping against the original observation** via a narrow read-side function re-binding:
source concept (local + taxonomy/namespace), `source_evidence_id` + `source_sha256`, target
`ShareMetric`, accession, CIK, period (period_end/period_start/instant-vs-duration), unit,
dimensions, basis, caliber, scope, and availability/PIT. D3 does **not** implement or weaken
this boundary.

## Tests

- D3 (`test_t125_d3_share_mapping_composer.py`): **28 passed** — positive (3 metrics
  distinct, DEI vs us-gaap, instant/duration, class scope), negative (explicit basis/scope,
  invalid observation, unsupported concept, period-end-as-weighted, basic-as-diluted, period
  type, unit, value NaN/inf/0/neg, scope↔dimensions, missing/malformed source identity,
  taxonomy mismatch), no-trust claim, and mutation (neutering `_BASIS_TO_CALIBER` lets
  period-end-as-weighted through; relabeling the basic concept is caught).
- D1+D2+Phase C+T93+T66 (`t125/t121/t115/t108/t110/t112/t106/t93/t95/t97/t64`): **260 passed**.
- Qualification regression (`t23/t25/t27/t29/t37/t39/t41/t70/t78`): **214 passed**.
- Full suite (partitioned): top-level **3567 / 21**, stress **183 / 1** (165 + 18),
  audit **1673 / 3** → **5423 passed / 25 skipped / 0 failed** (baseline 5395 + 28 D3).
- Ruff `E4,E7,E9,F` on the two files: **All checks passed.**

## Remaining limitations

- The mapping is structural; the D4 read-side verification (A2) is required before any
  qualification use and is **not** implemented here.
- Supports the 5 `_CONCEPT_SHARE_METRIC` concepts (3 primary + 2 period-end variants).
- No production wiring (by design). Financial Evidence ingestion (`bridge_sec_evidence`) is
  still unwired → a positive qualification remains impossible; D3 does not claim otherwise.

## Recommended next step (Role B)

Independently review this D3 composer: confirm A1 reuse, the three distinct share metrics,
instant/duration and basis/scope guards, no provenance minting / no trust claim, isolation
from the financial composer, and that the D4 verification contract is documented (not
implemented). Then authorize D4 (which must implement the explicit read-side verification).

## Final status

- **D3 implementation: COMPLETE.**
- **A1: PASS** (reuses `ShareMetric`; no duplicate enum).
- **D4 verification: REQUIRED, NOT IMPLEMENTED.**
- D1/D2/Phase C: **unchanged** (protected hashes identical).
- Financial Evidence production wiring: **absent** (unchanged).
- Production Qualification / SOLVED: **NOT AUTHORIZED.**
- M5: **PROHIBITED.**
- No commit/push/merge/PR/deploy.
