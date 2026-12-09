"""T18-A13 — public-boundary hardening (B-01..B-04).

Each test pins one fail-open defect the A12 audit found and fails if the fix is
reverted:

* B-01 — ``assess_price_basis`` read ``price_timestamp`` twice (TOCTOU). A
  side-effecting property could return a clean value for the None-check and a
  future value (or raise) for the coercion.
* B-02 — the Monte Carlo mapped a *qualification failure* to ``None`` and then ran
  the simulation, publishing unmarked probabilities.
* B-03 — the benchmark collector mapped a qualification failure to ``None``,
  letting a row (possibly SOLVED) publish as if the basis were fine.
* B-04 — the dashboard called ``output_qualification`` unguarded; a hostile
  accessor aborted the whole report (or, pre-A11, rendered it unmarked).

All exercise public entry points with real (non-mocked) data flow; the only
substitution is a hostile ``market`` attribute, which is the attack itself.
"""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from analysis.price_basis_qualification import (
    OutputQualification,
    PriceBasisStatus,
    assess_price_basis,
    output_qualification,
)

UTC = timezone.utc
CUTOFF = datetime(2026, 11, 23, 12, tzinfo=UTC)
FUTURE = datetime(2026, 12, 1, tzinfo=UTC)
IN_WINDOW = datetime(2026, 11, 20, tzinfo=UTC)
FIXTURE = (
    Path(__file__).resolve().parents[1]
    / "fixtures" / "frozen_20261123" / "yahoo_finance" / "MSFT_20261123.json"
)


def _fresh():
    from data.providers import YahooFinanceProvider

    return YahooFinanceProvider._data_from_jsonable(json.loads(FIXTURE.read_text()))


# ==========================================================================
# B-01 — single read of the evidence attribute
# ==========================================================================
class _FlappingMarket:
    """``price_timestamp`` yields a clean value first, then ``nxt`` (or raises).

    A correct gate reads the attribute once, so the value it validates is the
    value it uses — the flap is invisible and the result is deterministic.
    """

    def __init__(self, base, nxt):
        self._b = base
        self._nxt = nxt
        self.reads = 0

    @property
    def current_price(self):
        return self._b.current_price

    @property
    def shares_outstanding(self):
        return self._b.shares_outstanding

    @property
    def price_timestamp(self):
        self.reads += 1
        if self.reads == 1:
            return IN_WINDOW
        if isinstance(self._nxt, BaseException):
            raise self._nxt
        return self._nxt

    def __getattr__(self, name):
        return getattr(self._b, name)


def _wrap_market(nxt):
    from types import SimpleNamespace

    d = _fresh()
    d.market = _FlappingMarket(d.market, nxt)
    return SimpleNamespace(market=d.market, reconciliation=None), d.market


def test_b01_price_timestamp_read_once():
    d, mkt = _wrap_market(FUTURE)
    assess_price_basis(d, valuation_cutoff=CUTOFF)
    assert mkt.reads == 1, f"price_timestamp read {mkt.reads} times (TOCTOU window)"


def test_b01_clean_then_future_cannot_upgrade():
    # The gate must decide on the single value it read; it may never see the
    # future value and must never raise on the second access.
    d, mkt = _wrap_market(FUTURE)
    a = assess_price_basis(d, valuation_cutoff=CUTOFF)
    assert a.status is PriceBasisStatus.CONSISTENT  # judged on the clean first read
    assert mkt.reads == 1


def test_b01_clean_then_raise_does_not_escape():
    d, mkt = _wrap_market(RuntimeError("second read"))
    a = assess_price_basis(d, valuation_cutoff=CUTOFF)  # must not raise
    assert a.status is PriceBasisStatus.CONSISTENT
    assert mkt.reads == 1


# ==========================================================================
# B-02 — Monte Carlo fails closed on a qualification failure
# ==========================================================================
class _RaisingAsOfMarket:
    def __init__(self, base):
        self._b = base

    @property
    def current_price(self):
        return self._b.current_price

    @property
    def shares_outstanding(self):
        return self._b.shares_outstanding

    def __getattr__(self, name):
        if name == "as_of":
            raise RuntimeError("hostile as_of accessor")
        return getattr(self._b, name)


def test_b02_output_qualification_raises_on_hostile_market():
    d = _fresh()
    d.market = _RaisingAsOfMarket(d.market)
    with pytest.raises(RuntimeError):
        output_qualification(d, valuation_cutoff=CUTOFF)


def test_b02_monte_carlo_refuses_when_qualification_raises():
    from classification.classifier import BusinessClassifier
    from simulation.monte_carlo import MonteCarloSimulator

    base = _fresh()
    profile = BusinessClassifier().classify(base)
    d = _fresh()
    d.market = _RaisingAsOfMarket(d.market)
    mc = MonteCarloSimulator().run(d, profile, valuation_cutoff=CUTOFF)
    assert mc.n_simulations == 0
    assert mc.qualification == OutputQualification.BLOCKED.value
    assert mc.refusal_reason == "price_basis_blocked"


# ==========================================================================
# B-03 — benchmark collector fails closed on a qualification failure
# ==========================================================================
def test_b03_collector_records_blocked_not_none(monkeypatch):
    from data.providers import YahooFinanceProvider
    import benchmark.collector as col
    import benchmark.report as rep

    def hostile():
        d = _fresh()
        d.market = _RaisingAsOfMarket(d.market)
        return d

    async def fake_get(self, ticker):
        return hostile()

    monkeypatch.setattr(YahooFinanceProvider, "get_financial_data", fake_get)
    facts = asyncio.run(col.collect("MSFT", fetch=True, valuation_cutoff=CUTOFF))
    assert facts.price_qualification == OutputQualification.BLOCKED.value, (
        f"collector mapped a qualification failure to {facts.price_qualification!r}"
    )
    row = facts.to_dict() if hasattr(facts, "to_dict") else facts.__dict__
    status, reason = rep._final_status(row, entry=None)
    assert status == rep.DATA_ERROR, f"report published a hostile row as {status}"
    assert "price basis" in reason


# ==========================================================================
# B-04 — dashboard fails closed on a qualification failure
# ==========================================================================
def test_b04_dashboard_builds_and_withholds_on_hostile_market():
    from classification.classifier import BusinessClassifier
    from models.router import ModelRouter
    from analysis.model_agreement import ModelAgreementAnalyzer
    from analysis.scenario import ScenarioAnalyzer
    from reporting.dashboard import ValuationReportBuilder

    base = _fresh()
    profile = BusinessClassifier().classify(base)
    results = ModelRouter().run_all(base, profile, valuation_cutoff=CUTOFF)
    scenarios = ScenarioAnalyzer().run_all(base, profile, valuation_cutoff=CUTOFF)
    ma = ModelAgreementAnalyzer().analyze(
        results, base.market.current_price, data=base, profile=profile,
        valuation_cutoff=CUTOFF,
    )
    d = _fresh()
    d.market = _RaisingAsOfMarket(d.market)
    # Must not raise; must withhold the price-derived lines rather than print them.
    out = ValuationReportBuilder.build_report(
        d, profile, results, scenarios, None, None, None, ma, None,
        valuation_cutoff=CUTOFF,
    )
    assert out
    assert ("不予展示" in out) or ("不予采用" in out), (
        "dashboard rendered price-derived lines for a price it could not qualify"
    )
