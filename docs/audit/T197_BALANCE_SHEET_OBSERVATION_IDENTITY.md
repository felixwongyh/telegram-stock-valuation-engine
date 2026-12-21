# T197 — Exact Full-Observation Identity for Balance-Sheet Deduplication

**Verdict: FIXED — COMPLETE OBSERVATION IDENTITY ENFORCED.**

T196 deduplicated balance-sheet producer observations using a **partial** identity tuple
(`cik, accession, concept, unit, period_end, source_sha256, value`). Two observations that differed only in an omitted
provenance field (`form`, `filed`, `source_evidence_id`, `taxonomy`, `fiscal_year`, `fiscal_period`, `period_start`,
`frame`, `dimensions`) or in `availability`/`availability_policy` could be wrongly treated as identical and silently
deduplicated. T197 replaces the partial tuple with **complete `FilingFactObservation` value equality**, so only genuinely
identical complete observations deduplicate; any single-field difference is a collision (no balance-sheet facts emitted,
`collision=True`).

---

## 1. Baseline
- Branch `agent/t18-a03-m5-phase1a-fix2`; parent HEAD `c924174fec7b07aa484ac98446c4ed579e81856e` (parent `05832ba…`).
- Worktree: only pre-existing untracked audit docs (T161–T196); no tracked modifications.
- Protected hashes unchanged (`valuation_qualification.py` c3ed1aa0, `fcf_evidence_bundle.py` cf50fa75,
  `nwc_derivation.py` 2a36c253, `quarterly_fact_normalizer.py` 375cf515, `ttm_composer.py` 70865b50,
  `test_valuation_qualification.py` 1adc6f94).

## 2. Equality semantics (verified)
- `SecProvenance` and `FilingFactObservation` are both `@dataclass(frozen=True)` with default `eq=True`; there is **no**
  `compare=False`, no `eq=False`, and no custom `__eq__` (`data/filing_facts.py`).
- `SecProvenance` fields: cik, accession_number, form, filed, period_end, concept, unit, source_evidence_id,
  source_sha256, taxonomy, fiscal_year, fiscal_period, period_start, frame, `dimensions: Tuple[Tuple[str,str],...]`.
- `FilingFactObservation` fields: provenance, value, availability, availability_policy.
- Therefore `FilingFactObservation.__eq__` covers **every** field (recursively via `SecProvenance`), and
  `dimensions` is a comparable/hashable tuple-of-tuples.

## 3. Exact fix
`analysis/sec_evidence_ingestion.py::_fact_identity(prov, fact)` now returns the whole `FilingFactObservation` (complete
value equality) instead of the partial tuple. The dedup check (`_balance_sheet_context_facts`) compares two observations
with `==`:
- Same output key + **completely equal** observation → deduplicate.
- Same output key + **any** complete-observation difference → emit **no** balance-sheet facts and `collision=True`.
- No first/last-wins, no accession sorting, no merge/reconstruction; T183–T193 selector semantics unchanged;
  `BALANCE_SHEET_FACT_KEY_COLLISION` propagation and annual-observation preservation preserved.

## 4. Remaining omitted fields
**None.** Complete `FilingFactObservation` value equality covers every `SecProvenance` field plus
value/availability/availability_policy, and automatically includes any future field added to the dataclass (unless a
field is explicitly marked `compare=False`, of which there are none today). The previous partial tuple is removed.

## 5. Tests and Ruff
- New `tests/test_t197_balance_sheet_observation_identity.py`: 20 passed — parametrized proof that a difference in
  `form`, `filed`, `source_evidence_id`, `taxonomy`, `fiscal_year`, `fiscal_period`, `period_start`, `frame`,
  `dimensions`, `availability`, or `availability_policy` each forces a collision; separately constructed but equal
  observations dedupe; different accession / same-accession-different-concept collide; different metrics / different
  periods emit independently; end-to-end collision emits no facts + `BALANCE_SHEET_FACT_KEY_COLLISION`; annual
  preserved; T183 downstream `CROSS_ACCESSION_AMBIGUOUS` intact; `independent=False`; `qualified=False`.
- T197 + T196 + T195 + T183/T185/T188/T191/T193: 149 passed.
- Focused ingestion/qualification regression: 402 passed.
- Full suite: top-level **4093 passed / 21 skipped**; stress **183 passed / 1 skipped**; audit **1673 passed /
  3 skipped** → **5949 passed / 25 skipped, 0 failed**.
- Ruff `E4,E7,E9,F` on changed files: **All checks passed**.

## 6. False-SOLVED analysis
A difference in any omitted field now forces a collision (fail closed) instead of a silent dedupe, so distinct
evidence can no longer be discarded. No new SOLVED/QUALIFIED path; `qualified` remains always `False`; caller-injected
ingestion remains `independent=False`. Synthetic fixtures do not prove a live SEC connection.

## 7. Remaining blockers
Production attestation/signing, amendment lineage/supersession, and live SEC authenticity remain outstanding. No
merge/PR/deploy/signing.

**No SOLVED. No QUALIFIED. Not production-ready.**
