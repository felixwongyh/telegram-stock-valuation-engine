"""T80 — prove the frozen-snapshot tests are isolated from ``.cache``.

These tests pin the isolation contract itself: the audit/stress suites read a
temp cache seeded from the committed fixtures (no AMD), never the developer's
``.cache``; env vars are restored; production behaviour is untouched; and the
developer's cache is not deleted or mutated.
"""

from __future__ import annotations

import asyncio
import hashlib
import os

import pytest

from tests._isolated_cache import (
    CACHE_ENV,
    FIXTURE_CACHE,
    REPO_ROOT,
    SNAPSHOT_ID,
    isolated_frozen_cache,
)

REAL_CACHE = REPO_ROOT / ".cache" / "yahoo_finance"


def _hashes(paths) -> dict:
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}


class TestIsolatedCacheSeeding:
    def test_isolated_cache_is_outside_dot_cache_and_seeded(self):
        with isolated_frozen_cache() as cache:
            assert REAL_CACHE.resolve() != cache.resolve()
            assert ".cache" not in cache.parts or cache.parent != REAL_CACHE
            # Seeded from the committed fixtures: 50 tickers, no AMD.
            names = {p.name for p in cache.glob(f"*_{SNAPSHOT_ID}.json")}
            assert names == {p.name for p in FIXTURE_CACHE.glob(f"*_{SNAPSHOT_ID}.json")}
            assert not (cache / f"AMD_{SNAPSHOT_ID}.json").exists()

    def test_provider_is_redirected_to_the_isolated_cache(self):
        from data.providers import YahooFinanceProvider

        with isolated_frozen_cache() as cache:
            provider = YahooFinanceProvider()
            assert os.path.realpath(provider._cache_dir) == os.path.realpath(cache)

    def test_stale_amd_in_real_cache_does_not_leak_in(self):
        # If the developer's cache holds a re-fetched AMD snapshot, the isolated
        # cache (from fixtures) must still not carry it.
        with isolated_frozen_cache() as cache:
            assert not (cache / f"AMD_{SNAPSHOT_ID}.json").exists()


class TestSnapshotAndEnvDeterminism:
    def test_snapshot_is_pinned_inside_isolation(self):
        from data.providers import resolve_snapshot_id

        with isolated_frozen_cache():
            assert resolve_snapshot_id() == SNAPSHOT_ID

    def test_env_vars_are_restored(self):
        before = {
            k: os.environ.get(k)
            for k in ("UVE_SNAPSHOT_ID", "UVE_FREEZE_CACHE", CACHE_ENV)
        }
        with isolated_frozen_cache():
            assert os.environ.get("UVE_SNAPSHOT_ID") == SNAPSHOT_ID
        after = {
            k: os.environ.get(k)
            for k in ("UVE_SNAPSHOT_ID", "UVE_FREEZE_CACHE", CACHE_ENV)
        }
        assert after == before

    def test_production_snapshot_behaviour_unchanged_outside_isolation(self):
        # With no pin, resolve_snapshot_id() is today's UTC date (production).
        from data.providers import resolve_snapshot_id

        if os.environ.get("UVE_SNAPSHOT_ID"):
            pytest.skip("ambient snapshot pin set; cannot observe default")
        assert resolve_snapshot_id() != "" and resolve_snapshot_id().isdigit()

    def test_isolation_is_deterministic_across_runs(self):
        with isolated_frozen_cache() as a:
            names_a = sorted(p.name for p in a.glob("*.json"))
        with isolated_frozen_cache() as b:
            names_b = sorted(p.name for p in b.glob("*.json"))
        assert names_a == names_b
        assert f"AMD_{SNAPSHOT_ID}.json" not in names_a


class TestUserCacheUntouched:
    def test_isolation_does_not_delete_or_mutate_user_cache(self):
        if not REAL_CACHE.is_dir():
            pytest.skip("no developer .cache to protect")
        amd_before = _hashes(sorted(REAL_CACHE.glob("AMD_*.json")))
        sample = sorted(REAL_CACHE.glob("*_20261123.json"))[:5]
        sample_before = _hashes(sample)
        count_before = len(list(REAL_CACHE.glob("*.json")))

        with isolated_frozen_cache() as cache:
            # Work inside the isolated cache; the real cache must be irrelevant.
            from data.providers import YahooFinanceProvider

            asyncio.run(YahooFinanceProvider().get_financial_data("MSFT"))
            assert cache.resolve() != REAL_CACHE.resolve()

        assert _hashes(sorted(REAL_CACHE.glob("AMD_*.json"))) == amd_before
        assert _hashes(sample) == sample_before
        assert len(list(REAL_CACHE.glob("*.json"))) == count_before
