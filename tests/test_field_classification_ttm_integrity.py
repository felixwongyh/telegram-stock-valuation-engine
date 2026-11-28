"""Closed-world field classification, and the TTM integrity checks.

The two defects this module family exists to prevent are real and quantified:

* a share count summed over four quarters (7.43B -> 29.7B);
* TTM free cash flow mistaken for a balance by a substring test (59.96B ->
  18.63B).

The tests below pin the *classification rule*, not just those two fields, so a
future field cannot slip through unclassified and be summed by default.
"""

from __future__ import annotations

import pytest

from data.field_classification import (
    TemporalType,
    assert_classification_coverage,
    classify,
    may_participate,
    summarise,
    ttm_method,
)
from data.shadow_snapshot import VENDOR_FIELD_MAP, build_ttm_from_quarters
from data.ttm_integrity import check_fiscal_year_end_change, check_window


# =========================================================== classification

def test_flows_are_summed():
    for f in ("revenue", "net_income", "free_cash_flow", "capex",
              "operating_cash_flow", "ebit", "ebitda", "income_tax"):
        assert classify(f) is TemporalType.FLOW, f
        assert ttm_method(f) == "SUM_4Q", f


def test_stocks_take_latest_balance():
    for f in ("cash", "total_debt", "stockholders_equity",
              "shares_outstanding", "total_assets", "total_liabilities"):
        assert classify(f) is TemporalType.STOCK, f
        assert ttm_method(f) == "LATEST_QUARTER_BALANCE", f


def test_unknown_field_is_unclassified_and_refused():
    """The core rule: an unstated field is refused, never guessed."""
    for name in ("SomethingNew", "quarterlyWhatever", "", None,
                 "adjustedEBITDAR", "pro_forma_revenue"):
        assert classify(name) is TemporalType.UNCLASSIFIED, repr(name)
        assert ttm_method(name) is None, repr(name)
        assert may_participate(name) is False, repr(name)


def test_no_substring_guessing_remains():
    """FreeCashFlow is a FLOW even though it contains 'cash'.

    This is the exact failure that collapsed MSFT TTM FCF to one quarter. If a
    substring heuristic ever returns, this goes red.
    """
    assert classify("free_cash_flow") is TemporalType.FLOW
    assert classify("operating_cash_flow") is TemporalType.FLOW
    # and a name that merely *looks* like a flow is still refused
    assert classify("cash_adjusted_flow") is TemporalType.UNCLASSIFIED


def test_ratio_and_point_in_time_are_not_summed():
    assert classify("gross_margin") is TemporalType.RATIO
    assert classify("beta") is TemporalType.POINT_IN_TIME
    assert may_participate("gross_margin") is False
    assert may_participate("beta") is False


def test_per_share_only_sums_when_declared():
    assert classify("eps") is TemporalType.PER_SHARE
    assert ttm_method("eps") == "SUM_4Q_EPS"


def test_coverage_reports_every_unclassified_name():
    names = ["revenue", "cash", "mystery_a", "mystery_b", "revenue"]
    assert assert_classification_coverage(names) == ["mystery_a", "mystery_b"]


def test_every_vendor_field_is_classified():
    """A vendor field the classification does not know is a latent silent bug."""
    unknown = assert_classification_coverage(VENDOR_FIELD_MAP.values())
    assert unknown == [], f"vendor maps to unclassified fields: {unknown}"


def test_summarise_groups_by_type():
    s = summarise(["revenue", "cash", "eps", "who_knows"])
    assert s["FLOW"][0] == 1
    assert s["STOCK"][0] == 1
    assert s["PER_SHARE"][0] == 1
    assert s["UNCLASSIFIED"][1] == ["who_knows"]


# ==================================================== closed-world TTM build

def _rows(values, *, start_month=1, months=None):
    months = months or [1, 4, 7, 10]
    return [{"period_end": f"2026-{m:02d}-30", "value": v}
            for m, v in zip(months, values)]


