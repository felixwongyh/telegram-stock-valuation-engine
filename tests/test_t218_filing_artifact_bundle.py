"""T218 — controlled SEC filing artifact bundle (offline, deterministic)."""

from __future__ import annotations

import dataclasses
import hashlib
import inspect
import json
from datetime import datetime, timezone

import pytest

from data import filing_artifact_bundle as fab
from data.sec_edgar_client import (
    TEST_USER_AGENT,
    SecEdgarClient,
    SecFetchStatus,
    SecOutcome,
)

CIK = "0000320193"
CIK_INT = "320193"
ACC = "0000320193-23-000106"
ACC_NODASH = "000032019323000106"
FORM = "10-K"

BASE = f"https://www.sec.gov/Archives/edgar/data/{CIK_INT}/{ACC_NODASH}"
INDEX_URL = BASE + "/index.json"
PRIMARY_NAME = "aapl-20230930.htm"
INSTANCE_NAME = "aapl-20230930_htm.xml"
PRIMARY_URL = BASE + "/" + PRIMARY_NAME
INSTANCE_URL = BASE + "/" + INSTANCE_NAME

PRIMARY_BODY = b"<html>primary document</html>"
INSTANCE_BODY = b"<xbrli:xbrl>instance</xbrli:xbrl>"
FIXED_AT = datetime(2023, 11, 3, 12, 0, tzinfo=timezone.utc)


# ---------------------------------------------------------------------------
# Offline fixtures
# ---------------------------------------------------------------------------
def _items(*, form=FORM, primary=PRIMARY_NAME, instance=INSTANCE_NAME,
           primary_dupes=0, instance_dupes=0, extra=None):
    items = [
        {"name": primary, "type": form, "size": "111", "last-modified": "2023-11-03"},
        {"name": instance, "type": "EX-101.INS", "size": "222", "last-modified": "2023-11-03"},
        {"name": "aapl-20230930_cal.xml", "type": "EX-101.CAL", "size": "33", "last-modified": "2023-11-03"},
    ]
    for i in range(primary_dupes):
        items.append({"name": f"dup{i}.htm", "type": form, "size": "1", "last-modified": "2023-11-03"})
    for i in range(instance_dupes):
        items.append({"name": f"dup{i}.xml", "type": "EX-101.INS", "size": "1", "last-modified": "2023-11-03"})
    if extra:
        items.extend(extra)
    return items


def _index_bytes(*, name=ACC, parent=CIK_INT, items=None):
    if items is None:
        items = _items()
    return json.dumps({"directory": {"name": name, "parent-dir": parent, "item": items}}).encode("utf-8")


class _Resp:
    def __init__(self, status_code, content):
        self.status_code = status_code
        self.content = content

    def iter_bytes(self):
        yield self.content


class _StreamCtx:
    def __init__(self, resp):
        self._resp = resp

    def __enter__(self):
        return self._resp

    def __exit__(self, *exc):
        return False


class _FakeHTTP:
    def __init__(self, routes):
        self._routes = routes
        self.calls = []
        self.stream_calls = []

    def get(self, url, headers=None):
        self.calls.append(url)
        status, body = self._routes.get(url, (404, b"not found"))
        return _Resp(status, body)

    def stream(self, method, url, headers=None, follow_redirects=None):
        # T221: the bounded path streams. ``follow_redirects`` must be False.
        self.stream_calls.append((url, follow_redirects))
        status, body = self._routes.get(url, (404, b"not found"))
        return _StreamCtx(_Resp(status, body))


def _routes(*, index_body=None, index_status=200, primary_status=200, instance_status=200,
            primary_body=PRIMARY_BODY, instance_body=INSTANCE_BODY):
    if index_body is None:
        index_body = _index_bytes()
    return {
        INDEX_URL: (index_status, index_body),
        PRIMARY_URL: (primary_status, primary_body),
        INSTANCE_URL: (instance_status, instance_body),
    }


def _client(routes):
    return SecEdgarClient(
        user_agent=TEST_USER_AGENT,
        allow_test_user_agent=True,
        client=_FakeHTTP(routes),
        min_interval_seconds=0,
        backoff_seconds=0.0,
        now_fn=lambda: FIXED_AT,
    )


