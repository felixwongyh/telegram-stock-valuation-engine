"""T108 — Phase C producer: construction + genuine provenance (post-T110 API).

Construction is exercised via ``produce_share_facts`` (no mint). Genuine provenance
is exercised via ``ingest_share_facts(ticker)`` through the real authenticated
extractor. T110 tightened the trust boundary; see tests/test_t110_* for P1/P6.
"""

from __future__ import annotations

import hashlib
from dataclasses import replace
from datetime import date, datetime, timezone
from types import SimpleNamespace

from analysis.share_fact_producer import (
    ComposedShareProvenance,
    ingest_share_facts,
    produce_share_fact,
    produce_share_facts,
    trusted_share_provenance,
)
from analysis.share_observation_composer import ShareMetric
from data.filing_facts import availability_for
from data.filing_share_extractor import FilingShareFact
from data.share_count_engine import ShareFact
from tests.test_t102_t101_amendments import _A_CLEAN, _A_RAW, _XML, _filing, _ident, _Resolver

_PERIOD = "2025-09-30"
_FILED = "2025-10-30"
_CUTOFF_OK = datetime(2025, 11, 15, tzinfo=timezone.utc)
_CUTOFF_BEFORE = datetime(2025, 10, 30, 0, 0, tzinfo=timezone.utc)


def _fact(concept="EntityCommonStockSharesOutstanding", value=1000.0, *, unit_ref="shares",
          period_end=_PERIOD, period_start=None, period_type="instant", dimensions=None,
          filing_form="10-K", filing_date=_FILED, accession_number=_A_RAW, identity=None):
    if dimensions is None:
        dimensions = {}
    if identity is None:
        identity = _ident(_A_CLEAN, "a" * 64)
    return FilingShareFact(concept=concept, value=value, unit_ref=unit_ref, context_id="c1",
                           period_end=period_end, period_start=period_start, period_type=period_type,
                           dimensions=dimensions, filing_form=filing_form, filing_date=filing_date,
                           accession_number=accession_number, instance_filename="x", identity=identity)


def _id_kwargs():
    # Must match the transport fixture's instance URL + byte digest.
    url = f"https://www.sec.gov/Archives/edgar/data/320193/{_A_CLEAN}/x_htm.xml"
    return dict(cik="320193", accession=_A_CLEAN,
                payload_sha256=hashlib.sha256(_XML).hexdigest(),
                form="10-K", period="2025-09-30", instance_url=url,
                availability=availability_for(date(2025, 10, 30)))


class _FakeTransport:
    """Raw-byte transport: returns body + its sha256 (mimics SecEdgarClient.fetch_raw)."""

    def __init__(self, body, sha=None):
        self._body = body
        self._sha = sha

    def fetch_raw(self, url, *, source_id=""):
        from types import SimpleNamespace
        digest = self._sha if self._sha is not None else hashlib.sha256(self._body).hexdigest()
        return SimpleNamespace(ok=True, body=self._body, sha256=digest, source_id=source_id)


def _setup_transport(monkeypatch):
    """Mock ONLY the SEC network responses (resolver/submissions/index). The real
    authenticated fetch, SHA256 check, host/path + identity validation and parsing
    all execute."""
    from data import filing_share_extractor as fse
    fse.FilingShareExtractor._MEM.clear()
    fse.FilingShareExtractor._DILUTION_MEM.clear()
    monkeypatch.setattr(fse, "IdentityResolver", lambda offline=False: _Resolver())
    monkeypatch.setattr(fse, "_get_latest_filings", lambda cik, forms, limit=5: [_filing(_A_CLEAN, _A_RAW)])
    monkeypatch.setattr(fse, "_fetch_json", lambda url: {"directory": {"item": [{"name": "x_htm.xml"}]}})


def _genuine(monkeypatch):
    _setup_transport(monkeypatch)
    r = ingest_share_facts("X", cutoff=_CUTOFF_OK, client=_FakeTransport(_XML))
    assert r.facts, "producer produced no facts"
    return r.facts[0]


# ---------------------------------------------------------------------------
# Construction (no mint)
# ---------------------------------------------------------------------------
class TestConstruction:
    def test_fields_preserved(self):
        sf = produce_share_facts([_fact(value=1234.0)], cutoff=_CUTOFF_OK).facts[0]
        assert sf.value == 1234.0 and sf.unit == "shares"
        assert sf.concept == "EntityCommonStockSharesOutstanding"
        assert sf.caliber == "period_end_dei"
        assert sf.period_end == _PERIOD and sf.form_type == "10-K"
        assert sf.accession_number == _A_CLEAN
        assert sf.dimensions == "xbrl-dims/v1:[]"
        assert sf.provenance is None  # construction never mints

    def test_weighted_avg_basic(self):
        sf = produce_share_facts([_fact("WeightedAverageNumberOfSharesOutstandingBasic", 900.0,
                                       period_type="duration", period_start="2024-10-01")],
                                 cutoff=_CUTOFF_OK).facts[0]
        assert sf.caliber == "weighted_avg_basic" and sf.period_start == "2024-10-01"

    def test_class_specific_preserved(self):
        sf = produce_share_facts([_fact(value=700.0,
                                       dimensions={"StatementClassOfStockAxis": "ClassAMember"})],
                                 cutoff=_CUTOFF_OK).facts[0]
        assert "StatementClassOfStockAxis" in sf.dimensions


