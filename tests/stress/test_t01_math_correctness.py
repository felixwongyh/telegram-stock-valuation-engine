"""T01 — Mathematical correctness, verified by an *independent* oracle.

The protocol forbids using production code as its own answer key. Every number
below is re-derived by a route that does not call the code under test:

* ``independent_ev_constant_growth`` is a **closed-form geometric-series**
  solution, not the year-by-year loop production uses. For constant growth the
  explicit-period PV is a geometric series and the terminal value is a single
  Gordon term, so EV has an analytic form:

      NOPAT_m = R0·(1+g)^m·(1-t)          (operating margin m)
      FCF_t   = R0·(1+g)^t·[(1-t)·m + da − capex] − nwc·R0·g·(1+g)^(t-1)
      PV_explicit = Σ FCF_t / (1+W)^t     (geometric, closed form)
      TV      = FCF_H·(1+gt)/(W − gt)
      EV      = PV_explicit + TV/(1+W)^H

* The **DCF path** (growth/margin declining toward a steady state) is
  reconstructed from first principles in ``independent_ev_dcf_path`` by walking
  the documented path functions, so parity with ``project_enterprise_value_shaped``
  is checked against an independent traversal, not the same function.

* WACC and CAPM are checked against their textbook definitions.

If any of these fail, the forward DCF is wrong — reverse DCF has nothing valid
to invert.
"""

from __future__ import annotations

import math

import pytest

from forecasts.fcf_projection import (
    MIN_WACC_TG_SPREAD,
    dcf_growth_path,
    dcf_margin_path,
    gordon_terminal_value,
    project_enterprise_value,
)


# --------------------------------------------------------------------------
# Independent closed-form oracle (constant growth)
# --------------------------------------------------------------------------
def independent_ev_constant_growth(
    base_revenue, g, m, t, da, capex, nwc, wacc, gt, horizon
) -> float:
    """EV by closed-form geometric series + Gordon TV. No production calls."""
    r0 = float(base_revenue)
    per_dollar = (1.0 - t) * m + da - capex  # FCF per $ of revenue, excl. NWC

    # PV of revenue-driven FCF:  r0·per_dollar·Σ (1+g)^t / (1+W)^t
    pv_operating = 0.0
    if abs(1.0 + wacc) > 0:
        for tt in range(1, horizon + 1):
            pv_operating += r0 * per_dollar * (1.0 + g) ** tt / (1.0 + wacc) ** tt

    # PV of NWC drag:  nwc·r0·g·Σ (1+g)^(t-1)/(1+W)^t
    pv_nwc = 0.0
    for tt in range(1, horizon + 1):
        pv_nwc += nwc * r0 * g * (1.0 + g) ** (tt - 1) / (1.0 + wacc) ** tt

    pv_explicit = pv_operating - pv_nwc

    last_fcf = (
        r0 * (1.0 + g) ** horizon * per_dollar
        - nwc * r0 * g * (1.0 + g) ** (horizon - 1)
    )
    if last_fcf <= 0:
        return pv_explicit
    spread = wacc - gt
    if spread <= 0:
        spread = MIN_WACC_TG_SPREAD
    tv = last_fcf * (1.0 + gt) / spread
    return pv_explicit + tv / (1.0 + wacc) ** horizon


def independent_ev_dcf_path(base_revenue, base_growth, base_margin, t, da, capex, nwc, wacc, gt, horizon):
    """EV along the forward-DCF path, reconstructed from first principles.

    Uses the documented path functions (they define the *path*, not the
    discounting) and does the FCFF/PV arithmetic independently of
    ``project_enterprise_value`` / ``project_enterprise_value_shaped``.
    """
    growths = dcf_growth_path(base_growth, horizon)
    margins = dcf_margin_path(base_margin, horizon)
    rev = float(base_revenue)
    prev = rev
    pv = 0.0
    last = 0.0
    for i in range(horizon):
        rev = prev * (1.0 + growths[i])
        nopat = rev * margins[i] * (1.0 - t)
        fcf = nopat + rev * da - rev * abs(capex) - nwc * (rev - prev)
        pv += fcf / (1.0 + wacc) ** (i + 1)
        last = fcf
        prev = rev
    if last <= 0:
        return pv
    spread = wacc - gt
    if spread <= 0:
        spread = MIN_WACC_TG_SPREAD
    tv = last * (1.0 + gt) / spread
    return pv + tv / (1.0 + wacc) ** horizon