def _fetch(routes, **kw):
    return fab.fetch_filing_artifact_bundle(_client(routes), cik=kw.pop("cik", CIK),
                                            accession=kw.pop("accession", ACC),
                                            form=kw.pop("form", FORM), **kw)


class _StubTransport:
    def __init__(self, outcome):
        self._outcome = outcome
        self.calls = []

    def fetch_raw_bounded(self, url, *, source_id=None, max_bytes=None):
        self.calls.append((url, source_id))
        return self._outcome


def _outcome(*, url=INDEX_URL, source_id=f"sec:artifact:{CIK}:{ACC}:INDEX",
             body=None, sha256=None, ok=True, status=None):
    if body is None:
        body = _index_bytes()
    if sha256 is None:
        sha256 = hashlib.sha256(body).hexdigest()
    return SecOutcome(
        status=status or (SecFetchStatus.OK if ok else SecFetchStatus.FORBIDDEN),
        url=url,
        source_id=source_id,
        retrieved_at=FIXED_AT,
        http_status=200 if ok else 403,
        body=body,
        sha256=sha256,
    )


# ---------------------------------------------------------------------------
# Valid bundle
# ---------------------------------------------------------------------------
def test_valid_bundle():
    res = _fetch(_routes())
    assert res.ok, res.refusal
    assert res.refusal is None
    b = res.bundle
    assert b.cik == CIK and b.accession == ACC and b.form == FORM

    idx, prim, inst = b.index, b.primary_document, b.xbrl_instance
    assert idx.identity.role is fab.ArtifactRole.INDEX
    assert prim.identity.role is fab.ArtifactRole.PRIMARY_DOCUMENT
    assert inst.identity.role is fab.ArtifactRole.XBRL_INSTANCE

    assert prim.body == PRIMARY_BODY
    assert inst.body == INSTANCE_BODY
    for art, url, filename in (
        (idx, INDEX_URL, "index.json"),
        (prim, PRIMARY_URL, PRIMARY_NAME),
        (inst, INSTANCE_URL, INSTANCE_NAME),
    ):
        ident = art.identity
        assert ident.cik == CIK and ident.accession == ACC
        assert ident.url == url
        assert ident.filename == filename
        assert ident.byte_length == len(art.body)
        assert ident.sha256 == hashlib.sha256(art.body).hexdigest()
        assert ident.source_id == f"sec:artifact:{CIK}:{ACC}:{ident.role.value}"
        assert ident.http_status == 200
        assert ident.retrieved_at == FIXED_AT

    # Index metadata preserved on the selected documents (not on the index).
    assert prim.identity.index_name == PRIMARY_NAME and prim.identity.index_type == "10-K"
    assert inst.identity.index_name == INSTANCE_NAME and inst.identity.index_type == "EX-101.INS"
    assert idx.identity.index_name is None


def test_byte_integrity_preserved_exactly():
    res = _fetch(_routes())
    assert res.ok
    assert res.bundle.xbrl_instance.body == INSTANCE_BODY
    assert res.bundle.xbrl_instance.identity.sha256 == hashlib.sha256(INSTANCE_BODY).hexdigest()
    assert res.bundle.xbrl_instance.identity.byte_length == len(INSTANCE_BODY)


def test_result_immutable():
    b = _fetch(_routes()).bundle
    with pytest.raises(dataclasses.FrozenInstanceError):
        b.cik = "x"  # type: ignore[misc]
    with pytest.raises(dataclasses.FrozenInstanceError):
        b.primary_document.identity.sha256 = "0" * 64  # type: ignore[misc]
    assert isinstance(b.primary_document.body, bytes)
    with pytest.raises(ValueError):
        # A tampered artifact (digest does not match bytes) cannot form a bundle.
        bad = fab.RetrievedFilingArtifact(
            identity=dataclasses.replace(b.primary_document.identity, sha256="0" * 64),
            body=b.primary_document.body,
        )
        fab.FilingArtifactBundle(cik=b.cik, accession=b.accession, form=b.form,
                                 index=b.index, primary_document=bad,
                                 xbrl_instance=b.xbrl_instance, retrieved_at=b.retrieved_at)


