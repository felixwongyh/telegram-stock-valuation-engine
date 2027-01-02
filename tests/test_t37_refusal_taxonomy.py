"""T37 — R-3: the refusal / data-quality taxonomy must name the true cause.

A legitimate capex/investment cycle, an SBC-caliber difference, a missing
historical input and a non-finite projection are four different situations. The
refusal behaviour is unchanged; only the label/classification is corrected.
"""

from __future__ import annotations

from config import SolverStatus
from models.reverse_dcf import classify_economic_refusal
from benchmark.report import _STATUS_MAP, DATA_ERROR
import analysis.final_qualification as fq


def test_negative_base_fcf_is_a_capex_cycle_not_corruption():
    assert classify_economic_refusal(["positive_base_fcf"]) is SolverStatus.NEGATIVE_BASE_FCF_CAPEX_CYCLE


def test_fcf_caliber_mismatch_is_reconciliation_uncertainty():
    assert classify_economic_refusal(["fcf_caliber_mismatch"]) is SolverStatus.FCF_RECONCILIATION_UNCERTAINTY
    assert classify_economic_refusal(["fcf_reconciliation_unverified"]) is SolverStatus.FCF_RECONCILIATION_UNCERTAINTY


def test_missing_da_is_historical_input_unverified():
    assert classify_economic_refusal(["depreciation_fallback_unverified"]) is SolverStatus.HISTORICAL_INPUT_UNVERIFIED


def test_new_statuses_are_distinct_and_none_is_solved():
    values = {
        SolverStatus.FCF_RECONCILIATION_UNCERTAINTY.value,
        SolverStatus.NEGATIVE_BASE_FCF_CAPEX_CYCLE.value,
        SolverStatus.HISTORICAL_INPUT_UNVERIFIED.value,
        SolverStatus.NON_FINITE_PROJECTION.value,
        SolverStatus.DATA_INCONSISTENT.value,
    }
    assert len(values) == 5
    assert SolverStatus.SOLVED.value not in values


def test_report_maps_new_statuses_to_data_error_without_raising():
    for status in (
        SolverStatus.FCF_RECONCILIATION_UNCERTAINTY.value,
        SolverStatus.NEGATIVE_BASE_FCF_CAPEX_CYCLE.value,
        SolverStatus.HISTORICAL_INPUT_UNVERIFIED.value,
        SolverStatus.NON_FINITE_PROJECTION.value,
    ):
        assert status in _STATUS_MAP, status
        assert _STATUS_MAP[status] == DATA_ERROR


def test_final_qualification_knows_new_statuses():
    for status in (
        SolverStatus.FCF_RECONCILIATION_UNCERTAINTY.value,
        SolverStatus.NEGATIVE_BASE_FCF_CAPEX_CYCLE.value,
        SolverStatus.HISTORICAL_INPUT_UNVERIFIED.value,
        SolverStatus.NON_FINITE_PROJECTION.value,
    ):
        assert status in fq._DATA_ERROR_SOLVER_STATUSES, status


def test_non_finite_projection_is_its_own_category():
    # Non-finite projection is a numerical-domain failure, distinct from a
    # missing input and from an economic cycle.
    assert SolverStatus.NON_FINITE_PROJECTION.value != SolverStatus.HISTORICAL_INPUT_UNVERIFIED.value
    assert SolverStatus.DATA_QUALITY_ERROR.value != SolverStatus.NON_FINITE_PROJECTION.value


def test_legitimate_da_caliber_surge_is_not_labelled_corruption():
    # Inflating historical D&A mimics a content-amortization / capex-intensive
    # caliber difference (the META/NFLX pattern). The projection then diverges
    # from reported FCF, but this is a caliber statement, not "corrupted data".
    from tests._production_shape import restamp
    from tests.audit import test_t18_a04_valuation_qualification as t18

    data = t18._model_data()
    for s in data.annual_income:
        if s.depreciation_amortization:
            s.depreciation_amortization *= 6
    # T372: an inflated caliber is what the provider reported here, so the claim
    # covers it and the FCF-caliber gate - not the acquisition gate - decides.
    restamp(data)
    result = t18._run(data, None)
    assert result.status is SolverStatus.FCF_RECONCILIATION_UNCERTAINTY
    assert result.status is not SolverStatus.DATA_INCONSISTENT
    assert "fcf_caliber_mismatch" in result.breakdown["economic_validity"]["failed"]


def test_non_finite_input_is_a_numeric_domain_failure_not_a_capex_cycle():
    from tests.audit import test_t18_a04_valuation_qualification as t18

    data = t18._model_data()
    data.market.current_price = float("inf")
    result = t18._run(data, None)
    # A non-finite quote is a data/domain failure, never a capex-cycle verdict.
    assert result.status is not SolverStatus.NEGATIVE_BASE_FCF_CAPEX_CYCLE
    assert result.status is not SolverStatus.SOLVED


def test_negative_base_takes_precedence_over_caliber():
    # A utility build-out has BOTH a negative base FCF and a projection/reported
    # caliber gap. The headline cause is the investment cycle.
    assert (
        classify_economic_refusal(["positive_base_fcf", "fcf_caliber_mismatch"])
        is SolverStatus.NEGATIVE_BASE_FCF_CAPEX_CYCLE
    )
