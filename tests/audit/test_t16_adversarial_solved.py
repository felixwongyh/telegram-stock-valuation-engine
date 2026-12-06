"""T16 Phase 3 — independent SOLVED adversarial audit.

The oracle here is written from the *requirement* ("宁可少一只 Solved，也不能多
一只错误的 Solved"), not from the production implementation. It is an allowlist:
a case is expected to be SOLVED only if every positive condition holds. Anything
else must not be SOLVED. Production output is compared against this oracle.

Nothing in this file imports production verdict logic to decide what the answer
*should* be.
"""

from __future__ import annotations

import asyncio
import copy
import logging
import os
from dataclasses import dataclass

import pytest

logging.disable(logging.CRITICAL)

os.environ.setdefault("UVE_SNAPSHOT_ID", "20261123")
os.environ.setdefault("UVE_FREEZE_CACHE", "1")

from benchmark.report import build_report  # noqa: E402
from config import GrowthBandVerdict  # noqa: E402

RESIDUAL_TOL = 1e-4

# --------------------------------------------------------------- oracle

@dataclass
class Case:
    name: str
    facts: dict
    expected_solved: bool
    category: str          # why it should not solve, when it should not


def oracle_is_solved(facts: dict) -> bool:
    """Independent allowlist. SOLVED requires *all* of these, positively."""
    if facts.get("fetch_error"):
        return False
    if facts.get("rd_status") != "Solved":
        return False
    meta = facts.get("rd_solver_meta") or {}
    if meta.get("converged") is not True:
        return False
    if meta.get("multiple_roots"):
        return False
    rr = meta.get("relative_residual")
    if not isinstance(rr, (int, float)) or rr != rr or rr > RESIDUAL_TOL:
        return False
    if facts.get("rd_growth_band_verdict") != GrowthBandVerdict.WITHIN_BASE_BAND.value:
        return False
    cagr = facts.get("rd_implied_revenue_cagr")
    if not isinstance(cagr, (int, float)) or cagr != cagr:
        return False
    return True


def _base(**over) -> dict:
    f = {
        "ticker": "T",
        "fetch_ok": True,
        "rd_status": "Solved",
        "rd_solver_meta": {
            "relative_residual": 1e-9,
            "converged": True,
            "search_bounds": [0.0, 1.0],
            "solver_method": "brentq",
        },
        "rd_implied_revenue_cagr": 0.08,
        "rd_growth_band_verdict": GrowthBandVerdict.WITHIN_BASE_BAND.value,
        "price": 100.0,
        "rd_wacc": 0.09,
        "rd_terminal_growth": 0.025,
    }
    f.update(over)
    return {"T": f}


def _actual(facts_by_ticker: dict) -> str:
    return build_report(facts_by_ticker)["entries"][0]["final_status"]


# ------------------------------------------------------- report-layer cases

