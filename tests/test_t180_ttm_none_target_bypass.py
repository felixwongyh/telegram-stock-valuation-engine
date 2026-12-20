"""T180 — close the missing-TTM target-date bypass in qualification-context validation.

Tests the actual entry point (``build_qualification_context``) with a real
``ValuationEvidenceContext`` built by the T18 fixture helper. A present TTM object
with a missing or unresolvable ``period_end`` must reject with
``CONTEXT_TTM_PERIOD_UNRESOLVED`` (previously the ``period_end is None`` case
skipped the check entirely). A missing TTM object is rejected by the
currency-consistency contract (``CURRENCY:TTM_CURRENCY_MISSING``).
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from analysis.evidence_context_builder import (
    build_qualification_context,
    reconcile_balance_sheet_for_context,
    resolve_ttm_target_date,
)
from tests.audit import test_t18_a04_valuation_qualification as t18


def _reasons(result) -> tuple:
    return tuple(getattr(result, "reasons", ()) or ())


def _build_with_period_end(period_end):
    """Set the TTM period_end, build a matching context, then run the entry point."""
    data = t18._model_data()
    data.ttm.period_end = period_end
    ctx = t18._context(data=data)
    return build_qualification_context(data, cutoff=t18.CUTOFF, qualification_context=ctx)


# ---------------------------------------------------------------------------
# Valid target dates continue to resolve (ISO and TTM-label forms)
# ---------------------------------------------------------------------------
class TestValidTargetsResolve:
    def test_valid_iso_date_resolves(self):
        result = _build_with_period_end(t18.PERIOD_END.isoformat())
        assert result.status == "QUALIFIED", _reasons(result)

    def test_valid_ttm_label_resolves(self):
        result = _build_with_period_end(f"TTM({t18.PERIOD_END.isoformat()})")
        assert result.status == "QUALIFIED", _reasons(result)


# ---------------------------------------------------------------------------
# Missing / unresolved target date must refuse (the T180 bypass)
# ---------------------------------------------------------------------------
class TestUnresolvedTargetRefuses:
    @pytest.mark.parametrize(
        "period_end",
        [None, "", "TTM()", "TTM(2026-13-01)", "TTM(2026-02-30)", "as of 2026-09-30", "TTM(2026-09)"],
    )
    def test_unresolved_period_end_refuses(self, period_end):
        result = _build_with_period_end(period_end)
        assert result.status == "REJECTED"
        assert "CONTEXT_TTM_PERIOD_UNRESOLVED" in _reasons(result)
        assert result.status != "QUALIFIED"

    def test_period_end_none_is_not_skipped(self):
        # The exact T180 bypass: ttm exists but period_end is None.
        result = _build_with_period_end(None)
        assert "CONTEXT_TTM_PERIOD_UNRESOLVED" in _reasons(result)


# ---------------------------------------------------------------------------
# Resolved but a different period still refuses (fail closed)
# ---------------------------------------------------------------------------
class TestResolvedButDifferentPeriod:
    def test_resolved_but_different_period_refuses(self):
        # A valid date that disagrees with the share/context period must refuse;
        # the exact diagnostic is a period rejection (share or TTM), never QUALIFIED.
        result = _build_with_period_end("2020-01-31")
        assert result.status == "REJECTED"
        assert result.status != "QUALIFIED"
        assert set(_reasons(result)) & {"SHARE_PERIOD_MISMATCH", "CONTEXT_TTM_PERIOD_MISMATCH"}


# ---------------------------------------------------------------------------
# Missing TTM object — fail closed per the currency-consistency contract
# ---------------------------------------------------------------------------
class TestMissingTtmObject:
    def test_missing_ttm_object_refuses(self):
        data = t18._model_data()
        ctx = t18._context(data=data)
        data.ttm = None
        result = build_qualification_context(data, cutoff=t18.CUTOFF, qualification_context=ctx)
        assert result.status == "REJECTED"
        assert any("TTM_CURRENCY_MISSING" in r for r in _reasons(result))
        assert result.status != "QUALIFIED"


# ---------------------------------------------------------------------------
# Resolver contract (valid label resolves; malformed does not)
# ---------------------------------------------------------------------------
class TestResolverContract:
    def test_label_resolves_to_date(self):
        assert resolve_ttm_target_date(f"TTM({t18.PERIOD_END.isoformat()})") == t18.PERIOD_END

    def test_malformed_label_does_not_resolve(self):
        assert resolve_ttm_target_date("TTM()") is None


# ---------------------------------------------------------------------------
# T179 balance-sheet reconciler guard remains intact
# ---------------------------------------------------------------------------
class TestT179ReconcilerGuardIntact:
    def test_reconciler_refuses_unresolved_target(self):
        data = SimpleNamespace(
            market=SimpleNamespace(cash_and_equivalents=1.0, total_debt=2.0),
            ttm=SimpleNamespace(period_end=None, currency="USD"),
            cik="0000320193",
        )
        report = reconcile_balance_sheet_for_context(data, SimpleNamespace(facts={}))
        assert report.ok is False
        assert any("TTM_TARGET_DATE_UNRESOLVED" in str(r.detail) for r in report.reconciliations)
