"""T100 Phase A — authenticated SEC filing-instance fetch + identity binding.

Raw-byte fetch (via SecEdgarClient.fetch_raw), SHA256 over exact bytes, and a
deterministic CIK/accession/form/period/URL identity binding. No provenance mint,
no positive ShareFact path. Offline controlled fixtures only.
"""

from __future__ import annotations

import pytest

import hashlib
import inspect

from data.filing_share_extractor import (
    FilingInstanceIdentity,
    _url_identifies,
    build_filing_identity,
    fetch_filing_instance_authenticated,
    parse_share_facts_from_xbrl,
)
from tests._sec_test_transport import sec_test_client
from data.sec_edgar_client import SecFetchStatus, SecOutcome, TEST_USER_AGENT
from data.share_count_engine import _CONCEPT_CALIBER, canonical_dimensions

@pytest.fixture(autouse=True)
def _explicit_test_seam():
    from data.sec_edgar_client import test_sec_seam

    with test_sec_seam():
        yield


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
_RECORD = {
    "cik": "320193", "accession": "000032019324000123",
    "form": "10-K", "period": "2025-09-30",
}
_NAME = "aapl-20250930_htm.xml"


def _url(cik="320193", acc="000032019324000123", name=_NAME):
    return f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc}/{name}"


class _FakeSec:
    def __init__(self, body=b"", status=SecFetchStatus.OK, sha=None):
        self._body = body
        self._status = status
        self._sha = sha

    def fetch_raw(self, url, *, source_id=None):
        if self._status is not SecFetchStatus.OK:
            return SecOutcome(status=self._status, url=url, source_id=source_id or "",
                              body=self._body or None, sha256=None)
        sha = self._sha if self._sha is not None else hashlib.sha256(self._body).hexdigest()
        return SecOutcome(status=SecFetchStatus.OK, url=url, source_id=source_id or "",
                          body=self._body, sha256=sha)


# ---------------------------------------------------------------------------
# Raw bytes and hash
# ---------------------------------------------------------------------------
class TestRawBytesAndHash:
    def test_hash_from_exact_bytes(self):
        res = fetch_filing_instance_authenticated(
            record=_RECORD, instance_name=_NAME, client=_FakeSec(body=_XML))
        assert res is not None
        body, ident = res
        assert body == _XML
        assert ident.payload_sha256 == hashlib.sha256(_XML).hexdigest()
        assert ident.size == len(_XML)

    def test_xml_not_reserialized(self):
        raw = _XML + b"<!-- exact bytes -->\n"
        res = fetch_filing_instance_authenticated(
            record=_RECORD, instance_name=_NAME, client=_FakeSec(body=raw))
        assert res is not None and res[0] == raw
        assert res[1].payload_sha256 == hashlib.sha256(raw).hexdigest()

    def test_hash_uses_raw_bytes_not_decoded(self):
        # Bytes that do not round-trip through UTF-8: a decoded-text hash differs.
        raw = b"\xff\xfe" + _XML
        res = fetch_filing_instance_authenticated(
            record=_RECORD, instance_name=_NAME, client=_FakeSec(body=raw))
        assert res is not None and res[0] == raw
        assert res[1].payload_sha256 == hashlib.sha256(raw).hexdigest()

    def test_empty_rejected(self):
        assert fetch_filing_instance_authenticated(
            record=_RECORD, instance_name=_NAME, client=_FakeSec(body=b"")) is None

    def test_http_failure_rejected(self):
        assert fetch_filing_instance_authenticated(
            record=_RECORD, instance_name=_NAME,
            client=_FakeSec(body=b"err", status=SecFetchStatus.SERVER_ERROR)) is None

    def test_invalid_instance_name_rejected(self):
        assert fetch_filing_instance_authenticated(
            record=_RECORD, instance_name="../evil.xml", client=_FakeSec(body=_XML)) is None

    def test_unexpected_host_rejected(self):
        assert _url_identifies("https://evil.example/edgar/data/320193/000032019324000123/x",
                               "320193", "000032019324000123") is False
        assert _url_identifies("http://www.sec.gov/edgar/data/320193/000032019324000123/x",
                               "320193", "000032019324000123") is False  # not https
        assert _url_identifies(_url(), "320193", "000032019324000123") is True

    def test_malformed_record_fails_closed(self):
        rec = dict(_RECORD, period="")  # missing period
        assert fetch_filing_instance_authenticated(
            record=rec, instance_name=_NAME, client=_FakeSec(body=_XML)) is None

    def test_caller_hash_cannot_override(self):
        # Client reports a wrong digest → computed digest must win → reject.
        assert fetch_filing_instance_authenticated(
            record=_RECORD, instance_name=_NAME,
            client=_FakeSec(body=_XML, sha="deadbeef")) is None

    def test_caller_cannot_supply_payload_or_hash(self):
        sig = inspect.signature(fetch_filing_instance_authenticated)
        for banned in ("body", "payload", "sha", "sha256", "digest"):
            assert banned not in sig.parameters