def test_unknown_vendor_field_is_refused_not_summed():
    ts = {"quarterlyTotalRevenue": _rows([100, 100, 100, 100]),
          "quarterlyBrandNewMetric": _rows([7, 7, 7, 7])}
    refused = []
    out = build_ttm_from_quarters(ts, "2026-10-30", refused=refused)
    assert "TotalRevenue" in out
    assert "BrandNewMetric" not in out, "unclassified field was summed"
    assert refused == ["BrandNewMetric"]


def test_stock_is_not_quadrupled_in_a_real_build():
    ts = {"quarterlyOrdinarySharesNumber": _rows([7432, 7430, 7429, 7427])}
    out = build_ttm_from_quarters(ts, "2026-10-30")
    agg = out["OrdinarySharesNumber"]
    assert agg["basis"] == "LATEST_QUARTER_BALANCE"
    assert agg["value"] == 7427, "share count must be the latest balance"
    assert agg["temporal_type"] == "STOCK"


def test_flow_is_summed_in_a_real_build():
    ts = {"quarterlyFreeCashFlow": _rows([10, 20, 30, 40])}
    out = build_ttm_from_quarters(ts, "2026-10-30")
    agg = out["FreeCashFlow"]
    assert agg["basis"] == "SUM_4Q"
    assert agg["value"] == 100
    assert agg["temporal_type"] == "FLOW"


# ======================================================== integrity checking

def test_clean_calendar_quarter_window_is_usable():
    rows = [{"period_end": d, "value": 1.0} for d in
            ("2025-12-31", "2026-03-31", "2026-06-30", "2026-09-30")]
    r = check_window("revenue", rows)
    assert r.usable
    assert not r.errors


def test_duplicate_period_is_an_error():
    rows = [{"period_end": d, "value": 1.0} for d in
            ("2026-03-31", "2026-06-30", "2026-06-30", "2026-09-30")]
    r = check_window("revenue", rows)
    assert not r.usable
    assert any(f.code == "DUPLICATE_PERIOD" for f in r.errors)


def test_missing_quarter_is_an_error():
    """Two quarters six months apart means one is absent."""
    rows = [{"period_end": d, "value": 1.0} for d in
            ("2025-09-30", "2026-03-31", "2026-06-30", "2026-09-30")]
    r = check_window("revenue", rows)
    assert not r.usable
    assert any(f.code in ("MISSING_QUARTER", "QUARTER_TOO_SHORT")
               for f in r.errors)


def test_insufficient_quarters_is_an_error():
    rows = [{"period_end": d, "value": 1.0} for d in
            ("2026-06-30", "2026-09-30")]
    r = check_window("revenue", rows)
    assert not r.usable
    assert any(f.code == "INSUFFICIENT_QUARTERS" for f in r.errors)


def test_52_53_week_calendar_is_recorded_but_not_an_error():
    """AMD's real fiscal calendar: ends on the last Saturday of December."""
    rows = [{"period_end": d, "value": 1.0} for d in
            ("2024-12-28", "2025-03-29", "2025-06-28", "2025-09-27")]
    r = check_window("revenue", rows)
    assert r.usable, [f.as_dict() for f in r.errors]
    assert any(f.code == "OFF_CALENDAR_QUARTER_ENDS" for f in r.findings)


def test_suspected_cumulative_ytd_is_flagged():
    """YTD rows summed as quarters is the most dangerous case: each row is a
    correct filing number, so only the pattern gives it away."""
    rows = [{"period_end": d, "value": v} for d, v in
            (("2025-03-31", 10.0), ("2025-06-30", 22.0),
             ("2025-09-30", 35.0), ("2025-12-31", 48.0))]
    r = check_window("revenue", rows)
    assert any(f.code == "SUSPECT_CUMULATIVE_YTD" for f in r.warnings)


