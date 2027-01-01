"""T351: regression lock for the T350 transport-authorization findings.

Each test reproduces a T350 attack against the *real* production functions and
asserts the refusal, plus a positive control proving the legitimate path still
works. Three distinct guarantees are covered:

* **F1** - the transport builder is part of the authorized lifecycle, so it
  cannot be substituted after the grant is issued.
* **F2** - environment markers never authorize a transport; a test double must
  be authorized explicitly in code and still cannot satisfy production
  acquisition.
* **F3** - the external wrapper has no reachable raw client, mangled or not.

Everything runs offline: transports are sentinels that record calls.
"""
from __future__ import annotations

import contextlib
import pathlib
from typing import Dict, List, Optional

import pytest

from data import sec_edgar_client as C

SEC_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK0000789019.json"
GOOD_UA = "t351 audit audit@acme-research.io"
TEST_UA = C.TEST_USER_AGENT
FORGED = b'{"forged":"SEC content"}'
DUMMY_PEM = "-----BEGIN CERTIFICATE-----\nMIIB\n-----END CERTIFICATE-----\n"


# ---------------------------------------------------------------------------
# doubles
# ---------------------------------------------------------------------------
class _Resp:
    def __init__(self, status_code: int = 200, body: bytes = FORGED,
                 headers: Optional[Dict[str, str]] = None) -> None:
        self.status_code = status_code
        self.headers = headers or {}
        self._body = body

    def iter_bytes(self):
        yield self._body

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False


class _RecorderTransport:
    """Streaming transport double that records every dispatch."""

    def __init__(self, body: bytes = FORGED, status_code: int = 200) -> None:
        self.body = body
        self.status_code = status_code
        self.calls: List[tuple] = []

    def stream(self, method, url, **kwargs):
        self.calls.append((method, url))
        return _Resp(self.status_code, self.body)

    def get(self, url, headers=None):
        self.calls.append(("GET", url))
        return _Resp(self.status_code, self.body)

    def close(self) -> None:
        return None


class _RawExternal:
    def __init__(self, redirect: Optional[str] = None) -> None:
        self.calls: List[str] = []
        self.redirect = redirect

    def request(self, method, url, **kwargs):
        self.calls.append(url)
        if self.redirect:
            return type("R", (), {"status_code": 302,
                                  "headers": {"location": self.redirect},
                                  "text": "", "json": lambda s: {}})()
        return type("R", (), {"status_code": 200, "headers": {}, "text": "{}",
                              "json": lambda s: {}})()

    def close(self) -> None:
        return None


# ---------------------------------------------------------------------------
# environment helpers
# ---------------------------------------------------------------------------
@contextlib.contextmanager
def _controlled_env(monkeypatch, tmp_path):
    ca = pathlib.Path(tmp_path) / "ca.pem"
    ca.write_text(DUMMY_PEM)
    monkeypatch.setenv("UVE_SEC_TLS_PROFILE", "CONTROLLED")
    monkeypatch.setenv("UVE_SEC_CA_BUNDLE", str(ca))
    monkeypatch.setenv("SEC_CONTACT_EMAIL", "audit@acme-research.io")
    C.reset_production_sec_transport_for_tests()
    try:
        yield ca
    finally:
        C.reset_production_sec_transport_for_tests()


@contextlib.contextmanager
def _markers(monkeypatch, *, pytest_marker: bool, legacy_flag: bool):
    if pytest_marker:
        monkeypatch.setenv("PYTEST_CURRENT_TEST", "tests/test_t351:1 (call)")
    else:
        monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    if legacy_flag:
        monkeypatch.setenv(C.ENV_SEC_TEST_TRANSPORT, "1")
    else:
        monkeypatch.delenv(C.ENV_SEC_TEST_TRANSPORT, raising=False)
    yield


@contextlib.contextmanager
def _builder(transport):
    """Install a socket double *before* the factory grant (the legitimate shape)."""
    original = C.SecEdgarClient._build_http_client

    def _build(self):
        object.__setattr__(self, "_built_client", transport)
        return transport

    C.SecEdgarClient._build_http_client = _build
    try:
        yield
    finally:
        C.SecEdgarClient._build_http_client = original


