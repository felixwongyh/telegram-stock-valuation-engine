# T220 — Strict Bounded-Transport Requirement (T218) + Buffer-Bound Fix

**Verdict: FIXED.** Two narrow fail-closed gaps in the T219 bounded transport are closed. No redesign of the SEC
transport. **Tier-2 is not complete; SEC-origin authentication is not established.**

Baseline: branch `agent/t18-a03-m5-phase1a-fix2`, HEAD `e377204c23ede9ba9e2937dff4edc774bb8cf1ca`
(parent `01112f958e70b8d912841d3dfe775ccc2ad8deaf`).

---

## Issue 1 — T218 no longer falls back to `fetch_raw`
`data/filing_artifact_bundle.py`:
- `fetch_filing_artifact_bundle()` now requires `callable(getattr(client, "fetch_raw_bounded", None))`. A client that
  exposes **only `fetch_raw`**, **neither method**, or a **non-callable `fetch_raw_bounded`** is refused with
  `RefusalCode.TRANSPORT_UNAVAILABLE` **before any network/transport call** (the check precedes URL construction and any
  fetch).
- `_acquire()` calls **only** `client.fetch_raw_bounded(url, source_id=…, max_bytes=…)`; the `fetch_raw` fallback is
  removed. `_acquire` also re-guards on a callable `fetch_raw_bounded` (defence in depth) and refuses without calling.
- `SecEdgarClient.fetch_raw` itself and its unrelated callers (submissions binder, share-fact producer, filing-share
  extractor) are unchanged.

The existence of a `fetch_raw` method is **not** treated as satisfying the bounded-transport contract.

## Issue 2 — oversize chunk is not appended to the buffer
`data/sec_edgar_client.py` adds a pure helper `_accumulate_within_bound(chunks, max_bytes) -> (ok, body, observed_max)`:
before appending it checks `len(buf) + len(chunk) > max_bytes`; on the first chunk that would cross the cap it stops
**without appending any part of that chunk** and returns `(False, b"", observed_max)` (never a truncated body).
`observed_max` is the largest the buffer reached and is always `<= max_bytes`.

The streaming path in `_bounded_once` uses this helper, so the application-owned accumulation buffer never exceeds
`max_bytes`. Exact-limit bodies still succeed; one-byte-over bodies are refused. Response cleanup still happens via the
`client.stream(...)` context manager.

**Distinction:** only the application accumulation is bounded. The HTTP library may hand over a chunk larger than the
remaining allowance; its internal network buffers are outside this function's control. This task does not claim a strict
memory cap on the entire HTTP stack.

## Tests
- `tests/test_t218_filing_artifact_bundle.py` (38 total, +4 T220): fetch_raw-only client refused before any call; no-
  transport client refused; non-callable `fetch_raw_bounded` refused; a client with both methods is served via
  `fetch_raw_bounded` and `fetch_raw` is **never** called (asserted).
- `tests/test_t219_bounded_transport.py` (37 total, +6 T220): `_accumulate_within_bound` exact-limit success; crossing
  chunk not appended (`body == b""`, `observed == 10`); oversized first chunk not appended (`observed == 0`); buffer never
  exceeds cap across parametrized chunk shapes; end-to-end streaming crossing chunk yields `OVERSIZED`, `body is None`,
  only the crossing chunk is read (`consumed == 20`, third chunk never iterated), response closed.
- Existing T219 redirect/followed-history/cross-host/oversized tests and existing T218 bundle tests remain passing.

## Validation (exact commands / results)
- `pytest tests/test_t218_filing_artifact_bundle.py tests/test_t219_bounded_transport.py` → **78 passed**.
- SEC transport/evidence regressions (T218 + T219 + `test_t47`, `test_t64`, `test_t169`, `test_t93`,
  `test_filing_instance_facts`, `test_filing_evidence`, `test_sec_segment_xbrl`, `tests/audit/test_t18_a03_m1_sec_fetcher`)
  → **505 passed**.
- Full suite: top-level **4471 / 21**, stress **183 / 1**, audit **1673 / 3** → **6327 passed / 25 skipped, 0 failed**.
- `ruff check --select E4,E7,E9,F` on the two changed modules + two test files → **All checks passed**.

## Remaining limitations
- **T221:** `fetch_raw_bounded()` now REQUIRES a streaming-capable HTTP client (a callable `stream`). A `get`-only
  client is refused with `STREAMING_UNAVAILABLE` — there is no unbounded `get()` fallback in the bounded path. The
  default `httpx.Client` qualifies. Legacy `fetch_raw()` is unchanged for unrelated callers.
- The application accumulation buffer is bounded (`_accumulate_within_bound`, `observed_max <= max_bytes`); this is
  **not** a whole-HTTP-stack memory cap — HTTP-library internal buffers are outside this guarantee.
- No SEC-origin authentication; a 200 + SHA-256 is not proof SEC served the bytes. Tier-2 is not complete.

## Scope confirmation
No production wiring; no change to provenance minting, evidence bridge, signer, qualification, valuation, dashboard or
SOLVED.
