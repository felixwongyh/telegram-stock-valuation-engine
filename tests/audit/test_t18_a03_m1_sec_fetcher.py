"""T18-A03-M1 — SEC raw evidence fetcher tests.

Everything here is offline and deterministic: a fake HTTP client is injected and
the clock/sleep are stubbed, so no test touches the network. The tests enforce
the two properties M1 exists to guarantee:

1. No acquisition failure is ever reported as an empty success.
2. Raw evidence is preserved verbatim, content-addressed, and write-once.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone

import pytest

from tests._sec_test_transport import sec_test_client
from data.sec_edgar_client import (
    SecEdgarClient,
    RETRYABLE_STATUSES,
    TEST_USER_AGENT,
    EvidenceIntegrityError,
    EvidenceRecord,
    SecFetchStatus,
    SecOutcome,
    SecRawEvidenceStore,
)

UTC = timezone.utc
FIXED_NOW = datetime(2026, 12, 6, 12, 0, 0, tzinfo=UTC)


class _Resp:
    def __init__(self, status_code: int = 200, content: bytes = b"", json_raises: bool = False):
        self.status_code = status_code
        self.content = content
        self._json_raises = json_raises

    def json(self):
        if self._json_raises:
            raise ValueError("invalid json")
        return json.loads(self.content.decode("utf-8"))


class FakeClient:
    """Serves a scripted sequence of responses per URL; records every request."""

    def __init__(self, responses):
        # responses: dict[url-substring] -> _Resp | list[_Resp] | Exception
        self._responses = responses
        self.calls: list[tuple[str, dict]] = []
        self._counts: dict[str, int] = {}

    def get(self, url, headers=None, **kw):
        self.calls.append((url, headers or {}))
        for needle, resp in self._responses.items():
            if needle in url:
                if isinstance(resp, Exception):
                    raise resp
                if isinstance(resp, list):
                    i = self._counts.get(needle, 0)
                    self._counts[needle] = i + 1
                    return resp[min(i, len(resp) - 1)]
                return resp
        return _Resp(404, b"")

    def close(self):
        pass


def make_client(responses, *, max_retries=3):
    sleeps: list[float] = []
    return (
        sec_test_client(
            user_agent=TEST_USER_AGENT,
            allow_test_user_agent=True,
            client=FakeClient(responses),
            now_fn=lambda: FIXED_NOW,
            sleep_fn=sleeps.append,
            monotonic_fn=lambda: 0.0,
            min_interval_seconds=0.0,
            max_retries=max_retries,
        ),
        sleeps,
    )


GOOD = b'{"cik": "0000789019", "entityName": "MICROSOFT CORP"}'


# ===========================================================================
# Success path
# ===========================================================================
def test_success_returns_ok_with_body_and_sha():
    client, _ = make_client({"companyfacts": _Resp(200, GOOD)})
    out = client.fetch_companyfacts("789019")
    assert out.status is SecFetchStatus.OK
    assert out.ok
    assert out.body == GOOD
    assert out.sha256 == hashlib.sha256(GOOD).hexdigest()
    assert out.http_status == 200
    assert out.retrieved_at == FIXED_NOW


def test_user_agent_sent_on_every_request():
    client, _ = make_client({"companyfacts": _Resp(200, GOOD)})
    client.fetch_companyfacts("789019")
    _, headers = client._client.calls[0]
    assert headers["User-Agent"] == TEST_USER_AGENT


def test_missing_contact_fails_closed():
    with pytest.raises(ValueError):
        sec_test_client()


def test_placeholder_contact_fails_closed():
    with pytest.raises(ValueError):
        sec_test_client(user_agent="X/1.0 (research; contact@example.com)")
    with pytest.raises(ValueError):
        sec_test_client(contact_email="ops@example.com")


def test_user_agent_without_contact_fails_closed():
    with pytest.raises(ValueError):
        sec_test_client(user_agent="X/1.0 (research)")


def test_test_user_agent_requires_explicit_opt_in():
    with pytest.raises(ValueError):
        sec_test_client(user_agent=TEST_USER_AGENT, client=FakeClient({}))
    # With the explicit flag AND an injected client it is accepted (offline only).
    c = sec_test_client(user_agent=TEST_USER_AGENT, allow_test_user_agent=True,
                       client=FakeClient({}))
    assert c._ua == TEST_USER_AGENT


def test_fix2a_test_user_agent_blocked_from_default_client():
    """TEST_USER_AGENT must never reach the default (real) HTTP client path:
    constructing it with no injected client fails before any network call."""
    with pytest.raises(ValueError):
        sec_test_client(user_agent=TEST_USER_AGENT, allow_test_user_agent=True)
    # And even when the flag is set, client=None is refused.
    with pytest.raises(ValueError):
        sec_test_client(user_agent=TEST_USER_AGENT, allow_test_user_agent=True, client=None)


def test_fix2a_test_user_agent_with_fake_client_still_works():
    """Offline fake-client use remains fully supported."""
    client, _ = make_client({"companyfacts": _Resp(200, GOOD)})
    out = client.fetch_companyfacts("789019")
    assert out.status is SecFetchStatus.OK
    assert out.body == GOOD


def test_fix2a_real_contact_default_client_init_and_fake_request():
    """A real-contact UA can build the default HTTP client (construction only, no
    network) and can still serve a fake-client request."""
    c = sec_test_client(user_agent="V/1.0 (contact: qa@corp.example-real.io)",
                       min_interval_seconds=0.0)
    assert c._client is None  # will use the default build path
    assert c._ua != TEST_USER_AGENT
    # The default build path must succeed for a real-contact UA.
    built = c._build_http_client()
    assert built is not None
    built.close()
    # Fake-client request still works with a real contact UA.
    real, _ = make_client({"companyfacts": _Resp(200, GOOD)})
    out = real.fetch_companyfacts("789019")
    assert out.status is SecFetchStatus.OK


def test_real_contact_accepted_via_arg_and_env(monkeypatch):
    c1 = sec_test_client(contact_email="analyst@myfirm.io")
    assert "analyst@myfirm.io" in c1._ua
    c2 = sec_test_client(user_agent="V/1.0 (contact: me@corp.io)")
    assert c2._ua == "V/1.0 (contact: me@corp.io)"
    monkeypatch.setenv("SEC_CONTACT_EMAIL", "ops@realco.com")
    c3 = sec_test_client()
    assert "ops@realco.com" in c3._ua


# ===========================================================================
# Every failure mode is distinct and non-OK (never an empty success)
# ===========================================================================
@pytest.mark.parametrize(
    "resp, expected",
    [
        (_Resp(403, b"forbidden"), SecFetchStatus.FORBIDDEN),
        (_Resp(404, b""), SecFetchStatus.NOT_FOUND),
        (_Resp(500, b"boom"), SecFetchStatus.SERVER_ERROR),
        (_Resp(503, b"unavailable"), SecFetchStatus.SERVER_ERROR),
        (_Resp(429, b"slow down"), SecFetchStatus.RATE_LIMITED),
        (_Resp(400, b"bad"), SecFetchStatus.HTTP_ERROR),
        (_Resp(200, b""), SecFetchStatus.EMPTY_BODY),
        (_Resp(200, b"not json {"), SecFetchStatus.MALFORMED_JSON),
    ],
)
def test_failure_modes_are_distinct_and_non_ok(resp, expected):
    client, _ = make_client({"companyfacts": resp})
    out = client.fetch_companyfacts("789019")
    assert out.status is expected
    assert not out.ok
    # The critical anti-pattern: a failure must never look like an empty success.
    if expected in (SecFetchStatus.EMPTY_BODY, SecFetchStatus.NOT_FOUND):
        assert out.body is None
    else:
        # Any body SEC actually returned is preserved for evidence, even on error.
        assert out.body == resp.content


def test_not_found_is_missing_not_failure():
    client, _ = make_client({"companyfacts": _Resp(404, b"")})
    out = client.fetch_companyfacts("789019")
    assert out.is_missing
    assert not out.is_acquisition_failure


def test_rate_limit_is_acquisition_failure_not_missing():
    client, _ = make_client({"companyfacts": _Resp(429, b"slow")}, max_retries=2)
    out = client.fetch_companyfacts("789019")
    assert out.is_acquisition_failure
    assert not out.is_missing


def test_retryable_status_is_retried_then_succeeds():
    responses = [_Resp(503, b"x"), _Resp(503, b"x"), _Resp(200, GOOD)]
    client, sleeps = make_client({"companyfacts": responses}, max_retries=3)
    out = client.fetch_companyfacts("789019")
    assert out.ok
    assert out.attempts == 3
    assert len(sleeps) == 2  # two backoffs before the third attempt


def test_retry_exhaustion_preserves_error_body():
    responses = [_Resp(500, b"err-a"), _Resp(500, b"err-b")]
    client, _ = make_client({"companyfacts": responses}, max_retries=2)
    out = client.fetch_companyfacts("789019")
    assert out.status is SecFetchStatus.SERVER_ERROR
    assert out.body == b"err-b"  # last error body preserved
    assert out.attempts == 2


def test_timeout_is_classified_and_retried():
    class ReadTimeout(Exception):
        pass

    client, sleeps = make_client(
        {"companyfacts": ReadTimeout("timed out")}, max_retries=2
    )
    out = client.fetch_companyfacts("789019")
    assert out.status is SecFetchStatus.TIMEOUT
    assert not out.ok
    assert out.body is None
    assert len(sleeps) == 1


def test_network_error_is_classified():
    class ConnectError(Exception):
        pass

    client, _ = make_client({"companyfacts": ConnectError("no route")})
    out = client.fetch_companyfacts("789019")
    assert out.status is SecFetchStatus.NETWORK_ERROR
    assert not out.ok


def test_forbidden_is_terminal_no_retry():
    client, sleeps = make_client({"companyfacts": _Resp(403, b"no")}, max_retries=3)
    out = client.fetch_companyfacts("789019")
    assert out.status is SecFetchStatus.FORBIDDEN
    assert out.attempts == 1
    assert sleeps == []


def test_not_found_is_terminal_no_retry():
    client, sleeps = make_client({"companyfacts": _Resp(404, b"")}, max_retries=3)
    out = client.fetch_companyfacts("789019")
    assert out.attempts == 1
    assert sleeps == []


# ===========================================================================
# Input validation — invalid identifiers never reach the network
# ===========================================================================
@pytest.mark.parametrize("bad_cik", ["abc", "", "0", 0, True, None, -5])
def test_invalid_cik_returns_invalid_request_without_network(bad_cik):
    client, _ = make_client({"companyfacts": _Resp(200, GOOD)})
    out = client.fetch_companyfacts(bad_cik)
    assert out.status is SecFetchStatus.INVALID_REQUEST
    assert client._client.calls == []


@pytest.mark.parametrize("bad", ["../etc/passwd", "", "a b", "x" * 200, 123, None])
def test_invalid_taxonomy_or_tag_rejected(bad):
    client, _ = make_client({"companyconcept": _Resp(200, GOOD)})
    out = client.fetch_companyconcept("789019", bad, "Revenues")
    assert out.status is SecFetchStatus.INVALID_REQUEST
    out2 = client.fetch_companyconcept("789019", "us-gaap", bad)
    assert out2.status is SecFetchStatus.INVALID_REQUEST
    assert client._client.calls == []


def test_cik_normalization_forms():
    assert SecEdgarClient.normalize_cik(789019) == "0000789019"
    assert SecEdgarClient.normalize_cik("789019") == "0000789019"
    assert SecEdgarClient.normalize_cik("CIK0000789019") == "0000789019"
    assert SecEdgarClient.normalize_cik(" 789019 ") == "0000789019"


# ===========================================================================
# Endpoint URL construction
# ===========================================================================
def test_companyconcept_url_shape():
    client, _ = make_client({"companyconcept": _Resp(200, GOOD)})
    client.fetch_companyconcept("789019", "us-gaap", "Revenues")
    url, _ = client._client.calls[0]
    assert url == (
        "https://data.sec.gov/api/xbrl/companyconcept/CIK0000789019/us-gaap/Revenues.json"
    )


def test_companyfacts_url_shape():
    client, _ = make_client({"companyfacts": _Resp(200, GOOD)})
    client.fetch_companyfacts("789019")
    url, _ = client._client.calls[0]
    assert url == "https://data.sec.gov/api/xbrl/companyfacts/CIK0000789019.json"


# ===========================================================================
# Raw evidence store: content-addressed, write-once, reproducible
# ===========================================================================
def _ok_outcome(body: bytes, url="u", source_id="s") -> SecOutcome:
    return SecOutcome(
        status=SecFetchStatus.OK, url=url, source_id=source_id,
        retrieved_at=FIXED_NOW, http_status=200, body=body,
        sha256=hashlib.sha256(body).hexdigest(),
    )


def test_store_preserves_bytes_verbatim(tmp_path):
    store = SecRawEvidenceStore(tmp_path)
    body = b'{"entityName": "A\xc2\xa0B"}'  # non-ASCII preserved exactly
    rec = store.put(_ok_outcome(body))
    assert rec.sha256 == hashlib.sha256(body).hexdigest()
    assert store.get_bytes(rec.sha256) == body


def test_store_is_write_once_never_overwrites(tmp_path):
    store = SecRawEvidenceStore(tmp_path)
    body = b'{"a": 1}'
    rec1 = store.put(_ok_outcome(body))
    path = store.root / "raw" / f"{rec1.sha256}.bin"
    mtime_before = path.stat().st_mtime_ns
    rec2 = store.put(_ok_outcome(body))  # same bytes again
    assert rec1.sha256 == rec2.sha256
    assert path.stat().st_mtime_ns == mtime_before  # untouched


def test_store_manifest_is_append_only(tmp_path):
    store = SecRawEvidenceStore(tmp_path)
    store.put(_ok_outcome(b'{"a": 1}'))
    store.put(_ok_outcome(b'{"a": 2}'))
    recs = store.records()
    assert len(recs) == 2
    assert {r.sha256 for r in recs} == {
        hashlib.sha256(b'{"a": 1}').hexdigest(),
        hashlib.sha256(b'{"a": 2}').hexdigest(),
    }


def test_store_records_failures_without_payload(tmp_path):
    store = SecRawEvidenceStore(tmp_path)
    out = SecOutcome(
        status=SecFetchStatus.FORBIDDEN, url="u", source_id="s",
        retrieved_at=FIXED_NOW, http_status=403, body=None, sha256=None,
        error_detail="HTTP 403",
    )
    rec = store.put(out)
    assert rec.sha256 is None
    assert rec.http_status == 403
    assert rec.status == "FORBIDDEN"
    # Failure recorded, but no raw bytes written.
    assert not (store.root / "raw").exists() or not any((store.root / "raw").iterdir())


def test_divergences_detects_changed_payload_for_same_url(tmp_path):
    store = SecRawEvidenceStore(tmp_path)
    store.put(_ok_outcome(b'{"v": 1}', url="https://x/y"))
    assert store.divergences() == {}  # one payload so far
    store.put(_ok_outcome(b'{"v": 2}', url="https://x/y"))  # changed bytes
    div = store.divergences()
    assert "https://x/y" in div
    assert len(div["https://x/y"]) == 2


def test_identical_payloads_do_not_register_divergence(tmp_path):
    store = SecRawEvidenceStore(tmp_path)
    store.put(_ok_outcome(b'{"v": 1}', url="https://x/y"))
    store.put(_ok_outcome(b'{"v": 1}', url="https://x/y"))
    assert store.divergences() == {}


def test_store_detects_corrupted_evidence(tmp_path):
    store = SecRawEvidenceStore(tmp_path)
    rec = store.put(_ok_outcome(b'{"a": 1}'))
    path = store.root / "raw" / f"{rec.sha256}.bin"
    path.write_bytes(b"tampered")  # corrupt on disk
    with pytest.raises(RuntimeError):
        store.get_bytes(rec.sha256)


# ===========================================================================
# Determinism / reproducibility
# ===========================================================================
def test_same_bytes_same_sha_across_clients():
    c1, _ = make_client({"companyfacts": _Resp(200, GOOD)})
    c2, _ = make_client({"companyfacts": _Resp(200, GOOD)})
    assert c1.fetch_companyfacts("789019").sha256 == c2.fetch_companyfacts("789019").sha256


def test_two_identical_payloads_produce_identical_manifest_records(tmp_path):
    body = GOOD
    s1 = SecRawEvidenceStore(tmp_path / "a")
    s2 = SecRawEvidenceStore(tmp_path / "b")
    r1 = s1.put(_ok_outcome(body))
    r2 = s2.put(_ok_outcome(body))
    # Everything except the store root is identical.
    assert r1.sha256 == r2.sha256
    assert r1.status == r2.status
    assert r1.size == r2.size


# ===========================================================================
# R5 — evidence digest verified against bytes before any write
# ===========================================================================
def _outcome_with(body: bytes, declared_sha):
    return SecOutcome(
        status=SecFetchStatus.OK, url="u", source_id="s", retrieved_at=FIXED_NOW,
        http_status=200, body=body, sha256=declared_sha,
    )


def test_r5_valid_digest_accepted(tmp_path):
    store = SecRawEvidenceStore(tmp_path)
    body = b'{"a": 1}'
    rec = store.put(_outcome_with(body, hashlib.sha256(body).hexdigest()))
    assert rec.sha256 == hashlib.sha256(body).hexdigest()
    assert store.get_bytes(rec.sha256) == body


def test_r5_incorrect_digest_rejected(tmp_path):
    store = SecRawEvidenceStore(tmp_path)
    with pytest.raises(EvidenceIntegrityError):
        store.put(_outcome_with(b'{"a": 1}', "0" * 64))


def test_r5_missing_digest_rejected(tmp_path):
    store = SecRawEvidenceStore(tmp_path)
    with pytest.raises(EvidenceIntegrityError):
        store.put(_outcome_with(b'{"a": 1}', None))


def test_r5_rejection_creates_no_raw_file(tmp_path):
    store = SecRawEvidenceStore(tmp_path)
    with pytest.raises(EvidenceIntegrityError):
        store.put(_outcome_with(b'{"a": 1}', "f" * 64))
    raw_dir = store.root / "raw"
    assert not raw_dir.exists() or not any(raw_dir.iterdir())


def test_r5_rejection_appends_no_manifest_entry(tmp_path):
    store = SecRawEvidenceStore(tmp_path)
    with pytest.raises(EvidenceIntegrityError):
        store.put(_outcome_with(b'{"a": 1}', "f" * 64))
    assert store.records() == []


# ===========================================================================
# R7 — HTTP client initialization failure is contained
# ===========================================================================
def test_r7_client_init_exception_does_not_escape(monkeypatch):
    """If constructing the default HTTP client raises, the client returns an
    explicit CLIENT_INIT_ERROR outcome rather than letting the exception escape."""
    def boom(self):
        raise RuntimeError("cannot build client")

    monkeypatch.setattr(SecEdgarClient, "_build_http_client", boom)
    client = sec_test_client(
        user_agent="V/1.0 (contact: qa@corp.example-real.io)",
        min_interval_seconds=0.0)
    out = client.fetch_companyfacts("789019")  # must not raise
    assert out.status is SecFetchStatus.CLIENT_INIT_ERROR
    assert not out.ok
    assert out.is_acquisition_failure


def test_r7_timeout_distinct_from_init_error():
    class ReadTimeout(Exception):
        pass

    client, _ = make_client({"companyfacts": ReadTimeout("t")}, max_retries=1)
    out = client.fetch_companyfacts("789019")
    assert out.status is SecFetchStatus.TIMEOUT
    assert out.status is not SecFetchStatus.CLIENT_INIT_ERROR


# ===========================================================================
# R8 — full 5xx classification, explicit retryable set
# ===========================================================================
def test_r8_retryable_statuses_explicit():
    assert RETRYABLE_STATUSES == frozenset({429, 500, 502, 503, 504})


@pytest.mark.parametrize("code", [500, 501, 502, 503, 504, 505, 599])
def test_r8_all_5xx_are_server_error(code):
    client, _ = make_client({"companyfacts": _Resp(code, b"err")}, max_retries=1)
    out = client.fetch_companyfacts("789019")
    assert out.status is SecFetchStatus.SERVER_ERROR
    assert out.body == b"err"  # final body preserved


def test_r8_501_not_retried():
    """501 is a 5xx but not transient: classified SERVER_ERROR, no retry."""
    client, sleeps = make_client({"companyfacts": _Resp(501, b"no")}, max_retries=3)
    out = client.fetch_companyfacts("789019")
    assert out.status is SecFetchStatus.SERVER_ERROR
    assert out.attempts == 1
    assert sleeps == []


def test_r8_505_not_retried():
    client, sleeps = make_client({"companyfacts": _Resp(505, b"ver")}, max_retries=3)
    out = client.fetch_companyfacts("789019")
    assert out.status is SecFetchStatus.SERVER_ERROR
    assert out.attempts == 1
    assert sleeps == []


def test_r8_retryable_5xx_retried_then_exhausted():
    responses = [_Resp(500, b"a"), _Resp(503, b"b")]
    client, sleeps = make_client({"companyfacts": responses}, max_retries=2)
    out = client.fetch_companyfacts("789019")
    assert out.status is SecFetchStatus.SERVER_ERROR
    assert out.attempts == 2
    assert out.body == b"b"  # last body preserved
    assert len(sleeps) == 1
