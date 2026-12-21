# T218 — Controlled SEC Filing Artifact Bundle (acquisition only)

**Verdict: FIXED.** Delivers an isolated, fail-closed acquisition layer that retrieves and preserves one original filing's
artifact chain — `index.json` → primary document → XBRL instance — with exact source identity and byte-level integrity.

**Tier-2 is NOT complete after T218.** This task does **not** authenticate SEC origin, does **not** prove filing identity
beyond the requested CIK/accession binding, does **not** verify primary-document/instance semantic correspondence, does
**not** verify parsed-fact correctness, and is **not** wired to production qualification or SOLVED.

Baseline: branch `agent/t18-a03-m5-phase1a-fix2`, HEAD `1f9642e7c852841581bb851acd0c74069be8771e`
(parent `b26799097d1ffdf5aa369e98e120818b88c25455`).

---

## Acquisition flow
`fetch_filing_artifact_bundle(client, *, cik, accession, form, max_artifact_bytes=...)`:
1. Validate CIK (`SecEdgarClient.normalize_cik` → 10-digit), accession (`\d{10}-\d{2}-\d{6}`), form (non-empty, no `/`
   → amendments rejected, not `EX-101.INS`).
2. Fetch `https://www.sec.gov/Archives/edgar/data/{cik_int}/{acc_nodash}/index.json` via the existing transport
   (`SecEdgarClient.fetch_raw`, raw bytes preserved).
3. Validate index identity: `directory.name == accession`, `directory.parent-dir == cik_int` (when present); parse
   `directory.item`.
4. Select exactly one primary document (`item.type == form`) and exactly one XBRL instance (`item.type == "EX-101.INS"`)
   from **index metadata** (no filename-pattern inference).
5. Build document URLs from the *requested* CIK/accession; validate host/path; fetch primary then instance.
6. Assemble an immutable `FilingArtifactBundle` (or refuse the whole bundle).

## Artifact identity contract (`FilingArtifactIdentity`, immutable)
Binds: `cik` (10-digit), `accession` (dashed), `role` (INDEX / PRIMARY_DOCUMENT / XBRL_INSTANCE), exact `url`,
`sha256` (**recomputed from the exact bytes**), `byte_length`, `source_id` (acquisition-path-constructed
`sec:artifact:{cik}:{accession}:{role}`), `retrieved_at`, `http_status`, `filename`, and the selected index item metadata
(`index_name`/`index_type`/`index_size`/`index_last_modified`) so later correspondence checks have exact provenance.

`RetrievedFilingArtifact` = `(identity, body: bytes)`. `FilingArtifactBundle` holds the three artifacts with distinct typed
fields; `__post_init__` re-verifies roles, CIK/accession binding, `sha256 == sha256(body)`, `byte_length == len(body)`,
and that primary ≠ instance (filename and URL). A tampered artifact cannot form a bundle (`ValueError`). All models are
frozen; bytes are immutable.

## Transport trust assumptions
- Reuses `data/sec_edgar_client.SecEdgarClient.fetch_raw` — the existing controlled transport. No new transport layer.
- The transport does not validate host and has no size cap; T218 adds both (below).
- The transport's own `sha256` is **not** trusted: T218 recomputes `hashlib.sha256(body)` and refuses on mismatch.
- The transport's `source_id`, `url`, `retrieved_at`, `http_status` are verified against the acquisition-path expectations;
  a caller cannot supply a digest or source id (no such parameters exist).
- httpx defaults to **no redirect following**; a 3xx is a non-OK outcome and is refused (no cross-host substitution).

## URL / path validation
- Fixed base `https://www.sec.gov/Archives/edgar/data/{cik_int}/{acc_nodash}/…`; host must be `www.sec.gov`, scheme
  `https`, and the path must start with the expected `…/{cik_int}/{acc_nodash}/` prefix (`_is_expected_archive_url`).
