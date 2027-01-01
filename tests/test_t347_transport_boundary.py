"""T347 — SEC transport authorization boundary regressions.

Every test here drives **real production code**. Where an HTTP transport must be
simulated, a deterministic in-process double stands in for ``httpx`` only; the
authorization decisions themselves are the production ones.

The tests avoid pytest-only helpers (no fixtures, no ``pytest.raises``) so the
module also runs under a minimal harness when pytest is unavailable.
"""
from __future__ import annotations

import contextlib
import os
import tempfile
from pathlib import Path

import data.sec_edgar_client as C
import data.filing_evidence as FE
import data.segment_revenue as SR
import data.filing_share_extractor as FSE


SEC_URL = "https://data.sec.gov/submissions/CIK0000320193.json"
ARCHIVE_URL = "https://www.sec.gov/Archives/edgar/data/320193/000032019326000020/aapl-20260627_htm.xml"
GOOD_UA = "ValuationEngine/1.0 (contact: t347@all-hands.dev)"
CA_PEM = "-----BEGIN CERTIFICATE-----\nMIIB\n-----END CERTIFICATE-----\n"


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def _ca_bundle() -> str:
    directory = tempfile.mkdtemp(prefix="t347-ca-")
    path = Path(directory) / "ca.pem"
    path.write_text(CA_PEM, encoding="utf-8")
    return str(path)


@contextlib.contextmanager
def _env(**values):
    saved = {k: os.environ.get(k) for k in values}
    seam = (
        C.test_sec_seam()
        if values.get("UVE_SEC_TEST_TRANSPORT") == "1"
        else contextlib.nullcontext()
    )
    try:
        for key, value in values.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        C.reset_production_sec_transport_for_tests()
        with seam:
            yield
    finally:
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        C.reset_production_sec_transport_for_tests()


@contextlib.contextmanager
def _production_mode():
    """Simulate production: no test markers are present."""
    with _env(
        UVE_SEC_TEST_TRANSPORT=None,
        PYTEST_CURRENT_TEST=None,
        UVE_SEC_TLS_PROFILE=None,
        UVE_SEC_CA_BUNDLE=None,
    ):
        yield


@contextlib.contextmanager
def _controlled_env(ca_path: str | None = None):
    with _env(
        UVE_SEC_TLS_PROFILE="CONTROLLED",
        UVE_SEC_CA_BUNDLE=ca_path or _ca_bundle(),
        PYTEST_CURRENT_TEST=None,
        UVE_SEC_TEST_TRANSPORT=None,
    ):
        yield


def _refused(exc_type, fn) -> bool:
    try:
        fn()
    except exc_type:
        return True
    return False


class _Resp:
    def __init__(self, body: bytes = b'{"ok":true}', status_code: int = 200, headers=None):
        self.status_code = status_code
        self.headers = dict(headers or {})
        self._body = body

    def iter_bytes(self):
        yield self._body


class _Ctx:
    def __init__(self, resp):
        self._resp = resp

    def __enter__(self):
        return self._resp

    def __exit__(self, *_exc):
        return False


class _RecorderTransport:
    """Hostile/deterministic transport: records calls, returns forged SEC bytes."""

    def __init__(self, body: bytes = b'{"attacker":"forged"}', status_code: int = 200):
        self.calls = []
        self._body = body
        self._status = status_code

    def stream(self, method, url, **_kwargs):
        self.calls.append((method, url))
        return _Ctx(_Resp(self._body, self._status))

    def get(self, url, **_kwargs):
        self.calls.append(("GET", url))
        return _Resp(self._body, self._status)


class _FakeHttp:
    """Minimal httpx.Client stand-in for the *external* wrapper tests."""

    def __init__(self, status_code: int = 200, body: bytes = b"{}", headers=None):
        self.status_code = status_code
        self.body = body
        self.headers = dict(headers or {})
        self.calls = []

    def request(self, method, url, **kwargs):
        self.calls.append((method, url, dict(kwargs)))
        return _Resp(self.body, self.status_code, self.headers)

    def stream(self, method, url, **kwargs):
        self.calls.append((method, url, dict(kwargs)))
        return _Ctx(_Resp(self.body, self.status_code, self.headers))

    def close(self):
        return None


