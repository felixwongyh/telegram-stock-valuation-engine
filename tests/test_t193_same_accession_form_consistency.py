"""T193 — same-accession filing form consistency.

One accession is one filing identity and must carry exactly one normalized form.
Multiple distinct eligible forms under one accession (e.g. 10-K + 10-Q) refuse
the whole snapshot with FILING_FORM_INCONSISTENT. Case/whitespace-equivalent
forms are the same form. No balance-sheet producer is introduced; synthetic
provenance here does not establish SEC authenticity.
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


def _mo(metric, value, *, form, amendment_role="ORIGINAL", accession="acc-A", cik=CIK,
        period_end=PERIOD, availability=AVAIL, concept="X", period_type="balance_sheet"):
    return MetricObservation(
        metric=metric, value=value, concept=concept, period_type=period_type,
        period_end=period_end, cik=cik, accession=accession, availability=availability,
        form=form, amendment_role=amendment_role,
    )


def _cash(*, form="10-K", **kw):
    return _mo(CanonicalMetric.CASH_AND_EQUIVALENTS, 100.0,
               concept="CashAndCashEquivalentsAtCarryingValue", form=form, **kw)


def _debt(*, form="10-K", accession="acc-A", period_end=PERIOD, **kw):
    return [
        _mo(CanonicalMetric.SHORT_TERM_BORROWINGS, 10.0, concept="ShortTermBorrowings", form=form, accession=accession, period_end=period_end, **kw),
        _mo(CanonicalMetric.CURRENT_PORTION_LONG_TERM_DEBT, 5.0, concept="LongTermDebtCurrent", form=form, accession=accession, period_end=period_end, **kw),
        _mo(CanonicalMetric.LONG_TERM_DEBT, 85.0, concept="LongTermDebtNoncurrent", form=form, accession=accession, period_end=period_end, **kw),
    ]


def _sel(obs, *, target=PERIOD):
    return select_balance_sheet_snapshot(obs, target_period=target, expected_cik=CIK, cutoff=CUTOFF)


class TestAccepted:
    def test_same_form_10k_accepted(self):
        snap = _sel([_cash(form="10-K"), *_debt(form="10-K")])
        assert snap.ok
        assert snap.accession == "acc-A"

    def test_case_and_whitespace_equivalent_accepted(self):
        snap = _sel([_cash(form=" 10-k "), *_debt(form="10-K")])
        assert snap.ok


class TestInconsistentRefused:
    def test_10k_plus_10q_refused(self):
        snap = _sel([_cash(form="10-K"), *_debt(form="10-Q")])
        assert not snap.ok
        assert snap.status is MetricReconciliationStatus.FILING_FORM_INCONSISTENT

    def test_10kt_plus_10qt_refused(self):
        snap = _sel([_cash(form="10-KT"), *_debt(form="10-QT")])
        assert snap.status is MetricReconciliationStatus.FILING_FORM_INCONSISTENT

    def test_rejected_candidates_not_exposed(self):
        snap = _sel([_cash(form="10-K"), *_debt(form="10-Q")])
        assert snap.status is MetricReconciliationStatus.FILING_FORM_INCONSISTENT
        assert snap.observations == ()
        assert snap.accession is None
        assert len(snap.candidates) == 4  # rejected candidates kept for diagnostics only

    def test_permutation_deterministic(self):
        obs = [_cash(form="10-K"), *_debt(form="10-Q")]
        a = _sel(obs)
        b = _sel(tuple(reversed(obs)))
        assert a.status is b.status is MetricReconciliationStatus.FILING_FORM_INCONSISTENT


class TestPreserved:
    def test_10k_plus_8k_not_financial_statement(self):
        snap = _sel([_cash(form="10-K"), *_debt(form="8-K")])
        assert snap.status is MetricReconciliationStatus.FILING_NOT_FINANCIAL_STATEMENT

    def test_10k_plus_unknown_refused(self):
        snap = _sel([_cash(form="10-K"), *_debt(form="NOT-A-FORM")])
        assert not snap.ok  # T188 UNKNOWN role refuses

    def test_10k_plus_blank_refused(self):
        snap = _sel([_cash(form="10-K"), *_debt(form="")])
        assert not snap.ok

    def test_amendment_refused(self):
        snap = _sel([_cash(form="10-K/A", amendment_role="AMENDMENT"), *_debt(form="10-K")])
        assert snap.status is MetricReconciliationStatus.FILING_ROLE_NOT_ORIGINAL

    def test_contradictory_role_refused(self):
        snap = _sel([_cash(form="10-K", amendment_role="AMENDMENT"), *_debt(form="10-K")])
        assert snap.status is MetricReconciliationStatus.FILING_ROLE_NOT_ORIGINAL

    def test_cross_accession_unchanged(self):
        snap = _sel([_cash(accession="acc-A"), *_debt(accession="acc-B")])
        assert snap.status is MetricReconciliationStatus.CROSS_ACCESSION_AMBIGUOUS

    def test_mixed_period_unchanged(self):
        snap = _sel([_cash(period_end=P1), *_debt(period_end=P2)], target=TARGET)
        assert snap.status is MetricReconciliationStatus.MIXED_PERIOD

    def test_post_cutoff_unchanged(self):
        future = datetime(2026, 12, 1, tzinfo=timezone.utc)
        snap = _sel([_cash(availability=future), *_debt()])
        assert not snap.ok

    def test_missing_availability_unchanged(self):
        snap = _sel([_cash(availability=None), *_debt()])
        assert snap.status is MetricReconciliationStatus.UNAVAILABLE

    def test_annual_selection_unaffected(self):
        obs = _mo(CanonicalMetric.REVENUE, 1000.0, concept="Revenues", form="10-K",
                  period_type="annual", period_end=PERIOD)
        picked = select_annual_observation([obs], CanonicalMetric.REVENUE, period_end=PERIOD)
        assert picked is obs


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
    def test_consistent_form_reconciles(self):
        assert _run(_facts(debt_form="10-K")).ok is True

    def test_mixed_form_refused(self):
        report = _run(_facts(debt_form="10-Q"))
        assert report.ok is False
        assert any("FILING_FORM_INCONSISTENT" in c for c in report.reason_codes())
