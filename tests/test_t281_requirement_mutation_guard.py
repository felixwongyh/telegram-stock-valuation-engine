"""T281 — stable requirement fingerprint and model-visible mutation guard."""

from __future__ import annotations

import copy
from types import SimpleNamespace

import pytest

from analysis import sec_artifact_signer as signer
from analysis.sec_evidence_gate import SecEvidencePolicy
from reporting.dashboard import ValuationReportBuilder
from telegram_bot.telegram_bot import ValuationPipeline

import tests.test_t279_pipeline_result_integrity as T


@pytest.fixture(autouse=True)
def _fresh_signer():
    signer.rotate_signer()
    yield
    signer.rotate_signer()


@pytest.fixture
def seams(monkeypatch):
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


def _run(monkeypatch, msft_data, seams, req, *, router_mutate=None):
    return T._run(
        monkeypatch, msft_data, seams,
        requirement=req,
        results={"ReverseDCF": T._actual(msft_data, req)},
        router_mutate=router_mutate,
    )


def test_requirement_state_is_deepcopy_comparable(msft_data):
    req = T._req(msft_data)
    assert ValuationPipeline._requirement_state(req) == (
        ValuationPipeline._requirement_state(copy.deepcopy(req))
    )


def test_policy_enum_mutation_is_refused(monkeypatch, msft_data, seams):
    req = T._req(msft_data)
    def mutate(data, profile, kwargs):
        object.__setattr__(kwargs["sec_evidence"], "policy", SecEvidencePolicy.DISABLED)
    text, captured = _run(monkeypatch, msft_data, seams, req, router_mutate=mutate)
    assert "SEC_EVIDENCE_REQUIREMENT_MUTATED" in text
    assert "REPORT" not in text


def test_policy_same_value_but_different_object_is_refused(monkeypatch, msft_data, seams):
    req = T._req(msft_data)
    def mutate(data, profile, kwargs):
        object.__setattr__(
            kwargs["sec_evidence"], "policy",
            SimpleNamespace(value=SecEvidencePolicy.ENABLED.value),
        )
    text, captured = _run(monkeypatch, msft_data, seams, req, router_mutate=mutate)
    assert "SEC_EVIDENCE_REQUIREMENT_MUTATED" in text
    assert "REPORT" not in text


def test_policy_string_replacement_is_refused(monkeypatch, msft_data, seams):
    req = T._req(msft_data)
    def mutate(data, profile, kwargs):
        object.__setattr__(kwargs["sec_evidence"], "policy", "DISABLED")
    text, captured = _run(monkeypatch, msft_data, seams, req, router_mutate=mutate)
    assert "SEC_EVIDENCE_REQUIREMENT_MUTATED" in text
    assert "REPORT" not in text


def test_fiscal_progression_mutation_is_refused(monkeypatch, msft_data, seams):
    req = T._req(msft_data)
    def mutate(data, profile, kwargs):
        object.__setattr__(kwargs["sec_evidence"], "fiscal_progression_ok", False)
    text, captured = _run(monkeypatch, msft_data, seams, req, router_mutate=mutate)
    assert "SEC_EVIDENCE_REQUIREMENT_MUTATED" in text
    assert "REPORT" not in text


def test_composition_value_mutation_is_refused(monkeypatch, msft_data, seams):
    req = T._req(msft_data)
    def mutate(data, profile, kwargs):
        object.__setattr__(
            kwargs["sec_evidence"].composition_with_selection.composition.composition,
            "value", 0.0,
        )
    text, captured = _run(monkeypatch, msft_data, seams, req, router_mutate=mutate)
    assert "SEC_EVIDENCE_REQUIREMENT_MUTATED" in text
    assert "REPORT" not in text


def test_constituent_identity_mutation_is_refused(monkeypatch, msft_data, seams):
    req = T._req(msft_data)
    def mutate(data, profile, kwargs):
        object.__setattr__(
            kwargs["sec_evidence"].composition_with_selection.composition.composition.constituents[0],
            "form", "10-K",
        )
    text, captured = _run(monkeypatch, msft_data, seams, req, router_mutate=mutate)
    assert "SEC_EVIDENCE_REQUIREMENT_MUTATED" in text
    assert "REPORT" not in text


def test_retained_nested_reference_mutation_is_refused(monkeypatch, msft_data, seams):
    req = T._req(msft_data)
    retained = req.composition_with_selection.composition.composition.constituents[0]
    def mutate(data, profile, kwargs):
        object.__setattr__(retained, "cik", "0000000001")
    text, captured = _run(monkeypatch, msft_data, seams, req, router_mutate=mutate)
    assert "SEC_EVIDENCE_REQUIREMENT_MUTATED" in text
    assert "REPORT" not in text