- Document filenames from `index.json` must be a single safe segment (`^[A-Za-z0-9._-]+$`, not `.`/`..`, no `/`/`\`) →
  traversal is refused (`UNSAFE_ARCHIVE_PATH`).
- URLs are never taken from `index.json` (it carries only filenames); the instance is never inferred from a filename
  pattern — only `item.type == "EX-101.INS"` selects it.

## Failure / refusal vocabulary (`RefusalCode`)
`INVALID_CIK`, `INVALID_ACCESSION`, `INVALID_FORM`, `AMENDMENT_NOT_SUPPORTED`, `ACCESSION_MISMATCH`,
`ACCESSION_CIK_MISMATCH`, `UNSAFE_ARCHIVE_PATH`, `UNEXPECTED_HOST`, `INDEX_FETCH_FAILED`, `INDEX_EMPTY_BODY`,
`INDEX_MALFORMED_JSON`, `INDEX_MISSING_DIRECTORY`, `MISSING_PRIMARY_DOCUMENT`, `AMBIGUOUS_PRIMARY_DOCUMENT`,
`MISSING_XBRL_INSTANCE`, `AMBIGUOUS_XBRL_INSTANCE`, `PRIMARY_INSTANCE_COLLISION`, `PRIMARY_FETCH_FAILED`,
`PRIMARY_EMPTY_BODY`, `INSTANCE_FETCH_FAILED`, `INSTANCE_EMPTY_BODY`, `ARTIFACT_TOO_LARGE`, `DIGEST_MISMATCH`,
`SOURCE_IDENTITY_MISSING`, `SOURCE_IDENTITY_MISMATCH`, `URL_MISMATCH`, `TRANSPORT_UNAVAILABLE`, `TRANSPORT_ERROR`.
Every refusal returns `FilingArtifactBundleResult(refusal=…)` with `bundle=None` — **never a partial bundle**.

## Byte integrity
- Exact response bytes are retained in the artifact; `sha256` and `byte_length` are derived from those bytes.
- `max_artifact_bytes` (default 32 MiB) bounds each artifact; oversized bodies are refused (`ARTIFACT_TOO_LARGE`).
- Empty bodies are refused per role (`*_EMPTY_BODY`).

## The five distinctions (what T218 does vs does not establish)
1. **Successful byte acquisition** — established (bytes + recomputed SHA-256 + length).
2. **Artifact identity association** — established (role + CIK/accession + exact URL + index metadata bound).
3. **Primary-document / instance correspondence** — **NOT** established (only that both were selected from the same
   accession index and fetched by exact URL).
4. **Semantic fact correspondence** — **NOT** established (no Inline XBRL extraction / concept matching).
5. **SEC-origin authentication** — **NOT** established (a 200 + hash is not cryptographic proof SEC served it).

Completion of (1) and (2) does not prove (3), (4) or (5).

## Test coverage (`tests/test_t218_filing_artifact_bundle.py`, 34 tests, offline)
- Valid bundle: three artifacts, roles, CIK/accession binding, exact SHA-256/byte-length/URL/source-id, index metadata
  preserved; immutability (frozen models; tampered artifact cannot form a bundle).
- Refusals: invalid CIK, invalid accession, amendment form, accession/CIK mismatch (`parent-dir`), index `directory.name`
  mismatch, non-OK index, empty index, malformed JSON, missing directory, redirect (302), missing/ambiguous primary,
  missing/ambiguous instance, path traversal, primary/instance collision, unexpected host (helper + end-to-end),
  oversized, empty primary, primary fetch failure, instance fetch failure.
- Transport trust: digest mismatch, source-id missing/mismatch, URL mismatch, transport unavailable, transport raising.
- Substitution resistance: caller cannot supply digest/source-id; index-from-other-accession refused whole; no partial
  bundle on instance failure.

## Validation (exact commands / results)
- `pytest tests/test_t218_filing_artifact_bundle.py` → **34 passed**.
- Targeted regressions (T218 + `test_t47`, `test_t64`, `test_t169`, `test_filing_instance_facts`, `test_filing_evidence`,
  `test_sec_segment_xbrl`, `test_t100`, `test_t188`, `test_t191`) → **445 passed**.
- Full suite: top-level **4427 / 21**, stress **183 / 1**, audit **1673 / 3** → **6283 passed / 25 skipped, 0 failed**.
- `ruff check --select E4,E7,E9,F` on the two new Python files → **All checks passed**.

## Known limitations
- No durable on-disk persistence in T218 (bytes retained in-memory in the immutable bundle); persistence via
  `SecRawEvidenceStore` is a later wiring concern.
- Primary/instance selection relies on EDGAR index `type` equality; filings whose index metadata does not expose the form
  or `EX-101.INS` are conservatively refused (fail closed).
- The existing `reportDate == period_end` conservative rule lives in the T202 binder (submissions); T218 does not weaken
  it and does not re-derive it (index.json carries no report date).
- No amendment support (original filings only), by design.

## Why this is not yet Tier-2 provenance
T218 preserves the original artifact bytes and binds them to CIK/accession/role with a recomputed digest — necessary but
not sufficient. It does not authenticate SEC origin, does not prove the primary document and instance describe the same
period/facts, and does not verify any parsed value. Tier-2 requires the semantic correspondence and origin controls that
are explicitly out of scope here.

## T219 transport-boundary hardening amendment
Two gaps are closed in `data/sec_edgar_client.py` (new `fetch_raw_bounded`) and consumed here by `_acquire`:
(1) **bounded reading** — the byte cap is enforced *while streaming* (`client.stream(...).iter_bytes()`), stopping as soon
as `max_artifact_bytes` is exceeded, so an oversized body is never fully materialized; (2) **explicit redirect rejection**
— 3xx responses, an `is_redirect` flag, or any followed redirect (`history`) are refused (`REDIRECT` → `REDIRECT_NOT_ALLOWED`)
regardless of the HTTP client's `follow_redirects` default. Invalid `max_artifact_bytes` (bool/≤0/non-int) is refused
(`INVALID_MAX_BYTES`). See `T219_BOUNDED_TRANSPORT.md`. T218 tests: 34 (one redirect assertion updated to
`REDIRECT_NOT_ALLOWED`).

## T220 strict bounded-transport requirement amendment
T218 acquisition now **requires a callable `fetch_raw_bounded`**; the `fetch_raw` fallback is removed. A client lacking a
callable `fetch_raw_bounded` (only `fetch_raw`, neither method, or a non-callable attribute) is refused with
`TRANSPORT_UNAVAILABLE` **before any transport call**. `_acquire` calls only `fetch_raw_bounded`.
`SecEdgarClient.fetch_raw` and its unrelated callers are unchanged. See `T220_STRICT_BOUNDED_TRANSPORT.md`. T218 tests: 38.
