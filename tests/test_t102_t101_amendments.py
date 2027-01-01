"""T102 — R-C1 structural identity association, R-C2 strict decoding, R-C3 fail-closed."""

from __future__ import annotations

import hashlib

import pytest


@pytest.fixture(autouse=True)
def _explicit_test_seam():
    from data.sec_edgar_client import test_sec_seam

    with test_sec_seam():
        yield

import data.filing_share_extractor as fse
from data.filing_share_extractor import (
    FilingInstanceIdentity,
    FilingShareExtractor,
    fetch_filing_instance_authenticated,
)
from tests._sec_test_transport import sec_test_client
from data.sec_edgar_client import SecFetchStatus, SecOutcome

_XML = (
    b'<?xml version="1.0" encoding="UTF-8"?>\n'
    b'<xbrl xmlns:xbrli="http://www.xbrl.org/2003/instance" '
    b'xmlns:dei="http://xbrl.sec.gov/dei/2024">'
    b'<xbrli:context id="c1"><xbrli:entity><xbrli:identifier '
    b'scheme="http://www.sec.gov/CIK">0000320193</xbrli:identifier></xbrli:entity>'
    b'<xbrli:period><xbrli:instant>2025-09-30</xbrli:instant></xbrli:period>'
    b'</xbrli:context>'
    b'<dei:EntityCommonStockSharesOutstanding contextRef="c1" unitRef="shares" '
    b'decimals="0">1000</dei:EntityCommonStockSharesOutstanding></xbrl>'
)
_RECORD = {"cik": "320193", "accession": "000032019324000123", "form": "10-K", "period": "2025-09-30"}
_NAME = "aapl-20250930_htm.xml"


def _url(cik="320193", acc="000032019324000123", name=_NAME):
    return f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc}/{name}"


def _ident(acc_clean, sha, form="10-K", period="2025-09-30", cik="320193"):
    return FilingInstanceIdentity(cik=cik, accession=acc_clean, form=form, period=period,
                                  instance_url=_url(cik, acc_clean), payload_sha256=sha)


def _filing(acc_clean, acc_raw, form="10-K", period="2025-09-30"):
    return {"cik": "320193", "form": form, "accession": acc_clean,
            "accession_raw": acc_raw, "filing_date": "2025-10-30", "period": period}


class _Resolver:
    cik = "320193"

    def resolve(self, ticker):
        return self


def _setup(monkeypatch, filings, fetcher):
    FilingShareExtractor._MEM.clear()
    FilingShareExtractor._DILUTION_MEM.clear()
    monkeypatch.setattr(fse, "IdentityResolver", lambda offline=False: _Resolver())
    monkeypatch.setattr(fse, "_get_latest_filings", lambda cik, forms, limit=5: list(filings))
    monkeypatch.setattr(fse, "_fetch_json",
                        lambda url: {"directory": {"item": [{"name": "x_htm.xml"}]}})
    monkeypatch.setattr(fse, "fetch_filing_instance_authenticated", fetcher)


_A_CLEAN, _A_RAW = "000032019324000123", "0000320193-24-000123"
_B_CLEAN, _B_RAW = "000032019324000456", "0000320193-24-000456"


# ---------------------------------------------------------------------------
# R-C1 structural association
# ---------------------------------------------------------------------------
class TestRC1Association:
    def test_two_filings_carry_their_own_identity(self, monkeypatch):
        ida = _ident(_A_CLEAN, hashlib.sha256(_XML).hexdigest())
        idb = _ident(_B_CLEAN, "bbbb")

        def fetcher(record, instance_name, client=None):
            return (_XML, ida) if record["accession"] == _A_CLEAN else (_XML, idb)

        _setup(monkeypatch, [_filing(_A_CLEAN, _A_RAW), _filing(_B_CLEAN, _B_RAW)], fetcher)
        facts = FilingShareExtractor().extract("X")
        by_acc = {f.identity.accession: f for f in facts}
        assert set(by_acc) == {_A_CLEAN, _B_CLEAN}
        assert by_acc[_A_CLEAN].accession_number == _A_RAW
        assert by_acc[_A_CLEAN].identity.payload_sha256 == hashlib.sha256(_XML).hexdigest()
        assert by_acc[_B_CLEAN].identity.payload_sha256 == "bbbb"

    def test_fact_identity_accession_matches_fact(self, monkeypatch):
        ida = _ident(_A_CLEAN, "s")
        _setup(monkeypatch, [_filing(_A_CLEAN, _A_RAW)], lambda record, instance_name, client=None: (_XML, ida))
        facts = FilingShareExtractor().extract("X")
        assert facts and all(
            f.identity.accession.replace("-", "") == f.accession_number.replace("-", "")
            for f in facts)

    def test_no_identity_drops_filing(self, monkeypatch):
        _setup(monkeypatch, [_filing(_A_CLEAN, _A_RAW)], lambda record, instance_name, client=None: (_XML, None))
        assert FilingShareExtractor().extract("X") == []

    def test_partial_filing_failure(self, monkeypatch):
        ida = _ident(_A_CLEAN, "s")

        def fetcher(record, instance_name, client=None):
            return (_XML, ida) if record["accession"] == _A_CLEAN else None

        _setup(monkeypatch, [_filing(_A_CLEAN, _A_RAW), _filing(_B_CLEAN, _B_RAW)], fetcher)
        facts = FilingShareExtractor().extract("X")
        assert {f.identity.accession for f in facts} == {_A_CLEAN}

    def test_duplicate_accession_handled(self, monkeypatch):
        ida = _ident(_A_CLEAN, "s")
        _setup(monkeypatch, [_filing(_A_CLEAN, _A_RAW), _filing(_A_CLEAN, _A_RAW)],
               lambda record, instance_name, client=None: (_XML, ida))
        facts = FilingShareExtractor().extract("X")
        assert len(facts) == 2 and all(f.identity.accession == _A_CLEAN for f in facts)

    def test_shared_extractor_no_cross_association(self, monkeypatch):
        ida = _ident(_A_CLEAN, "s")
        _setup(monkeypatch, [_filing(_A_CLEAN, _A_RAW)], lambda record, instance_name, client=None: (_XML, ida))
        ex = FilingShareExtractor()
        assert {f.identity.accession for f in ex.extract("X")} == {_A_CLEAN}
        # Reuse the same instance for another ticker with a different identity.
        idb = _ident(_B_CLEAN, "t")
        _setup(monkeypatch, [_filing(_B_CLEAN, _B_RAW)], lambda record, instance_name, client=None: (_XML, idb))
        assert {f.identity.accession for f in ex.extract("Y")} == {_B_CLEAN}

    def test_repeated_extraction_no_stale_reuse(self, monkeypatch):
        ida = _ident(_A_CLEAN, "s")
        _setup(monkeypatch, [_filing(_A_CLEAN, _A_RAW)], lambda record, instance_name, client=None: (_XML, ida))
        ex = FilingShareExtractor()
        first = ex.extract("X")
        second = ex.extract("X")  # cached
        assert [f.identity.accession for f in first] == [f.identity.accession for f in second]


