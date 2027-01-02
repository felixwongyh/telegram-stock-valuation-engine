"""T358 — the three false-SOLVED paths found by the T357 Role-B audit.

B1  an annual statement relabelled ``TTM(approx from ...)`` solved.
B2  the four-quarter window was never integrity-checked in production.
B3  the final qualification gate accepted a serialized record whose ten
    arithmetic clauses were true even when the data-authenticity clauses were
    false or absent.

Each test below drives the real production path (``ReverseDCFModel.calculate``)
or the real gate (``analysis.final_qualification._numerical_gate``). None of them
assert on source text: they assert on statuses, clause values and refusal
reasons, because the defect being prevented is a confident number, not a string.
"""

from __future__ import annotations

import copy
from datetime import datetime

import pytest

from analysis.final_qualification import (
    FinalStatus,
    _numerical_gate,
    evaluate_final_qualification,
)
from classification.classifier import BusinessClassifier
from config import DataSource, GrowthBandVerdict, SolverStatus
from data import DataValidator, FinancialNormalizer, SyntheticDataProvider
from data.models import FinancialStatement
from data.ttm_integrity import (
    TTM_PROVENANCE_ANNUAL_FALLBACK,
    TTM_PROVENANCE_QUARTERLY_SUM,
    TTM_PROVENANCE_UNKNOWN,
    check_production_ttm,
    ttm_construction_provenance,
    verify_ttm_against_quarters,
)
from models.reverse_dcf import ReverseDCFModel
from tests._production_shape import (
    as_provider_record,
    genuine_evidence,
)
from models.solved_eligibility import AUTHENTICITY_CLAUSES

QUOTE_INSTANT = datetime(2027, 1, 1)
QUARTER_ENDS = ("2025-12-31", "2026-03-31", "2026-06-30", "2026-09-30")
_SUMMED = (
    "revenue", "gross_profit", "operating_income", "ebit", "ebitda", "net_income",
    "depreciation_amortization", "capex", "operating_cash_flow", "free_cash_flow",
    "interest_expense", "income_tax", "stock_based_compensation",
)


@pytest.fixture(scope="module")
def base_data():
    raw = SyntheticDataProvider().get_financial_data("AAPL")
    data = FinancialNormalizer().normalize_all(raw)
    DataValidator().validate(data)
    return data


@pytest.fixture(scope="module")
def profile(base_data):
    return BusinessClassifier().classify(base_data)


def _live(data):
    d = copy.deepcopy(data)
    d.source = DataSource.YAHOO_FINANCE
    d.market.price_timestamp = QUOTE_INSTANT
    for stmt in d.annual_income:
        stmt.period_end = "2026-09-30"
    # T366: sealing is bound to the exact data, so it happens at the point of
    # use (``_run``) rather than here - the tests mutate this record afterwards.
    return d


def _quarter(end, ttm, *, scale=0.25, revenue=None):
    stmt = FinancialStatement(
        period_end=end, period_type="quarterly", currency=ttm.currency,
        shares_outstanding=ttm.shares_outstanding,
    )
    for name in _SUMMED:
        value = getattr(ttm, name, None)
        stmt_value = None if value is None else float(value) * scale
        if name == "revenue" and revenue is not None:
            stmt_value = revenue
        setattr(stmt, name, stmt_value)
    return stmt


def _with_quarters(data, ends=QUARTER_ENDS, *, mutate=None):
    """Give the dataset four quarterly rows and the TTM they sum to."""
    d = _live(data)
    quarters = [_quarter(end, d.ttm) for end in ends]
    if mutate is not None:
        mutate(quarters)
    d.quarterly_income = quarters
    rebuilt = FinancialNormalizer.compute_ttm_from_quarters(quarters)
    assert rebuilt is not None
    d.ttm = rebuilt
    return d


def _with_bad_window(data, ends):
    """A carried TTM whose own quarterly rows do not form a clean year.

    ``compute_ttm_from_quarters`` refuses to build from such a window, which is
    why the dangerous shape is a *carried* TTM: it exists, it looks ordinary,
    and only the integrity audit can see what it was summed from.
    """
    d = _live(data)
    quarters = [_quarter(end, d.ttm) for end in ends]
    d.quarterly_income = quarters
    ttm = copy.deepcopy(d.ttm)
    ttm.period_end = f"TTM({max(ends)})"
    for name in _SUMMED:
        values = [getattr(q, name, None) for q in quarters]
        if all(v is None for v in values):
            setattr(ttm, name, None)
        else:
            setattr(ttm, name, sum(float(v) for v in values if v is not None))
    d.ttm = ttm
    return d


