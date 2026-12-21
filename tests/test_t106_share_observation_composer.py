"""T106 — Phase B: compose_share_observations (genuine filing facts → PIT share observations).

Composition only. No provenance mint, no qualification. Offline controlled fixtures.
"""

from __future__ import annotations

from datetime import date, datetime, timezone

from analysis.share_observation_composer import (
    ShareMetric,
    ShareObservationScope,
    compose_share_observations,
)
from data.filing_share_extractor import FilingInstanceIdentity, FilingShareFact

_PERIOD = "2025-09-30"
_FILED = "2025-10-30"
_ACC_CLEAN = "000032019324000123"
_ACC_RAW = "0000320193-24-000123"
_CUTOFF_OK = datetime(2025, 11, 15, tzinfo=timezone.utc)     # after availability
_CUTOFF_BEFORE = datetime(2025, 10, 30, 0, 0, tzinfo=timezone.utc)  # before end-of-day
_SENTINEL = object()


def _ident(cik="320193", accession=_ACC_CLEAN, form="10-K", period=_PERIOD, url=None, sha=None):
    if url is None:
        url = f"https://www.sec.gov/Archives/edgar/data/{cik}/{accession}/aapl-20250930_htm.xml"
    if sha is None:
        sha = "a" * 64
    return FilingInstanceIdentity(cik=cik, accession=accession, form=form, period=period,
                                  instance_url=url, payload_sha256=sha)


def _fact(concept, value=1000.0, *, unit_ref="shares", period_end=_PERIOD, period_start=None,
          period_type="instant", dimensions=_SENTINEL, filing_form="10-K", filing_date=_FILED,
          accession_number=_ACC_RAW, identity=_SENTINEL):
    if dimensions is _SENTINEL:
        dimensions = {}
    if identity is _SENTINEL:
        identity = _ident()
    return FilingShareFact(concept=concept, value=value, unit_ref=unit_ref, context_id="c1",
                           period_end=period_end, period_start=period_start, period_type=period_type,
                           dimensions=dimensions, filing_form=filing_form, filing_date=filing_date,
                           accession_number=accession_number, instance_filename="x", identity=identity)


def _reasons(result):
    return {r.reason for r in result.rejections}


# ---------------------------------------------------------------------------
# Positive composition
# ---------------------------------------------------------------------------
class TestPositive:
    def test_period_end_dei_issuer_wide(self):
        r = compose_share_observations([_fact("EntityCommonStockSharesOutstanding")], cutoff=_CUTOFF_OK)
        assert r.ok and len(r.observations) == 1
        o = r.observations[0]
        assert o.metric is ShareMetric.SHARES_OUTSTANDING_PERIOD_END
        assert o.scope is ShareObservationScope.ISSUER_WIDE
        assert o.caliber == "period_end_dei"
        assert o.value == 1000.0 and o.unit == "shares"
        assert o.period_end == date(2025, 9, 30)
        assert o.accession_number == _ACC_CLEAN and o.payload_sha256 == "a" * 64
        assert o.availability.tzinfo is not None
        assert o.qualified is False

    def test_weighted_avg_basic(self):
        f = _fact("WeightedAverageNumberOfSharesOutstandingBasic", 900.0,
                  period_type="duration", period_start="2024-10-01")
        o = compose_share_observations([f], cutoff=_CUTOFF_OK).observations[0]
        assert o.metric is ShareMetric.WEIGHTED_AVG_SHARES_BASIC
        assert o.caliber == "weighted_avg_basic"
        assert o.period_start == date(2024, 10, 1)

    def test_weighted_avg_diluted(self):
        f = _fact("WeightedAverageNumberOfDilutedSharesOutstanding", 950.0,
                  period_type="duration", period_start="2024-10-01")
        o = compose_share_observations([f], cutoff=_CUTOFF_OK).observations[0]
        assert o.metric is ShareMetric.WEIGHTED_AVG_SHARES_DILUTED

    def test_empty_structured_dimensions_issuer_wide(self):
        o = compose_share_observations([_fact("EntityCommonStockSharesOutstanding", dimensions={})],
                                       cutoff=_CUTOFF_OK).observations[0]
        assert o.scope is ShareObservationScope.ISSUER_WIDE and o.dimensions == ()

    def test_class_specific_dimensions_preserved(self):
        f = _fact("EntityCommonStockSharesOutstanding", 700.0,
                  dimensions={"StatementClassOfStockAxis": "ClassAMember"})
        o = compose_share_observations([f], cutoff=_CUTOFF_OK).observations[0]
        assert o.scope is ShareObservationScope.CLASS_SPECIFIC
        assert o.target_share_class == "ClassAMember"
        assert ("StatementClassOfStockAxis", "ClassAMember") in o.dimensions

    def test_multiple_filings_distinct_identities(self):
        fA = _fact("EntityCommonStockSharesOutstanding", 1000.0, period_end="2025-09-30",
                   identity=_ident(accession="000032019324000123", period="2025-09-30", sha="a" * 64),
                   accession_number="0000320193-24-000123")
        fB = _fact("EntityCommonStockSharesOutstanding", 990.0, period_end="2025-06-30",
                   identity=_ident(accession="000032019324000456", period="2025-06-30", sha="b" * 64),
                   accession_number="0000320193-24-000456")
        r = compose_share_observations([fA, fB], cutoff=_CUTOFF_OK)
        assert len(r.observations) == 2
        by_acc = {o.accession_number: o for o in r.observations}
        assert by_acc["000032019324000123"].payload_sha256 == "a" * 64
        assert by_acc["000032019324000456"].payload_sha256 == "b" * 64

    def test_composition_at_cutoff_after_availability(self):
        r = compose_share_observations([_fact("EntityCommonStockSharesOutstanding")], cutoff=_CUTOFF_OK)
        assert r.ok


