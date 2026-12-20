"""T144 — isolated, fail-closed TTM Free Cash Flow composer.

Combines validated TTM components into a traceable derived FCF:

    NOPAT = EBIT × (1 - tax_rate);  tax_rate = income_tax / pretax_income
    FCF   = NOPAT + D&A - CapEx - ΔNWC

The output is **derived** FCF — never directly reported SEC FCF — and mints no trust,
attestation, signature or qualification. Pure and isolated: it does not wire SEC ingestion,
the qualification builder, ``qualify_derived_fcf``, signing, valuation, Telegram or the dashboard.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Optional, Tuple

_FORMULA = "nopat_plus_da_minus_capex_minus_delta_nwc"
#: Approved CapEx concepts — positive cash-paid magnitude (T145 sign audit).
_CAPEX_CONCEPTS = frozenset({
    "PaymentsToAcquirePropertyPlantAndEquipment",
    "PaymentsToAcquireProductiveAssets",
    "PaymentsForCapitalImprovements",
    "PaymentsToAcquireOtherPropertyPlantAndEquipment",
})


@dataclass(frozen=True)
class FCFResult:
    ok: bool
    ebit: Optional[float] = None
    tax_expense: Optional[float] = None
    pretax_income: Optional[float] = None
    tax_rate: Optional[float] = None
    nopat: Optional[float] = None
    depreciation_amortization: Optional[float] = None
    capital_expenditure: Optional[float] = None
    current_operating_nwc: Optional[float] = None
    previous_operating_nwc: Optional[float] = None
    delta_nwc: Optional[float] = None
    free_cash_flow: Optional[float] = None
    cik: Optional[str] = None
    period_start: Optional[date] = None
    period_end: Optional[date] = None
    currency: Optional[str] = None
    unit: Optional[str] = None
    source_accessions: Tuple[str, ...] = ()
    availability: Optional[datetime] = None
    formula: str = _FORMULA
    derived: bool = True
    derived_inputs: Tuple[str, ...] = ()
    reasons: Tuple[str, ...] = ()


def _refuse(code: str) -> FCFResult:
    return FCFResult(ok=False, reasons=(code,))


def _finite(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v))


def compose_ttm_fcf(
    *,
    ebit: Any,
    da: Any,
    capex: Any,
    income_tax: Any,
    pretax_income: Any,
    nwc: Any,
    as_of: datetime,
) -> FCFResult:
    if not isinstance(as_of, datetime):
        return _refuse("AS_OF_INVALID")

    ttms = (
        ("EBIT", ebit),
        ("D_AND_A", da),
        ("CAPEX", capex),
        ("INCOME_TAX", income_tax),
        ("PRETAX", pretax_income),
    )
    for label, ttm in ttms:
        if ttm is None:
            return _refuse(f"MISSING_{label}")
        if not _finite(getattr(ttm, "value", None)):
            return _refuse(f"NON_FINITE_{label}")
        if getattr(ttm, "availability", None) is None:
            return _refuse(f"AVAILABILITY_MISSING_{label}")
        if ttm.availability > as_of:
            return _refuse(f"FUTURE_AVAILABILITY_{label}")

    head = ebit
    cik, unit = head.cik, head.unit
    period_start, period_end = head.period_start, head.period_end
    for label, ttm in ttms:
        if ttm.cik != cik:
            return _refuse("CIK_MISMATCH")
        if ttm.unit != unit:
            return _refuse("UNIT_MISMATCH")
        if ttm.period_start != period_start or ttm.period_end != period_end:
            return _refuse("TTM_PERIOD_MISMATCH")

    capex_concept = getattr(capex, "concept", None)
    if not capex_concept or capex_concept not in _CAPEX_CONCEPTS:
        return _refuse("CAPEX_CONCEPT_UNSUPPORTED")
    if capex.value < 0:
        return _refuse("CAPEX_SIGN_AMBIGUOUS")
    if capex.value == 0 and not getattr(capex, "source_accessions", ()):
        return _refuse("CAPEX_ZERO_UNSOURCED")

    if nwc is None:
        return _refuse("MISSING_NWC")
    if not getattr(nwc, "ok", False):
        return _refuse("NWC_NOT_OK")
    if not _finite(getattr(nwc, "delta_nwc", None)):
        return _refuse("NON_FINITE_NWC")
    if getattr(nwc, "currency", None) != unit:
        return _refuse("NWC_CURRENCY_MISMATCH")
    if getattr(nwc, "current_period_end", None) != period_end:
        return _refuse("NWC_CURRENT_PERIOD_MISMATCH")
    if getattr(nwc, "previous_period_end", None) != period_start - timedelta(days=1):
        return _refuse("NWC_PREVIOUS_PERIOD_MISMATCH")
    if getattr(nwc, "availability", None) is None:
        return _refuse("NWC_AVAILABILITY_MISSING")
    if nwc.availability > as_of:
        return _refuse("NWC_FUTURE_AVAILABILITY")

    if pretax_income.value <= 0:
        return _refuse("PRETAX_NON_POSITIVE")
    if income_tax.value < 0:
        return _refuse("TAX_BENEFIT_UNSUPPORTED")
    tax_rate = income_tax.value / pretax_income.value
    if not (0.0 <= tax_rate <= 1.0):
        return _refuse("TAX_RATE_OUT_OF_RANGE")

    nopat = ebit.value * (1.0 - tax_rate)
    free_cash_flow = nopat + da.value - capex.value - nwc.delta_nwc

    accessions = tuple(
        sorted({a for _, t in ttms for a in t.source_accessions} | set(nwc.source_accessions))
    )
    availability = max([t.availability for _, t in ttms] + [nwc.availability])
    derived_inputs = tuple(label for label, t in ttms if getattr(t, "derived", False))
    if getattr(nwc, "derived", False):
        derived_inputs = derived_inputs + ("NWC",)

    return FCFResult(
        ok=True,
        ebit=float(ebit.value),
        tax_expense=float(income_tax.value),
        pretax_income=float(pretax_income.value),
        tax_rate=tax_rate,
        nopat=nopat,
        depreciation_amortization=float(da.value),
        capital_expenditure=float(capex.value),
        current_operating_nwc=nwc.current_nwc,
        previous_operating_nwc=nwc.previous_nwc,
        delta_nwc=nwc.delta_nwc,
        free_cash_flow=free_cash_flow,
        cik=cik,
        period_start=period_start,
        period_end=period_end,
        currency=unit,
        unit=unit,
        source_accessions=accessions,
        availability=availability,
        derived_inputs=derived_inputs,
    )


__all__ = ["FCFResult", "compose_ttm_fcf"]
