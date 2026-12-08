# T18-A03-M1 — SEC Raw Evidence Fetcher

Status: **M1 complete, awaiting independent review.** Scope: read-only SEC EDGAR
acquisition + raw-evidence storage. This micro-task does **not** extract facts,
resolve concepts, build PIT observations, or touch SOLVED/valuation (M2–M5).

Operating principle: 宁可少一只 SOLVED，也不能多一只错误的 SOLVED.

## 1. What M1 guarantees

1. **A failure is never an empty success.** Every acquisition returns an explicit
   `SecOutcome`; only `SecFetchStatus.OK` means "we hold a trustworthy payload".
   HTTP 403/404/429/5xx, timeouts, network errors, empty bodies and malformed
   JSON each map to a *distinct* non-OK status. No code path returns an empty
   dataset in place of an error.
2. **Missing ≠ failed.** `NOT_FOUND` (SEC answered; the resource does not exist)
   is separated from every acquisition failure via `is_missing` /
   `is_acquisition_failure`.
3. **Evidence is preserved verbatim and immutably.** The original response bytes
   are stored content-addressed by SHA-256; an existing payload is never
   overwritten. Every retrieval — success or failure — appends to an
   append-only manifest with URL, source id, status, HTTP code, digest, size,
   timestamp and error detail.
4. **Reproducibility gate.** `SecRawEvidenceStore.divergences()` lists any URL
   that produced two different successful payloads. A non-empty result is a gate
   failure, not a silent substitution.
5. **No secret/identifier confusion.** Invalid CIKs and malformed taxonomy/tag
   names never reach the network (`INVALID_REQUEST`), so a bad identifier cannot
   be mistaken for a real, empty result.

## 2. Endpoints (documented public SEC EDGAR APIs)

| Purpose | URL template |
|---|---|
| Company facts (all concepts) | `https://data.sec.gov/api/xbrl/companyfacts/CIK{cik10}.json` |
| One concept | `https://data.sec.gov/api/xbrl/companyconcept/CIK{cik10}/{taxonomy}/{tag}.json` |
| Submissions index | `https://data.sec.gov/submissions/CIK{cik10}.json` |

CIKs are normalised to 10 zero-padded digits. Taxonomy/tag names allow letters,
digits, `_` and `-` (e.g. `us-gaap`, `ifrs-full`) but reject path separators,
dots, spaces and traversal.

## 3. Fair access

- **Real contact required (fail-closed).** SEC requires an identifiable agent
  with a genuine contact address. Supply `user_agent` (must contain a non-
  placeholder email) or `contact_email`, or set the `SEC_CONTACT_EMAIL`
  environment variable (composed into the UA). Missing contact, a UA with no
  email, or a placeholder domain (`example.com/.org/.net`, `localhost`,
  `test.local`) raises at construction.
- Offline tests pass the explicitly marked `TEST_USER_AGENT` together with
  `allow_test_user_agent=True`; without the flag it is rejected, so the
  production contact requirement cannot be bypassed by accident.
- Minimum interval between requests defaults to **0.11 s** (~9 req/s, below SEC's
  10 req/s guidance). Configurable.
- Retry policy is explicit: `RETRYABLE_STATUSES = {429, 500, 502, 503, 504}` are
  retried with exponential backoff. Every other status is terminal, including
  `501`/`505` (non-transient 5xx). `403`/`404` are terminal. Retry exhaustion
  preserves the last response body.

## 4. Status vocabulary

| Status | Meaning | Class |
|---|---|---|
| `OK` | 200 with non-empty, valid-JSON body | success |
| `NOT_FOUND` | 404 — resource does not exist | **missing** |
| `INVALID_REQUEST` | bad CIK/taxonomy/tag, never sent | failure |
| `FORBIDDEN` | 403 | failure |
| `RATE_LIMITED` | 429 (after retries) | failure |
| `SERVER_ERROR` | any 500–599 (retryable subset retried; 501/505 terminal) | failure |
| `HTTP_ERROR` | any other non-200 | failure |
| `TIMEOUT` | read/connect timeout | failure |
| `NETWORK_ERROR` | connection/TLS/etc. | failure |
| `MALFORMED_JSON` | 200 but body is not JSON | failure |
| `EMPTY_BODY` | 200 but zero bytes | failure |
| `CLIENT_INIT_ERROR` | HTTP client could not be constructed | failure |

## 5. Storage layout

```
<root>/raw/<sha256>.bin     verbatim bytes, content-addressed (write-once)
<root>/manifest.jsonl       append-only provenance log (one JSON object per line)
```

