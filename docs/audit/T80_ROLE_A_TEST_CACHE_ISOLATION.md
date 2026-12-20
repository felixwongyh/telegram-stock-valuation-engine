# T80 — Role A: Isolate Audit Test Cache and Restore Deterministic Regression

Test-infrastructure only. No production valuation change. Baseline
`agent/t18-a03-m5-phase1a-fix2` @ `fd99f4f`; T76/T78 preserved (uncommitted). No
commit/push/merge/PR/deploy.

Governing rule: **宁可少一只 SOLVED，也不能多一只错误的 SOLVED.** Production
Readiness BLOCKED; Live Wiring NOT AUTHORIZED; M5 PROHIBITED.

## 1. Root cause of the cache contamination

The developer's `.cache/yahoo_finance/` held **extra `AMD_*.json`** files
(`AMD_20261123.json` … `AMD_20261216.json`, mtime today) left by pinned/live runs.
These are **not** in the committed fixture manifest
(`tests/fixtures/frozen_20261123`, 50 tickers, no AMD), so the seed script neither
copies nor removes them.

The frozen-snapshot tests read the **real** `.cache`:
- `YahooFinanceProvider._cache_dir` is an **absolute** repo-root path
  (`data/providers.py`, `os.path.dirname(os.path.dirname(__file__))`), not env-configurable.
- `tests/stress/test_t03_data_integrity.py` and `test_t17_universe_vintage.py`
  glob a module-level `CACHE` constant pointing at the same real dir.
- `test_ki05`, `test_provenance_four_tickers` assert `AMD_20261123.json` is **absent**.

So the extra `AMD_20261123.json` changed the pinned universe (51 vs 50), turned the
"AMD has no cached data" expectation into "AMD loads", and made `test_ki05` /
`test_provenance` fail. `test_ki03` additionally depended on the wall-clock date
(cache key = today), which had only AMD files for `20261216`, so `collect()` for
NEE/DUK/SO missed and the WACC-clamp flag was lost.

The seed's `scripts/seed_test_fixtures.main()` **catches** `FixtureError` and
returns 1 (it does not re-raise), so `tests/conftest.py::_seed_frozen_fixtures`
never aborts on drift and never removes extras — the stale files silently
influenced the tests. (WMT/XOM `20261123` in `.cache` also diverge from the
fixtures; the isolation makes that irrelevant too.)

## 2. Exact test-isolation changes

**New `tests/_isolated_cache.py`** — `isolated_frozen_cache()` context manager:
seeds a `tempfile.mkdtemp()` cache from `tests/fixtures/frozen_20261123/yahoo_finance/*_20261123.json`
(no AMD), sets `UVE_SNAPSHOT_ID=20261123` + `UVE_FREEZE_CACHE=1` + `UVE_ISOLATED_CACHE=<temp>`,
monkeypatches `YahooFinanceProvider.__init__` to point `_cache_dir` at the temp dir,
and restores everything (and `rmtree`s the temp dir) on exit. The developer's
`.cache` is never read, written, moved or deleted.

**New `tests/audit/conftest.py`** — autouse module fixture entering
`isolated_frozen_cache()` for every audit module **except** `test_t16_mutation_audit`
(which copies the repo and runs a subprocess; it must seed its own cache).

**New `tests/stress/conftest.py`** — autouse module fixture entering the same
isolation for the stress suite.

**`tests/stress/test_t03_data_integrity.py`** — `CACHE` kept, but `_tickers()` and
the skip guard now use `_cache_dir()`, which returns `UVE_ISOLATED_CACHE` at
**runtime** when set (else the real `CACHE`). Runtime (not import-time) so the
fixture's env is honoured.

**`tests/audit/test_t17_universe_vintage.py`** — `t03.CACHE` → `t03._cache_dir()`
(2 refs), so the re-executed module reads the isolated cache.

**`tests/test_provenance_four_tickers.py`** — `CACHE_DIR` points at the committed
fixtures (canonical, no AMD); `_pin_snapshot` wraps `isolated_frozen_cache()` so
the provider reads the temp copy.

**`tests/test_status_matrix.py`** — `_pin_snapshot_env` wraps
`isolated_frozen_cache()` (replacing the bare `snapshot_pinned`); unused import removed.

**`tests/audit/test_t16_ki_audit.py`** — `test_ki05` asserts against the committed
fixtures (canonical) instead of the mutable `.cache`; the source-string assertion
now expects `_cache_dir().glob(...)`.

