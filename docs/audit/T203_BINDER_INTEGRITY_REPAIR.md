# T203 — SEC Submissions Accession Binder Integrity Repair (Tier 1)

**Verdict: FIXED — binder integrity gaps repaired; no production wiring, qualification, signer or Tier-2 changes.**

Baseline: branch `agent/t18-a03-m5-phase1a-fix2`, HEAD `3f6ec3b225c67c5f6cc768b86f49be9f2faf7e61` (parent
`d4d8327…`). This is a narrow hardening of `analysis/submissions_accession_binder.py` only; it is **not** wired into
`ingest_sec_evidence` and makes **no** Tier-2 (fact-level / document) authenticity claim.

---

## Defects and repairs

### Phase 1 — Observation CIK binding (was unbound)
- **Defect:** `_find()` never compared `SecProvenance.cik` to the binder's expected CIK, so a direct caller could bind
  an observation belonging to another issuer.
- **Repair:** `_find()` now normalizes the observation CIK with the existing `_norm_cik`; a missing/malformed CIK →
  `OBSERVATION_CIK_MISSING`; a CIK that differs from the binder's expected CIK → `OBSERVATION_CIK_MISMATCH`. It does
  not rely on Company Facts extraction having checked CIK. A mixed-issuer bundle is refused as a whole (any reason →
  bundle `REFUSED`).

### Phase 2 — Duplicate accession ambiguity (was exact-match preferred)
- **Defect:** the binder accepted exactly one exact match even when other records with the same accession carried
  conflicting metadata (it preferred the exact record over duplicates).
- **Repair:** `_find()` collects **every** record with the target accession across all loaded data; if there is not
  exactly one, it refuses — `ACCESSION_NOT_IN_SUBMISSIONS` (0) or `AMBIGUOUS_ACCESSION` (>1). Two identical records,
  or one exact plus one conflicting (form / filingDate / reportDate), are all `AMBIGUOUS_ACCESSION`; no record is
  silently selected or deduplicated. Only a single record is then field-checked (`FORM/FILING_DATE/REPORT_DATE_MISMATCH`).

### Phase 3 — Lazy, bounded historical shard loading (was fetch-all)
- **Defect:** `_load()` fetched **every** `filings.files` shard even when the accession was already in
  `filings.recent`, so an unrelated shard failure could refuse a valid recent match.
- **Repair:** `_load()` now parses `filings.recent` and **only the `filings.files` metadata** (exact `name` plus the
  SEC-declared `filingFrom`/`filingTo` range). Historical shards are fetched **lazily** by `_ensure_shards_for(filed)`
  and **only** the single shard whose validated range contains the target filing date:
  - recent resolved → **zero** shard fetches;
  - unresolved accession → the one shard whose `[filingFrom, filingTo]` contains `filed` is fetched (by its exact SEC
    `name`; a filename is never constructed);
  - missing/malformed range metadata → `SUBMISSIONS_FILES_MALFORMED` (refuse, do not guess);
  - no shard range contains the date → `SHARD_RANGE_NOT_FOUND`;
  - more than one shard range contains the date → `SHARD_RANGE_AMBIGUOUS`;
  - a relevant shard fetch/parse failure → refuse; an unrelated (out-of-range) shard is never fetched, so its failure
    cannot block a match.
  - Duplicate detection is preserved across `recent` and every shard that is fetched.
- **SEC `filings.files` shape:** `[{ "name": "CIK…-submissions-NNN.json", "filingCount": N, "filingFrom":
  "YYYY-MM-DD", "filingTo": "YYYY-MM-DD" }]` (documented SEC Submissions API; no in-repo fixture predated this task).
  The binder validates `filingFrom`/`filingTo` strictly as ISO dates and refuses on any deviation.

### Phase 4 — Empty input and transport exceptions (was BOUND / uncaught)
- **Defect:** an empty observation collection returned `BOUND`; `fetch_submissions()`/`fetch_raw()` transport
  exceptions were not normalized.
- **Repair:** empty/`None`/empty-generator input → `REFUSED` with `OBSERVATIONS_EMPTY` (non-iterable →
  `OBSERVATIONS_INVALID`). `fetch_submissions()`/`fetch_raw()` calls are wrapped: a raised exception →
  `SUBMISSIONS_FETCH_FAILED:<ExceptionType>` / `SUBMISSIONS_SHARD_FETCH_FAILED:<ExceptionType>`. Only the exception
  **class name** is recorded (no message, headers, or credentials). No response hash/source id is fabricated and no
  provenance is minted on refusal.

### Internal fix
- `_find()` previously did `records = self._records or []`, which created a *new* list when `recent` was empty, so
  lazily appended shard records were invisible. Now it reads `self._records` directly and re-reads after a shard load.

## Tests
- New `tests/test_t203_binder_integrity.py`: **28 passed** — CIK binding (exact/differ/missing/malformed/mixed-bundle);
  duplicate ambiguity (identical, exact+conflicting form/date/report, within-shard, across recent+shard); lazy shards
  (recent → zero fetch; unrelated not fetched; correct-range fetch; out-of-range failure non-blocking; relevant failure
  refuses; missing/malformed range; overlapping ranges; exact filename, no guessing); empty input (list/None/generator);
  transport exceptions (submissions/raw), no provenance minted, no message/credential leak.
- `tests/test_t202_submissions_accession_binder.py`: updated shard fixtures to include the SEC-declared date range
  (required by lazy range selection) → **18 passed**.
- Focused regressions: T183/T185/T188/T191/T193/T195/T196/T197/T47 → **210 passed**; T59/T64/T169 → **87 passed**.
- Full suite: top-level **4140 passed / 21 skipped**; stress **183 / 1**; audit **1673 / 3** → **5996 passed /
  25 skipped, 0 failed**. Ruff `E4,E7,E9,F` on changed files: **All checks passed**.

## Scope protection
- No `ingest_sec_evidence` wiring; no qualification-semantics, signer, key-provisioning or trust-boundary change.
- No new QUALIFIED/SOLVED path; the binder still mints no provenance/attestation.
- No observation is silently discarded to obtain a successful bundle (a refusal refuses the whole bundle).
- **No Tier-2 authenticity claim**: a successful Tier-1 match remains filing-metadata binding only (no filing-document
  fetch, no XBRL context/value verification).

## Remaining limitations
- Tier 1 only: binds to SEC Submissions metadata; does not fetch/verify the filing document or XBRL fact.
- A shard `filingFrom`/`filingTo` that is genuinely absent/malformed blocks unresolved historical lookups (by design).
- Recent-resolved accessions do not trigger a historical duplicate check (bounded-lookup trade-off, per design).
- Not wired into production ingestion; production trust boundary unchanged.
