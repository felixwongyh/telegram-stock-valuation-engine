"""T345 — SEC transport trust-boundary closure tests.

Covers the concrete T344 bypass (provider client reaching SEC), the external
client wrapper, fail-closed production TLS policy, and bounded-client identity.
No network is used: external transports are deterministic test doubles.
"""
from __future__ import annotations

import sys
import types
from pathlib import Path

import pytest

import data.sec_edgar_client as sec_client
from data.industry_resolver import SectorIndustryResolver
from data.sec_edgar_client import (
    ENV_SEC_CA_BUNDLE,
    ENV_SEC_TLS_PROFILE,
    ExternalHttpSecurityError,
    SecEdgarClient,
    SecTlsConfig,
    SecTlsConfigError,
    SecTlsProfile,
    SecTransportAuthorizationError,
    build_external_http_client,
    build_production_sec_client,
    fetch_sec_bounded,
)

ROOT = Path(__file__).resolve().parent.parent
SEC_URL = "https://data.sec.gov/submissions/CIK0000320193.json"
UA = "T345 Audit/1.0 (research; contact: t345@example.test)"


class _ExternalClient:
    def __init__(self) -> None:
        self.calls: list[tuple[str, object]] = []

    def get(self, url: str, **_kwargs: object) -> object:
        self.calls.append(("GET", url))
        return types.SimpleNamespace(status_code=200, json=lambda: {})


def _response(status_code: int = 200, *, location: str | None = None) -> object:
    headers = {} if location is None else {"location": location}
    return types.SimpleNamespace(status_code=status_code, headers=headers)


class _FakeHttpxClient:
    def __init__(self, **_kwargs: object) -> None:
        self.kwargs = dict(_kwargs)
        self.requests: list[tuple[str, str, dict]] = []
        self.responses: list[object] = [_response()]

    def request(self, method: str, url: str, **kwargs: object) -> object:
        self.requests.append((method, url, dict(kwargs)))
        return self.responses.pop(0) if len(self.responses) > 1 else self.responses[0]

    def stream(self, method: str, url: str, **kwargs: object) -> object:
        self.requests.append((method, url, dict(kwargs)))
        raise AssertionError("stream must not be reached for a refused URL")

    def close(self) -> None:
        pass


def _install_fake_httpx(monkeypatch: pytest.MonkeyPatch, client: _FakeHttpxClient) -> None:
    fake = types.ModuleType("httpx")
    fake.Client = lambda **_kwargs: client  # type: ignore[attr-defined]
    fake.Timeout = lambda *args, **kwargs: object()  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "httpx", fake)


# ---------------------------------------------------------------------------
# H2-C1: provider client can never acquire SEC content
# ---------------------------------------------------------------------------
def test_sec_host_never_uses_injected_external_client(monkeypatch):
    external = _ExternalClient()
    controlled: list[str] = []

    def _controlled(url: str, **_kwargs: object) -> object:
        controlled.append(url)
        return types.SimpleNamespace(status_code=200, json=lambda: {"ok": True})

    monkeypatch.setattr(sec_client, "fetch_sec_bounded", _controlled)
    resolver = SectorIndustryResolver(client=external)
    out = resolver._get(SEC_URL)
    assert out is not None
    assert controlled == [SEC_URL]
    assert external.calls == []


def test_sec_host_controlled_refusal_does_not_fall_back(monkeypatch):
    external = _ExternalClient()

    def _refuse(_url: str, **_kwargs: object) -> object:
        raise SecTlsConfigError("controlled transport unavailable")

    monkeypatch.setattr(sec_client, "fetch_sec_bounded", _refuse)
    resolver = SectorIndustryResolver(client=external)
    assert resolver._get(SEC_URL) is None
    assert external.calls == []


