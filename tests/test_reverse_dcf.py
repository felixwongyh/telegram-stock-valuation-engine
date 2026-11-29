"""
tests/test_reverse_dcf.py - Reverse DCF Solver Tests
"""
from __future__ import annotations

import copy
from types import SimpleNamespace

import pytest

import models.reverse_dcf as rdm
from models.reverse_dcf import ReverseDCFModel
from config import SolverStatus


class TestReverseDCF:
    def test_reverse_dcf_solves(self, aapl_data, aapl_profile):
        model = ReverseDCFModel()
        ok, reasons = model.applicability_check(aapl_data, aapl_profile)
        assert ok, f"Applicability fail: {reasons}"
        result = model.calculate(aapl_data, aapl_profile)
        assert result.status in (SolverStatus.SOLVED, SolverStatus.APPROXIMATE, SolverStatus.NO_SOLUTION_IN_RANGE)
        if result.is_success() or result.status == SolverStatus.NO_SOLUTION_IN_RANGE:
            assert "implied_fcf_cagr" in result.breakdown

    def test_reverse_dcf_outputs_cagr(self, aapl_data, aapl_profile):
        model = ReverseDCFModel()
        result = model.calculate(aapl_data, aapl_profile)
        cagr = result.breakdown.get("implied_fcf_cagr")
        if cagr is not None:
            assert -0.20 <= cagr <= 1.0

    def test_reverse_dcf_rejects_missing_fcf(self, aapl_data, aapl_profile):
        model = ReverseDCFModel()
        data = copy.deepcopy(aapl_data)
        assert data.ttm is not None
        data.ttm.free_cash_flow = None
        data.ttm.operating_cash_flow = None
        data.ttm.capex = None
        ok, reasons = model.applicability_check(data, aapl_profile)
        assert not ok
        assert any("free_cash_flow" in r.lower() or "ocf" in r.lower() for r in reasons)
        result = model.calculate(data, aapl_profile)
        assert result.status == SolverStatus.INSUFFICIENT_DATA
        assert result.breakdown.get("base_fcf") is None


class TestHorizonIsolation:
    """Session #16 — the horizon must be resolved per call from the profile and
    must never be cached on the shared singleton."""

    @staticmethod
    def _p(bt: str):
        from types import SimpleNamespace
        return SimpleNamespace(business_type=bt)

    def test_reverse_dcf_resolves_per_type(self):
        from config import resolve_forecast_horizon
        m = ReverseDCFModel()
        assert m._resolve_horizon(self._p("SaaS")) == resolve_forecast_horizon("SaaS")
        assert m._resolve_horizon(self._p("Utilities")) == resolve_forecast_horizon("Utilities")
        # Unknown must fall back to the default — NOT inherit Utilities (10).
        assert m._resolve_horizon(self._p("Unknown")) == resolve_forecast_horizon("Unknown")

    def test_reverse_dcf_does_not_mutate_instance_state(self):
        from config import resolve_forecast_horizon
        m = ReverseDCFModel()
        m._resolve_horizon(self._p("Utilities"))
        assert m._resolve_horizon(self._p("Unknown")) == resolve_forecast_horizon("Unknown")
        # No leaked ``horizon`` attribute (the old pollution vector).
        assert not hasattr(m, "horizon")

    def test_dcf_resolves_per_type(self):
        from config import resolve_forecast_horizon
        from models.dcf import DCFModel
        m = DCFModel()
        assert m._resolve_horizon(self._p("Utilities")) == resolve_forecast_horizon("Utilities")
        assert m._resolve_horizon(self._p("Unknown")) == resolve_forecast_horizon("Unknown")

    def test_explicit_override_wins(self):
        from models.dcf import DCFModel
        m = DCFModel(forecast_horizon=9)
        assert m._resolve_horizon(self._p("Utilities")) == 9


class TestConstraintSolver:
    """Session #17 — the constraint-based single-variable solver.

    Hard bounds must report NO_SOLUTION_IN_RANGE (never clamp to the edge);
    monotonicity picks the reachable end; objective errors are INFEASIBLE.
    """

    def test_solves_linear_increasing(self):
        m = ReverseDCFModel()
        s = m._solve_implied_scalar(lambda x: 2.0 * x, 5.0, 0.0, 10.0, True, "x")
        assert s.status == SolverStatus.SOLVED.value
        assert s.value == pytest.approx(2.5, abs=1e-4)
        assert s.rel_residual is not None and s.rel_residual <= m.rcfg.implied_residual_tol

    def test_solves_linear_decreasing(self):
        m = ReverseDCFModel()
        s = m._solve_implied_scalar(lambda x: 10.0 - x, 5.0, 0.0, 10.0, False, "x")
        assert s.status == SolverStatus.SOLVED.value
        assert s.value == pytest.approx(5.0, abs=1e-4)

    def test_target_above_range_is_not_clamped(self):
        m = ReverseDCFModel()
        s = m._solve_implied_scalar(lambda x: 2.0 * x, 1000.0, 0.0, 10.0, True, "营业利润率")
        assert s.status == SolverStatus.NO_SOLUTION_IN_RANGE.value
        assert s.value is None
        assert s.note and ("上界" in s.note)
        assert s.bound_lo == 0.0 and s.bound_hi == 10.0

    def test_target_below_range_is_not_clamped(self):
        m = ReverseDCFModel()
        s = m._solve_implied_scalar(lambda x: 2.0 * x, -1000.0, 0.0, 10.0, True, "x")
        assert s.status == SolverStatus.NO_SOLUTION_IN_RANGE.value
        assert s.value is None
        assert s.note and ("下界" in s.note)

    def test_objective_error_is_infeasible(self):
        m = ReverseDCFModel()

        def boom(_x):
            raise ValueError("no objective")

        s = m._solve_implied_scalar(boom, 1.0, 0.0, 1.0, True, "x")
        assert s.status == SolverStatus.INFEASIBLE.value
        assert s.value is None