# ---------------------------------------------------------------------------
# Identity validation
# ---------------------------------------------------------------------------
def test_invalid_cik():
    res = _fetch(_routes(), cik="not-a-cik")
    assert res.ok is False and res.refusal.code == fab.RefusalCode.INVALID_CIK


def test_invalid_accession():
    res = _fetch(_routes(), accession="0000320193-23")
    assert res.refusal.code == fab.RefusalCode.INVALID_ACCESSION


def test_amendment_form_rejected():
    res = _fetch(_routes(), form="10-K/A")
    assert res.refusal.code == fab.RefusalCode.AMENDMENT_NOT_SUPPORTED


def test_accession_cik_mismatch_via_parent_dir():
    res = _fetch(_routes(index_body=_index_bytes(parent="999999")))
    assert res.refusal.code == fab.RefusalCode.ACCESSION_CIK_MISMATCH


def test_index_directory_name_mismatch():
    res = _fetch(_routes(index_body=_index_bytes(name="0000320193-22-000001")))
    assert res.refusal.code == fab.RefusalCode.ACCESSION_MISMATCH


# ---------------------------------------------------------------------------
# Index acquisition refusals
# ---------------------------------------------------------------------------
def test_non_ok_index_response():
    res = _fetch(_routes(index_status=403))
    assert res.refusal.code == fab.RefusalCode.INDEX_FETCH_FAILED


def test_empty_index_body():
    res = _fetch(_routes(index_body=b""))
    assert res.refusal.code == fab.RefusalCode.INDEX_EMPTY_BODY


def test_malformed_index_json():
    res = _fetch(_routes(index_body=b"{not valid json"))
    assert res.refusal.code == fab.RefusalCode.INDEX_MALFORMED_JSON


def test_index_missing_directory():
    res = _fetch(_routes(index_body=json.dumps({"nope": 1}).encode()))
    assert res.refusal.code == fab.RefusalCode.INDEX_MISSING_DIRECTORY


def test_index_redirect_is_refused():
    # T219: redirects are refused explicitly (never followed), not just via HTTP_ERROR.
    res = _fetch(_routes(index_status=302))
    assert res.refusal.code == fab.RefusalCode.REDIRECT_NOT_ALLOWED


# ---------------------------------------------------------------------------
# Document selection refusals
# ---------------------------------------------------------------------------
def test_missing_primary_document():
    res = _fetch(_routes(index_body=_index_bytes(items=_items(form="10-Q"))))
    assert res.refusal.code == fab.RefusalCode.MISSING_PRIMARY_DOCUMENT


def test_ambiguous_primary_document():
    res = _fetch(_routes(index_body=_index_bytes(items=_items(primary_dupes=1))))
    assert res.refusal.code == fab.RefusalCode.AMBIGUOUS_PRIMARY_DOCUMENT


def test_missing_xbrl_instance():
    items = [it for it in _items() if it["type"] != "EX-101.INS"]
    res = _fetch(_routes(index_body=_index_bytes(items=items)))
    assert res.refusal.code == fab.RefusalCode.MISSING_XBRL_INSTANCE


def test_ambiguous_xbrl_instance():
    res = _fetch(_routes(index_body=_index_bytes(items=_items(instance_dupes=1))))
    assert res.refusal.code == fab.RefusalCode.AMBIGUOUS_XBRL_INSTANCE


def test_path_traversal_refused():
    res = _fetch(_routes(index_body=_index_bytes(items=_items(primary="../etc/passwd"))))
    assert res.refusal.code == fab.RefusalCode.UNSAFE_ARCHIVE_PATH


def test_primary_instance_collision_refused():
    items = _items(primary="same.htm")
    items[1]["name"] = "same.htm"  # instance points at the primary document
    res = _fetch(_routes(index_body=_index_bytes(items=items)))
    assert res.refusal.code == fab.RefusalCode.PRIMARY_INSTANCE_COLLISION


