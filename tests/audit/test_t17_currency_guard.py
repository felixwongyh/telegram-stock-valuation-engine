"""T17 Phase 2 — T16-03 currency consistency guard.

A reverse DCF divides a quoted market price by a projected cash flow. If the two
are in different currencies the resulting "implied growth" is a ratio of unlike
units - meaningless, not merely noisy. The guard is tested at each layer:

* normalizer: detects a mismatch across *all* statement types, records the set;
* solver: demotes a converged solve to APPROXIMATE via eligibility clause 5;
* report: refuses SOLVED and names the currencies in the reason.

The report-layer guard is independent of the solver so a mismatch fails closed
even if the solver's own gate were bypassed.
"""

from __future__ import annotations

import asyncio
import copy

import pytest

from benchmark.report import APPROXIMATE, DATA_ERROR, build_report, _final_status
from config import GrowthBandVerdict


# ----------------------------------------------------------- normalizer layer

def _ko_data():
    from data.providers import YahooFinanceProvider
    from data.normalizer import FinancialNormalizer
    from data.validator import DataValidator

    data = asyncio.run(YahooFinanceProvider().get_financial_data("KO"))
    data = copy.deepcopy(data)
    data = FinancialNormalizer.normalize_all(data)
    return data, FinancialNormalizer, DataValidator


def test_consistent_dataset_has_no_mismatch():
    data, _, DataValidator = _ko_data()
    data = DataValidator.validate(data)
    assert data.quality.mixed_currencies is False
    assert data.quality.currency_mismatch == []


def test_market_currency_mismatch_is_detected():
    data, Normalizer, DataValidator = _ko_data()
    data.market.currency = "EUR"
    data = Normalizer.normalize_all(data)
    assert data.quality.mixed_currencies is True
    assert data.quality.currency_mismatch == ["EUR", "USD"]


@pytest.mark.parametrize("where", ["annual_balance_sheet", "quarterly_balance_sheet",
                                   "annual_cashflow", "quarterly_cashflow"])
def test_balance_and_cashflow_currencies_are_checked(where):
    """T16-03: the old check only looked at income statements.

    The row is injected rather than assumed present, so the test exercises the
    guard for every statement type regardless of what the frozen fixture holds.
    """
    data, Normalizer, _ = _ko_data()
    rows = list(getattr(data, where) or [])
    rows.append({"currency": "JPY", "period_end": "2025-12-31"})
    setattr(data, where, rows)
    data = Normalizer.normalize_all(data)
    assert data.quality.mixed_currencies is True
    assert "JPY" in data.quality.currency_mismatch


def test_currency_comparison_is_case_insensitive():
    data, Normalizer, _ = _ko_data()
    data.market.currency = "usd"  # same currency, different case
    data = Normalizer.normalize_all(data)
    assert data.quality.mixed_currencies is False


def test_blank_currency_is_ignored_not_treated_as_mismatch():
    data, Normalizer, _ = _ko_data()
    data.market.currency = "  "
    data = Normalizer.normalize_all(data)
    assert data.quality.mixed_currencies is False


# --------------------------------------------------------------- solver layer

def _solve_with_currency(currency):
    from data.normalizer import FinancialNormalizer
    from data.validator import DataValidator
    from classification.classifier import BusinessClassifier
    from models.reverse_dcf import ReverseDCFModel

    data = asyncio.run(__import__("data").YahooFinanceProvider().get_financial_data("KO"))
    data = copy.deepcopy(data)
    data.market.currency = currency
    data = FinancialNormalizer.normalize_all(data)
    data = DataValidator.validate(data)
    profile = BusinessClassifier().classify(data)
    return ReverseDCFModel().calculate(data, profile)


def test_solver_demotes_mismatch_via_eligibility_clause_5():
    from config import SolverStatus

    r = _solve_with_currency("EUR")
    assert r.status is not SolverStatus.SOLVED
    elig = r.breakdown.get("solved_eligibility") or {}
    assert elig.get("checks", {}).get("no_blocking_data_quality") is False
    assert r.breakdown.get("currency_mismatch") == ["EUR", "USD"]


