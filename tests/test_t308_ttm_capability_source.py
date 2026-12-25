"""T308 — production capability, request identity, and exact source bytes."""

from __future__ import annotations

import copy
import dataclasses
import hashlib
import json
from decimal import Decimal
from types import SimpleNamespace

import pytest

from analysis import sec_artifact_signer as signer
from analysis.metric_reconciliation import CanonicalMetric
from analysis.production_sec_evidence import ProductionSecEvidenceUnavailable
from analysis.sec_evidence_gate import (
    SecEvidencePolicy,
    SecEvidenceRequirement,
    enforce_production_sec_evidence,
)
from analysis.ttm_production_identity import (
    ProductionRequestIdentity,
    _acquirer_state,
    _issue_test_capability,
)

import tests.test_t275_telegram_sec_gate_integration as T275
import tests.test_t281_requirement_mutation_guard as T281
import tests.test_t304_ttm_fact_verification as T304
import tests.test_t306_ttm_identity_digest as T306


@pytest.fixture(autouse=True)
def _fresh_signer():
    signer.rotate_signer()
    yield
    signer.rotate_signer()


def _identity(request_id="request-original"):
    return ProductionRequestIdentity(
        request_id=request_id, ticker="MSFT", cutoff=T304.CUTOFF,
        metric=CanonicalMetric.REVENUE,
    )


def _scaled_with_source(data, *, source_bytes=b"companyfacts-bytes"):
    observations = T306._scaled(data)
    cws = T304._cws(observations)
    digest = hashlib.sha256(source_bytes).hexdigest()
    for observation in observations:
        object.__setattr__(observation.provenance, "source_sha256", digest)
    for constituent in cws.composition.composition.constituents:
        object.__setattr__(constituent, "source_sha256", digest)
    for selection in cws.selections:
        selected = getattr(selection, "selected", None)
        if selected is not None:
            object.__setattr__(selected.provenance, "source_sha256", digest)
    identity = _identity()
    acquirer = T304._MapAcquirer(T304._evidence_map(observations))
    capability = _issue_test_capability(
        cws, request_identity=identity, source_bytes=source_bytes,
        source_sha256=digest, fiscal_progression_ok=True,
        acquirer_state=_acquirer_state(acquirer),
    )
    from analysis.ttm_production_identity import ProductionIssuanceContext
    context = ProductionIssuanceContext(
        request_identity=identity, nonce="test-nonce",
        acquirer_token="test-token", test_only=True,
    )
    req = SecEvidenceRequirement(
        policy=SecEvidencePolicy.ENABLED,
        composition_with_selection=cws,
        acquirer=acquirer,
        fiscal_progression_ok=True,
        fact_source_sha256=digest,
        capability=capability,
    )
    object.__setattr__(req, "_test_context", context)
    return req, cws, observations, identity, digest


def _decision(req, data):
    from analysis.ttm_production_identity import ProductionIssuanceContext
    ctx = getattr(req, "_test_context", None)
    if ctx is None and getattr(req, "capability", None) is not None:
        ctx = ProductionIssuanceContext(
            request_identity=req.capability.request_identity,
            nonce="test-nonce", acquirer_token="test-token", test_only=True,
        )
    return enforce_production_sec_evidence(
        req, expected_ttm_value=float(data.ttm.revenue),
        expected_request_identity=getattr(
            getattr(req, "capability", None), "request_identity", None
        ),
        request_context=ctx,
    )


def _ctx_for(identity):
    from analysis.ttm_production_identity import ProductionIssuanceContext
    return ProductionIssuanceContext(request_identity=identity, nonce="test-nonce", acquirer_token="test-token", test_only=True)


def test_capability_positive_control(msft_data):
    req, _, _, _, _ = _scaled_with_source(msft_data)
    decision = _decision(req, msft_data)
    assert decision.qualified is True
    assert decision.ttm_value == pytest.approx(float(msft_data.ttm.revenue))


def test_public_construction_without_capability_is_refused(msft_data):
    req, _, _, _, _ = _scaled_with_source(msft_data)
    public = dataclasses.replace(req, capability=None)
    decision = _decision(public, msft_data)
    assert decision.qualified is False
    assert decision.refusal == "TTM_CAPABILITY_MISSING"


