"""T279 — actual Pipeline regression tests for the T278 HIGH bypasses."""

from __future__ import annotations

import asyncio
import copy
import dataclasses
import json
from types import SimpleNamespace

import pytest

from analysis import sec_artifact_signer as signer
import analysis.ttm_production_identity as ttm_ident
from analysis.sec_evidence_acquisition import SecEvidenceAcquirer
from analysis.sec_evidence_gate import SecEvidencePolicy
from analysis.model_agreement import ModelAgreementAnalyzer
from classification.classifier import BusinessClassifier
from config import SolverStatus
from models.base import ValuationResult
from models.reverse_dcf import ReverseDCFModel
from reporting.dashboard import ValuationReportBuilder
from telegram_bot.telegram_bot import ValuationPipeline

import tests._t333s_production_fixture as _PF

CIK = "789019"
ACC = "0001193125-26-436133"
FORM = "10-Q"
FILED = "2026-10-28"
DOC = "msft-20260930.htm"
INST = "msft-20260930_htm.xml"


@pytest.fixture(autouse=True)
def _fresh_signer():
    signer.rotate_signer()
    yield
    signer.rotate_signer()


def _fetch(*, fail=None):
    def fetch(url):
        if fail and fail in url:
            raise RuntimeError("network failure")
        if url.endswith(f"CIK{CIK.zfill(10)}.json"):
            return json.dumps({"cik": CIK, "filings": {"recent": {
                "accessionNumber": [ACC], "form": [FORM], "filingDate": [FILED],
                "primaryDocument": [DOC]}}}).encode()
        if url.endswith("index.json"):
            return json.dumps({"directory": {"item": [{"name": INST, "type": "EX-101.INS"}]}}).encode()
        if url.endswith(DOC):
            return b"<html>primary</html>"
        if url.endswith(INST):
            return b"<xbrl>instance</xbrl>"
        raise RuntimeError("404")
    return fetch


def _comp(value):
    c = SimpleNamespace(cik=CIK, accession_number=ACC, form=FORM, role="current_ytd")
    return SimpleNamespace(composition=SimpleNamespace(composition=SimpleNamespace(
        value=float(value), constituents=(c,))))


def _req(data, *, fail=None, value=None, fiscal=True):
    # T333: production baseline must be a real exact-calendar requirement with
    # FY/CUR/PY selections + MAC-bound capability; a bare composition is refused.
    req = _PF.production_requirement(data)
    if fiscal is False:
        req = _PF.replace(req, fiscal_progression_ok=False)
    if value is not None:
        comp = req.composition_with_selection.composition.composition
        new_cws = SimpleNamespace(
            composition=SimpleNamespace(composition=dataclasses.replace(comp, value=float(value))),
            selections=req.composition_with_selection.selections,
            mode=getattr(req.composition_with_selection, "mode", None),
        )
        req = _PF.replace(req, composition_with_selection=new_cws)
    if fail:
        req = _PF.replace(req, acquirer=SecEvidenceAcquirer(_fetch(fail=fail)))
    return req


def _actual(data, req, ctx=None):
    return ReverseDCFModel().calculate(
        data, BusinessClassifier().classify(data), sec_evidence=req,
        sec_request_context=_PF.context(req) if ctx is None else ctx,
    )


def _forged(data, value=None):
    return ValuationResult(
        model_name="ReverseDCF",
        status=SolverStatus.SOLVED,
        value_per_share=data.market.current_price if value is None else value,
        breakdown={"sec_evidence": {
            "sec_enforced": True, "status": "SEC_EVIDENCE_QUALIFIED",
            "qualified": True, "refusal": "",
            "process_local_attestation": True,
            "sec_origin_authenticated": False,
            "companyfacts_authenticated": False,
        }},
    )


class _FakeYF:
    def __init__(self, data):
        self._data = data

    async def get_financial_data(self, ticker):
        return self._data