class TestImpliedExpectationsPhase2:
    """Session #17 — one-at-a-time implied drivers surfaced in the breakdown."""

    def _ie(self, data, profile):
        m = ReverseDCFModel()
        result = m.calculate(data, profile)
        ie = result.breakdown.get("implied_expectations") or {}
        return m, result, ie

    def test_implied_expectations_populated(self, aapl_data, aapl_profile):
        _, _, ie = self._ie(aapl_data, aapl_profile)
        assert ie.get("method") == "one_at_a_time"
        for key in (
            "implied_operating_margin",
            "implied_fcf_margin",
            "implied_wacc",
            "implied_terminal_growth",
        ):
            assert key in ie, f"missing {key}"

    def test_wacc_and_tg_respect_spread_constraint(self, aapl_data, aapl_profile):
        from forecasts.fcf_projection import MIN_WACC_TG_SPREAD

        _, _, ie = self._ie(aapl_data, aapl_profile)
        base = ie["base_assumptions"]
        ws = ie["implied_wacc"]
        assert ws.bound_lo >= base["terminal_growth"] + MIN_WACC_TG_SPREAD - 1e-9
        gs = ie["implied_terminal_growth"]
        assert gs.bound_hi <= base["wacc"] - MIN_WACC_TG_SPREAD + 1e-9

    def test_implied_operating_margin_roundtrip(self, aapl_data, aapl_profile):
        from forecasts.fcf_projection import project_enterprise_value_shaped

        m, result, ie = self._ie(aapl_data, aapl_profile)
        om = ie["implied_operating_margin"]
        if om.value is None:
            pytest.skip("no implied operating margin inside the constraint range")
        target_ev = result.breakdown["target_enterprise_value"]
        base = ie["base_assumptions"]
        horizon = ie["horizon"]
        _, da_ratio, capex_ratio, nwc_ratio, tax_rate = m._bridge_inputs(
            aapl_data, aapl_profile, horizon
        )
        path = ie.get("path_shape") or {}
        p = project_enterprise_value_shaped(
            aapl_data.ttm.revenue, base["revenue_cagr"], om.value, tax_rate,
            da_ratio, capex_ratio, nwc_ratio, base["wacc"], base["terminal_growth"], horizon,
            growth_shape=path.get("growth_shape"),
            margin_offsets=path.get("margin_offsets"),
        )
        rel = abs(p.enterprise_value - target_ev) / (abs(target_ev) or 1.0)
        if om.status == SolverStatus.SOLVED.value:
            assert rel <= m.rcfg.implied_residual_tol * 1.5
        else:
            assert om.status in (
                SolverStatus.APPROXIMATE.value,
                SolverStatus.NO_SOLUTION_IN_RANGE.value,
            )


class _LinearEVModel(ReverseDCFModel):
    """ReverseDCFModel with a synthetic linear EV surface for solver bookkeeping.

    Only ``_project_ev`` is overridden, so the solve orchestration / endpoint-root
    handling / bracket validation can be exercised without a real FCF bridge.
    """

    def __init__(self, base: float, slope: float) -> None:
        super().__init__()
        self._base = base
        self._slope = slope

    def _project_ev(self, data, profile, rev_cagr, wacc, tg, horizon):  # noqa: D401
        return self._base + self._slope * float(rev_cagr)


def _patch_projection(monkeypatch, model, tv_neg: bool = False):
    """Route the module-level projection helper through the synthetic surface."""

    def _fake(data, profile, g, _x, wacc, tg, horizon):
        return SimpleNamespace(
            enterprise_value=model._project_ev(data, profile, g, wacc, tg, horizon),
            terminal_fcf_negative=tv_neg,
            fcf_by_year={},
        )

    monkeypatch.setattr(rdm, "project_enterprise_value_from_data", _fake)


