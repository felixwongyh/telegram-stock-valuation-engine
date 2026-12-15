"""T49 — RA-A sign-aware annual reconciliation + RA-B non-finite refusal.

Governing rule: 宁可少一只 SOLVED，也不能多一只错误的 SOLVED.

RA-A: ``reconcile_metric`` compared absolute magnitudes, so a sign-flipped
operating income (+30B vs -30B) reconciled. Sign semantics are now per metric.

RA-B: ``reconcile_annual_history_for_context`` silently ``continue``d a
non-finite provider value, so an all-NaN snapshot produced a vacuous ``ok=True``.
Missing / malformed / non-finite required drivers are now explicit refusals and
an empty reconciliation is never a success.
"""

from __future__ import annotations

from datetime import date

import pytest

from analysis.evidence_context_builder import (
    build_qualification_context,
    reconcile_annual_history_for_context,
)
from analysis.metric_reconciliation import (
    CanonicalMetric,
    MetricObservation,
    MetricReconciliationStatus,
    reconcile_metric,
)
from analysis.sec_evidence_ingestion import (
    SecIngestionStatus,
    _reconciliation_context,
    _select_annual,
    ingest_sec_evidence,
)
from data.filing_facts import extract_facts
from tests.audit import test_t18_a04_valuation_qualification as t18
from tests.test_t47_sec_evidence_ingestion import (
    CIK,
    _aligned_data,
    _aligned_payload,
    _client,
)

END = date(2024, 12, 31)
SIX_FIELDS = (
    "revenue",
    "operating_income",
    "depreciation_amortization",
    "income_tax",
    "capex",
    "change_in_nwc",
)
_SEC_CONCEPT = {
    "revenue": "Revenues",
    "operating_income": "OperatingIncomeLoss",
    "depreciation_amortization": "DepreciationDepletionAndAmortization",
    "income_tax": "IncomeTaxExpenseBenefit",
    "capex": "PaymentsToAcquirePropertyPlantAndEquipment",
    "change_in_nwc": "IncreaseDecreaseInOperatingCapital",
}


def _obs(metric: CanonicalMetric, value, concept: str) -> MetricObservation:
    return MetricObservation(
        metric=metric,
        value=value,
        concept=concept,
        period_type="annual",
        period_end=END,
        currency="USD",
        unit="USD",
        cik="320193",
        fiscal_year=None,
    )


def _sec(metric: CanonicalMetric, value) -> MetricObservation:
    return _obs(metric, value, _SEC_CONCEPT[metric.value])


def _prov(metric: CanonicalMetric, value) -> MetricObservation:
    return _obs(metric, value, "")


def _ctx_from_payload(payload):
    out = _client(payload).fetch_companyfacts(CIK)
    ex = extract_facts(
        payload,
        source_evidence_id=out.source_id,
        source_sha256=out.sha256,
        expected_cik=CIK,
    )
    annual = _select_annual(ex.observations)
    return _reconciliation_context(annual, None)


def _set_all(data, field: str, value) -> None:
    for stmt in data.annual_income:
        setattr(stmt, field, value)


def _real_report(data, payload=None):
    return reconcile_annual_history_for_context(data, _ctx_from_payload(payload or _aligned_payload()))


