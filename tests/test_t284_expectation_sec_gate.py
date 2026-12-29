"""T284 — ExpectationAnalyzer must not trust model-reported SEC flags.

The authoritative SEC status must come from an independent re-evaluation of the
requirement, never from a model result's ``breakdown["sec_evidence"]``.
"""

from __future__ import annotations

import copy
import json

import pytest

from analysis import sec_artifact_signer as signer
from analysis.expectation import ExpectationAnalyzer
from analysis.sec_evidence_acquisition import SecEvidenceAcquirer
from analysis.sec_evidence_gate import SecEvidencePolicy, SecEvidenceRequirement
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


@pytest.fixture(autouse=True)
def _fresh_signer():
    signer.rotate_signer()
    yield
    signer.rotate_signer()


def _fetch(fail=False):
    def fetch(url):
        if fail:
            raise RuntimeError("network failure")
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
    return fetch


def _req(data, *, fail=False, policy=SecEvidencePolicy.ENABLED):
    c = type("C", (), {"cik": CIK, "accession_number": ACC, "form": FORM,
                       "filed": FILED, "role": "current_ytd"})()
    comp = type("O", (), {})()
    comp.composition = type("M", (), {})()
    comp.composition.composition = type("N", (), {})()
    comp.composition.composition.value = float(data.ttm.revenue)
    comp.composition.composition.constituents = (c,)
    return SecEvidenceRequirement(
        policy=policy, composition_with_selection=comp,
        acquirer=SecEvidenceAcquirer(_fetch(fail)), fiscal_progression_ok=True)


def _profile(data):
    return BusinessClassifier().classify(data)


def test_forged_qualified_flags_with_refused_requirement_are_rejected(msft_data):
    profile = _profile(msft_data)
    forged = ValuationResult(
        model_name="ReverseDCF", status=SolverStatus.SOLVED, value_per_share=1.0,
        breakdown={"sec_evidence": {"sec_enforced": True, "qualified": True,
                                    "status": "SEC_EVIDENCE_QUALIFIED",
                                    "process_local_attestation": True}})
    original = ReverseDCFModel.run
    ReverseDCFModel.run = lambda self, d, p, **kw: forged
    try:
        imp = ExpectationAnalyzer().implied_expectations(
            msft_data, profile, sec_evidence=_req(msft_data, fail=True),
            expected_ttm_value=msft_data.ttm.revenue)
    finally:
        ReverseDCFModel.run = original
    assert imp.sec_evidence_verified is False
    assert imp.sec_evidence_enforced is False
    assert imp.sec_evidence_status != "SEC_EVIDENCE_QUALIFIED"
    assert imp.implied_revenue_cagr is None
    assert imp.implied_operating_margin is None
    assert imp.implied_wacc is None


def test_selection_less_legacy_requirement_is_independently_refused(msft_data):
    # T333: ExpectationAnalyzer must independently refuse a selection-less /
    # date-less legacy requirement (never trust the model or a caller fiscal flag).
    profile = _profile(msft_data)
    imp = ExpectationAnalyzer().implied_expectations(
        msft_data, profile, sec_evidence=_req(msft_data),
        expected_ttm_value=msft_data.ttm.revenue)
    assert imp.sec_evidence_verified is False
    assert imp.sec_evidence_enforced is False
    assert imp.sec_evidence_status != "SEC_EVIDENCE_QUALIFIED"
    assert imp.implied_revenue_cagr is None
    assert imp.implied_operating_margin is None
    assert imp.implied_wacc is None
    assert imp.sec_evidence_requirement_fingerprint


def test_legacy_direct_call_is_labelled_not_verified(msft_data):
    profile = _profile(msft_data)
    imp = ExpectationAnalyzer().implied_expectations(msft_data, profile)
    assert imp.sec_evidence_verified is False
    assert imp.sec_evidence_enforced is False
    assert imp.sec_evidence_status == "LEGACY_NOT_ENFORCED_DIRECT_CALL"


