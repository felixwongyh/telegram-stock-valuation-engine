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

from tests._sec_test_transport import authorize_test_client, sec_test_client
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
    return sec_test_client(
        user_agent=TEST_USER_AGENT,
        allow_test_user_agent=True,
        client=FakeClient(resp),
        now_fn=lambda: FIXED_NOW,
        sleep_fn=lambda _: None,
        monotonic_fn=lambda: 0.0,
        min_interval_seconds=0.0,
        max_retries=1,
    )


class _SeqFakeClient:
    """Serves a scripted sequence of responses (last one repeats)."""

    def __init__(self, resps):
        self._resps = resps
        self.calls = 0

    def get(self, url, headers=None, **kw):
        self.calls += 1
        return self._resps[min(self.calls - 1, len(self._resps) - 1)]

    def close(self):
        pass


def _retry_client(resps, *, max_retries):
    sleeps: list[float] = []
    c = sec_test_client(
        user_agent=TEST_USER_AGENT,
        allow_test_user_agent=True,
        client=_SeqFakeClient(resps),
        now_fn=lambda: FIXED_NOW,
        sleep_fn=sleeps.append,
        monotonic_fn=lambda: 0.0,
        min_interval_seconds=0.0,
        max_retries=max_retries,
    )
    return c, sleeps


# --------------------------------------------------------------- mutation 1
def test_m1_empty_body_guard_is_load_bearing():
    """Disable the empty-body check: an empty 200 becomes OK. Proves the guard is
    what prevents an empty payload from masquerading as a successful dataset."""
    client = _client(_Resp(200, b""))
    # Real path refuses.
    assert client.fetch_companyfacts("789019").status is SecFetchStatus.EMPTY_BODY

    # T341: the empty-body refusal now exists at two layers (bounded acceptance
    # for every endpoint, and the JSON classifier for the JSON endpoints). A
    # mutation must remove *both* to make the defect observable; removing one is
    # already sufficient to keep the payload out, which is the point.
    original = SecEdgarClient._classify_success
    original_once = SecEdgarClient._bounded_materialized_once

    def classify_without_empty_guard(self, url, source_id, body, attempts):
        # Pretend an empty body is fine as long as JSON parse is skipped.
        if not body:
            return self._finish(SecFetchStatus.OK, url, source_id, 200, body, "", attempts)
        return original(self, url, source_id, body, attempts)

    def once_without_empty_guard(self, client_, url, source_id, max_bytes, attempts, headers):
        action, payload = original_once(
            self, client_, url, source_id, max_bytes, attempts, headers,
        )
        if getattr(payload, "status", None) is SecFetchStatus.EMPTY_BODY:
            return ("return", self._finish(
                SecFetchStatus.OK, url, source_id, 200, b"", "", attempts,
            ))
        return action, payload

    with patch.object(SecEdgarClient, "_classify_success", classify_without_empty_guard), \
            patch.object(SecEdgarClient, "_bounded_materialized_once", once_without_empty_guard):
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
class _No404BranchClient(SecEdgarClient):
    """Mutant: the dedicated ``404 -> NOT_FOUND`` branch is removed, so 404 falls
    through to the generic ``HTTP_ERROR`` branch. 403/429/5xx handling is left
    unchanged, so this mutation isolates the 404 classification only."""

    def _non_200(self, code, url, source_id, attempts, *, body=None):
        # T341: every production endpoint now classifies through ``_non_200``, so
        # the mutation lives here. 5xx/429/403 are unchanged.
        if 500 <= code <= 599:
            return ("return", self._finish(SecFetchStatus.SERVER_ERROR, url, source_id,
                                           code, body, f"HTTP {code}", attempts))
        if code == 429:
            return ("return", self._finish(SecFetchStatus.RATE_LIMITED, url, source_id,
                                           code, body, "HTTP 429", attempts))
        # MUTATION: no 404 branch — 404 falls through to HTTP_ERROR below.
        if code == 403:
            return ("return", self._finish(SecFetchStatus.FORBIDDEN, url, source_id,
                                           code, body, "HTTP 403", attempts))
        return ("return", self._finish(SecFetchStatus.HTTP_ERROR, url, source_id,
                                       code, body, f"HTTP {code}", attempts))


def test_m3_404_not_treated_as_success():
    """Prove the dedicated ``404 -> NOT_FOUND`` classification is load-bearing.

    Original: 404 -> NOT_FOUND (missing, not a failure, not OK).
    Mutant (404 branch removed): 404 -> HTTP_ERROR (not missing, not OK).
    The test compares both sides and fails if the original loses its 404 branch.
    """
    original = _client(_Resp(404, b""))
    o = original.fetch_companyfacts("789019")
    assert o.status is SecFetchStatus.NOT_FOUND
    assert o.is_missing is True
    assert o.is_acquisition_failure is False
    assert o.ok is False

    mutant = _mutant_client(_No404BranchClient, _Resp(404, b""))
    m = mutant.fetch_companyfacts("789019")
    assert m.status is SecFetchStatus.HTTP_ERROR
    assert m.is_missing is False
    assert m.is_acquisition_failure is True
    assert m.ok is False


