# T123 — D3 Genuine Share Mapping Design & Implementation Readiness

Role A. **Design and readiness only** — no source/test/config/CHANGELOG changes. Only this
report + T123_PROGRESS. Rule: **宁可少一只 SOLVED，也不能多一只错误的 SOLVED.**

## 1. Repository integrity

- Branch `agent/t18-a03-m5-phase1a-fix2`; HEAD `fd99f4f` (unchanged). T122 docs present.
- Hashes verified: bridge `06bf8b71`, `share_count_evidence` `b69e123e`, T115 test
  `3b4047ad`, **D2 adapter `d95c0d8f`**, **D2 test `da50fc7b`**, producer `cc834614`,
  composer `4d6d5919`, extractor `eb474a27`, `share_count_engine` (at
  `data/share_count_engine.py`) `ed19a68a`, T66 `c20f994c`, context `b1cdfa67`,
  telegram `e4403721`. All match. (The task lists `analysis/share_count_engine.py`; the
  real path is `data/share_count_engine.py` = `ed19a68a`.)

## 2. Existing M3 architecture (as implemented)

- `MappingDecision` (`data/sec_concept_resolver.py`): `source: ConceptIdentity`, `status:
  MappingStatus` (EXACT/ACCEPTED usable; AMBIGUOUS/REFUSED never), `target_qname`, rule
  evidence, `fingerprint()`. It is a **plain dataclass** (caller-constructible); there is
  no capability/mint on it.
- `ConceptIdentity(qname, taxonomy, namespace, taxonomy_version, source_evidence_id,
  source_sha256, is_extension, ...)` — the raw concept identity.
- M3 composer (`analysis/sec_concept_mapping_composer.py`): `_build_catalog()` builds
  `_CONCEPT_CATALOG` from `_CONCEPT_SPECS` (local → (period_type, balance)) — **us-gaap
  only** (`USGAAP_TAXONOMY`/`USGAAP_NAMESPACE`/`2023`). `compose_observation(fact)` →
  `ComposedObservation` or `ComposedRefusal`: requires a real `FilingFactObservation`,
  catalog lookup (`UNKNOWN_CONCEPT`), unit compatibility, consolidated frame, then builds
  the M3 identity + `MappingDecision`. `_identity_rule(local, metric)` emits an
  **identity** rule (source_qname == target_qname). `_METRIC_CONCEPT_PRIORITY` maps each
  `CanonicalMetric` → ordered us-gaap concepts; every priority must be a subset of
  `ALLOWED_SEC_CONCEPTS` (metric_reconciliation.py:83, `Mapping[CanonicalMetric,
  frozenset]`).
- `CanonicalMetric` (`analysis/metric_reconciliation.py:40`): revenue/operating_income/…
  debt/cash. **No share metric.**
- Qualification M3 gate (`analysis/valuation_qualification.py::qualify_fact`, step 4):
  `mapping_decision.accepted` **and** `_mapping_binds_to_observation(...)` — compares the
  mapping's **source** qname/local to the observation's **concept** local name. It does
  **not** validate the mapping's **target metric**.

## 3. Existing trust boundary (what makes an M3 mapping trustworthy)

- A genuine mapping originates from the **composer** (`compose_observation`), which
  derives the target from `_METRIC_CONCEPT_PRIORITY` (trusted, catalogued). The mapping is
  **not** capability-minted.
- `qualify_fact` re-validates: M2 observation is a real `FilingFactObservation` (genuine
  provenance) + mapping is a real `MappingDecision`, `accepted`, and its **source concept
  binds to the observation's concept**. The **target metric** is trusted only because the
  composer produced it.
- **Gap (existing, not D3-specific):** `qualify_fact` does not verify the mapping's target
  metric, so a **caller-constructed** `MappingDecision` (source = the observation's concept,
  status ACCEPTED, any target) would pass. The production path relies on composer output.

## 4. Are share metrics supported today?

**No.**
- No `CanonicalMetric` share member; no share concept in `_CONCEPT_SPECS`; catalog is
  us-gaap-only (period-end `dei:EntityCommonStockSharesOutstanding` is DEI — unsupported).
- No alias collapse today (there are no share concepts at all). A naive future addition
  with aliases **would** risk collapsing basic/diluted/weighted/period-end — must not.
- M3 cannot represent the three share metrics unambiguously without a share-specific
  catalog + metric.

## 5. Share metric semantic mapping table (proposed D3 catalog)