Default root `data/sec_raw_evidence/` is git-ignored. Tests always use an
explicit `tmp_path`. A crash cannot leave a half-written file under a valid
content address (write to temp, then `os.replace`). Reading verifies the digest
and raises on corruption.

Manifest record fields: `schema_version`, `url`, `source_id`, `status`,
`retrieved_at`, `http_status`, `sha256`, `size`, `error_detail`.

## 6. Untrusted input

SEC responses are external, untrusted data. Nothing here executes, evaluates, or
follows instructions found in a retrieved document; bytes are hashed, stored and
later parsed by a strict reader. Retrieval time is recorded as provenance only —
it is **never** interpreted as publication time (that distinction is enforced in
M4).

## 7. Tests

- `tests/audit/test_t18_a03_m1_sec_fetcher.py` — **66 tests**: success path, UA
  contact policy (missing/placeholder/no-email/test-UA-opt-in), every failure
  mode distinct + non-OK, retry/backoff, terminal statuses, 5xx classification
  (500–599, 501/505 non-retried), client-init containment, digest verification
  before write (accept/reject/no-file/no-manifest), input validation, URL
  construction, write-once storage, append-only manifest, divergence detection,
  corruption detection, determinism.
- `tests/audit/test_t18_a03_m1_sec_fetcher_mutations.py` — **11 mutation tests**
  (9 at FIX1, 10 at FIX2, 11 at FIX3; see §10–§12), each disabling one guard and
  asserting the defect becomes observable (empty-body, malformed-JSON, 404
  missing-vs-error, write-once, divergence, CIK validation, digest verification,
  client-init boundary, 5xx classification, 404 distinctness).
  Every mutation verified load-bearing by temporarily deleting the guard (or
  running a real mutant implementation) and observing the corresponding test
  fail, then restoring.

All tests are offline: a fake HTTP client is injected; the clock and sleep are
stubbed. No test depends on live SEC availability.

## 8. Explicit limitations (what M1 does NOT do)

- No fact extraction, accession/form/period parsing (M2).
- No concept resolution (M3).
- No PIT observation construction or cutoff logic (M4).
- No SOLVED/valuation change; imported by no production module.
- Coverage/refusal statistics are produced by M2–M5, not M1.

## 9. Unresolved risks carried forward

| # | Risk | Resolved by |
|---|---|---|
| M1-R1 | Accession/form/filing-date provenance not yet parsed from payloads | M2 |
| M1-R2 | No live-SEC probe yet; fixtures are synthetic | M2/M5 (read-only, labelled) |
| M1-R3 | Companyfacts payload can be very large; streaming not implemented | M2 (if needed) |
| M1-R4 | Amended-filing separation is a data-shape concern | M2 |

## 10. FIX1 remediation (independent-review findings R5–R9)

| # | Severity | Finding | Fix |
|---|---|---|---|
| M1-R5 | HIGH | SHA-256 not verified against response bytes before first write | `SecRawEvidenceStore.put()` recomputes SHA-256 from `outcome.body` and rejects a missing or mismatched digest (`EvidenceIntegrityError`) **before** creating any raw file or appending a manifest entry. Write-once behaviour unchanged for valid input. |
| M1-R6 | HIGH | Default UA contained placeholder `contact@example.com` | Placeholder UA removed. A real contact is now required: pass `user_agent`/`contact_email` or set `SEC_CONTACT_EMAIL`. Missing/placeholder/no-email fails closed at construction. Offline tests use the marked `TEST_USER_AGENT` with `allow_test_user_agent=True`. |
| M1-R7 | MEDIUM | HTTP client init outside exception handling | Client construction moved inside the protected boundary; failure returns `CLIENT_INIT_ERROR` (non-OK) instead of raising. `TIMEOUT`/`NETWORK_ERROR` distinctions preserved. |
| M1-R8 | MEDIUM | Incomplete 5xx classification | All `500–599` classify as `SERVER_ERROR`. Explicit `RETRYABLE_STATUSES = {429, 500, 502, 503, 504}`; `501`/`505` are terminal `SERVER_ERROR`. Final body preserved. |
| M1-R9 | MEDIUM | Recovery doc SHA inconsistency | `CURRENT_STATE.md`/`NEXT_ACTION.md` corrected to the actual remote tip `8f923b4` (feature `91f09ee`, docs `8f923b4`); all checkpoint docs agree. |

