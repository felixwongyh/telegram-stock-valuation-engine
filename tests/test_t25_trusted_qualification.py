"""T25 — trusted qualification proof and production boundary adversarial tests."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from analysis.evidence_context_builder import build_qualification_context
from analysis.final_qualification import (
    FINAL_QUALIFICATION_SCHEMA,
    evaluate_final_qualification,
    verify_final_qualification_dict,
)
from models.reverse_dcf import ReverseDCFModel
from tests.audit import test_t18_a04_valuation_qualification as t18
from tests._production_shape import restamp


def _live():
    cutoff = t18.CUTOFF
    data = t18._model_data()
    data.market.price_timestamp = cutoff
    # T372: the quote time is provider-supplied, so the claim must cover it.
    restamp(data)
    result = ReverseDCFModel().run(
        data,
        t18._profile(),
        valuation_cutoff=cutoff,
        qualification_context=t18._context(data=data),
    )
    assert result.breakdown["final_status"] == "SOLVED"
    return data, result, cutoff


def _facts(result):
    authority = getattr(result, "_qualification_authority", None)
    exact = getattr(authority, "_facts_object", None)
    if exact is not None:
        return exact
    return dict(result.breakdown["qualification_input_identity"])


# ---------------------------------------------------------------- P0-1 / P0-3

def test_builder_rejects_evidence_that_does_not_match_the_statement():
    data = t18._model_data()
    data.ttm.revenue = float(data.ttm.revenue) * 2.0
    built = build_qualification_context(
        data,
        cutoff=t18.CUTOFF,
        target_cik="0000320193",
        qualification_context=t18._context(),
    )
    assert built.ok is False
    assert any("EVIDENCE_VALUE_MISMATCH" in r for r in built.reasons)


def test_builder_binds_fcf_to_qualified_components():
    data = t18._model_data()
    data.ttm.free_cash_flow = float(data.ttm.free_cash_flow) * 2.0
    built = build_qualification_context(
        data,
        cutoff=t18.CUTOFF,
        target_cik="0000320193",
        qualification_context=t18._context(),
    )
    assert built.ok is False
    assert any("free_cash_flow" in r for r in built.reasons)


def test_builder_accepts_matching_context():
    built = build_qualification_context(
        t18._model_data(),
        cutoff=t18.CUTOFF,
        target_cik="0000320193",
        qualification_context=t18._context(),
    )
    assert built.ok is True
    assert built.context is not None


def test_builder_without_evidence_is_explicitly_unavailable():
    built = build_qualification_context(
        t18._model_data(), cutoff=datetime.now(timezone.utc)
    )
    assert built.ok is False
    assert built.status == "UNAVAILABLE_NO_EVIDENCE"


# ------------------------------------------------------------------ P0-2 / P0-5

def test_serialized_booleans_never_authorize_solved():
    data, result, _ = _live()
    facts = _facts(result)
    facts.pop("final_qualification", None)
    q = evaluate_final_qualification(facts)
    assert q.final_status == "UNQUALIFIED"
    assert "UNTRUSTED_SERIALIZED_QUALIFICATION" in q.blocking_reasons


def test_copied_serialized_proof_is_not_accepted_as_authority():
    _, result, _ = _live()
    facts = _facts(result)
    # Even a byte-perfect sealed payload is a cached record, not a live proof.
    q = evaluate_final_qualification(facts)
    assert q.final_status == "UNQUALIFIED"


def test_tampered_proof_is_rejected():
    _, result, _ = _live()
    facts = _facts(result)
    facts["final_qualification"] = dict(result.breakdown["final_qualification"])
    payload = dict(facts["final_qualification"])
    payload["proof"] = "0" * 64
    facts["final_qualification"] = payload
    assert verify_final_qualification_dict(payload) is False
    assert evaluate_final_qualification(facts).final_status != "SOLVED"


# ------------------------------------------------------------------ P0-4

@pytest.mark.parametrize("field", [
    "price", "shares_ttm", "revenue", "ticker", "valuation_cutoff",
    "evidence_fingerprint", "model_version", "config_version",
    "rd_solver_meta", "rd_base_fcf", "rd_evidence_qualification",
    "rd_financial_qualification", "price_qualification",
])
def test_mutating_any_material_input_invalidates_trusted_proof(field):
    _, result, _ = _live()
    trusted = result._qualification_authority
    facts = _facts(result)
    assert evaluate_final_qualification(facts, trusted=trusted, current_identity=facts["valuation_input_identity"], current_result=result).final_status == "SOLVED"
    if field == "price":
        facts[field] = facts["price"] + 1
    elif field == "rd_solver_meta":
        facts[field] = dict(facts[field], relative_residual=1e-3)
    elif field == "rd_base_fcf":
        facts[field] = float(facts[field]) + 1.0
    elif field == "rd_evidence_qualification":
        facts[field] = dict(facts[field], status="REJECTED")
    elif field == "rd_financial_qualification":
        facts[field] = {"passed": False}
    else:
        facts[field] = f"mutated-{facts.get(field)}"
    assert evaluate_final_qualification(facts, trusted=trusted, current_identity=facts["valuation_input_identity"], current_result=result).final_status != "SOLVED"


# ------------------------------------------------------------------ P1 status

def test_unknown_stored_status_is_not_propagated():
    facts = _facts(_live()[1])
    facts["final_qualification"] = {
        "schema_version": FINAL_QUALIFICATION_SCHEMA,
        "final_status": "BANANA",
    }
    q = evaluate_final_qualification(facts)
    assert q.final_status == "UNQUALIFIED"
    assert "STORED_FINAL_STATUS_UNKNOWN" in q.blocking_reasons


# --------------------------------------------------------------- P1 financial

def test_unknown_fcf_quality_is_a_refusal_not_a_pass():
    facts = _facts(_live()[1])
    facts["rd_fcf_base_quality"] = {"reason": "made_up_reason"}
    q = evaluate_final_qualification(facts)
    assert q.final_status == "DATA_ERROR"
    assert "UNKNOWN_FCF_BASE_QUALITY" in q.blocking_reasons


def test_explicit_financial_failure_blocks():
    facts = _facts(_live()[1])
    facts["rd_financial_qualification"] = {"passed": False, "reason": "fx"}
    q = evaluate_final_qualification(facts)
    assert q.final_status == "DATA_ERROR"
    assert "FINANCIAL_QUALIFICATION_FAILED" in q.blocking_reasons


# -------------------------------------------------------------- P1 downstream

def test_unqualified_implied_values_are_labelled_diagnostic():
    from analysis.expectation import ExpectationAnalyzer

    data = t18._model_data()
    # The snapshot's own cutoff: with the default (now) the frozen 2024 quote is
    # stale, and the price-basis gate pre-empts the qualification path entirely.
    result = ReverseDCFModel().run(
        data, t18._profile(), valuation_cutoff=t18.CUTOFF
    )
    implied = ExpectationAnalyzer().implied_expectations(
        data, result, valuation_cutoff=t18.CUTOFF
    )
    assert implied.diagnostic_only is True
    assert implied.qualified is False
    assert any("未资格化诊断值" in n for n in implied.notes)


def test_dashboard_labels_unqualified_implied_values():
    from analysis.expectation import ExpectationAnalyzer
    from reporting.dashboard import ValuationReportBuilder

    data = t18._model_data()
    result = ReverseDCFModel().run(data, t18._profile())
    implied = ExpectationAnalyzer().implied_expectations(data, result)
    section = ValuationReportBuilder._implied_section(implied)
    assert "⚠️ 未资格化诊断值" in section


def test_qualified_snapshot_path_is_value_bound():
    from tests.audit.test_t18_a03_m5_snapshot_composer import _compose

    snap = _compose()
    built = build_qualification_context(
        t18._model_data(), qualified_snapshot=snap
    )
    assert built.ok is False
    assert any("SNAPSHOT" in r for r in built.reasons)


def test_model_refuses_context_that_disagrees_with_statement():
    data = t18._model_data()
    data.ttm.shares_outstanding = float(data.ttm.shares_outstanding) * 2.0
    result = ReverseDCFModel().run(
        data, t18._profile(), qualification_context=t18._context()
    )
    assert result.status.value != "Solved"
    assert result.breakdown["final_status"] != "SOLVED"


def test_tampered_trusted_object_is_not_accepted():
    _, result, _ = _live()
    trusted = result._qualification_authority
    object.__setattr__(trusted, "_mac", "0" * 64)
    facts = _facts(result)
    assert evaluate_final_qualification(facts, trusted=trusted, current_identity=facts["valuation_input_identity"], current_result=result).final_status != "SOLVED"