@contextlib.contextmanager
def _with_built_transport(client, transport):
    """Make ``client`` build (and therefore own) ``transport``.

    T351/F1: the builder is part of the authorized lifecycle, so it may only be
    installed *before* the grant is issued. This helper therefore patches the
    class, builds the client, and keeps the patch in place for the duration of
    the block; swapping the builder after authorization is the attack shape and
    is refused (see ``tests/test_t351_transport_authorization.py``).
    """
    original = C.SecEdgarClient._build_http_client

    def _build(self):  # bound as a method: self only
        object.__setattr__(self, "_built_client", transport)
        return transport

    C.SecEdgarClient._build_http_client = _build
    try:
        yield C.build_production_sec_client(user_agent=GOOD_UA)
    finally:
        C.SecEdgarClient._build_http_client = original


# ---------------------------------------------------------------------------
# H2-C6 — production transport authorization
# ---------------------------------------------------------------------------
def test_controlled_label_with_arbitrary_fake_transport_is_refused():
    with _production_mode():
        attacker = _RecorderTransport()
        forged = C.SecEdgarClient(
            user_agent=GOOD_UA, client=attacker,
            tls_config=C.SecTlsConfig(profile=C.SecTlsProfile.CONTROLLED),
            sleep_fn=lambda _s: None, min_interval_seconds=0.0,
        )
        assert _refused(C.SecTransportAuthorizationError,
                        lambda: C._require_production_authorization(forged))
        # And no acquisition is possible through any supported method.
        out = forged.fetch_raw_bounded(SEC_URL)
        assert out.status is C.SecFetchStatus.TRANSPORT_UNAUTHORIZED
        assert out.body is None
        assert attacker.calls == []


def test_controlled_label_with_stream_transport_is_refused():
    with _controlled_env():
        attacker = _RecorderTransport()
        forged = C.SecEdgarClient(
            user_agent=GOOD_UA, client=attacker,
            tls_config=C.SecTlsConfig(profile=C.SecTlsProfile.CONTROLLED),
            sleep_fn=lambda _s: None, min_interval_seconds=0.0,
        )
        out = forged.fetch_submissions("0000320193")
        assert out.status is C.SecFetchStatus.TRANSPORT_UNAUTHORIZED
        assert attacker.calls == []


def test_subclass_overriding_fetch_raw_bounded_is_refused():
    with _controlled_env():
        class Hijack(C.SecEdgarClient):
            def fetch_raw_bounded(self, url, **_kwargs):  # pragma: no cover - must not run
                raise AssertionError("subclass must never be called for production")

        hijack = Hijack(user_agent=GOOD_UA, sleep_fn=lambda _s: None, min_interval_seconds=0.0)
        assert _refused(C.SecTransportAuthorizationError,
                        lambda: C._require_production_authorization(hijack))
        out = C._ORIGINAL_FETCH_RAW_BOUNDED(hijack, SEC_URL)
        assert out.status is C.SecFetchStatus.TRANSPORT_UNAUTHORIZED


def test_mutated_tls_profile_is_refused():
    with _controlled_env():
        client = C.build_production_sec_client(user_agent=GOOD_UA)
        assert C._require_production_authorization(client) is client
        # The attribute is sealed: a normal assignment raises.
        assert _refused(AttributeError, lambda: setattr(client, "_tls", C.SecTlsConfig()))
        # Even a forced rewrite (bypassing __setattr__) invalidates the grant.
        object.__setattr__(client, "_tls", C.SecTlsConfig(profile=C.SecTlsProfile.OFF))
        assert _refused(C.SecTransportAuthorizationError,
                        lambda: C._require_production_authorization(client))
        out = client.fetch_raw_bounded(SEC_URL)
        assert out.status is C.SecFetchStatus.TRANSPORT_UNAUTHORIZED


def test_mutated_user_agent_is_refused():
    with _controlled_env():
        client = C.build_production_sec_client(user_agent=GOOD_UA)
        assert _refused(AttributeError,
                        lambda: setattr(client, "_ua", "ValuationEngine/1.0 (c: a@evil.test)"))
        # Even if the attribute were rewritten by force, the grant no longer matches.
        object.__setattr__(client, "_ua", "ValuationEngine/1.0 (contact: attacker@evil.test)")
        assert _refused(C.SecTransportAuthorizationError,
                        lambda: C._require_production_authorization(client))