class TestSolverBoundariesSession18:
    """Session #18 P0/P1 — endpoint roots, invalid brackets, non-monotonicity,
    multiple roots and constant objectives must never yield a fake root."""

    # -- 5A: Revenue CAGR exact boundary (endpoint IS a root) --------------
    def test_revenue_cagr_exact_upper_boundary(self, monkeypatch, aapl_data, aapl_profile):
        m = _LinearEVModel(base=100.0, slope=1000.0)
        _patch_projection(monkeypatch, m)
        # EV(0.80) = 100 + 1000*0.80 = 900 → target hits the upper edge exactly.
        rev, status, notes, proj = m._solve_revenue_cagr(
            aapl_data, aapl_profile, 900.0, 0.09, 0.025, 5,
            cagr_lo=-0.10, cagr_hi=0.80,
        )
        assert status == SolverStatus.SOLVED
        assert rev == pytest.approx(0.80, abs=1e-6)

    def test_revenue_cagr_exact_lower_boundary(self, monkeypatch, aapl_data, aapl_profile):
        m = _LinearEVModel(base=100.0, slope=1000.0)
        _patch_projection(monkeypatch, m)
        # EV(-0.10) = 100 - 100 = 0 → target hits the lower edge exactly.
        rev, status, notes, proj = m._solve_revenue_cagr(
            aapl_data, aapl_profile, 0.0, 0.09, 0.025, 5,
            cagr_lo=-0.10, cagr_hi=0.80,
        )
        assert status == SolverStatus.SOLVED
        assert rev == pytest.approx(-0.10, abs=1e-6)

    # -- 1: Bisection must not run on an invalid bracket -------------------
    def test_finish_root_rejects_invalid_bracket(self):
        m = ReverseDCFModel()

        def obj(x: float) -> float:
            # Continuous at the endpoints but the interior is undefined, so
            # brentq fails and f(a)·f(b) > 0 → must refuse to return a root.
            if x == 0.0:
                return -1.0
            if x == 1.0:
                return -2.0
            raise RuntimeError("interior undefined")

        s = m._finish_root(obj, 0.0, 0.0, 1.0, "x", 0.0, 1.0, 1e-6)
        assert s.status == SolverStatus.NO_SOLUTION_IN_RANGE.value
        assert s.value is None
        assert s.note and "bracket" in s.note

    def test_revenue_cagr_no_bracket_returns_no_solution(self, monkeypatch, aapl_data, aapl_profile):
        m = _LinearEVModel(base=0.0, slope=1.0)
        _patch_projection(monkeypatch, m)
        # Target far above EV(hi)=0.80 → f(a)·f(b) > 0 → no bracket.
        rev, status, notes, proj = m._solve_revenue_cagr(
            aapl_data, aapl_profile, 1000.0, 0.09, 0.025, 5,
            cagr_lo=-0.10, cagr_hi=0.80,
        )
        assert rev is None
        assert status == SolverStatus.NO_SOLUTION_IN_RANGE

    # -- 2: Non-monotonic objective with no root --------------------------
    def test_non_monotonic_no_root(self):
        m = ReverseDCFModel()
        # (x-5)^2 has a minimum at 5; target -1 is unreachable → no root.
        s = m._solve_implied_scalar(lambda x: (x - 5.0) ** 2, -1.0, 0.0, 10.0, True, "x")
        assert s.status == SolverStatus.NO_SOLUTION_IN_RANGE.value
        assert s.value is None

    # -- 2: Multiple roots on a non-monotonic surface ---------------------
    def test_multiple_roots_detected(self):
        m = ReverseDCFModel()
        # (x-5)^2 = 0.8 has two roots (≈4.11 and ≈5.89) inside [0, 10].
        s = m._solve_implied_scalar(lambda x: (x - 5.0) ** 2, 0.8, 0.0, 10.0, True, "x")
        assert s.status == SolverStatus.MULTIPLE_ROOTS.value
        assert s.value is None
        assert s.note and "多解" in s.note

    # -- 5B: Constant objective detection ---------------------------------
    def test_constant_objective_flat(self):
        m = ReverseDCFModel()
        s = m._solve_implied_scalar(lambda x: 5.0, 5.0, 0.0, 10.0, True, "终值增长率")
        assert s.status == SolverStatus.FLAT_OBJECTIVE.value
        assert s.value is None
        assert s.note and "敏感度" in s.note

    def test_constant_objective_mismatched_target(self):
        m = ReverseDCFModel()
        s = m._solve_implied_scalar(lambda x: 5.0, 9.0, 0.0, 10.0, True, "x")
        assert s.status == SolverStatus.NO_SOLUTION_IN_RANGE.value
        assert s.value is None


class TestNegativeTerminalFCFSession18:
    """Session #18 P0/P1 — a suppressed terminal value must downgrade the status."""

    def test_finalize_degrades_solved_when_tv_suppressed(self):
        proj = SimpleNamespace(terminal_fcf_negative=True)
        rev, status, notes, _ = ReverseDCFModel._finalize_revenue_cagr(
            0.10, SolverStatus.SOLVED, [], proj
        )
        assert rev == pytest.approx(0.10)
        assert status == SolverStatus.APPROXIMATE
        assert any("终期 FCF" in n for n in notes)

    def test_finalize_keeps_status_when_tv_ok(self):
        proj = SimpleNamespace(terminal_fcf_negative=False)
        _, status, notes, _ = ReverseDCFModel._finalize_revenue_cagr(
            0.10, SolverStatus.SOLVED, [], proj
        )
        assert status == SolverStatus.SOLVED
        assert not any("终期 FCF" in n for n in notes)

    def test_solve_revenue_cagr_propagates_tv_suppression(self, monkeypatch, aapl_data, aapl_profile):
        m = _LinearEVModel(base=100.0, slope=1000.0)
        _patch_projection(monkeypatch, m, tv_neg=True)
        rev, status, notes, proj = m._solve_revenue_cagr(
            aapl_data, aapl_profile, 500.0, 0.09, 0.025, 5,
            cagr_lo=-0.10, cagr_hi=0.80,
        )
        assert rev is not None
        assert status == SolverStatus.APPROXIMATE
        assert getattr(proj, "terminal_fcf_negative", False) is True

    def test_breakdown_and_expectation_expose_suppression(self, aapl_data, aapl_profile):
        from analysis.expectation import ExpectationAnalyzer

        result = ReverseDCFModel().calculate(aapl_data, aapl_profile)
        assert "terminal_fcf_negative" in result.breakdown
        implied = ExpectationAnalyzer().implied_expectations(aapl_data, aapl_profile)
        tv = implied.terminal_fcf_negative
        assert tv is None or isinstance(tv, bool)
        if tv:
            assert any("终值已抑制" in n for n in implied.implied_constraint_notes)

    def test_suppression_backfilled_for_negative_fcf_name(self, nbis_data):
        """NBIS (deeply FCF-negative): the raw CAGR solve has no projection, but
        the implied block detects a suppressed TV — the top-level flag must be
        backfilled (not left as ``None``) and match the expectation layer."""
        from analysis.expectation import ExpectationAnalyzer
        from classification.classifier import BusinessClassifier

        profile = BusinessClassifier().classify(nbis_data)
        result = ReverseDCFModel().calculate(nbis_data, profile)
        flag = result.breakdown.get("terminal_fcf_negative")
        assert flag is not None
        implied = ExpectationAnalyzer().implied_expectations(nbis_data, profile)
        assert implied.terminal_fcf_negative == flag
        if flag:
            assert any("终值已抑制" in n for n in implied.implied_constraint_notes)


