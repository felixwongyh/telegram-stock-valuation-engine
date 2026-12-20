# T106 — Role A: Phase B — Genuine SEC Share Observation Composition

Composition-only Phase B. Baseline `agent/t18-a03-m5-phase1a-fix2` @ `fd99f4f`
(unchanged before/after). Governing rule: **宁可少一只 SOLVED，也不能多一只错误的 SOLVED。**

## 1. Baseline & hashes

HEAD `fd99f4f`. Unchanged: `data/filing_share_extractor.py` `06fe77bf…`,
`analysis/share_count_evidence.py` `994cd1e6…`, `data/share_count_engine.py`
`ed19a68a…`, `analysis/sec_concept_mapping_composer.py` `cfb4784e…`,
`analysis/metric_reconciliation.py` `c6a9a63f…`, `analysis/evidence_context_builder.py`
`b1cdfa67…`, `telegram_bot/telegram_bot.py` `e4403721…`. No commit/push/merge/PR/
deploy; no cache.

## 2. Existing contracts inspected

`FilingShareFact` / `FilingInstanceIdentity` (filing_share_extractor), `ShareCaliber`
(share_count_selector), `ShareFact` / `canonical_dimensions` / `parse_dimensions` /
`DimensionKind` / `_CONCEPT_CALIBER` (share_count_engine), `CanonicalMetric`
(metric_reconciliation — **no share metric**), `ComposedObservation` /
`compose_observation` (sec_concept_mapping_composer — financial metrics only),
`SecProvenance` / `availability_for` / `FilingAvailabilityPolicy` (filing_facts),
`_RAW_SHARE_UNITS` (share_count_evidence). `CanonicalMetric` has no shares metric and
`ComposedObservation` requires `CanonicalMetric`+`FilingFactObservation`+`MappingDecision`,
so a **minimal explicit intermediate type** (allowed by §3.6) is used rather than a
lossy mapping.

## 3. Composer interface & design

New focused module `analysis/share_observation_composer.py` (does not enlarge the
oversized `sec_concept_mapping_composer.py`):

- `ShareMetric` (period_end / weighted_avg_basic / weighted_avg_diluted — **distinct
  per caliber**, never one generic "shares").
- `ShareObservationScope` (issuer_wide / class_specific).
- `ComposedShareObservation` (frozen) — the **unqualified** intermediate: metric,
  value, unit, caliber, scope, dimensions, period_end/start/type, availability,
  cik, accession, form, instance_url, payload_sha256, concept, target_share_class,
  `qualified=False`.
- `ShareCompositionRejection` / `ShareCompositionResult` (always `qualified=False`).
- `compose_share_observations(facts, *, cutoff, target_cik=None) -> ShareCompositionResult`.

`_CONCEPT_SHARE_METRIC` maps only the five common share concepts
(`EntityCommonStockSharesOutstanding`, `CommonStockSharesOutstanding`,
`CommonStockSharesIssued`, `WeightedAverageNumberOfSharesOutstandingBasic`,
`WeightedAverageNumberOfDilutedSharesOutstanding`); treasury/preferred/unknown are
refused (`UNSUPPORTED_CONCEPT`), never coerced.

## 4. Source identity handling

Identity is read **only** from `FilingShareFact.identity` (never `as_dict()`, never
`_raw_bytes`/`_identities`, never list position / ticker / global state). Validated:
- `identity` present and a `FilingInstanceIdentity` (`MISSING_IDENTITY`/`INVALID_IDENTITY`);
- CIK digits + equals `target_cik` if given (`INVALID_CIK`/`CIK_MISMATCH`);
- accession (dash-normalised) equals `fact.accession_number` (`MISSING_ACCESSION`/`ACCESSION_MISMATCH`);
- form equals `fact.filing_form` (`MISSING_FORM`/`FORM_MISMATCH`);
- period equals `fact.period_end` ISO (`MISSING_PERIOD`/`PERIOD_MISMATCH`);
- payload digest is 64-hex (`INVALID_PAYLOAD_DIGEST`);
- `_url_identifies(instance_url, cik, accession)` — https + `www.sec.gov` +
  `/edgar/data/{cik}/{acc}/` (`INVALID_INSTANCE_URL`). Companyfacts URLs and
  fabricated hosts are refused.

## 5. Metric / caliber / dimension semantics

- Caliber is derived from the concept (`_CONCEPT_SHARE_METRIC`), consistent with the
  engine's `_CONCEPT_CALIBER` (asserted in `TestEngineCaliberUnchanged`).
- `period_type` must match the caliber's expected type (`CALIBER_PERIOD_MISMATCH`) —
  a weighted-average concept with `instant` period is refused.
- Unit must be a share unit (`_RAW_SHARE_UNITS`), non-empty (`MISSING_UNIT`/`UNIT_INCOMPATIBLE`).
- Value must be finite and `> 0` (`INVALID_VALUE`).
- Dimensions go through `canonical_dimensions` → `parse_dimensions` (the T93/T95/T97
  trust gate): `MISSING`→`MISSING_DIMENSIONS`; `LEGACY_OPAQUE`/`INVALID`→`UNTRUSTED_DIMENSIONS`;
  `EMPTY_STRUCTURED`→issuer-wide; `STRUCTURED`+class axis→class-specific (member
  preserved as `target_share_class`); `STRUCTURED` without a class axis→`NON_CLASS_DIMENSION`.
  Class-specific counts are never summed into issuer-wide shares.