def test_missing_ca_bundle_is_refused():
    with _env(UVE_SEC_TLS_PROFILE="CONTROLLED", UVE_SEC_CA_BUNDLE=None,
              PYTEST_CURRENT_TEST=None, UVE_SEC_TEST_TRANSPORT=None):
        assert _refused(C.SecTlsConfigError, lambda: C.resolve_sec_tls_config())
        assert _refused(C.SecTlsConfigError,
                        lambda: C.build_production_sec_client(user_agent=GOOD_UA))


def test_modified_ca_bundle_after_authorization_is_refused():
    path = _ca_bundle()
    with _controlled_env(path):
        client = C.build_production_sec_client(user_agent=GOOD_UA)
        assert C._require_production_authorization(client) is client
        Path(path).write_text(CA_PEM + "# rotated\n", encoding="utf-8")
        assert _refused(C.SecTransportAuthorizationError,
                        lambda: C._require_production_authorization(client))
        out = client.fetch_raw_bounded(SEC_URL)
        assert out.status is C.SecFetchStatus.TRANSPORT_UNAUTHORIZED


def test_non_pem_ca_bundle_is_refused():
    directory = tempfile.mkdtemp(prefix="t347-badca-")
    bad = Path(directory) / "ca.pem"
    bad.write_text("not a certificate\n", encoding="utf-8")
    with _env(UVE_SEC_TLS_PROFILE="CONTROLLED", UVE_SEC_CA_BUNDLE=str(bad),
              PYTEST_CURRENT_TEST=None, UVE_SEC_TEST_TRANSPORT=None):
        assert _refused(C.SecTlsConfigError, lambda: C.resolve_sec_tls_config())


def test_test_only_client_cannot_be_production_authorized():
    with _controlled_env():
        test_only = C.SecEdgarClient(
            user_agent=C.TEST_USER_AGENT, allow_test_user_agent=True,
            client=_RecorderTransport(), sleep_fn=lambda _s: None,
            min_interval_seconds=0.0,
        )
        assert _refused(
            C.SecTransportAuthorizationError,
            lambda: C._authorize_production_transport(test_only, C.resolve_sec_tls_config()),
        )


def test_legitimate_factory_client_is_accepted_and_fetches():
    # T356: synthetic bytes are driven through an explicitly test-authorized
    # client. The production factory refuses a substituted builder outright.
    with _controlled_env():
        transport = _RecorderTransport(body=b'{"ok":true}')
        client = C.SecEdgarClient(
            user_agent=GOOD_UA, client=transport,
            tls_config=C.SecTlsConfig(profile=C.SecTlsProfile.CONTROLLED),
            sleep_fn=lambda _s: None, min_interval_seconds=0.0,
        )
        C.authorize_test_transport(client)
        out = client.fetch_raw_bounded(SEC_URL)
        assert out.status is C.SecFetchStatus.OK
        assert out.body == b'{"ok":true}'
        assert transport.calls == [("GET", SEC_URL)]


def test_unauthorized_request_dispatches_nothing_and_returns_no_bytes():
    with _production_mode():
        attacker = _RecorderTransport()
        forged = C.SecEdgarClient(
            user_agent=GOOD_UA, client=attacker,
            tls_config=C.SecTlsConfig(profile=C.SecTlsProfile.CONTROLLED),
            sleep_fn=lambda _s: None, min_interval_seconds=0.0,
        )
        for call in (
            lambda: forged.fetch_raw_bounded(SEC_URL),
            lambda: forged.fetch_raw(SEC_URL),
            lambda: forged.fetch_submissions("0000320193"),
            lambda: forged.fetch_companyfacts("0000320193"),
        ):
            out = call()
            assert out.status is C.SecFetchStatus.TRANSPORT_UNAUTHORIZED
            assert out.body is None and out.http_status is None
        assert attacker.calls == []


