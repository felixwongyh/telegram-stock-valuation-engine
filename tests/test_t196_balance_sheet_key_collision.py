"""T196 — balance-sheet producer key collisions fail closed.

The producer key ``balance_sheet:<metric>:<period_end>`` omits accession identity,
so two distinct observations with the same metric+period would silently overwrite
one another before the T183 single-accession selector sees them. T196 detects the
collision, emits NO balance-sheet facts, and refuses the ingestion with an
explicit ``BALANCE_SHEET_FACT_KEY_COLLISION`` reason (annual observations remain).

Deterministic offline fixtures only — these do not prove a live SEC connection.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from types import SimpleNamespace

import tests.audit.test_t18_a04_valuation_qualification as t18
from analysis.metric_reconciliation import (
    CanonicalMetric,
    MetricReconciliationStatus,
    observation_from_fact,
    select_balance_sheet_snapshot,
)
from analysis.sec_evidence_ingestion import _balance_sheet_context_facts, ingest_sec_evidence
from data.filing_facts import (
    FilingAvailabilityPolicy,
    FilingFactObservation,
    SecProvenance,
)
from tests.test_t47_sec_evidence_ingestion import _client, _data, _fact, _full_annual, _payload

CIK = "0000320193"
END = date(2023, 9, 30)
END2 = date(2022, 9, 30)
AVAIL = datetime(2023, 12, 1, tzinfo=timezone.utc)


def _ff(concept, value, *, accn, period=END, form="10-K", unit="USD", sha="h", cik=CIK):
    prov = SecProvenance(
        cik=cik, accession_number=accn, form=form, filed=period, period_end=period,
        concept=concept, unit=unit, source_evidence_id="e", source_sha256=sha,
        taxonomy="us-gaap",
    )
    return FilingFactObservation(
        provenance=prov, value=value, availability=AVAIL,
        availability_policy=FilingAvailabilityPolicy.CONSERVATIVE_NEXT_UTC_DAY,
    )


def _comp(*pairs):
    return SimpleNamespace(accepted=[SimpleNamespace(metric=m, fact=f) for m, f in pairs])


def _run(facts):
    return ingest_sec_evidence(_data(), cutoff=t18.CUTOFF, client=_client(_payload(facts)))


def _bs_keys(res):
    return sorted(k for k in res.observations if k.startswith("balance_sheet:"))


def _to_observations(res):
    out = []
    for key, fact in res.observations.items():
        if not key.startswith("balance_sheet:"):
            continue
        out.append(observation_from_fact(fact, CanonicalMetric(key.split(":")[1]), period_type="balance_sheet"))
    return out


class TestProducerCollisionUnit:
    def test_two_cash_different_accessions_collision(self):
        facts, collision = _balance_sheet_context_facts(_comp(
            (CanonicalMetric.CASH_AND_EQUIVALENTS, _ff("CashAndCashEquivalentsAtCarryingValue", 1, accn="A")),
            (CanonicalMetric.CASH_AND_EQUIVALENTS, _ff("CashAndCashEquivalentsAtCarryingValue", 2, accn="B")),
        ))
        assert facts == {}
        assert collision is True

    def test_two_cash_same_accession_distinct_observations_collision(self):
        facts, collision = _balance_sheet_context_facts(_comp(
            (CanonicalMetric.CASH_AND_EQUIVALENTS, _ff("CashAndCashEquivalentsAtCarryingValue", 1, accn="A")),
            (CanonicalMetric.CASH_AND_EQUIVALENTS, _ff("CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents", 2, accn="A")),
        ))
        assert facts == {}
        assert collision is True

    def test_two_cash_same_observation_deduped(self):
        facts, collision = _balance_sheet_context_facts(_comp(
            (CanonicalMetric.CASH_AND_EQUIVALENTS, _ff("CashAndCashEquivalentsAtCarryingValue", 5, accn="A")),
            (CanonicalMetric.CASH_AND_EQUIVALENTS, _ff("CashAndCashEquivalentsAtCarryingValue", 5, accn="A")),
        ))
        assert collision is False
        assert list(facts) == [f"balance_sheet:cash_and_equivalents:{END.isoformat()}"]

    def test_distinct_metrics_one_accession_ok(self):
        facts, collision = _balance_sheet_context_facts(_comp(
            (CanonicalMetric.CASH_AND_EQUIVALENTS, _ff("CashAndCashEquivalentsAtCarryingValue", 5, accn="A")),
            (CanonicalMetric.LONG_TERM_DEBT, _ff("LongTermDebtNoncurrent", 50, accn="A")),
        ))
        assert collision is False
        assert len(facts) == 2

    def test_distinct_periods_ok_no_merge(self):
        facts, collision = _balance_sheet_context_facts(_comp(
            (CanonicalMetric.CASH_AND_EQUIVALENTS, _ff("CashAndCashEquivalentsAtCarryingValue", 5, accn="A", period=END)),
            (CanonicalMetric.CASH_AND_EQUIVALENTS, _ff("CashAndCashEquivalentsAtCarryingValue", 6, accn="A", period=END2)),
        ))
        assert collision is False
        assert sorted(facts) == [
            f"balance_sheet:cash_and_equivalents:{END2.isoformat()}",
            f"balance_sheet:cash_and_equivalents:{END.isoformat()}",
        ]


class TestProducerCollisionEndToEnd:
    def test_collision_refuses_all_and_reason(self):
        cash_b = _fact("CashAndCashEquivalentsAtCarryingValue", 2, END, accn="0000320193-23-000002")
        res = _run(_full_annual() + [cash_b])
        assert _bs_keys(res) == []  # nothing silently overwritten / retained
        assert "BALANCE_SHEET_FACT_KEY_COLLISION" in res.reasons

    def test_annual_preserved_when_balance_sheet_refuses(self):
        cash_b = _fact("CashAndCashEquivalentsAtCarryingValue", 2, END, accn="0000320193-23-000002")
        res = _run(_full_annual() + [cash_b])
        assert _bs_keys(res) == []
        assert "revenue" in res.observations  # annual observation remains available
        assert res.annual_observations  # annual history preserved

    def test_normal_distinct_metrics_from_one_accession_ok(self):
        res = _run(_full_annual())
        assert len(_bs_keys(res)) == 4
        assert "BALANCE_SHEET_FACT_KEY_COLLISION" not in res.reasons

    def test_no_collision_yields_no_complete_snapshot_when_refused(self):
        cash_b = _fact("CashAndCashEquivalentsAtCarryingValue", 2, END, accn="0000320193-23-000002")
        res = _run(_full_annual() + [cash_b])
        snap = select_balance_sheet_snapshot(
            _to_observations(res), target_period=END, expected_cik=CIK, cutoff=t18.CUTOFF
        )
        assert not snap.ok  # no balance-sheet facts -> no complete snapshot

    def test_cash_from_A_debt_from_B_downstream_cross_accession(self):
        cash_a = _fact("CashAndCashEquivalentsAtCarryingValue", 5, END, accn="0000320193-23-000001")
        debt_b = [
            _fact("ShortTermBorrowings", 5, END, accn="0000320193-23-000002"),
            _fact("LongTermDebtCurrent", 9, END, accn="0000320193-23-000002"),
            _fact("LongTermDebtNoncurrent", 95, END, accn="0000320193-23-000002"),
        ]
        res = _run([cash_a, *debt_b])
        # distinct metrics -> no producer collision; both accessions remain visible
        assert len(_bs_keys(res)) == 4
        snap = select_balance_sheet_snapshot(
            _to_observations(res), target_period=END, expected_cik=CIK, cutoff=t18.CUTOFF
        )
        assert snap.status is MetricReconciliationStatus.CROSS_ACCESSION_AMBIGUOUS

    def test_caller_injected_independent_false(self):
        res = _run(_full_annual())
        assert res.independent is False

    def test_no_new_solved(self):
        cash_b = _fact("CashAndCashEquivalentsAtCarryingValue", 2, END, accn="0000320193-23-000002")
        res = _run(_full_annual() + [cash_b])
        assert res.qualified is False
        assert res.reconciled is False
