"""T17 Phase 2b — collector must carry the fields the report reasons about.

The report can only fail closed on facts it is given. If the collector silently
drops the growth-band verdict, the solver meta, or the implied CAGR, the report
sees a partial record and either fails closed for the wrong reason (masking the
real defect) or - before T16-01 - defaulted to SOLVED. This test pins the
plumbing independently of the report's own allowlist, so a collector regression
is caught even when the report would still be safe.

It is a *separate file* from the report-oracle suite because that suite compares
production status against an oracle over real tickers; a plumbing drop there can
be masked by a fail-closed report. Here the assertion is on the facts themselves.
"""

from __future__ import annotations

import asyncio

import pytest

from benchmark.collector import collect


@pytest.fixture(scope="module")
def ko_facts():
    return asyncio.run(collect("KO")).to_dict()


def test_collector_carries_growth_band_verdict(ko_facts):
    assert ko_facts.get("rd_growth_band_verdict") is not None, (
        "collector dropped rd_growth_band_verdict; the report cannot judge the band"
    )


def test_collector_carries_solver_meta(ko_facts):
    meta = ko_facts.get("rd_solver_meta") or {}
    assert meta, "collector dropped rd_solver_meta; convergence cannot be judged"
    assert meta.get("converged") is not None, "solver convergence not recorded"
    assert "relative_residual" in meta, "residual not recorded"


def test_collector_carries_implied_cagr(ko_facts):
    cagr = ko_facts.get("rd_implied_revenue_cagr")
    assert isinstance(cagr, (int, float)), "collector dropped the implied CAGR"


def test_collector_carries_currency_mismatch_field(ko_facts):
    """The report's currency guard reads this key; it must always be present."""
    assert "currency_mismatch" in ko_facts
    assert ko_facts["currency_mismatch"] == []  # KO is single-currency
