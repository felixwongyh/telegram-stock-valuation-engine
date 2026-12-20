"""T112 — close the T111 extractor-injection trust bypass.

The public trusted entry now owns the production ``FilingShareExtractor`` and accepts
only a raw-byte ``client`` transport. These tests prove fabricated extractors / facts /
observations / digests cannot mint trusted provenance, and that the real authenticated
fetch + hash + identity validation execute.
"""

from __future__ import annotations

import hashlib
from dataclasses import replace
from datetime import date
from types import SimpleNamespace

import pytest

from analysis.share_fact_producer import (
    ingest_share_facts,
    produce_share_fact,
    produce_share_facts,
    trusted_share_provenance,
)
from analysis.share_observation_composer import compose_share_observations
from data.filing_facts import availability_for
from tests.test_t108_share_fact_producer import (
    _A_CLEAN,
    _CUTOFF_OK,
    _FakeTransport,
    _fact,
    _id_kwargs,
    _ident,
    _setup_transport,
)
from tests.test_t102_t101_amendments import _XML

_MOD_BYTES = _XML.replace(b">1000<", b">2000<")


def _mod_id_kwargs(body):
    url = f"https://www.sec.gov/Archives/edgar/data/320193/{_A_CLEAN}/x_htm.xml"
    return dict(cik="320193", accession=_A_CLEAN,
                payload_sha256=hashlib.sha256(body).hexdigest(),
                form="10-K", period="2025-09-30", instance_url=url,
                availability=availability_for(date(2025, 10, 30)))


class _FailingTransport:
    def __init__(self, outcome):
        self._outcome = outcome

    def fetch_raw(self, url, *, source_id=""):
        return self._outcome


# ---------------------------------------------------------------------------
# Extractor injection closed
# ---------------------------------------------------------------------------
class TestExtractorInjectionClosed:
    def test_old_extractor_kwarg_rejected(self):
        with pytest.raises(TypeError):
            ingest_share_facts("X", cutoff=_CUTOFF_OK, extractor=object())

    def test_fake_extractor_object_rejected(self):
        class _FakeExtractor:
            def extract(self, ticker, max_filings=3):
                return [_fact()]
        with pytest.raises(TypeError):
            ingest_share_facts("X", cutoff=_CUTOFF_OK, extractor=_FakeExtractor())

    def test_caller_facts_never_mint(self):
        r = produce_share_facts([_fact()], cutoff=_CUTOFF_OK)
        assert r.facts and all(f.provenance is None for f in r.facts)
        assert trusted_share_provenance(r.facts[0], **_id_kwargs()) is False

    def test_caller_observation_never_mints(self):
        comp = compose_share_observations([_fact()], cutoff=_CUTOFF_OK)
        sf = produce_share_fact(comp.observations[0])
        assert sf.provenance is None

    def test_fabricated_digest_no_origin(self):
        f = _fact(identity=replace(_ident(_A_CLEAN, "f" * 64), payload_sha256="f" * 64))
        assert produce_share_facts([f], cutoff=_CUTOFF_OK).facts[0].provenance is None


# ---------------------------------------------------------------------------
# The injected client cannot bypass hashing / identity validation
# ---------------------------------------------------------------------------
class TestInjectionCannotBypass:
    def test_wrong_digest_rejected(self, monkeypatch):
        # 64-hex but NOT sha256(_XML): only the real hash check can reject it.
        _setup_transport(monkeypatch)
        r = ingest_share_facts("X", cutoff=_CUTOFF_OK, client=_FakeTransport(_XML, sha="a" * 64))
        assert r.facts == ()

    def test_ok_false_rejected(self, monkeypatch):
        _setup_transport(monkeypatch)
        r = ingest_share_facts("X", cutoff=_CUTOFF_OK,
                               client=_FailingTransport(SimpleNamespace(ok=False)))
        assert r.facts == ()

    def test_empty_body_rejected(self, monkeypatch):
        _setup_transport(monkeypatch)
        r = ingest_share_facts("X", cutoff=_CUTOFF_OK, client=_FakeTransport(b""))
        assert r.facts == ()

    def test_changed_bytes_change_digest(self, monkeypatch):
        # Different response bytes → different digest → the _XML identity is invalid.
        _setup_transport(monkeypatch)
        r = ingest_share_facts("X", cutoff=_CUTOFF_OK, client=_FakeTransport(_MOD_BYTES))
        assert r.facts
        sf = r.facts[0]
        assert sf.provenance.payload_sha256 == hashlib.sha256(_MOD_BYTES).hexdigest()
        assert trusted_share_provenance(sf, **_id_kwargs()) is False           # original digest
        assert trusted_share_provenance(sf, **_mod_id_kwargs(_MOD_BYTES)) is True  # actual bytes


# ---------------------------------------------------------------------------
# Genuine positive: real authenticated fetch + hash + identity + parse + mint
# ---------------------------------------------------------------------------
class TestGenuinePositive:
    def test_real_fetch_executes_and_verifies(self, monkeypatch):
        _setup_transport(monkeypatch)
        r = ingest_share_facts("X", cutoff=_CUTOFF_OK, client=_FakeTransport(_XML))
        assert len(r.facts) == 1 and r.qualified is False
        sf = r.facts[0]
        # Real SHA256 over the actual response bytes determined the digest.
        assert sf.provenance.payload_sha256 == hashlib.sha256(_XML).hexdigest()
        assert trusted_share_provenance(sf, **_id_kwargs()) is True


# ---------------------------------------------------------------------------
# Identity / host-path validation still enforced
# ---------------------------------------------------------------------------
class TestIdentityValidation:
    def test_build_filing_identity_rejects_wrong_cik(self):
        from data.filing_share_extractor import build_filing_identity
        # URL matches the record cik, so only the cik equality check can reject it.
        url = f"https://www.sec.gov/Archives/edgar/data/320193/{_A_CLEAN}/x_htm.xml"
        out = build_filing_identity(cik="999999", accession=_A_CLEAN, form="10-K",
                                    period="2025-09-30", instance_url=url,
                                    payload_sha256="a" * 64,
                                    record={"cik": "320193", "accession": _A_CLEAN,
                                            "form": "10-K", "period": "2025-09-30"})
        assert out is None

    def test_url_identifies_rejects_non_sec(self):
        from data.filing_share_extractor import _url_identifies
        assert _url_identifies("https://evil.example.com/x", "320193", _A_CLEAN) is False
        assert _url_identifies(
            f"https://www.sec.gov/Archives/edgar/data/320193/{_A_CLEAN}/x_htm.xml",
            "320193", _A_CLEAN) is True