# ---------------------------------------------------------------------------
# R-C2 strict decoding
# ---------------------------------------------------------------------------
class TestRC2StrictDecoding:
    def test_valid_utf8_extracts(self, monkeypatch):
        ida = _ident(_A_CLEAN, "s")
        _setup(monkeypatch, [_filing(_A_CLEAN, _A_RAW)], lambda record, instance_name, client=None: (_XML, ida))
        assert len(FilingShareExtractor().extract("X")) == 1

    def test_malformed_utf8_rejected(self, monkeypatch):
        ida = _ident(_A_CLEAN, "s")
        bad = b"\xff\xfe" + _XML
        _setup(monkeypatch, [_filing(_A_CLEAN, _A_RAW)], lambda record, instance_name, client=None: (bad, ida))
        assert FilingShareExtractor().extract("X") == []

    def test_malformed_bytes_no_fact_but_other_valid_processed(self, monkeypatch):
        ida = _ident(_A_CLEAN, "s")
        idb = _ident(_B_CLEAN, "t")
        bad = b"\xff\xfe" + _XML

        def fetcher(record, instance_name, client=None):
            return (bad, ida) if record["accession"] == _A_CLEAN else (_XML, idb)

        _setup(monkeypatch, [_filing(_A_CLEAN, _A_RAW), _filing(_B_CLEAN, _B_RAW)], fetcher)
        facts = FilingShareExtractor().extract("X")
        assert {f.identity.accession for f in facts} == {_B_CLEAN}


# ---------------------------------------------------------------------------
# R-C3 missing-contact fail-closed
# ---------------------------------------------------------------------------
class TestRC3MissingContact:
    def test_real_client_requires_contact(self, monkeypatch):
        monkeypatch.delenv("SEC_CONTACT_EMAIL", raising=False)
        monkeypatch.delenv("SEC_USER_AGENT", raising=False)
        with pytest.raises(ValueError):
            sec_test_client()

    def test_default_client_fails_closed(self, monkeypatch):
        monkeypatch.delenv("SEC_CONTACT_EMAIL", raising=False)
        monkeypatch.delenv("SEC_USER_AGENT", raising=False)
        assert fse._default_sec_client() is None

    def test_authenticated_fetch_none_without_contact_no_text_fallback(self, monkeypatch):
        monkeypatch.delenv("SEC_CONTACT_EMAIL", raising=False)
        monkeypatch.delenv("SEC_USER_AGENT", raising=False)
        called = {"text": False}
        monkeypatch.setattr(fse, "_fetch_text",
                            lambda url: called.__setitem__("text", True) or "<xbrl/>")
        res = fetch_filing_instance_authenticated(record=_RECORD, instance_name=_NAME, client=None)
        assert res is None
        assert called["text"] is False  # no legacy text/r.text path


# ---------------------------------------------------------------------------
# M8 evidence: no r.text fallback when the raw fetch fails
# ---------------------------------------------------------------------------
class _FakeSec:
    def __init__(self, body=b"", status=SecFetchStatus.OK):
        self._body = body
        self._status = status

    def fetch_raw(self, url, *, source_id=None):
        if self._status is not SecFetchStatus.OK:
            return SecOutcome(status=self._status, url=url, source_id=source_id or "")
        return SecOutcome(status=SecFetchStatus.OK, url=url, source_id=source_id or "",
                          body=self._body, sha256=hashlib.sha256(self._body).hexdigest())


def test_no_text_fallback_when_raw_fetch_fails(monkeypatch):
    called = {"text": False}
    monkeypatch.setattr(fse, "_fetch_text",
                        lambda url: called.__setitem__("text", True) or "<xbrl/>")
    res = fetch_filing_instance_authenticated(
        record=_RECORD, instance_name=_NAME,
        client=_FakeSec(body=b"err", status=SecFetchStatus.SERVER_ERROR))
    assert res is None
    assert called["text"] is False