class _FakeClassifier:
    def __init__(self, mutate=None):
        self._mutate = mutate

    def classify(self, data):
        profile = BusinessClassifier().classify(data)
        if self._mutate is not None:
            self._mutate(profile)
        return profile


class _FakeRouter:
    def __init__(self, results, mutate=None):
        self.results = results
        self._mutate = mutate

    def run_all(self, data, profile, **kwargs):
        if self._mutate is not None:
            self._mutate(data, profile, kwargs)
        return self.results


@pytest.fixture
def seams(monkeypatch, msft_data):
    import data as data_pkg
    import classification.ml_classifier as cls_mod
    import models.router as router_mod

    captured = {}

    def fake_report(*args, **kwargs):
        captured["args"] = args
        captured["kwargs"] = kwargs
        return "REPORT"

    monkeypatch.setattr(ValuationReportBuilder, "build_report", staticmethod(fake_report))
    return captured, data_pkg, cls_mod, router_mod


def _run(monkeypatch, msft_data, seams, *, requirement, results,
         classifier_mutate=None, router_mutate=None):
    captured, data_pkg, cls_mod, router_mod = seams
    import analysis.production_sec_evidence as sec_mod

    monkeypatch.setattr(
        sec_mod, "build_production_sec_evidence_requirement",
        lambda *a, **k: SimpleNamespace(requirement=requirement),
    )
    # Bind the pipeline's freshly-created issuance context to the requirement's
    # own context so a genuine production capability verifies across the run.
    _ctx = _PF.context(requirement)
    if _ctx is not None:
        monkeypatch.setattr(
            ttm_ident, "new_production_issuance_context", lambda **k: _ctx
        )
    working_data = copy.deepcopy(msft_data)
    monkeypatch.setattr(data_pkg, "YahooFinanceProvider", lambda: _FakeYF(working_data))
    monkeypatch.setattr(
        cls_mod, "MLHybridClassifier", lambda: _FakeClassifier(classifier_mutate)
    )
    monkeypatch.setattr(
        router_mod, "ModelRouter", lambda: _FakeRouter(results, router_mutate)
    )
    monkeypatch.delenv("UVE_SEC_EVIDENCE_ENFORCEMENT", raising=False)
    monkeypatch.delenv("UVE_ALLOW_LEGACY_SEC_EVIDENCE", raising=False)
    text = asyncio.run(ValuationPipeline.run("MSFT", skip_monte_carlo=True))
    return text, captured


def test_canonical_valid_numeric_is_rendered(monkeypatch, msft_data, seams):
    req = _req(msft_data)
    text, captured = _run(
        monkeypatch, msft_data, seams,
        requirement=req, results={"ReverseDCF": _actual(msft_data, req)},
    )
    assert "REPORT" in text
    assert captured["args"][2]["ReverseDCF"].value_per_share == pytest.approx(
        msft_data.market.current_price
    )


def test_canonical_failing_sec_is_refused(monkeypatch, msft_data, seams):
    # T335 (A3): genuine acquisition failure with the capability binding intact.
    req = _PF.failing_acquisition_requirement(msft_data)
    text, captured = _run(
        monkeypatch, msft_data, seams,
        requirement=req, results={"ReverseDCF": _forged(msft_data)},
    )
    assert "SEC EVIDENCE REFUSAL" in text
    assert "SEC_EVIDENCE_REJECTED" in text
    assert "REPORT" not in text


def test_acquirer_binding_mismatch_is_refused(monkeypatch, msft_data, seams):
    # T335 (A3): swapped acquirer without re-signing = binding mismatch.
    req = _PF.acquirer_replaced_requirement(msft_data)
    text, _captured = _run(
        monkeypatch, msft_data, seams,
        requirement=req, results={"ReverseDCF": _forged(msft_data)},
    )
    assert "SEC EVIDENCE REFUSAL" in text
    assert "TTM_ACQUIRER_MISMATCH" in text
    assert "REPORT" not in text


