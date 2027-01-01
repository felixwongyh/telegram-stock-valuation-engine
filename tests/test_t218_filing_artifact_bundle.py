"""T218/T233 — controlled SEC filing artifact bundle (offline, deterministic).

T233 repairs artifact discovery: index.json ``item[].type`` is a media/icon type
(not the SEC document type), so the primary document is selected from the filing
directory ``-index.htm`` document table and the conventional XBRL instance is
identified by content. All fixtures are synthetic; no live SEC requests.
"""

from __future__ import annotations

import dataclasses
import hashlib
import inspect
import json
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from data import filing_artifact_bundle as fab


import pytest

@pytest.fixture(autouse=True)
def _explicit_test_seam():
    from data.sec_edgar_client import test_sec_seam

    with test_sec_seam():
        yield
from tests._sec_test_transport import sec_test_client
from data.sec_edgar_client import (
    TEST_USER_AGENT,
    SecFetchStatus,
    SecOutcome,
)

CIK = "0000320193"
CIK_INT = "320193"
ACC = "0000320193-23-000106"
ACC_NODASH = "000032019323000106"
FORM = "10-K"

BASE = f"https://www.sec.gov/Archives/edgar/data/{CIK_INT}/{ACC_NODASH}"
DIRECTORY_PATH = f"/Archives/edgar/data/{CIK_INT}/{ACC_NODASH}"
PARENT_PATH = f"/Archives/edgar/data/{CIK_INT}"
INDEX_URL = BASE + "/index.json"
FILING_INDEX_NAME = f"{ACC}-index.htm"
FILING_INDEX_URL = BASE + "/" + FILING_INDEX_NAME
PRIMARY_NAME = "aapl-20230930.htm"
INSTANCE_NAME = "aapl-20230930_htm.xml"
CAL_NAME = "aapl-20230930_cal.xml"
SCHEMA_NAME = "aapl-20230930.xsd"
FILING_SUMMARY_NAME = "FilingSummary.xml"
ALT_PRIMARY = "aapl-alt.htm"
INSTANCE2_NAME = "aapl-20230930_htm2.xml"
BAD_XML_NAME = "bad.xml"

PRIMARY_URL = BASE + "/" + PRIMARY_NAME
INSTANCE_URL = BASE + "/" + INSTANCE_NAME
CAL_URL = BASE + "/" + CAL_NAME
SCHEMA_URL = BASE + "/" + SCHEMA_NAME
FILING_SUMMARY_URL = BASE + "/" + FILING_SUMMARY_NAME
ALT_PRIMARY_URL = BASE + "/" + ALT_PRIMARY
INSTANCE2_URL = BASE + "/" + INSTANCE2_NAME
BAD_XML_URL = BASE + "/" + BAD_XML_NAME

FIXED_AT = datetime(2023, 11, 3, 12, 0, tzinfo=timezone.utc)

PRIMARY_BODY = b"<html><body>primary document</body></html>"

