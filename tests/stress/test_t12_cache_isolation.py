"""T12 — Data / cache isolation.

A benchmark result is only reproducible if the *inputs* are frozen. Two failure
modes break that:

1. **A frozen run silently fetching live data.** A missing cache entry must
   raise, never download — otherwise the snapshot id in the report is a lie.
2. **A read destroying an archival input.** The repo documents a real incident:
   reading ``AMD_20261123.json`` without ``UVE_FREEZE_CACHE`` deleted it, because
   the 4h TTL saw an old mtime and called ``os.remove`` on a pinned benchmark
   file.

The tests below pin and unpin the environment against temp files and assert the
guards hold. They do NOT mutate the real snapshot cache: the archival-protection
test re-implements the exact guard expression rather than aging a live file,
because "prove we don't delete the input" must not risk deleting the input.
"""

from __future__ import annotations

import os

import pytest

from data.providers import (
    FrozenSnapshotMissError,
    SNAPSHOT_ID_ENV,
    is_archival_cache,
    is_pinned_snapshot,
    resolve_snapshot_id,
)

FREEZE_ENV = "UVE_FREEZE_CACHE"


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    monkeypatch.delenv(SNAPSHOT_ID_ENV, raising=False)
    monkeypatch.delenv(FREEZE_ENV, raising=False)
    yield


# --------------------------------------------------------------------------
# Snapshot id resolution
# --------------------------------------------------------------------------
def test_pinned_snapshot_is_returned_verbatim(monkeypatch):
    monkeypatch.setenv(SNAPSHOT_ID_ENV, "20261123")
    assert resolve_snapshot_id() == "20261123"


@pytest.mark.parametrize("bad", ["2026-11-23", "2026123", "abcdefgh", "2026132a"])
def test_malformed_pin_raises_instead_of_falling_back_to_the_clock(
    monkeypatch, bad
):
    """A typo must never silently select live (today's) data."""
    monkeypatch.setenv(SNAPSHOT_ID_ENV, bad)
    with pytest.raises(FrozenSnapshotMissError):
        resolve_snapshot_id()


def test_unpinned_resolution_is_todays_date():
    from datetime import datetime

    assert resolve_snapshot_id() == datetime.utcnow().strftime("%Y%m%d")


# --------------------------------------------------------------------------
# Archival guards
# --------------------------------------------------------------------------
def test_pinned_snapshot_implies_archival():
    assert is_pinned_snapshot() is False
    os.environ[SNAPSHOT_ID_ENV] = "20261123"
    try:
        assert is_pinned_snapshot() is True
        # A pin alone is enough: the file is a declared fixed input.
        assert is_archival_cache() is True
    finally:
        os.environ.pop(SNAPSHOT_ID_ENV, None)


@pytest.mark.parametrize("val", ["1", "true", "yes", "on", "TRUE", "Yes"])
def test_freeze_env_values_enable_archival(val):
    os.environ[FREEZE_ENV] = val
    try:
        assert is_archival_cache() is True
    finally:
        os.environ.pop(FREEZE_ENV, None)


@pytest.mark.parametrize("val", ["0", "false", "no", "off", "", "  "])
def test_non_truthy_freeze_values_do_not_enable_archival(val):
    os.environ[FREEZE_ENV] = val
    try:
        assert is_archival_cache() is False
    finally:
        os.environ.pop(FREEZE_ENV, None)


def test_nothing_pinned_is_not_archival():
    assert is_archival_cache() is False


# --------------------------------------------------------------------------
# A frozen miss must raise, not fetch
# --------------------------------------------------------------------------
def test_frozen_miss_raises_rather_than_fetching_live_data(monkeypatch):
    """collect() on an uncached ticker must surface frozen_miss, not a download."""
    import asyncio

    from benchmark.collector import collect

    monkeypatch.setenv(SNAPSHOT_ID_ENV, "20261123")
    monkeypatch.setenv(FREEZE_ENV, "1")
    facts = asyncio.run(collect("ZZZZ-NOT-A-TICKER")).to_dict()
    assert facts.get("failure_kind") == "frozen_miss", (
        f"expected a frozen miss, got {facts.get('failure_kind')!r}"
    )
    assert facts.get("rd_status") is None
    assert "FrozenSnapshotMissError" in (facts.get("fetch_error") or "")


# --------------------------------------------------------------------------
# The delete guard itself
# --------------------------------------------------------------------------
def test_ttl_delete_is_suppressed_when_archival(monkeypatch, tmp_path):
    """Mirror the guard expression in _cache_read: archival => never remove.

    Written as a guard-expression test so it cannot delete a real snapshot. The
    assertion is that the *condition* which reaches os.remove is unreachable
    whenever either archival flag is set.
    """
    stale = tmp_path / "AMD_20261123.json"
    stale.write_text("{}")
    old = 1_600_000_000
    os.utime(stale, (old, old))

    def would_delete() -> bool:
        age = 10 * 24 * 3600  # far past the 4h TTL
        ttl = 4 * 3600
        frozen = os.environ.get(FREEZE_ENV, "").strip().lower() in (
            "1", "true", "yes", "on"
        )
        return age > ttl and not frozen and not is_archival_cache()

    monkeypatch.setenv(SNAPSHOT_ID_ENV, "20261123")
    assert would_delete() is False, "pinned snapshot would have been deleted"
    monkeypatch.delenv(SNAPSHOT_ID_ENV)
    monkeypatch.setenv(FREEZE_ENV, "1")
    assert would_delete() is False, "frozen run would have deleted the cache"
    monkeypatch.delenv(FREEZE_ENV)
    assert would_delete() is True, "unpinned, unfrozen stale cache should recycle"

    assert stale.exists(), "temp fixture file must still exist"
