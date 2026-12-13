"""Yahoo revenue-field mapping regressions.

Yahoo's fundamentals timeseries returns ``annualOperatingRevenue`` /
``quarterlyOperatingRevenue`` for the sampled US equities; ``TotalRevenue`` is
empty. The provider must consume the equivalent field without mixing annual and
quarterly rows or double-counting when both names are present.
"""

from __future__ import annotations

from data.providers import YahooFinanceProvider


def _rows(*pairs):
    return [{"period_end": p, "value": v} for p, v in pairs]


def test_annual_operating_revenue_is_used_when_total_revenue_empty():
    ts = {
        "annualTotalRevenue": [],
        "annualOperatingRevenue": _rows(("2025-09-30", 100.0), ("2024-09-30", 90.0)),
    }
    stmts = YahooFinanceProvider._build_statements(
        ts, "annual", "annual", "USD", shares_latest=10.0, shares_series=[]
    )
    assert [s.revenue for s in stmts] == [100.0, 90.0]


def test_quarterly_operating_revenue_is_used_and_ttm_sums_four_quarters():
    from data.normalizer import FinancialNormalizer

    ts = {
        "quarterlyTotalRevenue": [],
        "quarterlyOperatingRevenue": _rows(
            ("2026-09-30", 40.0),
            ("2026-06-30", 30.0),
            ("2026-03-31", 20.0),
            ("2025-12-31", 10.0),
        ),
    }
    stmts = YahooFinanceProvider._build_statements(
        ts, "quarterly", "quarterly", "USD", shares_latest=10.0, shares_series=[]
    )
    ttm = FinancialNormalizer.compute_ttm_from_quarters(stmts)
    assert ttm is not None
    assert ttm.revenue == 100.0


def test_total_revenue_wins_without_double_counting():
    ts = {
        "annualTotalRevenue": _rows(("2025-09-30", 100.0)),
        "annualOperatingRevenue": _rows(("2025-09-30", 999.0), ("2024-09-30", 90.0)),
    }
    stmts = YahooFinanceProvider._build_statements(
        ts, "annual", "annual", "USD", shares_latest=10.0, shares_series=[]
    )
    by_period = {s.period_end: s.revenue for s in stmts}
    assert by_period == {"2025-09-30": 100.0, "2024-09-30": 90.0}


def test_annual_and_quarterly_revenue_are_not_mixed():
    ts = {
        "annualOperatingRevenue": _rows(("2025-09-30", 400.0)),
        "quarterlyOperatingRevenue": _rows(("2026-09-30", 40.0)),
    }
    annual = YahooFinanceProvider._build_statements(
        ts, "annual", "annual", "USD", shares_latest=10.0, shares_series=[]
    )
    quarterly = YahooFinanceProvider._build_statements(
        ts, "quarterly", "quarterly", "USD", shares_latest=10.0, shares_series=[]
    )
    assert [s.revenue for s in annual] == [400.0]
    assert [s.revenue for s in quarterly] == [40.0]


def test_missing_revenue_stays_none_and_is_not_fabricated():
    ts = {"annualTotalRevenue": [], "annualOperatingRevenue": []}
    stmts = YahooFinanceProvider._build_statements(
        ts, "annual", "annual", "USD", shares_latest=10.0, shares_series=[]
    )
    assert stmts == []