#: A structurally valid conventional XBRL instance (context + unit + numeric fact).
INSTANCE_BODY = (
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

INSTANCE_BODY_WRONG_CIK = INSTANCE_BODY.replace(CIK.encode(), b"0000999999")
INSTANCE_BODY_EMPTY = (
    '<xbrli:xbrl xmlns:xbrli="http://www.xbrl.org/2003/instance"></xbrli:xbrl>'
).encode()
WRONG_NS_BODY = b'<xbrl xmlns="http://example.com/not-xbrl"><x/></xbrl>'
MALFORMED_BODY = b"<xbrli:xbrl><unclosed>"
CAL_BODY = b'<link:linkbase xmlns:link="http://www.xbrl.org/2003/linkbase"></link:linkbase>'
SCHEMA_BODY = b'<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema"></xs:schema>'
FILING_SUMMARY_BODY = b"<FilingSummary></FilingSummary>"


# ---------------------------------------------------------------------------
# Offline fixtures
# ---------------------------------------------------------------------------
def _items(*, primary=PRIMARY_NAME, instance=INSTANCE_NAME, include_cal=True, extra=None):
    """index.json inventory items. ``type`` is a media/icon type, never SEC type."""
    items = [
        {"name": primary, "type": "text.gif", "size": "111", "last-modified": "2023-11-03"},
        {"name": instance, "type": "application/xml", "size": "222", "last-modified": "2023-11-03"},
    ]
    if include_cal:
        items.append({"name": CAL_NAME, "type": "application/xml", "size": "33",
                      "last-modified": "2023-11-03"})
    if extra:
        items.extend(extra)
    return items


def _index_bytes(*, name=DIRECTORY_PATH, parent=PARENT_PATH, items=None):
    if items is None:
        items = _items()
    return json.dumps({"directory": {"name": name, "parent-dir": parent, "item": items}}).encode("utf-8")


def _index_htm(*, rows=None, raw_rows=""):
    """The filing directory ``-index.htm`` document table (Type -> Document)."""
    if rows is None:
        rows = [(FORM, PRIMARY_NAME), ("EX-101.INS", INSTANCE_NAME), ("EX-101.CAL", CAL_NAME)]
    header = ("<tr><th>Seq</th><th>Description</th><th>Document</th>"
              "<th>Type</th><th>Size</th></tr>")
    body = "".join(
        f'<tr><td>{i + 1}</td><td>{typ}</td>'
        f'<td><a href="/Archives/edgar/data/{CIK_INT}/{ACC_NODASH}/{name}">{name}</a></td>'
        f"<td>{typ}</td><td>1</td></tr>"
        for i, (typ, name) in enumerate(rows)
    )
    return f"<html><body><table>{header}{body}{raw_rows}</table></body></html>".encode()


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


def _routes(*, index_body=None, index_status=200, filing_index_body=None,
            filing_index_status=200, primary_status=200, instance_status=200,
            primary_body=PRIMARY_BODY, instance_body=INSTANCE_BODY, extra=None):
    if index_body is None:
        index_body = _index_bytes()
    if filing_index_body is None:
        filing_index_body = _index_htm()
    routes = {
        INDEX_URL: (index_status, index_body),
        FILING_INDEX_URL: (filing_index_status, filing_index_body),
        PRIMARY_URL: (primary_status, primary_body),
        INSTANCE_URL: (instance_status, instance_body),
        CAL_URL: (200, CAL_BODY),
    }
    if extra:
        routes.update(extra)
    return routes


def _client(routes):
    return sec_test_client(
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
# Valid bundle (modern inline filing with extracted conventional instance)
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

    # Inventory media/icon type preserved as metadata only (never the SEC type).
    assert prim.identity.index_name == PRIMARY_NAME and prim.identity.index_type == "text.gif"
    assert inst.identity.index_name == INSTANCE_NAME and inst.identity.index_type == "application/xml"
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
# T233 — primary selection uses the document table, not icon type
# ---------------------------------------------------------------------------
def test_primary_selected_by_document_table_not_icon_type():
    items = _items(extra=[{"name": ALT_PRIMARY, "type": "text.gif", "size": "1"}])
    routes = _routes(
        index_body=_index_bytes(items=items),
        filing_index_body=_index_htm(rows=[(FORM, ALT_PRIMARY), ("EX-101.INS", INSTANCE_NAME)]),
        extra={ALT_PRIMARY_URL: (200, b"<html>alt primary</html>")},
    )
    res = _fetch(routes)
    assert res.ok, res.refusal
    prim = res.bundle.primary_document
    assert prim.identity.filename == ALT_PRIMARY
    # Both candidates carry the same media type; the document table chose ALT.
    assert prim.identity.index_type == "text.gif"


def test_modern_inline_extracted_instance_selected():
    res = _fetch(_routes())
    assert res.ok
    assert res.bundle.primary_document.identity.filename == PRIMARY_NAME
    assert res.bundle.xbrl_instance.identity.filename == INSTANCE_NAME


def test_pre_inline_ex_101_ins_row_selected():
    ins_name = "aapl-20230930_ins.xml"
    ins_url = BASE + "/" + ins_name
    items = [{"name": PRIMARY_NAME, "type": "text.gif", "size": "1"},
             {"name": ins_name, "type": "application/xml", "size": "1"}]
    routes = _routes(
        index_body=_index_bytes(items=items),
        filing_index_body=_index_htm(rows=[(FORM, PRIMARY_NAME), ("EX-101.INS", ins_name)]),
        extra={ins_url: (200, INSTANCE_BODY)},
    )
    res = _fetch(routes)
    assert res.ok, res.refusal
    assert res.bundle.xbrl_instance.identity.filename == ins_name


def test_primary_inline_html_refused_as_instance():
    assert fab._classify_instance(PRIMARY_BODY, CIK) == "non_conventional"
    res = _fetch(_routes())
    assert res.bundle.xbrl_instance.identity.filename != PRIMARY_NAME


# ---------------------------------------------------------------------------
# T233 — non-conventional XML excluded by content
# ---------------------------------------------------------------------------
def test_linkbase_excluded_by_content():
    assert fab._classify_instance(CAL_BODY, CIK) == "non_conventional"
    res = _fetch(_routes())
    assert res.ok
    assert res.bundle.xbrl_instance.identity.filename == INSTANCE_NAME


def test_filing_summary_excluded_by_content():
    items = _items(extra=[{"name": FILING_SUMMARY_NAME, "type": "application/xml", "size": "1"}])
    routes = _routes(index_body=_index_bytes(items=items),
                     extra={FILING_SUMMARY_URL: (200, FILING_SUMMARY_BODY)})
    assert fab._classify_instance(FILING_SUMMARY_BODY, CIK) == "non_conventional"
    res = _fetch(routes)
    assert res.ok
    assert res.bundle.xbrl_instance.identity.filename == INSTANCE_NAME


def test_taxonomy_schema_excluded_by_content():
    items = _items(extra=[{"name": SCHEMA_NAME, "type": "application/xml", "size": "1"}])
    routes = _routes(index_body=_index_bytes(items=items),
                     extra={SCHEMA_URL: (200, SCHEMA_BODY)})
    assert fab._classify_instance(SCHEMA_BODY, CIK) == "non_conventional"
    res = _fetch(routes)
    assert res.ok
    assert res.bundle.xbrl_instance.identity.filename == INSTANCE_NAME


# ---------------------------------------------------------------------------
# T233 — content refusal taxonomy (single candidate)
# ---------------------------------------------------------------------------
def _single_candidate_routes(body, name=BAD_XML_NAME):
    url = BASE + "/" + name
    items = [{"name": PRIMARY_NAME, "type": "text.gif", "size": "1"},
             {"name": name, "type": "application/xml", "size": "1"}]
    return _routes(
        index_body=_index_bytes(items=items),
        filing_index_body=_index_htm(rows=[(FORM, PRIMARY_NAME)]),
        extra={url: (200, body)},
    )


def test_malformed_xml_refused():
    res = _fetch(_single_candidate_routes(MALFORMED_BODY))
    assert res.refusal.code == fab.RefusalCode.MALFORMED_XML


def test_wrong_root_namespace_refused():
    res = _fetch(_single_candidate_routes(WRONG_NS_BODY))
    assert res.refusal.code == fab.RefusalCode.NON_CONVENTIONAL_XML


def test_structurally_invalid_instance_refused():
    res = _fetch(_single_candidate_routes(INSTANCE_BODY_EMPTY))
    assert res.refusal.code == fab.RefusalCode.STRUCTURALLY_INVALID_INSTANCE


def test_wrong_entity_cik_refused():
    res = _fetch(_single_candidate_routes(INSTANCE_BODY_WRONG_CIK))
    assert res.refusal.code == fab.RefusalCode.ENTITY_CIK_MISMATCH


# ---------------------------------------------------------------------------
# T233 — selection refusals
# ---------------------------------------------------------------------------
def test_missing_primary_document():
    res = _fetch(_routes(filing_index_body=_index_htm(rows=[("10-Q", PRIMARY_NAME)])))
    assert res.refusal.code == fab.RefusalCode.MISSING_PRIMARY_DOCUMENT


def test_ambiguous_primary_document():
    items = _items(extra=[{"name": ALT_PRIMARY, "type": "text.gif", "size": "1"}])
    res = _fetch(_routes(
        index_body=_index_bytes(items=items),
        filing_index_body=_index_htm(rows=[(FORM, PRIMARY_NAME), (FORM, ALT_PRIMARY)]),
    ))
    assert res.refusal.code == fab.RefusalCode.AMBIGUOUS_PRIMARY_DOCUMENT


def test_missing_xbrl_instance():
    items = [{"name": PRIMARY_NAME, "type": "text.gif", "size": "1"},
             {"name": "exhibit.pdf", "type": "application/pdf", "size": "1"}]
    res = _fetch(_routes(index_body=_index_bytes(items=items),
                         filing_index_body=_index_htm(rows=[(FORM, PRIMARY_NAME)])))
    assert res.refusal.code == fab.RefusalCode.MISSING_XBRL_INSTANCE


def test_ambiguous_xbrl_instance():
    items = _items(extra=[{"name": INSTANCE2_NAME, "type": "application/xml", "size": "1"}])
    res = _fetch(_routes(index_body=_index_bytes(items=items),
                         extra={INSTANCE2_URL: (200, INSTANCE_BODY)}))
    assert res.refusal.code == fab.RefusalCode.AMBIGUOUS_XBRL_INSTANCE


def test_primary_instance_collision_refused():
    same = "same.htm"
    items = [{"name": same, "type": "text.gif", "size": "1"}]
    res = _fetch(_routes(
        index_body=_index_bytes(items=items),
        filing_index_body=_index_htm(rows=[(FORM, same), ("EX-101.INS", same)]),
    ))
    assert res.refusal.code == fab.RefusalCode.PRIMARY_INSTANCE_COLLISION


def test_path_traversal_refused():
    raw = "<tr><td>9</td><td>bad</td><td>../etc/passwd</td><td>10-K</td><td>1</td></tr>"
    res = _fetch(_routes(filing_index_body=_index_htm(raw_rows=raw)))
    assert res.refusal.code == fab.RefusalCode.UNSAFE_ARCHIVE_PATH


def test_candidate_absent_from_inventory_refused():
    res = _fetch(_routes(
        index_body=_index_bytes(items=_items()),
        filing_index_body=_index_htm(rows=[(FORM, PRIMARY_NAME), ("EX-101.INS", "ghost.xml")]),
    ))
    assert res.refusal.code == fab.RefusalCode.CANDIDATE_NOT_IN_INVENTORY


def test_duplicate_inventory_filename_refused():
    items = _items()
    items.append(dict(items[1]))  # duplicate instance filename
    res = _fetch(_routes(index_body=_index_bytes(items=items)))
    assert res.refusal.code == fab.RefusalCode.AMBIGUOUS_INVENTORY


def test_no_fallback_to_primary_html():
    items = [{"name": PRIMARY_NAME, "type": "text.gif", "size": "1"}]
    res = _fetch(_routes(index_body=_index_bytes(items=items),
                         filing_index_body=_index_htm(rows=[(FORM, PRIMARY_NAME)])))
    assert res.bundle is None
    assert res.refusal.code == fab.RefusalCode.MISSING_XBRL_INSTANCE


def test_exact_validated_bytes_are_bound():
    res = _fetch(_routes())
    inst = res.bundle.xbrl_instance
    assert inst.body == INSTANCE_BODY
    assert inst.identity.url == INSTANCE_URL
    assert inst.identity.sha256 == hashlib.sha256(INSTANCE_BODY).hexdigest()
    assert inst.identity.byte_length == len(INSTANCE_BODY)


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
    res = _fetch(_routes(index_body=_index_bytes(parent="/Archives/edgar/data/999999")))
    assert res.refusal.code == fab.RefusalCode.ACCESSION_CIK_MISMATCH


def test_index_directory_name_mismatch():
    res = _fetch(_routes(index_body=_index_bytes(
        name="/Archives/edgar/data/320193/000032019322000001")))
    assert res.refusal.code == fab.RefusalCode.ACCESSION_MISMATCH


# ---------------------------------------------------------------------------
# T236 — real SEC directory/parent path validation
# ---------------------------------------------------------------------------
def test_real_sec_directory_and_parent_paths_accepted():
    assert DIRECTORY_PATH == f"/Archives/edgar/data/{CIK_INT}/{ACC_NODASH}"
    assert PARENT_PATH == f"/Archives/edgar/data/{CIK_INT}"
    res = _fetch(_routes())
    assert res.ok, res.refusal


def test_directory_path_wrong_accession_refused():
    res = _fetch(_routes(index_body=_index_bytes(
        name="/Archives/edgar/data/320193/000032019322000001")))
    assert res.refusal.code == fab.RefusalCode.ACCESSION_MISMATCH


def test_directory_path_wrong_cik_refused():
    res = _fetch(_routes(index_body=_index_bytes(
        name="/Archives/edgar/data/999999/000032019326000026")))
    assert res.refusal.code == fab.RefusalCode.ACCESSION_CIK_MISMATCH


def test_directory_path_wrong_prefix_refused():
    res = _fetch(_routes(index_body=_index_bytes(
        name="/Archives/edgar/dataX/320193/000032019326000026")))
    assert res.refusal.code == fab.RefusalCode.ACCESSION_MISMATCH


def test_directory_path_extra_segment_refused():
    res = _fetch(_routes(index_body=_index_bytes(name=DIRECTORY_PATH + "/extra")))
    assert res.refusal.code == fab.RefusalCode.ACCESSION_MISMATCH


def test_directory_path_missing_accession_refused():
    res = _fetch(_routes(index_body=_index_bytes(name=PARENT_PATH)))
    assert res.refusal.code == fab.RefusalCode.ACCESSION_MISMATCH


def test_directory_path_dashed_accession_refused():
    res = _fetch(_routes(index_body=_index_bytes(name=ACC)))
    assert res.refusal.code == fab.RefusalCode.ACCESSION_MISMATCH


def test_parent_path_bare_cik_refused():
    res = _fetch(_routes(index_body=_index_bytes(parent=CIK_INT)))
    assert res.refusal.code == fab.RefusalCode.ACCESSION_CIK_MISMATCH


def test_directory_path_trailing_slash_refused():
    res = _fetch(_routes(index_body=_index_bytes(name=DIRECTORY_PATH + "/")))
    assert res.refusal.code == fab.RefusalCode.ACCESSION_MISMATCH


@pytest.mark.parametrize("bad", [
    "/Archives/edgar/data/320193/../000032019326000026",
    "/Archives/edgar/data/320193/./000032019326000026",
    "/Archives\\edgar\\data\\320193\\000032019326000026",
    "https://www.sec.gov/Archives/edgar/data/320193/000032019326000026",
    DIRECTORY_PATH + "?x=1",
    DIRECTORY_PATH + "#frag",
    "/Archives/edgar/data/320193/%2e%2e/000032019326000026",
    "",
    123,
])
def test_directory_path_malformed_refused(bad):
    res = _fetch(_routes(index_body=_index_bytes(name=bad)))
    assert res.refusal.code == fab.RefusalCode.ACCESSION_MISMATCH


@pytest.mark.parametrize("bad", [
    "/Archives/edgar/data/../320193",
    "https://www.sec.gov/Archives/edgar/data/320193",
    "/Archives/edgar/data/320193?x=1",
    "",
    123,
])
def test_parent_path_malformed_refused(bad):
    res = _fetch(_routes(index_body=_index_bytes(parent=bad)))
    assert res.refusal.code == fab.RefusalCode.ACCESSION_CIK_MISMATCH


def test_directory_path_surrounding_whitespace_tolerated():
    res = _fetch(_routes(index_body=_index_bytes(
        name="  " + DIRECTORY_PATH + "  ", parent="\t" + PARENT_PATH + "\n")))
    assert res.ok, res.refusal


def test_invalid_directory_path_stops_before_document_table():
    routes = _routes(index_body=_index_bytes(name=ACC))
    http = _FakeHTTP(routes)
    client = sec_test_client(user_agent=TEST_USER_AGENT, allow_test_user_agent=True,
                            client=http, min_interval_seconds=0, backoff_seconds=0.0,
                            now_fn=lambda: FIXED_AT)
    res = fab.fetch_filing_artifact_bundle(client, cik=CIK, accession=ACC, form=FORM)
    assert res.refusal.code == fab.RefusalCode.ACCESSION_MISMATCH
    # Only index.json was fetched; no document table or artifact acquisition.
    assert [url for url, _ in http.stream_calls] == [INDEX_URL]


# ---------------------------------------------------------------------------
# T239 — iXBRL Document-cell anchor-text extraction
# ---------------------------------------------------------------------------
def _modern_row(*, name=PRIMARY_NAME, href=None, annotation="iXBRL", inner=None):
    if href is None:
        href = f"/ix?doc=/Archives/edgar/data/{CIK_INT}/{ACC_NODASH}/{name}"
    text = name if inner is None else inner
    return (f'<tr><td>1</td><td>{FORM}</td>'
            f'<td><a href="{href}">{text}</a> &nbsp;&nbsp;'
            f'<span style="color: green">{annotation}</span></td>'
            f'<td>{FORM}</td><td>1</td></tr>')


def test_ixbrl_span_is_not_part_of_filename():
    body = _index_htm(rows=[], raw_rows=_modern_row())
    parser = fab._DocumentTableParser()
    parser.feed(body.decode("utf-8"))
    parser.close()
    row = [r for r in parser.rows if any(c.get("text") == FORM for c in r)][0]
    assert row[2]["anchor_text"] == PRIMARY_NAME
    assert "iXBRL" not in row[2]["anchor_text"]
    res = _fetch(_routes(filing_index_body=body))
    assert res.ok, res.refusal
    assert res.bundle.primary_document.identity.filename == PRIMARY_NAME


def test_historical_plain_anchor_still_resolves():
    res = _fetch(_routes())
    assert res.ok, res.refusal
    assert res.bundle.primary_document.identity.filename == PRIMARY_NAME


def test_nested_inline_markup_inside_anchor():
    inner = f"<b>{PRIMARY_NAME}</b>"
    res = _fetch(_routes(filing_index_body=_index_htm(rows=[], raw_rows=_modern_row(inner=inner))))
    assert res.ok, res.refusal
    assert res.bundle.primary_document.identity.filename == PRIMARY_NAME


def test_empty_anchor_text_does_not_use_sibling_annotation():
    res = _fetch(_routes(filing_index_body=_index_htm(
        rows=[], raw_rows=_modern_row(inner=""))))
    assert res.refusal.code == fab.RefusalCode.UNSAFE_ARCHIVE_PATH


@pytest.mark.parametrize("bad_text", [
    "../evil.htm", "a/b.htm", "a\\b.htm", "https://evil/x.htm",
    "x.htm?y=1", "x.htm#z", "x%2ehtm",
])
def test_unsafe_anchor_text_refused_even_with_safe_href(bad_text):
    href = f"/ix?doc=/Archives/edgar/data/{CIK_INT}/{ACC_NODASH}/{PRIMARY_NAME}"
    res = _fetch(_routes(filing_index_body=_index_htm(
        rows=[], raw_rows=_modern_row(name=PRIMARY_NAME, href=href, inner=bad_text))))
    assert res.refusal.code == fab.RefusalCode.UNSAFE_ARCHIVE_PATH


@pytest.mark.parametrize("bad_href", [
    f"/ix?doc=/Archives/edgar/data/999999/{ACC_NODASH}/{PRIMARY_NAME}",
    f"/ix?doc=/Archives/edgar/data/{CIK_INT}/000032019300000000/{PRIMARY_NAME}",
    f"/ix?doc=/Archives/edgar/data/{CIK_INT}/{ACC_NODASH}/other.htm",
    (f"/ix?doc=/Archives/edgar/data/{CIK_INT}/{ACC_NODASH}/{PRIMARY_NAME}"
     f"&amp;doc=/Archives/edgar/data/{CIK_INT}/{ACC_NODASH}/{PRIMARY_NAME}"),
    f"/ix?doc=/Archives/edgar/data/{CIK_INT}/{ACC_NODASH}/%2e%2e/{PRIMARY_NAME}",
    f"/ix?doc=/Archives/edgar/data/{CIK_INT}/{ACC_NODASH}/../{PRIMARY_NAME}",
    f"/ix?doc=/Archives\\edgar\\data\\{CIK_INT}\\{ACC_NODASH}\\{PRIMARY_NAME}",
])
def test_ix_doc_href_must_match_anchor_and_filing(bad_href):
    res = _fetch(_routes(filing_index_body=_index_htm(
        rows=[], raw_rows=_modern_row(name=PRIMARY_NAME, href=bad_href))))
    assert res.refusal.code == fab.RefusalCode.UNSAFE_ARCHIVE_PATH


# ---------------------------------------------------------------------------
# T240 — diagnostics-aware conventional instance classification
# ---------------------------------------------------------------------------
def _diag_instance(contexts, facts):
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<xbrli:xbrl xmlns:xbrli="http://www.xbrl.org/2003/instance" '
        'xmlns:iso4217="http://www.xbrl.org/2003/iso4217" '
        'xmlns:us-gaap="http://fasb.org/us-gaap/2023">'
        f"{contexts}"
        '<xbrli:unit id="usd"><xbrli:measure>iso4217:USD</xbrli:measure></xbrli:unit>'
        f"{facts}"
        "</xbrli:xbrl>"
    ).encode()


def _ctx(cid, start="2022-10-01", end="2023-09-30"):
    return (f'<xbrli:context id="{cid}"><xbrli:entity>'
            f'<xbrli:identifier scheme="http://www.sec.gov/CIK">{CIK}</xbrli:identifier>'
            f'</xbrli:entity><xbrli:period>'
            f'<xbrli:startDate>{start}</xbrli:startDate>'
            f'<xbrli:endDate>{end}</xbrli:endDate>'
            f'</xbrli:period></xbrli:context>')


def _fact(concept, cid, value, *, unit="usd", decimals="-6"):
    unit_attr = f' unitRef="{unit}"' if unit else ""
    dec_attr = f' decimals="{decimals}"' if decimals else ""
    return (f'<us-gaap:{concept} contextRef="{cid}"{unit_attr}{dec_attr}>'
            f"{value}</us-gaap:{concept}>")


def test_zero_length_duration_yields_valid_with_diagnostics():
    body = _diag_instance(
        _ctx("c1") + _ctx("c_bad", "2016-08-30", "2016-08-30"),
        _fact("Revenues", "c1", "100")
        + _fact("IncomeTaxContingencyNumberOfSubsidiaries", "c_bad", "2"),
    )
    result = fab._classify_instance_detail(body, CIK)
    assert result.status == "valid_with_diagnostics"
    codes = {d.code for d in result.diagnostics}
    assert "MALFORMED_PERIOD" in codes and "INVALID_CONTEXT_REFERENCE" in codes
    parsed = fab.parse_consolidated_facts(body)
    assert {f.context_id for f in parsed.facts} == {"c1"}
    assert all(f.context_id != "c_bad" for f in parsed.facts)


def test_invalid_context_reference_is_excluded_and_retained():
    body = _diag_instance(
        _ctx("c1") + _ctx("c_bad", "2016-08-30", "2016-08-30"),
        _fact("Revenues", "c1", "100") + _fact("OtherLiabilities", "c_bad", "5"),
    )
    parsed = fab.parse_consolidated_facts(body)
    assert any(i.code == "INVALID_CONTEXT_REFERENCE" for i in parsed.issues)
    assert [f.concept.local_name for f in parsed.facts] == ["Revenues"]
    assert fab._classify_instance_detail(body, CIK).status == "valid_with_diagnostics"


def test_conflicting_duplicate_group_excluded_no_winner():
    body = _diag_instance(
        _ctx("c1"),
        _fact("Revenues", "c1", "100")
        + _fact("Goodwill", "c1", "200")
        + _fact("Goodwill", "c1", "201"),
    )
    parsed = fab.parse_consolidated_facts(body)
    assert any(i.code == "CONFLICTING_DUPLICATE_FACT" for i in parsed.issues)
    assert [f.concept.local_name for f in parsed.facts] == ["Revenues"]
    result = fab._classify_instance_detail(body, CIK)
    assert result.status == "valid_with_diagnostics"
    assert {d.code for d in result.diagnostics} == {"CONFLICTING_DUPLICATE_FACT"}


def test_bundle_retains_diagnostics_immutably():
    body = _diag_instance(
        _ctx("c1") + _ctx("c_bad", "2016-08-30", "2016-08-30"),
        _fact("Revenues", "c1", "100") + _fact("OtherLiabilities", "c_bad", "5"),
    )
    res = _fetch(_routes(instance_body=body))
    assert res.ok, res.refusal
    assert isinstance(res.bundle.instance_diagnostics, tuple)
    codes = [d.code for d in res.bundle.instance_diagnostics]
    assert "MALFORMED_PERIOD" in codes and "INVALID_CONTEXT_REFERENCE" in codes
    assert dataclasses.is_dataclass(res.bundle.instance_diagnostics[0])
    with pytest.raises(dataclasses.FrozenInstanceError):
        res.bundle.instance_diagnostics[0].code = "X"


def test_no_numeric_facts_rejected():
    body = _diag_instance(
        _ctx("c1"),
        _fact("EntityRegistrantName", "c1", "Acme", unit=None, decimals=None),
    )
    assert fab._classify_instance_detail(body, CIK).status == "structurally_invalid"


def test_all_numeric_facts_dropped_rejected():
    body = _diag_instance(
        _ctx("c_bad", "2016-08-30", "2016-08-30"),
        _fact("Revenues", "c_bad", "100"),
    )
    parsed = fab.parse_consolidated_facts(body)
    assert not parsed.facts
    assert fab._classify_instance_detail(body, CIK).status == "structurally_invalid"


def test_unknown_issue_code_rejected():
    no_period = (f'<xbrli:context id="c_np"><xbrli:entity>'
                 f'<xbrli:identifier scheme="http://www.sec.gov/CIK">{CIK}</xbrli:identifier>'
                 f'</xbrli:entity></xbrli:context>')
    body = _diag_instance(
        _ctx("c1") + no_period,
        _fact("Revenues", "c1", "100") + _fact("OtherLiabilities", "c_np", "5"),
    )
    result = fab._classify_instance_detail(body, CIK)
    assert result.status == "structurally_invalid"
    assert any(d.code == "CONTEXT_MISSING_PERIOD" for d in result.diagnostics)


def test_unexcluded_affected_fact_is_rejected(monkeypatch):
    issue = SimpleNamespace(code="MALFORMED_PERIOD", detail="bad", concept=None, context_id="c1")
    fact = SimpleNamespace(
        context_id="c1", numeric=True, value=1, unit=object(),
        concept=SimpleNamespace(namespace="ns", local_name="X"),
        context=SimpleNamespace(entity_identifier=CIK),
        unit_ref="usd", lexical_value="1", is_nil=False, decimals="0",
    )
    monkeypatch.setattr(fab, "parse_consolidated_facts",
                        lambda body: SimpleNamespace(issues=(issue,), facts=(fact,)))
    assert fab._classify_instance_detail(INSTANCE_BODY, CIK).status == "structurally_invalid"


def test_clean_instance_is_valid_without_diagnostics():
    result = fab._classify_instance_detail(INSTANCE_BODY, CIK)
    assert result.status == "valid"
    assert result.diagnostics == ()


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
    res = _fetch(_routes(index_status=302))
    assert res.refusal.code == fab.RefusalCode.REDIRECT_NOT_ALLOWED


def test_filing_index_fetch_failure_refused():
    # Both -index.htm and -index.html missing -> explicit filing-index refusal.
    routes = _routes()
    routes.pop(FILING_INDEX_URL)
    res = _fetch(routes)
    assert res.refusal.code == fab.RefusalCode.FILING_INDEX_FETCH_FAILED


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


def test_oversized_candidate_bounded_before_read():
    class _OversizedInstanceTransport:
        def __init__(self, routes):
            self._routes = routes
            self.calls = []

        def fetch_raw_bounded(self, url, *, source_id=None, max_bytes=None):
            self.calls.append((url, max_bytes))
            assert isinstance(max_bytes, int) and max_bytes > 0
            if url == INSTANCE_URL:
                return SecOutcome(status=SecFetchStatus.OVERSIZED, url=url,
                                  source_id=source_id, retrieved_at=FIXED_AT,
                                  http_status=None, body=None, sha256=None)
            body = self._routes[url]
            return SecOutcome(status=SecFetchStatus.OK, url=url, source_id=source_id,
                              retrieved_at=FIXED_AT, http_status=200, body=body,
                              sha256=hashlib.sha256(body).hexdigest())

    t = _OversizedInstanceTransport({
        INDEX_URL: _index_bytes(),
        FILING_INDEX_URL: _index_htm(),
        PRIMARY_URL: PRIMARY_BODY,
        CAL_URL: CAL_BODY,
    })
    res = fab.fetch_filing_artifact_bundle(t, cik=CIK, accession=ACC, form=FORM,
                                           max_artifact_bytes=1234)
    assert res.refusal.code == fab.RefusalCode.ARTIFACT_TOO_LARGE
    # The bounded cap was supplied to the transport for the oversized candidate.
    assert any(url == INSTANCE_URL and mb == 1234 for url, mb in t.calls)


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
    res = _fetch(_routes(index_body=_index_bytes(
        name="/Archives/edgar/data/320193/000032019321000010")))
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
    assert c.calls == []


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
        FILING_INDEX_URL: _index_htm(),
        PRIMARY_URL: PRIMARY_BODY,
        INSTANCE_URL: INSTANCE_BODY,
        CAL_URL: CAL_BODY,
    }
    t = _BothTransport(routes)
    res = fab.fetch_filing_artifact_bundle(t, cik=CIK, accession=ACC, form=FORM)
    assert res.ok, res.refusal
    assert t.raw_calls == []
    assert t.bounded_calls == [INDEX_URL, FILING_INDEX_URL, PRIMARY_URL, INSTANCE_URL, CAL_URL]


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
    client = sec_test_client(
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