def test_fiscal_year_end_change_is_reported():
    findings = check_fiscal_year_end_change(
        ["2023-12-31", "2024-12-31", "2025-06-30", "2026-06-30"])
    assert findings
    assert findings[0].code == "FISCAL_YEAR_END_CHANGE"
    assert findings[0].severity == "warning"


def test_stable_fiscal_year_end_has_no_findings():
    assert check_fiscal_year_end_change(
        ["2023-12-31", "2024-12-31", "2025-12-31"]) == []


# ---------------------------------------------------------------------------
# TTM window selection: a hole in the series must never be summed over.
#
# AMZN, BA and BAC were frozen with 2026-06-30 missing. The old builder took the
# first four rows regardless, producing a "TTM" spanning fifteen months. Every
# flow field in it was understated, and the number looked perfectly ordinary.
# ---------------------------------------------------------------------------

def _q(period_end, revenue, operating_income=None):
    from data.models import FinancialStatement
    return FinancialStatement(period_end=period_end, period_type="quarterly",
                              revenue=revenue, operating_income=operating_income)


def _gapped_series():
    """The real AMZN/BA/BAC shape: 2026-06-30 absent, five rows in all."""
    return [
        _q("2026-09-30", 201_944.0),
        _q("2026-03-31", 181_519.0),
        _q("2025-12-31", 213_386.0),
        _q("2025-09-30", 180_169.0),
        _q("2025-06-30", 167_702.0),
    ]


def test_contiguous_window_steps_back_over_a_gap():
    from data.normalizer import FinancialNormalizer
    ttm = FinancialNormalizer.compute_ttm_from_quarters(_gapped_series())
    assert ttm is not None
    # The latest complete twelve months end at 2026-03-31, not 2026-09-30.
    assert ttm.period_end == "TTM(2026-03-31)"
    assert ttm.revenue == 181_519.0 + 213_386.0 + 180_169.0 + 167_702.0


def test_gapped_series_is_not_summed_over_the_hole():
    from data.normalizer import FinancialNormalizer
    ttm = FinancialNormalizer.compute_ttm_from_quarters(_gapped_series())
    naive = sum(s.revenue for s in _gapped_series()[:4])
    assert ttm.revenue != naive
    # The naive sum mixes four rows spanning fifteen months, so its error has no
    # fixed sign (here it overstates revenue while understating AMZN's FCF).
    assert ttm.revenue == 742_776.0


def test_contiguous_series_keeps_the_newest_window():
    from data.normalizer import FinancialNormalizer
    q = [_q("2026-09-30", 10.0), _q("2026-06-30", 10.0),
         _q("2026-03-31", 10.0), _q("2025-12-31", 10.0)]
    ttm = FinancialNormalizer.compute_ttm_from_quarters(q)
    assert ttm.period_end == "TTM(2026-09-30)"
    assert ttm.revenue == 40.0


def test_no_contiguous_four_quarters_yields_no_ttm():
    from data.normalizer import FinancialNormalizer
    q = [_q("2026-09-30", 1.0), _q("2026-03-31", 1.0), _q("2025-09-30", 1.0)]
    assert FinancialNormalizer.compute_ttm_from_quarters(q) is None


def test_duplicate_periods_are_not_a_window():
    from data.normalizer import FinancialNormalizer
    q = [_q("2026-09-30", 1.0) for _ in range(4)]
    assert FinancialNormalizer.compute_ttm_from_quarters(q) is None


def test_53_week_calendar_still_forms_a_window():
    """84-99 day spacing absorbs 52/53-week fiscal calendars."""
    from data.normalizer import FinancialNormalizer
    q = [_q("2026-08-29", 10.0), _q("2026-05-30", 10.0),
         _q("2026-02-28", 10.0), _q("2025-11-29", 10.0)]
    ttm = FinancialNormalizer.compute_ttm_from_quarters(q)
    assert ttm is not None and ttm.revenue == 40.0


