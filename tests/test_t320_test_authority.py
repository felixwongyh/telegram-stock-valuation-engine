"""T320 — test-authority promotion and acquirer-wrapper spoofing regressions."""

from __future__ import annotations

import dataclasses

import pytest

from analysis.sec_evidence_gate import enforce_production_sec_evidence
from analysis.ttm_production_identity import _issue_test_capability

import tests.test_t281_requirement_mutation_guard as T281
import tests.test_t304_ttm_fact_verification as T304
import tests.test_t306_ttm_identity_digest as T306


def _req(data):
    obs = T306._scaled(data)
    cws = T304._cws(obs)
    return T304._req(cws, T304._evidence_map(obs))


def _decide(req, data):
    return enforce_production_sec_evidence(
        req, expected_ttm_value=float(data.ttm.revenue),
        expected_request_identity=req.capability.request_identity,
        request_context=getattr(req, "_test_context", None),
    )


def _test_cap(req):
    ctx = req._test_context
    return _issue_test_capability(
        req.composition_with_selection,
        request_identity=req.capability.request_identity,
        source_bytes=req.capability.source_bytes,
        source_sha256=req.capability.source_sha256,
        fiscal_progression_ok=True,
        acquirer_state=req.capability.acquirer_state,
        context_nonce=ctx.nonce,
        acquirer_token_hash=req.capability.acquirer_token_hash,
        acquirer_id=id(req.acquirer),
    )


def _with_cap(req, cap):
    bad = dataclasses.replace(req, capability=cap)
    object.__setattr__(bad, "_test_context", getattr(req, "_test_context", None))
    return bad


@pytest.mark.parametrize("mode", ["direct", "replace", "setattr"])
def test_test_only_capability_cannot_be_promoted(msft_data, mode):
    req = _req(msft_data)
    cap = _test_cap(req)
    if mode == "replace":
        cap = dataclasses.replace(cap, test_only=False)
    elif mode == "setattr":
        object.__setattr__(cap, "test_only", False)
    decision = _decide(_with_cap(req, cap), msft_data)
    assert decision.qualified is False
    assert decision.ttm_value is None
    assert decision.refusal == "TTM_CAPABILITY_TEST_ONLY" if mode == "direct" else "TTM_CAPABILITY_INVALID"


def test_test_only_capability_promotion_suppresses_downstream(msft_data):
    req = _req(msft_data)
    promoted = dataclasses.replace(_test_cap(req), test_only=False)
    T306._assert_no_numeric(_with_cap(req, promoted), msft_data)


def test_manually_constructed_capability_cannot_qualify(msft_data):
    req = _req(msft_data)
    cap = dataclasses.replace(req.capability, mac="0" * 64, epoch="0" * 32)
    decision = _decide(_with_cap(req, cap), msft_data)
    assert decision.qualified is False
    assert decision.ttm_value is None


def test_test_signer_cannot_mint_production_authority(msft_data):
    req = _req(msft_data)
    cap = _test_cap(req)
    # Even if the authorization field is removed, the test issuer's MAC does
    # not verify under the production issuer.
    promoted = dataclasses.replace(cap, test_only=False)
    decision = _decide(_with_cap(req, promoted), msft_data)
    assert decision.qualified is False
    assert decision.ttm_value is None
    assert decision.refusal == "TTM_CAPABILITY_INVALID"


def test_mutating_signed_fields_invalidates_capability(msft_data):
    req = _req(msft_data)
    for field, value in [
        ("source_sha256", "0" * 64),
        ("source_bytes", b"{}"),
        ("acquirer_token_hash", "0" * 64),
    ]:
        cap = dataclasses.replace(req.capability, **{field: value})
        decision = _decide(_with_cap(req, cap), msft_data)
        assert decision.qualified is False
        assert decision.ttm_value is None


def test_production_capability_remains_valid(msft_data):
    req = _req(msft_data)
    decision = _decide(req, msft_data)
    assert decision.qualified is True
    assert decision.ttm_value == pytest.approx(float(msft_data.ttm.revenue))


def test_forged_snapshot_wrapper_with_custom_acquire_is_refused(msft_data):
    from analysis.production_sec_evidence import SnapshotSecEvidenceAcquirer
    req = _req(msft_data)
    wrapper = SnapshotSecEvidenceAcquirer(req.acquirer)
    wrapper.acquire = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("forged acquire"))
    bad = dataclasses.replace(req, acquirer=wrapper)
    object.__setattr__(bad, "_test_context", getattr(req, "_test_context", None))
    decision = _decide(bad, msft_data)
    assert decision.qualified is False
    assert decision.ttm_value is None
    assert decision.refusal in {"TTM_ACQUIRER_MISMATCH", "TTM_CAPABILITY_INVALID"}


def test_forged_snapshot_wrapper_cannot_reuse_base_authority(msft_data):
    from analysis.production_sec_evidence import SnapshotSecEvidenceAcquirer
    req = _req(msft_data)
    wrapper = SnapshotSecEvidenceAcquirer(req.acquirer)
    wrapper._base = req.acquirer
    wrapper.acquire = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("forged acquire"))
    bad = dataclasses.replace(req, acquirer=wrapper)
    object.__setattr__(bad, "_test_context", getattr(req, "_test_context", None))
    decision = _decide(bad, msft_data)
    assert decision.qualified is False
    assert decision.ttm_value is None


def test_promoted_test_capability_is_refused_at_pipeline_report(monkeypatch, msft_data):
    req = _req(msft_data)
    promoted = dataclasses.replace(_test_cap(req), test_only=False)
    bad = _with_cap(req, promoted)
    text = T281._run_real_report(monkeypatch, msft_data, bad)
    assert "SEC EVIDENCE REFUSAL" in text
    assert "TTM_CAPABILITY_INVALID" in text
    assert "211915000000" not in text
    assert not text.startswith("📊")


def test_forged_wrapper_is_refused_at_pipeline_report(monkeypatch, msft_data):
    from analysis.production_sec_evidence import SnapshotSecEvidenceAcquirer
    req = _req(msft_data)
    wrapper = SnapshotSecEvidenceAcquirer(req.acquirer)
    wrapper._base = req.acquirer
    wrapper.acquire = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("forged acquire"))
    bad = dataclasses.replace(req, acquirer=wrapper)
    object.__setattr__(bad, "_test_context", getattr(req, "_test_context", None))
    text = T281._run_real_report(monkeypatch, msft_data, bad)
    assert "SEC EVIDENCE REFUSAL" in text
    assert "211915000000" not in text
    assert not text.startswith("📊")


def test_test_capability_toggle_roundtrip_never_authorizes(msft_data):
    req = _req(msft_data)
    cap = _test_cap(req)
    for flag in (False, True, False):
        object.__setattr__(cap, "test_only", flag)
        decision = _decide(_with_cap(req, cap), msft_data)
        assert decision.qualified is False
        assert decision.ttm_value is None