def test_unexpected_host_helper():
    assert fab._is_expected_archive_url(INDEX_URL, CIK_INT, ACC_NODASH) is True
    assert fab._is_expected_archive_url("https://evil.example/x", CIK_INT, ACC_NODASH) is False
    assert fab._is_expected_archive_url("http://www.sec.gov/x", CIK_INT, ACC_NODASH) is False
    assert fab._is_expected_archive_url(BASE.replace(ACC_NODASH, "0" * 18) + "/index.json",
                                        CIK_INT, ACC_NODASH) is False


def test_unexpected_host_end_to_end(monkeypatch):
    monkeypatch.setattr(fab, "_INDEX_URL",
                        "https://evil.example/Archives/edgar/data/{cik}/{accession}/index.json")
    res = _fetch(_routes())
    assert res.refusal.code == fab.RefusalCode.UNEXPECTED_HOST


# ---------------------------------------------------------------------------
# Body integrity / size
# ---------------------------------------------------------------------------
def test_oversized_artifact_refused():
    res = _fetch(_routes(), max_artifact_bytes=8)
    assert res.refusal.code == fab.RefusalCode.ARTIFACT_TOO_LARGE


def test_empty_primary_body_refused():
    res = _fetch(_routes(primary_body=b""))
    assert res.refusal.code == fab.RefusalCode.PRIMARY_EMPTY_BODY


def test_primary_retrieval_failure():
    res = _fetch(_routes(primary_status=500))
    assert res.refusal.code == fab.RefusalCode.PRIMARY_FETCH_FAILED


def test_instance_retrieval_failure():
    res = _fetch(_routes(instance_status=404))
    assert res.refusal.code == fab.RefusalCode.INSTANCE_FETCH_FAILED


# ---------------------------------------------------------------------------
# Transport trust: digest / source identity / URL are verified, not trusted
# ---------------------------------------------------------------------------
def test_digest_mismatch_refused():
    res = fab.fetch_filing_artifact_bundle(
        _StubTransport(_outcome(sha256="0" * 64)), cik=CIK, accession=ACC, form=FORM)
    assert res.refusal.code == fab.RefusalCode.DIGEST_MISMATCH


def test_source_identity_missing_refused():
    res = fab.fetch_filing_artifact_bundle(
        _StubTransport(_outcome(source_id="")), cik=CIK, accession=ACC, form=FORM)
    assert res.refusal.code == fab.RefusalCode.SOURCE_IDENTITY_MISSING


def test_source_identity_mismatch_refused():
    res = fab.fetch_filing_artifact_bundle(
        _StubTransport(_outcome(source_id="sec:artifact:evil")), cik=CIK, accession=ACC, form=FORM)
    assert res.refusal.code == fab.RefusalCode.SOURCE_IDENTITY_MISMATCH


def test_url_mismatch_refused():
    res = fab.fetch_filing_artifact_bundle(
        _StubTransport(_outcome(url="https://evil.example/x")), cik=CIK, accession=ACC, form=FORM)
    assert res.refusal.code == fab.RefusalCode.URL_MISMATCH


def test_transport_unavailable():
    class _NoFetch:
        pass

    res = fab.fetch_filing_artifact_bundle(_NoFetch(), cik=CIK, accession=ACC, form=FORM)
    assert res.refusal.code == fab.RefusalCode.TRANSPORT_UNAVAILABLE


def test_transport_raising_is_contained():
    class _Raising:
        def fetch_raw_bounded(self, url, *, source_id=None, max_bytes=None):
            raise RuntimeError("boom")

    res = fab.fetch_filing_artifact_bundle(_Raising(), cik=CIK, accession=ACC, form=FORM)
    assert res.refusal.code == fab.RefusalCode.TRANSPORT_ERROR


# ---------------------------------------------------------------------------
# Substitution resistance / caller cannot inject proof
# ---------------------------------------------------------------------------
def test_caller_cannot_supply_digest_or_source_id():
    params = inspect.signature(fab.fetch_filing_artifact_bundle).parameters
    assert "sha256" not in params
    assert "source_id" not in params
    assert "digest" not in params


def test_index_from_other_accession_cannot_be_combined():
    # Index advertises a different accession; the bundle is refused whole.
    res = _fetch(_routes(index_body=_index_bytes(name="0000320193-21-000010")))
    assert res.ok is False
    assert res.refusal.code == fab.RefusalCode.ACCESSION_MISMATCH
    assert res.bundle is None


