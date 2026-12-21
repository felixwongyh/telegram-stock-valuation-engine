"""T144 — isolated TTM FCF composer tests (synthetic fixtures only; not production evidence)."""
from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, timedelta, timezone

from analysis.fcf_composer import compose_ttm_fcf
from analysis.nwc_derivation import NWCResult
from analysis.ttm_composer import TTMAggregate

_UTC = timezone.utc
_PS = date(2023, 9, 30)
_PE = date(2024, 9, 28)
_AS_OF = datetime(2024, 11, 1, tzinfo=_UTC)


def _ttm(concept, value, *, cik="320193", unit="USD", ps=_PS, pe=_PE, avail=None, derived=True, acc=None):
    return TTMAggregate(
        cik=cik, concept=concept, unit=unit, period_start=ps, period_end=pe, value=value,
        fiscal_quarters=((2024, 1), (2024, 2), (2024, 3), (2024, 4)),
        source_accessions=(acc or f"acc-{concept}",),
        availability=avail or datetime(pe.year, pe.month, pe.day, tzinfo=_UTC),
        aggregation_method="sum_four_consecutive_quarters", derived=derived, derived_quarters=(),
    )


def _nwc(*, delta=50.0, cur=1050.0, prev=1000.0, cur_end=_PE, prev_end=None,
         currency="USD", avail=None, ok=True, derived=True):
    return NWCResult(
        ok=ok, current_nwc=cur, previous_nwc=prev, delta_nwc=delta,
        current_period_end=cur_end,
        previous_period_end=(prev_end if prev_end is not None else _PS - timedelta(days=1)),
        currency=currency, unit=currency, source_accessions=("nwc-acc",),
        availability=avail or datetime(_PE.year, _PE.month, _PE.day, tzinfo=_UTC),
        derived=derived,
    )


def _inputs(**overrides):
    base = dict(
        ebit=_ttm("OperatingIncomeLoss", 1000.0),
        da=_ttm("DepreciationDepletionAndAmortization", 200.0),
        capex=_ttm("PaymentsToAcquirePropertyPlantAndEquipment", 150.0),
        income_tax=_ttm("IncomeTaxExpenseBenefit", 210.0),
        pretax_income=_ttm("IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest", 1000.0),
        nwc=_nwc(),
    )
    base.update(overrides)
    return base


def _compose(**overrides):
    kw = _inputs(**overrides)
    kw["as_of"] = _AS_OF
    return compose_ttm_fcf(**kw)


class TestPositive:
    def test_valid_fcf(self):
        r = _compose()
        assert r.ok is True and r.reasons == ()
        # tax_rate=0.21; NOPAT=790; FCF=790+200-150-50=790
        assert abs(r.tax_rate - 0.21) < 1e-12
        assert r.nopat == 790.0 and r.free_cash_flow == 790.0
        assert r.period_start == _PS and r.period_end == _PE
        assert r.derived is True and r.formula == "nopat_plus_da_minus_capex_minus_delta_nwc"

    def test_nopat(self):
        r = _compose(ebit=_ttm("OperatingIncomeLoss", 500.0))
        assert r.nopat == 500.0 * 0.79

    def test_negative_capex_refused(self):
        r = _compose(capex=_ttm("PaymentsToAcquirePropertyPlantAndEquipment", -50.0))
        assert r.ok is False and r.reasons == ("CAPEX_SIGN_AMBIGUOUS",)

    def test_negative_delta_nwc_sign_preserved(self):
        r = _compose(nwc=_nwc(delta=-50.0))
        assert r.ok is True and r.free_cash_flow == 790.0 + 200.0 - 150.0 - (-50.0)

    def test_latest_availability(self):
        r = _compose(da=_ttm("DepreciationDepletionAndAmortization", 200.0,
                             avail=datetime(2024, 10, 20, tzinfo=_UTC)))
        assert r.ok is True and r.availability == datetime(2024, 10, 20, tzinfo=_UTC)

    def test_lineage_and_derived(self):
        r = _compose()
        assert r.ok is True and "nwc-acc" in r.source_accessions
        assert "NWC" in r.derived_inputs and "EBIT" in r.derived_inputs

    def test_no_trust_or_qualification(self):
        r = _compose()
        assert not hasattr(r, "attestation") and not hasattr(r, "signature")
        assert not hasattr(r, "qualification") and not hasattr(r, "solved")


class TestTaxRefusals:
    def test_missing_income_tax(self):
        r = _compose(income_tax=None)
        assert r.ok is False and r.reasons == ("MISSING_INCOME_TAX",)

    def test_missing_pretax(self):
        r = _compose(pretax_income=None)
        assert r.ok is False and r.reasons == ("MISSING_PRETAX",)

    def test_zero_pretax(self):
        r = _compose(pretax_income=_ttm("X", 0.0))
        assert r.ok is False and r.reasons == ("PRETAX_NON_POSITIVE",)

    def test_negative_pretax(self):
        r = _compose(pretax_income=_ttm("X", -100.0))
        assert r.ok is False and r.reasons == ("PRETAX_NON_POSITIVE",)

    def test_tax_benefit(self):
        r = _compose(income_tax=_ttm("IncomeTaxExpenseBenefit", -100.0))
        assert r.ok is False and r.reasons == ("TAX_BENEFIT_UNSUPPORTED",)

    def test_tax_rate_out_of_range(self):
        r = _compose(income_tax=_ttm("IncomeTaxExpenseBenefit", 1500.0))
        assert r.ok is False and r.reasons == ("TAX_RATE_OUT_OF_RANGE",)