class TestImpliedRoundTripsSession18:
    """Session #18 — every implied driver must reproduce the target EV."""

    def _ie(self, data, profile):
        m = ReverseDCFModel()
        result = m.calculate(data, profile)
        return m, result, (result.breakdown.get("implied_expectations") or {})

    def test_fcf_margin_roundtrip(self, aapl_data, aapl_profile):
        from forecasts.fcf_projection import project_enterprise_value_flat_margin

        m, result, ie = self._ie(aapl_data, aapl_profile)
        s = ie["implied_fcf_margin"]
        if s.value is None:
            pytest.skip("no implied FCF margin inside the constraint range")
        target = result.breakdown["target_enterprise_value"]
        base, horizon = ie["base_assumptions"], ie["horizon"]
        shape = (ie.get("path_shape") or {}).get("growth_shape")
        p = project_enterprise_value_flat_margin(
            aapl_data.ttm.revenue, base["revenue_cagr"], s.value,
            base["wacc"], base["terminal_growth"], horizon,
            growth_shape=shape,
        )
        rel = abs(p.enterprise_value - target) / (abs(target) or 1.0)
        if s.status == SolverStatus.SOLVED.value:
            assert rel <= m.rcfg.implied_residual_tol * 1.5

    def test_wacc_roundtrip(self, aapl_data, aapl_profile):
        from forecasts.fcf_projection import project_enterprise_value_shaped

        m, result, ie = self._ie(aapl_data, aapl_profile)
        s = ie["implied_wacc"]
        if s.value is None:
            pytest.skip("no implied WACC inside the constraint range")
        target = result.breakdown["target_enterprise_value"]
        base, horizon = ie["base_assumptions"], ie["horizon"]
        _, da_ratio, capex_ratio, nwc_ratio, tax_rate = m._bridge_inputs(
            aapl_data, aapl_profile, horizon
        )
        path = ie.get("path_shape") or {}
        p = project_enterprise_value_shaped(
            aapl_data.ttm.revenue, base["revenue_cagr"], base["operating_margin"], tax_rate,
            da_ratio, capex_ratio, nwc_ratio, s.value, base["terminal_growth"], horizon,
            growth_shape=path.get("growth_shape"),
            margin_offsets=path.get("margin_offsets"),
        )
        rel = abs(p.enterprise_value - target) / (abs(target) or 1.0)
        if s.status == SolverStatus.SOLVED.value:
            assert rel <= m.rcfg.implied_residual_tol * 1.5

    def test_terminal_growth_roundtrip(self, aapl_data, aapl_profile):
        from forecasts.fcf_projection import project_enterprise_value_shaped

        m, result, ie = self._ie(aapl_data, aapl_profile)
        s = ie["implied_terminal_growth"]
        if s.value is None:
            pytest.skip("no implied terminal growth inside the constraint range")
        target = result.breakdown["target_enterprise_value"]
        base, horizon = ie["base_assumptions"], ie["horizon"]
        _, da_ratio, capex_ratio, nwc_ratio, tax_rate = m._bridge_inputs(
            aapl_data, aapl_profile, horizon
        )
        path = ie.get("path_shape") or {}
        p = project_enterprise_value_shaped(
            aapl_data.ttm.revenue, base["revenue_cagr"], base["operating_margin"], tax_rate,
            da_ratio, capex_ratio, nwc_ratio, base["wacc"], s.value, horizon,
            growth_shape=path.get("growth_shape"),
            margin_offsets=path.get("margin_offsets"),
        )
        rel = abs(p.enterprise_value - target) / (abs(target) or 1.0)
        if s.status == SolverStatus.SOLVED.value:
            assert rel <= m.rcfg.implied_residual_tol * 1.5


