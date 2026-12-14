"""T02 — Reverse-valuation correctness.

Checks the inverse problem, not just the forward math:

1. **Round-trip consistency.** For a genuinely monotone EV surface (MSFT under
   the frozen snapshot), pick a growth ``g*``, read off ``EV(g*)`` as the target,
   and require the solver to recover ``g*``. This is the core "forward DCF and
   reverse DCF agree" property.
2. **Boundary roots.** A target exactly equal to an endpoint EV is a solution
   (labelled ``root_at_bound``), but it must clear the same residual bar.
3. **No-root taxonomy.** Each of the four ``_classify_no_root`` outcomes is
   reachable and correctly distinguished; a solver failure must never be
   reported as ``SOLVED``.
4. **Non-monotone surface.** A decreasing EV curve must yield
   ``NO_SOLUTION_IN_RANGE`` with a named failure, never a fabricated root.
5. **Multiple roots.** A non-monotone curve crossing the target twice must be
   flagged ``multiple_roots``, never silently collapsed to one answer.
6. **Non-finite guards.** NaN/inf target EV must be ``DATA_QUALITY_ERROR``.

The synthetic-surface tests use the repo's own ``_LinearEVModel`` harness
(overriding only ``_project_ev``) so the *solve orchestration* is exercised
without re-deriving the FCF bridge.
"""

from __future__ import annotations

import math
from types import SimpleNamespace

import pytest

import models.reverse_dcf as rdm
from config import SolverStatus
from models.reverse_dcf import ReverseDCFModel, _classify_no_root


# --------------------------------------------------------------------------
# Harness: synthetic EV surface (mirrors tests/test_reverse_dcf.py)
# --------------------------------------------------------------------------
class _PolyEVModel(ReverseDCFModel):
    """EV(g) = c0 + c1·g + c2·g² — lets us make monotone or non-monotone curves."""

    def __init__(self, c0: float, c1: float, c2: float = 0.0) -> None:
        super().__init__()
        self._c = (c0, c1, c2)

    def _project_ev(self, data, profile, rev_cagr, wacc, tg, horizon):
        c0, c1, c2 = self._c
        g = float(rev_cagr)
        return c0 + c1 * g + c2 * g * g


def _patch(monkeypatch, model, tv_neg: bool = False):
    def _fake(data, profile, g, _x, wacc, tg, horizon):
        return SimpleNamespace(
            enterprise_value=model._project_ev(data, profile, g, wacc, tg, horizon),
            terminal_fcf_negative=tv_neg,
            fcf_by_year={},
        )

    monkeypatch.setattr(rdm, "project_enterprise_value_from_data", _fake)


# --------------------------------------------------------------------------
# 1. Round-trip on a real, monotone surface
# --------------------------------------------------------------------------
@pytest.mark.parametrize("target_g", [-0.05, 0.0, 0.05, 0.12, 0.25])
def test_round_trip_recovers_growth(msft_data, target_g):
    from classification.classifier import BusinessClassifier
    msft_profile = BusinessClassifier().classify(msft_data)
    m = ReverseDCFModel()
    target_ev = m._project_ev(msft_data, msft_profile, target_g, 0.09, 0.025, 5)
    rev, status, notes, proj = m._solve_revenue_cagr(
        msft_data, msft_profile, target_ev, 0.09, 0.025, 5,
        cagr_lo=-0.10, cagr_hi=0.80,
    )
    assert status == SolverStatus.SOLVED, notes
    assert rev == pytest.approx(target_g, abs=1e-5), (
        f"round-trip failed: asked {target_g}, got {rev}"
    )


def test_round_trip_residual_is_small(msft_data):
    """The recovered growth must reprice to the target within the residual tol."""
    from classification.classifier import BusinessClassifier
    msft_profile = BusinessClassifier().classify(msft_data)
    m = ReverseDCFModel()
    g_star = 0.08
    target_ev = m._project_ev(msft_data, msft_profile, g_star, 0.09, 0.025, 5)
    rev, status, _, _ = m._solve_revenue_cagr(
        msft_data, msft_profile, target_ev, 0.09, 0.025, 5,
        cagr_lo=-0.10, cagr_hi=0.80,
    )
    assert status == SolverStatus.SOLVED
    repriced = m._project_ev(msft_data, msft_profile, rev, 0.09, 0.025, 5)
    rel = abs(repriced - target_ev) / abs(target_ev)
    assert rel <= m.rcfg.price_residual_tol, f"residual {rel:.2e} exceeds tol"