def _run(data, profile, *, live: bool = True):
    """Value ``data``.

    ``live=True`` declares this exact record as the provider's response (sealed
    at the point of use, after the test's own mutations). ``live=False`` keeps a
    demo record's origin, which is what the demo-authority tests exercise.
    """
    if live:
        as_provider_record(data, detail="t358-live")
    return ReverseDCFModel().calculate(data, profile)


def _eligibility(result):
    return result.breakdown.get("solved_eligibility") or {}


# ---------------------------------------------------------------------------
# B1 — annual fallback must never be SOLVED
# ---------------------------------------------------------------------------
def test_b1_annual_fallback_is_refused(base_data, profile):
    d = _live(base_data)
    # Exactly what the provider writes when it has no quarterly rows.
    d.ttm.period_end = "TTM(approx from 2026-09-30)"
    d.quarterly_income = []

    result = _run(d, profile)

    assert result.status is SolverStatus.DATA_AUTHENTICITY_UNVERIFIED
    assert not result.is_success()
    assert result.breakdown["implied_revenue_cagr"] is None
    assert _eligibility(result)["checks"]["ttm_construction_genuine"] is False
    assert "TTM 非四季度求和" in " ".join(_eligibility(result)["failed"])
    assert (
        result.breakdown["data_authenticity"]["ttm_provenance"]["kind"]
        == TTM_PROVENANCE_ANNUAL_FALLBACK
    )


def test_b1_annual_fallback_is_refused_even_when_recent(base_data, profile):
    """Recency is not provenance: a fresh annual date is still not a TTM."""
    d = _live(base_data)
    d.ttm.period_end = "TTM(approx from 2026-09-30)"
    d.quarterly_income = []

    result = _run(d, profile)

    checks = _eligibility(result)["checks"]
    assert checks["financial_period_fresh"] is True  # the date itself is fine
    assert checks["ttm_construction_genuine"] is False  # the construction is not
    assert result.status is SolverStatus.DATA_AUTHENTICITY_UNVERIFIED


def test_b1_provenance_is_read_from_the_record_not_a_flag(base_data):
    d = _live(base_data)
    d.ttm.period_end = "TTM(approx from 2026-09-30)"
    assert ttm_construction_provenance(d.ttm)["kind"] == TTM_PROVENANCE_ANNUAL_FALLBACK

    # T360 / F-1: a quarterly-looking label is not evidence. The construction is
    # only established when the caller passes the *recomputation* verdict.
    genuine = _with_quarters(base_data)
    recomputed = verify_ttm_against_quarters(genuine, genuine.ttm)["matches"]
    assert recomputed is True
    assert (
        ttm_construction_provenance(
            genuine.ttm, verified_against_quarters=recomputed
        )["kind"]
        == TTM_PROVENANCE_QUARTERLY_SUM
    )
    # Same record, label only, no arithmetic: not a proven construction.
    assert ttm_construction_provenance(genuine.ttm)["kind"] == TTM_PROVENANCE_UNKNOWN


# ---------------------------------------------------------------------------
# B2 — the four-quarter window is audited on the production path
# ---------------------------------------------------------------------------
def test_b2_genuine_four_quarter_ttm_solves(base_data, profile):
    """Positive control: real quarters, real sum, still a confident SOLVED."""
    d = _with_quarters(base_data)

    result = _run(d, profile)

    assert result.status is SolverStatus.SOLVED
    checks = _eligibility(result)["checks"]
    assert checks["ttm_construction_genuine"] is True
    assert checks["ttm_window_integrity"] is True
    audit = result.breakdown["data_authenticity"]
    assert audit["ttm_provenance"]["kind"] == TTM_PROVENANCE_QUARTERLY_SUM
    assert audit["ttm_window"]["quarters_available"] == 4
    assert audit["ttm_window"]["blocking_codes"] == []


def test_b2_duplicate_quarter_is_refused(base_data, profile):
    ends = ("2026-03-31", "2026-06-30", "2026-06-30", "2026-09-30")
    d = _with_bad_window(base_data, ends)

    result = _run(d, profile)

    assert result.status is SolverStatus.DATA_AUTHENTICITY_UNVERIFIED
    assert result.breakdown["implied_revenue_cagr"] is None
    assert "DUPLICATE_PERIOD" in result.breakdown["data_authenticity"]["ttm_window"][
        "blocking_codes"
    ]
    assert _eligibility(result)["checks"]["ttm_window_integrity"] is False


