"""T09 — SOLVED-eligibility gate: every clause is load-bearing.

``check_solved_eligibility`` is the last line of defence against a false SOLVED:
it re-verifies ten independent promises before a status is allowed to stand.

This suite drives a *known-good* baseline (all ten clauses true) and then breaks
exactly one clause at a time, requiring the gate to fail and name that clause.
It also proves the gate is additive (never upgrades) and that the wiring inside
``ReverseDCFModel.calculate`` actually demotes SOLVED -> APPROXIMATE.
"""

from __future__ import annotations

import pytest

from models.solved_eligibility import check_solved_eligibility
from tests._production_shape import eligibility_evidence


def _kwargs(**over):
    """A fully-passing argument set: all ten clauses satisfied."""
    base = dict(
        price=100.0,
        shares=1_000.0,
        target_ev=100_000.0,
        wacc=0.09,
        terminal_growth=0.03,
        solver_meta={
            "converged": True,
            "relative_residual": 1e-10,
            "search_bounds": [-0.1, 0.8],
            "solver_method": "brentq (bracketed)",
        },
        implied_revenue_cagr=0.08,
        value_per_share=100.0,
        growth_band_verdict="SOLVED_WITHIN_BASE_BAND",
        projection_inputs_ok=True,
        model_applicable=True,
        data_quality_blocking=False,
        price_residual_tol=1e-4,
        recompute_ev=lambda g: 100_000.0,
        # T364 / D: the production-evidence arguments are mandatory.
        **eligibility_evidence(),
    )
    base.update(over)
    return base


def test_baseline_passes():
    r = check_solved_eligibility(**_kwargs())
    assert r.ok, f"baseline should pass but failed: {r.failed}"
    assert r.failed == []
    assert all(r.checks.values())


# --------------------------------------------------------------------------
# Each clause, broken alone, must demote
# --------------------------------------------------------------------------
@pytest.mark.parametrize(
    "over,clause",
    [
        ({"price": 0.0}, "finite_price_and_shares"),
        ({"price": float("nan")}, "finite_price_and_shares"),
        ({"shares": -1.0}, "finite_price_and_shares"),
        ({"shares": float("inf")}, "finite_price_and_shares"),
        ({"target_ev": float("nan")}, "finite_target_wacc_tg"),
        ({"wacc": float("inf")}, "finite_target_wacc_tg"),
        ({"terminal_growth": float("nan")}, "finite_target_wacc_tg"),
        ({"projection_inputs_ok": False}, "projection_inputs_ok"),
        ({"model_applicable": False}, "model_applicable"),
        ({"data_quality_blocking": True}, "no_blocking_data_quality"),
        # T17: convergence is a recorded True, not any truthy value. A string
        # "false" is truthy, so ``bool(meta["converged"])`` would pass it.
        ({"solver_meta": {"converged": "false", "relative_residual": 1e-10,
                          "search_bounds": [-0.1, 0.8], "solver_method": "brentq"}},
         "solver_converged"),
        ({"solver_meta": {"converged": 1, "relative_residual": 1e-10,
                          "search_bounds": [-0.1, 0.8], "solver_method": "brentq"}},
         "solver_converged"),
        ({"implied_revenue_cagr": float("nan")}, "outputs_finite"),
        ({"value_per_share": float("inf")}, "outputs_finite"),
        ({"growth_band_verdict": None}, "band_and_root_recorded"),
        ({"recompute_ev": None}, "root_independently_recomputed"),
    ],
)
def test_single_clause_failure_demotes(over, clause):
    r = check_solved_eligibility(**_kwargs(**over))
    assert not r.ok, f"gate passed despite breaking {clause}"
    assert r.checks[clause] is False, f"{clause} not flagged; failed={r.failed}"


def test_solver_not_converged_demotes():
    r = check_solved_eligibility(
        **_kwargs(solver_meta={
            "converged": False, "relative_residual": 1e-10,
            "search_bounds": [-0.1, 0.8], "solver_method": "brentq",
        })
    )
    assert not r.ok
    assert r.checks["solver_converged"] is False


def test_residual_above_tolerance_demotes():
    r = check_solved_eligibility(
        **_kwargs(solver_meta={
            "converged": True, "relative_residual": 1e-2,
            "search_bounds": [-0.1, 0.8], "solver_method": "brentq",
        })
    )
    assert not r.ok
    assert r.checks["residual_within_tolerance"] is False


