"""T322 — decisive test-issuer promotion regression and cross-issuer invariant.

Closes the two T321 audit amendments:

1. A test-only capability promoted via ``dataclasses.replace`` or
   ``object.__setattr__`` fails at production MAC/issuer verification
   (``TTM_CAPABILITY_INVALID``), not at an incidental source/context check.
2. The test issuer is a genuinely separate key: a test MAC never verifies
   under the production issuer, and a production MAC does.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json

import pytest

import analysis.sec_artifact_signer as signer
from analysis.ttm_production_identity import _rederive_source_observations, verify_capability

import tests.test_t320_test_authority as T320

# Fields that must be identical between the issued test capability and its
# promoted copy, so that any refusal can only come from the signed MAC/issuer.
_PROMOTION_FIELDS = (
    "request_identity",
    "source_bytes",
    "source_sha256",
    "fiscal_progression_ok",
    "acquirer_state",
    "acquirer_token_hash",
    "mac",
    "epoch",
)


def _verify_direct(req, cap):
    return verify_capability(
        cap,
        req.composition_with_selection,
        expected_request_identity=req.capability.request_identity,
        expected_source_sha256=req.capability.source_sha256,
        expected_fiscal_progression_ok=True,
        expected_acquirer_state=req.capability.acquirer_state,
        expected_context_nonce=req._test_context.nonce,
        expected_acquirer_token_hash=req.capability.acquirer_token_hash,
        expected_acquirer_id=id(req.acquirer),
    )


def test_promoted_test_capability_fails_at_mac_not_source(msft_data):
    req = T320._req(msft_data)

    # Preconditions: the fixture's source payload, digest, request context and
    # fiscal state are genuinely valid — the production capability qualifies.
    production = T320._decide(req, msft_data)
    assert production.qualified is True
    assert production.ttm_value == pytest.approx(float(msft_data.ttm.revenue))

    cap = T320._test_cap(req)
    assert cap.test_only is True
    assert cap.source_bytes  # non-empty, extractable source payload
    parsed = json.loads(cap.source_bytes.decode("utf-8"))
    assert parsed.get("facts")
    assert hashlib.sha256(cap.source_bytes).hexdigest() == cap.source_sha256
    extraction, keys = _rederive_source_observations(
        parsed, cap.source_sha256, req.composition_with_selection,
    )
    assert extraction.observations
    assert keys

    unmodified = T320._decide(T320._with_cap(req, cap), msft_data)
    assert unmodified.qualified is False
    assert unmodified.ttm_value is None
    assert unmodified.refusal == "TTM_CAPABILITY_TEST_ONLY"

    promoted = dataclasses.replace(cap, test_only=False)
    for name in _PROMOTION_FIELDS:
        assert getattr(promoted, name) == getattr(cap, name), name
    assert promoted.test_only is False

    decision = T320._decide(T320._with_cap(req, promoted), msft_data)
    assert decision.qualified is False
    assert decision.ttm_value is None
    assert decision.refusal == "TTM_CAPABILITY_INVALID"

    ok, code, detail = _verify_direct(req, promoted)
    assert ok is False
    assert code == "TTM_CAPABILITY_INVALID"
    assert "MAC" in detail or "epoch" in detail


def test_setattr_promoted_test_capability_fails_at_mac_not_source(msft_data):
    req = T320._req(msft_data)
    assert T320._decide(req, msft_data).qualified is True

    cap = T320._test_cap(req)
    original = {name: getattr(cap, name) for name in _PROMOTION_FIELDS}
    object.__setattr__(cap, "test_only", False)

    for name, value in original.items():
        assert getattr(cap, name) == value, name

    decision = T320._decide(T320._with_cap(req, cap), msft_data)
    assert decision.qualified is False
    assert decision.ttm_value is None
    assert decision.refusal == "TTM_CAPABILITY_INVALID"

    ok, code, detail = _verify_direct(req, cap)
    assert (ok, code) == (False, "TTM_CAPABILITY_INVALID")
    assert "MAC" in detail or "epoch" in detail


def test_issuer_objects_are_distinct():
    assert signer._ISSUER is not signer._TEST_ISSUER


def test_test_mac_never_verifies_under_production_issuer():
    payload = b"t322-deterministic-cross-issuer-payload"
    mac, epoch = signer._sign_test(payload)
    # The test issuer itself accepts its own MAC ...
    assert signer._TEST_ISSUER.verify(payload, mac, epoch) is True
    # ... but the production verification path must reject it.
    assert signer.verify_payload(payload, mac, epoch) is False
    assert signer._ISSUER.verify(payload, mac, epoch) is False


def test_production_mac_verifies_under_production_issuer():
    payload = b"t322-deterministic-cross-issuer-payload"
    mac, epoch = signer._sign(payload)
    assert signer.verify_payload(payload, mac, epoch) is True
    assert signer._ISSUER.verify(payload, mac, epoch) is True
    # And the test issuer must not accept a production MAC either.
    assert signer._TEST_ISSUER.verify(payload, mac, epoch) is False
