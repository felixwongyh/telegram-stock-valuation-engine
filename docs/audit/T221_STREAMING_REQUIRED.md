# T221 — Require Streaming Inside fetch_raw_bounded; Remove the Unbounded GET Fallback

## Change
`data/sec_edgar_client.py`:
- `SecFetchStatus` gains `STREAMING_UNAVAILABLE` (narrow, explicit failure status).
- `_bounded_once()` now refuses a client without a **callable** `stream` with `STREAMING_UNAVAILABLE` **before** any
  request. The former `client.get()` fallback (which materialized `response.content` before enforcing the byte bound)
  is removed. The streaming path is unchanged: `stream("GET", …, follow_redirects=False)` → `iter_bytes()` →
  `_accumulate_within_bound` (pre-append bound check, `observed_max <= max_bytes`, no truncated body), redirect
  rejection (3xx / `is_redirect` / `history`), and context-manager cleanup.

## Contract statements (precise)
- `fetch_raw_bounded()` **requires a streaming-capable underlying client** (callable `stream`). A `get`-only client is
  refused with `STREAMING_UNAVAILABLE`; `get()` is never called.
- **No `get()` fallback exists in the bounded path.**
- **Legacy `fetch_raw()` is unchanged** for unrelated callers (`_fetch()` untouched).
- The **application accumulation buffer is bounded**; **no whole-HTTP-stack memory cap is claimed** — HTTP-library
  internal buffers are outside this guarantee.
- This does **not** establish SEC-origin authentication and does **not** complete Tier-2 verification.

## Tests (independently executed)
- `tests/test_t219_bounded_transport.py`: get-only client refused (`STREAMING_UNAVAILABLE`); get-only `get()` never
  called; non-callable `stream` attribute refused without calling `get()`; streaming response context manager closed
  after oversized; exact-limit OK; one-byte-over and oversized-chunk refused without appending the crossing chunk;
  redirects 301/302/**303**/307/308 refused; `is_redirect` flag / followed `history` refused.
- `tests/test_t218_filing_artifact_bundle.py`: bundle fixture upgraded to a streaming `_FakeHTTP` (so bundle tests
  exercise the streaming path); end-to-end **get-only** `SecEdgarClient` → bundle refused (`INDEX_FETCH_FAILED`,
  `STREAMING_UNAVAILABLE`) and `get()` never called.

## Results
- T218 + T219: **82 passed**.
- Focused regression (T202–T205, T210, T64): **221 passed**.
- Full suite: **6333 passed / 25 skipped / 0 failed**.
- `ruff check --select E4,E7,E9,F` on changed Python files: **All checks passed**.

## Scope
Narrow transport-contract fix only. No change to provenance, signing, qualification, valuation, dashboard, or SOLVED.
No live SEC requests.