def test_whole_requirement_replacement_with_other_request_is_refused(msft_data):
    req, cws, observations, identity, digest = _scaled_with_source(msft_data)
    other_identity = _identity("request-other")
    other_cap = _issue_test_capability(
        cws, request_identity=other_identity, source_bytes=b"companyfacts-bytes",
        source_sha256=digest, fiscal_progression_ok=True,
        acquirer_state=_acquirer_state(req.acquirer),
    )
    other_req = dataclasses.replace(req, capability=other_cap)
    decision = enforce_production_sec_evidence(
        other_req, expected_ttm_value=float(msft_data.ttm.revenue),
        expected_request_identity=identity,
        request_context=_ctx_for(identity),
    )
    assert decision.qualified is False
    assert decision.refusal == "TTM_CAPABILITY_REQUEST_MISMATCH"



def test_alternate_metric_request_is_refused(msft_data):
    req, cws, _, identity, digest = _scaled_with_source(msft_data)
    other_identity = ProductionRequestIdentity(
        request_id="request-operating-income", ticker="MSFT",
        cutoff=T304.CUTOFF, metric=CanonicalMetric.OPERATING_INCOME,
    )
    other_cap = _issue_test_capability(
        cws, request_identity=other_identity, source_bytes=b"companyfacts-bytes",
        source_sha256=digest, fiscal_progression_ok=True,
        acquirer_state=_acquirer_state(req.acquirer),
    )
    other_req = dataclasses.replace(req, capability=other_cap)
    decision = enforce_production_sec_evidence(
        other_req, expected_ttm_value=float(msft_data.ttm.revenue),
        expected_request_identity=identity,
        request_context=_ctx_for(identity),
    )
    assert decision.qualified is False
    assert decision.refusal == "TTM_CAPABILITY_REQUEST_MISMATCH"


def test_composition_replacement_with_original_capability_is_refused(msft_data):
    req, cws, observations, _, _ = _scaled_with_source(msft_data)
    old = cws.composition.composition
    new_const = tuple(dataclasses.replace(c, concept="SalesRevenueNet") for c in old.constituents)
    new_comp = dataclasses.replace(old, concept="SalesRevenueNet", constituents=new_const)
    new_result = dataclasses.replace(cws.composition, composition=new_comp)
    replaced = SimpleNamespace(composition=new_result, selections=cws.selections)
    bad = dataclasses.replace(req, composition_with_selection=replaced)
    decision = _decision(bad, msft_data)
    assert decision.qualified is False
    assert decision.refusal == "TTM_CAPABILITY_INVALID"


def test_metric_replacement_with_original_capability_is_refused(msft_data):
    req, cws, observations, _, _ = _scaled_with_source(msft_data)
    old = cws.composition.composition
    new_const = tuple(dataclasses.replace(c, concept="OperatingIncomeLoss") for c in old.constituents)
    new_comp = dataclasses.replace(
        old, metric=CanonicalMetric.OPERATING_INCOME,
        concept="OperatingIncomeLoss", constituents=new_const,
    )
    new_result = dataclasses.replace(cws.composition, composition=new_comp)
    replaced = SimpleNamespace(composition=new_result, selections=cws.selections)
    bad = dataclasses.replace(req, composition_with_selection=replaced)
    decision = _decision(bad, msft_data)
    assert decision.qualified is False
    assert decision.refusal == "TTM_CAPABILITY_INVALID"


def test_source_bytes_mutation_is_refused(msft_data):
    req, _, _, _, _ = _scaled_with_source(msft_data)
    object.__setattr__(req.capability, "source_bytes", b"changed-source-bytes")
    decision = _decision(req, msft_data)
    assert decision.qualified is False
    assert decision.refusal == "TTM_SOURCE_BYTES_MISMATCH"


def test_source_digest_mutation_is_refused(msft_data):
    req, _, _, _, _ = _scaled_with_source(msft_data)
    object.__setattr__(req.capability, "source_sha256", "0" * 64)
    decision = _decision(req, msft_data)
    assert decision.qualified is False
    assert decision.refusal == "TTM_SOURCE_BYTES_MISMATCH"


def test_requirement_source_digest_mutation_is_refused(msft_data):
    req, _, _, _, _ = _scaled_with_source(msft_data)
    object.__setattr__(req, "fact_source_sha256", "0" * 64)
    decision = _decision(req, msft_data)
    assert decision.qualified is False
    assert decision.refusal == "TTM_SOURCE_DIGEST_MISMATCH"