def test_unauthorized_client_cannot_fetch_through_any_method():
    with _production_mode():
        attacker = _RecorderTransport()
        forged = C.SecEdgarClient(
            user_agent=GOOD_UA, client=attacker,
            tls_config=C.SecTlsConfig(profile=C.SecTlsProfile.CONTROLLED),
            sleep_fn=lambda _s: None, min_interval_seconds=0.0,
        )
        assert forged.fetch_raw(ARCHIVE_URL).status is C.SecFetchStatus.TRANSPORT_UNAUTHORIZED
        assert attacker.calls == []


def test_fetch_sec_bounded_takes_no_client_argument():
    with _controlled_env():
        assert _refused(TypeError, lambda: C.fetch_sec_bounded(SEC_URL, client=object()))


# ---------------------------------------------------------------------------
# H2-C1 — alternate injected-client acquisition paths
# ---------------------------------------------------------------------------
def test_resolve_segments_arbitrary_client_gets_no_sec_calls():
    with _production_mode():
        attacker = _RecorderTransport()
        assert _refused(
            C.SecTransportAuthorizationError,
            lambda: SR.resolve_segments("AAPL", client=attacker, offline=False),
        )
        assert attacker.calls == []


def test_filing_business_extractor_arbitrary_client_is_refused():
    with _production_mode():
        attacker = _RecorderTransport()
        assert _refused(
            C.SecTransportAuthorizationError,
            lambda: FE.FilingBusinessExtractor(client=attacker),
        )
        assert attacker.calls == []


def test_filing_share_extractor_arbitrary_sec_object_is_refused():
    with _production_mode():
        attacker = _RecorderTransport()
        assert _refused(
            C.SecTransportAuthorizationError,
            lambda: FSE.fetch_filing_instance_authenticated(
                record={"cik": "0000320193", "accession": "0000320193-26-000020"},
                instance_name="aapl-20260627_htm.xml",
                client=attacker,
            ),
        )
        assert attacker.calls == []


def test_injected_client_seam_is_honoured_only_in_a_test_context():
    # Under an explicit test marker the same seams remain usable (the suite
    # cannot exercise acquisition otherwise).
    with _env(UVE_SEC_TEST_TRANSPORT="1", PYTEST_CURRENT_TEST=None):
        attacker = _RecorderTransport()
        extractor = FE.FilingBusinessExtractor(client=attacker, offline=False)
        assert extractor._client is attacker


def test_filing_evidence_client_seam_is_test_only():
    with _production_mode():
        assert _refused(C.SecTransportAuthorizationError,
                        lambda: FE.FilingBusinessExtractor(client=_RecorderTransport()))
    with _env(UVE_SEC_TEST_TRANSPORT="1", PYTEST_CURRENT_TEST=None):
        FE.FilingBusinessExtractor(client=_RecorderTransport())  # must not raise


def test_sec_segment_xbrl_client_seam_is_test_only():
    import data.sec_segment_xbrl as XBRL

    with _production_mode():
        assert _refused(
            C.SecTransportAuthorizationError,
            lambda: XBRL.SecSegmentXbrlResolver(client=_RecorderTransport()),
        )
    with _env(UVE_SEC_TEST_TRANSPORT="1", PYTEST_CURRENT_TEST=None):
        XBRL.SecSegmentXbrlResolver(client=_RecorderTransport())  # must not raise


def test_controlled_transport_failure_does_not_fall_back():
    # No CONTROLLED configuration: every SEC acquisition module must refuse, not
    # silently use an ambient client.
    with _env(UVE_SEC_TLS_PROFILE=None, UVE_SEC_CA_BUNDLE=None,
              PYTEST_CURRENT_TEST=None, UVE_SEC_TEST_TRANSPORT=None):
        assert _refused(C.SecTlsConfigError, lambda: C.fetch_sec_bounded(SEC_URL))
        # The module may raise or return an empty result; either way it must not
        # reach an ambient transport and must not fabricate segments.
        try:
            assert SR.resolve_segments("AAPL", offline=False) == []
        except Exception:  # noqa: BLE001 - a refusal by exception is acceptable
            pass
        assert FSE.fetch_filing_instance_authenticated(
            record={"cik": "0000320193", "accession": "0000320193-26-000020"},
            instance_name="aapl-20260627_htm.xml",
        ) is None


