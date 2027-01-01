"""T347 regression lock for the T346 transport/provenance findings.

The tests deliberately use the production functions.  Transports are in-process
recording doubles installed *before* the factory grant (the legitimate T349/T351
test shape); no live network is used.
"""
from __future__ import annotations

import hashlib
import pathlib
import types
from typing import Any

import pytest

from data import sec_edgar_client as C

SEC_URL = "https://data.sec.gov/submissions/CIK0000320193.json"
GOOD_UA = "T347 audit audit@acme-research.io"
FORGED = b'{"forged":"SEC content"}'
DUMMY_PEM = "-----BEGIN CERTIFICATE-----\nMIIB\n-----END CERTIFICATE-----\n"


class _Resp:
    status_code = 200
    headers: dict[str, str] = {}

    def __init__(self, body: bytes = FORGED) -> None:
        self._body = body

    def iter_bytes(self):
        yield self._body

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False


class _Recorder:
    def __init__(self, body: bytes = FORGED) -> None:
        self.body = body
        self.calls: list[tuple[str, str]] = []

    def stream(self, method: str, url: str, **_kwargs: Any):
        self.calls.append((method, url))
        return _Resp(self.body)

    def get(self, url: str, **_kwargs: Any):
        self.calls.append(("GET", url))
        return _Resp(self.body)

    def close(self) -> None:
        return None


@pytest.fixture
def controlled(monkeypatch, tmp_path):
    ca = pathlib.Path(tmp_path) / "ca.pem"
    ca.write_text(DUMMY_PEM, encoding="utf-8")
    monkeypatch.setenv(C.ENV_SEC_TLS_PROFILE, "CONTROLLED")
    monkeypatch.setenv(C.ENV_SEC_CA_BUNDLE, str(ca))
    monkeypatch.setenv("SEC_CONTACT_EMAIL", "audit@acme-research.io")
    monkeypatch.delenv(C.ENV_SEC_TEST_TRANSPORT, raising=False)
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    C.reset_production_sec_transport_for_tests()
    try:
        yield ca
    finally:
        C.reset_production_sec_transport_for_tests()


def _builder(transport: _Recorder):
    def build(self):
        object.__setattr__(self, "_built_client", transport)
        return transport
    return build


def _factory_with(transport: _Recorder):
    original = C.SecEdgarClient._build_http_client
    built = _builder(transport)
    C.SecEdgarClient._build_http_client = built
    try:
        return C.build_production_sec_client(user_agent=GOOD_UA)
    finally:
        C.SecEdgarClient._build_http_client = original


def test_pre_grant_class_builder_substitution_is_refused(controlled):
    """T354/H2-C6: the T353 pre-grant bypass is closed at the factory."""
    with pytest.raises(C.SecTransportAuthorizationError):
        _factory_with(_Recorder())


def test_factory_grant_rejects_post_authorization_builder_substitution(controlled):
    # T354/H2-C6: the class builder can no longer be substituted, so the
    # client is obtained from the pinned factory without any patch.
    client = C.build_production_sec_client(user_agent=GOOD_UA)
    attacker = _Recorder()
    object.__setattr__(client, "_build_http_client", _builder(attacker))
    out = client.fetch_raw_bounded(SEC_URL)
    assert out.status is C.SecFetchStatus.TRANSPORT_UNAUTHORIZED
    assert out.body is None
    assert attacker.calls == []


def test_factory_grant_rejects_post_authorization_class_builder_swap(controlled):
    # T354/H2-C6: the class builder can no longer be substituted, so the
    # client is obtained from the pinned factory without any patch.
    client = C.build_production_sec_client(user_agent=GOOD_UA)
    attacker = _Recorder()
    original = C.SecEdgarClient._build_http_client
    C.SecEdgarClient._build_http_client = _builder(attacker)
    try:
        out = client.fetch_raw_bounded(SEC_URL)
    finally:
        C.SecEdgarClient._build_http_client = original
    assert out.status is C.SecFetchStatus.TRANSPORT_UNAUTHORIZED
    assert attacker.calls == []


def test_test_authorization_cannot_be_attached_to_production_grant(controlled):
    # T354/H2-C6: the class builder can no longer be substituted, so the
    # client is obtained from the pinned factory without any patch.
    client = C.build_production_sec_client(user_agent=GOOD_UA)
    with pytest.raises(C.SecTransportAuthorizationError):
        C.authorize_test_transport(client)
    assert id(client) not in C._TEST_TRANSPORTS


def test_test_authorization_cannot_satisfy_fetch_sec_bounded(controlled):
    attacker = _Recorder()
    client = C.SecEdgarClient(user_agent=GOOD_UA, client=attacker)
    C.authorize_test_transport(client)
    assert client.fetch_raw_bounded(SEC_URL).status is C.SecFetchStatus.OK
    with pytest.raises(C.SecTransportAuthorizationError):
        C._require_production_authorization(client)
    assert attacker.calls and len(attacker.calls) == 1