| Source SEC concept | Taxonomy | Share metric | Basis | Caliber | Scope | Unit | Period type | Ambiguity / refusal |
|---|---|---|---|---|---|---|---|---|
| `EntityCommonStockSharesOutstanding` | dei | SHARES_OUTSTANDING_PERIOD_END | point_in_time_outstanding | `period_end_dei` | issuer-wide (empty dims) / class (dims) | `shares` | instant | refuse if dimensioned but scope declared issuer-wide (and vice-versa) |
| `WeightedAverageNumberOfSharesOutstandingBasic` | us-gaap | WEIGHTED_AVG_SHARES_BASIC | weighted_avg_basic | `weighted_avg_basic` | issuer-wide | `shares` | duration | refuse if period_type != duration; refuse if unit != shares |
| `WeightedAverageNumberOfDilutedSharesOutstanding` | us-gaap | WEIGHTED_AVG_SHARES_DILUTED | weighted_avg_diluted | `weighted_avg_diluted` | issuer-wide | `shares` | duration | refuse if period_type != duration; refuse if unit != shares |

No aliasing between rows: each concept maps to exactly one share metric; basic ≠ diluted ≠
weighted ≠ period-end; period-end can never satisfy a weighted basis (already enforced by
`share_count_evidence._BASIS_TO_CALIBER` + the D1/D2 chain).

## 6. Proposed minimal D3 (smallest safe design)

**A dedicated, isolated share M3 composer** — do **not** extend the financial composer
(`sec_concept_mapping_composer.py`). Rationale: the task warns not to assume the revenue
mapping pattern is safe for shares; the financial composer/catalog/`CanonicalMetric` are
shared and higher-risk.

- New module `analysis/share_mapping_composer.py` (name illustrative):
  `compose_share_mapping(observation, *, share_basis, share_scope) -> ShareMappingResult`.
  - Input: the D2 `FilingFactObservation` + the declared `ShareBasis`/`ShareScope` (from
    the D2 result — `evidence.basis`/`evidence.scope`).
  - Uses a **share-specific catalog** (the 3 concepts above) + a **share-specific metric
    enum** (`ShareMetric`) — does not touch `CanonicalMetric`.
  - Builds a genuine `MappingDecision` (source = `ConceptIdentity` of the observation's
    concept; identity rule source==target; EXACT) **only** when the concept → share metric
    is unambiguous and the unit/period/scope constraints hold.
  - Returns `ShareMappingResult(ok, mapping_decision, share_metric, basis, scope, reasons)`.
  - **Refuses** on: unknown share concept, unit ≠ shares, period_type mismatch, ambiguous
    basic/diluted, period-end vs weighted mismatch (the declared basis must match the
    concept's metric), non-tz availability, missing concept identity.
- No change to the financial composer, `CanonicalMetric`, `ALLOWED_SEC_CONCEPTS`,
  `qualify_fact`, or the D2 adapter.

## 7. Likely files for a future (separately authorized) D3 implementation

- `analysis/share_mapping_composer.py` (new) — the isolated share composer + `ShareMetric`.
- `tests/test_t124_d3_share_mapping_composer.py` (new).
- (Possibly) a small additive `ShareMetric` enum co-located with the composer.
- **Not** `analysis/sec_concept_mapping_composer.py`, `analysis/metric_reconciliation.py`,
  `analysis/valuation_qualification.py`, `analysis/share_evidence_adapter.py`.

## 8. Proposed API / data contract

```
ShareMappingResult(
  ok: bool,
  mapping_decision: Optional[MappingDecision],   # genuine, composer-produced, EXACT
  share_metric: Optional[ShareMetric],           # PERIOD_END / WEIGHTED_BASIC / WEIGHTED_DILUTED
  basis: Optional[str], scope: Optional[str],
  reasons: Tuple[str, ...],
)
```

`mapping_decision.source` = `ConceptIdentity(qname=<concept>, taxonomy=<dei|us-gaap>,
namespace=…, taxonomy_version=…, source_evidence_id=<observation source id>,
source_sha256=<observation source sha>)` — so `qualify_fact`'s `_mapping_binds_to_observation`
will bind (source local name == observation concept).

## 9. Provenance / identity requirements

- The mapping's `ConceptIdentity` must be built **from the observation** (its concept +
  source ids), never from a display label.