def test_stale_capability_after_signer_rotation_is_refused(msft_data):
    req, _, _, _, _ = _scaled_with_source(msft_data)
    signer.rotate_signer()
    decision = _decision(req, msft_data)
    assert decision.qualified is False
    assert decision.refusal == "TTM_CAPABILITY_INVALID"


def test_capability_survives_deepcopy(msft_data):
    req, _, _, _, _ = _scaled_with_source(msft_data)
    decision = _decision(copy.deepcopy(req), msft_data)
    assert decision.qualified is True


def test_public_composition_without_capability_is_refused(msft_data):
    _, cws, observations, _, digest = _scaled_with_source(msft_data)
    public = SecEvidenceRequirement(
        policy=SecEvidencePolicy.ENABLED,
        composition_with_selection=cws,
        acquirer=T304._MapAcquirer(T304._evidence_map(observations)),
        fiscal_progression_ok=True,
        fact_source_sha256=digest,
    )
    decision = enforce_production_sec_evidence(
        public, expected_ttm_value=float(msft_data.ttm.revenue)
    )
    assert decision.qualified is False
    assert decision.refusal == "TTM_CAPABILITY_MISSING"


def test_builder_retains_exact_source_bytes(msft_data):
    body = json.dumps(T275._payload()).encode()
    digest = hashlib.sha256(body).hexdigest()
    build = T306._build_with_digest(msft_data, digest)
    assert build.requirement.capability.source_bytes == body
    assert build.requirement.capability.source_sha256 == digest
    assert build.request_identity.metric is CanonicalMetric.REVENUE


class _NoBodyClient:
    def fetch_companyfacts(self, cik):
        return SimpleNamespace(
            ok=True, source_id="sec:companyfacts:test",
            sha256="a" * 64, json=lambda: T275._payload(),
        )

    def fetch_raw(self, url):
        return SimpleNamespace(ok=False, body=None, status=SimpleNamespace(value="TEST"))


class _WrongBodyDigestClient(_NoBodyClient):
    def fetch_companyfacts(self, cik):
        body = json.dumps(T275._payload()).encode()
        return SimpleNamespace(
            ok=True, source_id="sec:companyfacts:test", body=body,
            sha256="a" * 64, json=lambda: T275._payload(),
        )


def test_builder_missing_source_bytes_fails_closed(msft_data):
    with pytest.raises(ProductionSecEvidenceUnavailable) as exc:
        T306.build_production_sec_evidence_requirement(
            msft_data, ticker="MSFT", cutoff=T275.CUTOFF,
            cik_resolver=lambda _t: T275.CIK, client=_NoBodyClient(),
        )
    assert exc.value.code == "SEC_SOURCE_BYTES_MISSING"


def test_builder_body_digest_mismatch_fails_closed(msft_data):
    with pytest.raises(ProductionSecEvidenceUnavailable) as exc:
        T306.build_production_sec_evidence_requirement(
            msft_data, ticker="MSFT", cutoff=T275.CUTOFF,
            cik_resolver=lambda _t: T275.CIK, client=_WrongBodyDigestClient(),
        )
    assert exc.value.code == "SEC_SOURCE_DIGEST_MISMATCH"


def test_real_pipeline_positive_control(monkeypatch, msft_data):
    req, _, _, _, _ = _scaled_with_source(msft_data)
    text = T281._run_real_report(
        monkeypatch, msft_data, req
    )
    assert text.startswith("📊")
    assert "SEC 证据强制校验" in text


def test_real_pipeline_composition_replacement_has_no_report(monkeypatch, msft_data):
    req, cws, _, _, _ = _scaled_with_source(msft_data)
    old = cws.composition.composition
    new_const = tuple(dataclasses.replace(c, concept="SalesRevenueNet") for c in old.constituents)
    new_comp = dataclasses.replace(old, concept="SalesRevenueNet", constituents=new_const)
    new_result = dataclasses.replace(cws.composition, composition=new_comp)
    replaced = SimpleNamespace(composition=new_result, selections=cws.selections)
    bad = dataclasses.replace(req, composition_with_selection=replaced)
    text = T281._run_real_report(
        monkeypatch, msft_data, bad
    )
    assert "SEC EVIDENCE REFUSAL" in text
    assert "TTM_CAPABILITY_INVALID" in text
    assert not text.startswith("📊")


