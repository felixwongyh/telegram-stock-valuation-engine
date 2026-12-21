"""T183 — strict single-accession balance-sheet snapshot boundary.

Unit tests for ``select_balance_sheet_snapshot`` and integration tests through the
real ``reconcile_balance_sheet_for_context`` entry point.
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

PERIOD = date(2023, 12, 31)
CUTOFF = datetime(2024, 6, 1, tzinfo=timezone.utc)
AVAIL = datetime(2024, 2, 15, tzinfo=timezone.utc)
CIK = "0000320193"


def _mo(metric, value, *, concept="X", accession="acc-A", cik=CIK, period_end=PERIOD,
        availability=AVAIL, dimensional=False, form="10-K", amendment_role="ORIGINAL"):
    return MetricObservation(
        metric=metric, value=value, concept=concept, period_type="balance_sheet",
        period_end=period_end, cik=cik, accession=accession, availability=availability,
        dimensional=dimensional, form=form, amendment_role=amendment_role,
    )


def _cash(value=100.0, **kw):
    return _mo(CanonicalMetric.CASH_AND_EQUIVALENTS, value, concept="CashAndCashEquivalentsAtCarryingValue", **kw)


def _debt_facts(accession="acc-A", **kw):
    return [
        _mo(CanonicalMetric.SHORT_TERM_BORROWINGS, 10.0, concept="ShortTermBorrowings", accession=accession, **kw),
        _mo(CanonicalMetric.CURRENT_PORTION_LONG_TERM_DEBT, 5.0, concept="LongTermDebtCurrent", accession=accession, **kw),
        _mo(CanonicalMetric.LONG_TERM_DEBT, 85.0, concept="LongTermDebtNoncurrent", accession=accession, **kw),
    ]


# ---------------------------------------------------------------------------
# Unit: accepted cases
# ---------------------------------------------------------------------------
class TestAccepted:
    def test_single_accession_accepted(self):
        obs = [_cash(), *_debt_facts()]
        snap = select_balance_sheet_snapshot(obs, target_period=PERIOD, expected_cik=CIK, cutoff=CUTOFF)
        assert snap.ok
        assert snap.accession == "acc-A"
        assert len(snap.observations) == 4

    def test_input_order_permutation_identical(self):
        obs = [_cash(), *_debt_facts()]
        a = select_balance_sheet_snapshot(obs, target_period=PERIOD, expected_cik=CIK, cutoff=CUTOFF)
        b = select_balance_sheet_snapshot(tuple(reversed(obs)), target_period=PERIOD, expected_cik=CIK, cutoff=CUTOFF)
        assert a.ok and b.ok
        assert a.accession == b.accession
        assert [o.metric for o in a.observations] == [o.metric for o in b.observations]

    def test_duplicate_same_accession_retained_deterministic(self):
        obs = [_cash(100.0), _cash(100.0), *_debt_facts()]
        snap = select_balance_sheet_snapshot(obs, target_period=PERIOD, expected_cik=CIK, cutoff=CUTOFF)
        assert snap.ok
        assert sum(1 for o in snap.observations if o.metric == CanonicalMetric.CASH_AND_EQUIVALENTS) == 2


# ---------------------------------------------------------------------------
# Unit: cross-accession refusals
# ---------------------------------------------------------------------------
class TestCrossAccession:
    def test_cash_and_debt_different_accessions_refused(self):
        obs = [_cash(accession="acc-A"), *_debt_facts(accession="acc-B")]
        snap = select_balance_sheet_snapshot(obs, target_period=PERIOD, expected_cik=CIK, cutoff=CUTOFF)
        assert not snap.ok
        assert snap.status is MetricReconciliationStatus.CROSS_ACCESSION_AMBIGUOUS

    def test_two_accessions_identical_values_refused(self):
        obs = [_cash(100.0, accession="acc-A"), _cash(100.0, accession="acc-B")]
        snap = select_balance_sheet_snapshot(obs, target_period=PERIOD, expected_cik=CIK, cutoff=CUTOFF)
        assert not snap.ok
        assert snap.status is MetricReconciliationStatus.CROSS_ACCESSION_AMBIGUOUS

    def test_multiple_accessions_different_values_refused(self):
        obs = [_cash(100.0, accession="acc-A"), _cash(90.0, accession="acc-B")]
        snap = select_balance_sheet_snapshot(obs, target_period=PERIOD, expected_cik=CIK, cutoff=CUTOFF)
        assert not snap.ok
        assert snap.status is MetricReconciliationStatus.CROSS_ACCESSION_AMBIGUOUS

    def test_original_and_amendment_mixed_refused(self):
        obs = [_cash(100.0, accession="acc-10K"), _cash(95.0, accession="acc-10KA")]
        snap = select_balance_sheet_snapshot(obs, target_period=PERIOD, expected_cik=CIK, cutoff=CUTOFF)
        assert snap.status is MetricReconciliationStatus.CROSS_ACCESSION_AMBIGUOUS

    def test_missing_accession_refused(self):
        obs = [_cash(accession="")]
        snap = select_balance_sheet_snapshot(obs, target_period=PERIOD, expected_cik=CIK, cutoff=CUTOFF)
        assert not snap.ok
        assert snap.status is MetricReconciliationStatus.ACCESSION_MISMATCH


# ---------------------------------------------------------------------------
# Unit: issuer refusals
# ---------------------------------------------------------------------------
class TestIssuer:
    def test_missing_cik_when_required_refused(self):
        snap = select_balance_sheet_snapshot([_cash(cik="")], target_period=PERIOD, expected_cik=CIK, cutoff=CUTOFF)
        assert not snap.ok
        assert snap.status is MetricReconciliationStatus.ISSUER_MISMATCH

    def test_mismatched_cik_refused(self):
        snap = select_balance_sheet_snapshot([_cash(cik="0000999999")], target_period=PERIOD, expected_cik=CIK, cutoff=CUTOFF)
        assert snap.status is MetricReconciliationStatus.ISSUER_MISMATCH

    def test_multiple_issuers_refused(self):
        obs = [_cash(cik="0000320193"), _cash(cik="0000789019")]
        snap = select_balance_sheet_snapshot(obs, target_period=PERIOD, expected_cik=None, cutoff=CUTOFF)
        assert snap.status is MetricReconciliationStatus.ISSUER_MISMATCH


# ---------------------------------------------------------------------------
# Unit: period / cutoff refusals
# ---------------------------------------------------------------------------
class TestPeriodCutoff:
    def test_wrong_period_excluded(self):
        obs = [_cash(period_end=date(2022, 12, 31)), _cash(100.0, accession="acc-A")]
        snap = select_balance_sheet_snapshot(obs, target_period=PERIOD, expected_cik=CIK, cutoff=CUTOFF)
        assert snap.ok
        assert all(o.period_end == PERIOD for o in snap.observations)

    def test_no_eligible_observations_refused(self):
        snap = select_balance_sheet_snapshot([], target_period=PERIOD, expected_cik=CIK, cutoff=CUTOFF)
        assert not snap.ok
        assert snap.status is MetricReconciliationStatus.UNAVAILABLE

    def test_target_period_required(self):
        snap = select_balance_sheet_snapshot([_cash()], target_period=None, expected_cik=CIK, cutoff=CUTOFF)
        assert snap.status is MetricReconciliationStatus.PERIOD_MISMATCH

    def test_post_cutoff_refused(self):
        future = datetime(2024, 9, 1, tzinfo=timezone.utc)
        snap = select_balance_sheet_snapshot([_cash(availability=future)], target_period=PERIOD, expected_cik=CIK, cutoff=CUTOFF)
        assert snap.status is MetricReconciliationStatus.UNAVAILABLE

    def test_missing_availability_refused(self):
        snap = select_balance_sheet_snapshot([_cash(availability=None)], target_period=PERIOD, expected_cik=CIK, cutoff=CUTOFF)
        assert snap.status is MetricReconciliationStatus.UNAVAILABLE

    def test_naive_availability_refused(self):
        snap = select_balance_sheet_snapshot([_cash(availability=datetime(2024, 2, 15))], target_period=PERIOD, expected_cik=CIK, cutoff=CUTOFF)
        assert snap.status is MetricReconciliationStatus.UNAVAILABLE

    def test_cutoff_invalid_refused(self):
        snap = select_balance_sheet_snapshot([_cash()], target_period=PERIOD, expected_cik=CIK, cutoff=datetime(2024, 6, 1))
        assert snap.status is MetricReconciliationStatus.UNAVAILABLE


# ---------------------------------------------------------------------------
# Unit: no backfill / downstream preservation
# ---------------------------------------------------------------------------
class TestNoBackfill:
    def test_older_accession_metric_not_backfilled(self):
        # Selected accession has cash at target; an older-period debt fact from a
        # different accession must NOT be pulled in.
        obs = [
            _cash(100.0, accession="acc-A", period_end=PERIOD),
            *_debt_facts(accession="acc-B", period_end=date(2022, 12, 31)),
        ]
        snap = select_balance_sheet_snapshot(obs, target_period=PERIOD, expected_cik=CIK, cutoff=CUTOFF)
        assert snap.ok and snap.accession == "acc-A"
        assert all(o.accession == "acc-A" for o in snap.observations)
        # Debt cannot be satisfied from the retained accession -> downstream refuses.
        debt = select_mutually_exclusive_debt(snap.observations, period_end=PERIOD)
        assert debt.ok is False

    def test_duplicate_same_family_same_accession_downstream_refused(self):
        obs = [
            _mo(CanonicalMetric.SHORT_TERM_BORROWINGS, 10.0, concept="ShortTermBorrowings", accession="acc-A"),
            _mo(CanonicalMetric.SHORT_TERM_BORROWINGS, 10.0, concept="ShortTermBorrowings", accession="acc-A"),
            *_debt_facts(accession="acc-A")[1:],
        ]
        snap = select_balance_sheet_snapshot(obs, target_period=PERIOD, expected_cik=CIK, cutoff=CUTOFF)
        assert snap.ok
        debt = select_mutually_exclusive_debt(snap.observations, period_end=PERIOD)
        assert debt.ok is False  # AMBIGUOUS_SELECTION preserved

    def test_total_plus_component_overlap_preserved(self):
        obs = [
            _mo(CanonicalMetric.TOTAL_DEBT, 100.0, concept="LongTermDebt", accession="acc-A"),
            *_debt_facts(accession="acc-A"),
        ]
        snap = select_balance_sheet_snapshot(obs, target_period=PERIOD, expected_cik=CIK, cutoff=CUTOFF)
        assert snap.ok
        debt = select_mutually_exclusive_debt(snap.observations, period_end=PERIOD)
        assert debt.ok is False  # CONCEPT_OVERLAP preserved

    def test_candidates_preserved_on_refusal(self):
        obs = [_cash(accession="acc-A"), *_debt_facts(accession="acc-B")]
        snap = select_balance_sheet_snapshot(obs, target_period=PERIOD, expected_cik=CIK, cutoff=CUTOFF)
        assert not snap.ok
        assert len(snap.candidates) == len(obs)


# ---------------------------------------------------------------------------
# Integration: real reconcile_balance_sheet_for_context entry point
# ---------------------------------------------------------------------------
def _fact(concept, value, *, accession, period_end=PERIOD, availability=AVAIL, cik=CIK):
    prov = SecProvenance(
        cik=cik, accession_number=accession, form="10-K", filed=PERIOD,
        period_end=period_end, concept=concept, unit="USD",
        source_evidence_id="e", source_sha256="a" * 64, taxonomy="us-gaap",
    )
    return FilingFactObservation(
        provenance=prov, value=value, availability=availability,
        availability_policy=FilingAvailabilityPolicy.CONSERVATIVE_NEXT_UTC_DAY,
    )


def _data(total_debt=100.0, cash=100.0):
    market = SimpleNamespace(cash_and_equivalents=cash, total_debt=total_debt, currency="USD")
    ttm = SimpleNamespace(period_end=PERIOD.isoformat(), currency="USD")
    return SimpleNamespace(market=market, ttm=ttm, cik=CIK)


def _bs_facts(accession="acc-A", *, cash_accession=None):
    st, cp, lt = 10.0, 5.0, 85.0
    return {
        "balance_sheet:cash_and_equivalents": _fact("CashAndCashEquivalentsAtCarryingValue", 100.0, accession=cash_accession or accession),
        "balance_sheet:short_term_borrowings": _fact("ShortTermBorrowings", st, accession=accession),
        "balance_sheet:current_portion_long_term_debt": _fact("LongTermDebtCurrent", cp, accession=accession),
        "balance_sheet:long_term_debt": _fact("LongTermDebtNoncurrent", lt, accession=accession),
    }


def _run(data, facts):
    ctx = SimpleNamespace(facts=facts, cutoff=CUTOFF)
    return reconcile_balance_sheet_for_context(data, ctx)


class TestIntegration:
    def test_single_accession_reconciles(self):
        data = _data()
        report = _run(data, _bs_facts("acc-A"))
        assert report.ok is True

    def test_cash_and_debt_different_accessions_refused(self):
        data = _data()
        report = _run(data, _bs_facts("acc-B", cash_accession="acc-A"))
        assert report.ok is False
        assert any("CROSS_ACCESSION_AMBIGUOUS" in c for c in report.reason_codes())

    def test_missing_balance_sheet_facts_refused(self):
        data = _data()
        report = _run(data, {})
        assert report.ok is False