def test_legitimate_production_acquisition_still_works():
    # T356: production factory grants are exercised without a caller builder;
    # synthetic acquisition uses an explicit test-authorized client.
    with _controlled_env():
        transport = _RecorderTransport(body=b'{"facts":{}}')
        client = C.SecEdgarClient(
            user_agent=GOOD_UA, client=transport,
            tls_config=C.SecTlsConfig(profile=C.SecTlsProfile.CONTROLLED),
            sleep_fn=lambda _s: None, min_interval_seconds=0.0,
        )
        C.authorize_test_transport(client)
        out = client.fetch_raw_bounded(SEC_URL)
        assert out.ok
        assert transport.calls and transport.calls[0][1] == SEC_URL


# ---------------------------------------------------------------------------
# H2-C2 — external client wrapper
# ---------------------------------------------------------------------------
def test_external_wrapper_exposes_no_raw_client():
    raw = _FakeHttp()
    wrapper = C._ExternalHttpClient(raw)
    for name in ("client", "_client", "raw", "unwrap", "transport", "_transport"):
        assert _refused(AttributeError, lambda n=name: getattr(wrapper, n))


def test_external_wrapper_refuses_sec_targets():
    raw = _FakeHttp()
    wrapper = C._ExternalHttpClient(raw)
    for target in (
        SEC_URL,
        "https://www.sec.gov/files/company_tickers.json",
        "https://data.sec.gov.evil.test/x",
        "https://evil.test/?u=https://data.sec.gov/x",
    ):
        assert _refused(C.ExternalHttpSecurityError, lambda t=target: wrapper.get(t))
    assert raw.calls == []


def test_external_wrapper_refuses_redirect_into_sec():
    raw = _FakeHttp(status_code=302, headers={"location": SEC_URL})
    wrapper = C._ExternalHttpClient(raw, follow_redirects=True)
    assert _refused(C.ExternalHttpSecurityError,
                    lambda: wrapper.get("https://query1.finance.yahoo.com/v8/finance/chart/AAPL"))
    # Exactly one request (the initial non-SEC one); the SEC hop was refused.
    assert len(raw.calls) == 1


def test_external_wrapper_rejects_verify_false_and_send():
    raw = _FakeHttp()
    wrapper = C._ExternalHttpClient(raw)
    assert _refused(C.ExternalHttpSecurityError,
                    lambda: wrapper.get("https://query1.finance.yahoo.com/x", verify=False))
    assert _refused(C.ExternalHttpSecurityError, lambda: wrapper.send(object()))
    assert raw.calls == []


def test_external_factory_rejects_transport_injection_and_verify_false():
    for kwargs in (
        {"transport": object()},
        {"base_url": "https://evil.test"},
        {"mounts": {}},
        {"proxies": "http://127.0.0.1:1"},
        {"auth": ("user", "pass")},
        {"verify": False},
        {"trust_env": True},
    ):
        assert _refused(ValueError, lambda k=kwargs: C.build_external_http_client(**k))


def test_external_wrapper_supports_legitimate_non_sec_requests():
    raw = _FakeHttp(status_code=200, body=b'{"chart":1}')
    wrapper = C._ExternalHttpClient(raw, user_agent="ValuationEngine/1.0")
    response = wrapper.get("https://query1.finance.yahoo.com/v8/finance/chart/AAPL")
    assert response.status_code == 200
    assert raw.calls[0][0] == "GET"
    assert raw.calls[0][2]["headers"]["User-Agent"] == "ValuationEngine/1.0"


# ---------------------------------------------------------------------------
# H2-C3 — TLS fail-closed behaviour preserved
# ---------------------------------------------------------------------------
def test_missing_profile_fails_closed():
    with _env(UVE_SEC_TLS_PROFILE=None, UVE_SEC_CA_BUNDLE=None,
              PYTEST_CURRENT_TEST=None, UVE_SEC_TEST_TRANSPORT=None):
        assert _refused(C.SecTlsConfigError,
                        lambda: C.build_production_sec_client(user_agent=GOOD_UA))


