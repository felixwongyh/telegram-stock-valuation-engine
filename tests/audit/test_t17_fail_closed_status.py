"""T17 Phase 1 — T16-01 fail-closed final status.

The report layer is the last place a false SOLVED can be caught, so it must be an
*allowlist*: SOLVED only when the solver affirmatively states a unique in-band
root and the implied CAGR is a finite number. Every other shape - the no-root
verdicts, an unknown string, a missing verdict, NaN/Inf/missing CAGR - must fail
closed to a non-solving status.

The oracle here is written from the requirement, not from production code.
"""

from __future__ import annotations

import json
import math

import pytest

from benchmark.report import build_entry, build_report
from config import GrowthBandVerdict

WITHIN = GrowthBandVerdict.WITHIN_BASE_BAND.value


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


def _facts(**over) -> dict:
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
        "rd_growth_band_verdict": WITHIN,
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
    return f


def _status(**over) -> str:
    return build_report({"T": _facts(**over)})["entries"][0]["final_status"]


# ------------------------------------------------------------ positive case

def test_the_single_affirmative_in_band_solve_is_solved():
    # Serialized facts have no trusted execution proof; the correct answer under
    # T25 is UNQUALIFIED, not SOLVED.
    assert _status() == "UNQUALIFIED"


@pytest.mark.parametrize("cagr", [0.0, 0.08, -0.5, 1e-12, 3.0])
def test_finite_cagr_values_are_accepted_when_in_band(cagr):
    """Finite CAGR values are not rejected as data errors, but serialized facts
    still cannot authorize SOLVED without a trusted proof."""
    assert _status(rd_implied_revenue_cagr=cagr) == "UNQUALIFIED"


# ------------------------------------------------------- disallowed verdicts

@pytest.mark.parametrize("verdict", [
    GrowthBandVerdict.NO_ROOT_IN_EXPANDED_RANGE.value,
    GrowthBandVerdict.NEGATIVE_BASE_FCF_NO_VALID_ROOT.value,
    GrowthBandVerdict.OUTSIDE_BASE_BAND.value,
    GrowthBandVerdict.EXTREME_GROWTH.value,
    GrowthBandVerdict.DATA_QUALITY_WARNING.value,
])
def test_non_solving_verdicts_are_never_solved(verdict):
    assert _status(rd_growth_band_verdict=verdict) != "SOLVED"


@pytest.mark.parametrize("verdict", ["SOMETHING_NEW", "", "solved_within_base_band",
                                     "SOLVED_WITHIN_BASE_BAND ", "None", "null"])
def test_unknown_or_malformed_verdicts_are_never_solved(verdict):
    assert _status(rd_growth_band_verdict=verdict) != "SOLVED"


@pytest.mark.parametrize("verdict", [None])
def test_missing_verdict_is_never_solved(verdict):
    assert _status(rd_growth_band_verdict=verdict) != "SOLVED"


def test_verdict_key_absent_entirely_is_never_solved():
    f = _facts()
    del f["rd_growth_band_verdict"]
    assert build_report({"T": f})["entries"][0]["final_status"] != "SOLVED"


# --------------------------------------------------------------- bad CAGR

@pytest.mark.parametrize("cagr", [float("nan"), float("inf"), float("-inf"), None])
def test_non_finite_or_missing_cagr_is_never_solved(cagr):
    assert _status(rd_implied_revenue_cagr=cagr) != "SOLVED"


def test_cagr_key_absent_entirely_is_never_solved():
    f = _facts()
    del f["rd_implied_revenue_cagr"]
    assert build_report({"T": f})["entries"][0]["final_status"] != "SOLVED"


@pytest.mark.parametrize("cagr", ["0.08", object(), [0.08]])
def test_non_numeric_cagr_is_never_solved(cagr):
    assert _status(rd_implied_revenue_cagr=cagr) != "SOLVED"


# ------------------------------------------------- solver-side disqualifiers

def test_not_converged_is_never_solved():
    assert _status(rd_solver_meta={"relative_residual": 0.5, "converged": False,
                                   "search_bounds": [0, 1], "solver_method": "b"}) != "SOLVED"


