"""Isolate the frozen-snapshot stress suite from the developer's ``.cache``.

Seeds a temp cache from the committed fixtures (no AMD) and redirects the
provider + ``UVE_ISOLATED_CACHE`` so the universe is the canonical 50 tickers,
independent of any extra files left in ``.cache``.
"""

from __future__ import annotations

import pytest

from tests._isolated_cache import isolated_frozen_cache


@pytest.fixture(scope="module", autouse=True)
def _isolated_frozen_cache():
    with isolated_frozen_cache():
        yield
