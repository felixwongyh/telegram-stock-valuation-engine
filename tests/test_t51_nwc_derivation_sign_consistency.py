"""T51 — sign-consistent change-in-NWC derivation fallback (T50 RA-A).

The annual reconciler derives ``change_in_nwc`` (``infer_change_in_nwc``:
``NOPAT + D&A + capex − FCF``) when the SEC payload carries no NWC fact. That
derivation is a *signed* model input; the old ``_values_close`` compared
``|a| == |b|`` so a sign flip reconciled. These tests pin the signed policy.

Governing rule: 宁可少一只 SOLVED，也不能多一只错误的 SOLVED.
"""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace

from analysis.evidence_context_builder import (
    _reconcile_derived_nwc,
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
from tests.test_t47_sec_evidence_ingestion import CIK, _client, _fact, _payload

END = date(2024, 12, 31)
_ENDS = (date(2023, 9, 30), date(2022, 9, 30))

# The five annual drivers that reconcile 1:1 (so only NWC is under test).
_REV = 383_285_000_000.0
_OI = 114_301_000_000.0
_DA = 11_519_000_000.0
_TAX = 16_741_000_000.0
_CAPEX = 10_959_000_000.0  # positive magnitude (SEC payment convention)

_UNSET = object()


def _fcf_for_target_nwc(target: float) -> float:
    """FCF that makes ``infer_change_in_nwc`` return exactly ``target``."""
    tr = _TAX / _OI  # matches effective_tax_rate (0 <= tr <= 0.5)
    nopat = _OI * (1.0 - tr)
    return nopat + _DA - abs(_CAPEX) - target


def _stmt(end: date, *, provider_nwc, target_nwc=0.0, fcf=_UNSET) -> SimpleNamespace:
    return SimpleNamespace(
        period_end=end.isoformat(),
        currency="USD",
        revenue=_REV,
        operating_income=_OI,
        depreciation_amortization=_DA,
        income_tax=_TAX,
        capex=_CAPEX,
        change_in_nwc=provider_nwc,
        free_cash_flow=_fcf_for_target_nwc(target_nwc) if fcf is _UNSET else fcf,
    )


def _data(*, provider_nwc, target_nwc=0.0, fcf=_UNSET) -> SimpleNamespace:
    return SimpleNamespace(
        annual_income=[
            _stmt(e, provider_nwc=provider_nwc, target_nwc=target_nwc, fcf=fcf)
            for e in _ENDS
        ],
        cik=CIK,
        ttm=SimpleNamespace(currency="USD"),
    )


def _payload_without_nwc():
    """SEC payload with the five material drivers but NO change-in-NWC fact."""
    facts = []
    for end in _ENDS:
        for concept, value in (
            ("Revenues", _REV),
            ("OperatingIncomeLoss", _OI),
            ("DepreciationDepletionAndAmortization", _DA),
            ("IncomeTaxExpenseBenefit", _TAX),
            ("PaymentsToAcquirePropertyPlantAndEquipment", _CAPEX),
        ):
            facts.append(_fact(concept, value, end))
    return _payload(facts)


def _ctx_from_payload(payload):
    out = _client(payload).fetch_companyfacts(CIK)
    ex = extract_facts(
        payload,
        source_evidence_id=out.source_id,
        source_sha256=out.sha256,
        expected_cik=CIK,
    )
    return _reconciliation_context(_select_annual(ex.observations), None)


def _real_report(data, payload=None):
    return reconcile_annual_history_for_context(
        data, _ctx_from_payload(payload or _payload_without_nwc())
    )


def _nwc_rows(report):
    return [r for r in report.reconciliations if r.metric is CanonicalMetric.CHANGE_IN_NWC]


# ===========================================================================
# Direct unit tests — _reconcile_derived_nwc (signed policy)
# ===========================================================================
class TestDerivedNwcDirect:
    def test_positive_provider_positive_derived_reconciles(self):
        rec = _reconcile_derived_nwc(1_000_000_000.0, 1_000_000_000.0, END)
        assert rec is not None and rec.status is MetricReconciliationStatus.RECONCILED

    def test_negative_provider_negative_derived_reconciles(self):
        rec = _reconcile_derived_nwc(-1_000_000_000.0, -1_000_000_000.0, END)
        assert rec is not None and rec.status is MetricReconciliationStatus.RECONCILED

    def test_zero_versus_zero_reconciles(self):
        rec = _reconcile_derived_nwc(0.0, 0.0, END)
        assert rec is not None and rec.status is MetricReconciliationStatus.RECONCILED

    def test_small_difference_within_tolerance_reconciles(self):
        rec = _reconcile_derived_nwc(1_005_000_000.0, 1_000_000_000.0, END)
        assert rec is not None and rec.status is MetricReconciliationStatus.RECONCILED

    def test_same_sign_beyond_tolerance_is_material_divergence(self):
        rec = _reconcile_derived_nwc(1_050_000_000.0, 1_000_000_000.0, END)
        assert rec is not None and rec.status is MetricReconciliationStatus.MATERIAL_DIVERGENCE

    def test_positive_provider_negative_derived_is_sign_mismatch(self):
        rec = _reconcile_derived_nwc(1_000_000_000.0, -1_000_000_000.0, END)
        assert rec is not None and rec.status is MetricReconciliationStatus.SIGN_MISMATCH

    def test_negative_provider_positive_derived_is_sign_mismatch(self):
        rec = _reconcile_derived_nwc(-1_000_000_000.0, 1_000_000_000.0, END)
        assert rec is not None and rec.status is MetricReconciliationStatus.SIGN_MISMATCH

    def test_positive_vs_negative_within_old_magnitude_tolerance_is_sign_mismatch(self):
        # |1.005B| vs |-1.0B| differs by 0.5% — the OLD magnitude rule accepted it.
        rec = _reconcile_derived_nwc(1_005_000_000.0, -1_000_000_000.0, END)
        assert rec is not None and rec.status is MetricReconciliationStatus.SIGN_MISMATCH

    def test_negative_vs_positive_within_old_magnitude_tolerance_is_sign_mismatch(self):
        rec = _reconcile_derived_nwc(-1_005_000_000.0, 1_000_000_000.0, END)
        assert rec is not None and rec.status is MetricReconciliationStatus.SIGN_MISMATCH

    def test_zero_versus_nonzero_refused(self):
        rec = _reconcile_derived_nwc(0.0, 1_000_000_000.0, END)
        assert rec is not None and rec.status is MetricReconciliationStatus.SIGN_MISMATCH

    def test_nonzero_versus_zero_refused(self):
        rec = _reconcile_derived_nwc(1_000_000_000.0, 0.0, END)
        assert rec is not None and rec.status is MetricReconciliationStatus.SIGN_MISMATCH

    def test_missing_derivation_returns_none(self):
        assert _reconcile_derived_nwc(1_000_000_000.0, None, END) is None

    def test_non_finite_provider_refused(self):
        rec = _reconcile_derived_nwc(float("nan"), 1_000_000_000.0, END)
        assert rec is not None and rec.status is MetricReconciliationStatus.UNAVAILABLE
        assert "NON_FINITE" in rec.detail

    def test_non_finite_derived_refused(self):
        rec = _reconcile_derived_nwc(1_000_000_000.0, float("inf"), END)
        assert rec is not None and rec.status is MetricReconciliationStatus.UNAVAILABLE
        assert "NON_FINITE" in rec.detail

    def test_malformed_derived_refused(self):
        rec = _reconcile_derived_nwc(1_000_000_000.0, "not-a-number", END)
        assert rec is not None and rec.status is MetricReconciliationStatus.UNAVAILABLE
        assert "MALFORMED" in rec.detail


# ===========================================================================
# Annual end-to-end — real reconcile_annual_history_for_context (no NWC fact)
# ===========================================================================
class TestDerivedNwcAnnualEndToEnd:
    def test_positive_control_reconciles(self):
        report = _real_report(_data(provider_nwc=1_000_000_000.0, target_nwc=1_000_000_000.0))
        assert report.ok is True
        rows = _nwc_rows(report)
        assert rows and rows[0].status is MetricReconciliationStatus.RECONCILED

    def test_negative_control_reconciles(self):
        report = _real_report(_data(provider_nwc=-1_000_000_000.0, target_nwc=-1_000_000_000.0))
        assert report.ok is True

    def test_sign_flip_positive_provider_negative_derived_refused(self):
        report = _real_report(_data(provider_nwc=1_000_000_000.0, target_nwc=-1_000_000_000.0))
        assert report.ok is False
        assert _nwc_rows(report)[0].status is MetricReconciliationStatus.SIGN_MISMATCH

    def test_sign_flip_within_old_magnitude_tolerance_refused(self):
        report = _real_report(_data(provider_nwc=1_005_000_000.0, target_nwc=-1_000_000_000.0))
        assert report.ok is False
        assert _nwc_rows(report)[0].status is MetricReconciliationStatus.SIGN_MISMATCH

    def test_zero_versus_zero_annual_reconciles(self):
        report = _real_report(_data(provider_nwc=0.0, target_nwc=0.0))
        assert report.ok is True

    def test_zero_versus_nonzero_annual_refused(self):
        report = _real_report(_data(provider_nwc=0.0, target_nwc=1_000_000_000.0))
        assert report.ok is False
        assert _nwc_rows(report)[0].status is MetricReconciliationStatus.SIGN_MISMATCH

    def test_missing_derivation_inputs_refused(self):
        # free_cash_flow is absent → infer_change_in_nwc returns None → refusal.
        report = _real_report(_data(provider_nwc=1_000_000_000.0, fcf=None))
        assert report.ok is False
        assert _nwc_rows(report)[0].status is MetricReconciliationStatus.UNAVAILABLE

    def test_malformed_derivation_inputs_refused(self):
        report = _real_report(_data(provider_nwc=1_000_000_000.0, fcf="not-a-number"))
        assert report.ok is False
        assert _nwc_rows(report)[0].status is MetricReconciliationStatus.UNAVAILABLE

    def test_non_finite_derived_refused(self):
        report = _real_report(_data(provider_nwc=1_000_000_000.0, fcf=float("inf")))
        assert report.ok is False
        assert _nwc_rows(report)[0].status is MetricReconciliationStatus.UNAVAILABLE


# ===========================================================================
# Existing behaviours must remain unchanged
# ===========================================================================
class TestExistingBehaviourPreserved:
    def _obs(self, metric, value, concept):
        return MetricObservation(
            metric=metric, value=value, concept=concept, period_type="annual",
            period_end=END, currency="USD", unit="USD", cik="320193", fiscal_year=None,
        )

    def test_direct_sec_nwc_observation_reconciles_same_sign(self):
        rec = reconcile_metric(
            self._obs(CanonicalMetric.CHANGE_IN_NWC, 1_000_000_000.0, ""),
            self._obs(CanonicalMetric.CHANGE_IN_NWC, 1_000_000_000.0,
                      "IncreaseDecreaseInOperatingCapital"),
        )
        assert rec.status is MetricReconciliationStatus.RECONCILED

    def test_direct_sec_nwc_sign_flip_refused(self):
        rec = reconcile_metric(
            self._obs(CanonicalMetric.CHANGE_IN_NWC, 1_000_000_000.0, ""),
            self._obs(CanonicalMetric.CHANGE_IN_NWC, -1_000_000_000.0,
                      "IncreaseDecreaseInOperatingCapital"),
        )
        assert rec.status is MetricReconciliationStatus.SIGN_MISMATCH

    def test_capex_magnitude_convention_unchanged(self):
        rec = reconcile_metric(
            self._obs(CanonicalMetric.CAPEX, -10_959_000_000.0, ""),
            self._obs(CanonicalMetric.CAPEX, 10_959_000_000.0,
                      "PaymentsToAcquirePropertyPlantAndEquipment"),
        )
        assert rec.status is MetricReconciliationStatus.RECONCILED


# ===========================================================================
# End-to-end boundaries — a sign mismatch never becomes a qualified result
# ===========================================================================
class TestEndToEndBoundaries:
    def test_ingest_sign_flip_is_reconciliation_refused(self):
        result = ingest_sec_evidence(
            _data(provider_nwc=1_000_000_000.0, target_nwc=-1_000_000_000.0),
            cutoff=t18.CUTOFF,
            client=_client(_payload_without_nwc()),
        )
        assert result.status is SecIngestionStatus.RECONCILIATION_REFUSED
        assert result.qualified is False

    def test_ingest_positive_is_unqualified_never_qualified(self):
        result = ingest_sec_evidence(
            _data(provider_nwc=1_000_000_000.0, target_nwc=1_000_000_000.0),
            cutoff=t18.CUTOFF,
            client=_client(_payload_without_nwc()),
        )
        assert result.status is SecIngestionStatus.EVIDENCE_READY_UNQUALIFIED
        assert result.qualified is False
        assert result.reconciliation["annual"]["ok"] is True

    def test_build_qualification_context_without_evidence_fail_closed(self):
        built = build_qualification_context(
            t18._model_data(), ticker="AAPL", cutoff=t18.CUTOFF
        )
        assert built.status == "UNAVAILABLE_NO_EVIDENCE"
        assert built.status != "QUALIFIED"
