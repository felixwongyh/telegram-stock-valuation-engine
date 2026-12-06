# T12 — Data / Cache Isolation

TEST ID: T12
TEST NAME: Frozen-snapshot reproducibility guards
TEST DATE: 2026-12-03
GIT COMMIT: fa5f5e0 (+ this suite)
FILE: `tests/stress/test_t12_cache_isolation.py`

TEST OBJECTIVE:
A benchmark result is reproducible only if its inputs are frozen. Two ways that
breaks: a frozen run silently fetching live data, and a read destroying an
archival input.

RESULT: `22 passed`.

COVERED:
- Pinned snapshot id returned verbatim; unpinned resolves to today (UTC).
- Malformed pin (`2026-11-23`, `2026123`, `abcdefgh`, `2026132a`) raises
  `FrozenSnapshotMissError` instead of silently falling back to the clock — a
  typo must never select live data.
- `is_archival_cache()` true when either a snapshot is pinned OR
  `UVE_FREEZE_CACHE` is truthy (`1/true/yes/on`, case-insensitive), false for
  `0/false/no/off/""/"  "`.
- A frozen miss on an uncached ticker surfaces `failure_kind="frozen_miss"` and
  `FrozenSnapshotMissError` in `fetch_error`, with no status produced.
- The TTL-delete guard: archival => never delete; unpinned+unfrozen => recycle.

## SAFETY NOTE — the test that proves "we don't delete the input" must not delete the input

`data/providers.py` documents a real incident: reading `AMD_20261123.json`
without `UVE_FREEZE_CACHE` deleted it, because the 4h TTL saw an old mtime and
called `os.remove` on a pinned benchmark file.

The delete-guard test therefore does NOT age a real snapshot. It exercises the
exact guard predicate against a temp file and asserts the delete branch is
unreachable whenever either archival flag is set. The real cache is never
mutated — verified after the run: all 50 files still present.

BUGS DISCOVERED: none in product code. Both guards (raise-on-miss, archival
protection) are correct and now pinned by tests.

FALSE SOLVED COUNT: 0.

REMAINING RISKS: the guards are exercised via their predicates and via one real
`collect()` miss; a full "freeze, delete, re-read" integration test would need a
sandboxed cache root, which `YahooFinanceProvider` does not currently expose.

NEXT ACTION: T11 — full regression + final report.
