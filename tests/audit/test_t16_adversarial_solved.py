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
from dataclasses import dataclass

import pytest

from benchmark.report import build_report
from config import GrowthBandVerdict
from tests._snapshot_support import snapshot_pinned

logging.disable(logging.CRITICAL)


@pytest.fixture(scope="module", autouse=True)
def _pin_snapshot_env():
    with snapshot_pinned("20261123"):
        yield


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
    if facts.get("qualification_contract_version") != "t25-trusted-final-qualification-v1":
        return False
    economic = facts.get("rd_economic_validity") or {}
    if economic.get("passed") is not True or economic.get("failed"):
        return False
    eligibility = facts.get("rd_solved_eligibility") or {}
    if eligibility.get("passed") is not True:
        return False
    evidence = facts.get("rd_evidence_qualification") or {}
    if evidence.get("ok") is not True:
        return False
    if str(evidence.get("status", "")).lower() != "qualified":
        return False
    if facts.get("price_qualification") != "qualified":
        return False
    # T25: serialized facts never carry authority. SOLVED requires a trusted
    # model-execution proof, which this oracle cannot see in a facts mapping.
    return False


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
        "qualification_contract_version": "t25-trusted-final-qualification-v1",
        "rd_economic_validity": {"passed": True, "failed": []},
        "rd_solved_eligibility": {"passed": True, "checks": _CHECKS},
        "rd_evidence_qualification": {"status": "QUALIFIED", "ok": True},
        "price_qualification": "qualified",
    }
    f.update(over)
    return {"T": f}


def _actual(facts_by_ticker: dict) -> str:
    return build_report(facts_by_ticker)["entries"][0]["final_status"]


# ------------------------------------------------------- report-layer cases

REPORT_CASES = [
    # --- should be SOLVED
    Case("correct solved (serialized facts)", _base(), False, "no trusted proof"),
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
    # T17: convergence must be a recorded True, not merely "not False". Each of
    # these used to slip through ``converged is False`` and report SOLVED.
    Case("converged=0 (falsy int)", _base(rd_solver_meta={
        "relative_residual": 1e-9, "converged": 0,
        "search_bounds": [0, 1], "solver_method": "brentq"}), False, "evidence"),
    Case("converged='false' (truthy string)", _base(rd_solver_meta={
        "relative_residual": 1e-9, "converged": "false",
        "search_bounds": [0, 1], "solver_method": "brentq"}), False, "evidence"),
    Case("converged='yes' (truthy string)", _base(rd_solver_meta={
        "relative_residual": 1e-9, "converged": "yes",
        "search_bounds": [0, 1], "solver_method": "brentq"}), False, "evidence"),
    # T17: an unrecorded residual is not a passing residual.
    Case("residual unrecorded", _base(rd_solver_meta={
        "converged": True, "search_bounds": [0, 1],
        "solver_method": "brentq"}), False, "evidence"),
    Case("residual is None", _base(rd_solver_meta={
        "relative_residual": None, "converged": True,
        "search_bounds": [0, 1], "solver_method": "brentq"}), False, "evidence"),
    Case("residual is a string", _base(rd_solver_meta={
        "relative_residual": "0.1", "converged": True,
        "search_bounds": [0, 1], "solver_method": "brentq"}), False, "evidence"),
    # T17: a routed-out name must never carry a solver status.
    Case("routed out but status Solved", _base(
        rd_routed_out=True, rd_routed_out_reason="Bank"), False, "model"),
    Case("fetch error", _base(fetch_error="boom", failure_kind="network"), False, "data"),
    Case("no rd_status, no routing", _base(rd_status=None), False, "evidence"),
    Case("nan cagr", _base(rd_implied_revenue_cagr=float("nan")), False, "data"),
    Case("inf cagr", _base(rd_implied_revenue_cagr=float("inf")), False, "data"),
]


# Cases where production is known to disagree -- confirmed defects, not test bugs.
# T16-01 fixed in T17: _final_status is now an allowlist, so these formerly
# defective cases pass and are folded into the ordinary oracle assertion below.
KNOWN_DEFECTS: set[str] = set()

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


# T16-03 fixed in T17: every pipeline case, including the currency mismatch, must
# now be non-SOLVED. No exemption set remains.
@pytest.mark.parametrize("name,ticker,mutate,verify", PIPELINE_CASES,
                         ids=[c[0] for c in PIPELINE_CASES])
def test_pipeline_corruption_never_yields_solved(name, ticker, mutate, verify):
    """Each corrupted input must not produce a SOLVED verdict."""
    facts = _run_with_patched(ticker, mutate, verify)
    status = build_report({ticker: facts})["entries"][0]["final_status"]
    assert status != "SOLVED", f"[{name}] produced SOLVED"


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


def test_non_applicable_names_are_routed_out_before_any_solve():
    """Routing is load-bearing on its own, independent of the verdict.

    The verdict-level oracle above can only see a bad *answer*. If routing is
    bypassed but the SOLVED gate later declines for a different reason, the bad
    answer is hidden and the bypass survives unnoticed (this is exactly the
    A5-routing-bypass mutant). Assert the mechanism: a name the registry says
    must not be valued is routed out *before* any model runs, so no solver
    status is produced for it at all.
    """
    from benchmark.collector import collect
    from benchmark.registry import BY_TICKER

    bypassed = []
    for t, entry in BY_TICKER.items():
        if t == "AMD" or entry.expect_applicable:
            continue
        facts = asyncio.run(collect(t)).to_dict()
        if not facts.get("rd_routed_out") or facts.get("rd_status") is not None:
            bypassed.append((t, facts.get("rd_routed_out"), facts.get("rd_status")))
    assert not bypassed, f"non-applicable names reached the solver: {bypassed}"
