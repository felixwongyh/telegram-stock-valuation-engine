"""T39 — annual financial-evidence binding and status-taxonomy remediation.

These tests reproduce the T38 attacks (A-1) and pin the T39 amendments:

* A-1 — annual historical drivers (revenue, operating income, D&A, income tax,
  capex, change-in-NWC) must reconcile to the matching annual SEC 10-K fact
  before they can influence a SOLVED implied CAGR; a pre-context mutation is
  caught by reconciliation, a post-context mutation by the valuation-input
  digest.
* A-2 — ``NON_FINITE_PROJECTION`` only for genuine non-finite output,
  ``EVIDENCE_MISMATCH`` for digest/attestation/bound-input changes,
  ``HISTORICAL_INPUT_UNVERIFIED`` for missing/unreconciled history.
* A-3 — change-in-NWC derivation binding; debt/cash digest binding.
* A-4 — ``target_cik`` derived from ``data.cik`` with conflict rejection.

Governing principle: 宁可少一只 SOLVED，也不能多一只错误的 SOLVED。
No test weakens an existing gate; the test-only signer is used only to exercise
the model path and never as a claim of production provenance.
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
    select_annual_observation,
)
from config import SolverStatus
from tests.audit import test_t18_a04_valuation_qualification as t18


ANNUAL_DRIVERS = [
    "revenue",
    "depreciation_amortization",
    "income_tax",
    "change_in_nwc",
    "operating_income",
    "capex",
]


def _mutate_annual(data, field, factor=1.5):
    stmt = data.annual_income[0]
    setattr(stmt, field, getattr(stmt, field) * factor)


def _period(stmt):
    return date.fromisoformat(str(stmt.period_end)[:10])


# ===========================================================================
# A-1 — annual reconciliation (pre-context mutation)
# ===========================================================================

class TestA1AnnualMutationPreContext:
    @pytest.mark.parametrize("field", ANNUAL_DRIVERS)
    def test_mutated_annual_driver_is_refused(self, field):
        data = t18._model_data()
        # Annual SEC facts are built from the *original* values, then the
        # provider history is mutated. The context digest is computed from the
        # mutated data (so it is self-consistent); only annual reconciliation
        # can catch the divergence — exactly the T38 attack.
        original_annual = t18._annual_facts(data)
        _mutate_annual(data, field)
        ctx = t18._context(data=data, annual_facts=original_annual)
        result = t18._run(data, ctx)
        assert result.status is SolverStatus.HISTORICAL_INPUT_UNVERIFIED, (
            field,
            result.status,
            result.breakdown.get("evidence_validation_reasons"),
        )
        assert result.breakdown.get("fcf_source") in {
            "historical_input_unverified",
            "evidence_value_mismatch",
        }
        assert result.breakdown.get("final_status") != "SOLVED"

    def test_revenue_mutation_raises_explicit_annual_reason(self):
        data = t18._model_data()
        original_annual = t18._annual_facts(data)
        _mutate_annual(data, "revenue")
        ctx = t18._context(data=data, annual_facts=original_annual)
        result = t18._run(data, ctx)
        reasons = result.breakdown.get("evidence_validation_reasons") or []
        assert any("ANNUAL_METRIC_UNVERIFIED:REVENUE" in r for r in reasons)


class TestA1AnnualMutationPostContext:
    def test_post_context_annual_mutation_is_evidence_mismatch(self):
        data = t18._model_data()
        ctx = t18._context(data=data)
        _mutate_annual(data, "revenue")
        result = t18._run(data, ctx)
        assert result.status is SolverStatus.EVIDENCE_MISMATCH
        reasons = result.breakdown.get("evidence_validation_reasons") or []
        assert any(r.startswith("VALUATION_INPUT_DIGEST") for r in reasons)
        assert result.breakdown.get("final_status") != "SOLVED"


class TestA1AnnualEvidenceRequired:
    def test_positive_control_annual_reconciled_solves(self):
        # Correctly reconciled annual inputs still produce a valid solver SOLVED
        # under the test-only signer (this is NOT a production-readiness claim).
        data = t18._model_data()
        ctx = t18._context(data=data)
        result = t18._run(data, ctx)
        assert result.status is SolverStatus.SOLVED
        assert result.breakdown["evidence_qualification"]["ok"] is True

    def test_missing_annual_facts_refused(self):
        data = t18._model_data()
        ctx = t18._context(data=data, annual_facts={})
        result = t18._run(data, ctx)
        assert result.status is SolverStatus.HISTORICAL_INPUT_UNVERIFIED
        assert "ANNUAL_EVIDENCE_MISSING" in (result.breakdown.get("evidence_validation_reasons") or [])

    def test_annual_fact_for_wrong_period_refused(self):
        data = t18._model_data()
        original_annual = t18._annual_facts(data)
        # Drop the newest period's revenue fact so it cannot be matched.
        pe = _period(data.annual_income[0]).isoformat()
        key = f"annual:revenue:{pe}"
        original_annual.pop(key, None)
        ctx = t18._context(data=data, annual_facts=original_annual)
        result = t18._run(data, ctx)
        assert result.status is SolverStatus.HISTORICAL_INPUT_UNVERIFIED

    def test_fiscal_year_not_calendar_year_reconciles(self):
        # The synthetic history ends 2023-09-30 (a non-calendar fiscal year);
        # the positive control already proves period-end matching works.
        data = t18._model_data()
        assert _period(data.annual_income[0]).month == 9
        ctx = t18._context(data=data)
        assert t18._run(data, ctx).status is SolverStatus.SOLVED


# ===========================================================================
# A-1 — pure validator: period / currency / unit / concept identity
# ===========================================================================

def _obs(metric, *, value=100.0, concept, period_type="annual", period_end=None,
         currency="USD", unit="USD", cik="0000320193", accession="A-1",
         amended=False, dimensional=False, fiscal_year=None):
    return MetricObservation(
        metric=metric, value=value, concept=concept, period_type=period_type,
        period_end=period_end, currency=currency, unit=unit, cik=cik,
        accession=accession, amended=amended, dimensional=dimensional,
        fiscal_year=fiscal_year,
    )


class TestA1PureValidatorAnnual:
    def test_annual_reconciles(self):
        pe = date(2023, 9, 30)
        prov = _obs(CanonicalMetric.REVENUE, concept="", period_end=pe)
        sec = _obs(CanonicalMetric.REVENUE, concept="Revenues", period_end=pe)
        assert reconcile_metric(prov, sec).status is MetricReconciliationStatus.RECONCILED

    def test_quarterly_fact_is_not_annual(self):
        pe = date(2023, 9, 30)
        prov = _obs(CanonicalMetric.REVENUE, concept="", period_end=pe, period_type="annual")
        sec = _obs(CanonicalMetric.REVENUE, concept="Revenues", period_end=pe, period_type="quarterly")
        assert reconcile_metric(prov, sec).status is MetricReconciliationStatus.PERIOD_MISMATCH

    def test_wrong_period_end_is_not_selected(self):
        sec = _obs(CanonicalMetric.REVENUE, concept="Revenues", period_end=date(2022, 9, 30))
        assert select_annual_observation(
            [sec], CanonicalMetric.REVENUE, period_end=date(2023, 9, 30)
        ) is None

    def test_currency_mismatch(self):
        pe = date(2023, 9, 30)
        prov = _obs(CanonicalMetric.REVENUE, concept="", period_end=pe)
        sec = _obs(CanonicalMetric.REVENUE, concept="Revenues", period_end=pe, currency="EUR")
        assert reconcile_metric(prov, sec).status is MetricReconciliationStatus.CURRENCY_MISMATCH

    def test_unit_mismatch(self):
        pe = date(2023, 9, 30)
        prov = _obs(CanonicalMetric.REVENUE, concept="", period_end=pe)
        sec = _obs(CanonicalMetric.REVENUE, concept="Revenues", period_end=pe, unit="shares")
        assert reconcile_metric(prov, sec).status is MetricReconciliationStatus.UNIT_MISMATCH

    def test_pretax_substituted_for_operating_income(self):
        pe = date(2023, 9, 30)
        prov = _obs(CanonicalMetric.OPERATING_INCOME, concept="", period_end=pe)
        sec = _obs(
            CanonicalMetric.OPERATING_INCOME,
            concept="IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
            period_end=pe,
        )
        assert reconcile_metric(prov, sec).status is MetricReconciliationStatus.CONCEPT_SUBSTITUTION

    def test_issuer_mismatch(self):
        pe = date(2023, 9, 30)
        prov = _obs(CanonicalMetric.REVENUE, concept="", period_end=pe, cik="0000320193")
        sec = _obs(CanonicalMetric.REVENUE, concept="Revenues", period_end=pe, cik="0000000001")
        assert reconcile_metric(prov, sec).status is MetricReconciliationStatus.ISSUER_MISMATCH

    def test_accession_mismatch(self):
        pe = date(2023, 9, 30)
        prov = _obs(CanonicalMetric.REVENUE, concept="", period_end=pe)
        sec = _obs(CanonicalMetric.REVENUE, concept="Revenues", period_end=pe, accession="B-2")
        assert reconcile_metric(prov, sec, expected_accession="A-1").status is \
            MetricReconciliationStatus.ACCESSION_MISMATCH

    def test_amended_filing_rejected_when_original_expected(self):
        pe = date(2023, 9, 30)
        prov = _obs(CanonicalMetric.REVENUE, concept="", period_end=pe)
        sec = _obs(CanonicalMetric.REVENUE, concept="Revenues", period_end=pe, amended=True)
        assert reconcile_metric(prov, sec).status is MetricReconciliationStatus.AMENDED_FILING_MISMATCH

    def test_dimensional_fact_rejected(self):
        pe = date(2023, 9, 30)
        prov = _obs(CanonicalMetric.REVENUE, concept="", period_end=pe)
        sec = _obs(CanonicalMetric.REVENUE, concept="Revenues", period_end=pe, dimensional=True)
        assert reconcile_metric(prov, sec).status is \
            MetricReconciliationStatus.DIMENSIONAL_CONTEXT_INVALID


# ===========================================================================
# A-2 — status taxonomy
# ===========================================================================

class TestA2StatusTaxonomy:
    def test_genuine_non_finite_projection_is_non_finite_status(self):
        from models.reverse_dcf import ReverseDCFModel

        data = t18._model_data()
        model = ReverseDCFModel()
        _, status, _, _ = model._solve_revenue_cagr(
            data, t18._profile(), float("nan"), 0.09, 0.025, 5
        )
        assert status is SolverStatus.NON_FINITE_PROJECTION

    def test_evidence_digest_mismatch_is_evidence_mismatch_not_non_finite(self):
        data = t18._model_data()
        ctx = t18._context(data=data)
        data.annual_income[0].revenue *= 1.5
        result = t18._run(data, ctx)
        assert result.status is SolverStatus.EVIDENCE_MISMATCH
        assert result.status is not SolverStatus.NON_FINITE_PROJECTION
        assert result.status.value != SolverStatus.DATA_QUALITY_ERROR.value

    def test_invalid_attestation_is_evidence_mismatch(self):
        data = t18._model_data()
        ctx = t18._context(data=data)
        object.__setattr__(ctx, "provenance_attestation", None)
        result = t18._run(data, ctx)
        assert result.status is SolverStatus.EVIDENCE_MISMATCH

    def test_missing_annual_fact_is_historical_input_unverified(self):
        data = t18._model_data()
        ctx = t18._context(data=data, annual_facts={})
        result = t18._run(data, ctx)
        assert result.status is SolverStatus.HISTORICAL_INPUT_UNVERIFIED

    def test_annual_provider_divergence_is_historical_input_unverified(self):
        data = t18._model_data()
        original_annual = t18._annual_facts(data)
        _mutate_annual(data, "revenue")
        ctx = t18._context(data=data, annual_facts=original_annual)
        assert t18._run(data, ctx).status is SolverStatus.HISTORICAL_INPUT_UNVERIFIED

    def test_negative_base_fcf_and_capex_cycle(self):
        from models.reverse_dcf import classify_economic_refusal

        assert classify_economic_refusal(["positive_base_fcf"]) is \
            SolverStatus.NEGATIVE_BASE_FCF_CAPEX_CYCLE

    def test_statuses_are_distinct(self):
        values = {
            SolverStatus.NON_FINITE_PROJECTION.value,
            SolverStatus.EVIDENCE_MISMATCH.value,
            SolverStatus.HISTORICAL_INPUT_UNVERIFIED.value,
            SolverStatus.FCF_RECONCILIATION_UNCERTAINTY.value,
            SolverStatus.NEGATIVE_BASE_FCF_CAPEX_CYCLE.value,
        }
        assert len(values) == 5
        assert SolverStatus.EVIDENCE_MISMATCH.value != SolverStatus.NON_FINITE_PROJECTION.value

    def test_final_qualification_maps_new_statuses_to_data_error(self):
        from analysis.final_qualification import _DATA_ERROR_SOLVER_STATUSES

        assert SolverStatus.EVIDENCE_MISMATCH.value in _DATA_ERROR_SOLVER_STATUSES
        assert SolverStatus.NON_FINITE_PROJECTION.value in _DATA_ERROR_SOLVER_STATUSES
        assert SolverStatus.HISTORICAL_INPUT_UNVERIFIED.value in _DATA_ERROR_SOLVER_STATUSES


# ===========================================================================
# A-3 — NWC derivation binding; debt/cash digest binding
# ===========================================================================

class TestA3NwcAndDebtCash:
    def test_mutated_nwc_without_sec_fact_is_refused_by_derivation(self):
        data = t18._model_data()
        original_annual = t18._annual_facts(data)
        pe = _period(data.annual_income[0]).isoformat()
        # Remove the SEC NWC fact for the newest period so only the documented
        # derivation (NOPAT + D&A + capex − FCF) can verify it.
        for key in [k for k in original_annual if k.startswith("annual:change_in_nwc:") and pe in k]:
            original_annual.pop(key)
        _mutate_annual(data, "change_in_nwc")
        ctx = t18._context(data=data, annual_facts=original_annual)
        result = t18._run(data, ctx)
        assert result.status is SolverStatus.HISTORICAL_INPUT_UNVERIFIED
        reasons = result.breakdown.get("evidence_validation_reasons") or []
        assert any("CHANGE_IN_NWC" in r for r in reasons)

    def test_debt_mutation_after_context_is_evidence_mismatch(self):
        data = t18._model_data()
        ctx = t18._context(data=data)
        data.market.total_debt = (getattr(data.market, "total_debt", None) or 0.0) + 5e9
        result = t18._run(data, ctx)
        assert result.status is SolverStatus.EVIDENCE_MISMATCH

    def test_cash_mutation_after_context_is_evidence_mismatch(self):
        data = t18._model_data()
        ctx = t18._context(data=data)
        data.market.cash_and_equivalents = (
            (getattr(data.market, "cash_and_equivalents", None) or 0.0) + 5e9
        )
        result = t18._run(data, ctx)
        assert result.status is SolverStatus.EVIDENCE_MISMATCH

    def test_debt_cash_are_bound_into_the_digest(self):
        from analysis.evidence_context_builder import valuation_data_digest

        data = t18._model_data()
        before = valuation_data_digest(data, cutoff=t18.CUTOFF)
        data.market.total_debt = (getattr(data.market, "total_debt", None) or 0.0) + 1e9
        after = valuation_data_digest(data, cutoff=t18.CUTOFF)
        assert before != after


# ===========================================================================
# A-4 — target CIK derived from data.cik
# ===========================================================================

class TestA4CikHandling:
    def test_valid_cik_is_derived_and_qualified(self):
        data = t18._model_data()
        ctx = t18._context(data=data)
        built = build_qualification_context(
            data, cutoff=t18.CUTOFF, qualification_context=ctx
        )
        assert built.status == "QUALIFIED", built.reasons

    def test_missing_cik_is_rejected(self):
        data = t18._model_data()
        data.cik = None
        ctx = t18._context(data=data)
        built = build_qualification_context(
            data, cutoff=t18.CUTOFF, qualification_context=ctx
        )
        assert built.status == "REJECTED"
        assert "TARGET_CIK_MISSING" in built.reasons

    def test_conflicting_caller_cik_is_rejected(self):
        data = t18._model_data()
        ctx = t18._context(data=data)
        built = build_qualification_context(
            data, cutoff=t18.CUTOFF, target_cik="0000000001", qualification_context=ctx
        )
        assert built.status == "REJECTED"
        assert "TARGET_CIK_CONFLICT" in built.reasons

    def test_different_ticker_same_cik_is_rejected(self):
        data = t18._model_data()
        data.ticker = "MSFT"
        data.market.ticker = "MSFT"
        ctx = t18._context(data=data)  # context ticker is AAPL
        built = build_qualification_context(
            data, cutoff=t18.CUTOFF, qualification_context=ctx
        )
        assert built.status == "REJECTED"
        assert any("TICKER" in r for r in built.reasons)

    def test_cik_mutation_after_context_is_evidence_mismatch(self):
        data = t18._model_data()
        ctx = t18._context(data=data)
        data.cik = "0000000001"
        result = t18._run(data, ctx)
        assert result.status is SolverStatus.EVIDENCE_MISMATCH


# ===========================================================================
# Production path must remain fail-closed (no evidence => no SOLVED)
# ===========================================================================

class TestProductionFailClosed:
    def test_production_without_evidence_is_unqualified(self):
        from models.reverse_dcf import ReverseDCFModel

        data = t18._model_data()
        result = ReverseDCFModel().run(data, t18._profile(), valuation_cutoff=t18.CUTOFF)
        assert result.breakdown.get("final_status") == "UNQUALIFIED"
        # The solver may compute a value, but without evidence it is never a
        # qualified SOLVED.
        assert result.breakdown.get("final_status") != "SOLVED"