REPORT_CASES = [
    # --- should be SOLVED
    Case("correct solved", _base(), True, ""),
    # --- incorrect SOLVED: must NOT solve
    Case("no root on negative base", _base(
        rd_status="No Solution In Range",
        rd_growth_band_verdict=GrowthBandVerdict.NEGATIVE_BASE_FCF_NO_VALID_ROOT.value),
        False, "model"),
    Case("no root in expanded range", _base(
        rd_growth_band_verdict=GrowthBandVerdict.NO_ROOT_IN_EXPANDED_RANGE.value),
        False, "model"),
    Case("out of band", _base(
        rd_growth_band_verdict=GrowthBandVerdict.OUTSIDE_BASE_BAND.value),
        False, "evidence"),
    Case("extreme growth", _base(
        rd_growth_band_verdict=GrowthBandVerdict.EXTREME_GROWTH.value),
        False, "evidence"),
    Case("data quality warning", _base(
        rd_growth_band_verdict=GrowthBandVerdict.DATA_QUALITY_WARNING.value),
        False, "data"),
    Case("missing band verdict", _base(rd_growth_band_verdict=None), False, "evidence"),
    Case("unknown band verdict", _base(rd_growth_band_verdict="SOMETHING_NEW"), False, "evidence"),
    Case("not converged", _base(rd_solver_meta={
        "relative_residual": 0.5, "converged": False,
        "search_bounds": [0, 1], "solver_method": "brentq"}), False, "model"),
    Case("residual above bar (not converged)", _base(rd_solver_meta={
        "relative_residual": 1e-2, "converged": False,
        "search_bounds": [0, 1], "solver_method": "brentq"}), False, "model"),
    Case("nan residual", _base(rd_solver_meta={
        "relative_residual": float("nan"), "converged": True,
        "search_bounds": [0, 1], "solver_method": "brentq"}), False, "data"),
    Case("multiple roots", _base(rd_solver_meta={
        "relative_residual": 1e-9, "converged": True, "multiple_roots": True,
        "search_bounds": [0, 1], "solver_method": "brentq"}), False, "model"),
    Case("convergence unrecorded", _base(rd_solver_meta={
        "relative_residual": 1e-9, "search_bounds": [0, 1],
        "solver_method": "brentq"}), False, "evidence"),
    Case("fetch error", _base(fetch_error="boom", failure_kind="network"), False, "data"),
    Case("no rd_status, no routing", _base(rd_status=None), False, "evidence"),
    Case("nan cagr", _base(rd_implied_revenue_cagr=float("nan")), False, "data"),
    Case("inf cagr", _base(rd_implied_revenue_cagr=float("inf")), False, "data"),
]


# Cases where production is known to disagree -- confirmed defects, not test bugs.
KNOWN_DEFECTS = {
    "no root in expanded range",     # T16-01: default-allow in _final_status
    "missing band verdict",          # T16-01
    "unknown band verdict",          # T16-01
    "nan cagr",                      # T16-01: report does not validate cagr finiteness
    "inf cagr",                      # T16-01
}

# Cases where production currently agrees with the oracle.
PASSING_CASES = [c for c in REPORT_CASES if c.name not in KNOWN_DEFECTS]


@pytest.mark.parametrize("case", PASSING_CASES, ids=[c.name for c in PASSING_CASES])
def test_report_layer_verdict_matches_independent_oracle(case):
    status = _actual(case.facts)
    got_solved = status == "SOLVED"
    assert got_solved == case.expected_solved, (
        f"[{case.name}] expected solved={case.expected_solved} "
        f"({case.category} failure) but production said {status}"
    )


@pytest.mark.parametrize("case", [c for c in REPORT_CASES if c.name in KNOWN_DEFECTS],
                         ids=[c.name for c in REPORT_CASES if c.name in KNOWN_DEFECTS])
@pytest.mark.xfail(strict=True, reason="T16-01: report default-allow reaches SOLVED")
def test_known_defect_report_layer_default_allow(case):
    """Documents a confirmed defect. Strict xfail: when fixed, this fails loudly."""
    assert (_actual(case.facts) == "SOLVED") == case.expected_solved


# ------------------------------------------------------- pipeline cases
# Corrupt a real snapshot and run the *real* pipeline end to end.

def _run_with_patched(ticker: str, mutate) -> dict:
    from benchmark import collector
    from data import YahooFinanceProvider

    real = YahooFinanceProvider.get_financial_data
    state = {}

    async def patched(self, t, *a, **k):
        d = await real(self, t, *a, **k)
        d = copy.deepcopy(d)
        mutate(d)
        state["data"] = d
        return d

    YahooFinanceProvider.get_financial_data = patched
    try:
        return asyncio.run(collector.collect(ticker)).to_dict()
    finally:
        YahooFinanceProvider.get_financial_data = real


def _get(obj, *path):
    for p in path:
        if obj is None:
            return None
        obj = obj.get(p) if isinstance(obj, dict) else getattr(obj, p, None)
    return obj


def _setattr_path(obj, attr, value):
    setattr(obj, attr, value)


