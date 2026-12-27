# T218 Progress — SEC Filing Artifact Bundle (acquisition only)

## Status
**FIXED** (isolated acquisition layer). Not wired to production; Tier-2 not complete.

## Baseline
Branch `agent/t18-a03-m5-phase1a-fix2`; HEAD `1f9642e7c852841581bb851acd0c74069be8771e`
(parent `b26799097d1ffdf5aa369e98e120818b88c25455`).

## Phase 0 findings (existing architecture)
- `SecEdgarClient.fetch_raw(url, source_id=...)` preserves arbitrary bytes verbatim and returns a `SecOutcome` with
  `body`, `sha256` (of exact bytes), `url`, `source_id`, `retrieved_at`, `http_status`. It does **not** validate host and
  has **no** size cap; httpx defaults to no redirect following (3xx → HTTP_ERROR).
- Archive URL convention already used in-repo: `https://www.sec.gov/Archives/edgar/data/{cik_int}/{acc_nodash}/…`.
- `filing_evidence.py` infers the instance by a `*_htm.xml` filename pattern; T218 deliberately does **not** reuse that —
  it selects the instance from index `type == "EX-101.INS"`.

## Deliverables
- `data/filing_artifact_bundle.py` — immutable `FilingArtifactIdentity` / `RetrievedFilingArtifact` /
  `FilingArtifactBundle` / `ArtifactBundleRefusal` / `FilingArtifactBundleResult`; `fetch_filing_artifact_bundle()`.
  Reuses `fetch_raw`; adds host/path validation, size cap, metadata-driven selection, CIK/accession binding, and a
  recomputed-digest / source-id / url check. Fail-closed: every refusal returns `bundle=None`.
- `tests/test_t218_filing_artifact_bundle.py` — 34 offline tests.
- Docs: `T218_SEC_ARTIFACT_BUNDLE.md`, `T218_PROGRESS.md`.

## Results
- T218: 34 passed. Targeted regressions: 445 passed.
- Full suite: 4427/21 + 183/1 + 1673/3 → **6283 passed / 25 skipped, 0 failed**. Ruff clean.

## Scope confirmation
No production caller added. No change to provenance minting, bridge, signer, qualification, valuation or SOLVED.
Tier-2 is **not** implemented; only byte acquisition (1) and artifact identity association (2) are established — not
primary/instance correspondence (3), semantic fact correspondence (4), or SEC-origin authentication (5).

## T219 amendment
`data/sec_edgar_client.py` gains `fetch_raw_bounded` (streaming byte cap + explicit redirect rejection); `_acquire` now
prefers it and maps `OVERSIZED`→`ARTIFACT_TOO_LARGE`, `REDIRECT`→`REDIRECT_NOT_ALLOWED`, invalid `max_artifact_bytes`→
`INVALID_MAX_BYTES`. See `T219_BOUNDED_TRANSPORT.md` / `T219_PROGRESS.md`. T218 tests: 34; T219 tests: 31; full suite
6314 passed / 25 skipped.

## T220 amendment
T218 now requires a callable `fetch_raw_bounded` (no `fetch_raw` fallback); unsupported clients are refused
(`TRANSPORT_UNAVAILABLE`) before any transport call. Streaming accumulation checks `len(buf)+len(chunk) > max_bytes`
**before** appending, so the application buffer never exceeds the cap. See `T220_STRICT_BOUNDED_TRANSPORT.md`. T218
tests: 38; T219 tests: 37; full suite 6327 passed / 25 skipped.