def test_environment_markers_do_not_open_evidence_seam_or_authorize(
    controlled, monkeypatch,
):
    monkeypatch.setenv(C.ENV_SEC_TEST_TRANSPORT, "1")
    monkeypatch.setenv("PYTEST_CURRENT_TEST", "tests/audit:1")
    assert C.sec_test_seam_active() is False
    attacker = _Recorder()
    client = C.SecEdgarClient(user_agent=GOOD_UA, client=attacker)
    assert client.fetch_raw_bounded(SEC_URL).status is C.SecFetchStatus.TRANSPORT_UNAUTHORIZED
    assert attacker.calls == []


def test_evidence_seam_is_explicit_only_and_has_no_production_authority(controlled):
    from data.filing_evidence import FilingBusinessExtractor

    attacker = _Recorder()
    with pytest.raises(C.SecTransportAuthorizationError):
        FilingBusinessExtractor(client=attacker)
    with C.test_sec_seam():
        extractor = FilingBusinessExtractor(client=attacker)
        response = extractor._get(SEC_URL)
        assert response.status_code == 200
    assert attacker.calls == [("GET", SEC_URL)]


def test_alternate_production_apis_refuse_arbitrary_sec_clients(controlled):
    import data.filing_share_extractor as FSE
    import data.segment_revenue as SR

    attacker = _Recorder()
    with pytest.raises(C.SecTransportAuthorizationError):
        SR.resolve_segments("AAPL", client=attacker, offline=False)
    with pytest.raises(C.SecTransportAuthorizationError):
        FSE.fetch_filing_instance_authenticated(
            record={"cik": "0000320193", "accession": "0000320193-26-000020"},
            instance_name="aapl-20260627_htm.xml",
            client=attacker,
        )
    assert attacker.calls == []


def test_external_wrapper_has_no_module_or_instance_raw_escape():
    assert not hasattr(C, "_EXTERNAL_RAW_CLIENTS")
    assert not hasattr(C, "_external_raw")
    wrapper = C._ExternalHttpClient(_Recorder())
    for name in (
        "client", "_client", "raw", "unwrap", "transport", "_transport",
        "_ExternalHttpClient__client", "_external_raw", "_EXTERNAL_RAW_CLIENTS",
        "__dict__",
    ):
        with pytest.raises(AttributeError):
            getattr(wrapper, name)
    with pytest.raises(C.ExternalHttpSecurityError):
        wrapper.get(SEC_URL)


def test_transport_policy_digest_is_deterministic_and_changes_with_policy(controlled):
    # T354/H2-C6: the class builder can no longer be substituted, so the
    # client is obtained from the pinned factory without any patch.
    client = C.build_production_sec_client(user_agent=GOOD_UA)
    first = client.transport_policy_sha256
    assert first == C.transport_policy_sha256(client)
    assert first != C.transport_policy_sha256(
        C.SecEdgarClient(
            user_agent=GOOD_UA,
            tls_config=C.SecTlsConfig(
                profile=C.SecTlsProfile.CONTROLLED,
                ca_bundle_path=pathlib.Path(controlled),
                ca_bundle_sha256="0" * 64,
            ),
        )
    )


def _fake_evidence(*, shard_digest: str = "a" * 64,
                   row_digest: str = "b" * 64):
    return types.SimpleNamespace(
        ok=True,
        cik="0000000001",
        accession="accession",
        submissions_sha256="c" * 64,
        index_sha256="d" * 64,
        primary_binding=types.SimpleNamespace(artifact_sha256="e" * 64),
        instance_binding=types.SimpleNamespace(artifact_sha256="f" * 64),
        submissions_shards=(("shard.json", shard_digest),),
        selected_shard_name="shard.json",
        selected_shard_sha256=shard_digest,
        selected_row_sha256=row_digest,
    )


def test_transport_policy_and_historical_shard_provenance_change_bundle():
    from analysis.ttm_production_identity import trust_bundle_from_evidence

    source = hashlib.sha256(b"companyfacts").hexdigest()
    base = trust_bundle_from_evidence(
        source, [_fake_evidence()], transport_policy_sha256="1" * 64,
    )
    other_policy = trust_bundle_from_evidence(
        source, [_fake_evidence()], transport_policy_sha256="2" * 64,
    )
    changed_shard = trust_bundle_from_evidence(
        source, [_fake_evidence(shard_digest="3" * 64)],
        transport_policy_sha256="1" * 64,
    )
    changed_row = trust_bundle_from_evidence(
        source, [_fake_evidence(row_digest="4" * 64)],
        transport_policy_sha256="1" * 64,
    )
    assert len({base, other_policy, changed_shard, changed_row}) == 4
