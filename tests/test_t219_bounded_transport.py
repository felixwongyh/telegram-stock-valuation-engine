"""T219 — bounded raw transport + explicit redirect rejection (offline)."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone

import pytest

from data import filing_artifact_bundle as fab
from tests._sec_test_transport import sec_test_client
from data.sec_edgar_client import (
    TEST_USER_AGENT,
    SecFetchStatus,
    _accumulate_within_bound,
)

CIK = "0000320193"
CIK_INT = "320193"
ACC = "0000320193-23-000106"
ACC_NODASH = "000032019323000106"
FORM = "10-K"
BASE = f"https://www.sec.gov/Archives/edgar/data/{CIK_INT}/{ACC_NODASH}"
INDEX_URL = BASE + "/index.json"
PRIMARY_URL = BASE + "/aapl-20230930.htm"
INSTANCE_URL = BASE + "/aapl-20230930_htm.xml"
FILING_INDEX_URL = BASE + f"/{ACC}-index.htm"
SID = f"sec:artifact:{CIK}:{ACC}:INDEX"
FIXED_AT = datetime(2023, 11, 3, 12, 0, tzinfo=timezone.utc)


# ---------------------------------------------------------------------------
# Streaming HTTP fakes (httpx-like ``stream`` context manager)
# ---------------------------------------------------------------------------
class _StreamResp:
    def __init__(self, status_code, chunks, *, history=None, is_redirect=False,
                 content_length=None):
        self.status_code = status_code
        self._chunks = list(chunks)
        self.history = list(history or [])
        self.is_redirect = is_redirect
        self.headers = {} if content_length is None else {"Content-Length": str(content_length)}
        self.closed = False
        self.consumed = 0

    def iter_bytes(self, chunk_size=None):
        for c in self._chunks:
            if self.closed:
                return
            self.consumed += len(c)
            yield c

    def close(self):
        self.closed = True


class _StreamCtx:
    def __init__(self, resp):
        self._resp = resp

    def __enter__(self):
        return self._resp

    def __exit__(self, *exc):
        self._resp.close()
        return False


class _StreamHTTP:
    def __init__(self, resp):
        self._resp = resp
        self.follow_redirects_seen = "unset"

    def stream(self, method, url, headers=None, follow_redirects=None):
        self.follow_redirects_seen = follow_redirects
        return _StreamCtx(self._resp)


class _RoutingStreamHTTP:
    def __init__(self, routes):
        self._routes = routes
        self.follow_redirects_seen = "unset"

    def stream(self, method, url, headers=None, follow_redirects=None):
        self.follow_redirects_seen = follow_redirects
        resp = self._routes.get(url, _StreamResp(404, []))
        return _StreamCtx(resp)


class _Resp:
    def __init__(self, status_code, content):
        self.status_code = status_code
        self.content = content


class _GetOnly:
    def __init__(self, status_code=200, body=b""):
        self._status = status_code
        self._body = body
        self.calls = []

    def get(self, url, headers=None):
        self.calls.append(url)
        return _Resp(self._status, self._body)


def _client(http):
    return sec_test_client(
        user_agent=TEST_USER_AGENT,
        allow_test_user_agent=True,
        client=http,
        min_interval_seconds=0,
        backoff_seconds=0.0,
        now_fn=lambda: FIXED_AT,
    )


# ---------------------------------------------------------------------------
# Bounded reading
# ---------------------------------------------------------------------------
def test_exact_limit_succeeds():
    body = b"abcdefghij"  # exactly 10 bytes
    http = _StreamHTTP(_StreamResp(200, [body[:5], body[5:]]))
    out = _client(http).fetch_raw_bounded(INDEX_URL, source_id=SID, max_bytes=10)
    assert out.ok, out.status
    assert out.body == body
    assert out.sha256 == hashlib.sha256(body).hexdigest()
    assert http._resp.consumed == 10
    assert http._resp.closed is True
    assert http.follow_redirects_seen is False  # not relying on client default


def test_one_byte_over_limit_refused():
    body = b"0123456789X"  # 11 bytes
    http = _StreamHTTP(_StreamResp(200, [body]))
    out = _client(http).fetch_raw_bounded(INDEX_URL, source_id=SID, max_bytes=10)
    assert out.status is SecFetchStatus.OVERSIZED
    assert out.body is None and out.sha256 is None


def test_oversized_stopped_before_full_consumption():
    resp = _StreamResp(200, [b"x" * 10 for _ in range(10)])  # 100 bytes in 10 chunks
    http = _StreamHTTP(resp)
    out = _client(http).fetch_raw_bounded(INDEX_URL, source_id=SID, max_bytes=15)
    assert out.status is SecFetchStatus.OVERSIZED
    assert resp.consumed < 100  # did not read the whole body
    assert resp.consumed <= 20  # 2 chunks (10+10) then >15
    assert resp.closed is True


def test_chunked_without_content_length_bounded():
    resp = _StreamResp(200, [b"x" * 7, b"x" * 7, b"x" * 7])  # 21 bytes, no Content-Length
    http = _StreamHTTP(resp)
    out = _client(http).fetch_raw_bounded(INDEX_URL, source_id=SID, max_bytes=10)
    assert "Content-Length" not in resp.headers
    assert out.status is SecFetchStatus.OVERSIZED


def test_misleading_content_length_does_not_bypass():
    resp = _StreamResp(200, [b"x" * 50], content_length=5)  # lies: claims 5, sends 50
    http = _StreamHTTP(resp)
    out = _client(http).fetch_raw_bounded(INDEX_URL, source_id=SID, max_bytes=10)
    assert resp.headers["Content-Length"] == "5"
    assert out.status is SecFetchStatus.OVERSIZED  # actual byte counter wins


def test_resource_cleanup_on_oversized():
    resp = _StreamResp(200, [b"x" * 100])
    http = _StreamHTTP(resp)
    out = _client(http).fetch_raw_bounded(INDEX_URL, source_id=SID, max_bytes=10)
    assert out.status is SecFetchStatus.OVERSIZED
    assert resp.closed is True


def test_within_limit_preserves_bytes_and_sha():
    body = b"<xbrli:xbrl>ok</xbrli:xbrl>"
    out = _client(_StreamHTTP(_StreamResp(200, [body]))).fetch_raw_bounded(
        INDEX_URL, source_id=SID, max_bytes=len(body))
    assert out.ok
    assert out.body == body
    assert out.sha256 == hashlib.sha256(body).hexdigest()


def test_empty_body_refused():
    out = _client(_StreamHTTP(_StreamResp(200, []))).fetch_raw_bounded(
        INDEX_URL, source_id=SID, max_bytes=10)
    assert out.status is SecFetchStatus.EMPTY_BODY


# ---------------------------------------------------------------------------
# Redirect rejection
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("code", [301, 302, 303, 307, 308])
def test_direct_redirects_refused(code):
    http = _StreamHTTP(_StreamResp(code, [b"redirect body"]))
    out = _client(http).fetch_raw_bounded(INDEX_URL, source_id=SID, max_bytes=1000)
    assert out.status is SecFetchStatus.REDIRECT
    assert out.body is None


def test_auto_follow_config_cannot_produce_bytes():
    # A client that auto-followed: final 200 but with non-empty redirect history.
    resp = _StreamResp(200, [b"final body"], history=["<redirect hop>"])
    out = _client(_StreamHTTP(resp)).fetch_raw_bounded(INDEX_URL, source_id=SID, max_bytes=1000)
    assert out.status is SecFetchStatus.REDIRECT
    assert out.body is None


def test_is_redirect_flag_refused():
    resp = _StreamResp(200, [b"x"], is_redirect=True)
    out = _client(_StreamHTTP(resp)).fetch_raw_bounded(INDEX_URL, source_id=SID, max_bytes=1000)
    assert out.status is SecFetchStatus.REDIRECT


def test_cross_host_redirect_refused():
    # A 3xx toward another host is refused like any redirect (Location never followed).
    resp = _StreamResp(301, [b""])
    out = _client(_StreamHTTP(resp)).fetch_raw_bounded(INDEX_URL, source_id=SID, max_bytes=1000)
    assert out.status is SecFetchStatus.REDIRECT


# ---------------------------------------------------------------------------
# T221: the bounded path REQUIRES a streaming client — no get() fallback.
# ---------------------------------------------------------------------------
def test_get_only_client_is_refused():
    http = _GetOnly(200, b"x" * 50)
    out = _client(http).fetch_raw_bounded(INDEX_URL, source_id=SID, max_bytes=10)
    assert out.status is SecFetchStatus.STREAMING_UNAVAILABLE
    assert out.body is None


def test_get_only_client_get_never_called():
    http = _GetOnly(200, b"x" * 50)
    _client(http).fetch_raw_bounded(INDEX_URL, source_id=SID, max_bytes=10)
    assert http.calls == []


def test_non_callable_stream_attribute_refused_without_get():
    http = _GetOnly(200, b"x")
    http.stream = "not callable"
    out = _client(http).fetch_raw_bounded(INDEX_URL, source_id=SID, max_bytes=10)
    assert out.status is SecFetchStatus.STREAMING_UNAVAILABLE
    assert http.calls == []


def test_streaming_response_closed_after_oversized():
    resp = _StreamResp(200, [b"x" * 50])
    out = _client(_StreamHTTP(resp)).fetch_raw_bounded(INDEX_URL, source_id=SID, max_bytes=10)
    assert out.status is SecFetchStatus.OVERSIZED
    assert resp.closed is True


# ---------------------------------------------------------------------------
# Invalid size limits
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("bad", [-1, 0, True, False, "10", 1.5, None])
def test_invalid_size_limits_refused(bad):
    http = _StreamHTTP(_StreamResp(200, [b"x"]))
    out = _client(http).fetch_raw_bounded(INDEX_URL, source_id=SID, max_bytes=bad)
    assert out.status is SecFetchStatus.INVALID_REQUEST
    assert not out.ok


@pytest.mark.parametrize("bad", [0, -1, True, "10", 1.5])
def test_t218_invalid_max_refused(bad):
    res = fab.fetch_filing_artifact_bundle(
        object(), cik=CIK, accession=ACC, form=FORM, max_artifact_bytes=bad)
    assert res.ok is False
    assert res.refusal.code == fab.RefusalCode.INVALID_MAX_BYTES


# ---------------------------------------------------------------------------
# End-to-end through T218 with a streaming transport
# ---------------------------------------------------------------------------
def _index_bytes():
    items = [
        {"name": "aapl-20230930.htm", "type": "text.gif", "size": "1", "last-modified": "2023-11-03"},
        {"name": "aapl-20230930_htm.xml", "type": "application/xml", "size": "1",
         "last-modified": "2023-11-03"},
    ]
    return json.dumps({"directory": {
        "name": f"/Archives/edgar/data/{CIK_INT}/{ACC_NODASH}",
        "parent-dir": f"/Archives/edgar/data/{CIK_INT}",
        "item": items,
    }}).encode()


def _index_htm():
    rows = [(FORM, "aapl-20230930.htm"), ("EX-101.INS", "aapl-20230930_htm.xml")]
    header = ("<tr><th>Seq</th><th>Description</th><th>Document</th>"
              "<th>Type</th><th>Size</th></tr>")
    body = "".join(
        f'<tr><td>{i + 1}</td><td>{typ}</td>'
        f'<td><a href="{BASE}/{name}">{name}</a></td><td>{typ}</td><td>1</td></tr>'
        for i, (typ, name) in enumerate(rows)
    )
    return f"<html><body><table>{header}{body}</table></body></html>".encode()


#: A structurally valid conventional XBRL instance (context + unit + numeric fact).
_VALID_INSTANCE_BODY = (
    '<?xml version="1.0" encoding="UTF-8"?>'
    '<xbrli:xbrl xmlns:xbrli="http://www.xbrl.org/2003/instance" '
    'xmlns:iso4217="http://www.xbrl.org/2003/iso4217" '
    'xmlns:us-gaap="http://fasb.org/us-gaap/2023">'
    '<xbrli:context id="c1"><xbrli:entity>'
    f'<xbrli:identifier scheme="http://www.sec.gov/CIK">{CIK}</xbrli:identifier>'
    "</xbrli:entity><xbrli:period>"
    "<xbrli:startDate>2022-10-01</xbrli:startDate><xbrli:endDate>2023-09-30</xbrli:endDate>"
    "</xbrli:period></xbrli:context>"
    '<xbrli:unit id="usd"><xbrli:measure>iso4217:USD</xbrli:measure></xbrli:unit>'
    '<us-gaap:Revenues contextRef="c1" unitRef="usd" decimals="-6">383285000000</us-gaap:Revenues>'
    "</xbrli:xbrl>"
).encode()


def test_t218_end_to_end_streaming_valid():
    routes = {
        INDEX_URL: _StreamResp(200, [_index_bytes()]),
        FILING_INDEX_URL: _StreamResp(200, [_index_htm()]),
        PRIMARY_URL: _StreamResp(200, [b"<html>primary</html>"]),
        INSTANCE_URL: _StreamResp(200, [_VALID_INSTANCE_BODY]),
    }
    res = fab.fetch_filing_artifact_bundle(
        _client(_RoutingStreamHTTP(routes)), cik=CIK, accession=ACC, form=FORM)
    assert res.ok, res.refusal
    assert res.bundle.xbrl_instance.body == _VALID_INSTANCE_BODY
    assert res.bundle.primary_document.body == b"<html>primary</html>"


def test_t218_end_to_end_streaming_redirect_refused():
    routes = {INDEX_URL: _StreamResp(302, [])}
    res = fab.fetch_filing_artifact_bundle(
        _client(_RoutingStreamHTTP(routes)), cik=CIK, accession=ACC, form=FORM, max_artifact_bytes=1000)
    assert res.ok is False
    assert res.refusal.code == fab.RefusalCode.REDIRECT_NOT_ALLOWED
    assert res.bundle is None


# ---------------------------------------------------------------------------
# T220 — application buffer never exceeds the cap (check before append)
# ---------------------------------------------------------------------------
def test_accumulate_exact_limit():
    ok, body, observed = _accumulate_within_bound([b"x" * 5, b"x" * 5], 10)
    assert ok is True
    assert body == b"x" * 10
    assert observed == 10


def test_accumulate_crossing_chunk_not_appended():
    # 10 + 10 would cross 15; the second chunk must not be appended.
    ok, body, observed = _accumulate_within_bound([b"x" * 10, b"x" * 10], 15)
    assert ok is False
    assert body == b""  # no truncated body
    assert observed == 10  # buffer stayed at the pre-crossing size


def test_accumulate_oversized_first_chunk_not_appended():
    ok, body, observed = _accumulate_within_bound([b"x" * 11], 10)
    assert ok is False
    assert body == b""
    assert observed == 0  # nothing appended


@pytest.mark.parametrize(
    "chunks,max_bytes",
    [
        ([b"x" * 5, b"x" * 5], 10),
        ([b"x" * 10, b"x" * 10], 15),
        ([b"x" * 3] * 10, 25),
        ([b"x" * 100], 10),
        ([b"x" * 7, b"x" * 7, b"x" * 7], 10),
    ],
)
def test_accumulate_never_exceeds_cap(chunks, max_bytes):
    ok, body, observed = _accumulate_within_bound(chunks, max_bytes)
    assert observed <= max_bytes  # application buffer never exceeds the cap
    if ok:
        assert body == b"".join(chunks)
    else:
        assert body == b""


def test_streaming_crossing_chunk_end_to_end():
    resp = _StreamResp(200, [b"x" * 10, b"x" * 10, b"y" * 10])
    http = _StreamHTTP(resp)
    out = _client(http).fetch_raw_bounded(INDEX_URL, source_id=SID, max_bytes=15)
    assert out.status is SecFetchStatus.OVERSIZED
    assert out.body is None
    assert resp.consumed == 20  # read 2 chunks; the 3rd was never iterated
    assert resp.closed is True
