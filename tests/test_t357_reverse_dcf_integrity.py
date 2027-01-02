"""T357 — reverse-DCF data authenticity and SOLVED integrity.

Two demonstrated defects motivated this file:

* a reverse DCF solved happily on statements three years older than the quote
  (the synthetic fixture's FY2023 period against a 2027 valuation instant), and
* a reverse DCF solved on a share count the market capitalisation was not built
  from (market pricing 2x the filed count, a 50% caliber deviation that the
  reconciliation layer already flags as ``consistent=False``).

Both produced ``SOLVED`` with a confident implied growth. The gate now refuses
them as ``DATA_AUTHENTICITY_UNVERIFIED`` and records the failing clause, while a
fresh, caliber-consistent dataset still solves (positive control) and an absent
timestamp is recorded as *unverified* rather than either passed or fabricated.
"""

from __future__ import annotations

import copy
from datetime import date, datetime, timedelta

import pytest

from analysis.final_qualification import evaluate_final_qualification
from benchmark.report import _STATUS_MAP
from classification.classifier import BusinessClassifier
from config import DataSource, SolverStatus
from data import DataValidator, FinancialNormalizer, SyntheticDataProvider
from data.reconciliation import share_count_evidence
from models.reverse_dcf import ReverseDCFModel
from tests._production_shape import (
    as_provider_record,
    sealed_acquisition_record,
)
from models.solved_eligibility import (
    MAX_FINANCIAL_AGE_DAYS,
    SHARE_CALIBER_TOL,
    check_solved_eligibility,
    latest_financial_period_end,
)

QUOTE_INSTANT = datetime(2027, 1, 1)


@pytest.fixture(scope="module")
def base_data():
    raw = SyntheticDataProvider().get_financial_data("AAPL")
    data = FinancialNormalizer().normalize_all(raw)
    DataValidator().validate(data)
    return data


@pytest.fixture(scope="module")
def profile(base_data):
    return BusinessClassifier().classify(base_data)


_QUARTER_ENDS = ("2025-12-31", "2026-03-31", "2026-06-30", "2026-09-30")
_SUMMED = (
    "revenue", "gross_profit", "operating_income", "ebit", "ebitda", "net_income",
    "depreciation_amortization", "capex", "operating_cash_flow", "free_cash_flow",
    "interest_expense", "income_tax", "stock_based_compensation",
)


def _with_genuine_ttm(d, quarter_ends=_QUARTER_ENDS):
    """Give the dataset a real four-quarter TTM, the way production always does.

    T358 made TTM construction provenance part of SOLVED eligibility, so a
    production-shaped fixture must be production-shaped: four contiguous
    quarterly rows whose sum *is* the TTM, built by the same normalizer the
    provider uses.
    """
    from data.models import FinancialStatement

    quarters = []
    for end in quarter_ends:
        stmt = FinancialStatement(
            period_end=end, period_type="quarterly", currency=d.ttm.currency,
            shares_outstanding=d.ttm.shares_outstanding,
        )
        for name in _SUMMED:
            value = getattr(d.ttm, name, None)
            setattr(stmt, name, None if value is None else float(value) / 4.0)
        quarters.append(stmt)
    d.quarterly_income = quarters
    rebuilt = FinancialNormalizer.compute_ttm_from_quarters(quarters)
    assert rebuilt is not None
    d.ttm = rebuilt
    return d


def _as_live(data, *, period_end: str = "2026-09-30"):
    """A production-shaped dataset: real source, dated quote, dated statements."""
    d = copy.deepcopy(data)
    d.source = DataSource.YAHOO_FINANCE
    d.market.price_timestamp = QUOTE_INSTANT
    for stmt in d.annual_income:
        stmt.period_end = period_end
    # Move the quarterly window with the annual period so a stale fixture is
    # stale in *both* the statements and the TTM that was summed from them.
    shift = (
        date.fromisoformat(period_end) - date.fromisoformat("2026-09-30")
    ).days
    ends = [
        (date.fromisoformat(end) + timedelta(days=shift)).isoformat()
        for end in _QUARTER_ENDS
    ]
    # T366: the seal is bound to the exact data, so it happens at the point of
    # use (``_run``) - after the test's own mutations, which are the subject.
    return _with_genuine_ttm(d, ends)


def _run(data, profile, *, live: bool = True):
    """Value ``data``.

    ``live=True`` declares this exact record as the provider's response (sealed
    at the point of use, after the test's own mutations). ``live=False`` keeps a
    demo record's origin, which is what the demo-authority tests exercise.
    """
    if live:
        as_provider_record(data, detail="t357-live")
    return ReverseDCFModel().calculate(data, profile)


def _eligibility(result):
    return result.breakdown.get("solved_eligibility") or {}


