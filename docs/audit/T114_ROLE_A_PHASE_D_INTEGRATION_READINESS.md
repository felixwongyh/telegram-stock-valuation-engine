# T114 — Role A: Phase D ShareFact→Evidence Integration Readiness Audit

Read-only integration-readiness audit. **No production source or test was modified.**
Baseline `agent/t18-a03-m5-phase1a-fix2` @ `fd99f4f`. Governing rule:
**宁可少一只 SOLVED，也不能多一只错误的 SOLVED。**

> Note: the task listed `data/share_count_evidence.py`; the module is actually
> `analysis/share_count_evidence.py` (`994cd1e6…`). All references below use the
> real path.

## 1. Repository integrity

- Branch `agent/t18-a03-m5-phase1a-fix2`; HEAD `fd99f4f` (unchanged).
- Working tree: many `M` files (accumulated T93–T113 uncommitted work) — expected,
  preserved. No `git reset/checkout/clean/stash/revert` run.
- Relevant hashes (all as expected from T112):
  - `analysis/share_fact_producer.py` `cc834614…`
  - `analysis/share_observation_composer.py` `4d6d5919…`
  - `data/filing_share_extractor.py` `eb474a27…`
  - `analysis/share_count_evidence.py` `994cd1e6…`
  - `data/share_count_engine.py` `ed19a68a…`
  - `analysis/sec_evidence_ingestion.py` `c20f994c…`
  - `analysis/evidence_context_builder.py` `b1cdfa67…`
  - `telegram_bot/telegram_bot.py` `e4403721…`

## 2. Phase C producer interface (accepted, unchanged)

```python
ingest_share_facts(ticker: str, *, cutoff, client=None, target_cik=None) -> ShareFactProductionResult
produce_share_facts(facts, *, cutoff, target_cik=None) -> ShareFactProductionResult   # construction only, no mint
produce_share_fact(obs) -> ShareFact                                                   # construction only, no mint
trusted_share_provenance(fact, *, cik, accession, payload_sha256, form, period, instance_url, availability) -> bool
```

- Input: a **ticker** (trusted path) or a list of `FilingShareFact` (construction only).
- `cutoff`: tz-aware `datetime`; naive → no facts (`_is_pit_safe`). `target_cik` optional.
- `client`: raw-byte transport only (`fetch_raw`); hashing/verification/host-path/identity
  validation execute in `fetch_filing_instance_authenticated`.
- Returns `ShareFactProductionResult(facts, observations, rejections, qualified=False)`.
- Provenance lifecycle: `ComposedShareProvenance.marker=None` default; minted **only** by
  `_mint_composed_share_provenance` inside `ingest_share_facts`. `__reduce__` raises.
- Failure: fail-closed (empty facts, reasons in `rejections`). **Partial results possible**
  (a bad filing is dropped, others succeed). **Every returned fact carries its own
  verifiable provenance** (per-fact `fact_digest` + shared filing identity). Callers
  verify with `trusted_share_provenance(fact, **identity)`.
- `produce_share_facts(...)` is construction-only (`provenance=None`); only the
  authenticated ingestion path mints trusted provenance. **Confirmed.**

## 3. Existing T93/T66 evidence architecture

- `ShareFact` (`data/share_count_engine.py`): `provenance` opaque field; `compare=False`.
- `ShareFactProvenance` + `_mint_share_fact_provenance(fact, ..., upstream)` +
  `_trusted_provenance` (`analysis/share_count_evidence.py`). The mint requires a genuine
  T66 `SecIngestionResult` (`verify_production_provenance`) **and**
  `_composition_has_matching_share_obs(upstream.composition, fact, ...)`.
- `build_share_count_evidence(fact, *, basis, scope, cik, expected_cik,
  expected_accession, cutoff, availability, class_member, target_ticker,
  target_share_class)` → semantic checks → `_trusted_provenance(fact, ...)` →
  `ShareCountEvidence(qualified=True, ...)` or `_refuse([...])`.
- **Callers of `build_share_count_evidence`: tests only** (T82/T86/T88/T93/T95/T97).
  **No production caller.**
- T66 `ingest_sec_evidence` → `SecIngestionResult(status, cik, accession, payload_sha256,
  observations[financial], composition, provenance[`_EvidenceProvenance`])`.
- T64 `analysis/sec_evidence_bridge.py` → `SecIngestionResult` → `observations`/`mappings`
  for `build_qualification_context`. **Annual financial metrics only**, `qualified=False`,
  no TTM/BS (documented gap).

