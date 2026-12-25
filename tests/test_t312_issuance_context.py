"""T312 — authority-bound issuance, source facts and context regressions."""

from __future__ import annotations

import dataclasses
import hashlib
import inspect

from analysis import ttm_production_identity as ttm
from analysis.sec_artifact_signer import _sign
from analysis.sec_evidence_gate import enforce_production_sec_evidence
from analysis.production_sec_evidence import build_production_sec_evidence_requirement
from data import DataValidator, FinancialNormalizer, SyntheticDataProvider
from classification.classifier import BusinessClassifier
from models.reverse_dcf import ReverseDCFModel

import tests.test_t275_telegram_sec_gate_integration as T275
import tests.test_t304_ttm_fact_verification as T304
import tests.test_t310_issuance_boundary as T310
import tests.test_t306_ttm_identity_digest as T306


def _data():
    data = SyntheticDataProvider().get_financial_data("MSFT")
    return DataValidator.validate(FinancialNormalizer.normalize_all(data))


def _forged_without_context(req):
    source = req.capability.source_bytes
    digest = hashlib.sha256(source).hexdigest()
    for observation in req.composition_with_selection.selections:
        object.__setattr__(observation.selected.provenance, "source_sha256", digest)
    for constituent in req.composition_with_selection.composition.composition.constituents:
        object.__setattr__(constituent, "source_sha256", digest)
    payload = ttm._payload(
        req.composition_with_selection, req.capability.request_identity,
        source, digest, True, ttm._acquirer_state(req.acquirer), "", "",
    )
    mac, epoch = _sign(payload)
    cap = ttm.ProductionTtmCapability(
        mac=mac, epoch=epoch, request_identity=req.capability.request_identity,
        source_bytes=source, source_sha256=digest, fiscal_progression_ok=True,
        acquirer_state=ttm._acquirer_state(req.acquirer), test_only=False,
    )
    return dataclasses.replace(req, capability=cap)


def test_private_signer_without_context_cannot_qualify(msft_data):
    req = T310._requirement(msft_data)
    forged = _forged_without_context(req)
    decision = enforce_production_sec_evidence(
        forged, expected_ttm_value=float(msft_data.ttm.revenue),
        expected_request_identity=forged.capability.request_identity,
    )
    assert decision.qualified is False
    assert decision.refusal == "TTM_REQUEST_CONTEXT_MISSING"
    assert decision.ttm_value is None
    result = ReverseDCFModel().calculate(
        msft_data, BusinessClassifier().classify(msft_data), sec_evidence=forged
    )
    assert result.value_per_share is None


def test_invalid_source_bytes_with_matching_digest_are_refused(msft_data):
    req = T310._requirement(msft_data)
    cap = dataclasses.replace(req.capability, source_bytes=b"not-json")
    cap = dataclasses.replace(cap, source_sha256=hashlib.sha256(b"not-json").hexdigest())
    decision = enforce_production_sec_evidence(
        dataclasses.replace(req, capability=cap),
        expected_ttm_value=float(msft_data.ttm.revenue),
        expected_request_identity=cap.request_identity,
        request_context=getattr(req, "_test_context", None),
    )
    assert decision.qualified is False
    assert decision.refusal == "TTM_SOURCE_BYTES_INVALID"
    assert decision.ttm_value is None


def test_source_without_facts_is_refused(msft_data):
    req = T310._requirement(msft_data)
    source = b"{}"
    cap = dataclasses.replace(req.capability, source_bytes=source)
    cap = dataclasses.replace(cap, source_sha256=hashlib.sha256(source).hexdigest())
    decision = enforce_production_sec_evidence(
        dataclasses.replace(req, capability=cap),
        expected_ttm_value=float(msft_data.ttm.revenue),
        expected_request_identity=cap.request_identity,
        request_context=getattr(req, "_test_context", None),
    )
    assert decision.qualified is False
    assert decision.refusal == "TTM_SOURCE_FACTS_MISSING"


def test_builder_no_longer_accepts_request_identity():
    params = inspect.signature(build_production_sec_evidence_requirement).parameters
    assert "request_identity" not in params
    assert "issuance_context" in params


def test_fake_client_builder_is_test_only(msft_data):
    build = build_production_sec_evidence_requirement(
        msft_data, ticker="MSFT", cutoff=T275.CUTOFF,
        client=T275._FakeCompanyFactsClient(T275._payload()),
    )
    assert build.requirement.capability.test_only is True


def test_same_state_acquirer_replacement_is_refused(msft_data):
    req = T310._requirement(msft_data)
    other = T304._MapAcquirer(T304._evidence_map(T306._scaled(msft_data)))
    decision = enforce_production_sec_evidence(
        dataclasses.replace(req, acquirer=other),
        expected_ttm_value=float(msft_data.ttm.revenue),
        expected_request_identity=req.capability.request_identity,
        request_context=getattr(req, "_test_context", None),
    )
    assert decision.qualified is False
    assert decision.ttm_value is None
