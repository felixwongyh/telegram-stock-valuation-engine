"""T339 — capability payload v4 trust-bundle binding.

These tests sign and verify the exact serialized payload. They do not claim an
external attestation: v4 only binds a deterministic artifact-set digest.
"""
from __future__ import annotations

import dataclasses
import hashlib
import json
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from analysis.metric_reconciliation import CanonicalMetric
from analysis.sec_artifact_signer import _sign, verify_payload
from analysis.sec_ttm_composition import compose_ttm
from analysis.ttm_production_identity import (
    CAPABILITY_SCHEMA_V3,
    CAPABILITY_SCHEMA_V4,
    ProductionRequestIdentity,
    ProductionTtmCapability,
    _issue_test_capability,
    _payload,
    canonical_trust_bundle_sha256,
)
from tests.test_sec_ttm_composition import CUTOFF, _calendar_triple

BUNDLE = [("companyfacts", "a" * 64), ("instance", "b" * 64)]


def _wrapper():
    result = compose_ttm(_calendar_triple(), metric=CanonicalMetric.REVENUE, cutoff=CUTOFF)
    return SimpleNamespace(composition=result, selections=())


def _identity():
    return ProductionRequestIdentity(
        request_id="req-t339",
        ticker="TEST",
        cutoff=datetime(2026, 12, 28, tzinfo=UTC),
        metric=CanonicalMetric.REVENUE,
    )


def test_v4_payload_binds_digest_and_schema():
    digest = canonical_trust_bundle_sha256(BUNDLE)
    wrapper = _wrapper()
    payload = _payload(wrapper, _identity(), b"facts", hashlib.sha256(b"facts").hexdigest(),
                       trust_bundle_sha256=digest)
    document = json.loads(payload)
    assert document["schema"] == CAPABILITY_SCHEMA_V4
    assert document["trust_bundle_sha256"] == digest


def test_v3_payload_is_exactly_preserved_when_digest_is_empty():
    wrapper = _wrapper()
    payload = _payload(wrapper, _identity(), b"facts", hashlib.sha256(b"facts").hexdigest())
    document = json.loads(payload)
    assert document["schema"] == CAPABILITY_SCHEMA_V3
    assert "trust_bundle_sha256" not in document


def test_v4_mac_verifies_and_removing_digest_invalidates_it():
    digest = canonical_trust_bundle_sha256(BUNDLE)
    wrapper = _wrapper()
    sha = hashlib.sha256(b"facts").hexdigest()
    payload = _payload(wrapper, _identity(), b"facts", sha, trust_bundle_sha256=digest)
    mac, epoch = _sign(payload)
    assert verify_payload(payload, mac, epoch)

    without = _payload(wrapper, _identity(), b"facts", sha)
    assert not verify_payload(without, mac, epoch)


def test_digest_mutation_invalidates_signed_capability():
    digest = canonical_trust_bundle_sha256(BUNDLE)
    wrapper = _wrapper()
    sha = hashlib.sha256(b"facts").hexdigest()
    capability = _issue_test_capability(
        wrapper, request_identity=_identity(), source_bytes=b"facts", source_sha256=sha,
        trust_bundle_sha256=digest,
    )
    payload = _payload(wrapper, _identity(), b"facts", sha, trust_bundle_sha256=digest)
    mac, epoch = _sign(payload)
    assert verify_payload(payload, mac, epoch)

    mutated = dataclasses.replace(capability, trust_bundle_sha256="c" * 64)
    mutated_payload = _payload(wrapper, _identity(), b"facts", sha,
                               trust_bundle_sha256=mutated.trust_bundle_sha256)
    assert not verify_payload(mutated_payload, mac, epoch)


def test_trust_bundle_digest_is_order_independent_but_content_bound():
    first = canonical_trust_bundle_sha256(BUNDLE)
    second = canonical_trust_bundle_sha256(list(reversed(BUNDLE)))
    assert first == second
    assert first != canonical_trust_bundle_sha256([("companyfacts", "a" * 64),
                                                   ("instance", "c" * 64)])


@pytest.mark.parametrize("bad", [
    [],
    [("unknown", "a" * 64)],
    [("instance", "A" * 64)],
    [("instance", "a" * 63)],
    [("instance", "g" * 64)],
    [("instance", "a" * 64), ("instance", "b" * 64)],
    [("instance",)],
])
def test_malformed_trust_bundles_are_refused(bad):
    with pytest.raises(ValueError):
        canonical_trust_bundle_sha256(bad)


def test_test_only_authorization_class_is_still_mac_bound_in_v4():
    digest = canonical_trust_bundle_sha256(BUNDLE)
    wrapper = _wrapper()
    sha = hashlib.sha256(b"facts").hexdigest()
    cap = _issue_test_capability(
        wrapper, request_identity=_identity(), source_bytes=b"facts", source_sha256=sha,
        trust_bundle_sha256=digest,
    )
    assert cap.test_only is True
    assert cap.trust_bundle_sha256 == digest
    signed = _payload(wrapper, _identity(), b"facts", sha, test_only=True,
                      trust_bundle_sha256=digest)
    forged = _payload(wrapper, _identity(), b"facts", sha, test_only=False,
                      trust_bundle_sha256=digest)
    mac, epoch = _sign(signed)
    assert verify_payload(signed, mac, epoch)
    assert not verify_payload(forged, mac, epoch)
    assert signed != forged


def test_production_capability_exposes_no_unsigned_boolean_authorization():
    cap = ProductionTtmCapability(
        mac="m", epoch="1", request_identity=_identity(), source_bytes=b"facts",
        source_sha256=hashlib.sha256(b"facts").hexdigest(),
        trust_bundle_sha256=canonical_trust_bundle_sha256(BUNDLE),
    )
    assert not hasattr(cap, "fiscal_progression_ok")
    assert not hasattr(cap, "authorized")