def test_b2_missing_quarter_is_refused(base_data, profile):
    ends = ("2025-09-30", "2026-03-31", "2026-06-30", "2026-09-30")
    d = _with_bad_window(base_data, ends)

    result = _run(d, profile)

    assert result.status is SolverStatus.DATA_AUTHENTICITY_UNVERIFIED
    assert "MISSING_QUARTER" in result.breakdown["data_authenticity"]["ttm_window"][
        "blocking_codes"
    ]


def test_b2_ytd_rows_are_refused(base_data, profile):
    """Four individually-correct YTD rows summed as if they were quarters."""
    d = _with_quarters(base_data)

    def _cumulative(quarters):
        base = 0.25 * float(base_data.ttm.revenue)
        for index, stmt in enumerate(quarters, start=1):
            stmt.revenue = base * index  # 1x, 2x, 3x, 4x of a quarter

    d = _with_quarters(base_data, mutate=_cumulative)

    result = _run(d, profile)

    assert result.status is SolverStatus.DATA_AUTHENTICITY_UNVERIFIED
    codes = result.breakdown["data_authenticity"]["ttm_window"]["blocking_codes"]
    assert "SUSPECT_CUMULATIVE_YTD" in codes


def test_b2_partial_quarter_is_refused(base_data, profile):
    """A quarter with no revenue makes the 'year' shorter than twelve months."""
    d = _with_quarters(base_data)

    def _hole(quarters):
        quarters[1].revenue = None

    d = _with_quarters(base_data, mutate=_hole)

    result = _run(d, profile)

    assert result.status is SolverStatus.DATA_AUTHENTICITY_UNVERIFIED
    codes = result.breakdown["data_authenticity"]["ttm_window"]["blocking_codes"]
    assert "PARTIAL_SOURCE_FIELD" in codes
    assert _eligibility(result)["checks"]["ttm_construction_genuine"] is False


def test_b2_integrity_report_covers_the_consumed_fields(base_data):
    report = check_production_ttm(_with_quarters(base_data))
    assert set(report["fields"]) == {
        "revenue", "operating_cash_flow", "capex", "free_cash_flow",
        "shares_outstanding",
    }
    assert report["usable"] is True


# ---------------------------------------------------------------------------
# B3 — the final gate must require the authenticity clauses
# ---------------------------------------------------------------------------
def _facts(**over):
    """A serialized record whose ten arithmetic clauses are all true."""
    facts = {
        "ticker": "T",
        "rd_status": "Solved",
        "rd_solver_meta": {
            "converged": True,
            "relative_residual": 1e-12,
            "n_roots_detected": 1,
            "multiple_roots": False,
        },
        "rd_growth_band_verdict": GrowthBandVerdict.WITHIN_BASE_BAND.value,
        "rd_implied_revenue_cagr": 0.08,
        "rd_base_fcf": 100.0,
        "rd_projection_vs_reported_fcf": {"relative_gap": 0.0},
        "price": 100.0,
        "shares_ttm": 100.0,
        "revenue": 1000.0,
        "currency_mismatch": [],
        "rd_solved_eligibility": {
            "passed": True,
            # T360 / F-4: the gate re-reads the evidence behind the booleans.
            # T364: the gate re-derives its verdicts from the evidence's own
            # inputs, so the fixture carries them (rows, share candidates,
            # acquisition record) instead of booleans alone.
            "evidence": genuine_evidence(window_end="2026-09-30"),
            "checks": {
                "finite_price_and_shares": True,
                "finite_target_wacc_tg": True,
                "projection_inputs_ok": True,
                "model_applicable": True,
                "no_blocking_data_quality": True,
                "solver_converged": True,
                "residual_within_tolerance": True,
                "outputs_finite": True,
                "band_and_root_recorded": True,
                "root_independently_recomputed": True,
                **{name: True for name in AUTHENTICITY_CLAUSES},
            },
        },
    }
    facts.update(over)
    return facts


def test_b3_valid_record_passes_the_numerical_gate():
    gate = _numerical_gate(_facts())
    assert gate.passed is True, gate.detail