def test_real_pipeline_source_bytes_mutation_has_no_report(monkeypatch, msft_data):
    req, _, _, _, _ = _scaled_with_source(msft_data)
    object.__setattr__(req.capability, "source_bytes", b"changed-source-bytes")
    text = T281._run_real_report(
        monkeypatch, msft_data, req
    )
    assert "SEC EVIDENCE REFUSAL" in text
    assert "TTM_SOURCE_BYTES_MISMATCH" in text
    assert not text.startswith("📊")


def test_real_pipeline_whole_requirement_replacement_has_no_report(monkeypatch, msft_data):
    req, cws, observations, identity, digest = _scaled_with_source(msft_data)
    other_identity = _identity("request-other")
    other_cap = _issue_test_capability(
        cws, request_identity=other_identity, source_bytes=b"companyfacts-bytes",
        source_sha256=digest, fiscal_progression_ok=True,
        acquirer_state=_acquirer_state(req.acquirer),
    )
    other_req = dataclasses.replace(req, capability=other_cap)
    text = T281._run_real_report(
        monkeypatch, msft_data, other_req, request_identity=identity,

    )
    assert "SEC EVIDENCE REFUSAL" in text
    assert (
        "TTM_CAPABILITY_REQUEST_MISMATCH" in text
        or "SEC_REQUEST_IDENTITY_MISMATCH" in text
    )
    assert not text.startswith("📊")



def test_forged_source_digest_on_all_records_is_refused(msft_data):
    req, cws, observations, _, _ = _scaled_with_source(msft_data)
    forged = "b" * 64
    for observation in observations:
        object.__setattr__(observation.provenance, "source_sha256", forged)
    for constituent in cws.composition.composition.constituents:
        object.__setattr__(constituent, "source_sha256", forged)
    for selection in cws.selections:
        object.__setattr__(selection.selected.provenance, "source_sha256", forged)
    object.__setattr__(req, "fact_source_sha256", forged)
    decision = _decision(req, msft_data)
    assert decision.qualified is False
    assert decision.refusal == "TTM_SOURCE_DIGEST_MISMATCH"


def test_capability_bytes_and_digest_both_forged_is_refused(msft_data):
    req, _, _, _, _ = _scaled_with_source(msft_data)
    forged = b"forged-source-bytes"
    object.__setattr__(req.capability, "source_bytes", forged)
    object.__setattr__(req.capability, "source_sha256", hashlib.sha256(forged).hexdigest())
    decision = _decision(req, msft_data)
    assert decision.qualified is False
    assert decision.refusal in {"TTM_CAPABILITY_INVALID", "TTM_SOURCE_DIGEST_MISMATCH"}


def test_observation_source_digest_mismatch_is_refused(msft_data):
    req, cws, _, _, _ = _scaled_with_source(msft_data)
    object.__setattr__(cws.selections[1].selected.provenance, "source_sha256", "b" * 64)
    decision = _decision(req, msft_data)
    assert decision.qualified is False
    assert decision.refusal == "TTM_CAPABILITY_INVALID"


def test_real_pipeline_metric_substitution_has_no_report(monkeypatch, msft_data):
    req, cws, _, _, _ = _scaled_with_source(msft_data)
    old = cws.composition.composition
    new_const = tuple(
        dataclasses.replace(c, concept="OperatingIncomeLoss") for c in old.constituents
    )
    new_comp = dataclasses.replace(
        old, metric=CanonicalMetric.OPERATING_INCOME,
        concept="OperatingIncomeLoss", constituents=new_const,
    )
    new_result = dataclasses.replace(cws.composition, composition=new_comp)
    replaced = SimpleNamespace(composition=new_result, selections=cws.selections)
    bad = dataclasses.replace(req, composition_with_selection=replaced)
    text = T281._run_real_report(
        monkeypatch, msft_data, bad
    )
    assert "SEC EVIDENCE REFUSAL" in text
    assert "TTM_CAPABILITY_INVALID" in text
    assert not text.startswith("📊")


def test_decimal_contract_remains_exact():
    from analysis.tier2_fact_matcher import _values_equal
    assert _values_equal(1000000, Decimal("1000000")) is True
    assert _values_equal(1000000.4, Decimal("1000000")) is False
    assert _values_equal(-0.0, Decimal("0")) is True
    assert _values_equal(-1, Decimal("1")) is False
