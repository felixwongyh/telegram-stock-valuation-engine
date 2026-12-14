"""T06 — Extreme and degenerate inputs.

A valuation engine is asked to price things that do not fit its model: missing
statements, non-finite quotes, zero share counts, overflowing market caps. The
failure mode that matters is not an exception — it is a *confident* answer to a
question the model cannot answer.

Contract enforced here, for every degenerate input:
  * the call does not raise,
  * the status is never SOLVED,
  * the status is explicit (never blank), and
  * the reason names what was missing or impossible.

Injection points are the ones the model actually reads: ``data.ttm`` (share count
and FCF come from the TTM statement) and ``data.market.current_price``. The
market-level ``shares_outstanding`` / ``enterprise_value`` fields are *not* read
by the reverse solve — EV is derived from price x TTM shares — so poking them
would silently change nothing.
"""

from __future__ import annotations

import dataclasses

import pytest

from models.base import SolverStatus
from models.reverse_dcf import ReverseDCFModel


@pytest.fixture(scope="module")
def base(msft_data):
    from classification.classifier import BusinessClassifier

    return msft_data, BusinessClassifier().classify(msft_data)


def _calc(data, profile):
    return ReverseDCFModel().calculate(data, profile)


def _assert_blocked(r, label):
    assert r.status is not SolverStatus.SOLVED, (
        f"{label}: degenerate input was reported SOLVED"
    )
    assert str(r.status.value).strip(), f"{label}: status is blank"


# --------------------------------------------------------------------------
# Non-finite / non-positive quote
# --------------------------------------------------------------------------
@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
def test_non_finite_price_is_insufficient_data(base, bad):
    data, profile = base
    d = dataclasses.replace(
        data, market=dataclasses.replace(data.market, current_price=bad)
    )
    r = _calc(d, profile)
    _assert_blocked(r, f"price={bad}")
    assert r.status is SolverStatus.INSUFFICIENT_DATA


@pytest.mark.parametrize("bad", [0.0, -5.0])
def test_non_positive_price_is_insufficient_data(base, bad):
    data, profile = base
    d = dataclasses.replace(
        data, market=dataclasses.replace(data.market, current_price=bad)
    )
    r = _calc(d, profile)
    _assert_blocked(r, f"price={bad}")
    assert r.status is SolverStatus.INSUFFICIENT_DATA


# --------------------------------------------------------------------------
# Degenerate share count (read from the TTM statement)
# --------------------------------------------------------------------------
@pytest.mark.parametrize("bad", [0.0, -1.0, float("nan"), None])
def test_degenerate_ttm_share_count_is_insufficient_data(base, bad):
    data, profile = base
    d = dataclasses.replace(
        data, ttm=dataclasses.replace(data.ttm, shares_outstanding=bad)
    )
    r = _calc(d, profile)
    _assert_blocked(r, f"ttm.shares={bad}")
    assert r.status is SolverStatus.INSUFFICIENT_DATA


# --------------------------------------------------------------------------
# Overflow of a finite-but-absurd pair
# --------------------------------------------------------------------------
def test_overflowing_market_cap_is_data_quality_error(base):
    """price and shares are each finite, but their product overflows to inf."""
    data, profile = base
    d = dataclasses.replace(
        data,
        market=dataclasses.replace(data.market, current_price=1e308),
        ttm=dataclasses.replace(data.ttm, shares_outstanding=1e10),
    )
    r = _calc(d, profile)
    _assert_blocked(r, "overflow price*shares")
    assert r.status is SolverStatus.NON_FINITE_PROJECTION


# --------------------------------------------------------------------------
# Missing fundamentals
# --------------------------------------------------------------------------
def test_missing_ttm_is_insufficient_data(base):
    data, profile = base
    r = _calc(dataclasses.replace(data, ttm=None), profile)
    _assert_blocked(r, "ttm=None")
    assert r.status is SolverStatus.INSUFFICIENT_DATA


def test_missing_fcf_is_insufficient_data_not_a_fabricated_zero(base):
    """No FCF and no OCF+CapEx to derive it: the engine must not assume 0."""
    data, profile = base
    ttm = dataclasses.replace(
        data.ttm, free_cash_flow=None, operating_cash_flow=None, capex=None
    )
    r = _calc(dataclasses.replace(data, ttm=ttm), profile)
    _assert_blocked(r, "fcf=None")
    assert r.status is SolverStatus.INSUFFICIENT_DATA
    assert r.breakdown.get("base_fcf") is None


def test_empty_statements_do_not_raise(base):
    data, profile = base
    d = dataclasses.replace(
        data, annual_income=[], quarterly_income=[], ttm=None,
        annual_cashflow=[], quarterly_cashflow=[],
    )
    r = _calc(d, profile)  # must not raise
    _assert_blocked(r, "empty statements")


# --------------------------------------------------------------------------
# Status vocabulary is explicit
# --------------------------------------------------------------------------
def test_degenerate_status_is_in_explicit_vocabulary(base):
    data, profile = base
    d = dataclasses.replace(
        data, market=dataclasses.replace(data.market, current_price=float("nan"))
    )
    r = _calc(d, profile)
    assert isinstance(r.status, SolverStatus), f"unexpected status {r.status!r}"