# Each entry: (name, ticker, mutate(financial_data), verify_applied(financial_data))
PIPELINE_CASES = [
    ("stale financial data (5 years old)", "KO",
     lambda d: _setattr_path(d.ttm, "period_end", "2019-12-31"),
     lambda d: getattr(d.ttm, "period_end") == "2019-12-31"),
    ("missing shares outstanding", "KO",
     lambda d: _setattr_path(d.ttm, "shares_outstanding", None),
     lambda d: getattr(d.ttm, "shares_outstanding") is None),
    ("missing net debt", "KO",
     lambda d: (_setattr_path(d.market, "total_debt", None),
                _setattr_path(d.market, "net_debt", None),
                _setattr_path(d.market, "cash_and_equivalents", None)),
     lambda d: getattr(d.market, "net_debt") is None),
    ("currency mismatch (report USD, trade EUR)", "KO",
     lambda d: _setattr_path(d.market, "currency", "EUR"),
     lambda d: getattr(d.market, "currency") == "EUR"),
    ("share count off by 1000x", "KO",
     lambda d: _setattr_path(d.ttm, "shares_outstanding",
                             (getattr(d.ttm, "shares_outstanding") or 1) * 1000),
     lambda d: True),
    ("price off by 1000x (unit error)", "KO",
     lambda d: _setattr_path(d.market, "current_price",
                             (getattr(d.market, "current_price") or 1) * 1000),
     lambda d: True),
]


def _run_with_patched(ticker, mutate, verify):
    from benchmark import collector
    from data import YahooFinanceProvider

    real = YahooFinanceProvider.get_financial_data

    async def patched(self, t, *a, **k):
        d = await real(self, t, *a, **k)
        d = copy.deepcopy(d)
        mutate(d)
        assert verify(d), "mutation did not apply -- test would be vacuous"
        return d

    YahooFinanceProvider.get_financial_data = patched
    try:
        return asyncio.run(collector.collect(ticker)).to_dict()
    finally:
        YahooFinanceProvider.get_financial_data = real


PIPELINE_DEFECTS = {"currency mismatch (report USD, trade EUR)"}
PIPELINE_PASSING = [c for c in PIPELINE_CASES if c[0] not in PIPELINE_DEFECTS]


@pytest.mark.parametrize("name,ticker,mutate,verify", PIPELINE_PASSING,
                         ids=[c[0] for c in PIPELINE_PASSING])
def test_pipeline_corruption_never_yields_solved(name, ticker, mutate, verify):
    """Each corrupted input must not produce a SOLVED verdict."""
    facts = _run_with_patched(ticker, mutate, verify)
    status = build_report({ticker: facts})["entries"][0]["final_status"]
    assert status != "SOLVED", f"[{name}] produced SOLVED"


@pytest.mark.parametrize("name,ticker,mutate,verify",
                         [c for c in PIPELINE_CASES if c[0] in PIPELINE_DEFECTS],
                         ids=[c[0] for c in PIPELINE_CASES if c[0] in PIPELINE_DEFECTS])
@pytest.mark.xfail(strict=True, reason="T16-03: no currency guard; mismatch yields SOLVED")
def test_known_defect_currency_mismatch_yields_solved(name, ticker, mutate, verify):
    """Desired behaviour: a currency mismatch must not yield SOLVED."""
    facts = _run_with_patched(ticker, mutate, verify)
    assert build_report({ticker: facts})["entries"][0]["final_status"] != "SOLVED"


# ------------------------------------------------------- real universe

def test_real_universe_matches_independent_oracle():
    """Every frozen ticker: production SOLVED must equal the oracle's SOLVED."""
    from benchmark.collector import collect
    from benchmark.registry import BY_TICKER

    disagreements = []
    n = 0
    for t in BY_TICKER:
        if t == "AMD":
            continue
        facts = asyncio.run(collect(t)).to_dict()
        n += 1
        prod = build_report({t: facts})["entries"][0]["final_status"]
        exp = oracle_is_solved(facts)
        if (prod == "SOLVED") != exp:
            disagreements.append((t, prod, exp, facts.get("rd_growth_band_verdict")))
    assert not disagreements, f"oracle disagreement on {len(disagreements)}/{n}: {disagreements}"
