"""T17 Phase 3 — T16-05 eligibility clause 10 must require a *solving* verdict.

Clause 10 ("band and root recorded") used to pass for any non-None verdict, so a
record whose own verdict said "no root in expanded range" could still pass a
clause whose entire purpose is to prove a root was recorded. The gate is the last
line of defence against a false SOLVED; a clause that accepts its own negation is
not a defence.

The clause must accept every verdict that *implies a root exists* (within band,
outside band, extreme growth, data-quality warning on a real number) and reject
the two no-root verdicts plus anything malformed. Over-tightening here would
demote legitimate out-of-band and warning solves, so both directions are tested.
"""

from __future__ import annotations

import pytest

from config import GrowthBandVerdict as G
from models.solved_eligibility import check_solved_eligibility
from tests._production_shape import eligibility_evidence

_SOLVING = [
    G.WITHIN_BASE_BAND.value,
    G.OUTSIDE_BASE_BAND.value,
    G.EXTREME_GROWTH.value,
    G.DATA_QUALITY_WARNING.value,
]
_NON_SOLVING = [
    G.NO_ROOT_IN_EXPANDED_RANGE.value,
    G.NEGATIVE_BASE_FCF_NO_VALID_ROOT.value,
]


def _kwargs(**over):
    base = dict(
        price=100.0,
        shares=1e9,
        target_ev=1e11,
        wacc=0.09,
        terminal_growth=0.025,
        solver_meta={"converged": True, "relative_residual": 1e-9,
                     "search_bounds": [0, 1], "solver_method": "brentq"},
        implied_revenue_cagr=0.08,
        value_per_share=100.0,
        growth_band_verdict=G.WITHIN_BASE_BAND.value,
        price_residual_tol=1e-4,
        recompute_ev=lambda g: 1e11,
        # T364 / D: the evidence arguments have no fail-open default any more.
        **eligibility_evidence(),
    )
    base.update(over)
    return base


@pytest.mark.parametrize("verdict", _SOLVING)
def test_solving_verdicts_pass_clause_10(verdict):
    r = check_solved_eligibility(**_kwargs(growth_band_verdict=verdict))
    assert r.checks["band_and_root_recorded"] is True
    assert r.ok, f"a legitimate {verdict} solve must remain eligible: {r.failed}"


@pytest.mark.parametrize("verdict", _NON_SOLVING)
def test_no_root_verdicts_fail_clause_10(verdict):
    r = check_solved_eligibility(**_kwargs(growth_band_verdict=verdict))
    assert r.checks["band_and_root_recorded"] is False
    assert not r.ok
    # ``failed`` carries the human label, not the check key.
    assert any("10" in f for f in r.failed)


@pytest.mark.parametrize("verdict", [None, "", "garbage", "SOLVED_WITHIN_BAND",
                                     "within_base_band", 123, [], {}])
def test_malformed_verdicts_fail_clause_10(verdict):
    r = check_solved_eligibility(**_kwargs(growth_band_verdict=verdict))
    assert r.checks["band_and_root_recorded"] is False
    assert not r.ok


def test_no_root_verdict_with_full_metadata_still_fails():
    """The bug was that complete *metadata* masked a no-root *verdict*. The
    metadata alone must not satisfy the clause."""
    r = check_solved_eligibility(**_kwargs(
        growth_band_verdict=G.NO_ROOT_IN_EXPANDED_RANGE.value,
        solver_meta={"converged": True, "relative_residual": 1e-9,
                     "search_bounds": [0, 1], "solver_method": "brentq"},
    ))
    assert not r.ok
    assert r.failed == ["10 增长区间/根未明确记录"]


def test_solving_verdict_but_missing_metadata_still_fails():
    """The other half of the conjunction: a real verdict with no recorded bounds
    or method still cannot prove a root was recorded."""
    for meta_over in ({"search_bounds": []}, {"solver_method": None}):
        meta = {"converged": True, "relative_residual": 1e-9,
                "search_bounds": [0, 1], "solver_method": "brentq"}
        meta.update(meta_over)
        r = check_solved_eligibility(**_kwargs(solver_meta=meta))
        assert r.checks["band_and_root_recorded"] is False, meta_over
        assert not r.ok


def test_clause_10_alone_is_what_fails():
    """Isolate clause 10: every other clause passes, so a failure is attributable
    to the verdict alone (guards against the test passing for the wrong reason)."""
    r = check_solved_eligibility(**_kwargs(
        growth_band_verdict=G.NO_ROOT_IN_EXPANDED_RANGE.value))
    failing = {k for k, v in r.checks.items() if not v}
    assert failing == {"band_and_root_recorded"}, r.checks
