"""T296 — regression-lock the sanitizer depth limit (test-only).

Closes the two T295 LOW findings: the depth-300 test could not detect removal of
the 256-level limit, and T294 coupled to object identity. This test exercises a
depth-1200 structure through the real ExpectationAnalyzer refusal path. With the
bounded limit, the sanitizer returns a dict carrying the deterministic marker
(recursion stops at ~257). If the limit is removed or raised past Python's
recursion limit, ``_strip_gva`` raises ``RecursionError`` and
``_suppress_refused_solver_meta`` falls back to ``None`` — so asserting the
marker-bearing dict distinguishes bounded protection from unlimited traversal.
"""

from __future__ import annotations

import json

import pytest

from analysis import sec_artifact_signer as signer
from analysis import expectation as expectation_mod
from analysis.expectation import (
    ExpectationAnalyzer,
    _is_gva_key,
    _suppress_refused_solver_meta,
)
from analysis.sec_evidence_acquisition import SecEvidenceAcquirer
from analysis.sec_evidence_gate import SecEvidencePolicy, SecEvidenceRequirement
from classification.classifier import BusinessClassifier
from config import SolverStatus
from models.base import ValuationResult
from models.reverse_dcf import ReverseDCFModel

GVA = {"total": 123456789.0, "nopat": 100000000.0}

CIK = "789019"
ACC = "0001193125-26-436133"
FORM = "10-Q"
FILED = "2026-10-28"
DOC = "msft.htm"
INST = "msft_htm.xml"


def _has_gva(value, _seen=None) -> bool:
    if _seen is None:
        _seen = set()
    if id(value) in _seen:
        return False
    seen = _seen | {id(value)}
    if isinstance(value, dict):
        for key, item in value.items():
            if type(key) is str and _is_gva_key(key):
                return True
            if _has_gva(item, seen):
                return True
    elif isinstance(value, (list, tuple)):
        return any(_has_gva(item, seen) for item in value)
    return False


def _deep(depth: int):
    node = {"gva": GVA}
    for _ in range(depth):
        node = {"n": node}
    return node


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


def _req(data, fail=False):
    c = type("C", (), {"cik": CIK, "accession_number": ACC, "form": FORM,
                       "filed": FILED, "role": "current_ytd"})()
    comp = type("O", (), {})()
    comp.composition = type("M", (), {})()
    comp.composition.composition = type("N", (), {})()
    comp.composition.composition.value = float(data.ttm.revenue)
    comp.composition.composition.constituents = (c,)
    return SecEvidenceRequirement(policy=SecEvidencePolicy.ENABLED,
                                  composition_with_selection=comp,
                                  acquirer=SecEvidenceAcquirer(_fetch(fail)),
                                  fiscal_progression_ok=True)


def test_depth_1200_real_refusal_path_is_bounded_and_gva_free(msft_data):
    profile = BusinessClassifier().classify(msft_data)
    deep = _deep(1200)
    result = ValuationResult(model_name="ReverseDCF", status=SolverStatus.SOLVED,
                             value_per_share=1.0,
                             breakdown={"sec_evidence": {"qualified": True},
                                        "solver_meta": deep})
    orig = ReverseDCFModel.run
    ReverseDCFModel.run = lambda self, d, p, **kw: result
    try:
        imp = ExpectationAnalyzer().implied_expectations(
            msft_data, profile, sec_evidence=_req(msft_data, fail=True),
            expected_ttm_value=msft_data.ttm.revenue)
    finally:
        ReverseDCFModel.run = orig

    assert imp.sec_evidence_verified is False
    # No GVA on either output, no RecursionError escaped (we got here).
    assert _has_gva(imp.solver_meta) is False
    assert _has_gva(result.breakdown["solver_meta"]) is False
    # Bounded protection: a marker-bearing dict, not a RecursionError fallback
    # to None. This is what fails if the 256-level limit is removed/raised.
    assert isinstance(imp.solver_meta, dict)
    assert "<unsupported>" in str(imp.solver_meta)
    assert imp.solver_meta == result.breakdown["solver_meta"]
    # Original caller-owned structure is unchanged.
    probe = deep
    for _ in range(1200):
        probe = probe["n"]
    assert probe == {"gva": GVA}


def test_removing_depth_limit_changes_outcome_to_recursion_fallback(monkeypatch):
    """Controlled in-memory substitution: unlimited traversal is NOT the marker
    path, so the marker assertion above is sensitive to limit removal."""
    deep = _deep(1200)
    bounded = _suppress_refused_solver_meta(deep)
    assert isinstance(bounded, dict) and "<unsupported>" in str(bounded)
    monkeypatch.setattr(expectation_mod, "_MAX_SANITIZE_DEPTH", 10**9)
    unbounded = _suppress_refused_solver_meta(deep)
    assert unbounded is None  # RecursionError caught -> fail-closed None
    assert bounded != unbounded