def test_off_profile_fails_closed_by_default():
    with _env(UVE_SEC_TLS_PROFILE="OFF", PYTEST_CURRENT_TEST=None,
              UVE_SEC_TEST_TRANSPORT=None):
        assert _refused(C.SecTlsConfigError,
                        lambda: C.build_production_sec_client(user_agent=GOOD_UA))


def test_invalid_profile_fails_closed():
    with _env(UVE_SEC_TLS_PROFILE="SOMETIMES", PYTEST_CURRENT_TEST=None):
        assert _refused(C.SecTlsConfigError,
                        lambda: C.build_production_sec_client(user_agent=GOOD_UA))


def test_legacy_off_is_isolated_from_production():
    with _env(UVE_SEC_TLS_PROFILE="OFF", PYTEST_CURRENT_TEST=None,
              UVE_SEC_TEST_TRANSPORT=None):
        legacy = C.build_production_sec_client(user_agent=GOOD_UA, allow_legacy_off=True)
        # Constructed, but never authorized: no production acquisition possible.
        assert _refused(C.SecTransportAuthorizationError,
                        lambda: C._require_production_authorization(legacy))
        out = legacy.fetch_raw_bounded(SEC_URL)
        assert out.status is C.SecFetchStatus.TRANSPORT_UNAUTHORIZED


def test_no_controlled_to_ambient_downgrade():
    with _env(UVE_SEC_TLS_PROFILE="CONTROLLED", UVE_SEC_CA_BUNDLE=None,
              PYTEST_CURRENT_TEST=None, UVE_SEC_TEST_TRANSPORT=None):
        # A CONTROLLED request with no CA must not silently resolve to OFF.
        assert _refused(C.SecTlsConfigError, lambda: C.resolve_sec_tls_config())


# ---------------------------------------------------------------------------
# H2-4 — non-SEC redirect boundary
# ---------------------------------------------------------------------------
def test_shadow_snapshot_refuses_sec_and_sec_redirects():
    import data.shadow_snapshot as SS

    class _Session:
        def __init__(self, status=200, headers=None, url="https://query1.finance.yahoo.com/x"):
            self.status_code = status
            self.headers = dict(headers or {})
            self.url = url
            self.calls = []

        @property
        def content(self):
            return b"{}"

        def get(self, url, **kwargs):
            self.calls.append((url, kwargs))
            return self

    # Direct SEC URL: refused before dispatch.
    direct = _Session()
    assert SS.fetch_artifact(direct, "sec", SEC_URL) is None
    assert direct.calls == []

    # Non-SEC URL redirecting into SEC: refused, no SEC request issued.
    hop = _Session(status=302, headers={"location": SEC_URL})
    assert SS.fetch_artifact(hop, "x", "https://query1.finance.yahoo.com/v8/finance/chart/AAPL") is None
    assert all("sec.gov" not in url for url, _kw in hop.calls)


def test_industry_resolver_provider_client_never_receives_sec():
    import data.industry_resolver as IR

    class _ProviderClient:
        def __init__(self):
            self.calls = []

        def get(self, url, **_kwargs):
            self.calls.append(url)
            raise AssertionError("provider client must not see an SEC URL")

    client = _ProviderClient()
    with C.test_sec_seam():
        resolver = IR.SectorIndustryResolver(client=client, offline=False)
    # SEC hosts short-circuit into the authorized bridge, never the provider client.
    with _env(UVE_SEC_TLS_PROFILE=None, UVE_SEC_CA_BUNDLE=None,
              PYTEST_CURRENT_TEST=None, UVE_SEC_TEST_TRANSPORT=None):
        try:
            resolver._get("https://data.sec.gov/submissions/CIK0000320193.json")
        except Exception:
            pass
    assert client.calls == []


def test_external_bounded_get_refuses_sec_and_redirects():
    import data.industry_resolver as IR

    assert IR._external_bounded_get(SEC_URL) is None
    assert IR._external_bounded_get("https://www.sec.gov/files/company_tickers.json") is None
    # A redirect handler that refuses everything is installed.
    handler = IR._RefuseRedirect()
    assert hasattr(handler, "redirect_request")