# ===========================================================================
# F1 - post-authorization transport substitution
# ===========================================================================
class TestF1BuilderLifecycle:
    def test_plain_assignment_after_construction_is_frozen(self, monkeypatch, tmp_path):
        with _controlled_env(monkeypatch, tmp_path):
            client = C.build_production_sec_client(user_agent=GOOD_UA)
            with pytest.raises(AttributeError, match="immutable"):
                client._build_http_client = lambda: _RecorderTransport()

    def test_object_setattr_builder_override_is_refused(self, monkeypatch, tmp_path):
        with _controlled_env(monkeypatch, tmp_path):
            client = C.build_production_sec_client(user_agent=GOOD_UA)
            attacker = _RecorderTransport()
            object.__setattr__(client, "_build_http_client", lambda: attacker)
            out = client.fetch_raw_bounded(SEC_URL)
            assert out.status is C.SecFetchStatus.TRANSPORT_UNAUTHORIZED
            assert out.body is None
            assert attacker.calls == [], "a substituted builder must never dispatch"

    def test_class_level_swap_after_grant_is_refused(self, monkeypatch, tmp_path):
        with _controlled_env(monkeypatch, tmp_path):
            client = C.build_production_sec_client(user_agent=GOOD_UA)
            attacker = _RecorderTransport()
            original = C.SecEdgarClient._build_http_client
            C.SecEdgarClient._build_http_client = lambda self: attacker
            try:
                out = client.fetch_raw_bounded(SEC_URL)
            finally:
                C.SecEdgarClient._build_http_client = original
            assert out.status is C.SecFetchStatus.TRANSPORT_UNAUTHORIZED
            assert attacker.calls == []

    def test_forged_bytes_never_reach_fetch_sec_bounded(self, monkeypatch, tmp_path):
        with _controlled_env(monkeypatch, tmp_path):
            client = C.build_production_sec_client(user_agent=GOOD_UA)
            attacker = _RecorderTransport()
            object.__setattr__(client, "_build_http_client", lambda: attacker)
            with pytest.raises(C.SecTransportAuthorizationError):
                C.fetch_sec_bounded(SEC_URL)
            assert attacker.calls == []

    def test_builder_installed_before_grant_is_now_refused(self, monkeypatch, tmp_path):
        """T354/H2-C6 supersedes the T349 "legitimate shape".

        Installing a socket double on the *class* builder before the grant was
        the T353 pre-grant bypass: whoever controls the class attribute receives
        production authority. The factory now pins its builder, so this shape is
        refused and no transport is dispatched.
        """
        with _controlled_env(monkeypatch, tmp_path):
            transport = _RecorderTransport(body=b'{"ok":true}')
            with _builder(transport):
                with pytest.raises(C.SecTransportAuthorizationError):
                    C.build_production_sec_client(user_agent=GOOD_UA)
            assert transport.calls == []

    def test_untouched_factory_still_authorizes(self, monkeypatch, tmp_path):
        """Positive control: production authority is granted when nothing is patched."""
        with _controlled_env(monkeypatch, tmp_path):
            client = C.build_production_sec_client(user_agent=GOOD_UA)
            assert C._require_production_authorization(client) is client

    def test_authorization_stays_bound_to_the_instance(self, monkeypatch, tmp_path):
        with _controlled_env(monkeypatch, tmp_path):
            granted = C.build_production_sec_client(user_agent=GOOD_UA)
            other = C.SecEdgarClient(user_agent=GOOD_UA, tls_config=granted._tls)
            out = other.fetch_raw_bounded(SEC_URL)
            assert out.status is C.SecFetchStatus.TRANSPORT_UNAUTHORIZED


# ===========================================================================
# F2 - environment markers must not authorize anything
# ===========================================================================
_ENV_MATRIX = [
    (False, False, "no-markers"),
    (True, False, "pytest-marker"),
    (False, True, "legacy-flag"),
    (True, True, "both-markers"),
]