def test_alias_numeric_forged_is_refused(monkeypatch, msft_data, seams):
    req = _req(msft_data)
    text, captured = _run(
        monkeypatch, msft_data, seams,
        requirement=req, results={"ReverseDCF_alt": _forged(msft_data)},
    )
    assert "SEC_REVERSE_DCF_ALIAS" in text or "SEC_RESULT_IDENTITY_AMBIGUOUS" in text
    assert "REPORT" not in text


def test_alias_internally_identified_reverse_dcf_is_refused(monkeypatch, msft_data, seams):
    req = _req(msft_data)
    text, captured = _run(
        monkeypatch, msft_data, seams,
        requirement=req, results={"ReverseDCF_alt": _actual(msft_data, req)},
    )
    assert "SEC_REVERSE_DCF_ALIAS" in text
    assert "REPORT" not in text


def test_multiple_reverse_dcf_aliases_are_refused(monkeypatch, msft_data, seams):
    req = _req(msft_data)
    result = _actual(msft_data, req)
    text, captured = _run(
        monkeypatch, msft_data, seams,
        requirement=req, results={"A": result, "B": result},
    )
    assert "SEC_REVERSE_DCF_DUPLICATE" in text or "SEC_REVERSE_DCF_ALIAS" in text
    assert "REPORT" not in text


def test_alias_plus_canonical_conflicting_is_refused(monkeypatch, msft_data, seams):
    req = _req(msft_data)
    good = _actual(msft_data, req)
    bad = _forged(msft_data, value=12345.0)
    text, captured = _run(
        monkeypatch, msft_data, seams,
        requirement=req, results={"ReverseDCF": good, "ReverseDCF_alt": bad},
    )
    assert (
        "SEC_REVERSE_DCF_DUPLICATE" in text
        or "SEC_REVERSE_DCF_ALIAS" in text
        or "SEC_RESULT_IDENTITY_AMBIGUOUS" in text
    )
    assert "REPORT" not in text


def test_unknown_key_ambiguous_identity_is_refused(monkeypatch, msft_data, seams):
    req = _req(msft_data)
    text, captured = _run(
        monkeypatch, msft_data, seams,
        requirement=req, results={"TotallyUnknown": _forged(msft_data)},
    )
    assert "SEC_RESULT_IDENTITY_AMBIGUOUS" in text
    assert "REPORT" not in text


def test_normal_unrelated_model_result_is_supported(monkeypatch, msft_data, seams):
    req = _req(msft_data)
    dcf = ValuationResult(
        model_name="DCF", status=SolverStatus.SOLVED, value_per_share=400.0
    )
    text, captured = _run(
        monkeypatch, msft_data, seams,
        requirement=req, results={"DCF": dcf},
    )
    assert "REPORT" in text


def _remove_rd(profile):
    profile.applicable_models = [
        m for m in (profile.applicable_models or []) if m != "ReverseDCF"
    ]


def test_profile_inapplicable_numeric_is_refused(monkeypatch, msft_data, seams):
    req = _req(msft_data)
    text, captured = _run(
        monkeypatch, msft_data, seams,
        requirement=req, results={"ReverseDCF": _actual(msft_data, req)},
        classifier_mutate=_remove_rd,
    )
    assert "SEC_REVERSE_DCF_NOT_APPLICABLE" in text
    assert "REPORT" not in text


def test_profile_inapplicable_alias_is_refused(monkeypatch, msft_data, seams):
    req = _req(msft_data)
    text, captured = _run(
        monkeypatch, msft_data, seams,
        requirement=req, results={"ReverseDCF_alt": _forged(msft_data)},
        classifier_mutate=_remove_rd,
    )
    assert "SEC_REVERSE_DCF_ALIAS" in text or "SEC_RESULT_IDENTITY_AMBIGUOUS" in text
    assert "REPORT" not in text


def test_profile_applicable_missing_reverse_dcf_still_reports(monkeypatch, msft_data, seams):
    req = _req(msft_data)
    text, captured = _run(
        monkeypatch, msft_data, seams,
        requirement=req, results={"DCF": ValuationResult(
            model_name="DCF", status=SolverStatus.SOLVED, value_per_share=400.0
        )},
    )
    assert "REPORT" in text


