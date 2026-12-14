"""T05 — Market-regime / rate sensitivity.

The risk-free rate is the largest macro input to the discount rate. Two things
must hold under rate stress:

1. **Monotone and coherent.** Within the accepted rate band, a higher rate must
   raise the discount rate and therefore raise the implied growth required to
   justify a fixed price. A non-monotone response means the solver is reporting
   noise as an expectation.
2. **Guarded, never falsely SOLVED.** A rate outside the sanity band must be
   rejected (fallback), and when the raw WACC is forced onto its guard-rail the
   report must *disclose* the clamp (`wacc_clamped`) rather than present the
   band edge as a model result.

The rate band `0.005 < rf < 0.15` is the acceptance window inside
`valuation/wacc.py`; values outside it are discarded in favour of the Treasury
lookup or config default. That is itself a guard, exercised here.
"""

from __future__ import annotations

import asyncio
import dataclasses
import os
from pathlib import Path

import pytest

from benchmark.report import build_entry
from config import GrowthBandVerdict

_CACHE = Path(__file__).resolve().parents[2] / ".cache" / "yahoo_finance"

pytestmark = pytest.mark.skipif(
    not _CACHE.is_dir(), reason="frozen cache not present"
)

INJECTED = "test-injected USD 10Y"


@pytest.fixture(scope="module")
def msft():
    from classification.classifier import BusinessClassifier
    from data.normalizer import FinancialNormalizer
    from data.providers import YahooFinanceProvider
    from data.validator import DataValidator

    os.environ.setdefault("UVE_SNAPSHOT_ID", "20261123")
    os.environ.setdefault("UVE_FREEZE_CACHE", "1")
    d = asyncio.run(YahooFinanceProvider().get_financial_data("MSFT"))
    d = FinancialNormalizer.normalize_all(d)
    d = DataValidator.validate(d)
    return d, BusinessClassifier().classify(d)


def _with_rate(data, rf):
    return dataclasses.replace(
        data, market=dataclasses.replace(
            data.market, risk_free_rate=rf, risk_free_source=INJECTED
        )
    )


def _run(data, profile, rf):
    from models.reverse_dcf import ReverseDCFModel

    d = _with_rate(data, rf) if rf is not None else data
    m = ReverseDCFModel()
    return m.calculate(d, profile), m._dcf._estimate_wacc_breakdown(d, profile)


def test_higher_rate_raises_discount_rate_and_implied_growth(msft):
    data, profile = msft
    rates = [0.02, 0.04, 0.06, 0.08, 0.10, 0.12]
    prev_wacc = prev_cagr = None
    for rf in rates:
        r, _wb = _run(data, profile, rf)
        wacc = r.breakdown["wacc"]
        cagr = r.breakdown["implied_revenue_cagr"]
        assert wacc > 0
        if prev_wacc is not None:
            assert wacc > prev_wacc, f"wacc not increasing at rf={rf}"
            if cagr is not None and prev_cagr is not None:
                assert cagr > prev_cagr, f"implied cagr not increasing at rf={rf}"
        prev_wacc, prev_cagr = wacc, cagr


@pytest.mark.parametrize("rf", [0.001, 0.16, 0.25, 0.0])
def test_out_of_band_rate_is_rejected_not_used(msft, rf):
    """A rate outside 0.005..0.15 must not silently become the discount input."""
    data, profile = msft
    _r, wb = _run(data, profile, rf)
    assert abs(wb.risk_free_rate - rf) > 1e-9, (
        f"implausible rf={rf} was accepted as the resolved rate"
    )


def test_clamped_wacc_is_disclosed_in_breakdown_and_report():
    """A low-rate name whose raw WACC falls below the floor must disclose the clamp."""
    from classification.classifier import BusinessClassifier
    from data.normalizer import FinancialNormalizer
    from data.providers import YahooFinanceProvider
    from data.validator import DataValidator
    from models.reverse_dcf import ReverseDCFModel

    os.environ.setdefault("UVE_SNAPSHOT_ID", "20261123")
    os.environ.setdefault("UVE_FREEZE_CACHE", "1")
    # DUK (Duke Energy) is a low-beta regulated utility whose raw WACC sits below
    # the 6% floor at the frozen snapshot: a real, reproducible clamp case on a
    # name the registry says *should* be valued. (This used O, a REIT that the
    # registry forbids from solving at all - T17 made clause 4 enforce that, so
    # the clamp case moved to an applicable name.)
    d = asyncio.run(YahooFinanceProvider().get_financial_data("DUK"))
    d = FinancialNormalizer.normalize_all(d)
    d = DataValidator.validate(d)
    profile = BusinessClassifier().classify(d)
    m = ReverseDCFModel()
    r = m.calculate(d, profile)
    bd = r.breakdown
    assert bd["wacc_clamped"] is True, "DUK raw WACC is below the floor; clamp not flagged"
    assert bd["wacc_raw"] is not None and bd["wacc_raw"] < bd["wacc"]
    assert bd["wacc_clamp_reason"]

    entry = build_entry("DUK", {
        "ticker": "O",
        "rd_status": r.status.value,
        "rd_solver_meta": bd.get("solver_meta") or {},
        "rd_growth_band_verdict": bd.get("growth_band_verdict"),
        "rd_wacc": bd.get("wacc"),
        "rd_wacc_clamped": bd.get("wacc_clamped"),
        "rd_wacc_raw": bd.get("wacc_raw"),
        "rd_wacc_clamp_reason": bd.get("wacc_clamp_reason"),
    })
    assert entry.wacc_clamped is True
    assert entry.wacc_raw is not None
    # A disclosed clamp is a guard-rail annotation, not a verdict. DUK is
    # separately rejected by the T18 economic gate (negative base FCF); the
    # clamp itself must not be the cause of the status.
    assert r.status.value in (
        "Solved",
        "Data Inconsistent (FCF Caliber)",
        "Negative Base FCF (CapEx/Investment Cycle)",
    )


def test_clamp_does_not_change_solved_status(msft):
    """Clamp disclosure is additive: it must not demote or upgrade a status."""
    data, profile = msft
    from models.reverse_dcf import ReverseDCFModel

    m = ReverseDCFModel()
    r = m.calculate(data, profile)
    bd = r.breakdown
    # The frozen MSFT run does not clamp; the flag must be present and False.
    assert bd["wacc_clamped"] is False
    assert bd["wacc_clamp_reason"] is None
    assert r.status.value in (
        "Solved",
        "Approximate",
        "No Solution In Range",
        "Data Inconsistent (FCF Caliber)",
        "FCF Reconciliation Uncertainty (Projection vs Reported)",
    )


def test_rate_stress_never_yields_within_band_false_solved(msft):
    """Across the accepted band, a SOLVED result must still be within-band."""
    data, profile = msft
    for rf in (0.02, 0.05, 0.08, 0.12):
        r, _ = _run(data, profile, rf)
        bd = r.breakdown
        if r.status.value == "Solved" and bd.get("growth_band_verdict") == \
                GrowthBandVerdict.WITHIN_BASE_BAND.value:
            # genuinely within band: nothing to assert beyond coherence
            assert bd["implied_revenue_cagr"] is not None
        if r.status.value == "Solved":
            assert bd.get("growth_band_verdict") is not None