# ---------------------------------------------------------------------------
# Defect 1: stale financial statements must not solve
# ---------------------------------------------------------------------------
def test_stale_financials_are_refused(base_data, profile):
    stale = _as_live(base_data, period_end="2023-09-30")

    result = _run(stale, profile)

    assert result.status is SolverStatus.DATA_AUTHENTICITY_UNVERIFIED
    assert not result.is_success()
    # The implied growth must not leak as if it were a solve.
    assert result.breakdown["implied_revenue_cagr"] is None
    assert result.breakdown["rejected_implied_revenue_cagr"] == pytest.approx(
        0.3315559641708298, rel=1e-6
    )
    failed = " ".join(_eligibility(result)["failed"])
    assert "财务数据过旧" in failed
    assert "1189" in failed  # 2023-09-30 -> 2027-01-01, named, not generic


def test_fresh_financials_still_solve(base_data, profile):
    fresh = _as_live(base_data, period_end="2026-09-30")

    result = _run(fresh, profile)

    assert result.status is SolverStatus.SOLVED
    assert _eligibility(result)["failed"] == []
    assert 0 < result.breakdown["implied_revenue_cagr"] < 1.5


def test_future_dated_statements_are_refused(base_data, profile):
    ahead = _as_live(base_data, period_end="2028-06-30")

    result = _run(ahead, profile)

    assert result.status is SolverStatus.DATA_AUTHENTICITY_UNVERIFIED
    assert result.breakdown["implied_revenue_cagr"] is None


@pytest.mark.parametrize(
    "age_days, expected_ok",
    [(0, True), (MAX_FINANCIAL_AGE_DAYS, True), (MAX_FINANCIAL_AGE_DAYS + 1, False)],
)
def test_freshness_boundary_is_exact(age_days, expected_ok, base_data, profile):
    from datetime import timedelta

    d = _as_live(base_data)
    d.market.price_timestamp = datetime(2026, 9, 30) + timedelta(days=age_days)

    result = _run(d, profile)

    assert (result.status is SolverStatus.SOLVED) is expected_ok


# ---------------------------------------------------------------------------
# Defect 2: the share caliber the market prices must back the solve
# ---------------------------------------------------------------------------
def test_share_caliber_mismatch_is_refused(base_data, profile):
    d = _as_live(base_data)
    d.market.shares_outstanding = d.ttm.shares_outstanding * 2.0
    d.market.market_cap = d.market.current_price * d.market.shares_outstanding
    # The reconciliation layer already calls this "inconsistent" — the model
    # must agree instead of solving through it.
    assert share_count_evidence(d).consistent is False

    result = _run(d, profile)

    assert result.status is SolverStatus.DATA_AUTHENTICITY_UNVERIFIED
    assert result.breakdown["implied_revenue_cagr"] is None
    failed = " ".join(_eligibility(result)["failed"])
    assert "股数" in failed and "0.5" in failed


def test_consistent_share_caliber_solves(base_data, profile):
    d = _as_live(base_data)
    assert share_count_evidence(d).consistent is True

    result = _run(d, profile)

    assert result.status is SolverStatus.SOLVED


@pytest.mark.parametrize(
    "deviation, expected_ok",
    [(0.0, True), (SHARE_CALIBER_TOL, True), (SHARE_CALIBER_TOL + 0.01, False)],
)
def test_share_caliber_tolerance_is_exact(deviation, expected_ok, base_data, profile):
    d = _as_live(base_data)
    price = d.market.current_price
    shares = d.ttm.shares_outstanding
    d.market.market_cap = price * shares / (1.0 + deviation)

    result = _run(d, profile)

    assert (result.status is SolverStatus.SOLVED) is expected_ok


# ---------------------------------------------------------------------------
# Absence is recorded, never invented
# ---------------------------------------------------------------------------
def test_synthetic_dataset_records_freshness_as_unverified(base_data, profile):
    # Synthetic data is frozen by design: its dates never move with the clock,
    # so the clause says "unverifiable" instead of manufacturing a failure.
    # T362 / F-4: a demo input is display data, so it is capped below SOLVED.
    result = _run(base_data, profile)

    assert result.status is SolverStatus.APPROXIMATE
    assert "financial_period_fresh:no_valuation_date" in _eligibility(result)["unverified"]


