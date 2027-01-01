"""T23 — one authoritative final qualification boundary.

These tests target the production decision point, not a reimplementation. The
solver's ``Solved`` status is never sufficient: M1–M5 evidence, economic
validity, numerical eligibility and a verified per-share price basis are all
mandatory. Legacy cached records must be requalified or explicitly demoted.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from analysis.final_qualification import (
    FINAL_QUALIFICATION_SCHEMA,
    FinalStatus,
    evaluate_final_qualification,
)
from benchmark.report import build_report
from config import GrowthBandVerdict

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
    # T358 / B3: the gate now also requires the data-authenticity clauses; a
    # fully-qualified record carries them as true.
    "financial_period_fresh": True,
    "share_caliber_consistent": True,
    "ev_bridge_verified": True,
    "ttm_construction_genuine": True,
    "ttm_window_integrity": True,
    # T360 / F-2: the denominator must be verified against the source statements.
    "share_count_value_verified": True,
}

#: T360 / F-4: the authenticity booleans are backed by serialized evidence; the
#: gate re-reads it, so a fully-qualified record must carry a consistent block.
_EVIDENCE = {
    "ttm_provenance": {
        "kind": "quarterly_sum",
        "period_end": "TTM(2026-09-30)",
        "window_end": "2026-09-30",
        "verified_against_quarters": True,
        "imputed_fields": [],
        "annual_evidence": [],
        "construction_evidence": "derivation_method+recompute",
    },
    "ttm_window": {
        "quarters_available": 4,
        "window_end": "2026-09-30",
        "latest_quarter_end": "2026-09-30",
        "lags_latest_quarter": False,
        "omitted_quarters": [],
        "blocking_codes": [],
    },
    "ttm_recompute": {"matches": True, "window_end": "2026-09-30", "field_gaps": {}},
    "share_count": {
        "consumed": 100.0,
        "verified": True,
        "matched_source": "quarterly_income[newest]",
        "max_relative_deviation": 0.0,
    },
}


def _facts(**over):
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
        "rd_fcf_base_quality": {},
        "price": 100.0,
        "shares_ttm": 100.0,
        "revenue": 1000.0,
        "currency_mismatch": [],
        "qualification_contract_version": FINAL_QUALIFICATION_SCHEMA,
        "rd_economic_validity": {"passed": True, "failed": []},
        "rd_solved_eligibility": {
            "passed": True,
            "checks": _CHECKS,
            "evidence": _EVIDENCE,
        },
        "rd_evidence_qualification": {"status": "QUALIFIED", "ok": True},
        "price_qualification": "qualified",
    }
    facts.update(over)
    return facts


# ---------------------------------------------------------------- gates

def test_all_mandatory_gates_are_required_for_solved():
    # Serialized facts cannot carry authority; SOLVED requires the trusted
    # model-execution proof. The gates are all present, yet the result is still
    # refused because no proof was issued.
    result = evaluate_final_qualification(_facts())
    assert result.final_status == FinalStatus.UNQUALIFIED.value
    assert "UNTRUSTED_SERIALIZED_QUALIFICATION" in result.blocking_reasons


@pytest.mark.parametrize(
    "missing, reason",
    [
        ("rd_evidence_qualification", "EVIDENCE_MISSING"),
        ("price_qualification", "PRICE_BASIS_MISSING"),
        ("rd_economic_validity", "ECONOMIC_EVIDENCE_MISSING"),
        ("rd_solved_eligibility", "SOLVED_ELIGIBILITY_MISSING"),
    ],
)
def test_missing_mandatory_evidence_is_not_solved(missing, reason):
    facts = _facts()
    facts.pop(missing)
    result = evaluate_final_qualification(facts)
    assert result.final_status != FinalStatus.SOLVED.value
    if missing == "rd_economic_validity":
        # The gate is recomputed from base FCF + FCF gap, so removing the
        # serialized claim cannot turn it into success. It is still not SOLVED.
        assert result.final_status == FinalStatus.UNQUALIFIED.value
    else:
        assert reason in result.blocking_reasons


def test_unavailable_m1_m5_evidence_is_unqualified_not_solved():
    result = evaluate_final_qualification(
        _facts(rd_evidence_qualification={
            "status": "UNAVAILABLE_NO_EVIDENCE", "ok": False,
        })
    )
    assert result.final_status == FinalStatus.UNQUALIFIED.value
    assert "EVIDENCE_UNAVAILABLE" in result.blocking_reasons or "UNTRUSTED_SERIALIZED_QUALIFICATION" in result.blocking_reasons


def test_malformed_evidence_cannot_authorize():
    result = evaluate_final_qualification(
        _facts(rd_evidence_qualification="QUALIFIED")
    )
    assert result.final_status != FinalStatus.SOLVED.value
    assert "EVIDENCE_MALFORMED" in result.blocking_reasons


def test_unverified_price_basis_cannot_produce_per_share_solved():
    result = evaluate_final_qualification(
        _facts(price_qualification="unverifiable")
    )
    assert result.final_status == FinalStatus.UNQUALIFIED.value
    assert "PRICE_BASIS_UNVERIFIABLE" in result.blocking_reasons or "UNTRUSTED_SERIALIZED_QUALIFICATION" in result.blocking_reasons


def test_blocked_price_basis_is_data_error():
    result = evaluate_final_qualification(
        _facts(price_qualification="blocked")
    )
    assert result.final_status == FinalStatus.DATA_ERROR.value


def test_missing_evidence_is_never_inferred_from_solver_status():
    result = evaluate_final_qualification(
        _facts(rd_evidence_qualification={})
    )
    assert result.final_status != FinalStatus.SOLVED.value


def test_legacy_record_with_economic_success_is_legacy_unqualified():
    facts = _facts(
        rd_evidence_qualification={},
        price_qualification="qualified",
    )
    facts.pop("qualification_contract_version")
    result = evaluate_final_qualification(facts)
    assert result.legacy is True
    assert result.final_status == FinalStatus.LEGACY_UNQUALIFIED.value


# ------------------------------------------------------- T19 replay

_T19 = Path(__file__).resolve().parents[1] / "docs" / "audit" / "T19_50_STOCK_TRIAL" / "raw_facts.json"


@pytest.mark.skipif(not _T19.exists(), reason="T19 raw facts unavailable")
def test_t19_cached_ge_and_nke_false_solved_are_blocked():
    raw = json.loads(_T19.read_text())
    for ticker in ("GE", "NKE"):
        status = evaluate_final_qualification(raw[ticker]).final_status
        assert status != FinalStatus.SOLVED.value, ticker
        assert status == FinalStatus.DATA_ERROR.value, ticker


@pytest.mark.skipif(not _T19.exists(), reason="T19 raw facts unavailable")
def test_t19_cached_report_has_no_solved_row():
    raw = json.loads(_T19.read_text())
    report = build_report(raw)
    assert report["status_tally"].get("SOLVED", 0) == 0
    assert all(e["final_status"] != "SOLVED" for e in report["entries"])
    assert all(e["qualification"] for e in report["entries"])


@pytest.mark.skipif(not _T19.exists(), reason="T19 raw facts unavailable")
def test_t19_cached_solver_solved_but_unqualified_is_explicit():
    raw = json.loads(_T19.read_text())
    solved = [t for t, f in raw.items() if f.get("rd_status") == "Solved"]
    assert solved
    for ticker in solved:
        status = evaluate_final_qualification(raw[ticker]).final_status
        assert status != FinalStatus.SOLVED.value, ticker


# ------------------------------------------------ cached/serialized trust

def test_cached_final_status_solved_cannot_override_failed_gates():
    facts = _facts(
        rd_evidence_qualification={},
        final_qualification={
            "schema_version": FINAL_QUALIFICATION_SCHEMA,
            "final_status": "SOLVED",
        },
    )
    result = evaluate_final_qualification(facts)
    assert result.final_status != FinalStatus.SOLVED.value


def test_cached_blocking_failure_is_never_overwritten():
    facts = _facts(
        final_qualification={
            "schema_version": FINAL_QUALIFICATION_SCHEMA,
            "final_status": "DATA_ERROR",
        }
    )
    result = evaluate_final_qualification(facts)
    assert result.final_status == FinalStatus.DATA_ERROR.value
    assert "STORED_FINAL_STATUS_BLOCK" in result.blocking_reasons


def test_malformed_stored_qualification_fails_closed():
    result = evaluate_final_qualification(_facts(final_qualification="SOLVED"))
    assert result.final_status != FinalStatus.SOLVED.value
    assert "STORED_QUALIFICATION_MALFORMED" in result.blocking_reasons


def test_serialized_qualification_roundtrip_is_stable():
    result = evaluate_final_qualification(_facts())
    payload = result.as_dict()
    assert json.loads(json.dumps(payload)) == payload
    assert payload["schema_version"] == FINAL_QUALIFICATION_SCHEMA
    assert payload["final_status"] == "UNQUALIFIED"
    assert set(payload["gates"]) == {
        "eligibility", "numerical", "economic", "financial", "evidence", "price_basis",
    }


def test_input_order_does_not_change_the_logical_decision():
    base = _facts()
    reversed_facts = dict(reversed(list(base.items())))
    assert (
        evaluate_final_qualification(base).as_dict()
        == evaluate_final_qualification(reversed_facts).as_dict()
    )


def test_report_row_carries_the_full_qualification_contract():
    report = build_report({"T": _facts()})
    row = report["entries"][0]
    assert row["final_status"] == "UNQUALIFIED"
    assert row["qualification"]["schema_version"] == FINAL_QUALIFICATION_SCHEMA
    assert row["qualification"]["final_status"] == "UNQUALIFIED"


def test_direct_model_result_is_not_final_solved_without_evidence(aapl_data, aapl_profile):
    """The direct model/API surface carries the same final decision.

    ``status`` remains the mathematical solver status; the authoritative
    production field is ``breakdown["final_qualification"]``. With no M1–M5
    context it must be UNQUALIFIED, never SOLVED.
    """
    from models.reverse_dcf import ReverseDCFModel

    result = ReverseDCFModel().run(aapl_data, aapl_profile)
    breakdown = result.breakdown
    assert breakdown["final_status"] != "SOLVED"
    assert breakdown["evidence_qualification"]["status"] == "UNAVAILABLE_NO_EVIDENCE"
    assert breakdown["final_qualification"]["schema_version"] == FINAL_QUALIFICATION_SCHEMA


def test_run_accepts_qualification_context_without_forwarding(aapl_data, aapl_profile):
    """M5 threads context through ``run``; it must not leak into ``calculate``."""
    from models.reverse_dcf import ReverseDCFModel

    result = ReverseDCFModel().run(
        aapl_data, aapl_profile, qualification_context={"probe": "context"}
    )
    assert "final_qualification" in result.breakdown
    assert result.breakdown["final_status"] in {s.value for s in FinalStatus}


def test_live_model_with_valid_context_is_trusted_solved():
    """The only route to SOLVED: a real model execution with valid M1–M5 context."""
    from analysis.final_qualification import verify_final_qualification_dict
    from models.reverse_dcf import ReverseDCFModel
    from tests.audit import test_t18_a04_valuation_qualification as t18

    data = t18._model_data()
    data.market.price_timestamp = t18.CUTOFF
    data.market.as_of = t18.CUTOFF
    result = ReverseDCFModel().run(
        data,
        t18._profile(),
        valuation_cutoff=t18.CUTOFF,
        qualification_context=t18._context(data=data),
    )
    payload = result.breakdown["final_qualification"]
    assert result.breakdown["final_status"] == "SOLVED"
    assert verify_final_qualification_dict(payload) is True


def test_mutating_material_inputs_invalidates_the_trusted_proof():
    from analysis.final_qualification import evaluate_final_qualification
    from models.reverse_dcf import ReverseDCFModel
    from tests.audit import test_t18_a04_valuation_qualification as t18

    data = t18._model_data()
    cutoff = t18.CUTOFF
    data.market.price_timestamp = cutoff
    data.market.as_of = cutoff
    result = ReverseDCFModel().run(
        data,
        t18._profile(),
        valuation_cutoff=cutoff,
        qualification_context=t18._context(data=data),
    )
    trusted = result._qualification_authority
    facts = trusted._facts_object
    assert evaluate_final_qualification(facts, trusted=trusted, current_identity=facts["valuation_input_identity"], current_result=result).final_status == "SOLVED"
    facts["price"] = facts["price"] + 1.0
    assert evaluate_final_qualification(facts, trusted=trusted, current_identity=facts["valuation_input_identity"], current_result=result).final_status != "SOLVED"