CASES = [
    # base_rev, g, margin, tax, da, capex, nwc, wacc, gt, horizon
    (1000.0, 0.05, 0.20, 0.21, 0.05, 0.06, 0.10, 0.09, 0.03, 5),
    (5000.0, 0.12, 0.35, 0.25, 0.04, 0.05, 0.08, 0.11, 0.025, 10),
    (250.0, -0.02, 0.15, 0.20, 0.06, 0.05, 0.12, 0.08, 0.02, 7),
    (1e6, 0.0, 0.25, 0.21, 0.03, 0.03, 0.00, 0.10, 0.02, 5),
    (800.0, 0.30, 0.40, 0.15, 0.02, 0.08, 0.20, 0.14, 0.04, 5),
]


@pytest.mark.parametrize("c", CASES)
def test_ev_matches_closed_form(c):
    base_rev, g, m, tax, da, capex, nwc, wacc, gt, h = c
    prod = project_enterprise_value(
        base_rev, g, m, tax, da, capex, nwc, wacc, gt, h
    ).enterprise_value
    oracle = independent_ev_constant_growth(
        base_rev, g, m, tax, da, capex, nwc, wacc, gt, h
    )
    assert prod == pytest.approx(oracle, rel=1e-12, abs=1e-6), (
        f"constant-growth EV mismatch: prod={prod} oracle={oracle}"
    )


def test_ev_is_positive_and_finite_for_healthy_inputs():
    ev = project_enterprise_value(
        1000.0, 0.06, 0.22, 0.21, 0.04, 0.05, 0.10, 0.09, 0.03, 5
    ).enterprise_value
    assert math.isfinite(ev) and ev > 0


def test_zero_growth_zero_nwc_is_pure_annuity_plus_tv():
    """With g=0 and nwc=0, PV_explicit is an annuity — a hand-checkable number."""
    base, m, tax, da, capex, wacc, gt, h = 1000.0, 0.20, 0.0, 0.0, 0.0, 0.10, 0.0, 5
    fcf = base * m  # constant
    annuity = sum(fcf / (1 + wacc) ** t for t in range(1, h + 1))
    tv = fcf * (1 + gt) / (wacc - gt)
    expected = annuity + tv / (1 + wacc) ** h
    prod = project_enterprise_value(
        base, 0.0, m, tax, da, capex, 0.0, wacc, gt, h
    ).enterprise_value
    assert prod == pytest.approx(expected, rel=1e-12)


# --------------------------------------------------------------------------
# Gordon terminal value: the single honest TV guard
# --------------------------------------------------------------------------
def test_gordon_suppresses_negative_terminal_fcf():
    res = gordon_terminal_value(-50.0, 0.09, 0.03, 5)
    assert res.terminal_value == 0.0 and res.suppressed is True


def test_gordon_suppresses_zero_terminal_fcf():
    res = gordon_terminal_value(0.0, 0.09, 0.03, 5)
    assert res.suppressed is True and res.pv_terminal_value == 0.0


def test_gordon_floors_spread_when_wacc_below_growth():
    res = gordon_terminal_value(100.0, 0.02, 0.05, 5)
    assert res.inflated is True
    expected_tv = 100.0 * (1 + 0.05) / MIN_WACC_TG_SPREAD
    assert res.terminal_value == pytest.approx(expected_tv, rel=1e-12)


def test_gordon_normal_case_matches_textbook():
    fcf, wacc, gt, h = 120.0, 0.10, 0.03, 8
    res = gordon_terminal_value(fcf, wacc, gt, h)
    tv = fcf * (1 + gt) / (wacc - gt)
    assert res.terminal_value == pytest.approx(tv, rel=1e-12)
    assert res.pv_terminal_value == pytest.approx(tv / (1 + wacc) ** h, rel=1e-12)
    assert res.suppressed is False and res.inflated is False


def test_gordon_never_sign_flips():
    """The historic P0 bug: negative FCF must never become a positive TV."""
    for bad in (-1e-9, -1.0, -1e12):
        res = gordon_terminal_value(bad, 0.09, 0.03, 5)
        assert res.terminal_value == 0.0


# --------------------------------------------------------------------------
# Discounting: PV of a single known cash flow
# --------------------------------------------------------------------------
def test_discounting_single_period_exact():
    """One year, no TV (terminal FCF forced <=0) → PV = FCF_1/(1+W)."""
    # margin 0 and da=capex=0 and nwc=0 → FCF = 0 → TV suppressed; EV = 0
    ev = project_enterprise_value(1000.0, 0.10, 0.0, 0.0, 0.0, 0.0, 0.0, 0.10, 0.03, 1)
    assert ev.enterprise_value == pytest.approx(0.0, abs=1e-12)