def test_undated_period_is_recorded_not_passed(base_data):
    undated = copy.deepcopy(base_data)
    undated.source = DataSource.YAHOO_FINANCE
    undated.market.price_timestamp = QUOTE_INSTANT
    for stmt in list(undated.annual_income) + [undated.ttm]:
        stmt.period_end = "TTM"

    result = check_solved_eligibility(
        price=undated.market.current_price,
        shares=undated.ttm.shares_outstanding,
        target_ev=1e12,
        wacc=0.09,
        terminal_growth=0.02,
        solver_meta={"converged": True, "relative_residual": 1e-12,
                     "search_bounds": [-0.5, 1.5], "solver_method": "brentq"},
        implied_revenue_cagr=0.05,
        value_per_share=1.0,
        growth_band_verdict="SOLVED_WITHIN_BASE_BAND",
        recompute_ev=lambda g: 1e12,
        valuation_date=undated.market.price_timestamp,
        latest_period_end=latest_financial_period_end(undated),
        market_cap=undated.market.market_cap,
        # T364 / D: the evidence arguments are no longer optional-with-a-pass.
        # This case is about the freshness clause, so the others are supplied
        # genuinely; omitting them is tested separately.
        ttm_provenance={"kind": "quarterly_sum", "verified_against_quarters": True,
                        "annual_evidence": [], "imputed_fields": []},
        ttm_integrity={"quarters_available": 4, "usable": True,
                       "blocking_codes": [], "omitted_quarters": [],
                       "ambiguous_period_rows": [], "lags_latest_quarter": False},
        share_count_audit={"verified": True},
        acquisition=sealed_acquisition_record(),
    )

    assert result.ok is True
    assert "financial_period_fresh:no_dated_period" in result.unverified


# ---------------------------------------------------------------------------
# Period-end resolution (the provider's annual fallback embeds its date)
# ---------------------------------------------------------------------------
def test_latest_period_end_resolves_fallback_ttm_and_quarters():
    class _S:
        def __init__(self, period_end):
            self.period_end = period_end

    class _D:
        pass

    d = _D()
    d.ttm = _S("TTM(approx from 2023-09-30)")
    d.annual_income = [_S("2023-09-30"), _S("2022-09-30")]
    d.quarterly_income = []
    assert latest_financial_period_end(d) == date(2023, 9, 30)

    d.quarterly_income = [_S("2024-06-30"), _S("2024-03-31")]
    assert latest_financial_period_end(d) == date(2024, 6, 30)

    d.ttm = _S("TTM")
    d.annual_income = []
    d.quarterly_income = []
    assert latest_financial_period_end(d) is None


# ---------------------------------------------------------------------------
# Implied FCF growth mathematics
# ---------------------------------------------------------------------------
def test_implied_fcf_growth_reconciles_with_its_projection_anchors(base_data, profile):
    result = _run(base_data, profile)
    anchors = result.breakdown["implied_fcf_cagr_anchors"]["y1_to_yn"]
    start, end, years = anchors["start"], anchors["end"], anchors["years"]

    expected = (end / start) ** (1.0 / years) - 1.0

    assert result.breakdown["implied_fcf_cagr"] == pytest.approx(expected, rel=1e-9)
    assert result.breakdown["implied_fcf_cagr_y1_to_yn"] == pytest.approx(expected, rel=1e-9)


# ---------------------------------------------------------------------------
# Downstream consumers must handle the new refusal without promoting it
# ---------------------------------------------------------------------------
def test_new_status_is_mapped_and_never_qualifies(base_data, profile):
    assert (
        _STATUS_MAP["Data Authenticity Unverified (Financials, Share Caliber, Net Debt or TTM Construction)"]
        == "DATA_ERROR"
    )
    stale = _as_live(base_data, period_end="2023-09-30")
    result = _run(stale, profile)
    facts = {
        "rd_status": result.status.value,
        "rd_solver_meta": result.breakdown.get("solver_meta"),
        "price": result.breakdown.get("target_equity_value"),
    }
    qualification = evaluate_final_qualification(facts)
    assert qualification.final_status != "SOLVED"


# ---------------------------------------------------------------------------
# Defect 3: an unverified net debt must not be bridged as zero
# ---------------------------------------------------------------------------
def test_missing_debt_and_cash_refuse_the_solve(base_data, profile):
    d = _as_live(base_data)
    d.market.total_debt = None
    d.market.cash_and_equivalents = None
    d.market.net_debt = None
    d.market.enterprise_value = None

    result = _run(d, profile)

    assert result.status is SolverStatus.DATA_AUTHENTICITY_UNVERIFIED
    assert result.breakdown["implied_revenue_cagr"] is None
    failed = " ".join(_eligibility(result)["failed"])
    assert "净债务未验证" in failed
    audit = result.breakdown["data_authenticity"]
    assert audit["net_debt_verified"] is False
    assert audit["missing_bridge_inputs"] == ["net_debt"]


def test_explicit_net_debt_alone_still_solves(base_data, profile):
    d = _as_live(base_data)
    d.market.total_debt = None
    d.market.cash_and_equivalents = None
    d.market.net_debt = 12e9  # a verified claim, not an assumption

    result = _run(d, profile)

    assert result.status is SolverStatus.SOLVED
    assert result.breakdown["data_authenticity"]["net_debt_verified"] is True


def test_verified_zero_net_debt_is_not_punished(base_data, profile):
    d = _as_live(base_data)
    d.market.total_debt = 0.0
    d.market.cash_and_equivalents = 0.0
    d.market.net_debt = None

    result = _run(d, profile)

    assert result.status is SolverStatus.SOLVED
    assert result.breakdown["data_authenticity"]["net_debt_verified"] is True