## 6. PIT availability & cutoff

Availability is derived from the filing date via the existing conservative
`availability_for(filing_date)` (`CONSERVATIVE_NEXT_UTC_DAY` = end of filing day in
US Eastern → never precedes true publication; never period end; never "now"/ingestion
date). A missing/unparseable filing date → `MISSING_AVAILABILITY`; an unestablishable
instant → `INVALID_AVAILABILITY`. A naive/missing `cutoff` refuses every fact
(`CUTOFF_INVALID`); a filing whose availability is after the cutoff is refused
(`NOT_AVAILABLE_AT_CUTOFF`) — no backdating. Identical facts are deduped; a group with
distinct values is refused (`CONFLICTING_VALUES`), never silently picked.

## 7. Test coverage

`tests/test_t106_share_observation_composer.py` (29):
- **Positive (7):** period-end DEI issuer-wide; weighted-avg basic; weighted-avg
  diluted; empty structured dims; class-specific dims preserved; multiple filings
  with distinct identities; composition at a cutoff after availability.
- **Negative (21):** missing identity; CIK mismatch; accession mismatch; form
  mismatch; period mismatch; invalid digest; invalid instance URL; missing
  availability; naive cutoff; published-after-cutoff; legacy dims; malformed dims;
  missing dims; non-class dims; weighted-avg-as-period-end; unsupported concept;
  duplicate dedupe; conflicting values; cross-filing identity substitution;
  companyfacts identity substituted; fake identity URL bypass.
- **Regression (1):** engine `_CONCEPT_CALIBER` unchanged and consistent with the
  composer's supported concepts.

## 8. Mutation results (all caught, restored)

| ID | Mutation | Target test | Result |
|---|---|---|---|
| M1 | remove identity requirement | `test_missing_identity` | **1 failed** |
| M2 | ignore accession mismatch | `test_accession_mismatch` | **1 failed** |
| M3 | ignore availability cutoff | `test_filing_published_after_cutoff` | **1 failed** |
| M4 | accept legacy/malformed dims | `test_legacy_dimensions` | **1 failed** |
| M5 | merge different share calibers | `test_weighted_avg_basic` | **1 failed** |
| M6 | treat weighted-avg as period-end | `test_weighted_avg_as_period_end` | **1 failed** |
| M7 | skip companyfacts/filing-instance URL check | `test_companyfacts_identity_substituted` | **1 failed** |
| M8 | accept non-class dimension | `test_non_class_dimension_rejected` | **1 failed** |
| M9 | ignore conflicting values | `test_conflicting_values_rejected` | **1 failed** |

All mutations restored; `analysis/share_observation_composer.py` verified equal to the
final `edc838ae…` after the run.

## 9. Regression & Ruff

Focused (T106 + T100/T102/T104 + T93/T95/T97 + T88/T86/T82/T84): **252 passed**.
Full partitioned run:
- Top-level: **3439 passed / 21 skipped**
- Stress (excl t10): **165 passed / 1 skipped**
- Stress t10: **18 passed**
  (Stress partition total: **183 passed / 1 skipped** = 165 excluding the t10 mutation suite + 18 t10. T107 N-2: the earlier "165 + 18" phrasing was ambiguous — the two numbers are the *same* partition, not two separate totals.)
- Audit: **1673 passed / 3 skipped**
- **Total: 5295 passed / 25 skipped / 0 failed** (5266 + 29).

Ruff (`E4,E7,E9,F`) on both changed files → **All checks passed.**

## 10. Files changed

- `analysis/share_observation_composer.py` (`edc838ae…`) — new composer.
- `tests/test_t106_share_observation_composer.py` (`3f3a78a5…`) — new tests.

## 11. No provenance / no production caller

- No `ShareFactProvenance` minted; `ComposedShareObservation.qualified` is always
  `False`; no `_mint`/`_trusted_provenance` change; no `_EvidenceProvenance`/
  `_composition_digest` change.
- `compose_share_observations` has **no production caller** (grep of
  `telegram_bot/`, `main.py`, `data/`, `models/`, `reporting/`, `simulation/`,
  `forecasts/`, `valuation/` → none). `telegram_bot.py` / `build_qualification_context`
  / `ingest_sec_evidence` / `build_share_count_evidence` / SOLVED gates unchanged.

## 12. Remaining limitations

- Phase B composition only: observations are unqualified and not consumed by any
  qualification/SOLVED path.
- `ComposedShareObservation` is a Phase-B intermediate; it is not
  `ShareFactProvenance` and must not be treated as qualification authority.
- Ticker is not carried on the fact; CIK is the identity anchor (the composer does
  not use ticker lookup).
- Class-specific shares are preserved as distinct observations; aggregating classes
  into issuer-wide shares is intentionally out of scope (would require a complete,
  non-overlapping class-coverage contract).

## Final status (unchanged)

- Phase B composition: **IMPLEMENTED (composition only, unqualified)**.
- Genuine SEC ShareFact producer: **NOT AVAILABLE**
- Genuine positive SEC ShareFact qualification path: **NOT AVAILABLE**
- ShareFact provenance: **NOT MINTED**
- Live qualification wiring: **NOT AUTHORIZED**
- Production readiness: **BLOCKED**
- M5: **PROHIBITED**
