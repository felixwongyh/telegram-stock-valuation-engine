# T219 — Bounded Raw Transport + Explicit Redirect Rejection

**Verdict: FIXED.** Two transport-boundary gaps in the T218 acquisition path are closed, without changing T218's
acquisition semantics. Transport-hardening only; **Tier-2 is not complete and SEC-origin authentication is not
established.**

Baseline: branch `agent/t18-a03-m5-phase1a-fix2`, HEAD `01112f958e70b8d912841d3dfe775ccc2ad8deaf`
(parent `1f9642e7c852841581bb851acd0c74069be8771e`).

---

## 1. Bounded response acquisition (`SecEdgarClient.fetch_raw_bounded`)
New method on the existing transport (not a new transport). It reads the response **incrementally**:

- When the HTTP client exposes `stream` (the default `httpx.Client` does), it uses
  `client.stream("GET", url, headers=…, follow_redirects=False)` and iterates `resp.iter_bytes()`, accumulating into a
  `bytearray`; it returns `OVERSIZED` the moment `len(buf) > max_bytes`, **before** the rest of the body is read. The
  `with` block guarantees the response is closed on success, oversized refusal, redirect refusal and exceptions.
- When the client exposes only `get()` (some injected fakes), it falls back to `get()` and enforces the cap on the
  **actual received** `resp.content` length (still a hard cap, but not streaming — see limitations).
- `Content-Length` is **never** consulted; only the counted received bytes decide. A misleading/absent header cannot
  bypass or weaken the cap.
- Bytes within the limit are preserved verbatim; `sha256`/`byte_len` are computed from the exact bytes (`SecOutcome`
  semantics unchanged). A truncated body is never returned as success.
- Retry/throttle behaviour mirrors the existing `_fetch` (5xx/429 retried with backoff; others terminal). The cap and
  redirect checks are terminal (never retried).

**Bound applies to received bytes (streaming) and therefore also to retained bytes** for streaming-capable clients.

## 2. Explicit redirect rejection
Redirects are refused, not followed:

- The streaming request is issued with `follow_redirects=False` explicitly (not relying on the client default).
- `_is_redirect(resp, code)` refuses on **any** of: a 3xx status, an `is_redirect` flag, or a non-empty `history`
  (which is how httpx reports a redirect the client followed internally even when the final status is 200).
- Therefore a direct 3xx, an auto-follow configuration, and a cross-host redirect all yield `SecFetchStatus.REDIRECT`
  (mapped by T218 to `REDIRECT_NOT_ALLOWED`); no artifact bytes are accepted. The requested URL identity is preserved.

## 3. Invalid size limits
`fetch_raw_bounded` validates `max_bytes` via `_validate_max_bytes`: a `bool`, non-`int`, or `<= 0` returns
`SecFetchStatus.INVALID_REQUEST` (no exception, no silent coercion). T218 additionally validates `max_artifact_bytes`
up front and refuses with `INVALID_MAX_BYTES` before any acquisition.

## 4. T218 integration (`data/filing_artifact_bundle.py`)
`_acquire` prefers `client.fetch_raw_bounded(url, source_id=…, max_bytes=max_artifact_bytes)` when available, else falls
back to `client.fetch_raw(...)`. Status mapping: `OVERSIZED → ARTIFACT_TOO_LARGE`, `REDIRECT → REDIRECT_NOT_ALLOWED`,
`EMPTY_BODY → *_EMPTY_BODY`, other non-OK → `*_FETCH_FAILED`. The post-`len(body)` check is retained as defence in depth.
`fetch_raw` itself is unchanged, so its existing callers (submissions binder, share-fact producer, filing-share extractor)
are unaffected.

## 5. Behaviour with injected HTTP clients
- Streaming-capable client (exposes `stream`) → true bounded streaming + explicit redirect detection (recommended).
- `get`-only client → hard cap on received bytes + 3xx/`history`/`is_redirect` redirect detection, but **not**
  streaming (the body is materialized by the client before the cap is applied).

## 6. Tests (`tests/test_t219_bounded_transport.py`, 31 tests, offline)
Exact-limit success; one-byte-over refused; oversized stopped before full consumption (asserts `consumed < total` and
`resp.closed`); chunked without `Content-Length` bounded; misleading `Content-Length` does not bypass (actual counter
wins); resource cleanup on oversized; within-limit bytes+SHA preserved; empty body refused; direct 301/302/307/308
refused; auto-follow (history) cannot produce bytes; `is_redirect` flag refused; cross-host redirect refused;
non-streaming fallback bounds + redirect; invalid limits refused (client `INVALID_REQUEST` and T218 `INVALID_MAX_BYTES`);
end-to-end valid streaming bundle and end-to-end streaming redirect refusal. `follow_redirects=False` is asserted to be
passed to `stream`.

## 7. Validation (exact commands / results)
- `pytest tests/test_t219_bounded_transport.py tests/test_t218_filing_artifact_bundle.py` → **65 passed** (31 + 34).
- SEC transport/evidence regressions (T219 + T218 + `test_t47`, `test_t64`, `test_t169`, `test_t93`,
  `test_filing_instance_facts`, `test_filing_evidence`, `test_sec_segment_xbrl`, `tests/audit/test_t18_a03_m1_sec_fetcher`)
  → **492 passed**.
- Full suite: top-level **4458 / 21**, stress **183 / 1**, audit **1673 / 3** → **6314 passed / 25 skipped, 0 failed**.
- `ruff check --select E4,E7,E9,F` on the two changed modules + two test files → **All checks passed**.

## 7.1 T218 test adjustment
`tests/test_t218_filing_artifact_bundle.py::test_index_redirect_is_refused` now expects `REDIRECT_NOT_ALLOWED` (was
`INDEX_FETCH_FAILED`) — the redirect is now refused explicitly rather than surfacing as a generic HTTP error.

## 8. Remaining limitations
- True streaming requires a streaming-capable HTTP client (the default `httpx.Client` qualifies). A `get`-only injected
  client enforces the cap only after the client materializes the body.
- Redirect detection for a custom client that follows redirects but does **not** expose `history`/`is_redirect`/a 3xx
  cannot be guaranteed; such a client is outside the supported transport contract.
- No SEC-origin authentication; a 200 + SHA-256 is not proof SEC served the bytes. Tier-2 is not complete.

## 9. Scope confirmation
No production wiring; no change to provenance minting, evidence bridge, signer, qualification, valuation, dashboard or
SOLVED. `fetch_raw` (and its existing callers) unchanged.

## 10. T220 amendment (buffer-bound + strict transport)
- The streaming accumulator now checks `len(buf) + len(chunk) > max_bytes` **before** appending (helper
  `_accumulate_within_bound`), so the application-owned buffer never exceeds `max_bytes`; the crossing chunk is not
  appended and iteration stops. Exact-limit bodies still succeed; one-byte-over bodies are refused. Only the
  application accumulation is bounded — the HTTP library's internal network buffers are not controlled.
- T218 now requires a callable `fetch_raw_bounded` and no longer falls back to `fetch_raw`. See
  `T220_STRICT_BOUNDED_TRANSPORT.md`.