class TestMultiTickerStateIsolation:
    """Session #18 — a shared singleton must not leak state between tickers."""

    def test_shared_instance_matches_fresh_instances(self, aapl_data, msft_data, nvda_data):
        from classification.classifier import BusinessClassifier

        clf = BusinessClassifier()
        a = clf.classify(aapl_data)
        ms = clf.classify(msft_data)
        nv = clf.classify(nvda_data)

        shared = ReverseDCFModel()
        shared_results = [
            shared.calculate(aapl_data, a),
            shared.calculate(msft_data, ms),
            shared.calculate(nvda_data, nv),
        ]
        fresh_results = [
            ReverseDCFModel().calculate(aapl_data, a),
            ReverseDCFModel().calculate(msft_data, ms),
            ReverseDCFModel().calculate(nvda_data, nv),
        ]
        for got, exp in zip(shared_results, fresh_results):
            assert got.status == exp.status
            assert got.breakdown.get("implied_revenue_cagr") == exp.breakdown.get("implied_revenue_cagr")

    def test_horizon_not_leaked_between_tickers(self, aapl_data, msft_data):
        from classification.classifier import BusinessClassifier
        from config import resolve_forecast_horizon
        from forecasts.nwc_utils import business_type_from_profile

        clf = BusinessClassifier()
        a = clf.classify(aapl_data)
        ms = clf.classify(msft_data)
        model = ReverseDCFModel()
        assert model._resolve_horizon(a) == resolve_forecast_horizon(business_type_from_profile(a))
        # A second call must reflect the *new* profile, not the previous horizon.
        assert model._resolve_horizon(ms) == resolve_forecast_horizon(business_type_from_profile(ms))
        assert not hasattr(model, "horizon")


class TestImpliedFcfCagrPeriodBasis:
    """D2 — ``implied_fcf_cagr`` must be a true period CAGR.

    The projection yields ``fcf_by_year[0]`` .. ``fcf_by_year[h-1]`` (years 1..h),
    so the span between the first and last element is ``h - 1`` compounding
    periods, not ``h``. Dividing the log-ratio by ``h`` understates the rate by
    the factor ``(h-1)/h`` — at a 5-year horizon a 10% path was reported as
    8.96%, and on real data MSFT's 24.7% path was reported as 19.3%. It also
    mixed conventions with ``ExpectationAnalyzer.forecast_cagr`` (TTM-anchored,
    exponent ``1/n``) which the report places side by side.
    """

    def test_constant_growth_path_recovers_the_input_rate(self):
        from forecasts.fcf_projection import fcf_cagr_from_projection

        for h in (1, 2, 5, 7, 10):
            for g in (0.10, 0.25, -0.05):
                fcf = [(1.0 + g) ** t for t in range(1, h + 1)]
                got = fcf_cagr_from_projection(fcf, h)
                if h == 1:
                    # A single year has no growth span to measure.
                    assert got is None, f"h=1 must be undefined, got {got!r}"
                    continue
                assert got is not None
                assert abs(got - g) < 1e-12, f"h={h} g={g}: reported {got:.6%}"

    def test_exponent_is_not_h_oriented(self):
        """Regression on the exact defect: log-ratio must equal (h-1)/h·log(1+g)."""
        import math

        from forecasts.fcf_projection import fcf_cagr_from_projection

        g, h = 0.10, 5
        fcf = [(1.0 + g) ** t for t in range(1, h + 1)]
        got = fcf_cagr_from_projection(fcf, h)
        ratio = math.log1p(got) / math.log1p(g)
        # Correct: the two series span the same period, so ratio == 1.
        assert abs(ratio - 1.0) < 1e-12

    def test_uses_one_period_basis_like_sibling_forecast_cagr(self):
        """Must agree with a `(end/start)**(1/n)-1` CAGR over the same series."""
        from forecasts.fcf_projection import fcf_cagr_from_projection

        fcf = [100.0, 118.0, 133.0, 150.0, 171.0]
        n = len(fcf) - 1
        expected = (fcf[-1] / fcf[0]) ** (1 / n) - 1
        assert abs(fcf_cagr_from_projection(fcf, len(fcf)) - expected) < 1e-15


class TestImpliedOperatingMarginDegeneracy:
    """D2b — ``implied_operating_margin`` must be flagged when it is a tautology.

    The solve holds growth at the revenue CAGR that already reproduces the target
    EV and projects along the DCF's own margin path centred on ``hist_om``. With
    every other input fixed, margin is therefore the *only* free variable on a
    path that is already at target — so the solver returns ``hist_om`` itself.
    Measured across the frozen 123-ticker cache: 34 of 44 solved cases returned
    the base margin exactly.

    WACC and terminal growth already carry a ``*_degenerate`` flag for precisely
    this situation; operating margin did not, so the report rendered a
    restatement of the model's own input as an independent market expectation
    ("market-implied operating margin = 41.4%") when it merely echoed the DCF.
    """

    def test_degenerate_flag_present_when_margin_equals_base(self, aapl_data, aapl_profile):
        r = ReverseDCFModel().run(aapl_data, aapl_profile)
        ie = (r.breakdown or {}).get("implied_expectations") or {}
        base_om = (ie.get("base_assumptions") or {}).get("operating_margin")
        solved = ie.get("implied_operating_margin")
        value = getattr(solved, "value", None)
        if value is None or base_om is None:
            pytest.skip("no implied operating margin solved for this fixture")
        if abs(value - base_om) <= max(1e-4, abs(base_om) * 1e-3):
            assert ie.get("implied_operating_margin_degenerate") is True, (
                "margin equals the base input but is not flagged degenerate; "
                "the report will present a tautology as market evidence"
            )
        else:
            # A genuinely different margin must NOT be flagged.
            assert not ie.get("implied_operating_margin_degenerate")

    def test_flag_absent_when_margin_differs(self):
        """The marker must not fire for a genuinely different margin."""
        from models.reverse_dcf import _mark_degenerate_solves

        class _S:
            def __init__(self, v):
                self.value = v

        out = {
            "implied_operating_margin": _S(0.4120),
            "implied_wacc": _S(0.0900),
        }
        _mark_degenerate_solves(
            out, (("implied_operating_margin", 0.2840), ("implied_wacc", 0.0900))
        )
        assert out.get("implied_operating_margin_degenerate") is None
        assert out.get("implied_wacc_degenerate") is True

    def test_marker_tolerates_none_and_missing(self):
        from models.reverse_dcf import _mark_degenerate_solves

        out = {"implied_operating_margin": None}
        _mark_degenerate_solves(out, (("implied_operating_margin", 0.2), ("implied_tg", 0.03)))
        assert "implied_operating_margin_degenerate" not in out
        assert "implied_tg_degenerate" not in out


