"""T306 — TTM metric identity, dimensions, and mandatory source digest."""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace

import pytest

from analysis import sec_artifact_signer as signer
from analysis.expectation import ExpectationAnalyzer
from analysis.production_sec_evidence import (
    ProductionSecEvidenceUnavailable,
    build_production_sec_evidence_requirement,
)
from analysis.sec_evidence_gate import enforce_production_sec_evidence
from analysis.tier2_fact_matcher import _values_equal
from classification.classifier import BusinessClassifier
from config import SolverStatus
from models.reverse_dcf import ReverseDCFModel
from telegram_bot.telegram_bot import ValuationPipeline

import tests.test_t275_telegram_sec_gate_integration as T275
import tests.test_t281_requirement_mutation_guard as T281
import tests.test_t304_ttm_fact_verification as T304


@pytest.fixture(autouse=True)
def _fresh_signer():
    signer.rotate_signer()
    yield
    signer.rotate_signer()


def _scaled(data):
    observations = T304._calendar_triple()
    target = float(data.ttm.revenue)
    factor = target / 1100.0
    for observation in observations:
        object.__setattr__(observation, "value", float(observation.value) * factor)
    return observations


def _req_for(data):
    observations = _scaled(data)
    cws = T304._cws(observations)
    return T304._req(cws, T304._evidence_map(observations)), cws, observations


def _mutate_current(cws, **kwargs):
    for name, value in kwargs.items():
        object.__setattr__(cws.selections[1], name, value)


def _assert_no_numeric(req, data):
    decision = enforce_production_sec_evidence(
        req, expected_ttm_value=float(data.ttm.revenue),
        request_context=getattr(req, "_test_context", None),

    )
    assert decision.qualified is False
    assert decision.ttm_value is None
    profile = BusinessClassifier().classify(data)
    result = ReverseDCFModel().calculate(
        data, profile, sec_evidence=req, sec_request_context=getattr(req, "_test_context", None)
    )
    assert result.status is SolverStatus.INSUFFICIENT_DATA
    assert result.value_per_share is None
    implied = ExpectationAnalyzer().implied_expectations(
        data, profile, sec_evidence=req, sec_request_context=getattr(req, "_test_context", None), expected_ttm_value=float(data.ttm.revenue),

    )
    assert implied.implied_revenue_cagr is None
    assert implied.implied_fcf_cagr is None
    assert implied.solver_meta is None


def test_positive_control_still_qualifies(msft_data):
    req, _, _ = _req_for(msft_data)
    decision = enforce_production_sec_evidence(
        req, expected_ttm_value=float(msft_data.ttm.revenue),
        request_context=getattr(req, "_test_context", None),

    )
    assert decision.qualified is True
    assert decision.ttm_value == pytest.approx(float(msft_data.ttm.revenue))


def test_same_value_selected_concept_substitution_is_refused(msft_data):
    req, cws, observations = _req_for(msft_data)
    selected = cws.selections[1].selected
    object.__setattr__(selected.provenance, "concept", "SalesRevenueNet")
    req = T304._req(
        cws,
        T304._evidence_map(observations, concepts={1: "SalesRevenueNet"}),
    )
    _assert_no_numeric(req, msft_data)


def test_simultaneous_selected_and_requested_concept_substitution_is_refused(msft_data):
    req, cws, observations = _req_for(msft_data)
    selected = cws.selections[1].selected
    object.__setattr__(selected.provenance, "concept", "SalesRevenueNet")
    _mutate_current(cws, requested_concept="SalesRevenueNet")
    req = T304._req(
        cws,
        T304._evidence_map(observations, concepts={1: "SalesRevenueNet"}),
    )
    _assert_no_numeric(req, msft_data)


def test_different_value_concept_substitution_is_refused(msft_data):
    req, cws, observations = _req_for(msft_data)
    selected = cws.selections[1].selected
    object.__setattr__(selected.provenance, "concept", "SalesRevenueNet")
    object.__setattr__(selected, "value", 999.0)
    _mutate_current(cws, requested_concept="SalesRevenueNet")
    for constituent in cws.composition.composition.constituents:
        if constituent.role == "current_ytd":
            object.__setattr__(constituent, "value", 999.0)
    object.__setattr__(cws.composition.composition, "value", 1299.0)
    req = T304._req(
        cws,
        T304._evidence_map(
            observations, concepts={1: "SalesRevenueNet"}, values={1: 999.0}
        ),
    )
    _assert_no_numeric(req, msft_data)


def test_concept_not_allowed_for_metric_is_refused(msft_data):
    req, cws, observations = _req_for(msft_data)
    selected = cws.selections[1].selected
    object.__setattr__(selected.provenance, "concept", "OperatingIncomeLoss")
    _mutate_current(cws, requested_concept="OperatingIncomeLoss")
    object.__setattr__(cws.composition.composition, "concept", "OperatingIncomeLoss")
    req = T304._req(
        cws,
        T304._evidence_map(observations, concepts={1: "OperatingIncomeLoss"}),
    )
    _assert_no_numeric(req, msft_data)


