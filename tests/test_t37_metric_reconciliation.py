"""T37 — R-1 metric identity / SEC reconciliation tests.

These are pure, offline unit tests of ``analysis.metric_reconciliation``. They
use the T36 reproduced divergences (MSFT/NVDA/CAT/KO) as positive examples of
*material divergence* and of *pretax-income substitution* (NVDA), plus a matrix
of identity mismatches. None of them hardcodes a ticker into the validator.
"""

from __future__ import annotations

from datetime import date

import pytest

from analysis.metric_reconciliation import (
    CanonicalMetric,
    MetricObservation,
    MetricReconciliationStatus,
    concept_metric,
    detect_operating_income_substitution,
    reconcile_metric,
)

END = date(2024, 12, 31)


def _obs(metric, value, concept, *, period_type="annual", end=END, cik="320193",
         accession="0000320193-25-000001", currency="USD", unit="USD",
         fiscal_year=2024, dimensional=False, amended=False):
    return MetricObservation(
        metric=metric, value=value, concept=concept, period_type=period_type,
        period_end=end, currency=currency, unit=unit, cik=cik,
        accession=accession, fiscal_year=fiscal_year, dimensional=dimensional,
        amended=amended,
    )


# --------------------------------------------------------------------------
# Concept identity
# --------------------------------------------------------------------------
def test_concept_metric_maps_known_concepts():
    assert concept_metric("us-gaap:OperatingIncomeLoss") is CanonicalMetric.OPERATING_INCOME
    assert concept_metric("NetIncomeLoss") is CanonicalMetric.NET_INCOME
    assert concept_metric("IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest") is CanonicalMetric.PRETAX_INCOME
    assert concept_metric("TotallyMadeUpConcept") is None


def test_reconciled_positive_control():
    prov = _obs(CanonicalMetric.OPERATING_INCOME, 1000.0, "")
    sec = _obs(CanonicalMetric.OPERATING_INCOME, 1000.0, "OperatingIncomeLoss")
    rec = reconcile_metric(prov, sec)
    assert rec.status is MetricReconciliationStatus.RECONCILED
    assert rec.verified


# --------------------------------------------------------------------------
# T36 R-1: provider/SEC material divergence (real reproduced values)
# --------------------------------------------------------------------------
@pytest.mark.parametrize("provider,sec_value,label", [
    (168_985_000_000.0, 155_237_000_000.0, "MSFT +8.86%"),
    (141_709_000_000.0, 130_387_000_000.0, "NVDA +8.68%"),
    (12_043_000_000.0, 11_151_000_000.0, "CAT +8.00%"),
    (17_652_000_000.0, 13_762_000_000.0, "KO +28.27%"),
])
def test_t36_operating_income_divergences_are_material(provider, sec_value, label):
    prov = _obs(CanonicalMetric.OPERATING_INCOME, provider, "")
    sec = _obs(CanonicalMetric.OPERATING_INCOME, sec_value, "OperatingIncomeLoss")
    rec = reconcile_metric(prov, sec)
    assert rec.status is MetricReconciliationStatus.MATERIAL_DIVERGENCE, label
    assert rec.relative_divergence is not None and rec.relative_divergence > 0.02


def test_nvda_provider_operating_income_is_actually_pretax():
    # NVDA provider OI 141.709B; SEC OperatingIncomeLoss 130.387B; SEC pretax 141.450B
    rec = detect_operating_income_substitution(
        provider_value=141_709_000_000.0,
        operating_income=_obs(CanonicalMetric.OPERATING_INCOME, 130_387_000_000.0, "OperatingIncomeLoss"),
        pretax_income=_obs(CanonicalMetric.PRETAX_INCOME, 141_450_000_000.0,
                           "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest"),
    )
    assert rec.status is MetricReconciliationStatus.CONCEPT_SUBSTITUTION
    assert "pretax" in rec.detail.lower()