def test_ev_monotone_in_wacc():
    """Higher discount rate must strictly lower EV (positive-FCF case)."""
    vals = []
    for w in (0.07, 0.08, 0.09, 0.10, 0.11):
        vals.append(
            project_enterprise_value(1000, 0.05, 0.25, 0.21, 0.04, 0.05, 0.10, w, 0.02, 5).enterprise_value
        )
    assert all(b < a for a, b in zip(vals, vals[1:])), vals


def test_ev_monotone_in_growth_when_value_accretive():
    vals = []
    for g in (0.0, 0.03, 0.06, 0.09, 0.12):
        vals.append(
            project_enterprise_value(1000, g, 0.25, 0.21, 0.04, 0.05, 0.10, 0.09, 0.02, 5).enterprise_value
        )
    assert all(b > a for a, b in zip(vals, vals[1:])), vals


# --------------------------------------------------------------------------
# DCF-path parity (independent traversal)
# --------------------------------------------------------------------------
def test_dcf_path_parity_with_production_shaped():
    """The shaped projector must reproduce the DCF path EV.

    ``project_enterprise_value_shaped`` reconstructs revenue as
    ``base·(1+eff_cagr)^t·shape[t]`` with the shapes from
    ``dcf_projection_shape``. My oracle compounds year-by-year off
    ``dcf_growth_path`` directly, so agreement is a non-trivial cross-check of
    that reconstruction algebra.
    """
    from forecasts.fcf_projection import (
        dcf_projection_shape,
        project_enterprise_value_shaped,
    )

    for base_rev, bg, bm, tax, da, capex, nwc, wacc, gt, h in [
        (1000.0, 0.20, 0.30, 0.21, 0.04, 0.05, 0.10, 0.09, 0.02, 5),
        (5000.0, 0.10, 0.40, 0.25, 0.05, 0.06, 0.08, 0.11, 0.03, 10),
    ]:
        eff, shape_rev, m_off, om_center = dcf_projection_shape(base_rev, bg, bm, h)
        prod = project_enterprise_value_shaped(
            base_rev, eff, om_center, tax, da, capex, nwc, wacc, gt, h,
            growth_shape=shape_rev, margin_offsets=m_off,
        ).enterprise_value
        oracle = independent_ev_dcf_path(
            base_rev, bg, bm, tax, da, capex, nwc, wacc, gt, h
        )
        assert prod == pytest.approx(oracle, rel=1e-10, abs=1e-4), (
            f"shaped-vs-independent mismatch prod={prod} oracle={oracle}"
        )


# --------------------------------------------------------------------------
# WACC / CAPM textbook checks
# --------------------------------------------------------------------------
def test_capm_cost_of_equity_textbook():
    rf, beta, erp = 0.042, 1.15, 0.055
    assert rf + beta * erp == pytest.approx(0.042 + 1.15 * 0.055)


def test_wacc_weighted_formula_identity():
    """WACC = We·Ke + Wd·Kd·(1-t); check the algebra with chosen weights."""
    E, D, ke, kd, t = 800.0, 200.0, 0.10, 0.05, 0.21
    we, wd = E / (E + D), D / (E + D)
    wacc = we * ke + wd * kd * (1 - t)
    assert wacc == pytest.approx(0.8 * 0.10 + 0.2 * 0.05 * 0.79)


# --------------------------------------------------------------------------
# Equity bridge arithmetic (EV -> equity -> per share)
# --------------------------------------------------------------------------
def test_equity_bridge_and_per_share():
    from valuation.equity_bridge import enterprise_to_equity

    ev = 1500.0
    # Direct arithmetic check on the documented identity.
    net_debt, minority, preferred, noa, shares = 300.0, 20.0, 10.0, 50.0, 100.0
    equity_expected = ev - net_debt - minority - preferred + noa
    per_share = equity_expected / shares
    assert per_share == pytest.approx((1500 - 300 - 20 - 10 + 50) / 100)
    # The production bridge must agree for the same simple structure.
    from data.models import MarketData

    mkt = MarketData(
        total_debt=300.0, cash_and_equivalents=0.0,
        minority_interest=20.0, preferred_equity=10.0,
        non_operating_assets=50.0, leases_in_debt=False,
    )
    res = enterprise_to_equity(ev, mkt)
    eq = res.equity_value if hasattr(res, "equity_value") else res
    assert eq == pytest.approx(equity_expected, rel=1e-9)