def test_carried_ttm_over_a_gap_is_rebuilt_and_says_so():
    """A cached TTM computed by an older build must not be trusted blindly."""
    from data.models import FinancialData, FinancialStatement
    from data.normalizer import FinancialNormalizer

    stale = FinancialStatement(period_end="TTM(2026-09-30)", period_type="ttm",
                               revenue=777_018.0)
    data = FinancialData(ticker="AMZN", ttm=stale,
                         quarterly_income=_gapped_series(),
                         annual_income=[])
    out = FinancialNormalizer.ensure_ttm(data)
    assert out.ttm.period_end == "TTM(2026-03-31)"
    assert out.ttm.revenue != 777_018.0
    assert any("TTM recomputed" in n for n in out.notes)


def test_carried_ttm_on_a_contiguous_series_is_left_alone():
    """The 47 companies without a hole must not have their TTM rewritten."""
    from data.models import FinancialData, FinancialStatement
    from data.normalizer import FinancialNormalizer

    q = [_q("2026-09-30", 10.0), _q("2026-06-30", 10.0),
         _q("2026-03-31", 10.0), _q("2025-12-31", 10.0)]
    kept = FinancialStatement(period_end="TTM(2026-09-30)", period_type="ttm",
                              revenue=40.0)
    kept.marker = "original-object"
    data = FinancialData(ticker="MSFT", ttm=kept, quarterly_income=q,
                         annual_income=[])
    out = FinancialNormalizer.ensure_ttm(data)
    assert out.ttm is kept
    assert getattr(out.ttm, "marker", None) == "original-object"
    assert not any("TTM recomputed" in n for n in out.notes)


def test_rebuilt_bank_ttm_has_its_fields_suppressed_again():
    """A rebuilt bank TTM brings operating_income back; it must be suppressed."""
    from data.models import FinancialData, FinancialStatement
    from data.normalizer import FinancialNormalizer

    stale = FinancialStatement(period_end="TTM(2026-09-30)", period_type="ttm",
                               revenue=120_450.0)
    data = FinancialData(ticker="BAC", ttm=stale,
                         quarterly_income=_gapped_series(), annual_income=[])
    out = FinancialNormalizer.ensure_ttm(data)
    assert out.ttm.period_end == "TTM(2026-03-31)"
    assert out.ttm.operating_income is None
    assert out.ttm.ebit is None
    assert out.ttm.ebitda is None
    prov = out.ttm.field_provenance["operating_income"]
    assert prov.availability.value == "not_applicable"


# ---------------------------------------------------------------------------
# A synthetic company that *would* solve must not solve on a broken TTM.
# The point is the whole chain: quarters -> TTM -> gate -> DCF -> status.
# ---------------------------------------------------------------------------

def _healthy_quarters():
    """Four consecutive quarters of a company that ought to be solvable."""
    from data.models import FinancialStatement
    spec = (("2026-09-30", 120.0), ("2026-06-30", 115.0),
            ("2026-03-31", 110.0), ("2025-12-31", 105.0))
    return [FinancialStatement(period_end=pe, period_type="quarterly",
                               revenue=rev, operating_income=rev * 0.30,
                               free_cash_flow=rev * 0.20,
                               net_income=rev * 0.18,
                               shares_outstanding=1.0e9)
            for pe, rev in spec]


def _drop_june(quarters):
    return [q for q in quarters if q.period_end != "2026-06-30"]


def test_healthy_synthetic_company_builds_a_solved_shaped_ttm():
    """Control case: nothing is blocked, so the contamination test is meaningful."""
    from data.models import FinancialData
    from data.normalizer import FinancialNormalizer

    data = FinancialData(ticker="SYNTH", quarterly_income=_healthy_quarters())
    out = FinancialNormalizer.ensure_ttm(data)
    assert out.ttm is not None
    assert out.ttm.period_end == "TTM(2026-09-30)"
    assert out.ttm.revenue == 120.0 + 115.0 + 110.0 + 105.0


