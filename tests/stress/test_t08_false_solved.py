"""T08 — False-SOLVED adversarial stress (highest priority).

The central promise is *refuse rather than fabricate*. The most damaging failure
is a **false SOLVED**: a ticker whose implied growth is economically absurd, or
whose solve is numerically unsound, still reported as a clean success.

This module attacks the *report status layer* (`benchmark/report._final_status`)
with the values the solver actually stores, and checks that every
"solved-but-unbelievable" or "solved-but-unsound" state is demoted out of
`SOLVED`.

The key trap these tests exist to catch: `benchmark/report.py` historically
compared `rd_growth_band_verdict` against the *short* strings
`"OUTSIDE_BASE_BAND"` / `"WITHIN_BASE_BAND"`, while `GrowthBandVerdict` actually
stores `"SOLVED_OUTSIDE_BASE_BAND"` etc. The unit test in
`tests/test_report_status.py` fed the short string, so it passed while real runs
leaked through. These tests feed the **real enum values**.
"""

from __future__ import annotations

import pytest

from benchmark.report import (
    DATA_ERROR,
    MULTIPLE_ROOTS,
    NON_CONVERGENT,
    OUT_OF_BAND,
    SOLVED,
    _final_status,
)
from config import GrowthBandVerdict


def _facts(**over):
    """Facts as the collector builds them, using *real* enum values."""
    f = {
        "ticker": "TEST",
        "rd_status": "Solved",
        "rd_solver_meta": {
            "relative_residual": 1e-12,
            "converged": True,
            "n_roots_detected": 1,
            "multiple_roots": False,
        },
        "rd_growth_band_verdict": GrowthBandVerdict.WITHIN_BASE_BAND.value,
        "rd_implied_revenue_cagr": 0.08,
    }
    f.update(over)
    return f


# --------------------------------------------------------------------------
# The regression: real enum values must be honoured
# --------------------------------------------------------------------------
def test_real_outside_band_value_is_not_solved():
    """SOLVED_OUTSIDE_BASE_BAND (the real stored value) must be OUT_OF_BAND."""
    facts = _facts(
        rd_growth_band_verdict=GrowthBandVerdict.OUTSIDE_BASE_BAND.value
    )
    status, reason = _final_status(facts, None)
    assert status == OUT_OF_BAND, (
        f"false SOLVED: verdict={facts['rd_growth_band_verdict']} "
        f"reported as {status} ({reason})"
    )


def test_real_extreme_growth_value_is_not_solved():
    """SOLVED_EXTREME_GROWTH is even less believable than OUTSIDE; not SOLVED."""
    facts = _facts(
        rd_growth_band_verdict=GrowthBandVerdict.EXTREME_GROWTH.value
    )
    status, reason = _final_status(facts, None)
    assert status == OUT_OF_BAND, (
        f"false SOLVED: verdict={facts['rd_growth_band_verdict']} "
        f"reported as {status} ({reason})"
    )


def test_within_band_real_value_is_solved():
    """Control: the genuine within-band value must still be SOLVED."""
    facts = _facts(
        rd_growth_band_verdict=GrowthBandVerdict.WITHIN_BASE_BAND.value
    )
    status, _ = _final_status(facts, None)
    assert status == SOLVED


def test_negative_base_fcf_no_root_is_not_solved():
    facts = _facts(
        rd_status="No Solution In Range",
        rd_growth_band_verdict=GrowthBandVerdict.NEGATIVE_BASE_FCF_NO_VALID_ROOT.value,
    )
    status, _ = _final_status(facts, None)
    assert status != SOLVED


def test_data_quality_warning_is_not_plain_solved():
    """A solve resting on a suspect cash-flow base must not read as SOLVED."""
    facts = _facts(
        rd_growth_band_verdict=GrowthBandVerdict.DATA_QUALITY_WARNING.value
    )
    status, _ = _final_status(facts, None)
    assert status != SOLVED, "DATA_QUALITY_WARNING leaked through as SOLVED"


# --------------------------------------------------------------------------
# Numerical unsoundness must also never be SOLVED
# --------------------------------------------------------------------------
def test_multiple_roots_is_not_solved():
    facts = _facts(
        rd_solver_meta={
            "relative_residual": 1e-12, "converged": True,
            "n_roots_detected": 2, "multiple_roots": True,
        }
    )
    assert _final_status(facts, None)[0] == MULTIPLE_ROOTS


def test_non_convergent_is_not_solved():
    facts = _facts(
        rd_solver_meta={
            "relative_residual": 1e-2, "converged": False,
            "n_roots_detected": 0, "multiple_roots": False,
        }
    )
    assert _final_status(facts, None)[0] == NON_CONVERGENT


def test_nan_residual_is_not_solved():
    facts = _facts(
        rd_solver_meta={
            "relative_residual": float("nan"), "converged": True,
            "n_roots_detected": 1, "multiple_roots": False,
        }
    )
    assert _final_status(facts, None)[0] == DATA_ERROR


def test_missing_convergence_flag_is_not_solved():
    facts = _facts(rd_solver_meta={"relative_residual": 1e-12})
    assert _final_status(facts, None)[0] == NON_CONVERGENT


# --------------------------------------------------------------------------
# Real-ticker end-to-end: MSFT under the frozen snapshot
# --------------------------------------------------------------------------
def test_msft_out_of_band_is_not_reported_solved(msft_data):
    """End-to-end: whatever MSFT solves to, an out-of-band solve is not SOLVED."""
    from classification.classifier import BusinessClassifier
    from models.reverse_dcf import ReverseDCFModel

    profile = BusinessClassifier().classify(msft_data)
    r = ReverseDCFModel().calculate(msft_data, profile)
    bd = r.breakdown
    verdict = bd.get("growth_band_verdict")
    facts = {
        "ticker": "MSFT",
        "rd_status": r.status.value,
        "rd_solver_meta": bd.get("solver_meta") or {},
        "rd_growth_band_verdict": verdict,
        "rd_implied_revenue_cagr": bd.get("implied_revenue_cagr"),
    }
    status, reason = _final_status(facts, None)
    if verdict in (
        GrowthBandVerdict.OUTSIDE_BASE_BAND.value,
        GrowthBandVerdict.EXTREME_GROWTH.value,
        GrowthBandVerdict.DATA_QUALITY_WARNING.value,
    ):
        assert status != SOLVED, (
            f"MSFT verdict={verdict} cagr={bd.get('implied_revenue_cagr')} "
            f"reported as {status} ({reason})"
        )
