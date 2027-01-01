"""T354 — *environment* helper for production-TLS-profile tests.

Historical note: this module (T349) used to be called
``authorize_controlled_sec_transport`` and was used to make the **production
factory** authorize a *substituted* class builder
(``SecEdgarClient._build_http_client``). That is exactly the T353 finding: a
caller-controlled patch received production transport authority. The pattern is
gone — the production factory now pins its builder and refuses substitution (see
``tests/test_t354_sec_transport_authority.py``), so tests that need synthetic SEC
bytes must go through an explicitly *test-authorized* client instead
(``tests/_sec_test_transport.py``).

What remains here is the honest, non-authorizing half: selecting the CONTROLLED
TLS profile in the *environment* so production construction can be exercised at
all. It grants no transport authority.

Original T349 docstring follows.

T349 — authorized SEC transport seam shared by ingestion tests.

T347 closed the SEC transport boundary: ``ingest_sec_evidence(client=None)`` now
obtains its transport only from ``build_production_sec_client()``, which requires
a ``CONTROLLED`` TLS profile with a content-pinned CA bundle. Legacy tests set
only ``SEC_CONTACT_EMAIL`` and patched ``SecEdgarClient._build_http_client``, so
construction raised ``SecTlsConfigError`` and ingestion returned
``SOURCE_NOT_INDEPENDENT`` before reaching their real assertions.

This helper restores the *authorized* path for those tests: a real (dummy) PEM
trust store is written once, the CONTROLLED profile is selected, the cached
production transport is dropped, and the caller keeps supplying bytes at the
socket layer through ``_build_http_client`` — exactly the factory-owned
transport, never a caller-injected client.

It does not weaken production behaviour: the env pins are monkeypatched per test
and ``reset_production_sec_transport_for_tests`` is called first, so no grant
survives into another test.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

#: A syntactically valid PEM trust store; ``resolve_sec_tls_config`` only
#: requires the PEM marker and a non-empty file (the real chain is never used
#: because the HTTP transport is a test double).
DUMMY_CA_PEM = (
    "-----BEGIN CERTIFICATE-----\n"
    "MIIBkTCB+wIJAO0testCAonly000MA0GCSqGSIb3DQEBCwUAMBExDzANBgNVBAMM\n"
    "BmR1bW15MB4XDTI0MDEwMTAwMDAwMFoXDTM0MDEwMTAwMDAwMFowETEPMA0G\n"
    "A1UEAwwGZHVtbXkwgZ8wDQYJKoZIhvcNAQEBBQADgY0AMIGJAoGBAMtestonly\n"
    "-----END CERTIFICATE-----\n"
)

DEFAULT_CONTACT_EMAIL = "audit@acme-research.io"

_CA_PATH: Path | None = None


def ca_bundle_path() -> Path:
    """A stable on-disk dummy CA bundle (the digest is pinned on every fetch)."""
    global _CA_PATH
    if _CA_PATH is None or not _CA_PATH.exists():
        directory = Path(tempfile.mkdtemp(prefix="t349-sec-ca-"))
        path = directory / "ca.pem"
        path.write_text(DUMMY_CA_PEM, encoding="utf-8")
        _CA_PATH = path
    return _CA_PATH


def configure_controlled_tls_env(monkeypatch, *, contact_email: str | None = None):
    """Select the CONTROLLED TLS profile in the environment (no authority).

    T354: this only makes the *profile* valid. It authorizes no transport and
    substitutes no builder — a caller that also patches the class builder will be
    refused by :func:`data.sec_edgar_client.build_production_sec_client`.
    """
    from data import sec_edgar_client as mod

    mod.reset_production_sec_transport_for_tests()
    monkeypatch.setenv(mod.ENV_SEC_TLS_PROFILE, "CONTROLLED")
    monkeypatch.setenv(mod.ENV_SEC_CA_BUNDLE, str(ca_bundle_path()))
    monkeypatch.setenv("SEC_CONTACT_EMAIL", contact_email or DEFAULT_CONTACT_EMAIL)
    return mod


#: Backwards-compatible alias. Despite the historical name it confers **no**
#: transport authority (T354): it only selects the CONTROLLED TLS profile.
authorize_controlled_sec_transport = configure_controlled_tls_env

def install_test_builder(monkeypatch, builder):
    """Install a class builder for an explicitly test-only construction.

    T356: this helper does **not** register the builder with the production
    module. The production factory refuses every substituted builder; callers
    that need synthetic bytes must construct a test-authorized client instead.
    """
    from data import sec_edgar_client as mod

    monkeypatch.setattr(mod.SecEdgarClient, "_build_http_client", builder)
    return builder


__all__ = [
    "install_test_builder",
    "DUMMY_CA_PEM",
    "DEFAULT_CONTACT_EMAIL",
    "authorize_controlled_sec_transport",
    "ca_bundle_path",
    "configure_controlled_tls_env",
]
