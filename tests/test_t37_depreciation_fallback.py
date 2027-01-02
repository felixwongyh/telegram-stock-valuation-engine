"""T37 — R-2: missing D&A must not silently become a 5% assumption.

Covers the three provenance outcomes (reported / derived / model-default) and the
fail-closed gate: a projection built on a missing-data D&A placeholder cannot be
reported as SOLVED.
"""

from __future__ import annotations

from tests._production_shape import restamp
from tests.audit import test_t18_a04_valuation_qualification as t18
from config import SolverStatus
from forecasts.forecast import ForecastEngine
from forecasts.fcf_projection import project_enterprise_value_from_data


def _strip_da(data, *, keep_ebitda=False):
    for s in data.annual_income:
        if not keep_ebitda:
            s.ebitda = None
        s.ebit = s.operating_income
        s.depreciation_amortization = None
    data.ttm.depreciation_amortization = None
    # T372: "the provider reported no D&A" is a provider statement, so the claim
    # has to cover it; otherwise the seal is refused before the D&A gate runs.
    return restamp(data)


def test_reported_da_is_verified():
    data = t18._model_data()
    eng = ForecastEngine()
    _ratios, prov = eng._extract_history_with_provenance(data)
    da = prov["da_to_revenue"]
    assert da["origin"] == "reported"
    assert da["verified"] is True


def test_missing_da_with_ebitda_is_derived():
    data = _strip_da(t18._model_data(), keep_ebitda=True)
    # Reconstruct a plausible EBITDA = operating income + the original D&A.
    for s in data.annual_income:
        if s.operating_income is not None:
            s.ebitda = s.operating_income * 1.10  # 10% above EBIT ⇒ D&A present
    eng = ForecastEngine()
    _ratios, prov = eng._extract_history_with_provenance(data)
    da = prov["da_to_revenue"]
    assert da["origin"] == "derived:ebitda_minus_ebit"
    assert da["verified"] is True
    assert da["value"] > 0


def test_missing_da_without_ebitda_is_a_placeholder():
    data = _strip_da(t18._model_data(), keep_ebitda=False)
    eng = ForecastEngine()
    _ratios, prov = eng._extract_history_with_provenance(data)
    da = prov["da_to_revenue"]
    assert da["origin"] == "model_default:missing"
    assert da["verified"] is False
    assert da["default_value"] is not None


def test_projection_carries_history_provenance():
    data = _strip_da(t18._model_data(), keep_ebitda=False)
    proj = project_enterprise_value_from_data(
        data, t18._profile(), 0.05, None, 0.09, 0.02, 5
    )
    assert proj is not None
    assert proj.history_provenance is not None
    assert proj.history_provenance["da_to_revenue"]["verified"] is False


def test_placeholder_da_cannot_produce_solved():
    data = _strip_da(t18._model_data(), keep_ebitda=False)
    result = t18._run(data, None)
    # The solver must not report SOLVED on a placeholder D&A ratio.
    assert result.status is not SolverStatus.SOLVED
    assert result.status is SolverStatus.HISTORICAL_INPUT_UNVERIFIED
    assert result.breakdown["historical_input_provenance"]["da_to_revenue"]["verified"] is False
    econ = result.breakdown["economic_validity"]
    assert "depreciation_fallback_unverified" in econ["failed"]


def test_reported_da_can_still_solve():
    data = t18._model_data()
    result = t18._run(data, None)
    # AAPL has reported D&A and a positive base FCF ⇒ no D&A-fallback refusal.
    econ = result.breakdown.get("economic_validity", {})
    assert "depreciation_fallback_unverified" not in (econ.get("failed") or [])
