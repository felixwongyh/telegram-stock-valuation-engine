"""T197 — exact full-observation identity for balance-sheet deduplication.

T196 deduplicated observations using a *partial* identity tuple. T197 uses the
complete ``FilingFactObservation`` value equality (frozen dataclass, eq=True, no
``compare=False`` fields), so any difference in any ``SecProvenance`` field
(cik, accession, form, filed, period_end, concept, unit, source ids, taxonomy,
fiscal_year, fiscal_period, period_start, frame, dimensions) or in
value/availability/availability_policy is a collision (never silently deduped).

Deterministic offline fixtures only — these do not prove a live SEC connection.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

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
POLICY = FilingAvailabilityPolicy.CONSERVATIVE_NEXT_UTC_DAY

_PROV_DEFAULTS = dict(
    cik=CIK, accession_number="0000320193-23-000001", form="10-K",
    filed=END + timedelta(days=60), period_end=END,
    concept="CashAndCashEquivalentsAtCarryingValue", unit="USD",
    source_evidence_id="e1", source_sha256="h1", taxonomy="us-gaap",
    fiscal_year=2023, fiscal_period="FY", period_start=END - timedelta(days=365),
    frame="CY2023", dimensions=(),
)
_FACT_DEFAULTS = dict(value=5.0, availability=AVAIL, availability_policy=POLICY)


def _obs(**over):
    prov_over = {k: over.pop(k) for k in list(over) if k in _PROV_DEFAULTS}
    fact_over = {k: over.pop(k) for k in list(over) if k in _FACT_DEFAULTS}
    assert not over, f"unexpected kwargs {over}"
    prov = SecProvenance(**{**_PROV_DEFAULTS, **prov_over})
    return FilingFactObservation(provenance=prov, **{**_FACT_DEFAULTS, **fact_over})


def _comp(*pairs):
    return SimpleNamespace(accepted=[SimpleNamespace(metric=m, fact=f) for m, f in pairs])


def _collision(a, b, metric=CanonicalMetric.CASH_AND_EQUIVALENTS):
    return _balance_sheet_context_facts(_comp((metric, a), (metric, b)))


_FIELD_DIFFS = [
    ("form", dict(form="10-Q")),
    ("filed", dict(filed=END + timedelta(days=61))),
    ("source_evidence_id", dict(source_evidence_id="e2")),
    ("taxonomy", dict(taxonomy="ifrs-full")),
    ("fiscal_year", dict(fiscal_year=2022)),
    ("fiscal_period", dict(fiscal_period="Q4")),
    ("period_start", dict(period_start=END - timedelta(days=364))),
    ("frame", dict(frame="CY2023Q4")),
    ("dimensions", dict(dimensions=(("StatementBusinessSegmentsAxis", "CloudMember"),))),
    ("availability", dict(availability=AVAIL + timedelta(days=1))),
    # defensive: the enum has one production member, so use a distinct value.
    ("availability_policy", dict(availability_policy="filing_timestamp")),
    # value is a FilingFactObservation field (not provenance); a value-only
    # difference must still collide, never be deduped.
    ("value", dict(value=6.0)),
]


class TestCompleteIdentity:
    @pytest.mark.parametrize("name,over", _FIELD_DIFFS, ids=[d[0] for d in _FIELD_DIFFS])
    def test_any_field_difference_collides(self, name, over):
        facts, collision = _collision(_obs(), _obs(**over))
        assert collision is True
        assert facts == {}

    def test_separately_constructed_equal_observations_dedupe(self):
        a = _obs()
        b = _obs()  # independently constructed, exactly equal
        assert a is not b
        assert a == b
        facts, collision = _collision(a, b)
        assert collision is False
        assert list(facts) == [f"balance_sheet:cash_and_equivalents:{END.isoformat()}"]

    def test_different_accession_collides(self):
        facts, collision = _collision(_obs(), _obs(accession_number="0000320193-23-000002"))
        assert collision is True and facts == {}

    def test_same_accession_different_concept_collides(self):
        facts, collision = _collision(
            _obs(), _obs(concept="CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents")
        )
        assert collision is True and facts == {}

    def test_different_metrics_independently_emitted(self):
        facts, collision = _balance_sheet_context_facts(_comp(
            (CanonicalMetric.CASH_AND_EQUIVALENTS, _obs()),
            (CanonicalMetric.LONG_TERM_DEBT, _obs(concept="LongTermDebtNoncurrent")),
        ))
        assert collision is False
        assert len(facts) == 2

    def test_different_periods_independently_emitted(self):
        facts, collision = _balance_sheet_context_facts(_comp(
            (CanonicalMetric.CASH_AND_EQUIVALENTS, _obs()),
            (CanonicalMetric.CASH_AND_EQUIVALENTS, _obs(
                period_end=END2, filed=END2 + timedelta(days=60),
                period_start=END2 - timedelta(days=365),
            )),
        ))
        assert collision is False
        assert len(facts) == 2


# ---------------------------------------------------------------------------
# End-to-end: collision still fails closed; annual preserved; T183 intact.
# ---------------------------------------------------------------------------
def _run(facts):
    return ingest_sec_evidence(_data(), cutoff=t18.CUTOFF, client=_client(_payload(facts)))


def _bs_keys(res):
    return sorted(k for k in res.observations if k.startswith("balance_sheet:"))


def _to_observations(res):
    out = []
    for key, fact in res.observations.items():
        if key.startswith("balance_sheet:"):
            out.append(observation_from_fact(fact, CanonicalMetric(key.split(":")[1]), period_type="balance_sheet"))
    return out


class TestEndToEnd:
    def test_collision_emits_no_facts_and_reason(self):
        cash_b = _fact("CashAndCashEquivalentsAtCarryingValue", 2, END, accn="0000320193-23-000002")
        res = _run(_full_annual() + [cash_b])
        assert _bs_keys(res) == []
        assert "BALANCE_SHEET_FACT_KEY_COLLISION" in res.reasons

    def test_annual_preserved_after_collision(self):
        cash_b = _fact("CashAndCashEquivalentsAtCarryingValue", 2, END, accn="0000320193-23-000002")
        res = _run(_full_annual() + [cash_b])
        assert _bs_keys(res) == []
        assert "revenue" in res.observations
        assert res.annual_observations

    def test_t183_downstream_cross_accession_intact(self):
        cash_a = _fact("CashAndCashEquivalentsAtCarryingValue", 5, END, accn="0000320193-23-000001")
        debt_b = [
            _fact("ShortTermBorrowings", 5, END, accn="0000320193-23-000002"),
            _fact("LongTermDebtCurrent", 9, END, accn="0000320193-23-000002"),
            _fact("LongTermDebtNoncurrent", 95, END, accn="0000320193-23-000002"),
        ]
        res = _run([cash_a, *debt_b])
        assert len(_bs_keys(res)) == 4  # distinct metrics -> no producer collision
        snap = select_balance_sheet_snapshot(
            _to_observations(res), target_period=END, expected_cik=CIK, cutoff=t18.CUTOFF
        )
        assert snap.status is MetricReconciliationStatus.CROSS_ACCESSION_AMBIGUOUS

    def test_independent_false_and_no_qualification(self):
        res = _run(_full_annual())
        assert res.independent is False
        assert res.qualified is False
