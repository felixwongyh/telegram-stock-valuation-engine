"""T343 H-1: real-SEC production capability issuance must reach the Gate.

The positive path deliberately uses the production builder (``client=None``), the
real DECK fixture bytes, and the production Gate. The negative control keeps a
valid MAC but binds a false artifact-bundle digest; the Gate must independently
derive the true bundle from its own acquisitions and refuse with no numeric TTM.
"""
from __future__ import annotations

import dataclasses
import hashlib
import re
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from analysis.metric_reconciliation import CanonicalMetric
from analysis.production_sec_evidence import build_production_sec_evidence_requirement
from analysis.sec_evidence_gate import enforce_production_sec_evidence
from analysis.ttm_production_identity import (
    ProductionTtmCapability,
    _payload,
    new_production_issuance_context,
)
from data.sec_edgar_client import SecFetchStatus, SecOutcome
from tests import _f8_sec_fixtures as fx

CIK = "0000910521"
CUR = "0000910521-26-000022"
CUTOFF = datetime(2026, 10, 29, tzinfo=UTC)
EXPECTED_TTM = 5_527_289_000.0


class _FixtureTransport:
    @staticmethod
    def _accession(url: str) -> str:
        match = re.search(r"/data/[^/]+/([0-9]{18})/", url)
        if not match:
            raise AssertionError(f"no accession in SEC URL: {url}")
        digits = match.group(1)
        return f"{digits[:10]}-{digits[10:12]}-{digits[12:]}"

    @staticmethod
    def _outcome(url: str, body: bytes) -> SecOutcome:
        return SecOutcome(
            status=SecFetchStatus.OK,
            url=url,
            source_id="fixture",
            body=body,
            sha256=hashlib.sha256(body).hexdigest(),
            http_status=200,
        )

    def fetch_companyfacts(self, cik: str) -> SecOutcome:
        return self._outcome(
            f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json",
            fx.companyfacts(cik),
        )

    def fetch_raw_bounded(self, url: str, **kwargs: object) -> SecOutcome:
        if "/submissions/" in url:
            body = fx.submissions(CIK)
        elif url.endswith("/index.json"):
            body = fx.index(self._accession(url))
        else:
            accession = self._accession(url)
            body = fx.fetch_for(CIK, accession)(url)
        return self._outcome(url, body)


def _build(monkeypatch):
    import data.sec_edgar_client as sec_client
    from tests._sec_authorized_transport import configure_controlled_tls_env

    configure_controlled_tls_env(monkeypatch)
    transport = _FixtureTransport()
    # T356: use the genuine production factory, not a monkeypatched factory.
    # The fixture transport is attached to the authorized client's acquisition
    # methods only; the transport identity/policy remains factory-authorized.
    client = sec_client.build_production_sec_client()
    client.fetch_companyfacts = transport.fetch_companyfacts
    client.fetch_raw_bounded = transport.fetch_raw_bounded
    monkeypatch.setattr(sec_client, "build_production_sec_client", lambda **kwargs: client)
    data = SimpleNamespace(
        ttm=SimpleNamespace(currency="USD"),
        market=SimpleNamespace(currency="USD"),
        ticker="DECK",
    )
    ctx = new_production_issuance_context(
        ticker="DECK", cutoff=CUTOFF, metric=CanonicalMetric.REVENUE,
    )
    build = build_production_sec_evidence_requirement(
        data,
        ticker="DECK",
        cutoff=CUTOFF,
        cik_resolver=lambda _ticker: CIK,
        issuance_context=ctx,
    )
    return build, ctx, transport


def test_real_deck_production_capability_qualifies(monkeypatch):
    build, ctx, _transport = _build(monkeypatch)
    assert build.requirement.composition_with_selection.composition is not None
    assert build.composition.composition.composition.value == pytest.approx(EXPECTED_TTM)
    assert build.requirement.capability is not None
    assert build.requirement.capability.test_only is False
    assert build.requirement.capability.trust_bundle_sha256

    decision = enforce_production_sec_evidence(
        build.requirement,
        expected_ttm_value=EXPECTED_TTM,
        expected_request_identity=build.request_identity,
        request_context=ctx,
    )
    assert decision.enforced is True
    assert decision.qualified is True, decision.as_dict()
    assert decision.ttm_value == pytest.approx(EXPECTED_TTM)


def test_valid_mac_over_false_bundle_is_refused(monkeypatch):
    build, ctx, _transport = _build(monkeypatch)
    capability = build.requirement.capability
    assert isinstance(capability, ProductionTtmCapability)

    false_bundle = "f" * 64
    from analysis.sec_artifact_signer import _sign

    mac, epoch = _sign(_payload(
        build.requirement.composition_with_selection,
        capability.request_identity,
        capability.source_bytes,
        capability.source_sha256,
        capability.acquirer_state,
        ctx.nonce,
        capability.acquirer_token_hash,
        ctx.acquirer_id,
        capability.test_only,
        capability.fiscal_proof_digest,
        false_bundle,
    ))
    forged = dataclasses.replace(
        capability, mac=mac, epoch=epoch, trust_bundle_sha256=false_bundle,
    )
    requirement = dataclasses.replace(build.requirement, capability=forged)
    decision = enforce_production_sec_evidence(
        requirement,
        expected_ttm_value=EXPECTED_TTM,
        expected_request_identity=build.request_identity,
        request_context=ctx,
    )
    assert decision.enforced is True
    assert decision.qualified is False
    assert decision.refusal == "TTM_TRUST_BUNDLE_MISMATCH"
    assert decision.ttm_value is None


def test_forged_mac_never_qualifies(monkeypatch):
    build, ctx, _transport = _build(monkeypatch)
    capability = build.requirement.capability
    forged = dataclasses.replace(capability, mac="0" * 64)
    requirement = dataclasses.replace(build.requirement, capability=forged)
    decision = enforce_production_sec_evidence(
        requirement,
        expected_ttm_value=EXPECTED_TTM,
        expected_request_identity=build.request_identity,
        request_context=ctx,
    )
    assert decision.qualified is False
    assert decision.ttm_value is None


def test_test_only_capability_cannot_be_promoted(monkeypatch):
    build, ctx, transport = _build(monkeypatch)
    # A caller-supplied transport is the test seam: the builder must mint a
    # test-only capability, and the Gate must never accept it as production.
    data = SimpleNamespace(
        ttm=SimpleNamespace(currency="USD"),
        market=SimpleNamespace(currency="USD"),
        ticker="DECK",
    )
    from data.sec_edgar_client import test_sec_seam

    with test_sec_seam():
        test_build = build_production_sec_evidence_requirement(
            data,
            ticker="DECK",
            cutoff=CUTOFF,
            cik_resolver=lambda _ticker: CIK,
            client=transport,
            issuance_context=ctx,
        )
    assert test_build.requirement.capability.test_only is True
    decision = enforce_production_sec_evidence(
        test_build.requirement,
        expected_ttm_value=EXPECTED_TTM,
        expected_request_identity=test_build.request_identity,
        request_context=ctx,
    )
    assert decision.qualified is False
    assert decision.refusal == "TTM_CAPABILITY_TEST_ONLY"
    assert decision.ttm_value is None