# ---------------------------------------------------------------------------
# Identity binding
# ---------------------------------------------------------------------------
class TestIdentityBinding:
    def test_correct_identity_succeeds(self):
        res = fetch_filing_instance_authenticated(
            record=_RECORD, instance_name=_NAME, client=_FakeSec(body=_XML))
        assert res is not None
        _, ident = res
        assert isinstance(ident, FilingInstanceIdentity)
        assert (ident.cik, ident.accession, ident.form, ident.period) == (
            "320193", "000032019324000123", "10-K", "2025-09-30")
        assert ident.instance_url == _url()

    def test_wrong_cik_rejects(self):
        assert build_filing_identity(
            cik="999", accession=_RECORD["accession"], form=_RECORD["form"],
            period=_RECORD["period"], instance_url=_url(), payload_sha256="x",
            record=_RECORD) is None

    def test_wrong_accession_rejects(self):
        assert build_filing_identity(
            cik=_RECORD["cik"], accession="WRONG", form=_RECORD["form"],
            period=_RECORD["period"], instance_url=_url(), payload_sha256="x",
            record=_RECORD) is None

    def test_wrong_form_rejects(self):
        assert build_filing_identity(
            cik=_RECORD["cik"], accession=_RECORD["accession"], form="8-K",
            period=_RECORD["period"], instance_url=_url(), payload_sha256="x",
            record=_RECORD) is None

    def test_wrong_period_rejects(self):
        assert build_filing_identity(
            cik=_RECORD["cik"], accession=_RECORD["accession"], form=_RECORD["form"],
            period="2020-01-01", instance_url=_url(), payload_sha256="x",
            record=_RECORD) is None

    def test_url_accession_mismatch_rejects(self):
        other = _url(acc="000000000024000999")
        assert build_filing_identity(
            cik=_RECORD["cik"], accession=_RECORD["accession"], form=_RECORD["form"],
            period=_RECORD["period"], instance_url=other, payload_sha256="x",
            record=_RECORD) is None

    def test_url_cik_mismatch_rejects(self):
        other = _url(cik="999")
        assert build_filing_identity(
            cik=_RECORD["cik"], accession=_RECORD["accession"], form=_RECORD["form"],
            period=_RECORD["period"], instance_url=other, payload_sha256="x",
            record=_RECORD) is None

    def test_empty_hash_rejects(self):
        assert build_filing_identity(
            cik=_RECORD["cik"], accession=_RECORD["accession"], form=_RECORD["form"],
            period=_RECORD["period"], instance_url=_url(), payload_sha256="",
            record=_RECORD) is None

    def test_rebinding_to_other_issuer_rejected(self):
        other_record = dict(_RECORD, cik="999", accession="000000000024000999")
        # Same payload digest, but the URL is for the original issuer → rejected.
        assert build_filing_identity(
            cik="999", accession="000000000024000999", form=_RECORD["form"],
            period=_RECORD["period"], instance_url=_url(), payload_sha256="same",
            record=other_record) is None
        # And the identities for two issuers are distinct objects/values.
        a = build_filing_identity(cik="320193", accession=_RECORD["accession"],
                                  form=_RECORD["form"], period=_RECORD["period"],
                                  instance_url=_url(), payload_sha256="same",
                                  record=_RECORD)
        assert a is not None and a.cik == "320193"

    def test_companyfacts_and_filing_instance_separate(self):
        cf = b'{"cik": 320193, "facts": {}}'
        xml = _XML

        class _Resp:
            def __init__(self, code, body):
                self.status_code = code
                self.content = body

        class _Route:
            def get(self, url, headers=None):  # noqa: ARG002
                if "companyfacts" in url:
                    return _Resp(200, cf)
                return _Resp(200, xml)

            def close(self):
                pass

        client = sec_test_client(user_agent=TEST_USER_AGENT, allow_test_user_agent=True,
                                client=_Route(), min_interval_seconds=0.0,
                                sleep_fn=lambda _s: None)
        cf_out = client.fetch_companyfacts("320193")
        fi_out = client.fetch_raw(_url())
        assert cf_out.ok and fi_out.ok
        assert cf_out.sha256 == hashlib.sha256(cf).hexdigest()
        assert fi_out.sha256 == hashlib.sha256(xml).hexdigest()
        assert cf_out.sha256 != fi_out.sha256


# ---------------------------------------------------------------------------
# Existing extraction semantics preserved
# ---------------------------------------------------------------------------
class TestExtractionSemanticsPreserved:
    def test_canonical_dimensions_unchanged(self):
        assert canonical_dimensions({"A": "M"}) == 'xbrl-dims/v1:[["A","M"]]'

    def test_issuer_wide_empty_structured(self):
        assert canonical_dimensions({}) == "xbrl-dims/v1:[]"

    def test_missing_remains_missing(self):
        assert canonical_dimensions(None) is None

    def test_legacy_remains_opaque(self):
        assert canonical_dimensions("ClassA") == "xbrl-dims/legacy:ClassA"

    def test_caliber_map_unchanged(self):
        assert _CONCEPT_CALIBER["dei:EntityCommonStockSharesOutstanding"] == "period_end_dei"
        assert _CONCEPT_CALIBER["us-gaap:WeightedAverageNumberOfDilutedSharesOutstanding"] == \
            "weighted_avg_diluted"

    def test_parse_period_semantics_unchanged(self):
        facts = parse_share_facts_from_xbrl(_XML.decode("utf-8"), filing_form="10-K")
        assert len(facts) == 1
        f = facts[0]
        assert f.concept == "EntityCommonStockSharesOutstanding"
        assert f.value == 1000.0
        assert f.period_end == "2025-09-30"
        assert f.period_type == "instant"
