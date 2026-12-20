"""T165 — separate test verification from production trust-anchor configuration.

Proves: (a) no committed test private key remains; (b) test trust is injected only
via a scoped monkeypatch (never the production anchor env var); (c) a clean
subprocess cannot inherit test trust; (d) the production verifier trusts only an
explicitly provisioned, non-compromised anchor; (e) signer/verifier key matching
is consistent. None of this manufactures SEC authenticity.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from analysis.evidence_context_builder import (
    _KNOWN_COMPROMISED_TEST_MODULUS,
    _trusted_public_key as real_trusted_public_key,
)
from tests.support.t33_provenance import (
    TEST_PUBLIC_KEY,
    issue_context_attestation,
)

ROOT = Path(__file__).resolve().parent.parent

_PROBE = "import analysis.evidence_context_builder as e; print(repr(e._trusted_public_key()))"


def _clean_env(**overrides):
    env = {k: v for k, v in os.environ.items() if not k.startswith("UVE_")}
    env.update(overrides)
    return env


def _trusted(env):
    out = subprocess.run(
        [sys.executable, "-c", _PROBE],
        cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=180,
    )
    assert out.returncode == 0, out.stderr
    return out.stdout.strip()


# --------------------------------------------------------------------------- #
# Production isolation (clean subprocesses)
# --------------------------------------------------------------------------- #
def test_clean_process_no_anchor_no_key():
    assert _trusted(_clean_env()) == "None"


@pytest.mark.parametrize("value", ["1", "true", "yes", "on"])
def test_clean_process_old_opt_in_inert(value):
    assert _trusted(_clean_env(UVE_TRUST_TEST_ATTESTATION_KEY=value)) == "None"


def test_clean_process_pytest_var_no_trust():
    assert _trusted(_clean_env(PYTEST_CURRENT_TEST="x")) == "None"


def test_clean_process_former_committed_modulus_rejected():
    assert _trusted(
        _clean_env(
            UVE_ATTESTATION_PUBLIC_MODULUS=format(_KNOWN_COMPROMISED_TEST_MODULUS, "x"),
            UVE_ATTESTATION_PUBLIC_EXPONENT="10001",
        )
    ) == "None"


def test_clean_process_prod_only_cannot_enable_test_trust():
    assert _trusted(
        _clean_env(UVE_TRUST_TEST_ATTESTATION_KEY="1", UVE_REQUIRE_PRODUCTION_SIGNER="1")
    ) == "None"


def test_test_only_injection_not_inherited_by_subprocess():
    # In this (test) process the verifier is monkeypatched to trust the ephemeral
    # key, but a clean subprocess must not inherit it.
    import analysis.evidence_context_builder as ecb

    assert ecb._trusted_public_key() == TEST_PUBLIC_KEY  # in-process injection
    assert _trusted(_clean_env()) == "None"  # subprocess: no injection


def test_real_test_signature_cannot_verify_in_clean_process():
    sig = issue_context_attestation(SimpleNamespace())._signature  # noqa: SLF001
    code = (
        "import os;from types import SimpleNamespace;"
        "from analysis.evidence_context_builder import ProvenanceAttestation;"
        "print(ProvenanceAttestation(os.environ['SIG']).verify(SimpleNamespace()))"
    )
    env = _clean_env(SIG=sig)
    out = subprocess.run(
        [sys.executable, "-c", code], cwd=str(ROOT), env=env,
        capture_output=True, text=True, timeout=180,
    )
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == "False"


# --------------------------------------------------------------------------- #
# Test-only verification (in-process, via the injected mechanism)
# --------------------------------------------------------------------------- #
def test_injected_key_verifies_test_attestation():
    ctx = SimpleNamespace()
    att = issue_context_attestation(ctx)
    assert att.verify(ctx) is True


def test_production_verifier_and_env_are_clean_during_test_fixture(monkeypatch):
    # During the test (autouse fixture active) the production anchor env var is
    # not set by the conftest fixture, and the real verifier stays fail-closed.
    assert os.environ.get("UVE_ATTESTATION_PUBLIC_MODULUS") is None
    assert os.environ.get("UVE_TRUST_TEST_ATTESTATION_KEY") is None
    # The real verifier is still fail-closed in a clean configuration.
    assert real_trusted_public_key() is None


def test_no_committed_private_key_material():
    src = (ROOT / "tests/support/t33_provenance.py").read_text(encoding="utf-8")
    # No static private exponent literal (must be generated at runtime).
    assert re.search(r"^_D\s*=\s*\d{20,}", src, re.M) is None
    # No static modulus literal either.
    assert re.search(r"^_N\s*=\s*\d{20,}", src, re.M) is None
    # The known-compromised modulus must not appear in the test-support module.
    assert str(_KNOWN_COMPROMISED_TEST_MODULUS) not in src


# --------------------------------------------------------------------------- #
# Production positive controls (isolated mechanism; no SEC authenticity implied)
# --------------------------------------------------------------------------- #
def _provision(monkeypatch):
    import analysis.production_signer as ps
    from tests.support.t33_provenance import _D, _E, _N

    monkeypatch.setenv(ps.ENV_PRIVATE_EXPONENT, format(_D, "x"))
    monkeypatch.setenv(ps.ENV_MODULUS, format(_N, "x"))
    monkeypatch.setenv(ps.ENV_PUBLIC_EXPONENT, format(_E, "x"))
    monkeypatch.setenv(ps.ENV_VERIFIER_MODULUS, format(_N, "x"))
    monkeypatch.setenv(ps.ENV_VERIFIER_EXPONENT, format(_E, "x"))


def test_provisioned_anchor_verifies_matching_signature(monkeypatch):
    import analysis.production_signer as ps

    _provision(monkeypatch)
    assert ps.production_signer_available() is True
    ctx = SimpleNamespace()
    att = ps.sign_context(ctx)
    assert att.verify(ctx) is True


def test_different_key_rejected(monkeypatch):
    import analysis.production_signer as ps
    from tests.support.t33_provenance import _N

    _provision(monkeypatch)
    ctx = SimpleNamespace()
    att = ps.sign_context(ctx)
    # Point the verifier at a different (ephemeral-test) modulus.
    monkeypatch.setenv(ps.ENV_VERIFIER_MODULUS, format(_N + 2, "x"))
    assert att.verify(ctx) is False


def test_malformed_anchor_fails_closed(monkeypatch):
    import analysis.production_signer as ps

    monkeypatch.setenv(ps.ENV_VERIFIER_MODULUS, "not-hex")
    assert real_trusted_public_key() is None