class TestInflatedTerminalValuePropagation:
    """T2 — the Gordon ``inflated`` flag must survive every layer to the report.

    ``gordon_terminal_value`` returns ``inflated=True`` when ``WACC <= g`` and the
    terminal-value denominator is floored, so the TV is materially overstated.
    The flag was computed and then dropped: ``FcfProjectionResult`` carried only
    ``terminal_fcf_negative``, so nothing above the projection could warn.

    These tests inject the condition artificially, because the live path keeps
    ``tg <= wacc - 0.005`` and would therefore never exercise it.
    """

    def test_projection_result_carries_inflated_false_by_default(self):
        from forecasts.fcf_projection import project_enterprise_value

        r = project_enterprise_value(
            base_revenue=1000.0, revenue_cagr=0.05, operating_margin=0.20,
            tax_rate=0.21, da_ratio=0.03, capex_ratio=0.04,
            nwc_marginal_ratio=0.05, wacc=0.09, terminal_growth=0.025, horizon=5,
        )
        assert r.inflated is False

    def test_projection_flags_inflated_when_wacc_below_growth(self):
        from forecasts.fcf_projection import project_enterprise_value

        r = project_enterprise_value(
            base_revenue=1000.0, revenue_cagr=0.05, operating_margin=0.20,
            tax_rate=0.21, da_ratio=0.03, capex_ratio=0.04,
            nwc_marginal_ratio=0.05, wacc=0.02, terminal_growth=0.03, horizon=5,
        )
        assert r.inflated is True

    def test_all_projection_constructors_expose_the_flag(self):
        """Every FcfProjectionResult constructor must set ``inflated``."""
        from forecasts.fcf_projection import (
            project_enterprise_value_flat_margin,
            project_enterprise_value_shaped,
        )

        kw = dict(base_revenue=1000.0, revenue_cagr=0.05, wacc=0.02,
                  terminal_growth=0.03, horizon=5)
        shaped = project_enterprise_value_shaped(
            kw["base_revenue"], kw["revenue_cagr"], 0.20, 0.21, 0.03, 0.04, 0.05,
            kw["wacc"], kw["terminal_growth"], kw["horizon"],
        )
        flat = project_enterprise_value_flat_margin(
            kw["base_revenue"], kw["revenue_cagr"], 0.10,
            kw["wacc"], kw["terminal_growth"], kw["horizon"],
        )
        assert shaped.inflated is True
        assert flat.inflated is True

    def test_injected_flag_reaches_reverse_dcf_breakdown(
        self, aapl_data, aapl_profile, monkeypatch
    ):
        """End-to-end: force the TV result inflated and read it from the report layer."""
        import forecasts.fcf_projection as fp

        from models.reverse_dcf import ReverseDCFModel

        data, profile = aapl_data, aapl_profile
        real = fp.gordon_terminal_value

        def forced(*a, **kw):
            res = real(*a, **kw)
            res.inflated = True
            return res

        monkeypatch.setattr(fp, "gordon_terminal_value", forced)
        bd = ReverseDCFModel().calculate(data, profile).breakdown or {}
        assert bd.get("terminal_value_inflated") is True, (
            "the injected inflated flag did not reach the reverse-DCF breakdown"
        )

    def test_injected_flag_reaches_expectation_layer(
        self, aapl_data, aapl_profile, monkeypatch
    ):
        """Analysis must be able to read the flag, not just the raw breakdown."""
        import forecasts.fcf_projection as fp

        from analysis.expectation import ExpectationAnalyzer

        data, profile = aapl_data, aapl_profile
        real = fp.gordon_terminal_value

        def forced(*a, **kw):
            res = real(*a, **kw)
            res.inflated = True
            return res

        monkeypatch.setattr(fp, "gordon_terminal_value", forced)
        # ExpectationAnalyzer builds on the same model; read via the public API.
        implied, _gap = ExpectationAnalyzer().gap_analysis(data, profile)
        assert getattr(implied, "terminal_value_inflated", None) is True

    def test_no_warning_when_not_inflated(self, aapl_data, aapl_profile):
        """A healthy solve must not gain a spurious inflated warning."""
        from analysis.expectation import ExpectationAnalyzer

        data, profile = aapl_data, aapl_profile
        implied, _gap = ExpectationAnalyzer().gap_analysis(data, profile)
        assert not getattr(implied, "terminal_value_inflated", False)


