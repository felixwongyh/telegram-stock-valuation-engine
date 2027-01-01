"""T345 — capability composition-mode MAC binding adversarial tests."""
from __future__ import annotations

import dataclasses
import json

import pytest

from analysis.sec_evidence_gate import enforce_production_sec_evidence
from analysis.ttm_production_identity import _payload
from analysis.sec_ttm_integration import TtmIntegrationMode
from tests.test_t343_h1_real_gate import EXPECTED_TTM, _build


def _replace_mode(req, mode):
    cws = dataclasses.replace(req.composition_with_selection, mode=mode)
    return dataclasses.replace(req, composition_with_selection=cws)


def _enforce(req, ctx):
    return enforce_production_sec_evidence(
        req,
        expected_ttm_value=EXPECTED_TTM,
        expected_request_identity=req.capability.request_identity,
        request_context=ctx,
    )


def test_payload_binds_composition_mode(monkeypatch):
    build, _ctx, _transport = _build(monkeypatch)
    req = build.requirement
    document = json.loads(
        _payload(
            req.composition_with_selection,
            req.capability.request_identity,
            req.capability.source_bytes,
            req.capability.source_sha256,
            fiscal_proof_digest=req.capability.fiscal_proof_digest,
        )
    )
    assert document["composition_mode"] == "CURRENT"


def test_unchanged_current_mode_remains_valid(monkeypatch):
    build, ctx, _transport = _build(monkeypatch)
    decision = _enforce(build.requirement, ctx)
    assert decision.qualified is True
    assert decision.ttm_value == pytest.approx(EXPECTED_TTM)


def test_changed_mode_invalidates_mac(monkeypatch):
    build, ctx, _transport = _build(monkeypatch)
    req = _replace_mode(build.requirement, TtmIntegrationMode.BACKTEST)
    decision = _enforce(req, ctx)
    assert decision.qualified is False
    assert decision.ttm_value is None


def test_missing_mode_is_refused(monkeypatch):
    build, ctx, _transport = _build(monkeypatch)
    req = _replace_mode(build.requirement, None)
    decision = _enforce(req, ctx)
    assert decision.qualified is False
    assert decision.ttm_value is None
    assert decision.refusal == "TTM_CAPABILITY_INVALID"


def test_unknown_mode_is_refused(monkeypatch):
    build, ctx, _transport = _build(monkeypatch)
    req = _replace_mode(build.requirement, "UNKNOWN")
    decision = _enforce(req, ctx)
    assert decision.qualified is False
    assert decision.ttm_value is None
    assert decision.refusal == "TTM_CAPABILITY_INVALID"
