# T80 Progress — Test Cache Isolation

## Completed
- Baseline `fd99f4f`; T76/T78 preserved. AMD cache untouched.
- **Root cause:** extra `AMD_*.json` in the developer's `.cache` (not in the fixture
  manifest) changed the pinned universe + the "AMD missing" expectations; `test_ki03`
  also depended on the wall-clock date. Seed `main()` swallows the divergence error.
- **Fix (test-only):** `tests/_isolated_cache.py::isolated_frozen_cache()` seeds a
  temp cache from the committed fixtures (no AMD) and redirects the provider
  (`_cache_dir`) + runtime `UVE_ISOLATED_CACHE`; restores on exit.
  - `tests/audit/conftest.py`, `tests/stress/conftest.py` — autouse isolation.
  - `t03._tickers()` uses runtime `_cache_dir()`; t17 uses `t03._cache_dir()`.
  - `test_provenance` / `test_status_matrix` use the isolation; `test_ki05` checks
    the canonical fixtures.
  - `test_t16_mutation_audit`: `.cache` excluded from the repo copy; subprocess seeds.
- **New `tests/test_t80_cache_isolation.py`** (8 tests): seeding, provider redirect,
  no AMD leak, snapshot pin, env restore, production unchanged, determinism, user
  cache untouched.

## Results (same env, no skip flag)
- Top-level **3175 / 21 skip**; stress **165/1 + 18**; audit **1673 / 3 skip / 0 fail**;
  mutation audit **10 / 3 skip**.
- Order/repeat: **68 passed** ×3 (order A ×2, reversed ×1).
- T79 → T80: audit 1 failure (`test_ki03`) → **0**; top-level 3166 → 3175 (+8 T80, +1
  formerly-skipped).

## Integrity
- AMD cache: 6 files, **identical hashes** before/after.
- T76/T78 hashes: all **OK**.
- Ruff on touched files: **All checks passed.**
- HEAD `fd99f4f` unchanged; no commit/push/PR/deploy; no production source change.

## Final
- Cache isolation: **CLOSED** · Audit reproducibility: **PASS** · T76/T78 regression:
  **PASS** · Production source changes: **NONE** · Production readiness: **BLOCKED** ·
  Live wiring: **NOT AUTHORIZED** · M5: **PROHIBITED**.
