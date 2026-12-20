"""Isolate audit tests from the developer's ``.cache``.

The frozen-snapshot audit tests assert the canonical 20261123 state (50 tickers,
no AMD). A stale/extra file in the developer's ``.cache`` (e.g. a re-fetched
``AMD_20261123.json``) must not change what they measure. This autouse fixture
seeds a temp cache from the committed fixtures and redirects the provider.

The mutation audit copies the repo and runs a subprocess; it manages its own
cache (it must seed from fixtures, never from ``.cache``), so it is skipped here.
"""

from __future__ import annotations

import pytest

from tests._isolated_cache import isolated_frozen_cache


@pytest.fixture(scope="module", autouse=True)
def _isolated_frozen_cache(request):
    if request.module.__name__.endswith("test_t16_mutation_audit"):
        yield
        return
    with isolated_frozen_cache():
        yield