def test_pretax_concept_attested_as_operating_income_is_refused():
    # A caller supplies the pretax fact but labels the metric operating_income.
    prov = _obs(CanonicalMetric.OPERATING_INCOME, 141_450_000_000.0, "")
    sec = _obs(CanonicalMetric.OPERATING_INCOME, 141_450_000_000.0,
               "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest")
    rec = reconcile_metric(prov, sec)
    assert rec.status is MetricReconciliationStatus.CONCEPT_SUBSTITUTION


def test_net_income_concept_attested_as_operating_income_is_refused():
    prov = _obs(CanonicalMetric.OPERATING_INCOME, 120_067_000_000.0, "")
    sec = _obs(CanonicalMetric.OPERATING_INCOME, 120_067_000_000.0, "NetIncomeLoss")
    rec = reconcile_metric(prov, sec)
    assert rec.status is MetricReconciliationStatus.CONCEPT_SUBSTITUTION


def test_unrecognised_concept_is_refused():
    prov = _obs(CanonicalMetric.OPERATING_INCOME, 1.0, "")
    sec = _obs(CanonicalMetric.OPERATING_INCOME, 1.0, "SomethingElseEntirely")
    rec = reconcile_metric(prov, sec)
    assert rec.status is MetricReconciliationStatus.CONCEPT_UNRECOGNISED


# --------------------------------------------------------------------------
# Identity mismatches
# --------------------------------------------------------------------------
def test_wrong_issuer_cik():
    prov = _obs(CanonicalMetric.REVENUE, 100.0, "", cik="111")
    sec = _obs(CanonicalMetric.REVENUE, 100.0, "Revenues", cik="222")
    assert reconcile_metric(prov, sec).status is MetricReconciliationStatus.ISSUER_MISMATCH


def test_wrong_accession_when_expected():
    prov = _obs(CanonicalMetric.REVENUE, 100.0, "")
    sec = _obs(CanonicalMetric.REVENUE, 100.0, "Revenues", accession="ACC-1")
    rec = reconcile_metric(prov, sec, expected_accession="ACC-2")
    assert rec.status is MetricReconciliationStatus.ACCESSION_MISMATCH


def test_period_mismatch_annual_vs_quarterly():
    prov = _obs(CanonicalMetric.REVENUE, 100.0, "", period_type="annual")
    sec = _obs(CanonicalMetric.REVENUE, 100.0, "Revenues", period_type="quarterly")
    assert reconcile_metric(prov, sec).status is MetricReconciliationStatus.PERIOD_MISMATCH


def test_period_mismatch_annual_vs_ytd():
    prov = _obs(CanonicalMetric.REVENUE, 100.0, "", period_type="annual")
    sec = _obs(CanonicalMetric.REVENUE, 100.0, "Revenues", period_type="ytd")
    assert reconcile_metric(prov, sec).status is MetricReconciliationStatus.PERIOD_MISMATCH


def test_period_end_mismatch():
    prov = _obs(CanonicalMetric.REVENUE, 100.0, "", end=date(2024, 12, 31))
    sec = _obs(CanonicalMetric.REVENUE, 100.0, "Revenues", end=date(2023, 12, 31))
    assert reconcile_metric(prov, sec).status is MetricReconciliationStatus.PERIOD_MISMATCH


def test_currency_mismatch():
    prov = _obs(CanonicalMetric.REVENUE, 100.0, "", currency="USD")
    sec = _obs(CanonicalMetric.REVENUE, 100.0, "Revenues", currency="EUR")
    assert reconcile_metric(prov, sec).status is MetricReconciliationStatus.CURRENCY_MISMATCH


def test_unit_mismatch():
    prov = _obs(CanonicalMetric.REVENUE, 100.0, "", unit="USD")
    sec = _obs(CanonicalMetric.REVENUE, 100.0, "Revenues", unit="shares")
    assert reconcile_metric(prov, sec).status is MetricReconciliationStatus.UNIT_MISMATCH


