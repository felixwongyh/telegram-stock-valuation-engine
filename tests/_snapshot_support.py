"""Scoped snapshot pinning for test modules that hit the real data provider.

A module that loads fixtures through :class:`YahooFinanceProvider` must pin the
snapshot id, or it will fetch live data. It must also freeze the cache, or the
pinned payloads may be evicted by the TTL sweep mid-run.

The pin is a *context manager* rather than an import-time ``os.environ``
mutation: an import-time write is process-global and cannot be undone, so the
pin leaks into every module collected in the same run and silently changes what
they measure. Modules use it from a module-scoped ``autouse`` fixture::

    @pytest.fixture(scope="module", autouse=True)
    def _pin_snapshot_env():
        with snapshot_pinned():
            yield

Module scope matters: a module-scoped fixture that loads data would otherwise
run *before* a function-scoped pin and fetch live data.
"""

from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator, Optional

SNAPSHOT_ID = "20261123"


@contextmanager
def snapshot_pinned(snapshot_id: str = SNAPSHOT_ID,
                    *, freeze: bool = True) -> Iterator[None]:
    """Pin ``UVE_SNAPSHOT_ID`` (and the freeze flag) for the ``with`` block."""
    from _pytest.monkeypatch import MonkeyPatch

    from data.providers import YahooFinanceProvider

    mp = MonkeyPatch()
    try:
        mp.setenv("UVE_SNAPSHOT_ID", snapshot_id)
        if freeze:
            mp.setenv(YahooFinanceProvider._FREEZE_ENV, "1")
        yield
    finally:
        mp.undo()