@pytest.mark.parametrize("url", [
    "https://data.sec.gov.evil.example/submissions/CIK0000320193.json",
    "https://evil.example/data.sec.gov/submissions/CIK0000320193.json",
    "https://www.sec.gov.evil.example/files/company_tickers.json",
])
def test_lookalike_hosts_are_refused_without_any_transport(monkeypatch, url):
    external = _ExternalClient()
    monkeypatch.setattr(
        sec_client, "fetch_sec_bounded",
        lambda *_a, **_k: (_ for _ in ()).throw(AssertionError("must not use controlled")),
    )
    resolver = SectorIndustryResolver(client=external)
    assert resolver._get(url) is None
    assert external.calls == []


@pytest.mark.parametrize("url", [
    "http://data.sec.gov/submissions/CIK0000320193.json",
    "https://data.sec.gov:not-a-port/submissions/CIK0000320193.json",
    "https://user:password@data.sec.gov/submissions/CIK0000320193.json",
])
def test_malformed_or_non_https_sec_urls_fail_closed(monkeypatch, url):
    external = _ExternalClient()
    monkeypatch.setattr(
        sec_client, "fetch_sec_bounded",
        lambda *_a, **_k: (_ for _ in ()).throw(AssertionError("must not use controlled")),
    )
    resolver = SectorIndustryResolver(client=external)
    assert resolver._get(url) is None
    assert external.calls == []


def test_provider_does_not_hand_its_client_to_the_sec_resolver():
    text = (ROOT / "data" / "providers.py").read_text(encoding="utf-8")
    assert "SectorIndustryResolver(client=client)" not in text


# ---------------------------------------------------------------------------
# H2-C2: external helper cannot dispatch to SEC
# ---------------------------------------------------------------------------
def test_external_client_refuses_sec_url_before_dispatch(monkeypatch):
    underlying = _FakeHttpxClient()
    _install_fake_httpx(monkeypatch, underlying)
    client = build_external_http_client()
    with pytest.raises(ExternalHttpSecurityError):
        client.get(SEC_URL)
    assert underlying.requests == []


def test_external_client_refuses_verify_false(monkeypatch):
    underlying = _FakeHttpxClient()
    _install_fake_httpx(monkeypatch, underlying)
    with pytest.raises(ValueError):
        build_external_http_client(verify=False)


def test_external_client_refuses_sec_redirect(monkeypatch):
    underlying = _FakeHttpxClient()
    underlying.responses = [_response(302, location=SEC_URL)]
    _install_fake_httpx(monkeypatch, underlying)
    client = build_external_http_client(follow_redirects=True)
    with pytest.raises(ExternalHttpSecurityError):
        client.get("https://query1.finance.yahoo.com/v8/finance/chart/AAPL")
    assert underlying.requests[0][1] == "https://query1.finance.yahoo.com/v8/finance/chart/AAPL"


@pytest.mark.parametrize("url", [
    "https://www.sec.gov/files/company_tickers.json",
    "https://xbrl.sec.gov/test",
    "https://data.sec.gov.evil.example/test",
    "https://evil.example/data.sec.gov/test",
])
def test_external_client_host_classification(monkeypatch, url):
    underlying = _FakeHttpxClient()
    _install_fake_httpx(monkeypatch, underlying)
    client = build_external_http_client()
    with pytest.raises(ExternalHttpSecurityError):
        client.get(url)
    assert underlying.requests == []


def test_external_client_permits_non_sec_yahoo(monkeypatch):
    underlying = _FakeHttpxClient()
    _install_fake_httpx(monkeypatch, underlying)
    client = build_external_http_client()
    client.get("https://query1.finance.yahoo.com/v8/finance/chart/AAPL")
    assert underlying.requests[0][1].startswith("https://query1.finance.yahoo.com/")


# ---------------------------------------------------------------------------
# H2-C3: production TLS policy fails closed
# ---------------------------------------------------------------------------
def test_production_factory_refuses_missing_profile():
    with pytest.raises(SecTlsConfigError):
        build_production_sec_client(environ={}, user_agent=UA)


def test_production_factory_allows_explicit_legacy_off_only():
    client = build_production_sec_client(
        environ={}, user_agent=UA, allow_legacy_off=True,
    )
    assert client.tls_config.profile is SecTlsProfile.OFF