def test_m3_404_distinct_from_403_429_5xx():
    """404 must stay a distinct 'missing' classification, never confused with
    403 (FORBIDDEN), 429 (RATE_LIMITED), or 5xx (SERVER_ERROR)."""
    def status_for(code):
        return _client(_Resp(code, b"")).fetch_companyfacts("789019").status

    assert status_for(404) is SecFetchStatus.NOT_FOUND
    assert status_for(403) is SecFetchStatus.FORBIDDEN
    assert status_for(429) is SecFetchStatus.RATE_LIMITED
    assert status_for(500) is SecFetchStatus.SERVER_ERROR
    assert status_for(503) is SecFetchStatus.SERVER_ERROR
    # 404 is the only one classified as missing.
    missing = [c for c in (403, 404, 429, 500, 503)
               if _client(_Resp(c, b"")).fetch_companyfacts("789019").is_missing]
    assert missing == [404]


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
class _NoInitBoundaryClient(SecEdgarClient):
    """Mutant: client construction hoisted OUTSIDE any try/except. A construction
    failure therefore escapes to the caller instead of becoming CLIENT_INIT_ERROR.
    This is a real mutation implementation, not a re-assertion of the original."""

    def _fetch_bounded(self, url, **kwargs):
        # MUTATION: construction is hoisted out of the try/except, so a build
        # failure escapes instead of becoming CLIENT_INIT_ERROR.
        if self._client is None:
            self._build_http_client()
        return super()._fetch_bounded(url, **kwargs)


def test_m8_client_init_boundary_is_load_bearing():
    """Prove the init-exception boundary is load-bearing.

    Original: a construction failure returns CLIENT_INIT_ERROR (no raise).
    Mutant (construction outside try): the same failure escapes as RuntimeError.
    The test detects this difference; that is what makes the guard load-bearing.
    """
    def boom(self):
        raise RuntimeError("cannot build client")

    # A real contact UA so construction succeeds; client=None exercises the
    # default build path (TEST_USER_AGENT may not use it — see FIX2-A).
    real_ua = "ValuationEngine-Audit/1.0 (research; contact: qa@corp.example-real.io)"

    original = sec_test_client(user_agent=real_ua, min_interval_seconds=0.0)
    with patch.object(SecEdgarClient, "_build_http_client", boom):
        out = original.fetch_companyfacts("789019")
    assert out.status is SecFetchStatus.CLIENT_INIT_ERROR  # contained
    assert not out.ok

    mutant = _NoInitBoundaryClient(user_agent=real_ua, min_interval_seconds=0.0)
    with patch.object(SecEdgarClient, "_build_http_client", boom):
        with pytest.raises(RuntimeError):
            mutant.fetch_companyfacts("789019")  # mutation lets it escape


# --------------------------------------------------------------- mutation 9 (R8)
class _No5xxBranchClient(SecEdgarClient):
    """Mutant: the ``500 <= code <= 599`` classification branch is removed
    entirely, so 501/505/599 fall through to HTTP_ERROR. Retry policy is left
    untouched; classification is what this mutation removes."""

    def _non_200(self, code, url, source_id, attempts, *, body=None):
        # T341: classification-only mutation at the bounded classifier.
        # MUTATION: no 5xx branch. Non-5xx handling below is unchanged.
        if code == 429:
            return ("return", self._finish(SecFetchStatus.RATE_LIMITED, url, source_id,
                                           code, body, "HTTP 429", attempts))
        if code == 404:
            return ("return", self._finish(SecFetchStatus.NOT_FOUND, url, source_id,
                                           code, body, "HTTP 404", attempts))
        if code == 403:
            return ("return", self._finish(SecFetchStatus.FORBIDDEN, url, source_id,
                                           code, body, "HTTP 403", attempts))
        return ("return", self._finish(SecFetchStatus.HTTP_ERROR, url, source_id,
                                       code, body, f"HTTP {code}", attempts))


def _mutant_client(mutant_cls, resp):
    # T351/F2: the mutant is a *subclass*, which production authorization refuses
    # outright; test authorization is explicit and allows it for this probe only.
    return authorize_test_client(mutant_cls(
        user_agent=TEST_USER_AGENT,
        allow_test_user_agent=True,
        client=FakeClient(resp),
        now_fn=lambda: FIXED_NOW,
        sleep_fn=lambda _: None,
        monotonic_fn=lambda: 0.0,
        min_interval_seconds=0.0,
        max_retries=1,
    ), allow_subclass=True)


def test_m9_5xx_classification_is_load_bearing():
    """Prove the 5xx classification branch is load-bearing (classification only).

    Original: 501/505/599 -> SERVER_ERROR.
    Mutant (branch removed): the same codes -> HTTP_ERROR.
    The test detects the difference, so the branch is what produces SERVER_ERROR.
    """
    for code in (501, 505, 599):
        original = _client(_Resp(code, b"x"))
        assert original.fetch_companyfacts("789019").status is SecFetchStatus.SERVER_ERROR
        mutant = _mutant_client(_No5xxBranchClient, _Resp(code, b"x"))
        assert mutant.fetch_companyfacts("789019").status is SecFetchStatus.HTTP_ERROR, (
            f"5xx classification guard is dead — {code} not SERVER_ERROR under original")


def test_m9_retry_policy_is_separate_from_classification():
    """Retry policy verified independently of classification: 501 is a 5xx but
    non-transient (attempts==1, no sleep); 500 is transient (retried)."""
    # 501: classified SERVER_ERROR and NOT retried.
    c501, sleeps501 = _retry_client([_Resp(501, b"no")], max_retries=3)
    out501 = c501.fetch_companyfacts("789019")
    assert out501.status is SecFetchStatus.SERVER_ERROR
    assert out501.attempts == 1
    assert sleeps501 == []

    # 500: classified SERVER_ERROR and retried up to exhaustion.
    c500, sleeps500 = _retry_client([_Resp(500, b"a"), _Resp(500, b"b")], max_retries=2)
    out500 = c500.fetch_companyfacts("789019")
    assert out500.status is SecFetchStatus.SERVER_ERROR
    assert out500.attempts == 2
    assert len(sleeps500) == 1
