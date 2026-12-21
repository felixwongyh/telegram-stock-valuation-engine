# T219 Progress — Bounded Raw Transport + Redirect Rejection

## Status
**FIXED** (transport hardening). No production wiring; Tier-2 not complete.

## Baseline
Branch `agent/t18-a03-m5-phase1a-fix2`; HEAD `01112f958e70b8d912841d3dfe775ccc2ad8deaf`
(parent `1f9642e7c852841581bb851acd0c74069be8771e`).

## Changes
- `data/sec_edgar_client.py`:
  - `DEFAULT_MAX_RAW_BYTES`; `SecFetchStatus.OVERSIZED` / `SecFetchStatus.REDIRECT`; `_validate_max_bytes`.
  - `fetch_raw_bounded(url, *, source_id=None, max_bytes=…)` + `_fetch_bounded` / `_bounded_once` / `_non_200` /
    `_is_redirect`: streaming byte cap (`client.stream(...).iter_bytes()`, stop when exceeded), explicit redirect
    refusal (3xx / `is_redirect` / followed `history`), `follow_redirects=False`, retry/throttle parity, cleanup via the
    stream context manager. `fetch_raw` and its callers unchanged.
- `data/filing_artifact_bundle.py`: `RefusalCode.INVALID_MAX_BYTES` / `REDIRECT_NOT_ALLOWED`; up-front
  `max_artifact_bytes` validation; `_acquire` prefers `fetch_raw_bounded` and maps `OVERSIZED`/`REDIRECT`.
- `tests/test_t218_filing_artifact_bundle.py`: redirect assertion updated to `REDIRECT_NOT_ALLOWED`.
- `tests/test_t219_bounded_transport.py`: 31 new offline tests.

## Results
- T219 + T218: 65 passed. SEC transport/evidence regressions: 492 passed.
- Full suite: 4458/21 + 183/1 + 1673/3 → **6314 passed / 25 skipped, 0 failed**. Ruff clean.

## Scope confirmation
No production caller; provenance minting, bridge, signer, qualification, valuation, dashboard and SOLVED untouched.
No SEC-origin authentication; Tier-2 not complete.

## T220 amendment
Streaming accumulation checks the cap before appending (`_accumulate_within_bound`; buffer never exceeds `max_bytes`).
T218 requires a callable `fetch_raw_bounded` and refuses unsupported clients before any transport call. See
`T220_STRICT_BOUNDED_TRANSPORT.md` / `T220_PROGRESS.md`. Full suite 6327 passed / 25 skipped.