## 4. Provenance compatibility analysis — **NOT directly compatible**

| Aspect | Phase C `ComposedShareProvenance` | T93 `ShareFactProvenance` |
|---|---|---|
| Owner module | `analysis/share_fact_producer.py` | `analysis/share_count_evidence.py` |
| Marker | `_COMPOSED_PROVENANCE_MARKER` | `_SHARE_PROV_MARKER` |
| Source identity | cik/accession/form/period/instance_url/payload_sha256/availability | derived from T66 `_EvidenceProvenance` + matching composition obs |
| Verification | `verify` recomputes observation+fact digests | `verify` re-checks upstream + composition digest + share-obs match |
| Mint requirement | authenticated fetch | genuine T66 `SecIngestionResult` + matching **financial** composition |

`build_share_count_evidence` calls `_trusted_provenance`, which does
`isinstance(prov, ShareFactProvenance)`; a `ComposedShareProvenance` is **not** one → it
returns `UNTRUSTED_PROVENANCE`. **A bridge is required.** Two provenance types describing
the same fact are **not** interchangeable.

**Core blocker (B1/B2):** `_mint_share_fact_provenance` requires a T66 `SecIngestionResult`
whose `composition` contains a matching **share** observation, but the T66 M3 composer
(`compose_metric_observations`) is **financial-only** (`CanonicalMetric` has no share
metric). Therefore a share `ShareFactProvenance` can **never** currently be minted — the
existing trust boundary fails closed for every share fact by construction.

## 5. Minimal bridge design (design only — not implemented)

- **Verifier**: a new bridge verifies the Phase C `ComposedShareProvenance` via
  `trusted_share_provenance(fact, **identity)` (never trusts a caller object).
- **Evidence-provenance creator**: the bridge must produce a `ShareFactProvenance`
  *through the existing mint*, which means extending T66/T97 to carry a **share
  composition** — i.e. add share `CanonicalMetric`s + share `ComposedObservation`s to the
  M3 composition and extend `_composition_digest` / `_composition_has_matching_share_obs`
  to include them. (Minimum additive change to `analysis/sec_evidence_ingestion.py` +
  `analysis/share_count_evidence.py`; **do not** weaken T93.)
- **Preserve**: original CIK, accession, `payload_sha256`, form, period, availability,
  metric/caliber/dimensions/scope — all carried into the share composition.
- **Anti-forgery**: mint stays private + marker-based; the bridge must not accept a
  caller-built `ShareFactProvenance`.
- **Detachment**: a genuine Phase C fact detached from its provenance is rejected because
  `_trusted_provenance` re-derives the fact digest from the live fact.
- **Fail-closed**: any missing/inconsistent field → refuse (never coerce). Untrusted/legacy
  facts are never promoted.
- **If T93 cannot safely represent it**: document the additive `CanonicalMetric` /
  composition change as the minimum; do not build a parallel trust root.

## 6. Share-count accounting semantics

`ShareCaliber`: `PERIOD_END_DEI/COMMON/ISSUED` (instant, cover/balance-sheet),
`WEIGHTED_AVG_BASIC/DILUTED` (duration, income statement), `MARKET_IMPLIED`,
`TTM_STATEMENT`, `FALLBACK`. `build_share_count_evidence` enforces `basis`↔`caliber`
(`_BASIS_TO_CALIBER`) and scope↔dimensions (issuer-wide vs class-specific). Class-specific
facts must not be summed blindly (`ShareCountEngine` uses `aggregate_share_classes_multi`).
Duplicates deduped within accession; distinct accessions preserved (T106 N-1). Units limited
to `_RAW_SHARE_UNITS` (share/shares/shares_unit); `shares_millions` rejected.
**Gaps (blockers):** split-adjustment assumptions not modeled; ADR/depositary-share handling
absent; amended/restated filing supersession not detected.

## 7. PIT and availability analysis

Chain: SEC filing date → `availability_for(filing_date)` → composer cutoff filter
(`_is_pit_safe`: naive cutoff → reject; `period_end > cutoff` / `availability > cutoff` →
reject) → provenance binds `availability` → `build_share_count_evidence` re-checks
`avail > cutoff` → qualification snapshot → report. TZ enforced tz-aware throughout
composer + evidence. **Risks:** amended-filing supersession not modeled (B6); later-filing
leak is prevented only when a cutoff is actually supplied (the `telegram_bot` call supplies
`valuation_cutoff`); cached evidence validity not separately bounded. Report-time
revalidation exists in `analysis/final_qualification.py` (lines ~1667/1732) but does **not**
currently revalidate any ShareFact-derived evidence (none is in the qualification path).