def test_no_partial_bundle_on_instance_failure():
    res = _fetch(_routes(instance_status=500))
    assert res.bundle is None and res.refusal is not None


# ---------------------------------------------------------------------------
# T220 — strict bounded-transport requirement (no fetch_raw fallback)
# ---------------------------------------------------------------------------
def test_fetch_raw_only_client_refused_before_call():
    class _FetchRawOnly:
        def __init__(self):
            self.calls = []

        def fetch_raw(self, url, *, source_id=None):
            self.calls.append(url)
            return _outcome(url=url)

    c = _FetchRawOnly()
    res = fab.fetch_filing_artifact_bundle(c, cik=CIK, accession=ACC, form=FORM)
    assert res.ok is False
    assert res.refusal.code == fab.RefusalCode.TRANSPORT_UNAVAILABLE
    assert c.calls == []  # refused before any transport call


def test_client_with_no_transport_refused_before_call():
    res = fab.fetch_filing_artifact_bundle(object(), cik=CIK, accession=ACC, form=FORM)
    assert res.ok is False
    assert res.refusal.code == fab.RefusalCode.TRANSPORT_UNAVAILABLE


def test_non_callable_bounded_refused_before_call():
    class _NonCallable:
        fetch_raw_bounded = "not callable"

        def __init__(self):
            self.calls = []

        def fetch_raw(self, url, *, source_id=None):
            self.calls.append(url)

    c = _NonCallable()
    res = fab.fetch_filing_artifact_bundle(c, cik=CIK, accession=ACC, form=FORM)
    assert res.ok is False
    assert res.refusal.code == fab.RefusalCode.TRANSPORT_UNAVAILABLE
    assert c.calls == []


def test_bounded_client_is_used_and_fetch_raw_never_called():
    class _BothTransport:
        def __init__(self, routes):
            self._routes = routes
            self.bounded_calls = []
            self.raw_calls = []

        def fetch_raw_bounded(self, url, *, source_id=None, max_bytes=None):
            self.bounded_calls.append(url)
            body = self._routes[url]
            return SecOutcome(
                status=SecFetchStatus.OK, url=url, source_id=source_id,
                retrieved_at=FIXED_AT, http_status=200, body=body,
                sha256=hashlib.sha256(body).hexdigest(),
            )

        def fetch_raw(self, url, *, source_id=None):
            self.raw_calls.append(url)
            raise AssertionError("fetch_raw must never be used by T218")

    routes = {
        INDEX_URL: _index_bytes(),
        PRIMARY_URL: PRIMARY_BODY,
        INSTANCE_URL: INSTANCE_BODY,
    }
    t = _BothTransport(routes)
    res = fab.fetch_filing_artifact_bundle(t, cik=CIK, accession=ACC, form=FORM)
    assert res.ok, res.refusal
    assert t.raw_calls == []
    assert t.bounded_calls == [INDEX_URL, PRIMARY_URL, INSTANCE_URL]


class _GetOnlyHTTP:
    """T221: a transport with only ``get()`` and no ``stream()``."""

    def __init__(self, routes):
        self._routes = routes
        self.calls = []

    def get(self, url, headers=None):
        self.calls.append(url)
        status, body = self._routes.get(url, (404, b"not found"))
        return _Resp(status, body)


def test_get_only_http_client_refuses_bundle_and_never_calls_get():
    http = _GetOnlyHTTP(_routes())
    client = SecEdgarClient(
        user_agent=TEST_USER_AGENT,
        allow_test_user_agent=True,
        client=http,
        min_interval_seconds=0,
        backoff_seconds=0.0,
        now_fn=lambda: FIXED_AT,
    )
    res = fab.fetch_filing_artifact_bundle(client, cik=CIK, accession=ACC, form=FORM)
    assert not res.ok
    assert res.refusal.code == fab.RefusalCode.INDEX_FETCH_FAILED
    assert "STREAMING_UNAVAILABLE" in res.refusal.detail
    assert http.calls == []