@pytest.mark.parametrize("clause", AUTHENTICITY_CLAUSES)
def test_b3_forged_record_with_one_false_clause_is_refused(clause):
    """All ten arithmetic clauses true, one authenticity clause false."""
    facts = _facts()
    facts["rd_solved_eligibility"]["checks"][clause] = False

    gate = _numerical_gate(facts)

    assert gate.passed is False
    assert clause in gate.detail
    assert evaluate_final_qualification(facts).final_status != FinalStatus.SOLVED.value


@pytest.mark.parametrize("clause", AUTHENTICITY_CLAUSES)
def test_b3_absent_clause_is_refused_not_skipped(clause):
    """A record serialized before the clause existed must not pass without it."""
    facts = _facts()
    del facts["rd_solved_eligibility"]["checks"][clause]

    gate = _numerical_gate(facts)

    assert gate.passed is False
    assert clause in gate.detail


def test_b3_passed_flag_alone_is_not_enough():
    facts = _facts()
    facts["rd_solved_eligibility"] = {"passed": True, "checks": {}}

    gate = _numerical_gate(facts)

    assert gate.passed is False
    assert "finite_price_and_shares" in gate.detail


# ---------------------------------------------------------------------------
# The production caller derives the evidence instead of accepting a claim
# ---------------------------------------------------------------------------
def test_production_caller_derives_ttm_evidence(base_data, profile):
    d = _with_quarters(base_data)
    audit = _run(d, profile).breakdown["data_authenticity"]
    assert audit["ttm_provenance"]["verified_against_quarters"] is True
    assert audit["ttm_window"]["window_end"] == "2026-09-30"
    assert audit["ttm_window"]["latest_quarter_end"] == "2026-09-30"
    assert audit["ttm_window"]["lags_latest_quarter"] is False


def test_ttm_reported_figure_must_match_its_quarters(base_data, profile):
    """A label saying 'TTM(<date>)' does not make the number a four-quarter sum."""
    d = _with_quarters(base_data)
    d.ttm.period_end = "TTM(2026-09-30)"  # label kept ...
    d.ttm.revenue = float(d.ttm.revenue) * 1.005  # ... figure no longer the sum

    result = _run(d, profile)

    assert result.status is SolverStatus.DATA_AUTHENTICITY_UNVERIFIED
    assert _eligibility(result)["checks"]["ttm_construction_genuine"] is False


def test_window_lagging_the_newest_quarter_is_disclosed(base_data, profile):
    """A window that omits a newer usable quarter is refused, not just noted.

    T360 / F-3: the TTM is genuine but no longer current. Pricing a stale
    trailing year at today's quote is the defect, so the lag is blocking.
    """
    d = _with_quarters(base_data)
    # A newer quarter exists and is contiguous, but the carried TTM stops short
    # of it: the window is genuine, just not current.
    newer = _quarter("2026-12-31", d.ttm)
    d.quarterly_income = list(d.quarterly_income) + [newer]

    result = _run(d, profile)

    window = result.breakdown["data_authenticity"]["ttm_window"]
    assert window["lags_latest_quarter"] is True
    assert window["omitted_quarters"] == ["2026-12-31"]
    assert "TTM_STALE_WINDOW" in window["blocking_codes"]
    assert _eligibility(result)["checks"]["ttm_window_integrity"] is False
    assert result.status is SolverStatus.DATA_AUTHENTICITY_UNVERIFIED


def test_synthetic_fixture_is_refused_and_capped_at_approximate(base_data, profile):
    """Frozen demo data proves no construction, so it cannot claim SOLVED.

    T362 / F-4: there is no "declared unauditable" escape hatch any more. The
    clause fails, the record is marked as demo input, and the best status it can
    reach is APPROXIMATE (display only).
    """
    result = _run(copy.deepcopy(base_data), profile, live=False)
    checks = _eligibility(result)["checks"]
    assert checks["ttm_construction_genuine"] is False
    assert _eligibility(result)["evidence"]["demo_input"] is True
    assert result.status is SolverStatus.APPROXIMATE


def test_dated_annual_only_production_record_is_refused(base_data, profile):
    """Annual-only production input: no quarters, no fallback marker, no solve."""
    d = _live(base_data)
    d.quarterly_income = []
    d.ttm.period_end = "2026-09-30"

    result = _run(d, profile)

    assert result.status is SolverStatus.DATA_AUTHENTICITY_UNVERIFIED
    assert _eligibility(result)["checks"]["ttm_construction_genuine"] is False