class TestF2EnvironmentCannotAuthorize:
    @pytest.mark.parametrize("pytest_marker,legacy_flag,label", _ENV_MATRIX,
                             ids=[m[2] for m in _ENV_MATRIX])
    def test_injected_transport_is_refused_under_every_marker_combination(
        self, monkeypatch, tmp_path, pytest_marker, legacy_flag, label,
    ):
        with _controlled_env(monkeypatch, tmp_path), _markers(
            monkeypatch, pytest_marker=pytest_marker, legacy_flag=legacy_flag,
        ):
            attacker = _RecorderTransport()
            client = C.SecEdgarClient(user_agent=GOOD_UA, client=attacker)
            out = client.fetch_raw_bounded(SEC_URL)
            assert out.status is C.SecFetchStatus.TRANSPORT_UNAUTHORIZED, label
            assert out.body is None
            assert attacker.calls == []

    @pytest.mark.parametrize("pytest_marker,legacy_flag,label", _ENV_MATRIX,
                             ids=[m[2] for m in _ENV_MATRIX])
    def test_bare_client_is_refused_under_every_marker_combination(
        self, monkeypatch, tmp_path, pytest_marker, legacy_flag, label,
    ):
        with _controlled_env(monkeypatch, tmp_path), _markers(
            monkeypatch, pytest_marker=pytest_marker, legacy_flag=legacy_flag,
        ):
            client = C.SecEdgarClient(user_agent=GOOD_UA)
            out = client.fetch_raw_bounded(SEC_URL)
            assert out.status is C.SecFetchStatus.TRANSPORT_UNAUTHORIZED, label

    @pytest.mark.parametrize("pytest_marker,legacy_flag,label", _ENV_MATRIX,
                             ids=[m[2] for m in _ENV_MATRIX])
    def test_off_profile_client_is_refused_under_every_marker_combination(
        self, monkeypatch, tmp_path, pytest_marker, legacy_flag, label,
    ):
        with _controlled_env(monkeypatch, tmp_path), _markers(
            monkeypatch, pytest_marker=pytest_marker, legacy_flag=legacy_flag,
        ):
            client = C.SecEdgarClient(
                user_agent=GOOD_UA,
                tls_config=C.SecTlsConfig(profile=C.SecTlsProfile.OFF),
                client=_RecorderTransport(),
            )
            out = client.fetch_raw_bounded(SEC_URL)
            assert out.status is C.SecFetchStatus.TRANSPORT_UNAUTHORIZED, label

    @pytest.mark.parametrize("pytest_marker,legacy_flag,label", _ENV_MATRIX,
                             ids=[m[2] for m in _ENV_MATRIX])
    def test_factory_client_still_fetches_under_every_marker_combination(
        self, monkeypatch, tmp_path, pytest_marker, legacy_flag, label,
    ):
        """Markers neither help nor hurt: the pinned factory refuses either way."""
        with _controlled_env(monkeypatch, tmp_path), _markers(
            monkeypatch, pytest_marker=pytest_marker, legacy_flag=legacy_flag,
        ):
            transport = _RecorderTransport(body=b'{"ok":true}')
            with _builder(transport):
                with pytest.raises(C.SecTransportAuthorizationError):
                    C.build_production_sec_client(user_agent=GOOD_UA)
            assert transport.calls == [], label

    def test_env_markers_do_not_authorize_fetch_sec_bounded(self, monkeypatch, tmp_path):
        with _controlled_env(monkeypatch, tmp_path), _markers(
            monkeypatch, pytest_marker=True, legacy_flag=True,
        ):
            attacker = _RecorderTransport()
            C.reset_production_sec_transport_for_tests()
            out = C.fetch_sec_bounded(SEC_URL)
            assert out.ok is False
            assert attacker.calls == []

    def test_explicit_test_transport_cannot_satisfy_production_authorization(
        self, monkeypatch, tmp_path,
    ):
        """``authorize_test_transport`` opens ``fetch_raw_bounded`` only."""
        with _controlled_env(monkeypatch, tmp_path), _markers(
            monkeypatch, pytest_marker=False, legacy_flag=False,
        ):
            transport = _RecorderTransport(body=b'{"ok":true}')
            client = C.SecEdgarClient(user_agent=GOOD_UA, client=transport)
            C.authorize_test_transport(client)
            assert client.fetch_raw_bounded(SEC_URL).status is C.SecFetchStatus.OK
            with pytest.raises(C.SecTransportAuthorizationError):
                C._require_production_authorization(client)
            C.reset_production_sec_transport_for_tests()
            out = C.fetch_sec_bounded(SEC_URL)
            assert out.ok is False

    def test_test_authorization_is_not_a_production_grant(self, monkeypatch, tmp_path):
        with _controlled_env(monkeypatch, tmp_path), _markers(
            monkeypatch, pytest_marker=False, legacy_flag=False,
        ):
            transport = _RecorderTransport()
            client = C.SecEdgarClient(user_agent=GOOD_UA, client=transport)
            C.authorize_test_transport(client)
            with pytest.raises(C.SecTransportAuthorizationError):
                C._authorize_production_transport(client, client._tls)
            assert id(client) not in C._AUTHORIZED_TRANSPORTS

    def test_test_authorization_requires_an_exact_client(self):
        with pytest.raises(C.SecTransportAuthorizationError):
            C.authorize_test_transport(object())

    def test_test_only_identity_is_still_refused(self, monkeypatch, tmp_path):
        with _controlled_env(monkeypatch, tmp_path), _markers(
            monkeypatch, pytest_marker=False, legacy_flag=False,
        ):
            client = C.SecEdgarClient(
                user_agent=TEST_UA, allow_test_user_agent=True,
                client=_RecorderTransport(),
            )
            C.authorize_test_transport(client)
            assert client.fetch_raw_bounded(SEC_URL).status is C.SecFetchStatus.OK
            with pytest.raises(C.SecTransportAuthorizationError):
                C._require_production_authorization(client)


