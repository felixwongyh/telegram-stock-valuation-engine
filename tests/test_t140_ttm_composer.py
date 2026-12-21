"""T140 — pure TTM composer tests (synthetic fixtures only; not production SEC Evidence)."""
from __future__ import annotations

from datetime import date, datetime, timezone

from analysis.quarterly_fact_normalizer import NormalizedQuarter
from analysis.ttm_composer import compose_ttm

_UTC = timezone.utc
_CONCEPT = "RevenueFromContractWithCustomerExcludingAssessedTax"


def _q(fy, fq, start, end, value, *, cik="320193", concept=_CONCEPT, unit="USD",
       acc=None, avail=None, derived=False):
    return NormalizedQuarter(
        cik=cik, fiscal_year=fy, fiscal_quarter=fq, period_start=start, period_end=end,
        value=value, concept=concept, unit=unit, calculation_method="synthetic",
        source_accessions=(acc or f"acc-{fy}-{fq}",),
        availability=avail or datetime(end.year, end.month, end.day, tzinfo=_UTC),
        derived=derived,
    )


def _chain_2024():
    return [
        _q(2024, 1, date(2023, 9, 30), date(2023, 12, 30), 100.0),
        _q(2024, 2, date(2023, 12, 31), date(2024, 3, 30), 120.0, derived=True),
        _q(2024, 3, date(2024, 3, 31), date(2024, 6, 29), 110.0, derived=True),
        _q(2024, 4, date(2024, 6, 30), date(2024, 9, 28), 130.0, derived=True),
    ]


_AS_OF = datetime(2024, 11, 1, tzinfo=_UTC)
_TARGET = date(2024, 9, 28)


class TestPositive:
    def test_within_fiscal_year(self):
        r = compose_ttm(_chain_2024(), target_period_end=_TARGET, as_of=_AS_OF)
        assert r.ok is True
        assert r.ttm.value == 460.0
        assert r.ttm.period_start == date(2023, 9, 30) and r.ttm.period_end == _TARGET
        assert r.ttm.fiscal_quarters == ((2024, 1), (2024, 2), (2024, 3), (2024, 4))
        assert r.ttm.aggregation_method == "sum_four_consecutive_quarters"

    def test_crossing_fiscal_year(self):
        q = [
            _q(2025, 2, date(2024, 12, 31), date(2025, 3, 30), 120.0),
            _q(2025, 3, date(2025, 3, 31), date(2025, 6, 29), 110.0),
            _q(2025, 4, date(2025, 6, 30), date(2025, 9, 28), 130.0),
            _q(2026, 1, date(2025, 9, 29), date(2025, 12, 30), 100.0),
        ]
        r = compose_ttm(q, target_period_end=date(2025, 12, 30), as_of=datetime(2026, 2, 1, tzinfo=_UTC))
        assert r.ok is True and r.ttm.value == 460.0
        assert r.ttm.fiscal_quarters == ((2025, 2), (2025, 3), (2025, 4), (2026, 1))

    def test_negative_values_preserved(self):
        q = _chain_2024()
        q = [type(x)(**{**x.__dict__, "value": -abs(x.value)}) for x in q]
        r = compose_ttm(q, target_period_end=_TARGET, as_of=_AS_OF)
        assert r.ok is True and r.ttm.value == -460.0

    def test_accession_lineage_and_availability(self):
        q = _chain_2024()
        q[2] = _q(2024, 3, date(2024, 3, 31), date(2024, 6, 29), 110.0,
                  acc="acc-2024-2", derived=True)  # shares accession with Q2
        r = compose_ttm(q, target_period_end=_TARGET, as_of=_AS_OF)
        assert r.ok is True
        assert r.ttm.source_accessions == ("acc-2024-1", "acc-2024-2", "acc-2024-4")
        assert r.ttm.availability == datetime(2024, 9, 28, tzinfo=_UTC)

    def test_derived_lineage_preserved(self):
        r = compose_ttm(_chain_2024(), target_period_end=_TARGET, as_of=_AS_OF)
        assert r.ttm.derived is True
        assert r.ttm.derived_quarters == ((2024, 2), (2024, 3), (2024, 4))

    def test_no_attestation_minted(self):
        r = compose_ttm(_chain_2024(), target_period_end=_TARGET, as_of=_AS_OF)
        assert not hasattr(r.ttm, "attestation")
        assert not hasattr(r.ttm, "signature")


