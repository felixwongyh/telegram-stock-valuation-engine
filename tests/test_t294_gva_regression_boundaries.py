"""T294 — close the T293 GVA regression-test boundary gaps (test-only).

Distinguishes (a) GVA payload *removal* in sanitized metadata from (b) GVA
*renderability* by the Dashboard. These are different properties: a non-string
key such as ``b"gva"`` may survive sanitization but is dropped by
``_safe_mapping`` (exact-``str`` keys only) and is therefore never renderable.
"""

from __future__ import annotations

import json
from collections.abc import Mapping

import pytest

from analysis import sec_artifact_signer as signer
from analysis.expectation import (
    ExpectationAnalyzer,
    _is_gva_key,
    _strip_gva,
)
from analysis.sec_evidence_acquisition import SecEvidenceAcquirer
from analysis.sec_evidence_gate import SecEvidencePolicy, SecEvidenceRequirement
from classification.classifier import BusinessClassifier
from config import SolverStatus
from models.base import ValuationResult
from models.reverse_dcf import ReverseDCFModel
from reporting.dashboard import ValuationReportBuilder, _safe_mapping

GVA = {"total": 123456789.0, "nopat": 100000000.0, "da": 20000000.0}

CIK = "789019"
ACC = "0001193125-26-436133"
FORM = "10-Q"
FILED = "2026-10-28"
DOC = "msft.htm"
INST = "msft_htm.xml"


def _gva_keys(value, _seen=None):
    """Type-aware: returns the set of GVA string keys and non-str GVA keys."""
    if _seen is None:
        _seen = set()
    if id(value) in _seen:
        return set()
    seen = _seen | {id(value)}
    found = set()
    if isinstance(value, Mapping):
        for key, item in value.items():
            if type(key) is str and _is_gva_key(key):
                found.add(key)
            elif type(key) is not str and str(key).replace("'", "").endswith("gva"):
                found.add(key)  # non-string GVA-shaped key (metadata only)
            found |= _gva_keys(item, seen)
    elif isinstance(value, (list, tuple)):
        for item in value:
            found |= _gva_keys(item, seen)
    return found


def test_detector_is_type_aware_and_precise():
    assert _gva_keys({"growth_value_attribution": GVA}) == {"growth_value_attribution"}
    assert _gva_keys({"gva": GVA}) == {"gva"}
    # Unrelated diagnostics are not GVA.
    for k in ("gva_notes", "gvariance", "gva_status", "gva_debug"):
        assert _gva_keys({k: 1}) == set(), k
    # Non-string keys are reported separately, never stringified to a str alias.
    assert _gva_keys({b"gva": GVA}) == {b"gva"}
    # Nested and cyclic structures are safe.
    cyc = {"gva": GVA}
    cyc["self"] = cyc
    assert _gva_keys(cyc) == {"gva"}


def test_metadata_survival_vs_renderability_for_non_string_keys():
    meta = {b"gva": GVA, 1: {"gva": GVA}, None: "x", "keep": {"x": 1}}
    # Sanitizer: string-key GVA removed; non-string keys are non-GVA metadata.
    stripped = _strip_gva(meta)
    assert "gva" not in stripped
    assert stripped[b"gva"] == GVA
    assert _safe_mapping(stripped) == {"keep": {"x": 1}}  # non-str keys dropped
    # Renderer never sees a non-canonical key -> no GVA output.
    imp = _implied(solver_meta=stripped)
    text = ValuationReportBuilder._implied_section(imp)
    assert "增长价值归因" not in text


def test_canonical_key_still_gated_by_exact_sec_flags():
    meta = {"growth_value_attribution": GVA}
    assert "增长价值归因" in ValuationReportBuilder._implied_section(
        _implied(solver_meta=meta))
    for enforced, qualified in ((False, True), (True, False), ("True", True), (1, True)):
        text = ValuationReportBuilder._implied_section(
            _implied(solver_meta=meta, sec_evidence_enforced=enforced, qualified=qualified))
        assert "增长价值归因" not in text


# --- real ExpectationAnalyzer refusal path -------------------------------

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


def _implied(**overrides):
    from analysis.expectation import ImpliedExpectations

    values = dict(current_price=100.0, reverse_dcf_status="Solved", final_status="SOLVED",
                  qualified=True, diagnostic_only=False, sec_evidence_enforced=True,
                  sec_evidence_status="SEC_EVIDENCE_QUALIFIED", sec_evidence_verified=True,
                  implied_revenue_cagr=0.25, solver_meta=None)
    values.update(overrides)
    return ImpliedExpectations(**values)


def test_real_refusal_path_depth_beyond_256_sanitizes_both_outputs(msft_data):
    profile = BusinessClassifier().classify(msft_data)
    deep = {"gva": GVA}
    for _ in range(300):
        deep = {"n": deep}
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
    assert _gva_keys(imp.solver_meta) == set()
    assert _gva_keys(result.breakdown["solver_meta"]) == set()
    # Both outputs exist, are independently GVA-free, and agree in content.
    # Do NOT require object identity: a future safe deep-copy must still pass.
    assert imp.solver_meta is not None
    assert result.breakdown["solver_meta"] is not None
    assert imp.solver_meta == result.breakdown["solver_meta"]
    # Original caller-owned structure is unchanged.
    probe = deep
    for _ in range(300):
        probe = probe["n"]
    assert probe == {"gva": GVA}