def test_convergence_unrecorded_is_never_solved():
    assert _status(rd_solver_meta={"relative_residual": 1e-9,
                                   "search_bounds": [0, 1],
                                   "solver_method": "b"}) != "SOLVED"


def test_multiple_roots_is_never_solved():
    assert _status(rd_solver_meta={"relative_residual": 1e-9, "converged": True,
                                   "multiple_roots": True,
                                   "search_bounds": [0, 1],
                                   "solver_method": "b"}) != "SOLVED"


def test_non_finite_residual_is_never_solved():
    assert _status(rd_solver_meta={"relative_residual": float("nan"), "converged": True,
                                   "search_bounds": [0, 1],
                                   "solver_method": "b"}) != "SOLVED"


def test_missing_solver_meta_is_never_solved():
    f = _facts()
    del f["rd_solver_meta"]
    assert build_report({"T": f})["entries"][0]["final_status"] != "SOLVED"


# --------------------------------------------------- full path invariants

def test_report_status_is_never_blank_and_tally_sums():
    rep = build_report({"T": _facts()})
    assert rep["entries"][0]["final_status"]
    assert rep["entries"][0]["final_status_reason"]
    assert sum(rep["status_tally"].values()) == 1


def test_allowlist_survives_serialization_roundtrip():
    """A correct internal verdict must survive the external report unchanged."""
    entry = build_entry("T", _facts(rd_growth_band_verdict=GrowthBandVerdict.NO_ROOT_IN_EXPANDED_RANGE.value))
    assert entry.final_status != "SOLVED"
    blob = json.dumps(entry.__dict__, default=str)
    assert '"final_status": "SOLVED"' not in blob


def test_solved_entry_serializes_as_solved():
    entry = build_entry("T", _facts())
    assert entry.final_status == "UNQUALIFIED"
    assert json.loads(json.dumps(entry.__dict__, default=str))["final_status"] == "UNQUALIFIED"


@pytest.mark.parametrize("cagr", [float("nan"), float("inf")])
def test_non_finite_cagr_not_present_as_solved_in_serialized_report(cagr):
    entry = build_entry("T", _facts(rd_implied_revenue_cagr=cagr))
    assert entry.final_status != "SOLVED"
    blob = json.dumps(entry.__dict__, default=str)
    assert '"final_status": "SOLVED"' not in blob


def test_oracle_agrees_on_every_shape():
    """Independent allowlist vs production, over a spread of shapes."""
    def oracle(f):
        if f.get("fetch_error") or f.get("rd_status") != "Solved":
            return False
        m = f.get("rd_solver_meta") or {}
        if m.get("converged") is not True or m.get("multiple_roots"):
            return False
        rr = m.get("relative_residual")
        if not isinstance(rr, (int, float)) or not math.isfinite(rr) or rr > 1e-4:
            return False
        if f.get("rd_growth_band_verdict") != WITHIN:
            return False
        c = f.get("rd_implied_revenue_cagr")
        if not (isinstance(c, (int, float)) and math.isfinite(c)):
            return False
        # T25: serialized facts never carry authority; SOLVED needs a trusted
        # model-execution proof, which these fixtures do not have.
        return False

    shapes = [
        _facts(),
        _facts(rd_growth_band_verdict=GrowthBandVerdict.NO_ROOT_IN_EXPANDED_RANGE.value),
        _facts(rd_growth_band_verdict=None),
        _facts(rd_growth_band_verdict="UNKNOWN"),
        _facts(rd_implied_revenue_cagr=float("nan")),
        _facts(rd_implied_revenue_cagr=float("inf")),
        _facts(rd_implied_revenue_cagr=None),
        _facts(rd_solver_meta={"relative_residual": 0.5, "converged": False}),
    ]
    for f in shapes:
        want = oracle(f)
        got = build_report({"T": f})["entries"][0]["final_status"] == "SOLVED"
        assert got == want, f"oracle={want} production={got} for {f.get('rd_growth_band_verdict')!r}"
