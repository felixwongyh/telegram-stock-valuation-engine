# T203 Progress — SEC Submissions Accession Binder Integrity Repair

## Status
**FIXED.** Narrow hardening of `analysis/submissions_accession_binder.py` only. No production wiring, no
qualification/signer/trust-boundary change, no Tier-2 authenticity claim.

## Baseline
Branch `agent/t18-a03-m5-phase1a-fix2`; HEAD `3f6ec3b225c67c5f6cc768b86f49be9f2faf7e61` (parent `d4d8327…`).

## Repairs
- **Phase 1 — observation CIK:** `_find()` now requires a usable observation CIK equal to the binder's expected CIK
  (`OBSERVATION_CIK_MISSING` / `OBSERVATION_CIK_MISMATCH`); mixed-issuer bundle refused.
- **Phase 2 — duplicate accession:** exactly one record per accession required; >1 → `AMBIGUOUS_ACCESSION` (no
  exact-match preference, no silent selection).
- **Phase 3 — lazy shards:** `_load()` parses `filings.recent` + `filings.files` metadata only; the single shard whose
  validated `filingFrom`/`filingTo` range contains the target date is fetched by its exact SEC `name`. Recent match →
  zero shard fetches; unrelated/out-of-range shard failures never fetched; missing/malformed range →
  `SUBMISSIONS_FILES_MALFORMED`; no range → `SHARD_RANGE_NOT_FOUND`; overlap → `SHARD_RANGE_AMBIGUOUS`.
- **Phase 4 — empty/transport:** empty/None/generator → `OBSERVATIONS_EMPTY`; `fetch_submissions`/`fetch_raw`
  exceptions normalized to `SUBMISSIONS_FETCH_FAILED:<Type>` / `SUBMISSIONS_SHARD_FETCH_FAILED:<Type>` (class name
  only; no message/credential leak; no provenance minted).
- **Internal:** fixed `records = self._records or []` aliasing so lazily appended shard records are visible.

## Tests
- New `tests/test_t203_binder_integrity.py` (28) + updated `tests/test_t202_submissions_accession_binder.py` (18).
- Focused regressions T183/T185/T188/T191/T193/T195/T196/T197/T47 (210) + T59/T64/T169 (87).
- Full suite: 4140/21 + 183/1 + 1673/3 → **5996 passed / 25 skipped, 0 failed**; Ruff clean.

## Remaining limitations
- Tier 1 only (filing-metadata binding); no filing-document/XBRL verification.
- Not wired into production ingestion; trust boundary unchanged.