def test_dropping_one_quarter_blocks_the_window():
    """The same company, one quarter deleted: the window is not usable."""
    from data.ttm_integrity import check_window

    q = _drop_june(_healthy_quarters())
    rows = [{"period_end": s.period_end, "value": s.revenue} for s in q]
    rep = check_window("revenue", rows)
    assert not rep.usable, "a three-quarter window must not pass as a year"
    # Three rows for a four-quarter window is reported as insufficient count;
    # a series with four-plus rows but a hole is reported as a missing quarter.
    assert any(f.code in ("INSUFFICIENT_QUARTERS", "MISSING_QUARTER")
               for f in rep.errors)


def _five_quarters_with_a_hole():
    """Five rows, one gap: the exact AMZN/BA/BAC shape.

    Kept separate from the four-row helper because dropping a quarter there
    leaves only three rows, which fails on count rather than on contiguity.
    """
    from data.models import FinancialStatement
    spec = (("2026-09-30", 120.0), ("2026-03-31", 110.0),
            ("2025-12-31", 105.0), ("2025-09-30", 100.0), ("2025-06-30", 95.0))
    return [FinancialStatement(period_end=pe, period_type="quarterly",
                               revenue=rev, operating_income=rev * 0.30,
                               free_cash_flow=rev * 0.20,
                               shares_outstanding=1.0e9)
            for pe, rev in spec]


def test_a_hole_shifts_the_window_back_instead_of_summing_across_it():
    """Five rows with one gap: build the last complete year, not four stray rows."""
    from data.models import FinancialData
    from data.normalizer import FinancialNormalizer

    data = FinancialData(ticker="SYNTH",
                         quarterly_income=_five_quarters_with_a_hole())
    out = FinancialNormalizer.ensure_ttm(data)
    assert out.ttm is not None
    # 2026-06-30 is absent, so the newest complete year ends a quarter earlier.
    assert out.ttm.period_end == "TTM(2026-03-31)"
    assert out.ttm.revenue == 110.0 + 105.0 + 100.0 + 95.0
    # The naive first-four sum would have included the orphaned 2026-09-30 row.
    assert out.ttm.revenue != 120.0 + 110.0 + 105.0 + 100.0



def test_annual_fallback_is_not_wrongly_refused_when_quarters_are_gapped():
    """A legal annual stand-in must still be reachable after a failed quarter sum."""
    from data.models import FinancialData, FinancialStatement
    from data.normalizer import FinancialNormalizer

    annual = FinancialStatement(period_end="2025-12-31", period_type="annual",
                                revenue=430.0, operating_income=129.0,
                                shares_outstanding=1.0e9, free_cash_flow=86.0)
    data = FinancialData(ticker="SYNTH",
                         quarterly_income=_drop_june(_healthy_quarters()),
                         annual_income=[annual])
    out = FinancialNormalizer.ensure_ttm(data)
    assert out.ttm is not None
    assert out.ttm.period_end == "TTM(approx from 2025-12-31)"
    assert out.ttm.revenue == 430.0
    # An annual stand-in is not a measurement and must say so downstream.
    prov = out.ttm.field_provenance["revenue"]
    assert prov.origin_type.value == "estimated"
    assert prov.derivation_method == "TTM_FROM_LATEST_ANNUAL"


def test_unverifiable_carried_ttm_is_flagged_not_trusted():
    """A cached TTM with no contiguous window to check against is flagged."""
    from data.models import FinancialData, FinancialStatement
    from data.normalizer import FinancialNormalizer

    stale = FinancialStatement(period_end="TTM(2026-09-30)", period_type="ttm",
                               revenue=999.0)
    data = FinancialData(ticker="SYNTH", ttm=stale,
                         quarterly_income=_drop_june(_healthy_quarters()))
    out = FinancialNormalizer.ensure_ttm(data)
    assert any("TTM NOT VERIFIED" in n for n in out.notes)


