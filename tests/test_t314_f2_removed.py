"""T314 F-2 — public test-authorization parameters are removed."""

from __future__ import annotations

import asyncio
import inspect

import pytest

from analysis.expectation import ExpectationAnalyzer
from analysis.sec_evidence_gate import (
    enforce_production_sec_evidence,
    evaluate_ttm_sec_evidence,
)
from analysis.ttm_production_identity import ProductionIssuanceContext, verify_capability
from classification.classifier import BusinessClassifier
from models.reverse_dcf import ReverseDCFModel
from models.router import ModelRouter
from telegram_bot.telegram_bot import ValuationPipeline
import tests.test_t304_ttm_fact_verification as T304
import tests.test_t306_ttm_identity_digest as T306


def _production_context(identity):
    return ProductionIssuanceContext(
        request_identity=identity, nonce="test-nonce",
        acquirer_token="test-token",
    )


@pytest.mark.parametrize("func", [
    verify_capability,
    evaluate_ttm_sec_evidence,
    enforce_production_sec_evidence,
])
def test_gate_signatures_have_no_test_authorization(func):
    assert "allow_test_capability" not in inspect.signature(func).parameters


def test_expectation_and_pipeline_signatures_have_no_test_authorization():
    assert "allow_test_capability" not in inspect.signature(
        ExpectationAnalyzer.implied_expectations).parameters
    assert "allow_test_capability" not in inspect.signature(ValuationPipeline.run).parameters


def test_direct_gate_rejects_removed_keyword(msft_data):
    req = T304._req(
        T304._cws(T306._scaled(msft_data)),
        T304._evidence_map(T306._scaled(msft_data)),
    )
    with pytest.raises(TypeError):
        enforce_production_sec_evidence(req, allow_test_capability=True)


def test_reverse_dcf_rejects_removed_keyword(msft_data):
    req = T304._req(
        T304._cws(T306._scaled(msft_data)),
        T304._evidence_map(T306._scaled(msft_data)),
    )
    with pytest.raises(TypeError):
        ReverseDCFModel().calculate(
            msft_data, BusinessClassifier().classify(msft_data),
            sec_evidence=req, allow_test_capability=True,
        )


def test_router_and_pipeline_reject_removed_keyword(msft_data):
    with pytest.raises(TypeError):
        ModelRouter().run_all(
            msft_data, BusinessClassifier().classify(msft_data),
            allow_test_capability=True,
        )
    with pytest.raises(TypeError):
        asyncio.run(ValuationPipeline.run("MSFT", allow_test_capability=True))


def test_test_only_capability_fails_with_production_context(msft_data):
    req = T304._req(
        T304._cws(T306._scaled(msft_data)),
        T304._evidence_map(T306._scaled(msft_data)),
    )
    import dataclasses
    req = dataclasses.replace(
        req, capability=dataclasses.replace(req.capability, test_only=True),
    )
    decision = enforce_production_sec_evidence(
        req, expected_ttm_value=float(msft_data.ttm.revenue),
        expected_request_identity=req.capability.request_identity,
        request_context=_production_context(req.capability.request_identity),
    )
    assert decision.qualified is False
    assert decision.refusal == "TTM_CAPABILITY_TEST_ONLY"
    assert decision.ttm_value is None
    result = ReverseDCFModel().calculate(
        msft_data, BusinessClassifier().classify(msft_data), sec_evidence=req,
        sec_request_context=_production_context(req.capability.request_identity),
    )
    assert result.value_per_share is None
