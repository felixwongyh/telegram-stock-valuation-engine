# T197 Progress — Exact Full-Observation Identity for Balance-Sheet Deduplication

## Status
**COMPLETE — FIXED — COMPLETE OBSERVATION IDENTITY ENFORCED.** Committed to `agent/t18-a03-m5-phase1a-fix2`.

## Baseline
Branch `agent/t18-a03-m5-phase1a-fix2`; parent HEAD `c924174fec7b07aa484ac98446c4ed579e81856e`; protected hashes
unchanged.

## Gap
T196 `_fact_identity` compared only `cik, accession, concept, unit, period_end, source_sha256, value`. Observations
differing only in `form`, `filed`, `source_evidence_id`, `taxonomy`, `fiscal_year`, `fiscal_period`, `period_start`,
`frame`, `dimensions`, `availability`, or `availability_policy` could be silently deduplicated.

## Fix
`_fact_identity(prov, fact)` now returns the whole `FilingFactObservation`; the dedup check uses complete dataclass value
equality (`SecProvenance`/`FilingFactObservation` are frozen, `eq=True`, no `compare=False`). Same key + equal → dedupe;
same key + any difference → no balance-sheet facts, `collision=True`. T196 refusal propagation and annual preservation
unchanged; no first/last-wins, no sort, no merge.

## Remaining omitted fields
None — complete value equality covers every field (and future fields, absent `compare=False`).

## Tests
- New `tests/test_t197_balance_sheet_observation_identity.py`: 20 passed (parametrized 11-field collision matrix +
  dedupe + independent emission + end-to-end + T183 intact + no qualification).
- T197 + T196 + T195 + T183/T185/T188/T191/T193: 149 passed.
- Focused ingestion/qualification regression: 402 passed.
- Full suite: top-level 4093/21, stress 183/1, audit 1673/3 → **5949 passed / 25 skipped**.
- Ruff E4,E7,E9,F on changed files: All checks passed.

## Qualification safety
No new producer; no synthetic production evidence; no attestation change; no new SOLVED/QUALIFIED path;
`independent=False`; `qualified` always False.

## Repo
Only authorized T197 files staged; pre-existing untracked T161–T196 docs preserved. No merge/PR/deploy/signing.
