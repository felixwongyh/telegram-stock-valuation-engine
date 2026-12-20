"""T179 — fail-closed TTM balance-sheet target-date contract.

Covers the target-date resolver, the fail-closed balance-sheet reconciliation guard,
and the preserved five-day SEC/provider period-matching policy. Read-only on the
existing reconciliation semantics (T174/T176 untouched).
"""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace

import pytest

import analysis.evidence_context_builder as ecb
from analysis.evidence_context_builder import (
    reconcile_balance_sheet_for_context,
    resolve_ttm_target_date,
)
from analysis.metric_reconciliation import (
    CanonicalMetric,
    MetricObservation,
    select_annual_observation,
)


# ---------------------------------------------------------------------------
# Valid target dates
# ---------------------------------------------------------------------------
class TestValidTargetDates:
    def test_ttm_label_resolves(self):
        assert resolve_ttm_target_date("TTM(2026-09-30)") == date(2026, 9, 30)

    def test_iso_date_string_resolves(self):
        assert resolve_ttm_target_date("2026-09-30") == date(2026, 9, 30)

    def test_date_object_passthrough(self):
        assert resolve_ttm_target_date(date(2026, 9, 30)) == date(2026, 9, 30)

    def test_non_calendar_fiscal_end_preserved(self):
        # Apple's actual fiscal year end (last Saturday) must survive unchanged.
        assert resolve_ttm_target_date("TTM(2026-09-26)") == date(2026, 9, 26)


# ---------------------------------------------------------------------------
# Invalid target dates
# ---------------------------------------------------------------------------
class TestInvalidTargetDates:
    @pytest.mark.parametrize("value", [None, "", "   "])
    def test_none_and_empty_rejected(self, value):
        assert resolve_ttm_target_date(value) is None

    @pytest.mark.parametrize(
        "value",
        ["TTM()", "TTM(2026-09)", "TTM(2026-9-30)", "TTM(2026-09-30", "TTM2026-09-30"],
    )
    def test_incomplete_or_malformed_ttm_rejected(self, value):
        assert resolve_ttm_target_date(value) is None

    @pytest.mark.parametrize(
        "value", ["TTM(2026-13-01)", "TTM(2026-02-30)", "2026-02-30", "2026-00-10"]
    )
    def test_impossible_calendar_date_rejected(self, value):
        assert resolve_ttm_target_date(value) is None

    @pytest.mark.parametrize(
        "value",
        ["as of 2026-09-30", "TTM(2026-09-30) extra", "x2026-09-30", "TTM(approx from 2026-09-30)"],
    )
    def test_arbitrary_text_containing_date_rejected(self, value):
        # A date substring is never sufficient; only the exact supported form.
        assert resolve_ttm_target_date(value) is None

    @pytest.mark.parametrize("value", [123, 20260930, object()])
    def test_non_string_rejected(self, value):
        assert resolve_ttm_target_date(value) is None


# ---------------------------------------------------------------------------
# Fail-closed balance-sheet reconciliation
# ---------------------------------------------------------------------------
def _data(period_end, *, cik="0000320193", cash=1_000_000_000.0, debt=5_000_000_000.0):
    market = SimpleNamespace(cash_and_equivalents=cash, total_debt=debt)
    ttm = SimpleNamespace(period_end=period_end, currency="USD")
    return SimpleNamespace(market=market, ttm=ttm, cik=cik)


def _context():
    return SimpleNamespace(facts={})


def _has_unresolved(report) -> bool:
    return any("TTM_TARGET_DATE_UNRESOLVED" in str(r.detail) for r in report.reconciliations)


class TestFailClosedReconciliation:
    @pytest.mark.parametrize("period_end", [None, "", "TTM()", "TTM(2026-13-01)", "as of 2026-09-30"])
    def test_unresolved_target_refuses(self, period_end):
        report = reconcile_balance_sheet_for_context(_data(period_end), _context())
        assert report.ok is False
        assert _has_unresolved(report)

    def test_missing_ttm_refuses(self):
        data = SimpleNamespace(market=SimpleNamespace(cash_and_equivalents=1.0, total_debt=2.0), cik="1")
        report = reconcile_balance_sheet_for_context(data, _context())
        assert report.ok is False
        assert _has_unresolved(report)

    def test_debt_selection_not_called_when_unresolved(self, monkeypatch):
        def _boom(*_a, **_k):
            raise AssertionError("debt selection must not be called with an unresolved target date")

        monkeypatch.setattr(ecb, "select_mutually_exclusive_debt", _boom)
        report = reconcile_balance_sheet_for_context(_data("TTM()"), _context())
        assert report.ok is False
        assert _has_unresolved(report)

    def test_resolvable_target_reaches_reconciliation(self, monkeypatch):
        captured = []
        real = ecb.select_balance_sheet_snapshot

        def _spy(observations, *, target_period=None, **kwargs):
            captured.append(target_period)
            return real(observations, target_period=target_period, **kwargs)

        monkeypatch.setattr(ecb, "select_balance_sheet_snapshot", _spy)
        report = reconcile_balance_sheet_for_context(_data("TTM(2026-09-30)"), _context())
        # T183: the snapshot boundary runs before debt selection; a resolvable
        # target date must reach it with the resolved date.
        assert captured == [date(2026, 9, 30)]
        assert not _has_unresolved(report)


# ---------------------------------------------------------------------------
# Preserved five-day SEC/provider period-matching policy (not widened/removed)
# ---------------------------------------------------------------------------
class TestFiveDaySlackPreserved:
    def _annual_obs(self, period_end: date) -> MetricObservation:
        return MetricObservation(
            metric=CanonicalMetric.REVENUE,
            value=1.0,
            concept="Revenues",
            period_type="annual",
            period_end=period_end,
            fiscal_year=period_end.year,
            currency="USD",
            unit="USD",
            cik="0000320193",
        )

    def test_within_five_days_matches(self):
        obs = self._annual_obs(date(2026, 9, 26))  # SEC fiscal end
        picked = select_annual_observation(
            [obs], CanonicalMetric.REVENUE, period_end=date(2026, 9, 30)  # provider calendar end
        )
        assert picked is not None

    def test_beyond_five_days_does_not_match(self):
        obs = self._annual_obs(date(2026, 9, 26))
        picked = select_annual_observation(
            [obs], CanonicalMetric.REVENUE, period_end=date(2026, 9, 20)  # 6 days
        )
        assert picked is None