# --------------------------------------------------------------------------
# 2. Boundary roots
# --------------------------------------------------------------------------
def test_exact_upper_boundary_is_a_root(monkeypatch, aapl_data, aapl_profile):
    m = _PolyEVModel(c0=100.0, c1=1000.0)  # EV(0.80) = 900
    _patch(monkeypatch, m)
    meta = {}
    rev, status, notes, _ = m._solve_revenue_cagr(
        aapl_data, aapl_profile, 900.0, 0.09, 0.025, 5,
        cagr_lo=-0.10, cagr_hi=0.80, meta_out=meta,
    )
    assert status == SolverStatus.SOLVED
    assert rev == pytest.approx(0.80, abs=1e-6)
    assert meta.get("root_at_bound") is True


def test_exact_lower_boundary_is_a_root(monkeypatch, aapl_data, aapl_profile):
    m = _PolyEVModel(c0=100.0, c1=1000.0)  # EV(-0.10) = 0
    _patch(monkeypatch, m)
    rev, status, notes, _ = m._solve_revenue_cagr(
        aapl_data, aapl_profile, 0.0, 0.09, 0.025, 5,
        cagr_lo=-0.10, cagr_hi=0.80,
    )
    assert status == SolverStatus.SOLVED
    assert rev == pytest.approx(-0.10, abs=1e-6)


# --------------------------------------------------------------------------
# 3. No-root taxonomy: each class reachable & distinct
# --------------------------------------------------------------------------
def test_above_ceiling_is_no_solution_not_solved(monkeypatch, aapl_data, aapl_profile):
    m = _PolyEVModel(c0=100.0, c1=1000.0)  # max EV(0.80)=900
    _patch(monkeypatch, m)
    meta = {}
    rev, status, notes, _ = m._solve_revenue_cagr(
        aapl_data, aapl_profile, 5000.0, 0.09, 0.025, 5,
        cagr_lo=-0.10, cagr_hi=0.80, meta_out=meta,
    )
    assert rev is None
    assert status == SolverStatus.NO_SOLUTION_IN_RANGE
    assert meta["failure"] == "above_search_ceiling"
    assert meta["no_root_kind"] == "SEARCH_DOMAIN_INSUFFICIENT"


def test_below_floor_is_no_solution(monkeypatch, aapl_data, aapl_profile):
    m = _PolyEVModel(c0=100.0, c1=1000.0)  # min EV(-0.10)=0
    _patch(monkeypatch, m)
    meta = {}
    rev, status, _, _ = m._solve_revenue_cagr(
        aapl_data, aapl_profile, -50.0, 0.09, 0.025, 5,
        cagr_lo=-0.10, cagr_hi=0.80, meta_out=meta,
    )
    assert status == SolverStatus.NO_SOLUTION_IN_RANGE
    assert meta["failure"] == "below_search_floor"


def test_decreasing_surface_reports_named_failure(monkeypatch, aapl_data, aapl_profile):
    """EV falls as growth rises and never reaches a high target."""
    m = _PolyEVModel(c0=1000.0, c1=-500.0)  # EV: 1050 → 600 over [-0.1, 0.8]
    _patch(monkeypatch, m)
    meta = {}
    rev, status, notes, _ = m._solve_revenue_cagr(
        aapl_data, aapl_profile, 2000.0, 0.09, 0.025, 5,
        cagr_lo=-0.10, cagr_hi=0.80, meta_out=meta,
    )
    assert rev is None
    assert status == SolverStatus.NO_SOLUTION_IN_RANGE
    assert meta["ev_direction"] == "decreasing"
    assert meta["failure"] == "ev_decreasing_in_growth"
    assert meta["no_root_kind"] in (
        "NO_ROOT_IN_DOMAIN", "EV_DIRECTION_UNDETERMINED"
    )


def test_classify_no_root_covers_all_branches():
    """Unit-level: the classifier's four outcomes are mutually exclusive."""
    assert _classify_no_root(
        failure="above_search_ceiling", direction_undetermined=False,
        peak_below_target=True) == "SEARCH_DOMAIN_INSUFFICIENT"
    assert _classify_no_root(
        failure="ev_decreasing_in_growth", direction_undetermined=True,
        peak_below_target=True) == "EV_DIRECTION_UNDETERMINED"
    assert _classify_no_root(
        failure="ev_decreasing_in_growth", direction_undetermined=False,
        peak_below_target=True) == "NO_ROOT_IN_DOMAIN"
    assert _classify_no_root(
        failure="ev_decreasing_in_growth", direction_undetermined=False,
        peak_below_target=False) == "SOLVER_NONCONVERGENCE"


