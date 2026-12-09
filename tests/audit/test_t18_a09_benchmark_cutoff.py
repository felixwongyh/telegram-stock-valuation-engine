"""T18-A09 — benchmark collector must qualify its price against the task cutoff.

`benchmark.collector.collect` is the only price-qualification consumer not covered
by the T18-A07/A08 audit suites, so a mutation that drops its cutoff
(``output_qualification(data)`` instead of ``output_qualification(data,
valuation_cutoff=...)``) survived the whole suite. These tests drive the real
collector against a seeded provider cache, so the gap is closed without a mock:
the collector's own ``price_qualification`` field is what we assert on.
"""
from __future__ import annotations

import asyncio
import json
import os
from datetime import datetime, timezone

import pytest

from data.providers import YahooFinanceProvider, resolve_snapshot_id

FIXTURE = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "fixtures", "frozen_20261123", "yahoo_finance", "MSFT_20261123.json",
)


def _seed_cache(tmpdir: str, ticker: str, price_timestamp_iso: str) -> None:
    """Write the frozen MSFT payload into a provider cache with a chosen quote."""
    blob = json.load(open(FIXTURE, encoding="utf-8"))

    def _stamp(o):
        if isinstance(o, dict):
            if o.get("__type__") == "MarketData":
                o["price_timestamp"] = {"__type__": "datetime", "iso": price_timestamp_iso}
                return
            for v in o.values():
                _stamp(v)
        elif isinstance(o, list):
            for v in o:
                _stamp(v)

    _stamp(blob["payload"])
    blob["__cache_schema_version__"] = YahooFinanceProvider._CACHE_SCHEMA_VERSION
    path = os.path.join(tmpdir, f"{ticker.upper()}_{resolve_snapshot_id()}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(blob, f)


def _collect(tmpdir: str, ticker: str, cutoff):
    from benchmark.collector import collect

    async def _from_cache(self, t):
        self._cache_dir = tmpdir
        self.cache_enabled = True
        return self._cache_read(t)

    orig = YahooFinanceProvider.get_financial_data
    YahooFinanceProvider.get_financial_data = _from_cache
    try:
        return asyncio.run(collect(ticker, valuation_cutoff=cutoff))
    finally:
        YahooFinanceProvider.get_financial_data = orig


@pytest.mark.skipif(not os.path.exists(FIXTURE), reason="frozen fixture not seeded")
def test_benchmark_blocks_future_quote_against_task_cutoff(tmp_path):
    """A future quote must be recorded as BLOCKED, not silently QUALIFIED.

    If the collector forgets to thread the cutoff, the temporal check is skipped
    and the row certifies the price — the exact laundering this test forbids.
    """
    _seed_cache(str(tmp_path), "MSFT", "2026-12-01T00:00:00+00:00")
    facts = _collect(str(tmp_path), "MSFT", datetime(2026, 11, 23, 12, tzinfo=timezone.utc))
    assert facts.fetch_ok is True, facts.fetch_error
    assert facts.price_qualification == "blocked"


@pytest.mark.skipif(not os.path.exists(FIXTURE), reason="frozen fixture not seeded")
def test_benchmark_qualifies_in_window_quote(tmp_path):
    """Control: an in-window quote stays QUALIFIED, so the test is not vacuous."""
    _seed_cache(str(tmp_path), "MSFT", "2026-11-20T00:00:00+00:00")
    facts = _collect(str(tmp_path), "MSFT", datetime(2026, 11, 23, 12, tzinfo=timezone.utc))
    assert facts.fetch_ok is True, facts.fetch_error
    assert facts.price_qualification == "qualified"