def test_profile_mutation_during_router_is_refused(monkeypatch, msft_data, seams):
    req = _req(msft_data)
    def mutate_profile(data, profile, kwargs):
        profile.applicable_models = [
            m for m in (profile.applicable_models or []) if m != "ReverseDCF"
        ]
    text, captured = _run(
        monkeypatch, msft_data, seams,
        requirement=req, results={"ReverseDCF": _actual(msft_data, req)},
        router_mutate=mutate_profile,
    )
    assert "SEC_PROFILE_MUTATED" in text
    assert "REPORT" not in text


def test_invalid_requirement_mutated_valid_by_router_is_refused(monkeypatch, msft_data, seams):
    req = _req(msft_data, value=0.0)
    def mutate(data, profile, kwargs):
        kwargs["sec_evidence"].composition_with_selection.composition.composition.value = data.ttm.revenue
    text, captured = _run(
        monkeypatch, msft_data, seams,
        requirement=req, results={"ReverseDCF": _forged(msft_data)},
        router_mutate=mutate,
    )
    assert "SEC EVIDENCE REFUSAL" in text
    assert "REPORT" not in text


def test_model_mutating_valid_composition_is_refused(monkeypatch, msft_data, seams):
    req = _req(msft_data)
    def mutate(data, profile, kwargs):
        # composition is a frozen dataclass; a determined model mutates via
        # object.__setattr__ so the requirement-state fingerprint guard is exercised.
        object.__setattr__(
            kwargs["sec_evidence"].composition_with_selection.composition.composition,
            "value", 0.0,
        )
    text, captured = _run(
        monkeypatch, msft_data, seams,
        requirement=req, results={"ReverseDCF": _actual(msft_data, req)},
        router_mutate=mutate,
    )
    assert "SEC_EVIDENCE_REQUIREMENT_MUTATED" in text
    assert "REPORT" not in text


def test_model_replacing_acquirer_is_refused(monkeypatch, msft_data, seams):
    req = _req(msft_data)
    def mutate(data, profile, kwargs):
        object.__setattr__(kwargs["sec_evidence"], "acquirer", object())
    text, captured = _run(
        monkeypatch, msft_data, seams,
        requirement=req, results={"ReverseDCF": _actual(msft_data, req)},
        router_mutate=mutate,
    )
    assert "SEC_EVIDENCE_REQUIREMENT_MUTATED" in text
    assert "REPORT" not in text


def test_model_mutating_acquirer_base_is_refused(monkeypatch, msft_data, seams):
    req = _req(msft_data)
    def mutate(data, profile, kwargs):
        object.__setattr__(kwargs["sec_evidence"].acquirer, "_base", object())
    text, captured = _run(
        monkeypatch, msft_data, seams,
        requirement=req, results={"ReverseDCF": _actual(msft_data, req)},
        router_mutate=mutate,
    )
    assert "SEC_EVIDENCE_REQUIREMENT_MUTATED" in text
    assert "REPORT" not in text


def test_model_mutating_acquirer_cache_is_refused(monkeypatch, msft_data, seams):
    req = _req(msft_data)
    def mutate(data, profile, kwargs):
        kwargs["sec_evidence"].acquirer._cache.clear()
    text, captured = _run(
        monkeypatch, msft_data, seams,
        requirement=req, results={"ReverseDCF": _actual(msft_data, req)},
        router_mutate=mutate,
    )
    assert "SEC_EVIDENCE_REQUIREMENT_MUTATED" in text
    assert "REPORT" not in text


def test_model_mutating_fiscal_is_refused(monkeypatch, msft_data, seams):
    req = _req(msft_data)
    def mutate(data, profile, kwargs):
        object.__setattr__(kwargs["sec_evidence"], "fiscal_progression_ok", False)
    text, captured = _run(
        monkeypatch, msft_data, seams,
        requirement=req, results={"ReverseDCF": _actual(msft_data, req)},
        router_mutate=mutate,
    )
    assert "SEC_EVIDENCE_REQUIREMENT_MUTATED" in text
    assert "REPORT" not in text


