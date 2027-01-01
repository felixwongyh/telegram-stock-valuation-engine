"""T339 — controlled TLS transport and bounded acquisition behaviour.

Every case uses a real local TLS server and the real production client. The
certificates are test-only; no SEC host is contacted and no SEC pin is claimed.
"""
from __future__ import annotations

import ssl
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

httpx = pytest.importorskip("httpx")

from tests._sec_test_transport import sec_test_client
from data.sec_edgar_client import (  # noqa: E402
    ENV_SEC_CA_BUNDLE,
    ENV_SEC_TLS_PROFILE,
    SEC_TLS_HOST_ALLOWLIST,
    SecEdgarClient,
    SecFetchStatus,
    SecTlsConfig,
    SecTlsConfigError,
    SecTlsProfile,
    resolve_sec_tls_config,
)

TLS_DIR = Path(__file__).parent / "fixtures" / "f8_tls"
UA = "F8 Audit f8-audit@openhands.dev"


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):  # silence test server
        return

    def do_GET(self):  # noqa: N802
        mode = getattr(self.server, "mode", "ok")
        if mode == "redirect":
            self.send_response(302)
            self.send_header("Location", "/elsewhere")
            self.end_headers()
            return
        if mode == "slow":
            time.sleep(0.4)
        body = b"x" * (200 if mode == "big" else 16)
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture
def https_server():
    servers = []

    def start(cert: str, key: str, *, mode: str = "ok"):
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        httpd.mode = mode
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(TLS_DIR / cert, TLS_DIR / key)
        httpd.socket = ctx.wrap_socket(httpd.socket, server_side=True)
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        servers.append(httpd)
        return httpd

    yield start
    for httpd in servers:
        httpd.shutdown()
        httpd.server_close()


def _config(ca: str = "ca1.cert.pem", *, timeout: float = 2.0) -> SecTlsConfig:
    return SecTlsConfig(
        profile=SecTlsProfile.CONTROLLED,
        ca_bundle_path=TLS_DIR / ca,
        host_allowlist=frozenset({"127.0.0.1", "localhost"}),
        timeout_seconds=timeout,
    )


def _client(config: SecTlsConfig, *, retries: int = 1) -> SecEdgarClient:
    # T351/F2: explicit test authorization (no environment marker participates).
    return sec_test_client(
        user_agent=UA,
        tls_config=config,
        max_retries=retries,
        min_interval_seconds=0.0,
    )


def test_controlled_profile_verifies_against_explicit_ca(https_server):
    server = https_server("server.cert.pem", "server.key.pem")
    url = f"https://127.0.0.1:{server.server_port}/ok"
    outcome = _client(_config()).fetch_raw(url)
    assert outcome.status is SecFetchStatus.OK
    assert outcome.body == b"x" * 16


def test_controlled_profile_refuses_untrusted_ca(https_server):
    server = https_server("wrongca.cert.pem", "wrongca.key.pem")
    url = f"https://127.0.0.1:{server.server_port}/ok"
    outcome = _client(_config("ca1.cert.pem")).fetch_raw(url)
    assert outcome.status is SecFetchStatus.NETWORK_ERROR
    assert not outcome.ok


def test_controlled_profile_refuses_hostname_mismatch(https_server):
    server = https_server("wronghost.cert.pem", "wronghost.key.pem")
    url = f"https://127.0.0.1:{server.server_port}/ok"
    outcome = _client(_config()).fetch_raw(url)
    assert outcome.status is SecFetchStatus.NETWORK_ERROR


def test_controlled_profile_ignores_ambient_proxy_and_ca_env(https_server, monkeypatch):
    server = https_server("server.cert.pem", "server.key.pem")
    url = f"https://127.0.0.1:{server.server_port}/ok"
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:1")
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:1")
    monkeypatch.setenv("SSL_CERT_FILE", str(TLS_DIR / "ca2.cert.pem"))
    monkeypatch.setenv("REQUESTS_CA_BUNDLE", str(TLS_DIR / "ca2.cert.pem"))
    outcome = _client(_config("ca1.cert.pem")).fetch_raw(url)
    assert outcome.status is SecFetchStatus.OK


def test_controlled_profile_refuses_redirect(https_server):
    server = https_server("server.cert.pem", "server.key.pem", mode="redirect")
    url = f"https://127.0.0.1:{server.server_port}/ok"
    outcome = _client(_config()).fetch_raw(url)
    assert outcome.status is SecFetchStatus.REDIRECT
    assert not outcome.ok


def test_bounded_fetch_enforces_byte_cap(https_server):
    server = https_server("server.cert.pem", "server.key.pem", mode="big")
    url = f"https://127.0.0.1:{server.server_port}/ok"
    outcome = _client(_config()).fetch_raw_bounded(url, max_bytes=8)
    assert outcome.status is SecFetchStatus.OVERSIZED
    assert not outcome.ok


def test_controlled_profile_enforces_explicit_timeout(https_server):
    server = https_server("server.cert.pem", "server.key.pem", mode="slow")
    url = f"https://127.0.0.1:{server.server_port}/ok"
    outcome = _client(_config(timeout=0.1), retries=1).fetch_raw(url)
    assert outcome.status is SecFetchStatus.TIMEOUT


def test_host_allowlist_is_enforced_before_connecting(https_server):
    server = https_server("server.cert.pem", "server.key.pem")
    url = f"https://127.0.0.1:{server.server_port}/ok"
    config = SecTlsConfig(
        profile=SecTlsProfile.CONTROLLED,
        ca_bundle_path=TLS_DIR / "ca1.cert.pem",
        host_allowlist=SEC_TLS_HOST_ALLOWLIST,
        timeout_seconds=1.0,
    )
    outcome = _client(config).fetch_raw(url)
    assert outcome.status is SecFetchStatus.HOST_NOT_ALLOWED


def test_controlled_profile_requires_https(https_server):
    server = https_server("server.cert.pem", "server.key.pem")
    outcome = _client(_config()).fetch_raw(f"http://127.0.0.1:{server.server_port}/ok")
    assert outcome.status is SecFetchStatus.INVALID_REQUEST


def test_env_parser_defaults_off_and_requires_bundle_for_controlled():
    assert resolve_sec_tls_config({}).profile is SecTlsProfile.OFF
    with pytest.raises(SecTlsConfigError):
        resolve_sec_tls_config({ENV_SEC_TLS_PROFILE: "CONTROLLED"})
    with pytest.raises(SecTlsConfigError):
        resolve_sec_tls_config({ENV_SEC_TLS_PROFILE: "CONTROLLED",
                                ENV_SEC_CA_BUNDLE: "/nonexistent/ca.pem"})
    with pytest.raises(SecTlsConfigError):
        resolve_sec_tls_config({ENV_SEC_TLS_PROFILE: "MAYBE"})
    cfg = resolve_sec_tls_config({
        ENV_SEC_TLS_PROFILE: "CONTROLLED",
        ENV_SEC_CA_BUNDLE: str(TLS_DIR / "ca1.cert.pem"),
        "UVE_SEC_TLS_TIMEOUT_SECONDS": "5",
    })
    assert cfg.profile is SecTlsProfile.CONTROLLED
    assert cfg.ca_bundle_path == TLS_DIR / "ca1.cert.pem"
    assert cfg.timeout_seconds == 5.0
