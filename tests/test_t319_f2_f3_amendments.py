"""T319 — F-2 forged-context and F-3 runtime same-total production regressions."""

from __future__ import annotations

import dataclasses
from types import SimpleNamespace

import pytest

from analysis.sec_evidence_gate import enforce_production_sec_evidence

import tests.test_t281_requirement_mutation_guard as T281
import tests.test_t304_ttm_fact_verification as T304
import tests.test_t306_ttm_identity_digest as T306


def _valid_req(data):
    observations = T306._scaled(data)
    cws = T304._cws(observations)
    return T304._req(cws, T304._evidence_map(observations))


def _decision(req, data, context=None):
    return enforce_production_sec_evidence(
        req,
        expected_ttm_value=float(data.ttm.revenue),
        expected_request_identity=req.capability.request_identity,
        request_context=context or getattr(req, "_test_context", None),
    )


def test_forged_context_attribute_cannot_authorize_test_only_capability(msft_data):
    req = _valid_req(msft_data)
    test_cap = dataclasses.replace(req.capability, test_only=True)
    forged = SimpleNamespace(
        request_identity=req.capability.request_identity,
        nonce="test-nonce", acquirer_token="test-token",
        acquirer_id=id(req.acquirer), test_only=True,
    )
    decision = _decision(dataclasses.replace(req, capability=test_cap), msft_data, forged)
    assert decision.qualified is False
    assert decision.refusal == "TTM_CAPABILITY_TEST_ONLY"
    assert decision.ttm_value is None


def _same_total_substitution(req):
    old = req.composition_with_selection.composition.composition
    parts = list(old.constituents)
    a, b = parts[0], parts[1]
    # Different identity (accession) and different constituent values, exact
    # aggregate preserved: (a + 1) + (b - 1) == a + b.
    parts[0] = dataclasses.replace(
        a, value=a.value + 1.0, accession_number="0000320193-99-000001",
    )
    parts[1] = dataclasses.replace(b, value=b.value - 1.0)
    changed = dataclasses.replace(old, constituents=tuple(parts))
    result = dataclasses.replace(
        req.composition_with_selection.composition, composition=changed,
    )
    cws = SimpleNamespace(
        composition=result,
        selections=req.composition_with_selection.selections,
        mode=getattr(req.composition_with_selection, "mode", None),
    )
    bad = dataclasses.replace(req, composition_with_selection=cws)
    object.__setattr__(bad, "_test_context", getattr(req, "_test_context", None))
    return bad


def test_runtime_same_total_substitution_is_constituent_identity_refusal(msft_data):
    req = _valid_req(msft_data)
    positive = _decision(req, msft_data)
    assert positive.qualified is True
    assert positive.ttm_value == pytest.approx(float(msft_data.ttm.revenue))

    bad = _same_total_substitution(req)
    before = req.composition_with_selection.composition.composition.value
    after = bad.composition_with_selection.composition.composition.value
    assert after == pytest.approx(before)

    decision = _decision(bad, msft_data)
    assert decision.qualified is False
    assert decision.refusal == "TTM_SOURCE_CONSTITUENT_MISMATCH"
    assert decision.ttm_value is None
    # Prove the refusal is not test-only rejection, changed total, or malformed bytes.
    assert decision.refusal != "TTM_CAPABILITY_TEST_ONLY"
    assert decision.refusal != "TTM_SOURCE_BYTES_INVALID"
    assert after == pytest.approx(before)


def test_same_total_attack_fails_if_only_aggregate_is_compared(msft_data):
    """If constituent identity were weakened to total equality, this must pass
    the Gate; it does not, so the assertion proves exact identity is active."""
    req = _valid_req(msft_data)
    bad = _same_total_substitution(req)
    assert _decision(req, msft_data).qualified is True
    assert _decision(bad, msft_data).refusal == "TTM_SOURCE_CONSTITUENT_MISMATCH"


def test_downstream_real_consumers_suppress_refused_f3_evidence(msft_data):
    bad = _same_total_substitution(_valid_req(msft_data))
    # Real Gate, ReverseDCF, ExpectationAnalyzer path already exercised by the
    # production helper; also exercise the real Pipeline/report layer.
    from analysis.expectation import ExpectationAnalyzer
    from classification.classifier import BusinessClassifier
    from config import SolverStatus
    from models.reverse_dcf import ReverseDCFModel

    profile = BusinessClassifier().classify(msft_data)
    result = ReverseDCFModel().calculate(
        msft_data, profile, sec_evidence=bad,
        sec_request_context=getattr(bad, "_test_context", None),
    )
    assert result.status is SolverStatus.INSUFFICIENT_DATA
    assert result.value_per_share is None
    imp = ExpectationAnalyzer().implied_expectations(
        msft_data, profile, sec_evidence=bad,
        sec_request_context=getattr(bad, "_test_context", None),
        expected_ttm_value=float(msft_data.ttm.revenue),
    )
    assert imp.implied_revenue_cagr is None
    assert imp.implied_fcf_cagr is None
    assert imp.solver_meta is None

    from models.router import ModelRouter
    routed = ModelRouter().run_all(
        msft_data, profile, model_names=["ReverseDCF"],
        sec_evidence=bad, sec_request_context=getattr(bad, "_test_context", None),
    )
    rr = routed["ReverseDCF"]
    assert rr.status is SolverStatus.INSUFFICIENT_DATA
    assert rr.value_per_share is None


def test_real_pipeline_refuses_f3_and_positive_control_reports(monkeypatch, msft_data):
    bad = _same_total_substitution(_valid_req(msft_data))
    refused = T281._run_real_report(monkeypatch, msft_data, bad)
    assert "SEC EVIDENCE REFUSAL" in refused
    assert "TTM_SOURCE_CONSTITUENT_MISMATCH" in refused
    assert "📊" not in refused
    assert "REPORT" not in refused
    assert "GVA" not in refused

    valid = _valid_req(msft_data)
    report = T281._run_real_report(monkeypatch, msft_data, valid)
    assert report.startswith("📊")
