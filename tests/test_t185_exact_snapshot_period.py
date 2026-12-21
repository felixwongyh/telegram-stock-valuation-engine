"""T185 — exact single-period balance-sheet snapshot.

T184 confirmed one snapshot could carry multiple actual ``period_end`` values
within the ±5-day window while still passing the T183 single-accession policy.
T185 requires exactly one distinct period_end in the retained accession.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from types import SimpleNamespace

from analysis.evidence_context_builder import reconcile_balance_sheet_for_context
from analysis.metric_reconciliation import (
    CanonicalMetric,
    MetricObservation,
    MetricReconciliationStatus,
    select_balance_sheet_snapshot,
    select_mutually_exclusive_debt,
)
from data.filing_facts import (
    FilingAvailabilityPolicy,
    FilingFactObservation,
    SecProvenance,
)

TARGET = date(2026, 9, 28)
P1 = date(2026, 9, 26)
P2 = date(2026, 9, 30)
AVAIL = datetime(2026, 10, 20, tzinfo=timezone.utc)
CUTOFF = datetime(2026, 11, 1, tzinfo=timezone.utc)
CIK = "0000320193"


def _mo(metric, value, *, concept="X", accession="acc-A", cik=CIK, period_end=TARGET,
        availability=AVAIL, form="10-K", amendment_role="ORIGINAL"):
    return MetricObservation(
        metric=metric, value=value, concept=concept, period_type="balance_sheet",
        period_end=period_end, cik=cik, accession=accession, availability=availability,
        form=form, amendment_role=amendment_role,
    )


def _cash(value=100.0, **kw):
    return _mo(CanonicalMetric.CASH_AND_EQUIVALENTS, value, concept="CashAndCashEquivalentsAtCarryingValue", **kw)


def _debt(accession="acc-A", period_end=TARGET, **kw):
    return [
        _mo(CanonicalMetric.SHORT_TERM_BORROWINGS, 10.0, concept="ShortTermBorrowings", accession=accession, period_end=period_end, **kw),
        _mo(CanonicalMetric.CURRENT_PORTION_LONG_TERM_DEBT, 5.0, concept="LongTermDebtCurrent", accession=accession, period_end=period_end, **kw),
        _mo(CanonicalMetric.LONG_TERM_DEBT, 85.0, concept="LongTermDebtNoncurrent", accession=accession, period_end=period_end, **kw),
    ]


def _sel(obs, *, target=TARGET, expected_cik=CIK, cutoff=CUTOFF):
    return select_balance_sheet_snapshot(obs, target_period=target, expected_cik=expected_cik, cutoff=cutoff)


# ---------------------------------------------------------------------------
# Accepted: one accession, one actual period
# ---------------------------------------------------------------------------
class TestAccepted:
    def test_same_accession_one_period_accepted(self):
        snap = _sel([_cash(), *_debt()])
        assert snap.ok
        assert snap.accession == "acc-A"
        assert {o.period_end for o in snap.observations} == {TARGET}

    def test_exact_target_period_multiple_concepts_downstream_ok(self):
        snap = _sel([_cash(), *_debt()])
        assert snap.ok
        debt = select_mutually_exclusive_debt(snap.observations, period_end=TARGET)
        assert debt.ok is True

    def test_same_accession_duplicate_same_period_preserved(self):
        snap = _sel([_cash(100.0), _cash(100.0), *_debt()])
        assert snap.ok
        assert sum(1 for o in snap.observations if o.metric == CanonicalMetric.CASH_AND_EQUIVALENTS) == 2

    def test_outside_window_excluded(self):
        obs = [_cash(period_end=TARGET), _mo(CanonicalMetric.LONG_TERM_DEBT, 85.0, concept="LongTermDebtNoncurrent", period_end=date(2026, 1, 1))]
        snap = _sel(obs)
        assert snap.ok
        assert all(o.period_end == TARGET for o in snap.observations)


# ---------------------------------------------------------------------------
# MIXED_PERIOD: one accession, more than one actual period
# ---------------------------------------------------------------------------
class TestMixedPeriod:
    def test_same_accession_two_periods_refused(self):
        snap = _sel([_cash(period_end=P1), *_debt(period_end=P2)])
        assert not snap.ok
        assert snap.status is MetricReconciliationStatus.MIXED_PERIOD

    def test_t184_reproduction_refused(self):
        # Cash 2026-09-26, debt 2026-09-30, target 2026-09-28, same accession.
        snap = _sel([_cash(period_end=date(2026, 9, 26)), *_debt(period_end=date(2026, 9, 30))])
        assert not snap.ok
        assert snap.status is MetricReconciliationStatus.MIXED_PERIOD
        assert len(snap.candidates) == 4  # nothing dropped before the refusal

    def test_no_nearest_period_selected(self):
        # Even though P1 is closer to target than P2, no period is auto-picked.
        snap = _sel([_cash(period_end=date(2026, 9, 27)), _mo(CanonicalMetric.LONG_TERM_DEBT, 85.0, concept="LongTermDebtNoncurrent", period_end=P2)])
        assert snap.status is MetricReconciliationStatus.MIXED_PERIOD
        assert snap.observations == ()


# ---------------------------------------------------------------------------
# Cross-accession refusals still take precedence
# ---------------------------------------------------------------------------
class TestCrossAccessionPrecedence:
    def test_different_accessions_different_periods_cross_accession(self):
        snap = _sel([_cash(accession="acc-A", period_end=P1), *_debt(accession="acc-B", period_end=P2)])
        assert snap.status is MetricReconciliationStatus.CROSS_ACCESSION_AMBIGUOUS

    def test_different_accessions_same_period_cross_accession(self):
        snap = _sel([_cash(accession="acc-A", period_end=TARGET), *_debt(accession="acc-B", period_end=TARGET)])
        assert snap.status is MetricReconciliationStatus.CROSS_ACCESSION_AMBIGUOUS


# ---------------------------------------------------------------------------
# Missing period identity fails closed
# ---------------------------------------------------------------------------
class TestMissingPeriod:
    def test_missing_period_end_refused(self):
        snap = _sel([_cash(period_end=None), *_debt()])
        assert not snap.ok
        assert snap.status is MetricReconciliationStatus.PERIOD_MISMATCH

    def test_only_missing_period_refused(self):
        snap = _sel([_cash(period_end=None)])
        assert snap.status is MetricReconciliationStatus.PERIOD_MISMATCH


# ---------------------------------------------------------------------------
# Determinism
# ---------------------------------------------------------------------------
class TestDeterminism:
    def test_input_order_permutation_identical(self):
        obs = [_cash(period_end=P1), *_debt(period_end=P2)]
        a = _sel(obs)
        b = _sel(tuple(reversed(obs)))
        assert a.status is b.status is MetricReconciliationStatus.MIXED_PERIOD

    def test_accepted_order_permutation_identical(self):
        obs = [_cash(), *_debt()]
        a = _sel(obs)
        b = _sel(tuple(reversed(obs)))
        assert a.ok and b.ok
        assert [o.metric for o in a.observations] == [o.metric for o in b.observations]


# ---------------------------------------------------------------------------
# Integration: real reconcile_balance_sheet_for_context entry point
# ---------------------------------------------------------------------------
def _fact(concept, value, *, accession, period_end):
    prov = SecProvenance(
        cik=CIK, accession_number=accession, form="10-Q", filed=P2,
        period_end=period_end, concept=concept, unit="USD",
        source_evidence_id="e", source_sha256="a" * 64, taxonomy="us-gaap",
    )
    return FilingFactObservation(
        provenance=prov, value=value, availability=AVAIL,
        availability_policy=FilingAvailabilityPolicy.CONSERVATIVE_NEXT_UTC_DAY,
    )


def _data():
    market = SimpleNamespace(cash_and_equivalents=100.0, total_debt=100.0, currency="USD")
    ttm = SimpleNamespace(period_end=TARGET.isoformat(), currency="USD")
    return SimpleNamespace(market=market, ttm=ttm, cik=CIK)


def _run(facts):
    return reconcile_balance_sheet_for_context(_data(), SimpleNamespace(facts=facts, cutoff=CUTOFF))


class TestIntegration:
    def test_mixed_period_snapshot_refused(self):
        facts = {
            "balance_sheet:cash_and_equivalents": _fact("CashAndCashEquivalentsAtCarryingValue", 100.0, accession="acc-A", period_end=P1),
            "balance_sheet:short_term_borrowings": _fact("ShortTermBorrowings", 10.0, accession="acc-A", period_end=P2),
            "balance_sheet:current_portion_long_term_debt": _fact("LongTermDebtCurrent", 5.0, accession="acc-A", period_end=P2),
            "balance_sheet:long_term_debt": _fact("LongTermDebtNoncurrent", 85.0, accession="acc-A", period_end=P2),
        }
        report = _run(facts)
        assert report.ok is False
        assert any("MIXED_PERIOD" in c for c in report.reason_codes())

    def test_single_period_snapshot_reconciles(self):
        facts = {
            "balance_sheet:cash_and_equivalents": _fact("CashAndCashEquivalentsAtCarryingValue", 100.0, accession="acc-A", period_end=TARGET),
            "balance_sheet:short_term_borrowings": _fact("ShortTermBorrowings", 10.0, accession="acc-A", period_end=TARGET),
            "balance_sheet:current_portion_long_term_debt": _fact("LongTermDebtCurrent", 5.0, accession="acc-A", period_end=TARGET),
            "balance_sheet:long_term_debt": _fact("LongTermDebtNoncurrent", 85.0, accession="acc-A", period_end=TARGET),
        }
        report = _run(facts)
        assert report.ok is True
