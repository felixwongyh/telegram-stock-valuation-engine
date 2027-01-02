"""Isolated frozen-snapshot cache for tests that must not read ``.cache``.

The committed fixtures (``tests/fixtures/frozen_20261123``) are the canonical
20261123 snapshot: 50 tickers, **no AMD** (AMD's snapshot was destroyed, P0-1).
A developer's ``.cache`` may hold extra or edited files (e.g. a re-fetched
``AMD_20261123.json``), so a test that asserts the canonical state must not read
it.

This seeds a temporary copy of the fixtures and redirects both the Yahoo
provider and the runtime cache lookup (``UVE_ISOLATED_CACHE``) to it, restoring
everything on exit. The developer's ``.cache`` is never read, written, moved or
deleted.
"""

from __future__ import annotations

import os
import shutil
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from _pytest.monkeypatch import MonkeyPatch

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURE_CACHE = REPO_ROOT / "tests" / "fixtures" / "frozen_20261123" / "yahoo_finance"
SNAPSHOT_ID = "20261123"
CACHE_ENV = "UVE_ISOLATED_CACHE"


@contextmanager
def isolated_frozen_cache() -> Iterator[Path]:
    """Yield a temp cache dir seeded from the committed fixtures (no AMD)."""
    from data.providers import YahooFinanceProvider

    tmp = Path(tempfile.mkdtemp(prefix="uve_isolated_cache_"))
    cache = tmp / "yahoo_finance"
    cache.mkdir(parents=True)
    for src in sorted(FIXTURE_CACHE.glob(f"*_{SNAPSHOT_ID}.json")):
        shutil.copyfile(src, cache / src.name)

    mp = MonkeyPatch()
    try:
        mp.setenv("UVE_SNAPSHOT_ID", SNAPSHOT_ID)
        mp.setenv(YahooFinanceProvider._FREEZE_ENV, "1")
        # T366 / F-4.2: the committed fixtures are read off disk, not acquired in
        # this process, so the suite declares them as its inputs - the same
        # out-of-band statement an operator makes for a frozen benchmark.
        mp.setenv(YahooFinanceProvider._TRUSTED_SNAPSHOT_ENV, "1")
        mp.setenv(CACHE_ENV, str(cache))

        orig_init = YahooFinanceProvider.__init__

        def _init(self, *args, **kwargs):
            orig_init(self, *args, **kwargs)
            self._cache_dir = str(cache)

        mp.setattr(YahooFinanceProvider, "__init__", _init)
        yield cache
    finally:
        mp.undo()
        shutil.rmtree(tmp, ignore_errors=True)


def runtime_cache_dir(default: Path) -> Path:
    """Return the isolated cache dir when a test set it, else ``default``."""
    override = os.environ.get(CACHE_ENV)
    return Path(override) if override else default