**`tests/audit/test_t16_mutation_audit.py`** — `_copy` adds `.cache` to its
`ignore_patterns` (the copied repo starts with no cache); `_run` pops
`UVE_SKIP_FIXTURE_SEED` so the subprocess **seeds** from the committed fixtures.

No production source file was changed.

## 3. Tests added (`tests/test_t80_cache_isolation.py`, 8)

- Isolated cache is outside `.cache`, seeded to the fixture set (50, no AMD).
- Provider `_cache_dir` is redirected to the isolated cache.
- A stale AMD in the real `.cache` does not leak into the isolated cache.
- Snapshot pinned to `20261123` inside isolation.
- Env vars (`UVE_SNAPSHOT_ID`, `UVE_FREEZE_CACHE`, `UVE_ISOLATED_CACHE`) restored.
- Production snapshot behaviour unchanged outside isolation.
- Isolation is deterministic across runs (same file set, no AMD).
- Isolation does not delete or mutate the user's cache (AMD hashes + sample + count).

## 4. Before / after results (same env, no `UVE_SKIP_FIXTURE_SEED`)

| Group | T79 (before) | T80 (after) |
|---|---|---|
| Top-level | 3166 passed / 22 skipped | **3175 passed / 21 skipped** |
| Stress (excl t10) | 165 / 1 skip | **165 / 1 skip** |
| Stress t10 | 18 passed | **18 passed** |
| Audit | 1672 / 3 skip / **1 failed** (`test_ki03`) | **1673 / 3 skip / 0 failed** |
| Mutation audit | baseline not green | **10 passed / 3 skipped** |

The +9 top-level = 8 new T80 tests + 1 formerly-skipped provenance case now running
against the canonical fixtures. **Zero failures.**

## 5. Order / repeat verification

Affected suite (`test_ki_audit`, `test_t17`, `test_t03`, `test_provenance`,
`test_status_matrix`, `test_t80`):

- Order A run 1: **68 passed**
- Order A run 2: **68 passed**
- Order B (reversed): **68 passed**

Stable across order and repeated runs.

## 6. Environment restoration

`tests/test_t80_cache_isolation.py::test_env_vars_are_restored` asserts
`UVE_SNAPSHOT_ID`, `UVE_FREEZE_CACHE`, `UVE_ISOLATED_CACHE` return to their prior
values after `isolated_frozen_cache()` exits. The helper uses `MonkeyPatch().undo()`.

## 7. AMD cache integrity (mandatory)

Six AMD files, hashes **identical before and after** every run
(`sha256sum .cache/yahoo_finance/AMD_*.json` diff empty):

```
4cdab995… AMD_20261123.json   252f341a… AMD_20261212.json
0df3bacc… AMD_20261213.json   530dc486… AMD_20261214.json
61bd35ca… AMD_20261215.json   557f618e… AMD_20261216.json
```

No AMD file was deleted, moved, or overwritten. `.cache` is git-ignored (no
generated cache files are staged/committed).

## 8. T76 / T78 hash preservation

```
analysis/final_qualification.py          62991e6d…  OK
analysis/historical_evidence_snapshot.py 40fd7df0…  OK
analysis/evidence_context_builder.py     b1cdfa67…  OK
models/reverse_dcf.py                    12da38e4…  OK
tests/test_t72_security_identity.py      bfe66bad…  OK
tests/test_t76_snapshot_security_identity.py 748ff944…  OK
tests/test_t78_final_qualification_snapshot.py 68fefd14…  OK
```

## 9. Ruff

`ruff check --select E4,E7,E9,F` on every touched file → **All checks passed.**
(Two pre-existing unused `import os` in `test_t16_ki_audit.py` /
`test_status_matrix.py` — only present inside strings/comments — were removed while
editing those files.)

## 10. Remaining failures

**None.** No AMD-cache-dependent failure, no snapshot-pin-dependent failure in a
test that should be deterministic, no new failure, no production behaviour change.

Note (not a failure): `.cache` holds extra AMD files and divergent
`WMT/XOM_20261123.json` relative to the committed fixtures. The isolation makes
the tests independent of this; the developer's cache is left exactly as found.

## 11. Final status

- **Cache isolation: CLOSED**
- **Audit reproducibility: PASS**
- **T76/T78 regression: PASS**
- **Production source changes: NONE**
- **Production readiness: BLOCKED**
- **Live wiring: NOT AUTHORIZED**
- **M5: PROHIBITED**
