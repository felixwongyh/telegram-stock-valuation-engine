"""T161/T165 — verifier trust-anchor regression tests (the REAL verifier).

These tests exercise the *production* ``_trusted_public_key`` (captured at import,
before the conftest monkeypatch is installed), so they prove the production trust
behaviour, not the test-only injection.

The verifier trusts ONLY a provisioned production anchor
(``UVE_ATTESTATION_PUBLIC_MODULUS``) and never the known-compromised test modulus.
"""

from __future__ import annotations

import os

import pytest

# Captured at import time — the original, un-patched production verifier.
from analysis.evidence_context_builder import _trusted_public_key as real_trusted_public_key
from tests.support.t33_provenance import TEST_PUBLIC_KEY as _EPHEMERAL_PUBLIC_KEY

_ENVS = (
    "UVE_ATTESTATION_PUBLIC_MODULUS",
    "UVE_ATTESTATION_PUBLIC_EXPONENT",
    "UVE_REQUIRE_PRODUCTION_SIGNER",
    "UVE_TRUST_TEST_ATTESTATION_KEY",
    "UVE_EVIDENCE_SIGNING_KEY",
    "UVE_EVIDENCE_SIGNING_MODULUS",
    "UVE_EVIDENCE_SIGNING_PUBLIC_EXPONENT",
)


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for name in _ENVS:
        monkeypatch.delenv(name, raising=False)


def test_default_trusts_no_key():
    assert real_trusted_public_key() is None


def test_old_opt_in_env_does_not_trust_test_key(monkeypatch):
    monkeypatch.setenv("UVE_TRUST_TEST_ATTESTATION_KEY", "1")
    assert real_trusted_public_key() is None


def test_explicit_anchor_trusts_that_key(monkeypatch):
    n, e = _EPHEMERAL_PUBLIC_KEY
    monkeypatch.setenv("UVE_ATTESTATION_PUBLIC_MODULUS", format(n, "x"))
    monkeypatch.setenv("UVE_ATTESTATION_PUBLIC_EXPONENT", format(e, "x"))
    assert real_trusted_public_key() == (n, e)


def test_malformed_production_anchor_fails_closed(monkeypatch):
    monkeypatch.setenv("UVE_ATTESTATION_PUBLIC_MODULUS", "not-a-hex-modulus")
    assert real_trusted_public_key() is None


def test_known_compromised_modulus_is_rejected(monkeypatch):
    from analysis.evidence_context_builder import _KNOWN_COMPROMISED_TEST_MODULUS

    monkeypatch.setenv("UVE_ATTESTATION_PUBLIC_MODULUS", format(_KNOWN_COMPROMISED_TEST_MODULUS, "x"))
    monkeypatch.setenv("UVE_ATTESTATION_PUBLIC_EXPONENT", "10001")
    assert real_trusted_public_key() is None


def test_production_only_mode_rejects_trust_without_anchor(monkeypatch):
    monkeypatch.setenv("UVE_TRUST_TEST_ATTESTATION_KEY", "1")
    monkeypatch.setenv("UVE_REQUIRE_PRODUCTION_SIGNER", "1")
    assert real_trusted_public_key() is None


def test_no_env_leakage_between_tests():
    # The conftest injection must not leave production-anchor env vars set.
    assert os.environ.get("UVE_TRUST_TEST_ATTESTATION_KEY") is None
    assert os.environ.get("UVE_ATTESTATION_PUBLIC_MODULUS") is None