New tests: R5 digest verification (5), R6 UA policy (4), R7 init containment (2),
R8 5xx (10 incl. parametrised 500/501/502/503/504/505/599). New mutations M7–M9
(digest verification, client-init boundary, 5xx classification), each verified
load-bearing. M1 totals: **66 unit + 9 mutation (9/9 killed)** — *FIX1 historical
results; superseded by §12*.

## 11. FIX2 final review close-out (A–D)

| # | Severity | Finding | Fix |
|---|---|---|---|
| FIX2-A | (R6 follow-up) | `allow_test_user_agent=True` could still drive the default real HTTP client | `TEST_USER_AGENT` + `client=None` now raises `ValueError` at construction, before any request. Fake-client offline use preserved. Guarantees only that the default network path is blocked; does not claim to detect whether an injected client is a real network client. |
| FIX2-B | (M8) | M8 mutation merely re-ran the original | Replaced with a real mutant `_NoInitBoundaryClient` (construction hoisted outside try/except). Original → `CLIENT_INIT_ERROR`; mutant → `RuntimeError` escapes. Test asserts both sides. |
| FIX2-C | (M9) | M9 mutation only emptied `RETRYABLE_STATUSES`; classification branch still present | Replaced with a real mutant `_No5xxBranchClient` (500–599 branch removed). Original 501/505/599 → `SERVER_ERROR`; mutant → `HTTP_ERROR`. Retry policy tested separately (`test_m9_retry_policy_is_separate_from_classification`). |
| FIX2-D | (R9) | Final docs SHA / test counts out of sync | All checkpoint docs aligned to the actual remote branch HEAD; stale `2962`/`44 unit` numbers replaced with this run's real results; pre-existing collection error reported separately. |

Recorded mutation results (original vs mutant):

| Mutation | Original | Mutant | Killed |
|---|---|---|---|
| M8 init boundary | `CLIENT_INIT_ERROR` (no raise) | `RuntimeError` escapes | yes |
| M9 5xx classification (501/505/599) | `SERVER_ERROR` | `HTTP_ERROR` | yes |

FIX2-A guard verified load-bearing by removing it: the
`test_fix2a_test_user_agent_blocked_from_default_client` test then fails.
M1 totals after FIX2: **69 unit + 10 mutation (10/10 killed)** — *FIX2 historical
results; superseded by §12*.

## 12. FIX3 final review close-out (M3 404 missing-vs-error)

| # | Severity | Finding | Fix |
|---|---|---|---|
| FIX3-A | (M3) | `test_m3_404_not_treated_as_success` only exercised the original; the dedicated 404 branch was never removed, so the mutation was not load-bearing | Replaced with a real mutant `_No404BranchClient` (404 branch removed; 404 falls through to `HTTP_ERROR`). The test compares original vs mutant and fails if the original loses its dedicated 404 classification. Added `test_m3_404_distinct_from_403_429_5xx` so 404 stays distinct from 403/429/5xx. |
| FIX3-B | (docs) | Test totals not clearly staged by fix | FIX1 (§10) labelled historical 66 unit + 9 mutation; FIX2 (§11) 69 unit + 10 mutation; FIX3 (§12) recorded after fresh execution. Full-suite collection error kept as a separate error (not reported as zero errors). |

Recorded 404 behaviour (original vs mutant):

| Case | status | is_missing | is_acquisition_failure | ok |
|---|---|---|---|---|
| Original 404 | `NOT_FOUND` | True | False | False |
| Mutant 404 (branch removed) | `HTTP_ERROR` | False | True | False |

404 remains distinct: 403 → `FORBIDDEN`, 429 → `RATE_LIMITED`, 500/503 →
`SERVER_ERROR`, and only 404 is `is_missing`. Removing the production 404 branch
makes both M3 tests fail; restoring it passes.

FIX3 totals (fresh execution): **69 unit + 11 mutation (11/11 killed)**.
`tests/audit/` **326 passed**. Full suite **2992 passed, 25 skipped, 1 error**
(the pre-existing unrelated `scripts/test_phase1_refactoring.py::test_share_count`
setup error — `fixture 'ticker' not found` — reported separately, not counted as
zero errors).

## 13. FIX4 final assertions + SHA documentation

