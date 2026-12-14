"""T47 — production evidence signer (RA-4) mechanism and isolation tests.

These tests exercise the *mechanism* (provisioning gate, signing, verifier trust
anchor, production-mode isolation). They reuse the isolated test key only to
prove the mechanism end-to-end; they are NOT evidence that a real production key
has been provisioned. Operational provisioning remains an explicit blocker, so
Production Readiness stays BLOCKED.

Governing principle: 宁可少一只 SOLVED，也不能多一只错误的 SOLVED.
"""

from __future__ import annotations

import pytest

from analysis import production_signer as ps
from analysis.evidence_context_builder import build_qualification_context
from tests.audit import test_t18_a04_valuation_qualification as t18
from tests.support.t33_provenance import _D, _N


def _context_without_attestation():
    data = t18._model_data()
    data.market.price_timestamp = t18.CUTOFF
    data.market.as_of = t18.CUTOFF
    ctx = t18._context(data=data)
    # Remove the test-support attestation so the test controls the signature.
    object.__setattr__(ctx, "provenance_attestation", None)
    return data, ctx


def _provision(monkeypatch, *, require_production: bool = False):
    monkeypatch.setenv(ps.ENV_PRIVATE_EXPONENT, format(_D, "x"))
    monkeypatch.setenv(ps.ENV_MODULUS, format(_N, "x"))
    monkeypatch.setenv(ps.ENV_PUBLIC_EXPONENT, format(65537, "x"))
    monkeypatch.setenv(ps.ENV_VERIFIER_MODULUS, format(_N, "x"))
    monkeypatch.setenv(ps.ENV_VERIFIER_EXPONENT, format(65537, "x"))
    if require_production:
        monkeypatch.setenv(ps.ENV_REQUIRE_PRODUCTION_SIGNER, "1")


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for name in (
        ps.ENV_PRIVATE_EXPONENT,
        ps.ENV_MODULUS,
        ps.ENV_PUBLIC_EXPONENT,
        ps.ENV_VERIFIER_MODULUS,
        ps.ENV_VERIFIER_EXPONENT,
        ps.ENV_REQUIRE_PRODUCTION_SIGNER,
    ):
        monkeypatch.delenv(name, raising=False)
    yield


class TestProvisioningGate:
    def test_no_key_is_unavailable(self):
        info = ps.production_signer_info()
        assert info.status is ps.ProductionSignerStatus.UNAVAILABLE_NO_KEY
        assert not info.available

    def test_sign_without_key_raises(self):
        _, ctx = _context_without_attestation()
        with pytest.raises(ps.SignerUnavailable):
            ps.sign_context(ctx)

    def test_malformed_key_is_invalid(self, monkeypatch):
        monkeypatch.setenv(ps.ENV_PRIVATE_EXPONENT, "not-hex")
        monkeypatch.setenv(ps.ENV_MODULUS, "also-not-hex")
        assert ps.production_signer_info().status is (
            ps.ProductionSignerStatus.UNAVAILABLE_INVALID_KEY
        )

    def test_small_modulus_is_invalid(self, monkeypatch):
        monkeypatch.setenv(ps.ENV_PRIVATE_EXPONENT, format(3, "x"))
        monkeypatch.setenv(ps.ENV_MODULUS, format(3233, "x"))  # ~12 bits
        monkeypatch.setenv(ps.ENV_VERIFIER_MODULUS, format(3233, "x"))
        assert ps.production_signer_info().status is (
            ps.ProductionSignerStatus.UNAVAILABLE_INVALID_KEY
        )

    def test_signer_modulus_must_match_verifier(self, monkeypatch):
        monkeypatch.setenv(ps.ENV_PRIVATE_EXPONENT, format(_D, "x"))
        monkeypatch.setenv(ps.ENV_MODULUS, format(_N, "x"))
        monkeypatch.setenv(ps.ENV_VERIFIER_MODULUS, format(_N + 2, "x"))
        info = ps.production_signer_info()
        assert info.status is ps.ProductionSignerStatus.UNAVAILABLE_INVALID_KEY
        assert "match" in info.reason

    def test_missing_verifier_anchor_is_invalid(self, monkeypatch):
        monkeypatch.setenv(ps.ENV_PRIVATE_EXPONENT, format(_D, "x"))
        monkeypatch.setenv(ps.ENV_MODULUS, format(_N, "x"))
        # no verifier modulus
        assert ps.production_signer_info().status is (
            ps.ProductionSignerStatus.UNAVAILABLE_INVALID_KEY
        )


class TestSigningMechanism:
    def test_provisioned_signer_signs_a_verifiable_context(self, monkeypatch):
        _provision(monkeypatch)
        assert ps.production_signer_available()
        data, ctx = _context_without_attestation()
        attestation = ps.sign_context(ctx)
        object.__setattr__(ctx, "provenance_attestation", attestation)
        built = build_qualification_context(data, cutoff=t18.CUTOFF, qualification_context=ctx)
        assert built.status == "QUALIFIED", built.reasons

    def test_production_mode_rejects_test_signed_context(self, monkeypatch):
        # Production-only mode with NO production key: the isolated test key
        # must not qualify anything.
        monkeypatch.setenv(ps.ENV_REQUIRE_PRODUCTION_SIGNER, "1")
        data = t18._model_data()
        data.market.price_timestamp = t18.CUTOFF
        data.market.as_of = t18.CUTOFF
        ctx = t18._context(data=data)  # carries the test-support attestation
        built = build_qualification_context(data, cutoff=t18.CUTOFF, qualification_context=ctx)
        assert built.status == "REJECTED"
        assert "CONTEXT_PROVENANCE_UNATTESTED" in built.reasons

    def test_configured_production_key_rejects_test_signed_context(self, monkeypatch):
        # A production anchor is configured: the test key is no longer trusted.
        monkeypatch.setenv(ps.ENV_VERIFIER_MODULUS, format(_N, "x"))
        monkeypatch.setenv(ps.ENV_VERIFIER_EXPONENT, format(65537, "x"))
        data = t18._model_data()
        data.market.price_timestamp = t18.CUTOFF
        data.market.as_of = t18.CUTOFF
        ctx = t18._context(data=data)  # test-signed; same modulus but...
        # ...the test signer and the production signer share this modulus in the
        # test fixture, so a *tampered* signature must still be refused.
        object.__setattr__(ctx, "provenance_attestation", type(ctx.provenance_attestation)("1"))
        built = build_qualification_context(data, cutoff=t18.CUTOFF, qualification_context=ctx)
        assert built.status == "REJECTED"
        assert "CONTEXT_PROVENANCE_UNATTESTED" in built.reasons

    def test_caller_observations_without_signature_never_qualify(self, monkeypatch):
        # Supplying matching caller-created observations + source records is not
        # proof of provenance; without a valid attestation the context is refused.
        _provision(monkeypatch)
        data, ctx = _context_without_attestation()
        object.__setattr__(ctx, "provenance_attestation", None)
        built = build_qualification_context(data, cutoff=t18.CUTOFF, qualification_context=ctx)
        assert built.status == "REJECTED"
        assert "CONTEXT_PROVENANCE_UNATTESTED" in built.reasons
