"""T55 — M3 SEC concept-to-metric mapping composer tests.

Positive / negative / mutation / end-to-end controls for
``analysis.sec_concept_mapping_composer``. Real composer + real annual
reconciliation; no mocks of the production path.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from analysis.metric_reconciliation import (
    ALLOWED_SEC_CONCEPTS,
    CanonicalMetric,
    concept_metric,
)
from analysis.sec_concept_mapping_composer import (
    SUPPORTED_CONCEPTS,
    ComposedObservation,
    ComposedRefusal,
    CompositionStatus,
    compose_metric_observations,
    compose_observation,
)
from data.filing_facts import FilingFactObservation, SecProvenance, extract_facts

_SHA = "a" * 64
_CIK = "0000320193"
_ACCN = "0000320193-23-000106"
_END = date(2023, 9, 30)
_START = _END - timedelta(days=365)


def _fact(
    concept,
    value=100.0,
    *,
    unit="USD",
    frame="CY2023",
    form="10-K",
    period_end=_END,
    period_start=_START,
    filed=date(2023, 11, 3),
    cik=_CIK,
    accn=_ACCN,
    availability=True,
):
    prov = SecProvenance(
        cik=cik,
        accession_number=accn,
        form=form,
        filed=filed,
        period_end=period_end,
        concept=concept,
        unit=unit,
        source_evidence_id="ev",
        source_sha256=_SHA,
        frame=frame,
        period_start=period_start,
    )
    return FilingFactObservation(
        provenance=prov,
        value=value,
        availability=(
            datetime(2023, 11, 4, 4, tzinfo=timezone.utc) if availability else None
        ),
    )


def _codes(result):
    return set(result.reason_codes)


# ===========================================================================
# Positive controls
# ===========================================================================
class TestPositiveControls:
    @pytest.mark.parametrize(
        "concept,metric",
        [
            ("us-gaap:Revenues", CanonicalMetric.REVENUE),
            ("us-gaap:OperatingIncomeLoss", CanonicalMetric.OPERATING_INCOME),
            (
                "us-gaap:IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
                CanonicalMetric.PRETAX_INCOME,
            ),
            ("us-gaap:NetIncomeLoss", CanonicalMetric.NET_INCOME),
            ("us-gaap:IncomeTaxExpenseBenefit", CanonicalMetric.INCOME_TAX),
            (
                "us-gaap:DepreciationDepletionAndAmortization",
                CanonicalMetric.DEPRECIATION_AMORTIZATION,
            ),
            (
                "us-gaap:PaymentsToAcquirePropertyPlantAndEquipment",
                CanonicalMetric.CAPEX,
            ),
            ("us-gaap:IncreaseDecreaseInOperatingCapital", CanonicalMetric.CHANGE_IN_NWC),
            ("us-gaap:CashAndCashEquivalentsAtCarryingValue", CanonicalMetric.CASH_AND_EQUIVALENTS),
            ("us-gaap:LongTermDebtNoncurrent", CanonicalMetric.LONG_TERM_DEBT),
        ],
    )
    def test_each_supported_concept_maps(self, concept, metric):
        result = compose_observation(_fact(concept))
        assert isinstance(result, ComposedObservation), result
        assert result.metric is metric
        assert result.decision.accepted
        assert result.decision.status.value == "exact"

    @pytest.mark.parametrize(
        "concept",
        [
            "us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax",
            "us-gaap:RevenueFromContractWithCustomerIncludingAssessedTax",
            "us-gaap:SalesRevenueNet",
            "us-gaap:SalesRevenueGoodsNet",
            "us-gaap:SalesRevenueServicesNet",
        ],
    )
    def test_alternative_revenue_concepts_map(self, concept):
        result = compose_observation(_fact(concept))
        assert isinstance(result, ComposedObservation)
        assert result.metric is CanonicalMetric.REVENUE

    def test_provenance_is_preserved(self):
        result = compose_observation(
            _fact("us-gaap:Revenues", value=383_285_000_000.0)
        )
        assert isinstance(result, ComposedObservation)
        assert result.concept == "us-gaap:Revenues"
        assert result.namespace == "http://fasb.org/us-gaap/2023"
        assert result.unit == "USD"
        assert result.period_end == _END
        assert result.accession_number == _ACCN
        assert result.cik == _CIK
        assert result.form == "10-K"

    def test_mapping_decision_has_complete_provenance(self):
        result = compose_observation(_fact("us-gaap:OperatingIncomeLoss"))
        assert isinstance(result, ComposedObservation)
        d = result.decision.as_dict()
        assert d["status"] == "exact"
        assert d["rule"]["rule_id"] == "t55:operating_income:OperatingIncomeLoss"
        assert d["target_qname"] == "us-gaap:OperatingIncomeLoss"
        assert d["checked_attributes"]  # structural fields were compared
        assert result.decision.fingerprint()  # stable fingerprint present
        # as_dict is JSON-safe and includes binding evidence
        assert "binding_evidence" in d

    def test_every_allowed_concept_is_catalogued(self):
        for metric, names in ALLOWED_SEC_CONCEPTS.items():
            for name in names:
                assert name in SUPPORTED_CONCEPTS, f"{metric.value}:{name} not catalogued"


# ===========================================================================
# Negative controls
# ===========================================================================
class TestNegativeControls:
    def test_unknown_concept_refused(self):
        result = compose_observation(_fact("us-gaap:TotallyMadeUpConcept"))
        assert isinstance(result, ComposedRefusal)
        assert result.status is CompositionStatus.UNKNOWN_CONCEPT

    def test_unsupported_cash_concept_refused(self):
        result = compose_observation(
            _fact("us-gaap:CashCashEquivalentsAndShortTermInvestments")
        )
        assert isinstance(result, ComposedRefusal)
        assert result.status is CompositionStatus.REFUSED_CONCEPT
        assert "CASH_CONCEPT_UNSUPPORTED" in _codes(result)

    def test_wrong_unit_refused(self):
        result = compose_observation(_fact("us-gaap:Revenues", unit="shares"))
        assert isinstance(result, ComposedRefusal)
        assert result.status is CompositionStatus.UNIT_INCOMPATIBLE

    def test_wrong_currency_refused(self):
        result = compose_observation(_fact("us-gaap:Revenues", unit="EUR"))
        assert isinstance(result, ComposedRefusal)
        assert result.status is CompositionStatus.UNIT_INCOMPATIBLE

    def test_wrong_cik_refused(self):
        result = compose_observation(_fact("us-gaap:Revenues", cik="not-a-cik"))
        assert isinstance(result, ComposedRefusal)
        assert result.status is CompositionStatus.MISSING_METADATA

    def test_wrong_accession_refused(self):
        result = compose_observation(_fact("us-gaap:Revenues", accn="malformed"))
        assert isinstance(result, ComposedRefusal)
        assert result.status is CompositionStatus.MISSING_METADATA

    def test_wrong_period_substitution_refused(self):
        # filed == period_end is the classic period-end substitution M2 refuses.
        result = compose_observation(
            _fact("us-gaap:Revenues", filed=_END)
        )
        assert isinstance(result, ComposedRefusal)
        assert result.status is CompositionStatus.MISSING_METADATA

    def test_missing_availability_refused(self):
        result = compose_observation(_fact("us-gaap:Revenues", availability=False))
        assert isinstance(result, ComposedRefusal)
        assert result.status is CompositionStatus.MISSING_METADATA

    def test_dimensional_context_refused(self):
        result = compose_observation(
            _fact("us-gaap:Revenues", frame="CY2023Q1_StatementBusinessSegmentsAxis")
        )
        assert isinstance(result, ComposedRefusal)
        assert result.status is CompositionStatus.DIMENSIONAL_CONTEXT_UNSUPPORTED

    def test_non_annual_form_excluded_and_recorded(self):
        # A quarterly duration fact is a valid mapping but must not enter the
        # annual reconciliation; it is refused explicitly (never silently skipped).
        res = compose_metric_observations(
            [_fact("us-gaap:Revenues", form="10-Q", period_start=_END - timedelta(days=90))]
        )
        assert "revenue" not in res.annual
        assert any(r.status is CompositionStatus.NON_ANNUAL for r in res.refusals)

    def test_conflicting_concepts_ambiguous_selection(self):
        res = compose_metric_observations(
            [
                _fact("us-gaap:Revenues", value=100.0),
                _fact("us-gaap:SalesRevenueNet", value=90.0),
            ]
        )
        assert "revenue" not in res.annual
        assert any(
            r.status is CompositionStatus.AMBIGUOUS_SELECTION for r in res.refusals
        )

    def test_duplicate_distinct_values_ambiguous(self):
        res = compose_metric_observations(
            [
                _fact("us-gaap:Revenues", value=100.0),
                _fact("us-gaap:Revenues", value=101.0),
            ]
        )
        assert "revenue" not in res.annual
        assert any(
            r.status is CompositionStatus.AMBIGUOUS_SELECTION for r in res.refusals
        )

    def test_overlapping_debt_family_refused(self):
        res = compose_metric_observations(
            [
                _fact("us-gaap:DebtCurrent", value=50.0, frame="CY2023Q4I", period_start=None),
                _fact("us-gaap:ShortTermBorrowings", value=20.0, frame="CY2023Q4I", period_start=None),
                _fact("us-gaap:LongTermDebtNoncurrent", value=150.0, frame="CY2023Q4I", period_start=None),
            ]
        )
        assert res.debt_selection_ok is False
        assert any(
            r.status is CompositionStatus.DEBT_FAMILY_VIOLATION for r in res.refusals
        )

    def test_valid_debt_representation_accepted(self):
        res = compose_metric_observations(
            [
                _fact("us-gaap:DebtCurrent", value=50.0, frame="CY2023Q4I", period_start=None),
                _fact("us-gaap:LongTermDebtNoncurrent", value=150.0, frame="CY2023Q4I", period_start=None),
            ]
        )
        assert res.debt_selection_ok is True

    def test_ambiguous_total_long_term_debt_refused(self):
        # LongTermDebt (total, may include current maturities) is refused by the
        # T43/T45 selection rather than summed with components.
        res = compose_metric_observations(
            [
                _fact("us-gaap:LongTermDebt", value=200.0, frame="CY2023Q4I", period_start=None),
                _fact("us-gaap:DebtCurrent", value=50.0, frame="CY2023Q4I", period_start=None),
                _fact("us-gaap:LongTermDebtNoncurrent", value=150.0, frame="CY2023Q4I", period_start=None),
            ]
        )
        assert res.debt_selection_ok is False


# ===========================================================================
# Mutation / adversarial controls
# ===========================================================================
class TestMutationControls:
    def test_recognized_to_unrelated_concept_refused(self):
        good = compose_observation(_fact("us-gaap:Revenues"))
        assert isinstance(good, ComposedObservation)
        mutated = compose_observation(_fact("us-gaap:Goodwill"))
        assert isinstance(mutated, ComposedRefusal)
        assert mutated.status is CompositionStatus.UNKNOWN_CONCEPT

    def test_removing_identity_field_refused(self):
        fact = _fact("us-gaap:Revenues", cik="")
        result = compose_observation(fact)
        assert isinstance(result, ComposedRefusal)
        assert result.status is CompositionStatus.MISSING_METADATA

    def test_altering_period_refused(self):
        # A period-end substitution (filed == period_end) is a refusal.
        result = compose_observation(_fact("us-gaap:Revenues", filed=_END))
        assert isinstance(result, ComposedRefusal)

    def test_altering_unit_refused(self):
        result = compose_observation(_fact("us-gaap:Revenues", unit="GBP"))
        assert isinstance(result, ComposedRefusal)
        assert result.status is CompositionStatus.UNIT_INCOMPATIBLE

    def test_introducing_conflicting_concepts_refused(self):
        res = compose_metric_observations(
            [
                _fact("us-gaap:Revenues", value=100.0),
                _fact("us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax", value=80.0),
            ]
        )
        assert "revenue" not in res.annual
        assert any(
            r.status is CompositionStatus.AMBIGUOUS_SELECTION for r in res.refusals
        )

    def test_provider_only_observation_is_not_sec_evidence(self):
        # A provider MetricObservation / dict is not a FilingFactObservation and
        # must never be treated as SEC evidence.
        for bogus in (object(), {"concept": "us-gaap:Revenues", "value": 1.0}, None):
            result = compose_observation(bogus)
            assert isinstance(result, ComposedRefusal)
            assert result.status is CompositionStatus.MISSING_METADATA


# ===========================================================================
# End-to-end control: payload -> composer -> annual reconciliation -> boundary
# ===========================================================================
_ALIGNED_ENDS = (date(2022, 9, 30), date(2023, 9, 30))
_ALIGNED_VALUES = {
    "Revenues": 100_000_000_000.0,
    "OperatingIncomeLoss": 30_000_000_000.0,
    "DepreciationDepletionAndAmortization": 5_000_000_000.0,
    "IncomeTaxExpenseBenefit": 6_000_000_000.0,
    "PaymentsToAcquirePropertyPlantAndEquipment": 4_000_000_000.0,
    "IncreaseDecreaseInOperatingCapital": 1_000_000_000.0,
}


def _payload() -> dict:
    tree = {"cik": int(_CIK), "facts": {"us-gaap": {}}}
    for end in _ALIGNED_ENDS:
        start = (end - timedelta(days=365)).isoformat()
        filed = (end + timedelta(days=60)).isoformat()
        for concept, value in _ALIGNED_VALUES.items():
            units = tree["facts"]["us-gaap"].setdefault(concept, {"units": {}})
            units["units"].setdefault("USD", []).append(
                {
                    "accn": f"{_CIK}-{end.year % 100:02d}-000001",
                    "fy": str(end.year),
                    "fp": "FY",
                    "form": "10-K",
                    "filed": filed,
                    "start": start,
                    "end": end.isoformat(),
                    "val": value,
                }
            )
    return tree


def _aligned_data() -> SimpleNamespace:
    def stmt(end):
        return SimpleNamespace(
            period_end=end.isoformat(),
            currency="USD",
            revenue=_ALIGNED_VALUES["Revenues"],
            operating_income=_ALIGNED_VALUES["OperatingIncomeLoss"],
            depreciation_amortization=_ALIGNED_VALUES["DepreciationDepletionAndAmortization"],
            income_tax=_ALIGNED_VALUES["IncomeTaxExpenseBenefit"],
            capex=_ALIGNED_VALUES["PaymentsToAcquirePropertyPlantAndEquipment"],
            change_in_nwc=_ALIGNED_VALUES["IncreaseDecreaseInOperatingCapital"],
        )

    return SimpleNamespace(
        annual_income=[stmt(_ALIGNED_ENDS[1]), stmt(_ALIGNED_ENDS[0])],
        cik=_CIK,
        ttm=SimpleNamespace(currency="USD"),
    )


class TestEndToEnd:
    def test_payload_to_composer_to_reconciliation(self):
        extraction = extract_facts(
            _payload(), source_evidence_id="ev", source_sha256=_SHA, expected_cik=_CIK
        )
        assert extraction.observations

        composed = compose_metric_observations(extraction.observations)
        # The six annual drivers are present, newest first.
        for metric in _ALIGNED_VALUES:
            m = concept_metric(metric)
            assert m.value in composed.annual, metric
        newest = composed.annual["revenue"][0]
        assert newest.provenance.period_end == _ALIGNED_ENDS[1]

        # Feed the composer's annual output to the *existing* reconciler.
        from analysis.evidence_context_builder import reconcile_annual_history_for_context
        from analysis.sec_evidence_ingestion import _reconciliation_context

        ctx = _reconciliation_context(composed.annual, _aligned_data())
        report = reconcile_annual_history_for_context(_aligned_data(), ctx)
        ok = getattr(report, "ok", None)
        ok = ok() if callable(ok) else ok
        assert ok is True

    def test_mapping_never_produces_qualified_or_solved(self):
        # A successful mapping is evidence, never a qualification. The composer
        # result carries no QUALIFIED/SOLVED field, and SecIngestionResult's
        # `qualified` is structurally False.
        from analysis.sec_evidence_ingestion import SecIngestionResult, SecIngestionStatus

        extraction = extract_facts(
            _payload(), source_evidence_id="ev", source_sha256=_SHA, expected_cik=_CIK
        )
        composed = compose_metric_observations(extraction.observations)
        assert composed.annual
        d = composed.as_dict()
        assert "qualified" not in d and "final_status" not in d

        result = SecIngestionResult(status=SecIngestionStatus.EVIDENCE_READY_UNQUALIFIED)
        assert result.qualified is False

    def test_unaligned_provider_is_refused_by_reconciliation(self):
        # A provider whose operating income is really pretax (50B vs SEC 30B) must
        # not reconcile — the composer feeds the real reconciler, which refuses.
        extraction = extract_facts(
            _payload(), source_evidence_id="ev", source_sha256=_SHA, expected_cik=_CIK
        )
        composed = compose_metric_observations(extraction.observations)

        data = _aligned_data()
        for stmt in data.annual_income:
            stmt.operating_income = 50_000_000_000.0

        from analysis.evidence_context_builder import reconcile_annual_history_for_context
        from analysis.sec_evidence_ingestion import _reconciliation_context

        ctx = _reconciliation_context(composed.annual, data)
        report = reconcile_annual_history_for_context(data, ctx)
        ok = getattr(report, "ok", None)
        ok = ok() if callable(ok) else ok
        assert ok is False