# --------------------------------------------------------------------------
# 4/5. Multiple roots must be detected, not collapsed
# --------------------------------------------------------------------------
def test_multiple_roots_are_detected(monkeypatch, aapl_data, aapl_profile):
    """A convex curve (c2>0) crossing the target twice over the band."""
    # EV(g) = 1000 - 600g + 1000g² ; at g=0.1→1040, g=0.5→1150; min at g=0.3→910
    # Target 1000 crosses near g≈0 and g≈0.6.
    m = _PolyEVModel(c0=1000.0, c1=-600.0, c2=1000.0)
    _patch(monkeypatch, m)
    roots = m._scan_roots(aapl_data, aapl_profile, 1000.0, 0.09, 0.025, 5, -0.1, 0.8)
    assert len(roots) >= 2, f"expected >=2 roots, got {roots}"


# --------------------------------------------------------------------------
# 6. Non-finite / invalid input guards
# --------------------------------------------------------------------------
@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf"), None, "x"])
def test_non_finite_target_is_data_quality_error(monkeypatch, aapl_data, aapl_profile, bad):
    m = _PolyEVModel(c0=100.0, c1=1000.0)
    _patch(monkeypatch, m)
    rev, status, notes, _ = m._solve_revenue_cagr(
        aapl_data, aapl_profile, bad, 0.09, 0.025, 5,
        cagr_lo=-0.10, cagr_hi=0.80,
    )
    assert rev is None
    assert status == SolverStatus.NON_FINITE_PROJECTION


@pytest.mark.parametrize("bad_wacc,bad_tg", [(float("nan"), 0.03), (0.09, float("inf"))])
def test_non_finite_wacc_or_tg_is_data_quality_error(
    monkeypatch, aapl_data, aapl_profile, bad_wacc, bad_tg
):
    m = _PolyEVModel(c0=100.0, c1=1000.0)
    _patch(monkeypatch, m)
    rev, status, _, _ = m._solve_revenue_cagr(
        aapl_data, aapl_profile, 500.0, bad_wacc, bad_tg, 5,
        cagr_lo=-0.10, cagr_hi=0.80,
    )
    assert rev is None
    assert status == SolverStatus.NON_FINITE_PROJECTION


def test_never_returns_nan_growth(monkeypatch, aapl_data, aapl_profile):
    """Whatever the status, a returned growth must be finite."""
    m = _PolyEVModel(c0=100.0, c1=1000.0)
    _patch(monkeypatch, m)
    for target in (0.0, 900.0, 5000.0, -50.0):
        rev, status, _, _ = m._solve_revenue_cagr(
            aapl_data, aapl_profile, target, 0.09, 0.025, 5,
            cagr_lo=-0.10, cagr_hi=0.80,
        )
        if rev is not None:
            assert math.isfinite(rev)


# --------------------------------------------------------------------------
# 7. Final output finiteness gate (_non_finite_outputs)
# --------------------------------------------------------------------------
def test_non_finite_outputs_flags_non_finite_target():
    from models.reverse_dcf import _non_finite_outputs

    assert _non_finite_outputs(0.1, {}, float("nan"))
    assert _non_finite_outputs(0.1, {}, float("inf"))
    assert _non_finite_outputs(0.1, {}, None)


def test_non_finite_outputs_flags_non_finite_growth():
    from models.reverse_dcf import _non_finite_outputs

    assert _non_finite_outputs(float("nan"), {}, 100.0)
    assert _non_finite_outputs(None, {}, 100.0)


def test_non_finite_outputs_flags_non_finite_breakdown_value():
    from models.reverse_dcf import _non_finite_outputs

    for key in (
        "implied_revenue_cagr", "target_enterprise_value",
        "implied_wacc", "ev_peak", "ev_peak_growth",
    ):
        assert _non_finite_outputs(0.1, {key: float("inf")}, 100.0), key


def test_non_finite_outputs_clean_case_is_empty():
    from models.reverse_dcf import _non_finite_outputs

    assert _non_finite_outputs(0.1, {"implied_revenue_cagr": 0.1}, 100.0) == []
