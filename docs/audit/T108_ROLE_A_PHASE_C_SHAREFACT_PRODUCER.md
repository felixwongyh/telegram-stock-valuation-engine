# T108 — Role A: Phase C — Genuine SEC ShareFact Construction & Provenance Minting

Phase C producer implementation. Baseline `agent/t18-a03-m5-phase1a-fix2` @
`fd99f4f` (unchanged before/after). Governing rule: **宁可少一只 SOLVED，也不能多一只错误的 SOLVED。**

## 1. Repository integrity & hashes

HEAD `fd99f4f`; branch `agent/t18-a03-m5-phase1a-fix2`. Trust-boundary files
**byte-identical**: `data/filing_share_extractor.py` `06fe77bf…`,
`analysis/share_count_evidence.py` `994cd1e6…`, `data/share_count_engine.py`
`ed19a68a…`, `analysis/sec_evidence_ingestion.py` `c20f994c…`,
`analysis/sec_concept_mapping_composer.py` `cfb4784e…`,
`analysis/evidence_context_builder.py` `b1cdfa67…`, `telegram_bot/telegram_bot.py`
`e4403721…`. No commit/push/merge/PR/deploy; no cache.

Changed/added:
- `analysis/share_observation_composer.py` `4d6d5919…` (N-1 fix + `filing_date` field)
- `analysis/share_fact_producer.py` `87cbccf8…` (new)
- `tests/test_t108_share_fact_producer.py` `b8b77bc0…` (new)

## 2. Architecture & data flow

`SecEdgarClient.fetch_raw` → authenticated bytes + digest → `FilingShareExtractor.extract`
(binds `FilingInstanceIdentity` to each `FilingShareFact`) → `compose_share_observations`
(T106) → `produce_share_fact` (construct `data.share_count_engine.ShareFact`) →
`_mint_share_fact_provenance` (opaque `ComposedShareProvenance`) — all inside
`ingest_share_facts`. The end-to-end test drives the real extractor (authenticated
fetch mocked at the client boundary) through to minted provenance.

## 3. ShareFact construction boundary

`produce_share_fact(obs)` accepts **only** a genuine `ComposedShareObservation`; it
re-validates metric∈supported, share unit∈`_RAW_SHARE_UNITS`, finite `value>0`,
trusted dimensions (`canonical_dimensions` must yield a tagged string), and rebuilds
a `ShareFact` with the exact source fields (concept, caliber, period_end/start,
period_type, filing_date, form_type, accession_number, canonical dimensions,
`source="filing_xbrl"`). It never derives identity from `as_dict()`, `_raw_bytes`,
`_identities`, or caller metadata; a fabricated `ShareFact` carries no provenance.

## 4. Provenance minting boundary

`ComposedShareProvenance` (frozen, non-serialisable, marker-guarded) binds:
`fact_digest` (sha256 over value/unit/concept/caliber/period/period_type/form/
accession/dimensions), `observation_digest` (sha256 over the full observation incl.
cik/accession/form/url/payload_sha256/availability/metric/scope/class/dimensions),
plus the identity fields. `verify(fact, *, cik, accession, payload_sha256)` re-derives
`fact_digest` from the **live** fact (transplanted/mutated facts → mismatch) and
optionally checks caller-supplied identity. Minting happens **only** in
`_mint_share_fact_provenance`, called **only** by `ingest_share_facts`; there is no
public API to mint. `trusted_share_provenance(fact)` is the read-side check.

**Why a focused capability, not `ShareFactProvenance`:** the T93–T98
`ShareFactProvenance` chain is bound to a *financial* `CompositionResult`
(`_composition_has_matching_share_obs` requires a `ComposedObservation` from the M3
composer, which cannot express share observations). Reusing it for shares needs a
large, invasive change to the T66 ingestion boundary and T97 provenance module; per
T108 §4.10 the smallest appropriate internal construction boundary is used, leaving
T66/T97 untouched. Integration with `build_share_count_evidence` is Phase D and is
**not** authorized here.

## 5. T107 N-1 — cross-accession duplicate handling

`_resolve_conflicts` now, within an equal-value group, **preserves distinct filing
identities** as separate observations (one per accession, each keeping its own
identity) and collapses only duplicate facts from the *same* accession; output is
sorted by accession so input order never changes the result. Distinct values still
rejected (`CONFLICTING_VALUES`). Tests: `test_equal_value_distinct_accessions_preserved`,
`test_permutation_order_independent`, `test_same_accession_duplicate_deduped`.

