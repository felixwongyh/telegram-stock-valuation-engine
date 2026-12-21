"""T163/T165 — production test-key trust hardening (clean subprocesses).

These tests spawn clean, ordinary Python processes (no pytest, no conftest) and
prove the verifier trusts only a provisioned production anchor
(``UVE_ATTESTATION_PUBLIC_MODULUS``).

Correction (T165): T163 removed the built-in key + ``UVE_TRUST_TEST_ATTESTATION_KEY``
opt-in, but the *anchor* variable could still be pointed at the former committed
test modulus. T165 removes all committed key material (ephemeral runtime key) and
adds a production denylist rejecting the known-compromised modulus, so no
environment-variable combination restores the compromised key.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests.support.t33_provenance import _N as TEST_KEY_MODULUS

ROOT = Path(__file__).resolve().parent.parent

_PROBE = (
    "import analysis.evidence_context_builder as e; "
    "print(repr(e._trusted_public_key()))"
)


def _clean_env(**overrides):
    # Strip every UVE_* var so the subprocess is an ordinary non-test process,
    # then apply the specific configuration under test.
    env = {k: v for k, v in os.environ.items() if not k.startswith("UVE_")}
    env.update(overrides)
    return env


def _trusted(env):
    out = subprocess.run(
        [sys.executable, "-c", _PROBE],
        cwd=str(ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert out.returncode == 0, f"probe failed: {out.stderr}"
    return out.stdout.strip()


def test_clean_process_no_env_trusts_no_key():
    assert _trusted(_clean_env()) == "None"


@pytest.mark.parametrize("value", ["1", "true", "yes", "on"])
def test_clean_process_old_opt_in_is_inert(value):
    # The removed UVE_TRUST_TEST_ATTESTATION_KEY opt-in must never trust a key.
    assert _trusted(_clean_env(UVE_TRUST_TEST_ATTESTATION_KEY=value)) == "None"


def test_clean_process_fake_pytest_var_is_not_proof_of_test_runtime():
    # A merely-named PYTEST_CURRENT_TEST must not activate anything.
    assert _trusted(
        _clean_env(PYTEST_CURRENT_TEST="x", UVE_TRUST_TEST_ATTESTATION_KEY="1")
    ) == "None"


def test_clean_process_explicit_anchor_trusts_that_key():
    got = _trusted(
        _clean_env(
            UVE_ATTESTATION_PUBLIC_MODULUS=format(TEST_KEY_MODULUS, "x"),
            UVE_ATTESTATION_PUBLIC_EXPONENT="10001",  # hex 65537
        )
    )
    assert got == repr((TEST_KEY_MODULUS, 65537))


def test_clean_process_former_committed_modulus_is_rejected():
    # T165: the known-compromised test modulus is denied even as the anchor.
    from analysis.evidence_context_builder import _KNOWN_COMPROMISED_TEST_MODULUS

    assert _trusted(
        _clean_env(
            UVE_ATTESTATION_PUBLIC_MODULUS=format(_KNOWN_COMPROMISED_TEST_MODULUS, "x"),
            UVE_ATTESTATION_PUBLIC_EXPONENT="10001",
        )
    ) == "None"


def test_clean_process_malformed_anchor_fails_closed():
    assert _trusted(_clean_env(UVE_ATTESTATION_PUBLIC_MODULUS="not-a-hex-modulus")) == "None"


def test_clean_process_production_only_rejects_opt_in():
    assert _trusted(
        _clean_env(
            UVE_TRUST_TEST_ATTESTATION_KEY="1",
            UVE_REQUIRE_PRODUCTION_SIGNER="1",
        )
    ) == "None"


def test_clean_process_test_attestation_cannot_verify():
    # With the old opt-in set but no anchor, a (test-key-style) attestation cannot
    # verify: _trusted_public_key() is None, so verify() returns False.
    code = (
        "from types import SimpleNamespace;"
        "from analysis.evidence_context_builder import ProvenanceAttestation;"
        "print(ProvenanceAttestation('deadbeef').verify(SimpleNamespace()))"
    )
    out = subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(ROOT),
        env=_clean_env(UVE_TRUST_TEST_ATTESTATION_KEY="1"),
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == "False"