def test_production_factory_refuses_invalid_profile():
    with pytest.raises(SecTlsConfigError):
        build_production_sec_client(
            environ={ENV_SEC_TLS_PROFILE: "MAYBE"}, user_agent=UA,
        )


def test_production_factory_refuses_controlled_without_ca(tmp_path):
    with pytest.raises(SecTlsConfigError):
        build_production_sec_client(
            environ={
                ENV_SEC_TLS_PROFILE: "CONTROLLED",
                ENV_SEC_CA_BUNDLE: str(tmp_path / "missing.pem"),
            },
            user_agent=UA,
        )


# ---------------------------------------------------------------------------
# H2-C6: fetch_sec_bounded validates the client, not just a method name
# ---------------------------------------------------------------------------
class _FakeBounded:
    def fetch_raw_bounded(self, *_args: object, **_kwargs: object) -> object:
        return object()


def _controlled_client() -> SecEdgarClient:
    return SecEdgarClient(
        user_agent=UA,
        tls_config=SecTlsConfig(
            profile=SecTlsProfile.CONTROLLED,
            ca_bundle_path=Path("/tmp/test-ca.pem"),
            host_allowlist=frozenset({"data.sec.gov"}),
            timeout_seconds=1.0,
        ),
    )


def test_fetch_sec_bounded_takes_no_client_argument():
    # T347: a caller-supplied transport is not part of the production bridge.
    with pytest.raises(TypeError):
        fetch_sec_bounded(SEC_URL, client=_FakeBounded())


def test_fetch_sec_bounded_takes_no_client_argument_even_for_a_real_client():
    with pytest.raises(TypeError):
        fetch_sec_bounded(SEC_URL, client=_controlled_client())


def test_off_profile_client_is_not_authorized(monkeypatch):
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    monkeypatch.delenv(sec_client.ENV_SEC_TEST_TRANSPORT, raising=False)
    off = SecEdgarClient(
        user_agent=UA,
        tls_config=SecTlsConfig(profile=SecTlsProfile.OFF),
    )
    with pytest.raises(SecTransportAuthorizationError):
        sec_client._require_production_authorization(off)
    out = off.fetch_raw_bounded(SEC_URL)
    assert out.status is sec_client.SecFetchStatus.TRANSPORT_UNAUTHORIZED
    assert out.body is None


def test_test_only_client_is_never_authorized(monkeypatch):
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    monkeypatch.delenv(sec_client.ENV_SEC_TEST_TRANSPORT, raising=False)
    test_client = SecEdgarClient(
        user_agent=sec_client.TEST_USER_AGENT,
        allow_test_user_agent=True,
        client=object(),
        tls_config=SecTlsConfig(
            profile=SecTlsProfile.CONTROLLED,
            ca_bundle_path=Path("/tmp/test-ca.pem"),
            host_allowlist=frozenset({"data.sec.gov"}),
            timeout_seconds=1.0,
        ),
    )
    with pytest.raises(SecTransportAuthorizationError):
        sec_client._authorize_production_transport(
            test_client,
            SecTlsConfig(
                profile=SecTlsProfile.CONTROLLED,
                ca_bundle_path=Path("/tmp/test-ca.pem"),
                ca_bundle_sha256="0" * 64,
            ),
        )
    out = test_client.fetch_raw_bounded(SEC_URL)
    assert out.status is sec_client.SecFetchStatus.TRANSPORT_UNAUTHORIZED


def test_factory_issued_transport_is_authorized(monkeypatch, tmp_path):
    ca = tmp_path / "ca.pem"
    ca.write_text("-----BEGIN CERTIFICATE-----\nMIIB\n-----END CERTIFICATE-----\n", encoding="utf-8")
    monkeypatch.setenv(ENV_SEC_TLS_PROFILE, "CONTROLLED")
    monkeypatch.setenv(ENV_SEC_CA_BUNDLE, str(ca))
    sec_client.reset_production_sec_transport_for_tests()
    try:
        client = build_production_sec_client(user_agent=UA)
        assert sec_client._require_production_authorization(client) is client
        assert sec_client.current_production_sec_transport() is client
    finally:
        sec_client.reset_production_sec_transport_for_tests()