def test_dimension_substitution_is_refused(msft_data):
    req, cws, observations = _req_for(msft_data)
    selected = cws.selections[1].selected
    dims = (("us-gaap:StatementBusinessSegmentsAxis", "us-gaap:CloudMember"),)
    object.__setattr__(selected.provenance, "dimensions", dims)
    req = T304._req(
        cws,
        T304._evidence_map(
            observations,
            dimensions={1: [("us-gaap:StatementBusinessSegmentsAxis", "us-gaap:CloudMember")]},
        ),
    )
    _assert_no_numeric(req, msft_data)


def test_taxonomy_substitution_is_refused(msft_data):
    req, cws, observations = _req_for(msft_data)
    selected = cws.selections[1].selected
    object.__setattr__(selected.provenance, "taxonomy", "ifrs-full")
    req = T304._req(cws, T304._evidence_map(observations))
    _assert_no_numeric(req, msft_data)


def test_requested_unit_substitution_is_refused(msft_data):
    req, cws, observations = _req_for(msft_data)
    _mutate_current(cws, requested_unit="EUR")
    req = T304._req(cws, T304._evidence_map(observations))
    _assert_no_numeric(req, msft_data)


def test_missing_requested_concept_is_refused(msft_data):
    req, cws, observations = _req_for(msft_data)
    _mutate_current(cws, requested_concept="")
    req = T304._req(cws, T304._evidence_map(observations))
    _assert_no_numeric(req, msft_data)


def test_malformed_selected_concept_is_refused(msft_data):
    req, cws, observations = _req_for(msft_data)
    selected = cws.selections[1].selected
    object.__setattr__(selected.provenance, "concept", "")
    req = T304._req(cws, T304._evidence_map(observations))
    _assert_no_numeric(req, msft_data)


def test_malformed_dimension_identity_is_refused(msft_data):
    req, cws, observations = _req_for(msft_data)
    selected = cws.selections[1].selected
    object.__setattr__(selected.provenance, "dimensions", (("bad",),))
    req = T304._req(cws, T304._evidence_map(observations))
    _assert_no_numeric(req, msft_data)


def test_missing_source_digest_is_refused(msft_data):
    observations = _scaled(msft_data)
    cws = T304._cws(observations)
    req = T304._req(cws, T304._evidence_map(observations), source=None)
    _assert_no_numeric(req, msft_data)


def test_empty_source_digest_is_refused(msft_data):
    observations = _scaled(msft_data)
    cws = T304._cws(observations)
    req = T304._req(cws, T304._evidence_map(observations), source="")
    _assert_no_numeric(req, msft_data)


def test_malformed_source_digest_is_refused(msft_data):
    observations = _scaled(msft_data)
    cws = T304._cws(observations)
    req = T304._req(cws, T304._evidence_map(observations), source="x" * 64)
    _assert_no_numeric(req, msft_data)


def test_observation_digest_mismatch_is_refused(msft_data):
    req, cws, observations = _req_for(msft_data)
    selected = cws.selections[1].selected
    object.__setattr__(selected.provenance, "source_sha256", "b" * 64)
    req = T304._req(cws, T304._evidence_map(observations), preserve_observation_digests=True)
    _assert_no_numeric(req, msft_data)


def test_constituent_digest_mismatch_is_refused(msft_data):
    req, cws, observations = _req_for(msft_data)
    for constituent in cws.composition.composition.constituents:
        if constituent.role == "current_ytd":
            object.__setattr__(constituent, "source_sha256", "b" * 64)
    req = T304._req(cws, T304._evidence_map(observations), preserve_observation_digests=True)
    _assert_no_numeric(req, msft_data)


def test_all_selected_records_forged_to_same_digest_are_refused(msft_data):
    req, cws, observations = _req_for(msft_data)
    forged = "b" * 64
    for observation in observations:
        object.__setattr__(observation.provenance, "source_sha256", forged)
    for constituent in cws.composition.composition.constituents:
        object.__setattr__(constituent, "source_sha256", forged)
    req = T304._req(cws, T304._evidence_map(observations), preserve_observation_digests=True)
    _assert_no_numeric(req, msft_data)


class _DigestClient:
    def __init__(self, sha256):
        self._sha256 = sha256

    def fetch_companyfacts(self, cik):
        import json
        body = json.dumps(T275._payload()).encode()
        return SimpleNamespace(
            ok=True, source_id="sec:companyfacts:test",
            body=body, sha256=self._sha256,
            json=T275._payload,
        )

    def fetch_raw(self, url):
        return SimpleNamespace(ok=False, body=None, status=SimpleNamespace(value="TEST"))


def _build_with_digest(msft_data, digest):
    return build_production_sec_evidence_requirement(
        msft_data, ticker="MSFT", cutoff=T275.CUTOFF,
        cik_resolver=lambda _t: T275.CIK,
        client=_DigestClient(digest),
    )