def test_amended_filing_mismatch():
    prov = _obs(CanonicalMetric.REVENUE, 100.0, "")
    sec = _obs(CanonicalMetric.REVENUE, 100.0, "Revenues", amended=True)
    rec = reconcile_metric(prov, sec, expected_original_filing=True)
    assert rec.status is MetricReconciliationStatus.AMENDED_FILING_MISMATCH


def test_dimensional_context_is_refused():
    prov = _obs(CanonicalMetric.REVENUE, 100.0, "")
    sec = _obs(CanonicalMetric.REVENUE, 100.0, "Revenues", dimensional=True)
    assert reconcile_metric(prov, sec).status is MetricReconciliationStatus.DIMENSIONAL_CONTEXT_INVALID


def test_unavailable_sec_fact_is_a_refusal():
    prov = _obs(CanonicalMetric.OPERATING_INCOME, 100.0, "")
    rec = reconcile_metric(prov, None)
    assert rec.status is MetricReconciliationStatus.UNAVAILABLE
    assert not rec.verified


def test_capex_sign_convention_reconciles_on_magnitude():
    # Provider stores capex negative, SEC is a positive payment magnitude.
    prov = _obs(CanonicalMetric.CAPEX, -2_821_000_000.0, "")
    sec = _obs(CanonicalMetric.CAPEX, 2_821_000_000.0,
               "PaymentsToAcquirePropertyPlantAndEquipment")
    assert reconcile_metric(prov, sec).status is MetricReconciliationStatus.RECONCILED


def test_capex_definition_difference_is_material():
    # CAT: provider 4.286B vs SEC 2.821B -> definitional difference, not sign.
    prov = _obs(CanonicalMetric.CAPEX, -4_286_000_000.0, "")
    sec = _obs(CanonicalMetric.CAPEX, 2_821_000_000.0,
               "PaymentsToAcquirePropertyPlantAndEquipment")
    assert reconcile_metric(prov, sec).status is MetricReconciliationStatus.MATERIAL_DIVERGENCE


def _ns_data(**ttm_kw):
    from types import SimpleNamespace
    base = dict(operating_income=141_709_000_000.0, depreciation_amortization=None,
                income_tax=None, capex=None, period_end="2024-12-31", currency="USD")
    base.update(ttm_kw)
    return SimpleNamespace(ttm=SimpleNamespace(**base), cik="1045810")


def test_production_reconciliation_flags_divergent_operating_income():
    from analysis.metric_reconciliation import reconcile_provider_against_observations

    data = _ns_data()
    obs = [_obs(CanonicalMetric.OPERATING_INCOME, 130_387_000_000.0, "OperatingIncomeLoss",
                end=date(2024, 12, 31), cik="1045810")]
    report = reconcile_provider_against_observations(data, obs)
    assert not report.ok
    assert any("OPERATING_INCOME:MATERIAL_DIVERGENCE" in c for c in report.reason_codes())


def test_production_reconciliation_refuses_pretax_only_observation():
    from analysis.metric_reconciliation import reconcile_provider_against_observations

    data = _ns_data()
    # Only a pretax fact is supplied for the operating-income metric.
    obs = [_obs(CanonicalMetric.OPERATING_INCOME, 141_450_000_000.0,
                "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
                end=date(2024, 12, 31), cik="1045810")]
    report = reconcile_provider_against_observations(data, obs)
    assert not report.ok
    assert any("OPERATING_INCOME:UNAVAILABLE" in c for c in report.reason_codes())


def test_production_reconciliation_accepts_matching_operating_income():
    from analysis.metric_reconciliation import reconcile_provider_against_observations

    data = _ns_data()
    obs = [_obs(CanonicalMetric.OPERATING_INCOME, 141_709_000_000.0, "OperatingIncomeLoss",
                end=date(2024, 12, 31), cik="1045810")]
    report = reconcile_provider_against_observations(data, obs)
    assert report.ok
