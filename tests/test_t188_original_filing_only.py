"""T188 — original-filing-only balance-sheet snapshot.

A production balance-sheet snapshot may contain only observations whose filing
role is positively established as ORIGINAL. AMENDMENT / UNKNOWN / missing /
contradictory role metadata refuse the snapshot. Amendment supersession is NOT
implemented. Synthetic provenance here does not establish SEC authenticity.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from types import SimpleNamespace

from analysis.evidence_context_builder import reconcile_balance_sheet_for_context
from analysis.metric_reconciliation import (
    CanonicalMetric,
    MetricObservation,
    MetricReconciliationStatus,
    select_annual_observation,
    select_balance_sheet_snapshot,
)
from data.filing_facts import (
    FilingAvailabilityPolicy,
    FilingFactObservation,
    SecProvenance,
)

PERIOD = date(2026, 9, 30)
P1 = date(2026, 9, 26)
P2 = date(2026, 9, 30)
TARGET = date(2026, 9, 28)
AVAIL = datetime(2026, 10, 20, tzinfo=timezone.utc)
CUTOFF = datetime(2026, 11, 1, tzinfo=timezone.utc)
CIK = "0000320193"


def _mo(metric, value, *, form, amendment_role=None, accession="acc-A", cik=CIK,
        period_end=PERIOD, availability=AVAIL, concept="X", period_type="balance_sheet"):
    return MetricObservation(
        metric=metric, value=value, concept=concept, period_type=period_type,
        period_end=period_end, cik=cik, accession=accession, availability=availability,
        form=form, amendment_role=amendment_role,
    )


def _cash(*, form="10-K", amendment_role="ORIGINAL", **kw):
    return _mo(CanonicalMetric.CASH_AND_EQUIVALENTS, 100.0,
               concept="CashAndCashEquivalentsAtCarryingValue", form=form,
               amendment_role=amendment_role, **kw)


def _debt(*, form="10-K", amendment_role="ORIGINAL", accession="acc-A", period_end=PERIOD, **kw):
    return [
        _mo(CanonicalMetric.SHORT_TERM_BORROWINGS, 10.0, concept="ShortTermBorrowings", form=form, amendment_role=amendment_role, accession=accession, period_end=period_end, **kw),
        _mo(CanonicalMetric.CURRENT_PORTION_LONG_TERM_DEBT, 5.0, concept="LongTermDebtCurrent", form=form, amendment_role=amendment_role, accession=accession, period_end=period_end, **kw),
        _mo(CanonicalMetric.LONG_TERM_DEBT, 85.0, concept="LongTermDebtNoncurrent", form=form, amendment_role=amendment_role, accession=accession, period_end=period_end, **kw),
    ]


def _sel(obs, *, target=PERIOD):
    return select_balance_sheet_snapshot(obs, target_period=target, expected_cik=CIK, cutoff=CUTOFF)


class TestAccepted:
    def test_original_one_accession_one_period_accepted(self):
        snap = _sel([_cash(), *_debt()])
        assert snap.ok
        assert snap.accession == "acc-A"

    def test_original_role_derived_from_form_when_role_absent(self):
        snap = _sel([_cash(amendment_role=None), *_debt(amendment_role=None)])
        assert snap.ok  # classify_form("10-K") == ORIGINAL (existing classifier)

    def test_input_order_permutation_identical(self):
        obs = [_cash(), *_debt()]
        a = _sel(obs)
        b = _sel(tuple(reversed(obs)))
        assert a.ok and b.ok
        assert [o.metric for o in a.observations] == [o.metric for o in b.observations]


class TestAmendmentRefused:
    def test_amendment_observation_refused(self):
        snap = _sel([_cash(form="10-K/A", amendment_role="AMENDMENT"), *_debt()])
        assert not snap.ok
        assert snap.status is MetricReconciliationStatus.FILING_ROLE_NOT_ORIGINAL

    def test_unknown_form_refused(self):
        snap = _sel([_cash(form="NOT-A-FORM", amendment_role="UNKNOWN"), *_debt()])
        assert snap.status is MetricReconciliationStatus.FILING_ROLE_NOT_ORIGINAL

    def test_missing_role_metadata_refused(self):
        snap = _sel([_cash(form="", amendment_role=None), *_debt()])
        assert snap.status is MetricReconciliationStatus.FILING_ROLE_NOT_ORIGINAL

    def test_contradictory_original_form_with_amendment_role_refused(self):
        snap = _sel([_cash(form="10-K", amendment_role="AMENDMENT"), *_debt()])
        assert snap.status is MetricReconciliationStatus.FILING_ROLE_NOT_ORIGINAL

    def test_contradictory_amendment_form_with_original_role_refused(self):
        snap = _sel([_cash(form="10-K/A", amendment_role="ORIGINAL"), *_debt()])
        assert snap.status is MetricReconciliationStatus.FILING_ROLE_NOT_ORIGINAL

    def test_amended_cannot_replace_only_one_metric(self):
        # cash ORIGINAL, debt AMENDMENT, same accession and period -> refuse.
        snap = _sel([_cash(), *_debt(form="10-K/A", amendment_role="AMENDMENT")])
        assert snap.status is MetricReconciliationStatus.FILING_ROLE_NOT_ORIGINAL

    def test_amendment_permutation_identical(self):
        obs = [_cash(form="10-K/A", amendment_role="AMENDMENT"), *_debt()]
        a = _sel(obs)
        b = _sel(tuple(reversed(obs)))
        assert a.status is b.status is MetricReconciliationStatus.FILING_ROLE_NOT_ORIGINAL


class TestPreserved:
    def test_original_plus_amendment_two_accessions_cross_accession(self):
        snap = _sel([_cash(accession="acc-A"), *_debt(accession="acc-B", form="10-K/A", amendment_role="AMENDMENT")])
        assert snap.status is MetricReconciliationStatus.CROSS_ACCESSION_AMBIGUOUS

    def test_post_cutoff_amendment_refused(self):
        future = datetime(2026, 12, 1, tzinfo=timezone.utc)
        snap = _sel([_cash(), *_debt(form="10-K/A", amendment_role="AMENDMENT", availability=future)])
        assert not snap.ok  # cutoff gate refuses before the role check

    def test_missing_availability_refused(self):
        snap = _sel([_cash(availability=None), *_debt()])
        assert not snap.ok
        assert snap.status is MetricReconciliationStatus.UNAVAILABLE

    def test_t184_mixed_period_still_refused(self):
        snap = _sel([_cash(period_end=P1), *_debt(period_end=P2)], target=TARGET)
        assert snap.status is MetricReconciliationStatus.MIXED_PERIOD

    def test_t183_cross_accession_still_refused(self):
        snap = _sel([_cash(accession="acc-A"), *_debt(accession="acc-B")])
        assert snap.status is MetricReconciliationStatus.CROSS_ACCESSION_AMBIGUOUS


class TestAnnualUnchanged:
    def test_annual_selection_unaffected(self):
        obs = _mo(CanonicalMetric.REVENUE, 1000.0, concept="Revenues", form="10-K",
                  amendment_role="ORIGINAL", period_type="annual", period_end=PERIOD)
        picked = select_annual_observation([obs], CanonicalMetric.REVENUE, period_end=PERIOD)
        assert picked is obs  # annual selection is not gated by the balance-sheet role rule


# ---------------------------------------------------------------------------
# Integration: real reconcile_balance_sheet_for_context entry point (synthetic provenance)
# ---------------------------------------------------------------------------
def _fact(concept, value, *, form, accession="acc-A", period_end=PERIOD, availability=AVAIL):
    prov = SecProvenance(
        cik=CIK, accession_number=accession, form=form, filed=PERIOD,
        period_end=period_end, concept=concept, unit="USD",
        source_evidence_id="e", source_sha256="a" * 64, taxonomy="us-gaap",
    )
    return FilingFactObservation(
        provenance=prov, value=value, availability=availability,
        availability_policy=FilingAvailabilityPolicy.CONSERVATIVE_NEXT_UTC_DAY,
    )


def _data():
    market = SimpleNamespace(cash_and_equivalents=100.0, total_debt=100.0, currency="USD")
    ttm = SimpleNamespace(period_end=PERIOD.isoformat(), currency="USD")
    return SimpleNamespace(market=market, ttm=ttm, cik=CIK)


def _run(facts):
    return reconcile_balance_sheet_for_context(_data(), SimpleNamespace(facts=facts, cutoff=CUTOFF))


def _facts(*, debt_form="10-K"):
    return {
        "balance_sheet:cash_and_equivalents": _fact("CashAndCashEquivalentsAtCarryingValue", 100.0, form="10-K"),
        "balance_sheet:short_term_borrowings": _fact("ShortTermBorrowings", 10.0, form=debt_form),
        "balance_sheet:current_portion_long_term_debt": _fact("LongTermDebtCurrent", 5.0, form=debt_form),
        "balance_sheet:long_term_debt": _fact("LongTermDebtNoncurrent", 85.0, form=debt_form),
    }


class TestIntegration:
    def test_original_snapshot_reconciles(self):
        assert _run(_facts(debt_form="10-K")).ok is True

    def test_amendment_snapshot_refused(self):
        report = _run(_facts(debt_form="10-K/A"))
        assert report.ok is False
        assert any("FILING_ROLE_NOT_ORIGINAL" in c for c in report.reason_codes())