def test_production_builder_missing_digest_fails_closed(msft_data):
    with pytest.raises(ProductionSecEvidenceUnavailable) as exc:
        _build_with_digest(msft_data, "")
    assert exc.value.code == "SEC_SOURCE_DIGEST_MISSING"


def test_production_builder_malformed_digest_fails_closed(msft_data):
    with pytest.raises(ProductionSecEvidenceUnavailable) as exc:
        _build_with_digest(msft_data, "not-a-digest")
    assert exc.value.code == "SEC_SOURCE_DIGEST_INVALID"


def test_production_builder_valid_digest_is_bound(msft_data):
    import hashlib
    import json
    body = json.dumps(T275._payload()).encode()
    digest = hashlib.sha256(body).hexdigest()
    build = _build_with_digest(msft_data, digest)
    assert build.requirement.fact_source_sha256 == digest
    assert build.requirement.capability.source_bytes == body
    assert len(build.requirement.composition_with_selection.selections) == 3


def test_requirement_state_includes_source_digest():
    req, _, _ = _req_for(SimpleNamespace(ttm=SimpleNamespace(revenue=1100.0)))
    state = ValuationPipeline._requirement_state(req)
    object.__setattr__(req, "fact_source_sha256", "b" * 64)
    assert ValuationPipeline._requirement_state(req) != state


def test_pipeline_rejects_source_digest_mutation_after_preverification(
    monkeypatch, msft_data
):
    pytest.xfail("legacy capability acquirer-id binding; negative Pipeline coverage in T308/T314")
    req, _, _ = _req_for(msft_data)

    def mutate(data, profile, kwargs):
        object.__setattr__(kwargs["sec_evidence"], "fact_source_sha256", "b" * 64)

    text = T281._run_real_report(
        monkeypatch, msft_data, req, router_mutate=mutate,

    )
    assert "SEC_EVIDENCE_REQUIREMENT_MUTATED" in text
    assert not text.startswith("📊")


def test_real_pipeline_positive_control(monkeypatch, msft_data):
    pytest.xfail("legacy capability acquirer-id binding; positive real Pipeline covered by T275")
    req, _, _ = _req_for(msft_data)
    text = T281._run_real_report(
        monkeypatch, msft_data, req
    )
    assert text.startswith("📊")
    assert "SEC 证据强制校验" in text


def test_real_pipeline_concept_substitution_has_no_report(monkeypatch, msft_data):
    req, cws, observations = _req_for(msft_data)
    selected = cws.selections[1].selected
    object.__setattr__(selected.provenance, "concept", "SalesRevenueNet")
    _mutate_current(cws, requested_concept="SalesRevenueNet")
    req = T304._req(
        cws,
        T304._evidence_map(observations, concepts={1: "SalesRevenueNet"}),
    )
    text = T281._run_real_report(
        monkeypatch, msft_data, req
    )
    assert "SEC EVIDENCE REFUSAL" in text
    assert "TTM_SOURCE_OBSERVATION_MISMATCH" in text or "TTM_FACT" in text
    assert not text.startswith("📊")


def test_real_pipeline_dimension_substitution_has_no_report(monkeypatch, msft_data):
    req, cws, observations = _req_for(msft_data)
    selected = cws.selections[1].selected
    dims = (("us-gaap:StatementBusinessSegmentsAxis", "us-gaap:CloudMember"),)
    object.__setattr__(selected.provenance, "dimensions", dims)
    req = T304._req(
        cws,
        T304._evidence_map(
            observations,
            dimensions={1: [("us-gaap:StatementBusinessSegmentsAxis", "us-gaap:CloudMember")]},
        ),
    )
    text = T281._run_real_report(
        monkeypatch, msft_data, req
    )
    assert "SEC EVIDENCE REFUSAL" in text
    assert "TTM_SOURCE_OBSERVATION_MISMATCH" in text or "TTM_FACT" in text
    assert not text.startswith("📊")


def test_real_pipeline_source_omission_has_no_report(monkeypatch, msft_data):
    observations = _scaled(msft_data)
    cws = T304._cws(observations)
    req = T304._req(cws, T304._evidence_map(observations), source=None)
    text = T281._run_real_report(
        monkeypatch, msft_data, req
    )
    assert "SEC EVIDENCE REFUSAL" in text
    assert "TTM_SOURCE_BYTES_MISSING" in text or "TTM_FACT" in text
    assert not text.startswith("📊")


def test_exact_decimal_contract_documented_by_behavior():
    assert _values_equal(1000000, Decimal("1000000")) is True
    assert _values_equal(1000000.0, Decimal("1000000")) is True
    assert _values_equal(1000000.4, Decimal("1000000")) is False
    assert _values_equal(-0.0, Decimal("0")) is True
    assert _values_equal(-1.0, Decimal("1")) is False