def test_acquirer_replacement_is_refused(monkeypatch, msft_data, seams):
    req = T._req(msft_data)
    def mutate(data, profile, kwargs):
        object.__setattr__(kwargs["sec_evidence"], "acquirer", object())
    text, captured = _run(monkeypatch, msft_data, seams, req, router_mutate=mutate)
    assert "SEC_EVIDENCE_REQUIREMENT_MUTATED" in text
    assert "REPORT" not in text


def test_acquirer_base_replacement_is_refused(monkeypatch, msft_data, seams):
    req = T._req(msft_data)
    def mutate(data, profile, kwargs):
        object.__setattr__(kwargs["sec_evidence"].acquirer, "_base", object())
    text, captured = _run(monkeypatch, msft_data, seams, req, router_mutate=mutate)
    assert "SEC_EVIDENCE_REQUIREMENT_MUTATED" in text
    assert "REPORT" not in text


def test_acquirer_cache_replacement_is_refused(monkeypatch, msft_data, seams):
    req = T._req(msft_data)
    def mutate(data, profile, kwargs):
        kwargs["sec_evidence"].acquirer._cache = {}
    text, captured = _run(monkeypatch, msft_data, seams, req, router_mutate=mutate)
    assert "SEC_EVIDENCE_REQUIREMENT_MUTATED" in text
    assert "REPORT" not in text


def test_valid_unmodified_requirement_still_renders(monkeypatch, msft_data, seams):
    req = T._req(msft_data)
    text, captured = _run(monkeypatch, msft_data, seams, req)
    assert "REPORT" in text
    assert "SEC 证据强制校验：已通过" in text


def test_signer_rotation_between_pre_and_final_verification_is_refused(monkeypatch, msft_data, seams):
    req = T._req(msft_data)
    def mutate(data, profile, kwargs):
        signer.rotate_signer()
    text, captured = _run(monkeypatch, msft_data, seams, req, router_mutate=mutate)
    assert "SEC EVIDENCE REFUSAL" in text
    assert "REPORT" not in text


def _run_real_report(monkeypatch, msft_data, req, *, router_mutate=None,
                     request_identity=None):
    import asyncio
    import data as data_pkg
    import classification.ml_classifier as cls_mod
    import models.router as router_mod
    import analysis.production_sec_evidence as sec_mod

    import analysis.ttm_production_identity as identity_mod
    from analysis.ttm_production_identity import ProductionIssuanceContext
    bound_identity = request_identity or getattr(
        getattr(req, "capability", None), "request_identity", None
    )
    if bound_identity is not None:
        monkeypatch.setattr(
            identity_mod, "new_production_request_identity",
            lambda **k: bound_identity,
        )
        monkeypatch.setattr(
            identity_mod, "new_production_issuance_context",
            lambda **k: getattr(req, "_test_context", ProductionIssuanceContext(
                request_identity=bound_identity, nonce="test-nonce",
                acquirer_token="test-token",
            )),
        )
    monkeypatch.setattr(
        sec_mod, "build_production_sec_evidence_requirement",
        lambda *a, **k: SimpleNamespace(
            requirement=req,
            request_identity=getattr(getattr(req, "capability", None), "request_identity", None),
        ),
    )
    monkeypatch.setattr(data_pkg, "YahooFinanceProvider", lambda: T._FakeYF(msft_data))
    monkeypatch.setattr(cls_mod, "MLHybridClassifier", lambda: T._FakeClassifier())
    monkeypatch.setattr(
        router_mod, "ModelRouter",
        lambda: T._FakeRouter({"ReverseDCF": T._actual(msft_data, req)}, router_mutate),
    )
    monkeypatch.delenv("UVE_SEC_EVIDENCE_ENFORCEMENT", raising=False)
    monkeypatch.delenv("UVE_ALLOW_LEGACY_SEC_EVIDENCE", raising=False)
    return asyncio.run(ValuationPipeline.run(
        "MSFT", skip_monte_carlo=True,
    ))


def test_valid_unmodified_requirement_renders_real_report(monkeypatch, msft_data):
    text = _run_real_report(monkeypatch, msft_data, T._req(msft_data))
    assert text.startswith("📊")
    assert "SEC 证据强制校验：已通过" in text


def test_policy_mutation_does_not_invoke_real_report_builder(monkeypatch, msft_data):
    req = T._req(msft_data)
    def mutate(data, profile, kwargs):
        object.__setattr__(
            kwargs["sec_evidence"], "policy",
            SimpleNamespace(value=SecEvidencePolicy.ENABLED.value),
        )
    text = _run_real_report(monkeypatch, msft_data, req, router_mutate=mutate)
    assert "SEC_EVIDENCE_REQUIREMENT_MUTATED" in text
    assert not text.startswith("📊")
