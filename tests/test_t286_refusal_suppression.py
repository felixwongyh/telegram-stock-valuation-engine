"""T286 — complete numeric suppression on SEC refusal + fingerprint doc."""

from __future__ import annotations

import json

import pytest

from analysis import sec_artifact_signer as signer
from analysis.expectation import (
    SEC_FINGERPRINT_ENFORCED_DOWNSTREAM,
    SEC_REFUSED_STATUS,
    ExpectationAnalyzer,
    ImpliedExpectations,
)
from analysis.sec_evidence_gate import SecEvidencePolicy
from classification.classifier import BusinessClassifier
from config import SolverStatus
from models.base import ValuationResult
from models.reverse_dcf import ReverseDCFModel

import tests._t333s_production_fixture as _PF

CIK = "789019"
ACC = "0001193125-26-436133"
FORM = "10-Q"
FILED = "2026-10-28"
DOC = "msft.htm"
INST = "msft_htm.xml"

_NESTED = {"y1_to_yn": {"start": 0.2, "end": 0.3}, "ttm_to_yn": {"start": 0.1}}
_BOUND = {"kind": "above_band_ceiling", "value": 0.55, "ev_at_bound": 1.2e9}


@pytest.fixture(autouse=True)
def _fresh_signer():
    signer.rotate_signer()
    yield
    signer.rotate_signer()


def _fetch(fail):
    def f(url):
        if fail:
            raise RuntimeError("net")
        if url.endswith(f"CIK{CIK.zfill(10)}.json"):
            return json.dumps({"cik": CIK, "filings": {"recent": {
                "accessionNumber": [ACC], "form": [FORM], "filingDate": [FILED],
                "primaryDocument": [DOC]}}}).encode()
        if url.endswith("index.json"):
            return json.dumps({"directory": {"item": [{"name": INST, "type": "EX-101.INS"}]}}).encode()
        if url.endswith(DOC):
            return b"<html>p</html>"
        if url.endswith(INST):
            return b"<xbrl>x</xbrl>"
        raise RuntimeError("404")
    return f


def _req(data, fail=False, policy=SecEvidencePolicy.ENABLED):
    # T333: production baseline must carry FY/CUR/PY selections + a MAC-bound
    # capability (a bare single-constituent composition is now refused).
    req = _PF.production_requirement(data)
    if policy is not SecEvidencePolicy.ENABLED:
        req = _PF.replace(req, policy=policy)
    if fail:
        # T335 (A3): genuine acquisition failure with the binding intact.
        req = _PF.failing_acquisition_requirement(data)
        if policy is not SecEvidencePolicy.ENABLED:
            req = _PF.replace(req, policy=policy)
    return req


def _populated_result():
    return ValuationResult(
        model_name="ReverseDCF", status=SolverStatus.SOLVED, value_per_share=1.0,
        breakdown={
            "sec_evidence": {"qualified": True, "sec_enforced": True},
            "implied_fcf_cagr": 0.20, "implied_fcf_cagr_y1_to_yn": 0.20,
            "implied_fcf_cagr_ttm_to_yn": 0.21, "implied_fcf_cagr_anchors": _NESTED,
            "implied_revenue_cagr_bound": _BOUND, "implied_base_cagr_is_bound": True,
            "growth_band_verdict": "SOLVED_EXTREME_GROWTH",
            "implied_expectations": {
                "implied_revenue_cagr": 0.25, "implied_operating_margin": 0.30,
                "implied_operating_margin_status": "SOLVED",
                "implied_fcf_margin": 0.25, "implied_fcf_margin_status": "SOLVED",
                "implied_wacc": 0.09, "implied_wacc_status": "SOLVED",
                "implied_terminal_growth": 0.02,
                "implied_terminal_growth_status": "SOLVED",
            },
        })


def _run(data, profile, req, expected):
    orig = ReverseDCFModel.run
    ReverseDCFModel.run = lambda self, d, p, **kw: _populated_result()
    try:
        return ExpectationAnalyzer().implied_expectations(
            data, profile, sec_evidence=req, expected_ttm_value=expected,
            sec_request_context=_PF.context(req),
        )
    finally:
        ReverseDCFModel.run = orig


