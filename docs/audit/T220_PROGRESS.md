# T220 Progress — Strict Bounded-Transport Requirement + Buffer Bound

## Status
**FIXED** (narrow fail-closed amendment). No production wiring; Tier-2 not complete.

## Baseline
Branch `agent/t18-a03-m5-phase1a-fix2`; HEAD `e377204c23ede9ba9e2937dff4edc774bb8cf1ca`
(parent `01112f958e70b8d912841d3dfe775ccc2ad8deaf`).

## Changes
- `data/filing_artifact_bundle.py`: `fetch_filing_artifact_bundle` requires a **callable `fetch_raw_bounded`** (else
  `TRANSPORT_UNAVAILABLE` before any transport call); `_acquire` calls **only** `fetch_raw_bounded` — the `fetch_raw`
  fallback is removed. `SecEdgarClient.fetch_raw` unchanged.
- `data/sec_edgar_client.py`: new `_accumulate_within_bound(chunks, max_bytes)` — checks
  `len(buf)+len(chunk) > max_bytes` **before** appending, so the application buffer never exceeds the cap; crossing chunk
  is not appended, no truncated body. `_bounded_once` streaming path uses it.
- `tests/test_t218_filing_artifact_bundle.py`: stubs use `fetch_raw_bounded`; +4 tests (fetch_raw-only / neither /
  non-callable refused before any call; bounded used and `fetch_raw` never called). 38 total.
- `tests/test_t219_bounded_transport.py`: +6 tests (accumulator exact/crossing/oversized/never-exceeds; end-to-end
  crossing chunk). 37 total.

## Results
- T218 + T219: 78 passed. SEC transport/evidence regressions: 505 passed.
- Full suite: 4471/21 + 183/1 + 1673/3 → **6327 passed / 25 skipped, 0 failed**. Ruff clean.

## Scope confirmation
No production caller; provenance minting, bridge, signer, qualification, valuation, dashboard and SOLVED untouched.
No SEC-origin authentication; Tier-2 not complete.