# ---------------------------------------------------------------------------
# Negative composition
# ---------------------------------------------------------------------------
class TestNegative:
    def test_missing_identity(self):
        r = compose_share_observations([_fact("EntityCommonStockSharesOutstanding", identity=None)],
                                       cutoff=_CUTOFF_OK)
        assert r.observations == () and "MISSING_IDENTITY" in _reasons(r)

    def test_cik_mismatch(self):
        r = compose_share_observations([_fact("EntityCommonStockSharesOutstanding")],
                                       cutoff=_CUTOFF_OK, target_cik="999999")
        assert r.observations == () and "CIK_MISMATCH" in _reasons(r)

    def test_accession_mismatch(self):
        f = _fact("EntityCommonStockSharesOutstanding", accession_number="0000320193-24-000999")
        r = compose_share_observations([f], cutoff=_CUTOFF_OK)
        assert r.observations == () and "ACCESSION_MISMATCH" in _reasons(r)

    def test_form_mismatch(self):
        f = _fact("EntityCommonStockSharesOutstanding", filing_form="10-Q")
        r = compose_share_observations([f], cutoff=_CUTOFF_OK)
        assert r.observations == () and "FORM_MISMATCH" in _reasons(r)

    def test_period_mismatch(self):
        f = _fact("EntityCommonStockSharesOutstanding", period_end="2025-06-30")
        r = compose_share_observations([f], cutoff=_CUTOFF_OK)
        assert r.observations == () and "PERIOD_MISMATCH" in _reasons(r)

    def test_invalid_payload_digest(self):
        f = _fact("EntityCommonStockSharesOutstanding", identity=_ident(sha="zzz"))
        r = compose_share_observations([f], cutoff=_CUTOFF_OK)
        assert r.observations == () and "INVALID_PAYLOAD_DIGEST" in _reasons(r)

    def test_invalid_instance_url(self):
        f = _fact("EntityCommonStockSharesOutstanding",
                  identity=_ident(url="https://www.sec.gov/Archives/edgar/data/320193/999/aapl.xml"))
        r = compose_share_observations([f], cutoff=_CUTOFF_OK)
        assert r.observations == () and "INVALID_INSTANCE_URL" in _reasons(r)

    def test_missing_availability(self):
        f = _fact("EntityCommonStockSharesOutstanding", filing_date="")
        r = compose_share_observations([f], cutoff=_CUTOFF_OK)
        assert r.observations == () and "MISSING_AVAILABILITY" in _reasons(r)

    def test_naive_cutoff(self):
        r = compose_share_observations([_fact("EntityCommonStockSharesOutstanding")],
                                       cutoff=datetime(2025, 11, 15))
        assert r.observations == () and "CUTOFF_INVALID" in _reasons(r)

    def test_filing_published_after_cutoff(self):
        r = compose_share_observations([_fact("EntityCommonStockSharesOutstanding")],
                                       cutoff=_CUTOFF_BEFORE)
        assert r.observations == () and "NOT_AVAILABLE_AT_CUTOFF" in _reasons(r)

    def test_legacy_dimensions(self):
        f = _fact("EntityCommonStockSharesOutstanding", dimensions="Class A")
        r = compose_share_observations([f], cutoff=_CUTOFF_OK)
        assert r.observations == () and "UNTRUSTED_DIMENSIONS" in _reasons(r)

    def test_malformed_dimensions(self):
        f = _fact("EntityCommonStockSharesOutstanding", dimensions=42)
        r = compose_share_observations([f], cutoff=_CUTOFF_OK)
        assert r.observations == () and "UNTRUSTED_DIMENSIONS" in _reasons(r)

    def test_missing_dimensions(self):
        f = _fact("EntityCommonStockSharesOutstanding", dimensions=None)
        r = compose_share_observations([f], cutoff=_CUTOFF_OK)
        assert r.observations == () and "MISSING_DIMENSIONS" in _reasons(r)

    def test_non_class_dimension_rejected(self):
        f = _fact("EntityCommonStockSharesOutstanding",
                  dimensions={"StatementGeographicalAxis": "US"})
        r = compose_share_observations([f], cutoff=_CUTOFF_OK)
        assert r.observations == () and "NON_CLASS_DIMENSION" in _reasons(r)

    def test_weighted_avg_as_period_end(self):
        f = _fact("WeightedAverageNumberOfSharesOutstandingBasic", 900.0, period_type="instant")
        r = compose_share_observations([f], cutoff=_CUTOFF_OK)
        assert r.observations == () and "CALIBER_PERIOD_MISMATCH" in _reasons(r)

    def test_unsupported_concept(self):
        r = compose_share_observations([_fact("TreasuryStockShares", 100.0)], cutoff=_CUTOFF_OK)
        assert r.observations == () and "UNSUPPORTED_CONCEPT" in _reasons(r)

    def test_duplicate_identical_deduped(self):
        r = compose_share_observations([_fact("EntityCommonStockSharesOutstanding", 1000.0),
                                        _fact("EntityCommonStockSharesOutstanding", 1000.0)],
                                       cutoff=_CUTOFF_OK)
        assert len(r.observations) == 1

    def test_conflicting_values_rejected(self):
        r = compose_share_observations([_fact("EntityCommonStockSharesOutstanding", 1000.0),
                                        _fact("EntityCommonStockSharesOutstanding", 1100.0)],
                                       cutoff=_CUTOFF_OK)
        assert r.observations == () and "CONFLICTING_VALUES" in _reasons(r)

    def test_cross_filing_identity_substitution(self):
        # fact carries filing-B accession but filing-A identity.
        f = _fact("EntityCommonStockSharesOutstanding", accession_number="0000320193-24-000456",
                  identity=_ident(accession="000032019324000123"))
        r = compose_share_observations([f], cutoff=_CUTOFF_OK)
        assert r.observations == () and "ACCESSION_MISMATCH" in _reasons(r)

    def test_companyfacts_identity_substituted(self):
        f = _fact("EntityCommonStockSharesOutstanding",
                  identity=_ident(url="https://data.sec.gov/api/xbrl/companyfacts/CIK0000320193.json"))
        r = compose_share_observations([f], cutoff=_CUTOFF_OK)
        assert r.observations == () and "INVALID_INSTANCE_URL" in _reasons(r)

    def test_fake_identity_url_bypass_rejected(self):
        # A fabricated identity whose URL does not match its own cik/accession.
        f = _fact("EntityCommonStockSharesOutstanding",
                  identity=_ident(url="https://evil.example.com/x.xml"))
        r = compose_share_observations([f], cutoff=_CUTOFF_OK)
        assert r.observations == () and "INVALID_INSTANCE_URL" in _reasons(r)


# ---------------------------------------------------------------------------
# Financial-semantic regression: engine caliber selection unchanged
# ---------------------------------------------------------------------------
class TestEngineCaliberUnchanged:
    def test_engine_caliber_map_consistent(self):
        from data.share_count_engine import _CONCEPT_CALIBER
        from analysis.share_observation_composer import _CONCEPT_SHARE_METRIC
        assert _CONCEPT_CALIBER["dei:EntityCommonStockSharesOutstanding"] == "period_end_dei"
        assert _CONCEPT_CALIBER["us-gaap:WeightedAverageNumberOfDilutedSharesOutstanding"] == "weighted_avg_diluted"
        for local, (caliber, _metric, _pt) in _CONCEPT_SHARE_METRIC.items():
            q = f"dei:{local}" if local.startswith("Entity") else f"us-gaap:{local}"
            assert _CONCEPT_CALIBER[q] == caliber