# ===========================================================================
# RA-A — sign-aware reconcile_metric
# ===========================================================================
class TestRaASignAwareReconcileMetric:
    def test_operating_income_positive_provider_negative_sec_refused(self):
        rec = reconcile_metric(
            _prov(CanonicalMetric.OPERATING_INCOME, 30_000_000_000.0),
            _sec(CanonicalMetric.OPERATING_INCOME, -30_000_000_000.0),
        )
        assert rec.status is MetricReconciliationStatus.SIGN_MISMATCH
        assert not rec.verified

    def test_operating_income_negative_provider_positive_sec_refused(self):
        rec = reconcile_metric(
            _prov(CanonicalMetric.OPERATING_INCOME, -30_000_000_000.0),
            _sec(CanonicalMetric.OPERATING_INCOME, 30_000_000_000.0),
        )
        assert rec.status is MetricReconciliationStatus.SIGN_MISMATCH

    def test_operating_income_both_positive_accepted(self):
        rec = reconcile_metric(
            _prov(CanonicalMetric.OPERATING_INCOME, 30_000_000_000.0),
            _sec(CanonicalMetric.OPERATING_INCOME, 30_000_000_000.0),
        )
        assert rec.status is MetricReconciliationStatus.RECONCILED

    def test_operating_income_both_negative_losses_accepted(self):
        # A genuine loss represented identically by provider and SEC reconciles.
        rec = reconcile_metric(
            _prov(CanonicalMetric.OPERATING_INCOME, -30_000_000_000.0),
            _sec(CanonicalMetric.OPERATING_INCOME, -30_000_000_000.0),
        )
        assert rec.status is MetricReconciliationStatus.RECONCILED

    def test_revenue_sign_disagreement_refused(self):
        # Revenue is non-negative; a negative provider or SEC value is implausible.
        assert (
            reconcile_metric(
                _prov(CanonicalMetric.REVENUE, 100_000_000_000.0),
                _sec(CanonicalMetric.REVENUE, -100_000_000_000.0),
            ).status
            is MetricReconciliationStatus.IMPLAUSIBLE_VALUE
        )
        assert (
            reconcile_metric(
                _prov(CanonicalMetric.REVENUE, -100_000_000_000.0),
                _sec(CanonicalMetric.REVENUE, 100_000_000_000.0),
            ).status
            is MetricReconciliationStatus.IMPLAUSIBLE_VALUE
        )

    def test_change_in_nwc_sign_disagreement_refused(self):
        rec = reconcile_metric(
            _prov(CanonicalMetric.CHANGE_IN_NWC, 5_000_000_000.0),
            _sec(CanonicalMetric.CHANGE_IN_NWC, -5_000_000_000.0),
        )
        assert rec.status is MetricReconciliationStatus.SIGN_MISMATCH

    def test_income_tax_sign_disagreement_refused(self):
        rec = reconcile_metric(
            _prov(CanonicalMetric.INCOME_TAX, 6_000_000_000.0),
            _sec(CanonicalMetric.INCOME_TAX, -6_000_000_000.0),
        )
        assert rec.status is MetricReconciliationStatus.SIGN_MISMATCH

    def test_income_tax_benefit_both_negative_accepted(self):
        rec = reconcile_metric(
            _prov(CanonicalMetric.INCOME_TAX, -6_000_000_000.0),
            _sec(CanonicalMetric.INCOME_TAX, -6_000_000_000.0),
        )
        assert rec.status is MetricReconciliationStatus.RECONCILED

    def test_capex_sign_convention_reconciles_on_magnitude(self):
        # Documented convention: provider stores the outflow negative, SEC as a
        # positive payment magnitude. Compared on |magnitude| (capex only).
        rec = reconcile_metric(
            _prov(CanonicalMetric.CAPEX, -11_000_000_000.0),
            _sec(CanonicalMetric.CAPEX, 11_000_000_000.0),
        )
        assert rec.status is MetricReconciliationStatus.RECONCILED

    def test_capex_economically_contradictory_magnitude_refused(self):
        # Same convention, but the magnitudes differ materially → still refused.
        rec = reconcile_metric(
            _prov(CanonicalMetric.CAPEX, -11_000_000_000.0),
            _sec(CanonicalMetric.CAPEX, 15_000_000_000.0),
        )
        assert rec.status is MetricReconciliationStatus.MATERIAL_DIVERGENCE

    def test_magnitude_beyond_tolerance_refused(self):
        rec = reconcile_metric(
            _prov(CanonicalMetric.OPERATING_INCOME, 33_000_000_000.0),
            _sec(CanonicalMetric.OPERATING_INCOME, 30_000_000_000.0),
        )
        assert rec.status is MetricReconciliationStatus.MATERIAL_DIVERGENCE

    def test_within_tolerance_accepted(self):
        rec = reconcile_metric(
            _prov(CanonicalMetric.OPERATING_INCOME, 30_100_000_000.0),
            _sec(CanonicalMetric.OPERATING_INCOME, 30_000_000_000.0),
        )
        assert rec.status is MetricReconciliationStatus.RECONCILED


# ===========================================================================
# RA-A — annual reconciler end-to-end (real reconcile_annual_history_for_context)
# ===========================================================================
class TestRaAAnnualSignEndToEnd:
    def test_aligned_provider_reconciles(self):
        assert _real_report(_aligned_data()).ok is True

    def test_sign_flipped_operating_income_refused(self):
        data = _aligned_data(operating_income=-30_000_000_000.0)
        report = _real_report(data)
        assert report.ok is False
        assert any(r.status is MetricReconciliationStatus.SIGN_MISMATCH for r in report.failures)

    def test_sign_flipped_change_in_nwc_refused(self):
        data = _aligned_data()
        _set_all(data, "change_in_nwc", -1_000_000_000.0)  # SEC is +1B
        report = _real_report(data)
        assert report.ok is False
        assert any(r.status is MetricReconciliationStatus.SIGN_MISMATCH for r in report.failures)