class TestRefusals:
    def test_missing_quarter(self):
        q = [x for x in _chain_2024() if not (x.fiscal_year == 2024 and x.fiscal_quarter == 3)]
        r = compose_ttm(q, target_period_end=_TARGET, as_of=_AS_OF)
        assert r.ok is False and any("MISSING_QUARTER_BEFORE" in x for x in r.reasons)

    def test_non_consecutive_labels(self):
        q = _chain_2024()
        q[2] = _q(2024, 5, date(2024, 3, 31), date(2024, 6, 29), 110.0, derived=True)
        r = compose_ttm(q, target_period_end=_TARGET, as_of=_AS_OF)
        assert r.ok is False and any("NON_CONSECUTIVE_QUARTERS" in x for x in r.reasons)

    def test_overlapping_periods(self):
        q = _chain_2024()
        q[2] = _q(2024, 3, date(2024, 3, 30), date(2024, 6, 29), 110.0, derived=True)  # starts on Q2 end
        r = compose_ttm(q, target_period_end=_TARGET, as_of=_AS_OF)
        assert r.ok is False and any("OVERLAP" in x for x in r.reasons)

    def test_duplicate_quarter_identity(self):
        q = _chain_2024() + [_q(2024, 4, date(2024, 6, 30), date(2024, 9, 27), 1.0)]
        r = compose_ttm(q, target_period_end=_TARGET, as_of=_AS_OF)
        assert r.ok is False and any("DUPLICATE_QUARTER" in x for x in r.reasons)

    def test_ambiguous_period_end(self):
        q = _chain_2024() + [_q(2024, 9, date(2024, 1, 1), _TARGET, 1.0)]
        r = compose_ttm(q, target_period_end=_TARGET, as_of=_AS_OF)
        assert r.ok is False and any("AMBIGUOUS_PERIOD_END" in x for x in r.reasons)

    def test_cik_mismatch(self):
        q = _chain_2024()
        q[1] = _q(2024, 2, date(2023, 12, 31), date(2024, 3, 30), 120.0, cik="999", derived=True)
        r = compose_ttm(q, target_period_end=_TARGET, as_of=_AS_OF)
        assert r.ok is False and r.reasons == ("CIK_MISMATCH",)

    def test_concept_mismatch(self):
        q = _chain_2024()
        q[1] = _q(2024, 2, date(2023, 12, 31), date(2024, 3, 30), 120.0, concept="Other", derived=True)
        r = compose_ttm(q, target_period_end=_TARGET, as_of=_AS_OF)
        assert r.ok is False and r.reasons == ("CONCEPT_MISMATCH",)

    def test_unit_mismatch(self):
        q = _chain_2024()
        q[0] = _q(2024, 1, date(2023, 9, 30), date(2023, 12, 30), 100.0, unit="EUR")
        r = compose_ttm(q, target_period_end=_TARGET, as_of=_AS_OF)
        assert r.ok is False and r.reasons == ("UNIT_MISMATCH",)

    def test_future_availability(self):
        q = _chain_2024()
        q[3] = _q(2024, 4, date(2024, 6, 30), date(2024, 9, 28), 130.0, derived=True,
                  avail=datetime(2024, 12, 15, tzinfo=_UTC))
        r = compose_ttm(q, target_period_end=_TARGET, as_of=_AS_OF)
        assert r.ok is False and any("FUTURE_AVAILABILITY" in x for x in r.reasons)

    def test_incorrect_target(self):
        r = compose_ttm(_chain_2024(), target_period_end=date(2024, 9, 27), as_of=_AS_OF)
        assert r.ok is False and any("TARGET_PERIOD_END_NOT_FOUND" in x for x in r.reasons)

    def test_no_quarters(self):
        r = compose_ttm([], target_period_end=_TARGET, as_of=_AS_OF)
        assert r.ok is False and r.reasons == ("NO_QUARTERS",)
