"""T161/T163 — verifier trust-anchor regression tests.

The verifier trusts ONLY a provisioned production anchor
(``UVE_ATTESTATION_PUBLIC_MODULUS``). There is no built-in test key and no
``UVE_TRUST_TEST_ATTESTATION_KEY`` opt-in. The compromised test key is trusted
only when tests explicitly provision its public modulus as the anchor
(``tests/conftest.py``).
"""

from __future__ import annotations

import os
from types import SimpleNamespace

import pytest

from analysis import evidence_context_builder as ecb
from analysis.evidence_context_builder import ProvenanceAttestation
from tests.support.t33_provenance import _N as TEST_KEY_MODULUS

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
    # Override the conftest anchor so each test controls trust explicitly.
    for name in _ENVS:
        monkeypatch.delenv(name, raising=False)


def test_default_trusts_no_key():
    assert ecb._trusted_public_key() is None


def test_old_opt_in_env_does_not_trust_test_key(monkeypatch):
    # The removed UVE_TRUST_TEST_ATTESTATION_KEY opt-in must be completely inert.
    monkeypatch.setenv("UVE_TRUST_TEST_ATTESTATION_KEY", "1")
    assert ecb._trusted_public_key() is None
    assert ProvenanceAttestation("abcdef0123").verify(SimpleNamespace()) is False


def test_explicit_anchor_trusts_test_key(monkeypatch):
    monkeypatch.setenv("UVE_ATTESTATION_PUBLIC_MODULUS", format(TEST_KEY_MODULUS, "x"))
    monkeypatch.setenv("UVE_ATTESTATION_PUBLIC_EXPONENT", "10001")  # hex 65537
    assert ecb._trusted_public_key() == (TEST_KEY_MODULUS, 65537)


def test_malformed_production_anchor_fails_closed(monkeypatch):
    monkeypatch.setenv("UVE_ATTESTATION_PUBLIC_MODULUS", "not-a-hex-modulus")
    assert ecb._trusted_public_key() is None


def test_production_only_mode_rejects_trust_without_anchor(monkeypatch):
    monkeypatch.setenv("UVE_TRUST_TEST_ATTESTATION_KEY", "1")
    monkeypatch.setenv("UVE_REQUIRE_PRODUCTION_SIGNER", "1")
    assert ecb._trusted_public_key() is None


def test_no_env_leakage_between_tests():
    assert os.environ.get("UVE_TRUST_TEST_ATTESTATION_KEY") is None
    assert os.environ.get("UVE_ATTESTATION_PUBLIC_MODULUS") is None