- The declared `basis` must match the concept's share metric (period-end ↔ period-end;
  weighted-basic ↔ basic; weighted-diluted ↔ diluted); a mismatch is refused (this is the
  period-end-as-weighted guard).
- The mapping does **not** carry accession/cik binding (it is a concept-level decision);
  the **observation** carries accession/cik/period/dimensions (genuine). `qualify_fact`
  binds source-concept; the value/provenance come from the observation.

## 10. Trust / false-SOLVED analysis

| Potential defect | Existing validation | Status |
|---|---|---|
| Caller-fabricated MappingDecision accepted | `qualify_fact`: real type + accepted + **source-concept bind**; target metric NOT validated | **Existing M3 limitation** — mitigate by composer-only production output (D4 must not accept caller mappings) |
| Reuse across accession | concept-level mapping; accession lives in the observation | Not a corruption (same concept → same metric); no defect |
| Reuse across CIK / share class | concept-level; cik/dimensions live in the observation | Not a corruption; scope from observation |
| Mapping from familiar concept name only | composer maps exact catalog concept → metric | Prevented by exact catalog lookup (no alias) |
| Incorrect unit/dimension accepted | composer checks unit == `shares` + consolidated frame; D2 checks dimensions | Prevented |
| Ambiguous basic/diluted silently accepted | each concept → exactly one metric; mismatch refused | Prevented by design |
| Period-end value used as weighted-avg | distinct concepts + declared-basis match + `_BASIS_TO_CALIBER` | Prevented |
| Stale mapping | concept-level; observation is the trust anchor | Not applicable |
| M3 accepted without verifying originating observation | `qualify_fact` binds source concept to the observation | Prevented |

**Conclusion:** D3 must (a) produce mappings **only** via the isolated composer (never
accept caller-constructed mappings), and (b) refuse any concept/basis/unit/period/scope
mismatch. Under those constraints, D3 introduces **no new false-trust path**; the one
residual gap (target-metric not re-validated by `qualify_fact`) is pre-existing and is not
widened.

## 11. Mutation / test plan (future D3)

- Positive: each of the 3 concepts → correct `ShareMetric` + EXACT `MappingDecision` whose
  source binds to the observation.
- Negative: unknown share concept refused; unit≠shares refused; period_type mismatch
  refused; declared basis ≠ concept metric refused (period-end-as-weighted); dimensioned
  period-end with issuer-wide scope refused; missing concept identity refused.
- Mutation: skip the source-concept bind → `qualify_fact` would accept a cross-concept
  mapping (proves the bind is necessary); swap the concept→metric rule → basic↔diluted
  caught; drop the declared-basis match → period-end-as-weighted caught.

## 12. D4 forward constraints (recorded, not implemented)

1. `build_qualification_context` must pass `target_share_basis` **explicitly** (never rely
   on the `"ttm"` default).
2. Share availability (next-UTC-day 00:00) and the M2 `FilingFactObservation` conservative
   floor (04:00) must be reconciled under **one explicit PIT policy**.
3. D4 must **not** silently advance share availability.
4. D4 must **not** use a fabricated M3 mapping (composer output only).
5. D4 must preserve the D1/D2 provenance chain (observation → mapping → context).

## 13. Financial Evidence blocker (unchanged)

`bridge_sec_evidence` still has **no production caller** (no production `SecIngestionResult`
for revenue/FCF). M3 share mapping **can** be implemented independently of that wiring
(it is a concept→metric decision over a single share observation), but a **positive
qualification** remains impossible without revenue/FCF facts. D3 does **not** claim
production qualification is achievable.

## 14. Implementation readiness verdict

**D3: DESIGN COMPLETE / NOT IMPLEMENTED — READY for separately authorized implementation.**

Smallest safe path: an **isolated share M3 composer** producing genuine, identity-based
`MappingDecision`s for the three share concepts, with a share-specific metric enum, no
change to the financial composer / `CanonicalMetric` / `qualify_fact` / D2 adapter.

## Status

- D1: FINAL ACCEPTED. D2: FINAL ACCEPTED (T122).
- **D3: DESIGN COMPLETE / NOT IMPLEMENTED.** D3 independent review: PENDING.
- D4–D6: NOT AUTHORIZED.
- Financial Evidence production wiring: ABSENT (unchanged).
- Qualification Builder / Router / Telegram / Dashboard: NOT AUTHORIZED.
- Production SOLVED: NOT AUTHORIZED. M5: PROHIBITED. Production readiness: BLOCKED.