## 6. T107 N-2 — documentation correction

The T106 report's regression section now states the **stress partition total is
183 passed / 1 skipped** (165 excluding the t10 mutation suite + 18 t10), clarifying
that the earlier "165 + 18" was one partition, not two totals. No historical
conclusion changed.

## 7. Test coverage

`tests/test_t108_share_fact_producer.py` (23): genuine positive flow (provenance,
fields, weighted-avg, class-specific, end-to-end via the real extractor); negatives
(caller-created obs rejected; fabricated ShareFact; provenance transplant; mutated
caliber/dimensions; substituted digest; wrong expected cik/accession; naive/after
cutoff; unsupported concept; wavg-as-period-end; missing identity; companyfacts
substitution; conflicting values); cross-accession (preserve / permutation / dedupe).

## 8. Mutation results (all caught; restored)

| ID | Mutation | Caught by | Result |
|---|---|---|---|
| M1a | drop `MISSING_IDENTITY` reason check | `test_missing_identity` (T106) | 1 failed |
| M1b | bypass BOTH identity checks | `test_missing_identity_no_fact` (T108) | 1 failed |
| M2 | skip digest compare in `verify` | `test_provenance_transplant_to_other_fact` | 1 failed |
| M3 | bypass T106 composer | `test_flow_produces_trusted_provenance` | 1 failed |
| M4 | accept caller-supplied obs | `test_caller_created_observation_rejected` | 1 failed |
| M5 | change share caliber | `test_fields_preserved` | 1 failed |
| M6 | bypass cutoff | `test_after_cutoff_no_fact` | 1 failed |
| M7 | bypass dimensions trust | `test_legacy_dimensions` (T106) | 1 failed |
| M8 | cross-accession first-seen | `test_equal_value_distinct_accessions_preserved` | 1 failed |

M9 ("modify a ShareFact after mint") is covered by tests
(`test_provenance_transplant_to_other_fact`, `test_mutated_caliber`) rather than a
source mutation. All mutations restored; hashes verified (`4d6d5919…`, `87cbccf8…`).

## 9. Regression & Ruff

Focused (T108+T106+T100/T102/T104+T93/T95/T97+T88/T86/T82/T84): **274 passed**.
Full partitioned run:
- Top-level: **3462 passed / 21 skipped**
- Stress (excl t10): **165 passed / 1 skipped**; t10: **18 passed** → stress partition **183 / 1**
- Audit: **1673 passed / 3 skipped**
- **Total: 5318 passed / 25 skipped / 0 failed** (3462 + 183 + 1673).

Ruff (`E4,E7,E9,F`) on all changed files → **All checks passed.**

## 10. Production-wiring audit

Grep of `telegram_bot/`, `main.py`, `data/`, `models/`, `reporting/`, `simulation/`,
`forecasts/`, `valuation/` for `ingest_share_facts` / `produce_share_fact` /
`_mint_share_fact_provenance` / `ComposedShareProvenance` / `trusted_share_provenance` /
`compose_share_observations` → **none**. Only `analysis/` (definition) and `tests/`
reference them. `_mint`/`_trusted_provenance`/`ShareFactProvenance`/
`build_share_count_evidence` are unchanged; no Telegram/qualification/router wiring;
no SOLVED path; M5 disabled.

## 11. Remaining limitations

- The Phase C producer uses a focused `ComposedShareProvenance`; it is **not**
  accepted by `_trusted_provenance`/`build_share_count_evidence` (Phase D).
- `ingest_share_facts` is an offline boundary consuming `FilingShareFact`s already
  produced by the authenticated extractor; it is not called from production.
- No live SEC validation was performed (controlled client-boundary fixtures only).

## 12. Final authorization status

- Phase B composition: **INDEPENDENTLY ACCEPTED**
- Phase C producer implementation: **IMPLEMENTED, PENDING ROLE B**
- Genuine SEC ShareFact producer: **PENDING INDEPENDENT VERIFICATION**
- Genuine positive qualification path: **NOT AVAILABLE**
- Production qualification wiring: **NOT AUTHORIZED**
- Production readiness: **BLOCKED**
- M5: **PROHIBITED**