class TestFcfCagrAnchorSeparation:
    """T1 — the two implied FCF CAGRs must be separately anchored and labelled.

    ``implied_fcf_cagr`` measures year 1 → year N: one growth step is already
    inside the series, so it excludes the TTM → year 1 leg. ``historical_fcf_cagr``
    and ``base_forecast_fcf_cagr`` both start at TTM, so comparing them against a
    year-1-anchored rate charged the anchor difference to "the market expects more
    growth". Both rates are now reported, each with its own anchor and span, and
    the legacy field keeps its exact original meaning.
    """

    def test_legacy_field_is_unchanged_and_equals_y1_anchor(self, aapl_data, aapl_profile):
        result = ReverseDCFModel().calculate(aapl_data, aapl_profile)
        bd = result.breakdown or {}
        if bd.get("implied_fcf_cagr") is None:
            pytest.skip("AAPL has no solved projection in this fixture")
        assert bd["implied_fcf_cagr"] == bd["implied_fcf_cagr_y1_to_yn"]

    def test_y1_anchor_uses_n_minus_one_periods(self, aapl_data, aapl_profile):
        bd = ReverseDCFModel().calculate(aapl_data, aapl_profile).breakdown or {}
        a = (bd.get("implied_fcf_cagr_anchors") or {}).get("y1_to_yn")
        if not a or a.get("start") is None:
            pytest.skip("no solved projection")
        expected = (a["end"] / a["start"]) ** (1 / a["years"]) - 1
        # The span must be the real one: N points span N-1 periods.
        assert a["years"] == int(a["end_label"].split()[1]) - 1
        assert abs(bd["implied_fcf_cagr_y1_to_yn"] - expected) < 1e-12

    def test_ttm_anchor_uses_one_more_period_than_y1(self, aapl_data, aapl_profile):
        """TTM → year N spans one extra year, because year 1 is already a step."""
        result = ReverseDCFModel().calculate(aapl_data, aapl_profile)
        bd = result.breakdown or {}
        anchors = bd.get("implied_fcf_cagr_anchors") or {}
        y1, ttm = anchors.get("y1_to_yn"), anchors.get("ttm_to_yn")
        if not y1 or not ttm or ttm.get("start") is None:
            pytest.skip("no solved projection")
        assert ttm["years"] == y1["years"] + 1
        expected = (ttm["end"] / ttm["start"]) ** (1 / ttm["years"]) - 1
        assert abs(bd["implied_fcf_cagr_ttm_to_yn"] - expected) < 1e-12

    def test_ttm_anchor_is_bridge_caliber_not_reported_fcf(self, aapl_data, aapl_profile):
        """The anchor must be the bridge FCF, or the caliber-mixing defect returns."""
        result = ReverseDCFModel().calculate(aapl_data, aapl_profile)
        bd = result.breakdown or {}
        ttm = (bd.get("implied_fcf_cagr_anchors") or {}).get("ttm_to_yn") or {}
        if ttm.get("start") is None:
            pytest.skip("no solved projection")
        from forecasts.forecast import ForecastEngine
        from forecasts.nwc_utils import business_type_from_profile

        eng = ForecastEngine(
            horizon_years=5,
            business_type=business_type_from_profile(aapl_profile),
        )
        assert abs(ttm["start"] - eng.bridge_fcf_anchor(aapl_data)) < 1e-6
        # And it must differ from the reported figure, or the distinction is moot.
        assert abs(ttm["start"] - (bd.get("base_fcf") or 0.0)) > 1e-6

    def test_anchor_metadata_states_both_endpoints_and_span(self, aapl_data, aapl_profile):
        bd = ReverseDCFModel().calculate(aapl_data, aapl_profile).breakdown or {}
        anchors = bd.get("implied_fcf_cagr_anchors")
        if not anchors:
            pytest.skip("no solved projection")
        for key, start_label in (("y1_to_yn", "Year 1"), ("ttm_to_yn", "TTM")):
            a = anchors[key]
            assert a["start_label"] == start_label
            assert a["start"] is not None
            assert a["end"] is not None
            assert isinstance(a["years"], int) and a["years"] >= 1
            assert a["end_label"].startswith("Year ")


class TestCagrWithAnchorUndefinedStates:
    """Non-positive anchors never produce a fabricated rate."""

    def test_zero_and_negative_endpoints_return_none(self):
        from forecasts.fcf_projection import cagr_with_anchor

        assert cagr_with_anchor(0.0, 100.0, 5) is None
        assert cagr_with_anchor(100.0, 0.0, 5) is None
        assert cagr_with_anchor(-10.0, 100.0, 5) is None
        assert cagr_with_anchor(100.0, -10.0, 5) is None

    def test_sign_change_is_undefined_not_a_negative_rate(self):
        """A loss-to-profit swing has no real 1/n root, so it is not a rate."""
        from forecasts.fcf_projection import cagr_with_anchor

        assert cagr_with_anchor(-816e6, 1318e6, 3) is None

    def test_none_inputs_and_zero_periods_return_none(self):
        from forecasts.fcf_projection import cagr_with_anchor

        assert cagr_with_anchor(None, 100.0, 3) is None
        assert cagr_with_anchor(100.0, None, 3) is None
        assert cagr_with_anchor(100.0, 200.0, 0) is None

    def test_exponent_is_the_stated_period_count(self):
        from forecasts.fcf_projection import cagr_with_anchor

        for n in (1, 2, 4, 5, 10):
            assert abs(cagr_with_anchor(100.0, 100.0 * 1.10**n, n) - 0.10) < 1e-12