def test_dcf_refuses_to_solve_without_a_ttm():
    """The gate that stops a broken TTM from reaching the solver."""
    from data.models import FinancialData, MarketData
    from models.dcf import DCFModel

    class _P:
        is_financial_institution = False
        is_reit = False

    data = FinancialData(ticker="SYNTH", ttm=None,
                         market=MarketData(current_price=100.0))
    ok, reasons = DCFModel().applicability_check(data, _P())
    assert ok is False
    assert any("No TTM" in r for r in reasons)


def test_gapped_ttm_never_reaches_solved_status():
    """End-to-end: no TTM in => not SOLVED out."""
    from data.models import FinancialData
    from data.normalizer import FinancialNormalizer
    from benchmark.report import SOLVED, build_entry

    data = FinancialData(ticker="SYNTH",
                         quarterly_income=_drop_june(_healthy_quarters()))
    out = FinancialNormalizer.ensure_ttm(data)
    facts = {"ticker": "SYNTH", "rd_status": None,
             "rd_routed_out": False, "expected_route": "FCF_DCF"}
    if out.ttm is None:
        # The pipeline records this as a data error, never a solve.
        facts["fetch_error"] = "no TTM could be constructed"
    entry = build_entry("SYNTH", facts)
    assert entry.final_status != SOLVED


# --------------------------------------------------------------------------
# Diagnostic completeness: every TTM outcome must be explainable
# --------------------------------------------------------------------------
# A BLOCKED field with no note is a dead end for a reader: the number is
# missing or wrong and nothing says why. These tests pin the rule that *every*
# path through ensure_ttm leaves a note, so "no TTM" and "understated TTM" can
# never again be silent.

def _annual(period_end="2024-12-31", revenue=400.0):
    from data.models import FinancialStatement
    return FinancialStatement(
        period_end=period_end, period_type="annual", revenue=revenue,
        operating_income=revenue * 0.3, shares_outstanding=1e9)


def _note_paths():
    """One case per branch of ensure_ttm, as (name, kwargs, expect_ttm)."""
    return [
        ("empty", dict(quarterly_income=[]), False),
        ("one_quarter", dict(quarterly_income=_healthy_quarters()[:1]), False),
        ("three_quarters", dict(quarterly_income=_healthy_quarters()[:3]), False),
        ("three_plus_annual", dict(quarterly_income=_healthy_quarters()[:3],
                                   annual_income=[_annual()]), True),
        ("four_contiguous", dict(quarterly_income=_healthy_quarters()), True),
        ("gapped_five", dict(quarterly_income=_five_quarters_with_a_hole()), True),
        ("carried_unverifiable", dict(
            ttm=_carried_ttm("TTM(X)"),
            quarterly_income=_five_quarters_with_a_hole()), True),
    ]


def _carried_ttm(period_end):
    from data.models import FinancialStatement
    return FinancialStatement(period_end=period_end, period_type="ttm",
                              revenue=1.0)


def test_every_no_ttm_path_explains_itself():
    """No branch may leave ttm=None without saying why."""
    from data.models import FinancialData
    from data.normalizer import FinancialNormalizer

    silent = []
    for name, kw, expect_ttm in _note_paths():
        if expect_ttm:
            continue
        out = FinancialNormalizer.ensure_ttm(FinancialData(ticker="T", **kw))
        assert out.ttm is None, f"{name}: expected no TTM"
        if not out.notes:
            silent.append(name)
    assert not silent, f"these branches produced no TTM with no explanation: {silent}"


def test_every_ttm_path_explains_itself():
    """A TTM that is present must carry a note saying how it was obtained."""
    from data.models import FinancialData
    from data.normalizer import FinancialNormalizer

    silent = []
    for name, kw, expect_ttm in _note_paths():
        if not expect_ttm:
            continue
        out = FinancialNormalizer.ensure_ttm(FinancialData(ticker="T", **kw))
        assert out.ttm is not None, f"{name}: expected a TTM"
        if not out.notes:
            silent.append(name)
    assert not silent, f"these branches built a TTM with no explanation: {silent}"