def test_explicit_disabled_policy_is_labelled_legacy(msft_data):
    profile = _profile(msft_data)
    imp = ExpectationAnalyzer().implied_expectations(
        msft_data, profile, sec_evidence=_req(msft_data, policy=SecEvidencePolicy.DISABLED),
        expected_ttm_value=msft_data.ttm.revenue)
    assert imp.sec_evidence_verified is False
    assert imp.sec_evidence_status == "LEGACY_SEC_NOT_ENFORCED"


def test_fingerprint_deterministic_and_deepcopy_equal(msft_data):
    profile = _profile(msft_data)
    req = _req(msft_data)
    a = ExpectationAnalyzer().implied_expectations(
        msft_data, profile, sec_evidence=req, expected_ttm_value=msft_data.ttm.revenue)
    b = ExpectationAnalyzer().implied_expectations(
        msft_data, profile, sec_evidence=copy.deepcopy(req),
        expected_ttm_value=msft_data.ttm.revenue)
    assert a.sec_evidence_requirement_fingerprint == b.sec_evidence_requirement_fingerprint
    c = _req(msft_data, fail=True)
    d = ExpectationAnalyzer().implied_expectations(
        msft_data, profile, sec_evidence=c, expected_ttm_value=msft_data.ttm.revenue)
    assert d.sec_evidence_requirement_fingerprint != a.sec_evidence_requirement_fingerprint


def test_gap_analysis_refuses_selection_less_legacy_requirement(msft_data):
    # T333: gap analysis propagates the hardened refusal and emits no numeric
    # implied expectation.
    profile = _profile(msft_data)
    imp, gap = ExpectationAnalyzer().gap_analysis(
        msft_data, profile, sec_evidence=_req(msft_data),
        expected_ttm_value=msft_data.ttm.revenue)
    assert imp.sec_evidence_verified is False
    assert imp.implied_revenue_cagr is None


def test_genuine_production_requirement_is_independently_verified(msft_data):
    # T335 (A2): restore the positive control — a valid, correctly bound
    # production requirement is independently verified, and normal numeric
    # implied behavior is preserved (not blanked as on refusal).
    profile = _profile(msft_data)
    req = _PF.production_requirement(msft_data)
    imp = ExpectationAnalyzer().implied_expectations(
        msft_data, profile, sec_evidence=req,
        expected_ttm_value=msft_data.ttm.revenue,
        sec_request_context=_PF.context(req),
    )
    assert imp.sec_evidence_verified is True
    assert imp.sec_evidence_enforced is True
    assert imp.sec_evidence_status == "SEC_EVIDENCE_QUALIFIED"
    assert imp.sec_evidence_requirement_fingerprint
    assert imp.implied_operating_margin is not None
    assert imp.implied_wacc is not None


def test_gap_analysis_forwards_expected_ttm(msft_data):
    # T335 (A2): the valid expected-TTM path forwards the expected TTM and keeps
    # numeric behavior; the matching expected TTM verifies.
    profile = _profile(msft_data)
    req = _PF.production_requirement(msft_data)
    imp, gap = ExpectationAnalyzer().gap_analysis(
        msft_data, profile, sec_evidence=req,
        expected_ttm_value=msft_data.ttm.revenue,
        sec_request_context=_PF.context(req),
    )
    assert imp.sec_evidence_verified is True
    assert imp.implied_operating_margin is not None
    assert gap is not None


def test_gap_analysis_forwarded_expected_ttm_is_enforced(msft_data):
    # T335 (A2): prove the forwarded expected TTM actually reaches the
    # independent Gate — a deliberately conflicting expected TTM refuses.
    profile = _profile(msft_data)
    req = _PF.production_requirement(msft_data)
    imp, _gap = ExpectationAnalyzer().gap_analysis(
        msft_data, profile, sec_evidence=req,
        expected_ttm_value=msft_data.ttm.revenue * 1.01,
        sec_request_context=_PF.context(req),
    )
    assert imp.sec_evidence_verified is False
    assert imp.sec_evidence_status != "SEC_EVIDENCE_QUALIFIED"
    assert imp.implied_operating_margin is None
    assert imp.implied_wacc is None
