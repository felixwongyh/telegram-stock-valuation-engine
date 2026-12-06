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

- Descriptive `User-Agent` is **required**; a blank UA raises at construction
  (SEC policy requires an identifiable agent).
- Minimum interval between requests defaults to **0.11 s** (~9 req/s, below SEC's
  10 req/s guidance). Configurable.
- `429` and `5xx` are retried with exponential backoff; `403`/`404` are terminal
  (no retry). Retry exhaustion preserves the last error body.

## 4. Status vocabulary

| Status | Meaning | Class |
|---|---|---|
| `OK` | 200 with non-empty, valid-JSON body | success |
| `NOT_FOUND` | 404 — resource does not exist | **missing** |
| `INVALID_REQUEST` | bad CIK/taxonomy/tag, never sent | failure |
| `FORBIDDEN` | 403 | failure |
| `RATE_LIMITED` | 429 (after retries) | failure |
| `SERVER_ERROR` | 500/502/503/504 (after retries) | failure |
| `HTTP_ERROR` | any other non-200 | failure |
| `TIMEOUT` | read/connect timeout | failure |
| `NETWORK_ERROR` | connection/TLS/etc. | failure |
| `MALFORMED_JSON` | 200 but body is not JSON | failure |
| `EMPTY_BODY` | 200 but zero bytes | failure |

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

- `tests/audit/test_t18_a03_m1_sec_fetcher.py` — **44 tests**: success path, UA
  enforcement, every failure mode distinct + non-OK, retry/backoff, terminal
  statuses, input validation, URL construction, write-once storage, append-only
  manifest, divergence detection, corruption detection, determinism.
- `tests/audit/test_t18_a03_m1_sec_fetcher_mutations.py` — **6 mutation tests**,
  each disabling one guard and asserting the defect becomes observable
  (empty-body, malformed-JSON, 404-not-success, write-once, divergence, CIK
  validation). Verified load-bearing by temporarily deleting each guard.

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