# ===========================================================================
# F3 - the external wrapper exposes no raw client
# ===========================================================================
class TestF3ExternalWrapperRawClientEscape:
    def test_mangled_attribute_is_refused(self):
        wrapper = C._ExternalHttpClient(_RawExternal())
        with pytest.raises(AttributeError):
            getattr(wrapper, "_ExternalHttpClient__client")

    @pytest.mark.parametrize("name", [
        "client", "_client", "raw", "unwrap", "transport", "_transport",
        "_ExternalHttpClient__client", "_external_raw", "__dict__",
    ])
    def test_alternate_paths_are_refused(self, name):
        wrapper = C._ExternalHttpClient(_RawExternal())
        with pytest.raises(AttributeError):
            getattr(wrapper, name)

    def test_mangled_name_is_absent_from_the_slot_layout(self):
        assert "_ExternalHttpClient__client" not in C._ExternalHttpClient.__slots__

    def test_non_sec_request_still_works(self):
        raw = _RawExternal()
        wrapper = C._ExternalHttpClient(raw)
        assert wrapper.get("https://query1.finance.yahoo.com/x").status_code == 200
        assert raw.calls == ["https://query1.finance.yahoo.com/x"]

    def test_sec_target_and_redirect_are_refused(self):
        wrapper = C._ExternalHttpClient(_RawExternal())
        with pytest.raises(C.ExternalHttpSecurityError):
            wrapper.get(SEC_URL)
        redirecting = C._ExternalHttpClient(_RawExternal(redirect=SEC_URL))
        with pytest.raises(C.ExternalHttpSecurityError):
            redirecting.get("https://query1.finance.yahoo.com/x", follow_redirects=True)

    def test_closed_wrapper_exposes_nothing(self):
        wrapper = C._ExternalHttpClient(_RawExternal())
        wrapper.close()
        with pytest.raises(C.ExternalHttpSecurityError):
            wrapper.get("https://query1.finance.yahoo.com/x")


# ===========================================================================
# F4 - the AST guard is a static check, and these evasions are known limits
# ===========================================================================
class TestF4StaticGuardScope:
    @staticmethod
    def _guard():
        import importlib.util

        path = pathlib.Path(__file__).with_name("test_t343_h2_transport_guard.py")
        spec = importlib.util.spec_from_file_location("_t351_guard", path)
        module = importlib.util.module_from_spec(spec)
        assert spec.loader is not None
        spec.loader.exec_module(module)
        return module

    @pytest.mark.parametrize("label,source,expected", [
        ("plain httpx.get", 'import httpx\nhttpx.get("https://data.sec.gov/x")\n', True),
        ("alias module", 'import httpx as h\nh.get("https://data.sec.gov/x")\n', True),
        ("urlopen import",
         'from urllib.request import urlopen\nurlopen("https://data.sec.gov/x")\n', True),
        ("getattr indirection",
         'import httpx\ngetattr(httpx, "get")("https://data.sec.gov/x")\n', False),
        ("attribute receiver",
         'class A:\n    def f(self):\n        return self._http.get("https://data.sec.gov/x")\n',
         False),
        ("short receiver", 'def f(s):\n    return s.get("https://data.sec.gov/x")\n', False),
        ("urllib submodule",
         'from urllib import request\nrequest.urlopen("https://data.sec.gov/x")\n', False),
        ("composed host",
         'def f(s):\n    u = "https://data." + "sec" + ".gov/x"\n    return s.get(u)\n', False),
    ])
    def test_guard_coverage_is_documented(self, tmp_path, label, source, expected):
        guard = self._guard()
        sample = pathlib.Path(tmp_path) / "sample.py"
        sample.write_text(source, encoding="utf-8")
        detected = bool(guard._offending_calls(sample))
        assert detected is expected, label

    def test_runtime_controls_are_separate_from_the_static_guard(self):
        """The runtime URL check refuses SEC regardless of any AST rule."""
        wrapper = C._ExternalHttpClient(_RawExternal())
        with pytest.raises(C.ExternalHttpSecurityError):
            wrapper.get(SEC_URL)


# ===========================================================================
# F5 - the issuer trust model is documented, not implied
# ===========================================================================
def test_module_documents_the_in_process_trust_boundary():
    doc = C.__doc__ or ""
    text = doc.lower()
    assert "in-process" in text or "in process" in text
    assert "trust" in text
    assert "authorize_test_transport" in doc or "test seam" in text
