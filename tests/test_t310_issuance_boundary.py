"""T310 — production issuance boundary, request context, and test-only refusal."""

from __future__ import annotations

import dataclasses
import hashlib
import json

from analysis import ttm_production_identity as ttm
from analysis.production_sec_evidence import build_production_sec_evidence_requirement
from analysis.sec_evidence_gate import enforce_production_sec_evidence
from analysis.sec_artifact_signer import _sign
from data import DataValidator, FinancialNormalizer, SyntheticDataProvider

import tests.test_t275_telegram_sec_gate_integration as T275
import tests.test_t304_ttm_fact_verification as T304
import tests.test_t306_ttm_identity_digest as T306


def _data():
    data = SyntheticDataProvider().get_financial_data("MSFT")
    return DataValidator.validate(FinancialNormalizer.normalize_all(data))


def _production_capability(req, context, *, source=None):
    """Fabricate a production-shaped capability only to test Gate refusal paths."""
    if source is None:
        source = json.dumps(T275._payload()).encode()
    digest = hashlib.sha256(source).hexdigest()
    for observation in req.composition_with_selection.selections:
        object.__setattr__(observation.selected.provenance, "source_sha256", digest)
    for constituent in req.composition_with_selection.composition.composition.constituents:
        object.__setattr__(constituent, "source_sha256", digest)
    payload = ttm._payload(
        req.composition_with_selection, req.capability.request_identity,
        source, digest, True, ttm._acquirer_state(req.acquirer),
        context.nonce, hashlib.sha256(context.acquirer_token.encode()).hexdigest(),
        context.acquirer_id,
    )
    mac, epoch = _sign(payload)
    return ttm.ProductionTtmCapability(
        mac=mac, epoch=epoch, request_identity=req.capability.request_identity,
        source_bytes=source, source_sha256=digest, fiscal_progression_ok=True,
        acquirer_state=ttm._acquirer_state(req.acquirer),
        acquirer_token_hash=hashlib.sha256(context.acquirer_token.encode()).hexdigest(),
        test_only=False,
    )




def _companyfacts_from_observations(observations):
    cik = str(observations[0].provenance.cik).zfill(10)
    facts = {}
    for obs in observations:
        p = obs.provenance
        concept = p.concept
        unit = p.unit
        row = {
            "accn": p.accession_number,
            "fy": int(getattr(p, "fiscal_year", 0) or 0),
            "fp": getattr(p, "fiscal_period", "FY") or "FY",
            "form": getattr(p, "form", "10-K") or "10-K",
            "filed": p.filed.isoformat(),
            "end": p.period_end.isoformat(),
            "val": float(obs.value),
        }
        if getattr(p, "period_start", None) is not None:
            row["start"] = p.period_start.isoformat()
        facts.setdefault("us-gaap", {}).setdefault(concept, {}).setdefault("units", {}).setdefault(unit, []).append(row)
    return json.dumps({"cik": cik, "entityName": "TEST", "facts": facts}).encode()

def _requirement(msft_data, *, source=None):
    observations = T306._scaled(msft_data)
    cws = T304._cws(observations)
    req = T304._req(cws, T304._evidence_map(observations))
    context = ttm.ProductionIssuanceContext(
        request_identity=req.capability.request_identity,
        nonce="test-nonce", acquirer_token="test-token",
        acquirer_id=id(req.acquirer), test_only=False,
    )
    if source is None:
        source = _companyfacts_from_observations(observations)
    req = dataclasses.replace(
        req, fact_source_sha256=hashlib.sha256(source).hexdigest(),
        capability=_production_capability(req, context, source=source),
    )
    object.__setattr__(req, "_test_context", context)
    return req


def test_former_public_issuers_are_absent():
    assert not hasattr(ttm, "_issue_capability")
    assert not hasattr(ttm, "_issue_production_capability")