## 8. Qualification / SOLVED call graph + milestones

`build_share_count_evidence` → `ShareCountEvidence` → (would feed)
`build_qualification_context(observations=...)` → qualification context → `final_qualification`
→ router → SOLVED. Production callers of `build_qualification_context`:
`telegram_bot.py:166` and `final_qualification.py:1449` — **both pass no share
observations** → `UNAVAILABLE_NO_EVIDENCE` (fail closed). Currency hard gate
(`SUPPORTED_CURRENCIES = CURRENCY_RISK_FREE_RATES`).

Milestones (separate):
- **A. Producer established** — ✅ (T113 accepted).
- **B. Evidence bridge established** — ❌ (no share provenance bridge).
- **C. Qualification context available** — ❌ (no share observations wired).
- **D. Genuine positive qualification path** — ❌.
- **E. Production wiring authorized** — ❌ (NOT AUTHORIZED).

## 9. Minimal Phase D implementation breakdown (proposal only)

| Task | Files (likely) | New contract | Trust boundary | Acceptance |
|---|---|---|---|---|
| **D1** Evidence provenance bridge | `analysis/share_count_evidence.py`, `analysis/sec_evidence_ingestion.py` (or new `analysis/share_evidence_bridge.py`) | share `CanonicalMetric`s + share composition; bridge verifies `ComposedShareProvenance` then mints `ShareFactProvenance` via existing private mint | mint stays private+marker; no caller-built provenance | forged/legacy fact → refuse; genuine → qualified |
| **D2** ShareFact→Evidence adapter | new adapter fn | `verified facts → build_share_count_evidence(basis, scope, ...)` | uses verified provenance only | basis/scope mismatch → refuse |
| **D3** PIT/conflict tests | tests | — | — | post-cutoff/amended/tz-naive/cross-accession/currency refuse |
| **D4** Qualification context integration | `analysis/evidence_context_builder.py` consumer | share observations → `build_qualification_context` | no coercion | missing → `UNAVAILABLE` |
| **D5** Report-time revalidation | `analysis/final_qualification.py` | revalidate ShareFact-derived evidence | — | mutated evidence → refusal |
| **D6** Positive e2e qualification test | tests | — | — | real SEC bytes → qualified SOLVED eligibility |

Each task is independently reviewable; additive only; no broad refactor.

## 10. Required negative/positive test plan (for Phase D)

Negative: fabricated ShareFact (no Phase C provenance); direct `ComposedShareProvenance`
construction; transplanted provenance; other-accession provenance; wrong CIK; wrong
payload digest; wrong metric/caliber; wrong dimensions; issuer-wide vs class-specific;
period-end vs weighted-avg substitution; post-cutoff filing; amended filing; tz-naive
cutoff; currency mismatch; stale qualification snapshot; report-time evidence mutation;
missing/invalid source identity. Positive: real SEC bytes → verified provenance → qualified
evidence → qualification context → SOLVED eligibility (D6).

## 11. Blockers / unresolved assumptions

- **B1** `ComposedShareProvenance` ≠ `ShareFactProvenance` (incompatible trust roots).
- **B2** T66 M3 composition is financial-only → share `ShareFactProvenance` cannot mint.
- **B3** `build_share_count_evidence` has no production caller.
- **B4** `build_qualification_context` share observations not wired.
- **B5** T64 bridge is financial-only, `qualified=False`, no TTM/BS.
- **B6** amended/restated filing supersession not modeled.
- **B7** ADR/depositary-share handling absent.
- **B8** split-adjustment not modeled.
- **B9** `ingest_share_facts` has no production caller.

## 12. Authorization status

- Phase B: **INDEPENDENTLY ACCEPTED**
- Phase C producer: **INDEPENDENTLY ACCEPTED / ESTABLISHED**
- Phase D evidence bridge: **NOT ESTABLISHED**
- Genuine positive qualification path: **NOT AVAILABLE**
- Production qualification wiring: **NOT AUTHORIZED**
- Production readiness: **BLOCKED**
- M5: **PROHIBITED**

This task is read-only. No Phase D task was implemented. Separate authorization is
required before implementing D1–D6.