# ---------------------------------------------------------------------------
# Negatives (construction refuses; no provenance from fabricated facts)
# ---------------------------------------------------------------------------
class TestNegatives:
    def test_caller_created_observation_rejected(self):
        fake = SimpleNamespace(metric=ShareMetric.SHARES_OUTSTANDING_PERIOD_END, value=1.0)
        try:
            produce_share_fact(fake)
            assert False, "expected TypeError"
        except TypeError:
            pass

    def test_fabricated_fact_has_no_provenance(self):
        sf = produce_share_facts([_fact()], cutoff=_CUTOFF_OK).facts[0]
        assert sf.provenance is None
        assert trusted_share_provenance(sf, **_id_kwargs()) is False

    def test_provenance_transplant_to_other_fact(self, monkeypatch):
        genuine = _genuine(monkeypatch)
        assert trusted_share_provenance(replace(genuine, value=9999.0), **_id_kwargs()) is False

    def test_mutated_caliber(self, monkeypatch):
        genuine = _genuine(monkeypatch)
        assert trusted_share_provenance(replace(genuine, caliber="weighted_avg_basic"), **_id_kwargs()) is False

    def test_mutated_dimensions(self, monkeypatch):
        genuine = _genuine(monkeypatch)
        mutated = replace(genuine, dimensions='xbrl-dims/v1:[["A","B"]]')
        assert trusted_share_provenance(mutated, **_id_kwargs()) is False

    def test_substituted_digest(self, monkeypatch):
        genuine = _genuine(monkeypatch)
        bad_prov = replace(genuine.provenance, fact_digest="deadbeef")
        assert trusted_share_provenance(replace(genuine, provenance=bad_prov), **_id_kwargs()) is False

    def test_naive_cutoff_no_fact(self):
        r = produce_share_facts([_fact()], cutoff=datetime(2025, 11, 15))
        assert r.facts == ()

    def test_after_cutoff_no_fact(self):
        assert produce_share_facts([_fact()], cutoff=_CUTOFF_BEFORE).facts == ()

    def test_unsupported_concept_no_fact(self):
        assert produce_share_facts([_fact("TreasuryStockShares", 100.0)], cutoff=_CUTOFF_OK).facts == ()

    def test_weighted_avg_as_period_end_no_fact(self):
        assert produce_share_facts([_fact("WeightedAverageNumberOfSharesOutstandingBasic", 900.0,
                                          period_type="instant")], cutoff=_CUTOFF_OK).facts == ()

    def test_missing_identity_no_fact(self):
        assert produce_share_facts([_fact(identity=False)], cutoff=_CUTOFF_OK).facts == ()

    def test_companyfacts_substitution_no_fact(self):
        f = _fact(identity=replace(_ident(_A_CLEAN, "a" * 64),
                                   instance_url="https://data.sec.gov/api/xbrl/companyfacts/CIK0000320193.json"))
        assert produce_share_facts([f], cutoff=_CUTOFF_OK).facts == ()

    def test_conflicting_values_no_fact(self):
        assert produce_share_facts([_fact(value=1000.0), _fact(value=1100.0)], cutoff=_CUTOFF_OK).facts == ()


# ---------------------------------------------------------------------------
# Cross-accession (T107 N-1 preserved)
# ---------------------------------------------------------------------------
class TestCrossAccession:
    def _pair(self):
        fA = _fact(value=1000.0, accession_number="0000320193-24-000123",
                   identity=_ident("000032019324000123", "a" * 64))
        fB = _fact(value=1000.0, accession_number="0000320193-24-000456",
                   identity=_ident("000032019324000456", "b" * 64))
        return fA, fB

    def test_equal_value_distinct_accessions_preserved(self):
        fA, fB = self._pair()
        r = produce_share_facts([fA, fB], cutoff=_CUTOFF_OK)
        assert {f.accession_number for f in r.facts} == {"000032019324000123", "000032019324000456"}

    def test_permutation_order_independent(self):
        fA, fB = self._pair()
        r1 = produce_share_facts([fA, fB], cutoff=_CUTOFF_OK)
        r2 = produce_share_facts([fB, fA], cutoff=_CUTOFF_OK)
        assert [f.accession_number for f in r1.facts] == [f.accession_number for f in r2.facts]

    def test_same_accession_duplicate_deduped(self):
        assert len(produce_share_facts([_fact(), _fact()], cutoff=_CUTOFF_OK).facts) == 1


# ---------------------------------------------------------------------------
# Genuine positive path through the real authenticated extractor
# ---------------------------------------------------------------------------
class TestEndToEnd:
    def test_extractor_to_provenance(self, monkeypatch):
        sf = _genuine(monkeypatch)
        assert isinstance(sf, ShareFact)
        assert isinstance(sf.provenance, ComposedShareProvenance)
        assert trusted_share_provenance(sf, **_id_kwargs()) is True
        assert sf.provenance.accession == _A_CLEAN
        assert sf.provenance.payload_sha256 == hashlib.sha256(_XML).hexdigest()
