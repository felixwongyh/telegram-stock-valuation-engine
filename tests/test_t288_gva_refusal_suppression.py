"""T288 — GVA must not survive an enabled SEC refusal at either boundary."""

from __future__ import annotations


import pytest

from analysis import sec_artifact_signer as signer
from analysis.expectation import ExpectationAnalyzer, ImpliedExpectations
from analysis.sec_evidence_gate import SecEvidencePolicy
from classification.classifier import BusinessClassifier
from config import SolverStatus
from models.base import ValuationResult
from models.reverse_dcf import ReverseDCFModel
from reporting.dashboard import ValuationReportBuilder

import tests.test_t286_refusal_suppression as T286

GVA = {
    "total": 123456789.0,
    "nopat": 100000000.0,
    "da": 20000000.0,
    "capex": -15000000.0,
    "nwc": -5000000.0,
    "terminal": 23456789.0,
    "cancellation_ratio": 1.4,
    "g_lo": 0.02,
    "g_hi": 0.12,
}


@pytest.fixture(autouse=True)
def _fresh_signer():
    signer.rotate_signer()
    yield
    signer.rotate_signer()


def _result_with_meta(solver_meta):
    return ValuationResult(
        model_name="ReverseDCF", status=SolverStatus.SOLVED, value_per_share=1.0,
        breakdown={
            "solver_meta": solver_meta,
            "implied_expectations": {
                "implied_revenue_cagr": 0.25,
                "implied_operating_margin": 0.30,
                "implied_operating_margin_status": "SOLVED",
                "implied_fcf_margin": 0.25,
                "implied_fcf_margin_status": "SOLVED",
                "implied_wacc": 0.09,
                "implied_wacc_status": "SOLVED",
                "implied_terminal_growth": 0.02,
                "implied_terminal_growth_status": "SOLVED",
            },
        },
    )


def _run(data, profile, req, result):
    original = ReverseDCFModel.run
    ReverseDCFModel.run = lambda self, d, p, **kw: result
    try:
        return ExpectationAnalyzer().implied_expectations(
            data, profile, sec_evidence=req,
            expected_ttm_value=data.ttm.revenue,
            sec_request_context=T286._PF.context(req),
        )
    finally:
        ReverseDCFModel.run = original


def _contains_gva_key(value) -> bool:
    if isinstance(value, dict):
        for key, item in value.items():
            normalized = "".join(
                ch for ch in str(key).casefold() if ch.isalnum()
            )
            if "growthvalueattribution" in normalized or normalized.startswith("gva"):
                return True
            if _contains_gva_key(item):
                return True
    elif isinstance(value, (list, tuple)):
        return any(_contains_gva_key(item) for item in value)
    return False


def test_enabled_refusal_strips_gva_and_preserves_other_diagnostics(msft_data):
    profile = BusinessClassifier().classify(msft_data)
    meta = {
        "solver_method": "brentq",
        "growth_value_attribution": GVA,
        "gva_alias": GVA,
        "diagnostics": {"growth_value_attribution": GVA, "note": "keep"},
        "other": {"x": 1},
    }
    result = _result_with_meta(meta)
    imp = _run(msft_data, profile, T286._req(msft_data, fail=True), result)
    assert imp.sec_evidence_enforced is False
    assert imp.sec_evidence_verified is False
    assert not _contains_gva_key(imp.solver_meta)
    assert imp.solver_meta["solver_method"] == "brentq"
    assert imp.solver_meta["other"] == {"x": 1}
    assert imp.solver_meta["diagnostics"]["note"] == "keep"
    assert not _contains_gva_key(result.breakdown["solver_meta"])


def test_enabled_refusal_missing_or_malformed_solver_meta_is_safe(msft_data):
    profile = BusinessClassifier().classify(msft_data)
    for meta in (None, "not-a-mapping", [GVA], object()):
        result = _result_with_meta(meta)
        imp = _run(msft_data, profile, T286._req(msft_data, fail=True), result)
        assert imp.solver_meta is None


def test_valid_enabled_evidence_retains_gva(msft_data):
    profile = BusinessClassifier().classify(msft_data)
    result = _result_with_meta({
        "solver_method": "brentq",
        "growth_value_attribution": GVA,
    })
    imp = _run(msft_data, profile, T286._req(msft_data), result)
    assert imp.sec_evidence_verified is True
    assert imp.sec_evidence_enforced is True
    assert imp.solver_meta["growth_value_attribution"] == GVA
    assert imp.solver_meta["solver_method"] == "brentq"