def test_test_only_capability_requires_explicit_test_opt_in(msft_data):
    req = T304._req(T304._cws(T306._scaled(msft_data)), T304._evidence_map(T306._scaled(msft_data)))
    decision = enforce_production_sec_evidence(
        req, expected_ttm_value=float(msft_data.ttm.revenue),
        request_context=getattr(req, "_test_context", None),
    )
    assert decision.qualified is True


def test_fake_client_builder_cannot_issue_production_capability(msft_data):
    client = T275._FakeCompanyFactsClient(T275._payload())
    build = build_production_sec_evidence_requirement(
        msft_data, ticker="MSFT", cutoff=T275.CUTOFF, client=client,
    )
    assert build.requirement.capability.test_only is True
    decision = enforce_production_sec_evidence(
        build.requirement, expected_ttm_value=float(msft_data.ttm.revenue)
    )
    assert decision.qualified is False
    assert decision.refusal == "TTM_CAPABILITY_TEST_ONLY"


def test_production_capability_requires_request_context(msft_data):
    req = _requirement(msft_data)
    decision = enforce_production_sec_evidence(
        req, expected_ttm_value=float(msft_data.ttm.revenue)
    )
    assert decision.qualified is False
    assert decision.refusal == "TTM_REQUEST_CONTEXT_MISSING"


def test_production_capability_without_source_bytes_is_refused(msft_data):
    req = _requirement(msft_data)
    cap = dataclasses.replace(req.capability, source_bytes=None)
    decision = enforce_production_sec_evidence(
        dataclasses.replace(req, capability=cap),
        expected_ttm_value=float(msft_data.ttm.revenue),
        expected_request_identity=cap.request_identity,
        request_context=getattr(req, "_test_context", None),
    )
    assert decision.qualified is False
    assert decision.refusal == "TTM_SOURCE_BYTES_MISSING"


def test_fiscal_proof_toggle_is_refused(msft_data):
    req = _requirement(msft_data)
    decision = enforce_production_sec_evidence(
        dataclasses.replace(req, fiscal_progression_ok=False),
        expected_ttm_value=float(msft_data.ttm.revenue),
        expected_request_identity=req.capability.request_identity,
        request_context=getattr(req, "_test_context", None),
    )
    assert decision.qualified is False
    assert decision.refusal == "TTM_FISCAL_PROOF_MISMATCH"


def test_acquirer_replacement_is_refused(msft_data):
    req = _requirement(msft_data)
    other = T304._MapAcquirer({})
    decision = enforce_production_sec_evidence(
        dataclasses.replace(req, acquirer=other),
        expected_ttm_value=float(msft_data.ttm.revenue),
        expected_request_identity=req.capability.request_identity,
        request_context=getattr(req, "_test_context", None),
    )
    assert decision.qualified is False
    assert decision.refusal in {"TTM_ACQUIRER_MISMATCH", "TTM_FISCAL_PROOF_MISMATCH"}


def test_source_byte_mutation_is_refused(msft_data):
    req = _requirement(msft_data)
    cap = dataclasses.replace(req.capability, source_bytes=b"tampered")
    decision = enforce_production_sec_evidence(
        dataclasses.replace(req, capability=cap),
        expected_ttm_value=float(msft_data.ttm.revenue),
        expected_request_identity=cap.request_identity,
        request_context=getattr(req, "_test_context", None),
    )
    assert decision.qualified is False
    assert decision.refusal == "TTM_SOURCE_BYTES_MISMATCH"


def test_cross_request_identity_is_refused(msft_data):
    req = _requirement(msft_data)
    other = ttm.ProductionRequestIdentity(
        request_id="other-request", ticker="MSFT", cutoff=T304.CUTOFF,
        metric=req.capability.request_identity.metric,
    )
    decision = enforce_production_sec_evidence(
        req, expected_ttm_value=float(msft_data.ttm.revenue),
        expected_request_identity=other,
        request_context=getattr(req, "_test_context", None),
    )
    assert decision.qualified is False
    assert decision.refusal == "TTM_CAPABILITY_REQUEST_MISMATCH"
