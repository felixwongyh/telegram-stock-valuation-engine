"""T37 — R-1 material-metric qualification wiring tests.

These exercise the real ``build_qualification_context`` path: a caller-supplied
material-metric observation must reconcile to the provider value, and metric
substitution (pretax/net income labelled operating income) must be refused. They
do not rely on the pure validator alone.
"""

from __future__ import annotations

from datetime import date

from analysis.evidence_context_builder import (
    build_qualification_context,
    context_provenance_digest,
)
from data.filing_facts import FilingAvailabilityPolicy, FilingFactObservation, SecProvenance
from tests.audit import test_t18_a04_valuation_qualification as t18
from tests.support.t33_provenance import issue_context_attestation


def _resign(ctx):
    object.__setattr__(ctx, "provenance_digest", context_provenance_digest(ctx))
    object.__setattr__(ctx, "provenance_attestation", issue_context_attestation(ctx))


def _fact(*, concept, value, cik="0000320193", period_end=t18.PERIOD_END, form="10-K", unit="USD"):
    prov = SecProvenance(
        cik=cik,
        accession_number=t18.ACC,
        form=form,
        filed=t18.FILED,
        period_end=period_end,
        concept=concept,
        unit=unit,
        source_evidence_id="e",
        source_sha256=t18.SHA,
        taxonomy="us-gaap",
    )
    return FilingFactObservation(
        provenance=prov,
        value=float(value),
        availability=t18.FLOOR,
        availability_policy=FilingAvailabilityPolicy.CONSERVATIVE_NEXT_UTC_DAY,
    )


def _build(data, ctx):
    return build_qualification_context(
        data,
        cutoff=t18.CUTOFF,
        target_cik=data.cik,
        qualification_context=ctx,
    )


def test_positive_control_material_metrics_qualify():
    data = t18._model_data()
    built = _build(data, t18._context(data=data))
    assert built.status == "QUALIFIED", built.reasons


def test_pretax_substituted_for_operating_income_is_refused():
    data = t18._model_data()
    ctx = t18._context(data=data)
    oi = data.ttm.operating_income
    ctx.facts["operating_income"] = _fact(
        concept="IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
        value=oi,
    )
    ctx.mappings["operating_income"] = t18._mapping(
        "us-gaap:IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest"
    )
    _resign(ctx)
    built = _build(data, ctx)
    assert built.status == "REJECTED"
    assert any("OPERATING_INCOME:CONCEPT_SUBSTITUTION" in r for r in built.reasons), built.reasons


def test_material_operating_income_divergence_is_refused():
    data = t18._model_data()
    ctx = t18._context(data=data)
    # SEC operating income 10% below the provider value.
    ctx.facts["operating_income"] = _fact(
        concept="OperatingIncomeLoss", value=float(data.ttm.operating_income) * 0.90
    )
    _resign(ctx)
    built = _build(data, ctx)
    assert built.status == "REJECTED"
    assert any("OPERATING_INCOME:MATERIAL_DIVERGENCE" in r for r in built.reasons), built.reasons


def test_missing_material_metric_is_refused():
    data = t18._model_data()
    ctx = t18._context(data=data)
    ctx.facts.pop("operating_income", None)
    ctx.mappings.pop("operating_income", None)
    _resign(ctx)
    built = _build(data, ctx)
    assert built.status == "REJECTED"
    assert any("OPERATING_INCOME:UNAVAILABLE" in r for r in built.reasons), built.reasons


def test_material_metric_wrong_period_is_refused():
    data = t18._model_data()
    ctx = t18._context(data=data)
    ctx.facts["depreciation_amortization"] = _fact(
        concept="DepreciationDepletionAndAmortization",
        value=float(data.ttm.depreciation_amortization),
        period_end=date(2022, 12, 31),
    )
    _resign(ctx)
    built = _build(data, ctx)
    assert built.status == "REJECTED"
    assert any("PERIOD" in r for r in built.reasons), built.reasons


def test_material_metric_wrong_issuer_is_refused():
    data = t18._model_data()
    ctx = t18._context(data=data)
    ctx.facts["income_tax"] = _fact(
        concept="IncomeTaxExpenseBenefit",
        value=float(data.ttm.income_tax),
        cik="0000000001",
    )
    _resign(ctx)
    built = _build(data, ctx)
    assert built.status == "REJECTED"
    assert any("CIK" in r or "ISSUER" in r for r in built.reasons), built.reasons


def test_material_metric_currency_mismatch_is_refused():
    data = t18._model_data()
    ctx = t18._context(data=data)
    # Attest the tax fact in EUR while the provider TTM is USD.
    ctx.facts["income_tax"] = _fact(
        concept="IncomeTaxExpenseBenefit", value=float(data.ttm.income_tax), unit="EUR"
    )
    _resign(ctx)
    built = _build(data, ctx)
    assert built.status == "REJECTED"
    assert any("CURRENCY" in r or "UNIT" in r for r in built.reasons), built.reasons