def test_non_finite_residual_demotes():
    """nan <= tol is False, so this must be caught explicitly (not slip through)."""
    r = check_solved_eligibility(
        **_kwargs(solver_meta={
            "converged": True, "relative_residual": float("nan"),
            "search_bounds": [-0.1, 0.8], "solver_method": "brentq",
        })
    )
    assert not r.ok
    assert r.checks["residual_within_tolerance"] is False


def test_root_recompute_mismatch_demotes():
    r = check_solved_eligibility(
        **_kwargs(recompute_ev=lambda g: 123_456.0)  # 23% off target
    )
    assert not r.ok
    assert r.checks["root_independently_recomputed"] is False


def test_root_recompute_raising_demotes():
    def _boom(_g):
        raise RuntimeError("projection exploded")

    r = check_solved_eligibility(**_kwargs(recompute_ev=_boom))
    assert not r.ok
    assert r.checks["root_independently_recomputed"] is False


def test_missing_search_bounds_demotes():
    r = check_solved_eligibility(
        **_kwargs(solver_meta={
            "converged": True, "relative_residual": 1e-10,
            "solver_method": "brentq",
        })
    )
    assert not r.ok
    assert r.checks["band_and_root_recorded"] is False


# --------------------------------------------------------------------------
# Gate is additive: it only ever demotes
# --------------------------------------------------------------------------
def test_gate_never_upgrades_and_reports_every_clause():
    """T357 added two data-authenticity clauses (11, 12) to the original ten.

    The contract this test protects is that the gate reports *every* clause it
    evaluates - so the assertion names them instead of counting to a constant
    that silently drifts when a clause is added or removed.
    """
    r = check_solved_eligibility(**_kwargs())
    assert set(r.checks) == {
        "finite_price_and_shares",
        "finite_target_wacc_tg",
        "projection_inputs_ok",
        "model_applicable",
        "no_blocking_data_quality",
        "solver_converged",
        "root_independently_recomputed",
        "residual_within_tolerance",
        "outputs_finite",
        "band_and_root_recorded",
        "financial_period_fresh",
        "share_caliber_consistent",
        "ev_bridge_verified",
        "ttm_construction_genuine",
        "ttm_window_integrity",
        # T360 / F-2: the denominator is verified against the source statements.
        "share_count_value_verified",
        # T364 / F-4: production authority comes from the acquisition boundary.
        "trusted_acquisition",
    }, f"unexpected clause set: {sorted(r.checks)}"


def test_multiple_failures_all_reported():
    r = check_solved_eligibility(
        **_kwargs(price=float("nan"), model_applicable=False, recompute_ev=None)
    )
    assert not r.ok
    assert len(r.failed) >= 3


# --------------------------------------------------------------------------
# Wiring: ReverseDCFModel.calculate demotes SOLVED when the gate fails
# --------------------------------------------------------------------------
def test_calculate_demotes_solved_when_gate_fails(msft_data, monkeypatch):
    """If the eligibility gate fails, a solved run must not stay SOLVED."""
    from classification.classifier import BusinessClassifier
    import models.reverse_dcf as rdm
    import models.solved_eligibility as se

    profile = BusinessClassifier().classify(msft_data)
    base = rdm.ReverseDCFModel().calculate(msft_data, profile)
    if base.status.value != "Solved":
        pytest.skip("MSFT did not solve under this snapshot; wiring untestable")

    monkeypatch.setattr(
        se, "check_solved_eligibility",
        lambda **kw: se.EligibilityResult(
            ok=False, failed=["forced"], checks={"forced": False}
        ),
    )
    r = rdm.ReverseDCFModel().calculate(msft_data, profile)
    assert r.status.value != "Solved", "gate failure did not demote a SOLVED result"
    assert r.breakdown.get("solved_eligibility", {}).get("passed") is False


def test_non_finite_growth_fails_recompute_clause_specifically():
    """A non-finite growth cannot be 'independently recomputed'.

    The aggregate gate already fails via ``outputs_finite``, so this asserts the
    *recompute clause itself* is False — otherwise the two clauses are
    indistinguishable and either could be silently deleted.
    """
    r = check_solved_eligibility(**_kwargs(implied_revenue_cagr=float("nan")))
    assert r.checks["root_independently_recomputed"] is False
    assert r.checks["outputs_finite"] is False