def test_legacy_no_requirement_retains_gva_data(msft_data):
    profile = BusinessClassifier().classify(msft_data)
    result = _result_with_meta({"growth_value_attribution": GVA})
    imp = _run(msft_data, profile, None, result)
    assert imp.sec_evidence_enforced is False
    assert imp.sec_evidence_status == "LEGACY_NOT_ENFORCED_DIRECT_CALL"
    assert imp.solver_meta["growth_value_attribution"] == GVA


def test_disabled_legacy_retains_gva_data(msft_data):
    profile = BusinessClassifier().classify(msft_data)
    result = _result_with_meta({"growth_value_attribution": GVA})
    imp = _run(
        msft_data, profile,
        T286._req(msft_data, policy=SecEvidencePolicy.DISABLED), result,
    )
    assert imp.sec_evidence_enforced is False
    assert imp.sec_evidence_status == "LEGACY_SEC_NOT_ENFORCED"
    assert imp.solver_meta["growth_value_attribution"] == GVA


def _implied(**overrides):
    values = dict(
        current_price=100.0,
        reverse_dcf_status="Solved",
        final_status="SOLVED",
        qualified=True,
        diagnostic_only=False,
        sec_evidence_enforced=True,
        sec_evidence_status="SEC_EVIDENCE_QUALIFIED",
        sec_evidence_verified=True,
        implied_fcf_cagr=0.20,
        implied_fcf_cagr_y1_to_yn=0.20,
        implied_fcf_cagr_ttm_to_yn=0.21,
        implied_fcf_cagr_anchors={"y1_to_yn": {"start": 0.2, "end": 0.3}},
        implied_revenue_cagr=0.25,
        implied_base_cagr_is_bound=False,
        implied_operating_margin=0.30,
        implied_operating_margin_status="Solved",
        implied_fcf_margin=0.25,
        implied_fcf_margin_status="Solved",
        implied_wacc=0.09,
        implied_wacc_status="Solved",
        implied_terminal_growth=0.02,
        implied_terminal_growth_status="Solved",
        solver_meta={
            "solver_method": "brentq",
            "growth_value_attribution": GVA,
            "other": {"x": 1},
        },
    )
    values.update(overrides)
    return ImpliedExpectations(**values)


def _render(imp):
    return ValuationReportBuilder._implied_section(imp)


def test_dashboard_valid_enabled_renders_gva():
    text = _render(_implied())
    assert "增长价值归因" in text
    assert "合计" in text
    assert "solver_method" not in text


def test_dashboard_refused_forged_gva_renders_no_gva():
    text = _render(_implied(
        qualified=False, diagnostic_only=True,
        sec_evidence_enforced=False,
        sec_evidence_status="SEC_EVIDENCE_REJECTED",
    ))
    assert "增长价值归因" not in text
    assert "合计" not in text
    assert "未资格化诊断值" in text


def test_dashboard_unqualified_but_enforced_gva_is_suppressed():
    text = _render(_implied(qualified=False, diagnostic_only=True))
    assert "增长价值归因" not in text
    assert "未资格化诊断值" in text


def test_dashboard_malformed_solver_meta_is_safe():
    text = _render(_implied(solver_meta="malformed"))
    assert "增长价值归因" not in text
    assert "当前价格" in text


def test_dashboard_legacy_is_labelled_and_has_no_gva():
    text = _render(_implied(
        sec_evidence_enforced=False,
        sec_evidence_status="LEGACY_NOT_ENFORCED_DIRECT_CALL",
    ))
    assert "SEC 证据未强制" in text
    assert "增长价值归因" not in text


def test_dashboard_disabled_legacy_is_labelled_and_has_no_gva():
    text = _render(_implied(
        sec_evidence_enforced=False,
        sec_evidence_status="LEGACY_SEC_NOT_ENFORCED",
    ))
    assert "SEC 证据未强制" in text
    assert "增长价值归因" not in text


def test_dashboard_nested_alias_cannot_render_gva():
    text = _render(_implied(solver_meta={
        "diagnostics": {"growth_value_attribution": GVA},
        "gva": GVA,
        "other": {"x": 1},
    }))
    assert "增长价值归因" not in text
    assert "当前价格" in text
