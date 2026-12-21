# T221 Progress — Streaming Required in fetch_raw_bounded; GET Fallback Removed

## Status: DONE

## Starting point
Branch `agent/t18-a03-m5-phase1a-fix2`; HEAD `98dab20be951547bf62f25cf9252b477dadd1ab1` (parent `e377204`).

## Changes (authorized files only)
- `data/sec_edgar_client.py`:
  - `SecFetchStatus.STREAMING_UNAVAILABLE` added.
  - `_bounded_once()`: `if not callable(stream): return STREAMING_UNAVAILABLE` (before any request); removed the
    `client.get()` / `response.content` fallback entirely.
- `tests/test_t219_bounded_transport.py`: replaced the two removed-fallback tests with T221 refusal tests
  (get-only refused, `get()` never called, non-callable `stream` refused, context closed after oversized); added
  HTTP 303 to the redirect parametrize.
- `tests/test_t218_filing_artifact_bundle.py`: `_FakeHTTP` upgraded with a streaming `stream()` + `_StreamCtx`;
  added end-to-end get-only refusal test (bundle refused, `get()` never called).
- Docs: `T220_STRICT_BOUNDED_TRANSPORT.md` limitation updated; added `T221_STREAMING_REQUIRED.md` + this file.

## Behaviour preserved
- Legacy `fetch_raw()` and `_fetch()` unchanged.
- T218 bundle API unchanged (still requires `fetch_raw_bounded`).
- Provenance / signing / qualification / valuation / dashboard / SOLVED untouched.
- Application buffer bound unchanged; no whole-HTTP-stack memory cap claimed.

## Validation (executed)
- `pytest tests/test_t218_filing_artifact_bundle.py tests/test_t219_bounded_transport.py` → **82 passed**.
- `pytest` focused regression (T202–T205, T210, T64) → **221 passed**.
- Full suite → **6333 passed / 25 skipped / 0 failed**.
- `ruff check --select E4,E7,E9,F` on changed Python files → **All checks passed**.
- No live SEC requests.

## Explicit non-claims
Does not establish SEC-origin authentication; does not complete Tier-2; no signer key; no SOLVED/qualification change.
