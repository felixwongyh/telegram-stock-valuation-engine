# T204 — Make SEC Submissions Bundle Binding Order-Independent

**Verdict: FIXED — bundle binding is now deterministic (order-independent). Tier-1 only; no production wiring,
qualification, signer or trust-boundary change.**

Baseline: branch `agent/t18-a03-m5-phase1a-fix2`, HEAD `74d7a95d297ad3845bb4cce5b508adabe2fb783e` (parent
`3f6ec3b…`). Hardening of `analysis/submissions_accession_binder.py` only; not wired into `ingest_sec_evidence`; no
Tier-2 (fact/document) authenticity claim.

---

## Reproduced input-order defect
The pre-T204 `bind()` evaluated observations sequentially: `_find()` lazily fetched a shard the first time an
observation's accession was absent from `recent`. Scenario:
- A's accession is in `filings.recent`;
- B's accession is absent from recent; B's filing date selects historical shard S;
- S contains B **and a duplicate record for A**.

With order `[A, B]`, A was processed first and marked **BOUND** before S loaded; B then triggered the shard load, but A
was never re-evaluated → the bundle could return **BOUND** despite A being a duplicate. With `[B, A]`, A was evaluated
after S loaded → **AMBIGUOUS_ACCESSION**. Result depended on input order.

## Two-phase design
`bind()` is now a deterministic two-phase operation:

**Phase A — preflight + required shard loading (before any BOUND):**
- Materialize the input iterable exactly once (`list(observations)`); `None`/empty/invalid → `OBSERVATIONS_EMPTY` /
  `OBSERVATIONS_INVALID` (never BOUND).
- `_preflight(prov)` validates each observation's CIK and required metadata (`OBSERVATION_CIK_MISSING/MISMATCH`,
  `OBSERVATION_METADATA_MISSING`).
- For each valid observation whose accession is not yet loaded, `_ensure_shards_for(filed)` fetches the **single** shard
  whose validated `filingFrom`/`filingTo` range contains the filing date, by its exact SEC `name` (never constructed).
  `_loaded_shards` guarantees each shard is fetched **at most once** across the whole bundle; the union of fetched
  shards is independent of ordering.
- `ACCESSION_NOT_IN_SUBMISSIONS` from `_ensure_shards_for` means "no historical shards exist" → a per-observation
  absence (Phase B reports it), **not** a shard failure.
- Any other shard reason (`SUBMISSIONS_FILES_MALFORMED`, `SHARD_RANGE_NOT_FOUND`, `SHARD_RANGE_AMBIGUOUS`,
  `SUBMISSIONS_SHARD_FETCH_FAILED:*`, `SUBMISSIONS_SHARD_UNPARSABLE:*`, `SUBMISSIONS_SHARD_MALFORMED:*`) is a
  **required-shard failure** → the whole bundle is refused with **no observation BOUND**.

**Phase B — evaluate the complete loaded record set:**
- Only after all required shards are loaded, every observation is evaluated against `recent` + all fetched relevant
  shards via `_find()` (which no longer fetches).
- CIK checks, **exactly one record per accession** across all loaded data (>1 → `AMBIGUOUS_ACCESSION`, even if one is
  exact; no silent selection/dedup), and exact `form`/`filingDate`/`reportDate` matching.
- BOUND only if every observation is valid; failed observations are reported, never discarded.

`_find()` was split into `_preflight()` (Phase A validation) and a fetch-free evaluator (Phase B).

## Permutation / determinism results
- `[A, B]` and `[B, A]` on the duplicate-revealing fixture: **both REFUSED**, `AMBIGUOUS_ACCESSION` present, A
  **REFUSED** in both; identical overall status and reasons.
- Property test over **all 6 permutations** of `[A, B, C]` (S reveals duplicate A): every ordering REFUSED, A
  AMBIGUOUS.
- Recent-only bundle → **zero** historical fetches.
- Multiple unresolved observations on the same shard → fetched **once**.
- Different shards → each fetched **once**.
- Required-shard failure / malformed range / overlapping range → bundle refused in **both** orders, and a recent-valid
  observation is **not** BOUND when a required shard fails.
- Generator input materialized exactly once.

## Required shard fetch counts (verified)
- recent-only → 0 fetches.
- same-shard bundle → 1 fetch.
- two different date-range shards → 2 fetches (one each).

## Bounded historical uniqueness limitation (explicit)
Uniqueness is established across `filings.recent` **and every relevant shard loaded for this bundle** — not across
arbitrary unrelated historical data. A recent-only bundle does not fetch historical shards, so a duplicate confined to
an unrelated historical shard is not detected (bounded-lookup trade-off). If the SEC `filingFrom`/`filingTo` metadata
cannot establish a safe boundary, the binder refuses (`SUBMISSIONS_FILES_MALFORMED` / `SHARD_RANGE_NOT_FOUND` /
`SHARD_RANGE_AMBIGUOUS`) rather than guessing.

## Tests and lint
- New `tests/test_t204_order_independent_binding.py`: **13 passed** (both permutations, same-status, 6-permutation
  property, fetch counts, shard-failure/malformed/overlap both orders, no-BOUND-on-failure, generator-once, existing
  behavior).
- `tests/test_t203_binder_integrity.py` (28) + `tests/test_t202_submissions_accession_binder.py` (18): unchanged, pass.
- Focused regressions T183/T185/T188/T191/T193/T195/T196/T197/T47/T59/T64/T169: **251 passed**.
- Full suite: top-level **4153 / 21**, stress **183 / 1**, audit **1673 / 3** → **6009 passed / 25 skipped, 0 failed**.
- Ruff `E4,E7,E9,F` on changed files: **All checks passed**.

## Scope protection
- No `ingest_sec_evidence` wiring; no qualification-semantics, signer/key, provenance or filing-eligibility change.
- No new QUALIFIED/SOLVED path; the binder still mints no provenance/attestation.
- No observation silently discarded to obtain a successful bundle.
- **No Tier-2 authenticity claim** (filing-metadata binding only).

## Remaining limitations / blockers
- Tier 1 only: no filing-document fetch or XBRL context/value verification.
- Bounded historical uniqueness (see above); not wired into production ingestion; production trust boundary unchanged.
- Production signer key still not provisioned; no QUALIFIED/SOLVED path introduced.
