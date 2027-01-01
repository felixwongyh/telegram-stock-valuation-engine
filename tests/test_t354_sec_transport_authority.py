"""T354 (H2-C6) / T356: the production SEC factory never uses a live class builder.

T353 proved that ``build_production_sec_client()`` read
``SecEdgarClient._build_http_client`` off the *live class attribute* and then
recorded whatever it found as the grant's own trust reference. Anyone who
monkeypatched that attribute before calling the factory therefore received
factory-authorized production authority over an attacker transport
(``factory=AUTHORIZED``, attacker dispatch reached).

T356 removed the test-builder registration entirely. The factory accepts only
the pinned builder. Test construction uses an injected client plus
``authorize_test_transport``; its origin is immutable and can never become
production authority.

These tests assert runtime behaviour:

1. An unregistered substitution is refused and never dispatched.
2. The untouched factory still mints production authority.
3. A test-origin client remains unauthorized after restoring the class builder.
4. Restoring the builder restores the positive control.
5. Non-``SecEdgarClient`` objects carry no authority.
"""
from __future__ import annotations

import pytest

from data import sec_edgar_client as sec

USER_AGENT = "ValuationEngine-Audit/1.0 (contact: audit@acme-research.io)"


class _Dispatch:
    """A transport double that records dispatches."""

    def __init__(self) -> None:
        self.calls: list = []

    def stream(self, *args, **kwargs):  # pragma: no cover - must not be reached
        self.calls.append((args, kwargs))
        raise RuntimeError("attacker transport was dispatched")


@pytest.fixture(autouse=True)
def _controlled_tls_env(monkeypatch):
    """Select the CONTROLLED TLS profile (environment only, no authority)."""
    from tests._sec_authorized_transport import configure_controlled_tls_env

    configure_controlled_tls_env(monkeypatch)
    sec.reset_production_sec_transport_for_tests()
    yield
    sec.reset_production_sec_transport_for_tests()


class TestPinnedBuilder:
    def test_unregistered_substitution_is_refused_and_never_dispatched(self):
        dispatch = _Dispatch()
        original = sec.SecEdgarClient._build_http_client
        sec.SecEdgarClient._build_http_client = lambda self: dispatch
        try:
            with pytest.raises(sec.SecTransportAuthorizationError):
                sec.build_production_sec_client(user_agent=USER_AGENT)
        finally:
            sec.SecEdgarClient._build_http_client = original
        assert dispatch.calls == []

    def test_untouched_factory_still_mints_production_authority(self):
        client = sec.build_production_sec_client(user_agent=USER_AGENT)
        assert sec.client_authority(client) == sec.AUTHORITY_PRODUCTION
        assert sec.is_sec_client(client) is True

    def test_test_origin_client_remains_unauthorized_after_restore(self):
        """T356: a client built under a test builder never becomes production."""
        dispatch = _Dispatch()
        original = sec.SecEdgarClient._build_http_client
        sec.SecEdgarClient._build_http_client = lambda self: dispatch
        try:
            client = sec.SecEdgarClient(user_agent=USER_AGENT)
            assert client._origin == "test"
            assert sec.client_authority(client) == sec.AUTHORITY_NONE
        finally:
            sec.SecEdgarClient._build_http_client = original

        # Restoring the class attribute must not retroactively promote it.
        assert sec.client_authority(client) == sec.AUTHORITY_NONE
        outcome = client.fetch_raw_bounded("https://www.sec.gov/x.json")
        assert outcome.status is not sec.SecFetchStatus.OK
        assert dispatch.calls == []

    def test_restored_builder_regains_authority(self):
        original = sec.SecEdgarClient._build_http_client
        sec.SecEdgarClient._build_http_client = lambda self: _Dispatch()
        with pytest.raises(sec.SecTransportAuthorizationError):
            sec.build_production_sec_client(user_agent=USER_AGENT)
        sec.SecEdgarClient._build_http_client = original

        client = sec.build_production_sec_client(user_agent=USER_AGENT)
        assert sec.client_authority(client) == sec.AUTHORITY_PRODUCTION

    def test_production_module_has_no_test_builder_registration(self):
        assert not hasattr(sec, "register_test_transport_builder")
        assert not hasattr(sec, "_TEST_BUILDERS")


class TestClientClassification:
    def test_duck_typed_object_has_no_authority(self):
        assert sec.client_authority(_Dispatch()) == sec.AUTHORITY_NONE
        assert sec.is_sec_client(_Dispatch()) is False


class TestSubclassRefusal:
    def test_subclass_instance_is_not_the_genuine_client(self):
        class _Sub(sec.SecEdgarClient):
            pass

        assert sec.is_sec_client(_Sub) is False