def test_solver_does_not_demote_a_consistent_dataset():
    from config import SolverStatus

    r = _solve_with_currency("USD")
    # KO solves cleanly on the frozen snapshot; a consistent currency must not
    # trip clause 5.
    if r.breakdown.get("solved_eligibility"):
        assert r.breakdown["solved_eligibility"]["checks"]["no_blocking_data_quality"] is True


# --------------------------------------------------------------- report layer

_CHECKS = {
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
}


def _facts(**over):
    f = {
        "ticker": "T",
        "rd_status": "Solved",
        "rd_solver_meta": {"relative_residual": 1e-9, "converged": True,
                           "search_bounds": [0, 1], "solver_method": "brentq"},
        "rd_growth_band_verdict": GrowthBandVerdict.WITHIN_BASE_BAND.value,
        "rd_implied_revenue_cagr": 0.08,
        "qualification_contract_version": "t25-trusted-final-qualification-v1",
        "rd_economic_validity": {"passed": True, "failed": []},
        "rd_solved_eligibility": {"passed": True, "checks": _CHECKS},
        "rd_evidence_qualification": {"status": "QUALIFIED", "ok": True},
        "price_qualification": "qualified",
    }
    f.update(over)
    return f


@pytest.mark.parametrize("mismatch", [["EUR", "USD"], ["USD", "JPY"], ["A", "B", "C"]])
def test_report_refuses_solved_on_currency_mismatch(mismatch):
    status, reason = _final_status(_facts(currency_mismatch=mismatch), None)
    assert status == DATA_ERROR
    assert "currenc" in reason.lower()


def test_report_currency_guard_overrides_a_solved_status():
    """Even if the upstream status still says Solved, the report must not."""
    status, _ = _final_status(_facts(rd_status="Solved", currency_mismatch=["EUR", "USD"]), None)
    assert status != "SOLVED"


def test_report_currency_guard_independent_of_solver_gate():
    """Defence in depth: no eligibility record needed to block the mismatch."""
    f = _facts(currency_mismatch=["EUR", "USD"])
    assert "solved_eligibility" not in f
    assert _final_status(f, None)[0] != "SOLVED"


def test_report_allows_solved_when_no_mismatch():
    status, _ = _final_status(_facts(currency_mismatch=[]), None)
    # No trusted execution proof: serialized facts are diagnostic only.
    assert status == "UNQUALIFIED"


def test_empty_or_missing_mismatch_does_not_block():
    assert _final_status(_facts(), None)[0] == "UNQUALIFIED"
    assert _final_status(_facts(currency_mismatch=None), None)[0] == "UNQUALIFIED"


# ----------------------------------------------- Approximate must not crash

def test_approximate_status_maps_without_raising():
    """T16-03 surfaced this: the currency guard demotes to Approximate, and the
    report had no mapping, so it raised instead of reporting."""
    status, reason = _final_status(_facts(rd_status="Approximate"), None)
    assert status == APPROXIMATE
    assert status != "SOLVED"
    assert reason


def test_approximate_report_entry_is_complete():
    entry = build_report({"T": _facts(rd_status="Approximate")})["entries"][0]
    assert entry["final_status"] == APPROXIMATE
    assert entry["final_status_reason"]


# -------------------------------------------------------- end-to-end exploit

def test_end_to_end_currency_corruption_never_solved():
    """The exact T16-03 exploit: KO priced in EUR, financials in USD."""
    from benchmark import collector
    from data import YahooFinanceProvider

    real = YahooFinanceProvider.get_financial_data

    async def patched(self, t, *a, **k):
        d = await real(self, t, *a, **k)
        d = copy.deepcopy(d)
        d.market.currency = "EUR"
        return d

    YahooFinanceProvider.get_financial_data = patched
    try:
        facts = asyncio.run(collector.collect("KO")).to_dict()
    finally:
        YahooFinanceProvider.get_financial_data = real

    entry = build_report({"KO": facts})["entries"][0]
    assert entry["final_status"] != "SOLVED"
    assert entry["final_status"] == DATA_ERROR
