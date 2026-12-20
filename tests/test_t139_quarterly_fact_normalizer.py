"""T139 — quarterly/YTD normalizer tests (isolated synthetic facts; not production Evidence)."""
from __future__ import annotations

from datetime import date, datetime, timezone

from analysis.quarterly_fact_normalizer import normalize_quarters
from data.filing_facts import FilingFactObservation, SecProvenance

_UTC = timezone.utc
_CONCEPT = "RevenueFromContractWithCustomerExcludingAssessedTax"


def _obs(value, start, end, *, cik="320193", unit="USD", form="10-Q", acc=None, avail=None):
    acc = acc or f"0000320193-{end.year}-{start.strftime('%m%d')}{end.strftime('%m%d')}"
    prov = SecProvenance(
        cik=cik, accession_number=acc, form=form, filed=end, period_end=end,
        concept=_CONCEPT, unit=unit, source_evidence_id="synthetic",
        source_sha256="0" * 64, taxonomy="us-gaap", period_start=start,
    )
    a = avail if avail is not None else datetime(end.year, end.month, end.day, tzinfo=_UTC)
    return FilingFactObservation(provenance=prov, value=value, availability=a)


_FY_START = date(2023, 9, 30)
_Q1_END = date(2023, 12, 30)
_H1_END = date(2024, 3, 30)
_M9_END = date(2024, 6, 29)
_FY_END = date(2024, 9, 28)


def _four(q1=100.0, h1=220.0, m9=330.0, annual=460.0):
    return [
        _obs(q1, _FY_START, _Q1_END),
        _obs(h1, _FY_START, _H1_END),
        _obs(m9, _FY_START, _M9_END),
        _obs(annual, _FY_START, _FY_END, form="10-K"),
    ]


class TestValid:
    def test_q1_q2_q3_q4(self):
        r = normalize_quarters(_four())
        assert r.refusals == ()
        vals = {q.fiscal_quarter: q.value for q in r.quarters}
        assert vals == {1: 100.0, 2: 120.0, 3: 110.0, 4: 130.0}
        methods = {q.fiscal_quarter: q.calculation_method for q in r.quarters}
        assert methods[1] == "reported_standalone" and methods[4] == "annual_minus_ytd"
        assert r.quarters[0].derived is False
        assert all(q.derived for q in r.quarters[1:])
        assert all(q.fiscal_year == 2024 for q in r.quarters)

    def test_negative_sign_preserved(self):
        r = normalize_quarters(_four(q1=-10.0, h1=-22.0, m9=-30.0, annual=-40.0))
        vals = {q.fiscal_quarter: q.value for q in r.quarters}
        assert vals == {1: -10.0, 2: -12.0, 3: -8.0, 4: -10.0}

    def test_no_false_provenance(self):
        r = normalize_quarters(_four())
        for q in r.quarters:
            assert q.source_accessions  # source lineage preserved
            assert q.cik == "320193"


class TestRefusals:
    def test_missing_prior_ytd(self):
        obs = [_obs(220.0, _FY_START, _H1_END), _obs(460.0, _FY_START, _FY_END, form="10-K")]
        r = normalize_quarters(obs)
        assert r.quarters == () and any("INSUFFICIENT_YTD" in x for x in r.refusals)

    def test_fiscal_year_mismatch(self):
        obs = _four()
        # A YTD fact starting at a different (non-fiscal-year-start) date is not part of the chain.
        obs[1] = _obs(220.0, date(2024, 1, 1), _H1_END)
        r = normalize_quarters(obs)
        assert r.quarters == () and any("INSUFFICIENT_YTD" in x for x in r.refusals)

    def test_period_boundary_mismatch(self):
        obs = _four()
        # 9-month YTD end beyond the annual fiscal-year end → not a valid progressive chain.
        obs[2] = _obs(330.0, _FY_START, date(2024, 10, 1))
        r = normalize_quarters(obs)
        assert r.quarters == () and any("PERIOD_BOUNDARY_MISMATCH" in x for x in r.refusals)

    def test_cik_mismatch(self):
        obs = _four()
        obs[2] = _obs(330.0, _FY_START, _M9_END, cik="999")
        r = normalize_quarters(obs)
        assert r.refusals == ("CIK_MISMATCH",)

    def test_unit_mismatch(self):
        obs = _four()
        obs[0] = _obs(100.0, _FY_START, _Q1_END, unit="EUR")
        r = normalize_quarters(obs)
        assert r.refusals == ("UNIT_MISMATCH",)

    def test_unsupported_period_type_instant(self):
        # A balance-sheet (instant) fact has no period_start (ΔNWC-like) → refused.
        prov = SecProvenance(
            cik="320193", accession_number="acc-inst", form="10-Q", filed=_Q1_END,
            period_end=_Q1_END, concept="AssetsCurrent", unit="USD",
            source_evidence_id="x", source_sha256="0" * 64, taxonomy="us-gaap",
        )
        inst = FilingFactObservation(provenance=prov, value=1.0,
                                     availability=datetime(2023, 12, 30, tzinfo=_UTC))
        r = normalize_quarters([inst] + _four())
        assert r.quarters == () and any("UNSUPPORTED_PERIOD_TYPE" in x for x in r.refusals)

    def test_future_filing(self):
        now = datetime(2024, 1, 1, tzinfo=_UTC)
        obs = _four()
        obs[3] = _obs(460.0, _FY_START, _FY_END, form="10-K",
                      avail=datetime(2024, 12, 1, tzinfo=_UTC))
        r = normalize_quarters(obs, now=now)
        assert r.quarters == () and any("FUTURE_FILING" in x for x in r.refusals)


class TestDedupeAndAmendment:
    def test_duplicate_accession_deduped(self):
        base = _four()
        dup = _obs(100.0, _FY_START, _Q1_END, acc=base[0].provenance.accession_number)
        r = normalize_quarters(base + [dup])
        assert r.refusals == ()
        assert {q.fiscal_quarter: q.value for q in r.quarters}[1] == 100.0

    def test_amendment_preferred(self):
        base = _four()
        original = base[0]
        amended = _obs(105.0, _FY_START, _Q1_END, form="10-Q/A",
                       acc="0000320193-24-amend",
                       avail=datetime(2024, 4, 1, tzinfo=_UTC))
        r = normalize_quarters([amended, original] + base[1:])
        assert r.refusals == ()
        assert {q.fiscal_quarter: q.value for q in r.quarters}[1] == 105.0

    def test_ambiguous_conflict_refused(self):
        base = _four()
        conflict = _obs(111.0, _FY_START, _Q1_END, acc="0000320193-24-conflict")
        r = normalize_quarters(base + [conflict])
        assert r.quarters == () and any("AMBIGUOUS_PERIOD" in x for x in r.refusals)