def test_refusal_clears_flat_and_nested_numerics_and_statuses(msft_data):
    profile = BusinessClassifier().classify(msft_data)
    imp = _run(msft_data, profile, _req(msft_data, fail=True), msft_data.ttm.revenue)
    assert imp.sec_evidence_verified is False
    for f in ("implied_fcf_cagr", "implied_fcf_cagr_y1_to_yn",
              "implied_fcf_cagr_ttm_to_yn", "implied_fcf_cagr_anchors",
              "implied_revenue_cagr", "implied_revenue_cagr_bound",
              "implied_operating_margin", "implied_fcf_margin",
              "implied_wacc", "implied_terminal_growth",
              "economic_plausibility_band", "solver_search_band"):
        assert getattr(imp, f) is None, f
    assert imp.implied_base_cagr_is_bound is None
    assert imp.growth_band_verdict is None
    for s in ("implied_operating_margin_status", "implied_fcf_margin_status",
              "implied_wacc_status", "implied_terminal_growth_status",
              "reverse_dcf_status", "final_status"):
        assert getattr(imp, s) == SEC_REFUSED_STATUS, s
        assert "SOLVED" not in str(getattr(imp, s))


def test_valid_evidence_does_not_alter_numerics_vs_legacy_baseline(msft_data):
    profile = BusinessClassifier().classify(msft_data)
    baseline = _run(msft_data, profile, None, None)
    imp = _run(msft_data, profile, _req(msft_data), msft_data.ttm.revenue)
    assert imp.sec_evidence_verified is True
    assert imp.implied_fcf_cagr == baseline.implied_fcf_cagr
    assert imp.implied_fcf_cagr_anchors == baseline.implied_fcf_cagr_anchors
    assert imp.implied_revenue_cagr_bound == baseline.implied_revenue_cagr_bound
    assert imp.implied_operating_margin_status == baseline.implied_operating_margin_status
    assert imp.implied_operating_margin_status != SEC_REFUSED_STATUS


def test_legacy_no_requirement_unchanged(msft_data):
    profile = BusinessClassifier().classify(msft_data)
    imp = _run(msft_data, profile, None, None)
    assert imp.sec_evidence_status == "LEGACY_NOT_ENFORCED_DIRECT_CALL"
    assert imp.sec_evidence_enforced is False
    assert imp.implied_fcf_cagr == 0.20
    assert imp.implied_fcf_cagr_anchors == _NESTED
    assert imp.implied_operating_margin_status != SEC_REFUSED_STATUS


def test_disabled_legacy_unchanged(msft_data):
    profile = BusinessClassifier().classify(msft_data)
    imp = _run(msft_data, profile,
               _req(msft_data, policy=SecEvidencePolicy.DISABLED), msft_data.ttm.revenue)
    assert imp.sec_evidence_status == "LEGACY_SEC_NOT_ENFORCED"
    assert imp.sec_evidence_enforced is False
    assert imp.implied_fcf_cagr == 0.20
    assert imp.implied_fcf_cagr_anchors == _NESTED


def test_refused_result_does_not_reuse_prior_populated_state(msft_data):
    profile = BusinessClassifier().classify(msft_data)
    good = _run(msft_data, profile, _req(msft_data), msft_data.ttm.revenue)
    bad = _run(msft_data, profile, _req(msft_data, fail=True), msft_data.ttm.revenue)
    assert good.implied_fcf_cagr == 0.20
    assert bad.implied_fcf_cagr is None
    assert bad.implied_fcf_cagr_anchors is None
    assert bad.implied_revenue_cagr_bound is None
    assert bad is not good


def test_fingerprint_is_documented_as_not_downstream_enforced():
    assert SEC_FINGERPRINT_ENFORCED_DOWNSTREAM is False
    assert "sec_evidence_requirement_fingerprint" in ImpliedExpectations.__annotations__
