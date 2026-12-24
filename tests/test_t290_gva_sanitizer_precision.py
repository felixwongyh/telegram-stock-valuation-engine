"""T290 — precise GVA key matching + mapping/deep-nesting sanitization."""

from __future__ import annotations

import json
from types import MappingProxyType

import pytest

from analysis import sec_artifact_signer as signer
from analysis.expectation import (
    ExpectationAnalyzer,
    _is_gva_key,
    _strip_gva,
    _suppress_refused_solver_meta,
)
from analysis.sec_evidence_acquisition import SecEvidenceAcquirer
from analysis.sec_evidence_gate import SecEvidencePolicy, SecEvidenceRequirement
from classification.classifier import BusinessClassifier
from config import SolverStatus
from models.base import ValuationResult
from models.reverse_dcf import ReverseDCFModel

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


def test_precise_gva_keys():
    for k in ("growth_value_attribution", "gva", "gva_attribution",
              "gva_total", "GVA-Total", "growthvalueattribution"):
        assert _is_gva_key(k) is True, k
    for k in ("gva_notes", "gvariance", "solver_version", "cancellation_ratio"):
        assert _is_gva_key(k) is False, k


def test_strip_preserves_unrelated_and_removes_nested():
    src = {"growth_value_attribution": {"total": 5}, "solver_version": "2.0",
           "gvariance": 1.0, "gva_notes": "x",
           "nested": {"gva": {"x": 1}, "keep": 2}, "lst": [{"gva": 3, "k": 4}]}
    out = _strip_gva(src)
    assert "growth_value_attribution" not in out
    assert out["solver_version"] == "2.0" and out["gvariance"] == 1.0
    assert out["gva_notes"] == "x"
    assert out["nested"] == {"keep": 2} and out["lst"] == [{"k": 4}]
    assert "growth_value_attribution" in src  # caller object unmodified


def test_mappingproxy_is_sanitized_to_plain_dict():
    mp = MappingProxyType({"gva_total": 9, "keep": 1})
    out = _strip_gva({"mp": mp})
    assert out == {"mp": {"keep": 1}}
    assert isinstance(out["mp"], dict)


def test_deep_nesting_beyond_24_is_sanitized():
    node = {"gva_total": 1}
    for _ in range(40):
        node = {"n": node}
    assert "gva_total" not in str(_strip_gva(node))


def test_cyclic_structure_is_safe():
    cyc = {"gva_total": 1}
    cyc["self"] = cyc
    out = _strip_gva(cyc)
    assert isinstance(out, dict) and "gva_total" not in out


def test_shared_reference_and_tuple_mix():
    shared = {"gva": 1, "keep": 2}
    out = _strip_gva({"a": shared, "b": shared, "t": (shared, "x")})
    assert out["a"] == {"keep": 2} and out["b"] == {"keep": 2}
    assert out["t"] == ({"keep": 2}, "x")


def test_unsupported_object_fails_safe():
    out = _strip_gva({"obj": object(), "keep": 1})
    assert out == {"obj": "<unsupported>", "keep": 1}
    assert _suppress_refused_solver_meta(object()) is None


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
    c = type("C", (), {"cik": CIK, "accession_number": ACC, "form": FORM,
                       "filed": FILED, "role": "current_ytd"})()
    comp = type("O", (), {})()
    comp.composition = type("M", (), {})()
    comp.composition.composition = type("N", (), {})()
    comp.composition.composition.value = float(data.ttm.revenue)
    comp.composition.composition.constituents = (c,)
    return SecEvidenceRequirement(policy=policy, composition_with_selection=comp,
                                  acquirer=SecEvidenceAcquirer(_fetch(fail)),
                                  fiscal_progression_ok=True)


def _result_with_meta():
    return ValuationResult(
        model_name="ReverseDCF", status=SolverStatus.SOLVED, value_per_share=1.0,
        breakdown={"sec_evidence": {"qualified": True},
                   "solver_meta": {"growth_value_attribution": {"total": 5},
                                   "solver_version": "2.0"}})


def _run(data, profile, req, result):
    orig = ReverseDCFModel.run
    ReverseDCFModel.run = lambda self, d, p, **kw: result
    try:
        return ExpectationAnalyzer().implied_expectations(
            data, profile, sec_evidence=req, expected_ttm_value=data.ttm.revenue)
    finally:
        ReverseDCFModel.run = orig


def test_refusal_sanitizes_both_imp_and_breakdown(msft_data):
    profile = BusinessClassifier().classify(msft_data)
    result = _result_with_meta()
    imp = _run(msft_data, profile, _req(msft_data, fail=True), result)
    assert imp.solver_meta == {"solver_version": "2.0"}
    assert result.breakdown["solver_meta"] == {"solver_version": "2.0"}


def test_valid_enabled_keeps_gva(msft_data):
    profile = BusinessClassifier().classify(msft_data)
    result = _result_with_meta()
    imp = _run(msft_data, profile, _req(msft_data), result)
    assert imp.sec_evidence_verified is True
    assert imp.solver_meta["growth_value_attribution"] == {"total": 5}