def test_signer_rotation_between_pre_and_final_verification_is_refused(monkeypatch, msft_data, seams):
    req = _req(msft_data)
    result = _actual(msft_data, req)
    def rotate(data, profile, kwargs):
        signer.rotate_signer()
    text, captured = _run(
        monkeypatch, msft_data, seams,
        requirement=req, results={"ReverseDCF": result},
        router_mutate=rotate,
    )
    assert "SEC EVIDENCE REFUSAL" in text
    assert "REPORT" not in text


def test_model_price_mutation_is_refused(monkeypatch, msft_data, seams):
    req = _req(msft_data)
    def mutate(data, profile, kwargs):
        data.market.current_price = 999.0
    text, captured = _run(
        monkeypatch, msft_data, seams,
        requirement=req, results={"ReverseDCF": _forged(msft_data)},
        router_mutate=mutate,
    )
    assert "SEC_INPUT_MUTATED" in text
    assert "REPORT" not in text


def test_model_ttm_revenue_mutation_is_refused(monkeypatch, msft_data, seams):
    req = _req(msft_data)
    def mutate(data, profile, kwargs):
        data.ttm.revenue = 123.0
    text, captured = _run(
        monkeypatch, msft_data, seams,
        requirement=req, results={"ReverseDCF": _actual(msft_data, req)},
        router_mutate=mutate,
    )
    assert "SEC_INPUT_MUTATED" in text
    assert "REPORT" not in text


def test_model_nested_input_mutation_is_refused(monkeypatch, msft_data, seams):
    req = _req(msft_data)
    def mutate(data, profile, kwargs):
        data.annual_income[0].revenue = 1.0
    text, captured = _run(
        monkeypatch, msft_data, seams,
        requirement=req, results={"ReverseDCF": _actual(msft_data, req)},
        router_mutate=mutate,
    )
    assert "SEC_INPUT_MUTATED" in text
    assert "REPORT" not in text


def test_status_mutation_after_validation_is_refused(monkeypatch, msft_data, seams):
    req = _req(msft_data)
    result = _actual(msft_data, req)
    original = ModelAgreementAnalyzer.analyze
    def mutate(self, model_results, *args, **kwargs):
        object.__setattr__(model_results["ReverseDCF"], "status", SolverStatus.SOLVED)
        return original(self, model_results, *args, **kwargs)
    monkeypatch.setattr(ModelAgreementAnalyzer, "analyze", mutate)
    text, captured = _run(
        monkeypatch, msft_data, seams,
        requirement=req, results={"ReverseDCF": result},
    )
    assert "SEC_RESULT_STATUS_MUTATED" in text
    assert "REPORT" not in text


def test_model_replacing_policy_is_refused(monkeypatch, msft_data, seams):
    req = _req(msft_data)
    def mutate(data, profile, kwargs):
        object.__setattr__(kwargs["sec_evidence"], "policy", SecEvidencePolicy.DISABLED)
    text, captured = _run(
        monkeypatch, msft_data, seams,
        requirement=req, results={"ReverseDCF": _actual(msft_data, req)},
        router_mutate=mutate,
    )
    assert "SEC_EVIDENCE_REQUIREMENT_MUTATED" in text
    assert "REPORT" not in text


def test_mutated_data_matching_forged_numeric_is_refused(monkeypatch, msft_data, seams):
    req = _req(msft_data)
    def mutate(data, profile, kwargs):
        data.market.current_price = 999.0
    text, captured = _run(
        monkeypatch, msft_data, seams,
        requirement=req, results={"ReverseDCF": _forged(msft_data, value=999.0)},
        router_mutate=mutate,
    )
    assert "SEC_INPUT_MUTATED" in text
    assert "REPORT" not in text