def test_empty_company_says_no_data_rather_than_nothing():
    from data.models import FinancialData
    from data.normalizer import FinancialNormalizer

    out = FinancialNormalizer.ensure_ttm(FinancialData(ticker="T",
                                                       quarterly_income=[]))
    assert out.ttm is None
    assert any("no quarterly and no annual" in n for n in out.notes)


def test_too_few_quarters_names_the_count():
    from data.models import FinancialData
    from data.normalizer import FinancialNormalizer

    out = FinancialNormalizer.ensure_ttm(
        FinancialData(ticker="T", quarterly_income=_healthy_quarters()[:2]))
    assert out.ttm is None
    assert any("only 2 quarterly period" in n for n in out.notes)


def test_stepped_back_window_names_the_quarters_it_dropped():
    """The reader must see *which* filing was excluded, not just that one was."""
    from data.models import FinancialData
    from data.normalizer import FinancialNormalizer

    out = FinancialNormalizer.ensure_ttm(
        FinancialData(ticker="T", quarterly_income=_five_quarters_with_a_hole()))
    assert out.ttm is not None
    joined = " ".join(out.notes)
    assert "were not used" in joined
    # _five_quarters_with_a_hole has 2026-09-30 isolated by the missing 06-30.
    assert "2026-09-30" in joined


def test_understated_ttm_names_the_fields_that_were_short_summed():
    """A quarter with a missing value is skipped, so that field is a 3-quarter
    sum wearing a 12-month label. It must be named, not merely stamped."""
    from data.models import FinancialData, FinancialStatement
    from data.normalizer import FinancialNormalizer

    quarters = [
        _q("2026-09-30", 120.0),
        FinancialStatement(period_end="2026-06-30", period_type="quarterly",
                           revenue=None, shares_outstanding=1e9),
        _q("2026-03-31", 110.0),
        _q("2025-12-31", 105.0),
    ]
    out = FinancialNormalizer.ensure_ttm(FinancialData(ticker="T",
                                                       quarterly_income=quarters))
    assert out.ttm is not None
    # 335, not 450: the missing quarter is skipped, not imputed.
    assert out.ttm.revenue == 335.0
    joined = " ".join(out.notes)
    assert "understated" in joined
    assert "revenue" in joined


def test_understated_field_is_stamped_imputed():
    """The note and the provenance stamp must agree, not diverge."""
    from data.models import FinancialData, FinancialStatement
    from data.normalizer import FinancialNormalizer
    from data.provenance import DataOriginType

    quarters = [
        _q("2026-09-30", 120.0),
        FinancialStatement(period_end="2026-06-30", period_type="quarterly",
                           revenue=None, shares_outstanding=1e9),
        _q("2026-03-31", 110.0),
        _q("2025-12-31", 105.0),
    ]
    out = FinancialNormalizer.ensure_ttm(FinancialData(ticker="T",
                                                       quarterly_income=quarters))
    prov = out.ttm.field_provenance["revenue"]
    assert prov.origin_type is DataOriginType.IMPUTED


def test_rebuilt_carried_ttm_names_the_dropped_quarter_too():
    """The carried-TTM rebuild path must name the excluded filing, same as the
    fresh-build path -- otherwise the two paths explain themselves differently."""
    from data.models import FinancialData, FinancialStatement
    from data.normalizer import FinancialNormalizer

    carried = FinancialStatement(period_end="TTM(2026-09-30)",
                                 period_type="ttm", revenue=1.0)
    out = FinancialNormalizer.ensure_ttm(
        FinancialData(ticker="T", ttm=carried,
                      quarterly_income=_five_quarters_with_a_hole()))
    joined = " ".join(out.notes)
    assert "TTM recomputed" in joined
    assert "were not used" in joined
    assert "2026-09-30" in joined
