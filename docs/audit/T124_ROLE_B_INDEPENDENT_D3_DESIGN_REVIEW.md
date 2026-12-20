# T124 — Role B Independent Audit: T123 D3 Share Mapping Design

**Role:** Independent architecture / financial-data correctness auditor (Role B). Read-only. No source/test/config/CHANGELOG changes.
**Governing rule:** 宁可少一只 SOLVED，也不能多一只错误的 SOLVED.

---

## 1. Repository integrity

- Branch `agent/t18-a03-m5-phase1a-fix2`; **HEAD `fd99f4f`**.
- Protected hashes **match**: D1 bridge `06bf8b71…`, D2 adapter `d95c0d8f…`, D2 test `da50fc7b…`, D1 Evidence `b69e123e…`, T115 test `3b4047ad…`, Phase C producer `cc834614…`, composer `4d6d5919…`, extractor `eb474a27…`, engine `ed19a68a…`, SEC ingestion `c20f994c…`, evidence-context-builder `b1cdfa67…`, telegram `e4403721…`. T123 docs present. T123 is design-only (no implementation). No destructive git; no commit/push.

## 2. M3 architecture — independently verified

- **`MappingDecision`** (`data/sec_concept_resolver.py:1341`) is a plain `@dataclass` (`source: ConceptIdentity`, `status`, `target_qname`, …); `accepted` = status ∈ {EXACT, ACCEPTED}. Directly constructible — **no capability/mint**. CONFIRMED.
- **`ConceptIdentity`** (`:774`) is frozen + snapshot-validated (`__post_init__` freezes qname/namespace/taxonomy/source_evidence_id/source_sha256/prefix_bindings). Constructible but immutable; carries the source provenance (`source_evidence_id`/`source_sha256`).
- **`qualify_fact`** (`analysis/valuation_qualification.py:202`) step 4 checks: mapping is a real `MappingDecision` (isinstance), `mapping_decision.accepted`, and `_mapping_binds_to_observation(...)` — which compares the mapping's **source** local name to the observation's concept. It does **not** verify the **target metric** (`target_qname`) nor the `source_evidence_id`/`source_sha256`. CONFIRMED (T123's claim).
- **Catalog**: `ALLOWED_SEC_CONCEPTS` (`metric_reconciliation.py:83`) / `CanonicalMetric` are **US-GAAP, no share metric**. The namespace table (`:397-399`) supports **both** `us-gaap` and `dei`. CONFIRMED.
- **Share metrics already distinguished** by the share pipeline: `ShareMetric` enum (`share_observation_composer.py:59-62`) + `_SHARE_BASIS_CONCEPTS` (`evidence_context_builder.py:493-507`): period-end `dei:EntityCommonStockSharesOutstanding` (period_end_dei/instant), basic `us-gaap:WeightedAverageNumberOfSharesOutstandingBasic` (weighted_avg_basic/duration), diluted `us-gaap:WeightedAverageNumberOfDilutedSharesOutstanding` (weighted_avg_diluted/duration). DEI is supported at the namespace+concept level; only the **valuation `CanonicalMetric`** lacks a share metric.

Existing vs future-introduced: the **target-metric gap in `qualify_fact` is pre-existing**, not introduced by D3.

## 3. Share metric concept table

| Metric | Taxonomy | Concept (local) | Unit | Basis | Caliber | Scope | Dimensional | Period type |
|---|---|---|---|---|---|---|---|---|
| SHARES_OUTSTANDING_PERIOD_END | dei | EntityCommonStockSharesOutstanding | shares | period-end | period_end_dei | issuer-wide (empty) / class (dims) | class axis → class-scope only | instant |
| WEIGHTED_AVG_SHARES_BASIC | us-gaap | WeightedAverageNumberOfSharesOutstandingBasic | shares | weighted-basic | weighted_avg_basic | issuer-wide | none | duration |
| WEIGHTED_AVG_SHARES_DILUTED | us-gaap | WeightedAverageNumberOfDilutedSharesOutstanding | shares | weighted-diluted | weighted_avg_diluted | issuer-wide | none | duration |

Ambiguity: a dimensioned period-end fact must be class-scope (refuse issuer-wide and vice-versa); weighted basic vs diluted are distinct concepts (never aliased).

## 4. D3 design verdict

The isolated-composer design (`analysis/share_mapping_composer.py`, `compose_share_mapping(observation, share_basis, share_scope)` → `ShareMappingResult`) is the **smallest safe** shape: it builds a genuine `MappingDecision` whose `ConceptIdentity.source` is derived from the observation (concept + source ids), does not touch `CanonicalMetric`/the financial composer/`qualify_fact`/D2, and requires explicit `share_basis`/`share_scope`. All three share semantics are representable distinctly; DEI is correctly scoped to the period-end concept; the result preserves observation identity without minting SEC provenance. **Sound.**

## 5. MappingDecision trust boundary (critical)

`MappingDecision` is not a capability. `qualify_fact`'s source-concept bind is insufficient for D4 (it ignores `target_qname` and the source `source_evidence_id`/`source_sha256`). D4 must add a **narrow, deterministic share-specific verification** re-binding the mapping to the **original observation**:
- mapping `source.qname` == observation concept (local + taxonomy);
- mapping `source.source_evidence_id`/`source_sha256` == observation provenance (accession/instance URL/payload digest);
- mapping `target_qname`/`share_metric` == the intended share metric;
- observation accession / cik / period / unit / dimensions;
- share basis / caliber / scope (period-end ≠ weighted; basic ≠ diluted);
- availability / PIT.

Reuse the existing identity machinery (`ConceptIdentity` snapshot + `concept_identity_from_observation` fail-closed builder + `binding_evidence()`), not a new generic security framework.

## 6. Required amendments (smallest exact design changes)

- **A1 — Reuse the existing `ShareMetric`.** `ShareMetric` (`share_observation_composer.ShareMetric`) already exists with the three members; D3 must reuse/add-additively, not duplicate a new enum.
- **A2 — Make the D4 verification explicit.** Replace the convention "composer output only" with a concrete verification function that performs the §5 binds (source concept + source evidence id/sha256 + target metric + accession/cik/period/unit/dimensions/basis/caliber/scope/availability). The existing `_mapping_binds_to_observation` (source-concept local name only) is not sufficient for a cross-filing/substituted mapping.

Both are bounded; neither weakens a trust boundary nor widens the pre-existing target-metric gap.

## 7. D4 forward constraints (independently verified, preserved)
1. `build_qualification_context` must pass `target_share_basis` **explicitly** — the current default is `"ttm"` (verified at `evidence_context_builder.py:1644+`).
2. Share availability (next-UTC-day 00:00) vs M2 conservative floor (04:00) must be reconciled under one explicit PIT policy — **no silent timestamp advancement**.
3. D4 must validate the mapping against the original observation (A2) and preserve the D1/D2 provenance chain.
4. A narrow verification function suffices; no new accepted-result capability type is strictly required.

## 8. Mutation test plan (future D3/D4)
Genuine mapping accepted for its observation; copied to another accession → reject; copied to another CIK → reject; period-end mapping on a weighted observation → reject; basic↔diluted swap → reject; wrong unit/dimensions/target-metric → reject; caller-constructed accepted `MappingDecision` → reject at D4; same concept but different filing identity → reject; same value but different provenance identity → reject.

## 9. Financial Evidence blocker
`bridge_sec_evidence` still has **no production caller** (T120 confirmed). Revenue/FCF production Evidence remains a separate prerequisite; D3 share mapping alone cannot make a positive Qualification achievable (it is a concept→metric decision over a single share observation).

## 10. Verdict: **ACCEPT WITH REQUIRED AMENDMENTS**

The D3 isolated-composer design is sufficient and introduces no new false-trust path; all three share semantics are distinctly representable; DEI is correctly scoped; the API preserves observation identity; the MappingDecision limitation is acknowledged. Amendments A1 (reuse `ShareMetric`) and A2 (explicit D4 verification function: source-evidence + target-metric bind) are required before D4, and are bounded.

## 11. Final status
- **D1: FINAL ACCEPTED.**
- **D2: FINAL ACCEPTED.**
- **D3: DESIGN ACCEPTED WITH AMENDMENTS** (A1 reuse ShareMetric; A2 explicit D4 verification).
- **D3 implementation: NOT AUTHORIZED.**
- **D4–D6: NOT AUTHORIZED.**
- **Financial Evidence production wiring: ABSENT.**
- **Qualification Builder / Router / Telegram / Dashboard: NOT AUTHORIZED.**
- **Production SOLVED: NOT AUTHORIZED.**
- **M5: PROHIBITED.**
- **Production readiness: BLOCKED.**

No source, tests, config, or CHANGELOG modified; nothing committed. Await separate owner authorization before D3 implementation.

**Report SHA256:** `423d839a7ee4534faabe021817394a07398717274c4fffdd401e7eaf9c19136d`
