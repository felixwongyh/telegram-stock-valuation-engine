"""T16 Phase 2 — independent KI verification.

These tests are written by the auditor, not the original author. They drive the
real code paths and assert the *behaviour the KI claims to have fixed*, plus the
adjacent cases the original fix did not enumerate.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from benchmark.report import build_report
from config import GrowthBandVerdict, classify_growth_band

# --------------------------------------------------------------- helpers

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


def _solved_facts(**over):
    f = {
        "ticker": "TEST",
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
        "qualification_contract_version": "t25-trusted-final-qualification-v1",
        "rd_economic_validity": {"passed": True, "failed": []},
        "rd_solved_eligibility": {"passed": True, "checks": _CHECKS},
        "rd_evidence_qualification": {"status": "QUALIFIED", "ok": True},
        "price_qualification": "qualified",
    }
    f.update(over)
    return {"TEST": f}


def _status(**over):
    return build_report(_solved_facts(**over))["entries"][0]["final_status"]


# ------------------------------------------------- KI-02: band verdict

@pytest.mark.parametrize("verdict,expected", [
    (GrowthBandVerdict.WITHIN_BASE_BAND.value, "UNQUALIFIED"),
    (GrowthBandVerdict.OUTSIDE_BASE_BAND.value, "SOLVED_OUTSIDE_ECONOMIC_BAND"),
    (GrowthBandVerdict.EXTREME_GROWTH.value, "SOLVED_OUTSIDE_ECONOMIC_BAND"),
    (GrowthBandVerdict.DATA_QUALITY_WARNING.value, "DATA_QUALITY_WARNING"),
])
def test_ki02_named_verdicts_map_correctly(verdict, expected):
    """The four verdicts the original fix enumerated."""
    assert _status(rd_growth_band_verdict=verdict) == expected


def test_ki02_out_of_band_can_never_be_plain_solved():
    """Positive+negative boundary: outside the band must never read as SOLVED."""
    for v in (GrowthBandVerdict.OUTSIDE_BASE_BAND.value,
              GrowthBandVerdict.EXTREME_GROWTH.value):
        assert _status(rd_growth_band_verdict=v) != "SOLVED"


def test_ki02_band_boundary_is_inclusive():
    """A CAGR exactly on either band edge is WITHIN, not outside."""
    lo, hi = 0.05, 0.20
    assert classify_growth_band(lo, lo, hi) is GrowthBandVerdict.WITHIN_BASE_BAND
    assert classify_growth_band(hi, lo, hi) is GrowthBandVerdict.WITHIN_BASE_BAND
    assert classify_growth_band(hi + 1e-12, lo, hi) is not GrowthBandVerdict.WITHIN_BASE_BAND
    assert classify_growth_band(lo - 1e-12, lo, hi) is not GrowthBandVerdict.WITHIN_BASE_BAND


# ------------------------------------- KI-02 adjacent holes the fix missed

@pytest.mark.parametrize("verdict", [
    GrowthBandVerdict.NEGATIVE_BASE_FCF_NO_VALID_ROOT.value,
    GrowthBandVerdict.NO_ROOT_IN_EXPANDED_RANGE.value,
])
def test_ki02_unhandled_verdicts_must_not_be_plain_solved(verdict):
    """A verdict the report does not recognise must fail closed.

    These two enum members exist and are produced by the solver. Neither is
    handled by _final_status, so both currently fall through to the default
    ``return SOLVED``. A verdict that says "there is no root" must never be
    reported as a solved valuation.
    """
    assert _status(rd_growth_band_verdict=verdict) != "SOLVED", (
        f"{verdict} was reported as plain SOLVED"
    )


def test_ki02_missing_verdict_must_not_be_plain_solved():
    """No verdict at all is not evidence of being inside the band."""
    assert _status(rd_growth_band_verdict=None) != "SOLVED"


# --------------------------------------------------- KI-03: WACC clamp

def _wacc_probe():
    import logging
    logging.disable(logging.CRITICAL)
    from benchmark.collector import collect
    return asyncio.run(collect("KO")).to_dict()


def test_ki03_report_exposes_raw_and_clamped_wacc():
    f = _wacc_probe()
    rep = build_report({"KO": f})["entries"][0]
    d = rep if isinstance(rep, dict) else rep.__dict__
    # Assert the *fields carry real values*, not merely that the names appear in
    # the serialized blob (a name-only check passes even when the value is None).
    assert isinstance(d.get("wacc_raw"), float) and d["wacc_raw"] > 0
    assert isinstance(d.get("wacc_clamped"), bool)
    assert "wacc_clamp_reason" in d


#: Tickers known to clamp at the 6% WACC floor on the frozen snapshot. Pinning
#: them keeps this test non-vacuous: a mutant that stops flagging the clamp
#: cannot make the loop body run zero times and pass.
KNOWN_CLAMPED = {"NEE", "DUK", "SO"}


def test_ki03_clamped_wacc_is_distinguishable_from_raw():
    """When a clamp fires, raw and used WACC must differ, sit on the floor, and say why."""
    import logging
    logging.disable(logging.CRITICAL)
    from benchmark.collector import collect
    from benchmark.registry import BY_TICKER
    from config import DCFConfig

    cfg = DCFConfig()
    seen = {}
    for t in BY_TICKER:
        f = asyncio.run(collect(t)).to_dict()
        if f.get("rd_wacc_clamped"):
            seen[t] = f
    # Non-vacuity: these tickers must be detected as clamped.
    assert KNOWN_CLAMPED <= set(seen), (
        f"clamp flag lost for {KNOWN_CLAMPED - set(seen)}: disclosure regression"
    )
    for t, f in seen.items():
        raw, used = f["rd_wacc_raw"], f["rd_wacc"]
        assert raw != used, f"{t}: clamp flagged but raw == used"
        assert f.get("rd_wacc_clamp_reason"), f"{t}: clamped with no reason"
        # The clamp must land ON a bound, not somewhere arbitrary.
        on_floor = abs(used - cfg.min_wacc) < 1e-9 and raw < cfg.min_wacc
        on_cap = abs(used - cfg.max_wacc) < 1e-9 and raw > cfg.max_wacc
        assert on_floor or on_cap, (
            f"{t}: clamped value {used} is not on a bound "
            f"[{cfg.min_wacc}, {cfg.max_wacc}] (raw={raw})"
        )


# --------------------------------------------- KI-04: warning evidence

def test_ki04_data_quality_warning_carries_reason():
    from benchmark.collector import collect
    f = asyncio.run(collect("DUK")).to_dict()
    rep = build_report({"DUK": f})["entries"][0]
    d = rep if isinstance(rep, dict) else rep.__dict__
    # T18 RDCF: DUK's base FCF is negative, so the economic gate now rejects the
    # converged root (DATA_ERROR) instead of merely warning. The warning evidence
    # must still survive.
    assert d["final_status"] in ("DATA_QUALITY_WARNING", "DATA_ERROR")
    q = d.get("fcf_base_quality")
    # Content, not key presence: the warning must say *why* and carry the inputs.
    assert isinstance(q, dict) and q, "fcf_base_quality is empty"
    assert q.get("reason"), "warning has no reason"
    assert q.get("base_fcf") is not None, "warning lost the base FCF"
    assert q.get("operating_cash_flow") is not None, "warning lost OCF"
    # And it must survive JSON round-trip, which is what the report actually emits.
    assert json.loads(json.dumps(d, default=str))["fcf_base_quality"]["reason"] == q["reason"]


# ----------------------------------------------------- KI-05: AMD gap

def test_ki05_amd_missing_from_cache_but_present_in_registry():
    from benchmark.registry import BY_TICKER
    root = Path(__file__).resolve().parents[2]
    assert "AMD" in BY_TICKER
    # Check the committed canonical snapshot, not the developer's .cache: an
    # extra AMD_20261123.json there must not change what this audit asserts.
    assert not (
        root / "tests/fixtures/frozen_20261123/yahoo_finance/AMD_20261123.json"
    ).exists(), "AMD snapshot reappeared; update the audit"


def test_ki05_stress_universe_is_scoped_to_the_pinned_snapshot():
    """The T17 fix for KI-05: the stress universe is built from
    ``*_<snapshot>.json``, so a later live vintage (the 20261206 set that carries
    AMD) cannot leak into a pinned-20261123 run."""
    src = (Path(__file__).resolve().parents[2]
           / "tests/stress/test_t03_data_integrity.py").read_text()
    assert '_cache_dir().glob(f"*_{snapshot}.json")' in src
    assert 'CACHE.glob("*_*.json")' not in src


# ------------------------------------------------------ KI-06: runner

def test_ki06_runner_does_not_hardcode_a_sibling_checkout():
    src = (Path(__file__).resolve().parents[2] / "benchmark/run_benchmark.py").read_text()
    assert "/workspace/telegram-stock-valuation-engine" not in src, (
        "run_benchmark.py still hardcodes a stale sibling checkout"
    )


def test_ki06_runner_resolves_its_own_checkout():
    """A hardcoded path made the runner import a *different* tree. The resolved
    root must be this repository, so what runs is what was reviewed."""
    src = (Path(__file__).resolve().parents[2] / "benchmark/run_benchmark.py").read_text()
    assert "REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))" in src
    assert "sys.path.insert(0, REPO_ROOT)" in src


def test_ki06_results_dir_is_overridable():
    """CI may stage the repo elsewhere; the output location must follow the
    environment rather than a baked-in path."""
    src = (Path(__file__).resolve().parents[2] / "benchmark/run_benchmark.py").read_text()
    assert 'os.environ.get(' in src and "UVE_RESULTS_DIR" in src
