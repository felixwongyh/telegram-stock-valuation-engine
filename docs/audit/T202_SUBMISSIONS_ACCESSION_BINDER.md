# T202 — Fail-Closed SEC Submissions Accession Binder (Tier 1)

**Scope:** Tier-1 Company Facts ↔ SEC Submissions accession metadata binding.
**Principle:** prefer refusing an observation over accepting a false filing identity. Tier 1 is filing-metadata binding only — it never claims fact-level authenticity.

## Verdict: PARTIAL — binder implemented and fully tested; production wiring into `ingest_sec_evidence` deferred

The `SubmissionsAccessionBinder` is implemented, additive, and passes all focused tests (recent match, historical shard, every fail-closed case). It is **not** wired into `ingest_sec_evidence` by default because doing so (gated on `independent=True`) refuses the existing genuine-provenance tests (T64), which build an `independent=True` result from a fake client that serves no Submissions payload. Wiring must be paired with a Submissions-aware production client/fixture — a bounded, documented follow-up. No qualification semantics changed; no new SOLVED/QUALIFIED path.

## Metadata matching contract (Phase 1)
Observation (`SecProvenance`): `cik`, `accession_number`, `form`, `filed` (filing date), `period_end`.
Submissions record: `accessionNumber`, `form`, `filingDate`, `reportDate`, `primaryDocument`.
Exact match required on **`(accession, form, filingDate, reportDate)`** plus issuer-CIK equality.

**reportDate / period_end semantics:** the binder requires `reportDate == period_end` — the fact is the *current-period* fact of that filing (annual duration facts and instant balance-sheet facts whose `period_end` is the filing's report period). Facts whose `period_end` differs from `reportDate` (comparative/prior-period facts in the same filing) are **REFUSED** (`REPORT_DATE_MISMATCH`), not silently omitted and not nearest-matched. There is no "observation class without established semantics" that is silently skipped: any observation lacking a usable `(accession, form, filed, period_end)` is refused (`OBSERVATION_METADATA_MISSING`).

## Historical-shard handling (Phase 2)
`_load()` reads `filings.recent` (parallel arrays), then iterates `filings.files[].name` and fetches each shard by its **exact supplied filename** via `client.fetch_raw` (never constructed from a guessed pattern). Shard top-level parallel arrays are parsed with the same structural validation (equal lengths, list types). A shard that cannot be fetched/parsed → `SUBMISSIONS_SHARD_FETCH_FAILED` / `SUBMISSIONS_SHARD_UNPARSABLE` / `SUBMISSIONS_SHARD_MALFORMED` (fail closed). Absence from `recent` is **not** treated as proof of non-existence — the shards are consulted.

## Failure behavior (fail-closed, no nearest/first match)
CIK mismatch (`SUBMISSIONS_CIK_MISMATCH`), form mismatch (`FORM_MISMATCH`), filing-date mismatch (`FILING_DATE_MISMATCH`), report-date mismatch (`REPORT_DATE_MISMATCH`), accession absent (`ACCESSION_NOT_IN_SUBMISSIONS`), duplicate matching records (`AMBIGUOUS_ACCESSION`), missing observation metadata (`OBSERVATION_METADATA_MISSING`), Submissions fetch failure (`SUBMISSIONS_FETCH_FAILED`), malformed arrays (`SUBMISSIONS_MALFORMED`), malformed `files` (`SUBMISSIONS_FILES_MALFORMED`). Any refused observation makes the whole `BindingResult` `REFUSED` (one failure refuses the bundle — no partial "verified" evidence).

## Tests (deterministic, offline)
`tests/test_t202_submissions_accession_binder.py` — **18 passed**:
recent exact match; CIK/form/filing-date/report-date mismatch; match in historical shard (shard fetch asserted exercised); recent miss → shard hit; absent from all; shard fetch failure; malformed shard array; empty shard shape; missing `files` entry; parallel-array length mismatch; Submissions fetch failure; duplicate→ambiguous; one bad observation refuses the whole bundle; binder mints no provenance; missing observation metadata refused.
Ruff `E4,E7,E9,F` on changed files → **All checks passed!**

## Tier 1 vs Tier 2
Tier 1 (this task): binds an observation to a real **filing identity** (CIK/accession/form/dates). It does **not** fetch or parse the original filing document, does **not** verify XBRL context/value, and mints **no** attestation. Fact-level authenticity (Tier 2) remains unimplemented.

## Remaining blockers
- Production wiring of the binder into `ingest_sec_evidence` (needs a Submissions-aware production client/fixture; currently the T64 provenance tests would be refused).
- Tier 2 fact-level authenticity (index.json + XBRL instance parse).
- Production signer availability (`UNAVAILABLE_NO_KEY` → Production Readiness BLOCKED).