class TestComponentRefusals:
    def test_missing_ebit(self):
        r = _compose(ebit=None)
        assert r.ok is False and r.reasons == ("MISSING_EBIT",)

    def test_missing_da(self):
        r = _compose(da=None)
        assert r.ok is False and r.reasons == ("MISSING_D_AND_A",)

    def test_missing_capex(self):
        r = _compose(capex=None)
        assert r.ok is False and r.reasons == ("MISSING_CAPEX",)

    def test_missing_nwc(self):
        r = _compose(nwc=None)
        assert r.ok is False and r.reasons == ("MISSING_NWC",)

    def test_nwc_not_ok(self):
        r = _compose(nwc=_nwc(ok=False))
        assert r.ok is False and r.reasons == ("NWC_NOT_OK",)

    def test_non_finite_ebit(self):
        r = _compose(ebit=_ttm("OperatingIncomeLoss", float("nan")))
        assert r.ok is False and r.reasons == ("NON_FINITE_EBIT",)

    def test_ttm_period_mismatch(self):
        r = _compose(da=_ttm("DepreciationDepletionAndAmortization", 200.0, pe=date(2024, 6, 29)))
        assert r.ok is False and r.reasons == ("TTM_PERIOD_MISMATCH",)

    def test_cik_mismatch(self):
        r = _compose(da=_ttm("DepreciationDepletionAndAmortization", 200.0, cik="999"))
        assert r.ok is False and r.reasons == ("CIK_MISMATCH",)

    def test_unit_mismatch(self):
        r = _compose(capex=_ttm("PaymentsToAcquirePropertyPlantAndEquipment", 150.0, unit="EUR"))
        assert r.ok is False and r.reasons == ("UNIT_MISMATCH",)

    def test_nwc_currency_mismatch(self):
        r = _compose(nwc=_nwc(currency="EUR"))
        assert r.ok is False and r.reasons == ("NWC_CURRENCY_MISMATCH",)

    def test_future_availability(self):
        r = _compose(ebit=_ttm("OperatingIncomeLoss", 1000.0, avail=datetime(2024, 12, 15, tzinfo=_UTC)))
        assert r.ok is False and r.reasons == ("FUTURE_AVAILABILITY_EBIT",)


class TestDeltaNwcAlignment:
    def test_wrong_current_snapshot(self):
        r = _compose(nwc=_nwc(cur_end=date(2024, 6, 29)))
        assert r.ok is False and r.reasons == ("NWC_CURRENT_PERIOD_MISMATCH",)

    def test_wrong_previous_snapshot(self):
        r = _compose(nwc=_nwc(prev_end=date(2024, 6, 29)))
        assert r.ok is False and r.reasons == ("NWC_PREVIOUS_PERIOD_MISMATCH",)

    def test_quarter_to_quarter_substituted(self):
        # Previous snapshot is one quarter back, not the day before TTM start → refused.
        r = _compose(nwc=_nwc(prev_end=_PS - timedelta(days=90)))
        assert r.ok is False and r.reasons == ("NWC_PREVIOUS_PERIOD_MISMATCH",)


class TestT146CapexConcept:
    """T146 — CapEx concept allowlist and positive-sign validation."""

    def test_each_approved_concept_accepted(self):
        for c in (
            "PaymentsToAcquirePropertyPlantAndEquipment",
            "PaymentsToAcquireProductiveAssets",
            "PaymentsForCapitalImprovements",
            "PaymentsToAcquireOtherPropertyPlantAndEquipment",
        ):
            r = _compose(capex=_ttm(c, 150.0))
            assert r.ok is True and r.free_cash_flow == 790.0, c

    def test_net_investing_cash_flow_refused(self):
        r = _compose(capex=_ttm("PaymentsForProceedsFromInvestingActivities", 150.0))
        assert r.ok is False and r.reasons == ("CAPEX_CONCEPT_UNSUPPORTED",)

    def test_disposal_proceeds_refused(self):
        r = _compose(capex=_ttm("ProceedsFromSaleOfPropertyPlantAndEquipment", 150.0))
        assert r.ok is False and r.reasons == ("CAPEX_CONCEPT_UNSUPPORTED",)

    def test_custom_extension_refused(self):
        r = _compose(capex=_ttm("AcmeCustomCapitalInvestment", 150.0))
        assert r.ok is False and r.reasons == ("CAPEX_CONCEPT_UNSUPPORTED",)

    def test_missing_concept_refused(self):
        r = _compose(capex=_ttm(None, 150.0))
        assert r.ok is False and r.reasons == ("CAPEX_CONCEPT_UNSUPPORTED",)

    def test_empty_concept_refused(self):
        r = _compose(capex=_ttm("", 150.0))
        assert r.ok is False and r.reasons == ("CAPEX_CONCEPT_UNSUPPORTED",)

    def test_positive_capex_calculates(self):
        r = _compose(capex=_ttm("PaymentsToAcquirePropertyPlantAndEquipment", 150.0))
        assert r.ok is True and r.free_cash_flow == 790.0

    def test_zero_capex_sourced_accepted(self):
        r = _compose(capex=_ttm("PaymentsToAcquirePropertyPlantAndEquipment", 0.0))
        assert r.ok is True and r.free_cash_flow == 790.0 + 200.0 - 0.0 - 50.0

    def test_zero_capex_unsourced_refused(self):
        z = _ttm("PaymentsToAcquirePropertyPlantAndEquipment", 0.0)
        r = _compose(capex=replace(z, source_accessions=()))
        assert r.ok is False and r.reasons == ("CAPEX_ZERO_UNSOURCED",)

    def test_nopat_and_delta_unchanged(self):
        r = _compose()
        assert r.nopat == 790.0 and r.delta_nwc == 50.0 and r.free_cash_flow == 790.0
