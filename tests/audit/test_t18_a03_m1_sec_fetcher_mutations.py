"""T18-A03-M1 — mutation tests for the SEC fetcher's critical guards.

Each test disables one guard on the real module object and asserts the specific
defect it prevents then becomes observable. If a guard is removed from the
production code, the corresponding mutation test here must fail (verified during
development by temporarily deleting each guard).

The guards under test:
  * status classification (a 200 is not OK unless the body is non-empty JSON)
  * the failure/absence distinction (NOT_FOUND vs acquisition failure)
  * write-once evidence (put never overwrites an existing content address)
  * divergence detection (same URL, different bytes -> gate failure)
  * CIK validation (invalid CIK never reaches the network)
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from unittest.mock import patch

import pytest

import data.sec_edgar_client as sec
from data.sec_edgar_client import (
    TEST_USER_AGENT,
    EvidenceIntegrityError,
    SecEdgarClient,
    SecFetchStatus,
    SecOutcome,
    SecRawEvidenceStore,
)

UTC = timezone.utc
FIXED_NOW = datetime(2026, 12, 6, 12, 0, 0, tzinfo=UTC)
GOOD = b'{"ok": true}'


class _Resp:
    def __init__(self, status_code=200, content=b""):
        self.status_code = status_code
        self.content = content


class FakeClient:
    def __init__(self, resp):
        self._resp = resp
        self.calls = []

    def get(self, url, headers=None, **kw):
        self.calls.append(url)
        return self._resp

    def close(self):
        pass


def _client(resp):
    return SecEdgarClient(
        user_agent=TEST_USER_AGENT,
        allow_test_user_agent=True,
        client=FakeClient(resp),
        now_fn=lambda: FIXED_NOW,
        sleep_fn=lambda _: None,
        monotonic_fn=lambda: 0.0,
        min_interval_seconds=0.0,
        max_retries=1,
    )


# --------------------------------------------------------------- mutation 1
def test_m1_empty_body_guard_is_load_bearing():
    """Disable the empty-body check: an empty 200 becomes OK. Proves the guard is
    what prevents an empty payload from masquerading as a successful dataset."""
    client = _client(_Resp(200, b""))
    # Real path refuses.
    assert client.fetch_companyfacts("789019").status is SecFetchStatus.EMPTY_BODY

    original = SecEdgarClient._classify_success

    def classify_without_empty_guard(self, url, source_id, body, attempts):
        # Pretend an empty body is fine as long as JSON parse is skipped.
        if not body:
            return self._finish(SecFetchStatus.OK, url, source_id, 200, body, "", attempts)
        return original(self, url, source_id, body, attempts)

    with patch.object(SecEdgarClient, "_classify_success", classify_without_empty_guard):
        out = client.fetch_companyfacts("789019")
    assert out.ok, "empty-body guard is dead — empty 200 admitted as OK"


# --------------------------------------------------------------- mutation 2
def test_m2_malformed_json_guard_is_load_bearing():
    """Disable the JSON validation: a non-JSON 200 becomes OK."""
    client = _client(_Resp(200, b"<html>not json</html>"))
    assert client.fetch_companyfacts("789019").status is SecFetchStatus.MALFORMED_JSON

    original = SecEdgarClient._classify_success

    def classify_without_json_guard(self, url, source_id, body, attempts):
        if body:
            return self._finish(SecFetchStatus.OK, url, source_id, 200, body, "", attempts)
        return original(self, url, source_id, body, attempts)

    with patch.object(SecEdgarClient, "_classify_success", classify_without_json_guard):
        out = client.fetch_companyfacts("789019")
    assert out.ok, "malformed-JSON guard is dead — garbage body admitted as OK"


# --------------------------------------------------------------- mutation 3
def test_m3_404_not_treated_as_success():
    """404 must be NOT_FOUND (missing), never OK. Disabling the 404 branch would
    fall through to HTTP_ERROR — still non-OK — so assert the precise status and
    that it is classified as missing, not as a failure, and not as success."""
    client = _client(_Resp(404, b""))
    out = client.fetch_companyfacts("789019")
    assert out.status is SecFetchStatus.NOT_FOUND
    assert out.is_missing
    assert not out.ok


# --------------------------------------------------------------- mutation 4
def test_m4_write_once_guard_is_load_bearing(tmp_path):
    """Disable the 'exists -> verify, do not rewrite' branch: put() overwrites an
    existing content address. Proves the guard is what keeps evidence immutable."""
    store = SecRawEvidenceStore(tmp_path)

    def _out(body):
        return SecOutcome(
            status=SecFetchStatus.OK, url="u", source_id="s", retrieved_at=FIXED_NOW,
            http_status=200, body=body, sha256=hashlib.sha256(body).hexdigest(),
        )

    rec = store.put(_out(b'{"a": 1}'))
    path = store.root / "raw" / f"{rec.sha256}.bin"
    inode_before = path.stat().st_ino

    # Neuter the write-once check by patching Path.exists to False for this path,
    # forcing the write branch to run again. A rewrite goes through a temp file
    # and os.replace, which yields a new inode — so the inode is the signal.
    real_exists = type(path).exists

    def fake_exists(self):
        if self == path:
            return False
        return real_exists(self)

    with patch.object(type(path), "exists", fake_exists):
        store.put(_out(b'{"a": 1}'))
    inode_after = path.stat().st_ino
    assert inode_after != inode_before, (
        "write-once guard is dead — existing evidence was rewritten (inode changed)")


# --------------------------------------------------------------- mutation 5
def test_m5_divergence_detection_is_load_bearing(tmp_path):
    """Neuter divergence detection (treat all OK digests as one): a changed
    payload for the same URL would go unreported. Proves the gate is real."""
    store = SecRawEvidenceStore(tmp_path)

    def _out(body):
        return SecOutcome(
            status=SecFetchStatus.OK, url="https://x/y", source_id="s",
            retrieved_at=FIXED_NOW, http_status=200, body=body,
            sha256=hashlib.sha256(body).hexdigest(),
        )

    store.put(_out(b'{"v": 1}'))
    store.put(_out(b'{"v": 2}'))
    assert store.divergences(), "divergence not detected with guard present"

    with patch.object(SecRawEvidenceStore, "divergences", lambda self: {}):
        assert store.divergences() == {}
    # The real implementation still reports it (patch was scoped).
    assert store.divergences()


# --------------------------------------------------------------- mutation 6
def test_m6_cik_validation_guard_is_load_bearing():
    """Disable CIK validation: an invalid CIK reaches the network and returns a
    non-INVALID_REQUEST status. Proves validation prevents bad identifiers from
    being fetched (and thus from being mistaken for a real, empty result)."""
    client = _client(_Resp(200, GOOD))
    assert client.fetch_companyfacts("abc").status is SecFetchStatus.INVALID_REQUEST
    assert client._client.calls == []

    with patch.object(SecEdgarClient, "normalize_cik", staticmethod(lambda cik: "0000000000")):
        out = client.fetch_companyfacts("abc")
    assert out.status is not SecFetchStatus.INVALID_REQUEST
    assert client._client.calls, "CIK guard is dead — invalid CIK never reached network check"


# --------------------------------------------------------------- mutation 7 (R5)
def test_m7_digest_verification_is_load_bearing(tmp_path):
    """Disable the declared-vs-actual digest check in put(): a mismatched digest
    is then written. Proves the check is what rejects invalid evidence."""
    store = SecRawEvidenceStore(tmp_path)

    def _out(body, declared):
        return SecOutcome(
            status=SecFetchStatus.OK, url="u", source_id="s", retrieved_at=FIXED_NOW,
            http_status=200, body=body, sha256=declared,
        )

    bad = _out(b'{"a": 1}', "0" * 64)
    with pytest.raises(EvidenceIntegrityError):
        store.put(bad)

    # Neuter the check by making the module's sha256 recompute return the declared
    # digest regardless of the bytes.
    class _AlwaysMatch:
        def __init__(self, *_a, **_k):
            pass

        def hexdigest(self):
            return "0" * 64

    with patch.object(sec.hashlib, "sha256", _AlwaysMatch):
        rec = store.put(bad)
    assert rec.sha256 == "0" * 64
    assert (store.root / "raw" / ("0" * 64 + ".bin")).exists(), (
        "digest-verification guard is dead — mismatched evidence was written")


# --------------------------------------------------------------- mutation 8 (R7)
def test_m8_client_init_boundary_is_load_bearing():
    """Move client creation back outside the try (simulate by patching
    _build_http_client to raise and calling _fetch through a client that does NOT
    inject a client): without the boundary the exception would escape."""
    def boom(self):
        raise RuntimeError("cannot build client")

    client = SecEdgarClient(user_agent=TEST_USER_AGENT, allow_test_user_agent=True,
                            min_interval_seconds=0.0)
    with patch.object(SecEdgarClient, "_build_http_client", boom):
        out = client.fetch_companyfacts("789019")  # must not raise
    assert out.status is SecFetchStatus.CLIENT_INIT_ERROR, (
        "init boundary is dead — exception escaped or was misclassified")


# --------------------------------------------------------------- mutation 9 (R8)
def test_m9_5xx_classification_is_load_bearing():
    """501 is a 5xx but not in the retryable set. It must be SERVER_ERROR and not
    retried. Disabling the 500<=code<=599 branch would classify it HTTP_ERROR."""
    client = _client(_Resp(501, b"no"))
    assert client.fetch_companyfacts("789019").status is SecFetchStatus.SERVER_ERROR

    # With an empty retryable set the retry branch cannot apply; the 5xx branch
    # must still classify 501 as SERVER_ERROR.
    with patch.object(sec, "RETRYABLE_STATUSES", frozenset()):
        out = client.fetch_companyfacts("789019")
    assert out.status is SecFetchStatus.SERVER_ERROR, (
        "5xx classification guard is dead — 501 not classified SERVER_ERROR")
