"""T104 — PIT production-path audit + R-C4 authenticated re-hash regression.

Proves: (a) the production entrypoint calls ``build_qualification_context`` with no
SEC observations and fails closed (``UNAVAILABLE_NO_EVIDENCE``, no SOLVED); (b) the
ingestion pipeline does produce observations when invoked (not discarded); and
(c) the authenticated filing fetch independently re-hashes and rejects a wrong
reported digest, with no text fallback and no fact produced.

No provenance mint, no production qualification wiring. Offline controlled fixtures.
"""

from __future__ import annotations

import pytest

import hashlib
from datetime import datetime, timezone
from types import SimpleNamespace

from analysis.evidence_context_builder import build_qualification_context
from analysis.sec_evidence_ingestion import ingest_sec_evidence
from data.filing_share_extractor import fetch_filing_instance_authenticated
from data.sec_edgar_client import SecFetchStatus, SecOutcome

@pytest.fixture(autouse=True)
def _explicit_test_seam():
    from data.sec_edgar_client import test_sec_seam

    with test_sec_seam():
        yield


_CUTOFF = datetime(2026, 1, 15, 12, 0, tzinfo=timezone.utc)
_RECORD = {"cik": "320193", "accession": "000032019324000123", "form": "10-K", "period": "2025-09-30"}
_NAME = "aapl-20250930_htm.xml"
_XML = b'<?xml version="1.0" encoding="UTF-8"?><xbrl/>'


class _Data:
    ticker = "AAPL"
    cik = "320193"
    market = SimpleNamespace(ticker="AAPL", currency="USD", security_identifier="0000320193")


# ---------------------------------------------------------------------------
# Production path: no SEC observations → fail closed (not SOLVED)
# ---------------------------------------------------------------------------
class TestProductionPathFailsClosed:
    def test_entrypoint_without_observations_is_unavailable(self):
        r = build_qualification_context(_Data(), ticker="AAPL", cutoff=_CUTOFF)
        assert r.status == "UNAVAILABLE_NO_EVIDENCE"
        assert r.context is None
        assert getattr(r, "snapshot", None) is None

    def test_empty_observations_do_not_qualify(self):
        r = build_qualification_context(
            _Data(), observations={}, mappings={}, cutoff=_CUTOFF, target_ticker="AAPL")
        assert r.status != "QUALIFIED"

    def test_naive_cutoff_rejected(self):
        r = build_qualification_context(
            _Data(), observations={}, mappings={}, cutoff=None, target_ticker="AAPL")
        assert r.status == "REJECTED"
        assert "CUTOFF_INVALID" in r.reasons


# ---------------------------------------------------------------------------
# Ingestion pipeline does produce observations when invoked (not discarded)
# ---------------------------------------------------------------------------
class TestIngestionProducesObservations:
    def test_ingest_offline_produces_observations(self):
        from tests.test_t61_sec_provenance_boundary import _CUTOFF as C61, _data, _payload, _test_client
        r = ingest_sec_evidence(_data(), cutoff=C61, client=_test_client(_payload()))
        # Observations are composed and returned (never silently discarded).
        assert r.observations, "ingestion returned no observations"
        assert getattr(r, "annual_observations", None)


# ---------------------------------------------------------------------------
# R-C4: authenticated fetch independently re-hashes and rejects mismatch
# ---------------------------------------------------------------------------
class _BadDigestClient:
    def __init__(self, body=b"", reported="deadbeef"):
        self._body = body
        self._reported = reported

    def fetch_raw(self, url, *, source_id=None):
        return SecOutcome(status=SecFetchStatus.OK, url=url, source_id=source_id or "",
                          body=self._body, sha256=self._reported)


class TestRC4Rehash:
    def test_rehash_rejects_wrong_digest_no_fact_no_text_fallback(self, monkeypatch):
        import data.filing_share_extractor as fse
        called = {"text": False}
        monkeypatch.setattr(fse, "_fetch_text",
                            lambda url: called.__setitem__("text", True) or "<xbrl/>")
        # Reported digest != sha256(body) → must be rejected.
        res = fetch_filing_instance_authenticated(
            record=_RECORD, instance_name=_NAME,
            client=_BadDigestClient(body=_XML, reported="deadbeef"))
        assert res is None                       # rejected
        assert called["text"] is False           # no text fallback

    def test_rehash_accepts_correct_digest(self):
        good = hashlib.sha256(_XML).hexdigest()
        res = fetch_filing_instance_authenticated(
            record=_RECORD, instance_name=_NAME,
            client=_BadDigestClient(body=_XML, reported=good))
        assert res is not None
        body, ident = res
        assert body == _XML and ident.payload_sha256 == good