| # | Finding | Fix |
|---|---|---|
| FIX4-A | Mutant branch of `test_m3_404_not_treated_as_success` asserted status, `is_missing`, `ok` but not `is_acquisition_failure`, so the complete missing-vs-failure distinction was not enforced on the mutant side | Added `assert m.is_acquisition_failure is True` (mutant). Both sides now assert all four properties: original (`NOT_FOUND`, missing=True, acquisition_failure=False, ok=False) and mutant (`HTTP_ERROR`, missing=False, acquisition_failure=True, ok=False). |
| FIX4-B | Docs called the FIX3 code commit the "branch tip" | Six state docs now distinguish the **FIX3 code commit** `ccc0e1e1a8967f34266674952fc1337f5411d116` from the branch HEAD immediately after FIX4 `b31b6ae143ae90a66f890afc18a92ea657e549d5` (historical at that stage; later superseded as the current tip by FIX5 then FIX6 — see §14–§16). |

FIX4 totals (fresh execution): **69 unit + 11 mutation (11/11 killed)**.
`tests/audit/` **326 passed**. Full suite **2992 passed, 25 skipped, 1 error**
(the same pre-existing unrelated setup error, reported separately).

## 14. FIX5 exact authoritative branch tip (documentation-only; historical)

Exact SHA record, verbatim (do not rely on a command or another report):

- FIX3 code commit = `ccc0e1e1a8967f34266674952fc1337f5411d116` (code/test only — **not** the branch tip)
- FIX4 commit = `b31b6ae143ae90a66f890afc18a92ea657e549d5` (historical; remote HEAD immediately after FIX4 = same SHA, **not** the current tip)
- FIX5 commit = `d9f25eccefce2e09fc5b48e55b72d7d5cbd152a1` (historical; remote HEAD immediately after FIX5 = same SHA, **not** the current tip)
- FIX6 commit = `20fbc116a9e55427446e0d630a0d2cbd3eedbe90` (current authoritative remote branch HEAD = same SHA)
- FIX7 commit = `8c2e7d06dac08c19014c00c234ed534306f6fea2` (this documentation commit; actual branch tip = `git ls-remote origin refs/heads/agent/reverse-dcf-stress-test`, verified after push)
- Main remains = `730702d772c56c3ec1150dce4a79f58e9afcb76d`

No production code or test logic changed. Test totals unchanged (69 unit + 11
mutation; `tests/audit/` 326; full suite 2992 passed, 25 skipped, 1 separate
pre-existing setup error).

## 15. FIX6 historical FIX4 HEAD vs FIX5 HEAD (documentation-only; historical)

Chronology corrected at FIX6 time so no record called the FIX4 SHA the current
tip. Note: FIX6 itself then advanced the branch to `20fbc11`, so FIX5 is now
historical too — see §16 for the current tip.

- **Historical — FIX4 completion:** FIX4 commit `b31b6ae143ae90a66f890afc18a92ea657e549d5`; remote branch HEAD immediately after FIX4 = same SHA.
- **Historical — FIX5 completion:** FIX5 documentation commit `d9f25eccefce2e09fc5b48e55b72d7d5cbd152a1`; remote branch HEAD immediately after FIX5 = same SHA.
- **FIX3:** remains a code/test commit only (`ccc0e1e1a8967f34266674952fc1337f5411d116`), not the branch tip.

Documentation-only; no production code or test logic changed; historical test
results not rewritten.

## 16. FIX7 FIX6 is the current remote HEAD (documentation-only)

Independent review of FIX6 found the docs still called FIX5 `d9f25ec` the current
remote HEAD, even though FIX6 advanced the branch to `20fbc11`. Corrected
chronology (exact full SHAs):

- **Historical — FIX4 completion:** FIX4 commit `b31b6ae143ae90a66f890afc18a92ea657e549d5`; remote HEAD immediately after FIX4 = same SHA.
- **Historical — FIX5 completion:** FIX5 commit `d9f25eccefce2e09fc5b48e55b72d7d5cbd152a1`; remote HEAD immediately after FIX5 = same SHA.
- **Current — FIX6 completion:** FIX6 commit `20fbc116a9e55427446e0d630a0d2cbd3eedbe90`; **current authoritative remote branch HEAD = same SHA** (FIX5 is no longer current).
- **FIX7 record:** FIX7 commit `8c2e7d06dac08c19014c00c234ed534306f6fea2`; this documentation commit cannot embed its own SHA, so the actual branch tip = `git ls-remote origin refs/heads/agent/reverse-dcf-stress-test` (verified after push).
- **FIX3:** `ccc0e1e1a8967f34266674952fc1337f5411d116` — code/test commit only, not a branch tip.
- **Main:** `730702d772c56c3ec1150dce4a79f58e9afcb76d` (untouched).

Documentation/chronology fix only — **not** a code or test fix. Historical test
counts not rewritten (69 unit + 11 mutation; `tests/audit/` 326; full suite 2992
passed, 25 skipped, 1 separate pre-existing setup error).