# ===========================================================================
# RA-B — non-finite / missing / malformed provider drivers refused
# ===========================================================================
class TestRaBNonFiniteAndMissing:
    def test_valid_six_driver_positive_control(self):
        assert _real_report(_aligned_data()).ok is True

    def test_all_six_nan_refused(self):
        data = _aligned_data()
        for field in SIX_FIELDS:
            _set_all(data, field, float("nan"))
        assert _real_report(data).ok is False

    @pytest.mark.parametrize("field", SIX_FIELDS)
    def test_each_driver_nan_refused(self, field):
        data = _aligned_data()
        _set_all(data, field, float("nan"))
        assert _real_report(data).ok is False

    @pytest.mark.parametrize("field", SIX_FIELDS)
    def test_each_driver_positive_infinity_refused(self, field):
        data = _aligned_data()
        _set_all(data, field, float("inf"))
        assert _real_report(data).ok is False

    @pytest.mark.parametrize("field", SIX_FIELDS)
    def test_each_driver_negative_infinity_refused(self, field):
        data = _aligned_data()
        _set_all(data, field, float("-inf"))
        assert _real_report(data).ok is False

    @pytest.mark.parametrize("field", SIX_FIELDS)
    def test_each_missing_required_driver_refused(self, field):
        data = _aligned_data()
        _set_all(data, field, None)
        assert _real_report(data).ok is False

    @pytest.mark.parametrize("field", SIX_FIELDS)
    def test_each_malformed_driver_refused(self, field):
        data = _aligned_data()
        _set_all(data, field, "not-a-number")
        assert _real_report(data).ok is False

    def test_non_finite_sec_fact_refused(self):
        # A non-finite SEC fact must remain a refusal (SEC side, not just provider).
        payload = _aligned_payload()
        payload["facts"]["us-gaap"]["OperatingIncomeLoss"]["units"]["USD"][0]["val"] = float("nan")
        assert _real_report(_aligned_data(), payload).ok is False

    def test_empty_reconciliation_input_cannot_be_ok(self):
        data = _aligned_data()
        data.annual_income = []  # fewer than two periods → insufficient
        assert _real_report(data).ok is False

    def test_partial_drivers_cannot_claim_ok(self):
        data = _aligned_data()
        for field in ("depreciation_amortization", "income_tax", "capex", "change_in_nwc"):
            _set_all(data, field, None)
        assert _real_report(data).ok is False


# ===========================================================================
# Full-path boundary — no production qualification shortcut
# ===========================================================================
class TestFullPathBoundary:
    def test_ingest_sign_flip_is_reconciliation_refused(self):
        result = ingest_sec_evidence(
            _aligned_data(operating_income=-30_000_000_000.0),
            cutoff=t18.CUTOFF,
            client=_client(_aligned_payload()),
        )
        assert result.status is SecIngestionStatus.RECONCILIATION_REFUSED
        assert result.qualified is False

    def test_ingest_all_nan_is_reconciliation_refused(self):
        data = _aligned_data()
        for field in SIX_FIELDS:
            _set_all(data, field, float("nan"))
        result = ingest_sec_evidence(
            data, cutoff=t18.CUTOFF, client=_client(_aligned_payload())
        )
        assert result.status is SecIngestionStatus.RECONCILIATION_REFUSED
        assert result.qualified is False

    def test_ingest_positive_is_unqualified_never_qualified(self):
        result = ingest_sec_evidence(
            _aligned_data(), cutoff=t18.CUTOFF, client=_client(_aligned_payload())
        )
        assert result.status is SecIngestionStatus.EVIDENCE_READY_UNQUALIFIED
        assert result.qualified is False

    def test_build_qualification_context_without_evidence_is_fail_closed(self):
        # No context / snapshot / observations → UNAVAILABLE_NO_EVIDENCE. Ingestion
        # success alone never mints a production QUALIFIED context.
        built = build_qualification_context(
            t18._model_data(), ticker="AAPL", cutoff=t18.CUTOFF
        )
        assert built.status == "UNAVAILABLE_NO_EVIDENCE"
        assert built.status != "QUALIFIED"