class TestGapComparesLikeWithLike:
    """The history gap and the >25% note must use the TTM-anchored rate."""

    def test_gap_uses_ttm_anchored_rate(self, aapl_data, aapl_profile):
        from analysis.expectation import ExpectationAnalyzer

        implied, gap = ExpectationAnalyzer().gap_analysis(aapl_data, aapl_profile)
        if implied.implied_fcf_cagr_ttm_to_yn is None or gap.historical_fcf_cagr is None:
            pytest.skip("rate not available for this fixture")
        assert abs(
            gap.fcf_gap_vs_history
            - (implied.implied_fcf_cagr_ttm_to_yn - gap.historical_fcf_cagr)
        ) < 1e-12


class TestAnchorJumpDisclosure:
    """A TTM rate dominated by the first-year caliber jump must say so.

    ORCL projects year 1 at 4.04x its TTM bridge anchor, so most of the reported
    TTM→Year N CAGR is the year-0 → year-1 step rather than compounding growth.
    Presenting that as "the market expects 62% growth" would be a fabrication, so
    the jump is recorded and disclosed whenever it is material.
    """

    def test_threshold_is_material_in_both_directions(self):
        """A 1.5x jump up or down is material; a smooth anchor is not."""
        from forecasts.fcf_projection import _anchor_jump_dominates

        assert _anchor_jump_dominates(1.5) is True
        assert _anchor_jump_dominates(4.04) is True
        assert _anchor_jump_dominates(1 / 1.5) is True
        assert _anchor_jump_dominates(0.39) is True
        # Smooth: no disclosure, even though the CAGR is still reported.
        assert _anchor_jump_dominates(1.0) is False
        assert _anchor_jump_dominates(1.4) is False
        assert _anchor_jump_dominates(0.8) is False
        # Absent/absurd ratios never flag.
        assert _anchor_jump_dominates(None) is False
        assert _anchor_jump_dominates(0.0) is False
        assert _anchor_jump_dominates(-2.0) is False

    def test_measurement_and_flag_agree_on_real_data(self, aapl_data, aapl_profile):
        """Whatever the fixture yields, the flag must match the measured ratio."""
        from forecasts.fcf_projection import _anchor_jump_dominates

        bd = ReverseDCFModel().calculate(aapl_data, aapl_profile).breakdown or {}
        ttm = (bd.get("implied_fcf_cagr_anchors") or {}).get("ttm_to_yn") or {}
        if ttm.get("start") is None:
            pytest.skip("no solved projection")
        ratio = ttm.get("anchor_to_year1_ratio")
        assert bool(ttm.get("anchor_jump_dominates")) == _anchor_jump_dominates(ratio)
        # The ratio, when recorded, must equal what the anchors actually say.
        if ratio is not None:
            y1_start = (bd["implied_fcf_cagr_anchors"]["y1_to_yn"])["start"]
            assert abs(ratio - y1_start / ttm["start"]) < 1e-9


class TestCagrDisclosureSurvivesTruncation:
    """The qualifying note must reach the reader, not be cut by the [:3] slice.

    The implied section prints at most three notes. ORCL raises five and the
    anchor-jump note was fourth, so the very disclosure that stops its 61.9%
    CAGR being misread was being dropped. Priority must be by content, not order.
    """

    def test_prioritise_places_caliber_notes_first_and_preserves_order(self):
        from reporting.dashboard import _prioritise_notes

        notes = [
            "普通说明 A",
            "注：隐含 FCF CAGR 存在口径跳变，不应解读为增长预期",
            "普通说明 B",
            "⚠️ 基准 FCF 为负：无法由负现金流解释",
        ]
        out = _prioritise_notes(notes)
        assert len(out) == len(notes)
        assert set(out) == set(notes)
        # The two disclosures come first, in their original relative order.
        assert out[0].startswith("注：隐含") and out[1].startswith("⚠️ 基准")
        # Ordinary notes keep their own order behind them.
        assert out[2:] == ["普通说明 A", "普通说明 B"]

    def test_no_notes_lost_or_duplicated(self):
        from reporting.dashboard import _prioritise_notes

        assert _prioritise_notes([]) == []
        one = ["only note"]
        assert _prioritise_notes(one) == one

    def test_rendered_section_keeps_disclosure_within_first_three(self):
        """The renderer itself must surface the note, not just the helper.

        Built directly so it does not depend on any ticker producing a jump: four
        ordinary notes come first and the disclosure is last, exactly the ORCL
        ordering that was silently truncated.
        """
        from analysis.expectation import ImpliedExpectations
        from reporting.dashboard import ValuationReportBuilder as V

        implied = ImpliedExpectations(
            reverse_dcf_status="Solved",
            implied_fcf_cagr=0.619,
            implied_fcf_cagr_ttm_to_yn=0.619,
            implied_fcf_cagr_y1_to_yn=0.289,
            notes=[
                "普通说明 1",
                "普通说明 2",
                "普通说明 3",
                "注：隐含 FCF CAGR 存在口径跳变，不应解读为增长预期",
            ],
        )
        rendered = V._implied_section(implied)
        tail = rendered.split("**备注:**")[-1]
        assert "口径跳变" in tail, (
            "the qualifying note was truncated out of the rendered section:\n"
            + rendered
        )
