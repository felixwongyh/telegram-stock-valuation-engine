"""T37 — canonical financial-metric identity and SEC reconciliation.

This module closes the T36 R-1 gap: a provider financial metric (notably
``operating_income``) was never independently reconciled against the matching
SEC filing fact, so a consistently-wrong provider value (e.g. pretax income
labelled as operating income) could ride through the evidence-qualified path.

The validator here is *general* — it reasons over SEC concept identity, period,
currency, unit, issuer, accession and dimensional context, never over a ticker
allow-list. It answers one question per metric:

    "Is this provider value, on this period, in this currency/unit, the same
     economic quantity as this SEC fact, within tolerance?"

It refuses, explicitly and inspectably, when:

* the SEC concept is the *wrong* metric (pretax/net income attested as
  operating income — a concept substitution),
* the issuer/accession/period/currency/unit do not match,
* the fact is a dimensional (segment) fact, not a consolidated one,
* the fact is from an amended filing when the original was expected (or vice
  versa),
* the provider value diverges materially from the SEC value.

The module is pure and offline: it consumes already-extracted observations and
provider values. It performs no I/O and never invents a fact.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, datetime, timezone
from enum import Enum
from typing import Any, Iterable, Mapping, Optional, Sequence, Tuple

# ---------------------------------------------------------------------------
# Canonical metrics and the SEC concepts that legitimately denote them
# ---------------------------------------------------------------------------

class CanonicalMetric(str, Enum):
    REVENUE = "revenue"
    OPERATING_INCOME = "operating_income"
    PRETAX_INCOME = "pretax_income"
    NET_INCOME = "net_income"
    DEPRECIATION_AMORTIZATION = "depreciation_amortization"
    INCOME_TAX = "income_tax"
    CAPEX = "capex"
    CHANGE_IN_NWC = "change_in_nwc"
    # ---- T41 RA-1: EV→equity bridge balance-sheet inputs ----
    #: Short-term borrowings / commercial paper (current debt).
    SHORT_TERM_BORROWINGS = "short_term_borrowings"
    #: Current portion of long-term debt.
    CURRENT_PORTION_LONG_TERM_DEBT = "current_portion_long_term_debt"
    #: Noncurrent long-term debt — the disjoint component used in every valid
    #: representation. A "total long-term debt" concept is *not* accepted here.
    LONG_TERM_DEBT = "long_term_debt"
    #: Total current debt (``DebtCurrent``) — includes short-term borrowings AND
    #: the current portion of long-term debt. Never summed with those components.
    CURRENT_DEBT_TOTAL = "current_debt_total"
    #: Total long-term debt *including* the current portion (``LongTermDebt`` and
    #: related concepts). Semantically ambiguous across filers, so it is detected
    #: and refused rather than added to other debt components.
    LONG_TERM_DEBT_TOTAL = "long_term_debt_total"
    #: Finance lease liability (only part of ``total_debt`` when the model says
    #: leases are already in debt; otherwise the bridge deducts it separately).
    FINANCE_LEASE_LIABILITY = "finance_lease_liability"
    #: Cash and cash equivalents (the model's cash definition — excludes
    #: short-term investments and restricted cash).
    CASH_AND_EQUIVALENTS = "cash_and_equivalents"
    #: Short-term investments (NOT part of the model's cash definition; used to
    #: detect an unsupported inclusion).
    SHORT_TERM_INVESTMENTS = "short_term_investments"
    #: Synthetic reconciliation label for "sum of the SEC debt components vs the
    #: provider ``total_debt``". Not a SEC concept itself (deliberately absent
    #: from ALLOWED_SEC_CONCEPTS): a single concept is never assumed to be total
    #: debt.
    TOTAL_DEBT = "total_debt"


#: us-gaap local concept names that legitimately denote each canonical metric.
#: A concept not listed here cannot *verify* the metric; a concept listed under
#: another metric is a substitution.
ALLOWED_SEC_CONCEPTS: Mapping[CanonicalMetric, frozenset] = {
    CanonicalMetric.REVENUE: frozenset({
        "Revenues",
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "RevenueFromContractWithCustomerIncludingAssessedTax",
        "SalesRevenueNet",
        "SalesRevenueGoodsNet",
        "SalesRevenueServicesNet",
    }),
    # Operating income has exactly one canonical concept. Pretax/net/EBITDA are
    # deliberately absent — they are *different* quantities.
    CanonicalMetric.OPERATING_INCOME: frozenset({
        "OperatingIncomeLoss",
    }),
    CanonicalMetric.PRETAX_INCOME: frozenset({
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments",
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesDomestic",
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesForeign",
    }),
    CanonicalMetric.NET_INCOME: frozenset({
        "NetIncomeLoss",
        "ProfitLoss",
        "NetIncomeLossAvailableToCommonStockholdersBasic",
    }),
    CanonicalMetric.DEPRECIATION_AMORTIZATION: frozenset({
        "DepreciationDepletionAndAmortization",
        "DepreciationAmortizationAndAccretionNet",
        "DepreciationAndAmortization",
        "Depreciation",
        "DepreciationNonproduction",
    }),
    CanonicalMetric.INCOME_TAX: frozenset({
        "IncomeTaxExpenseBenefit",
        "IncomeTaxExpenseBenefitContinuingOperations",
    }),
    CanonicalMetric.CAPEX: frozenset({
        "PaymentsToAcquirePropertyPlantAndEquipment",
        "PaymentsToAcquireProductiveAssets",
        "PaymentsForCapitalImprovements",
        "PaymentsToAcquireOtherPropertyPlantAndEquipment",
    }),
    # Change in net working capital is usually *derived*, not a single tagged
    # fact. Only explicitly tagged operating-capital movements may verify it.
    CanonicalMetric.CHANGE_IN_NWC: frozenset({
        "IncreaseDecreaseInOperatingCapital",
        "IncreaseDecreaseInWorkingCapital",
    }),
    # ---- T41 RA-1 / T43 RA-1a: balance-sheet debt and cash ----
    # Debt concepts are NOT resolved through this table. They are grouped into
    # semantic families by ``DEBT_CONCEPT_FAMILY`` so a total concept and its own
    # components can never be summed (see ``select_mutually_exclusive_debt``).
    # ``concept_metric`` consults the family map before this table.
    CanonicalMetric.FINANCE_LEASE_LIABILITY: frozenset({
        "FinanceLeaseLiability",
        "FinanceLeaseLiabilityNoncurrent",
        "FinanceLeaseLiabilityCurrent",
    }),
    # Only true cash & equivalents. The combined restricted+unrestricted
    # concept and short-term investments are NOT accepted as cash.
    CanonicalMetric.CASH_AND_EQUIVALENTS: frozenset({
        "CashAndCashEquivalentsAtCarryingValue",
        "CashCashEquivalentsAndShortTermInvestments",  # recognised, but rejected below
        "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",  # recognised, rejected
    }),
    CanonicalMetric.SHORT_TERM_INVESTMENTS: frozenset({
        "ShortTermInvestments",
        "MarketableSecuritiesCurrent",
        "AvailableForSaleSecuritiesCurrent",
    }),
}


def _local_name(concept: Any) -> str:
    text = str(concept or "").strip()
    return text.split(":")[-1]


# ---------------------------------------------------------------------------
# T43 RA-1a — mutually exclusive debt concept families
# ---------------------------------------------------------------------------
# A debt total and one of its own components describe the *same* liability. The
# SEC concept sets used before T43 were not mutually exclusive (``DebtCurrent``
# is total current debt, which already contains ``ShortTermBorrowings``;
# ``LongTermDebt`` is total long-term debt, which already contains the current
# portion). Summing them double-counts. Each concept is therefore mapped to one
# semantic family, and a total family is never added to its components.
class DebtConceptFamily(str, Enum):
    #: Total current debt (includes short-term borrowings + current LTD).
    CURRENT_TOTAL = "current_total"
    #: Short-term borrowings / commercial paper (current, disjoint from LTD).
    SHORT_TERM = "short_term"
    #: Current portion of long-term debt.
    CURRENT_LTD = "current_ltd"
    #: Total long-term debt *including* current maturities (ambiguous).
    LT_TOTAL = "lt_total"
    #: Noncurrent long-term debt only (the disjoint long-term component).
    LT_NONCURRENT = "lt_noncurrent"


DEBT_CONCEPT_FAMILY: Mapping[str, DebtConceptFamily] = {
    # Total current debt — a total, never summed with its components.
    "DebtCurrent": DebtConceptFamily.CURRENT_TOTAL,
    # Short-term borrowings / commercial paper.
    "ShortTermBorrowings": DebtConceptFamily.SHORT_TERM,
    "ShortTermDebt": DebtConceptFamily.SHORT_TERM,
    "CommercialPaper": DebtConceptFamily.SHORT_TERM,
    "OtherShortTermBorrowings": DebtConceptFamily.SHORT_TERM,
    "ShortTermBankLoansAndNotesPayable": DebtConceptFamily.SHORT_TERM,
    # Current portion of long-term debt.
    "LongTermDebtCurrent": DebtConceptFamily.CURRENT_LTD,
    "CurrentPortionOfLongTermDebt": DebtConceptFamily.CURRENT_LTD,
    "LongTermDebtAndCapitalLeaseObligationsCurrent": DebtConceptFamily.CURRENT_LTD,
    # Total long-term debt (may already include the current portion) — refused.
    "LongTermDebt": DebtConceptFamily.LT_TOTAL,
    "LongTermDebtAndCapitalLeaseObligations": DebtConceptFamily.LT_TOTAL,
    "LongTermDebtAndCapitalLeaseObligationsIncludingCurrentMaturities": DebtConceptFamily.LT_TOTAL,
    "DebtInstrumentCarryingAmount": DebtConceptFamily.LT_TOTAL,
    # Total debt (current + noncurrent, optionally incl. capital leases) — a
    # total concept, refused when present so it is never summed with components.
    "DebtLongtermAndShorttermCombinedAmount": DebtConceptFamily.LT_TOTAL,
    "DebtAndCapitalLeaseObligations": DebtConceptFamily.LT_TOTAL,
    # Noncurrent long-term debt only.
    "LongTermDebtNoncurrent": DebtConceptFamily.LT_NONCURRENT,
}

#: Canonical metric reported for each family (used for reason codes).
DEBT_FAMILY_METRIC: Mapping[DebtConceptFamily, CanonicalMetric] = {
    DebtConceptFamily.CURRENT_TOTAL: CanonicalMetric.CURRENT_DEBT_TOTAL,
    DebtConceptFamily.SHORT_TERM: CanonicalMetric.SHORT_TERM_BORROWINGS,
    DebtConceptFamily.CURRENT_LTD: CanonicalMetric.CURRENT_PORTION_LONG_TERM_DEBT,
    DebtConceptFamily.LT_TOTAL: CanonicalMetric.LONG_TERM_DEBT_TOTAL,
    DebtConceptFamily.LT_NONCURRENT: CanonicalMetric.LONG_TERM_DEBT,
}

#: Mutually exclusive debt representations. Each is a set of families that, by
#: definition, never describe the same liability twice:
#:
#: * ``A`` — total current debt + noncurrent long-term debt.
#: * ``B`` — short-term borrowings + current LTD + noncurrent long-term debt.
#:
#: A representation is selected only when the present families equal it exactly.
#: Any extra family (e.g. a total plus a component) is overlap and is refused.
DEBT_REPRESENTATIONS: Mapping[str, Tuple[DebtConceptFamily, ...]] = {
    "A": (DebtConceptFamily.CURRENT_TOTAL, DebtConceptFamily.LT_NONCURRENT),
    "B": (
        DebtConceptFamily.SHORT_TERM,
        DebtConceptFamily.CURRENT_LTD,
        DebtConceptFamily.LT_NONCURRENT,
    ),
}


def debt_concept_family(concept: Any) -> Optional[DebtConceptFamily]:
    """The semantic debt family a SEC concept belongs to, or ``None``."""
    return DEBT_CONCEPT_FAMILY.get(_local_name(concept))


def concept_metric(concept: Any) -> Optional[CanonicalMetric]:
    """The canonical metric a SEC concept denotes, or ``None`` if unrecognised."""
    local = _local_name(concept)
    family = DEBT_CONCEPT_FAMILY.get(local)
    if family is not None:
        return DEBT_FAMILY_METRIC[family]
    for metric, names in ALLOWED_SEC_CONCEPTS.items():
        if local in names:
            return metric
    return None


class MetricReconciliationStatus(str, Enum):
    RECONCILED = "RECONCILED"
    # A provider value with no SEC counterpart could not be independently
    # verified. This is a refusal for a *material* metric, never a pass.
    UNAVAILABLE = "UNAVAILABLE"
    # The SEC fact is a different quantity (e.g. pretax income for operating
    # income). The provider value may equal the wrong SEC number exactly.
    CONCEPT_SUBSTITUTION = "CONCEPT_SUBSTITUTION"
    CONCEPT_UNRECOGNISED = "CONCEPT_UNRECOGNISED"
    METRIC_MISMATCH = "METRIC_MISMATCH"
    ISSUER_MISMATCH = "ISSUER_MISMATCH"
    ACCESSION_MISMATCH = "ACCESSION_MISMATCH"
    CURRENCY_MISMATCH = "CURRENCY_MISMATCH"
    UNIT_MISMATCH = "UNIT_MISMATCH"
    PERIOD_MISMATCH = "PERIOD_MISMATCH"
    DIMENSIONAL_CONTEXT_INVALID = "DIMENSIONAL_CONTEXT_INVALID"
    AMENDED_FILING_MISMATCH = "AMENDED_FILING_MISMATCH"
    MATERIAL_DIVERGENCE = "MATERIAL_DIVERGENCE"
    # T43 RA-1a: a total debt concept and one of its own components (or two
    # alternative representations) were selected together — they overlap.
    CONCEPT_OVERLAP = "CONCEPT_OVERLAP"
    # T43 RA-1a: duplicate facts, or no unique mutually-exclusive representation.
    AMBIGUOUS_SELECTION = "AMBIGUOUS_SELECTION"
    # T183: more than one eligible accession remained for a balance-sheet
    # snapshot. Combining them (or picking the newest) would mix filings.
    CROSS_ACCESSION_AMBIGUOUS = "CROSS_ACCESSION_AMBIGUOUS"
    # T185: one eligible accession carried more than one actual period_end within
    # the ±5-day window. A snapshot must be one exact period (no nearest pick).
    MIXED_PERIOD = "MIXED_PERIOD"
    # T188: the filing role is not positively established as ORIGINAL (an
    # amendment, unknown form, missing role metadata, or contradictory
    # form-vs-role). Amendment supersession is not implemented; refuse.
    FILING_ROLE_NOT_ORIGINAL = "FILING_ROLE_NOT_ORIGINAL"
    # T191: the (ORIGINAL) filing is not a financial-statement filing that
    # reports a balance sheet (e.g. 8-K/6-K/S-1/S-3/proxy/prospectus). Refuse.
    FILING_NOT_FINANCIAL_STATEMENT = "FILING_NOT_FINANCIAL_STATEMENT"
    # T193: one accession carries more than one distinct normalized filing form.
    # A single accession is one filing identity and must have one form. Refuse.
    FILING_FORM_INCONSISTENT = "FILING_FORM_INCONSISTENT"
    # T45 RA-6: a selected debt amount (provider total or SEC component) is
    # negative or non-finite. A gross debt is non-negative and finite; such a
    # value is invalid, never a value to normalise with abs().
    IMPLAUSIBLE_VALUE = "IMPLAUSIBLE_VALUE"
    # T49 RA-A: provider and SEC agree in magnitude but disagree in sign (e.g.
    # +30B operating income vs -30B SEC operating income). A profit-to-loss (or
    # loss-to-profit) substitution is not verification; it must be refused rather
    # than accepted on |magnitude| alone.
    SIGN_MISMATCH = "SIGN_MISMATCH"

    @property
    def verified(self) -> bool:
        return self is MetricReconciliationStatus.RECONCILED


#: Default tolerance for a *verified* metric. Yahoo values round and re-tag
#: concepts, so a small relative band is legitimate; a real definitional
#: divergence (T36: +8%..+28% on operating income) is far outside it.
DEFAULT_RECONCILIATION_TOLERANCE = 0.01
#: Absolute floor so tiny-value metrics are not failed on float noise.
DEFAULT_RECONCILIATION_ABS_FLOOR = 1_000_000.0


@dataclass(frozen=True)
class MetricObservation:
    """One metric value with the identity of the fact that produced it.

    ``provenance_*`` fields describe the *SEC* side. ``provider`` observations
    (Yahoo) carry no accession; leave ``accession``/``cik`` empty for them.
    """

    metric: CanonicalMetric
    value: Optional[float]
    concept: str = ""
    period_type: str = "annual"  # annual | quarterly | ttm | ytd
    period_end: Optional[date] = None
    period_start: Optional[date] = None
    fiscal_year: Optional[int] = None
    currency: str = "USD"
    unit: str = "USD"
    cik: str = ""
    accession: str = ""
    form: str = ""
    filed: Optional[date] = None
    dimensional: bool = False
    amended: bool = False
    #: T183: conservative public-availability instant (UTC), copied from the
    #: source ``FilingFactObservation`` so the snapshot boundary can enforce the
    #: valuation cutoff without reconstructing the observation.
    availability: Optional[datetime] = None
    #: T188: canonical filing role ("ORIGINAL"/"AMENDMENT"/"UNKNOWN"), copied
    #: from ``SecProvenance.amendment_role`` (``classify_form``). ``None`` means
    #: the metadata was not propagated (never treated as ORIGINAL).
    amendment_role: Optional[str] = None


@dataclass(frozen=True)
class MetricReconciliation:
    metric: CanonicalMetric
    status: MetricReconciliationStatus
    provider_value: Optional[float]
    sec_value: Optional[float]
    relative_divergence: Optional[float]
    detail: str

    @property
    def verified(self) -> bool:
        return self.status.verified

    def as_dict(self) -> dict:
        return {
            "metric": self.metric.value,
            "status": self.status.value,
            "provider_value": self.provider_value,
            "sec_value": self.sec_value,
            "relative_divergence": self.relative_divergence,
            "detail": self.detail,
        }


def _norm_cik(value: Any) -> str:
    return str(value or "").lstrip("0") or "0"


def _norm_text(value: Any) -> str:
    return str(value or "").strip().upper()


def _as_date(value: Any) -> Optional[date]:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str) and value:
        try:
            return date.fromisoformat(value[:10])
        except ValueError:
            return None
    return None


def _finite(value: Any) -> bool:
    return isinstance(value, (int, float)) and value == value and abs(float(value)) != float("inf")


class _SignPolicy(str, Enum):
    """How a metric's sign must be compared between provider and SEC (T49 RA-A)."""

    #: The value may legitimately be positive or negative (profit / loss,
    #: tax expense / benefit, NWC inflow / outflow). Provider and SEC signs must
    #: agree; a profit-to-loss substitution is refused.
    SIGNED = "signed"
    #: The value is an inherently non-negative magnitude (revenue, D&A, gross
    #: debt, cash). A negative value is implausible and refused.
    NON_NEGATIVE = "non_negative"
    #: The sign convention legitimately differs between provider and SEC (capex:
    #: the provider stores a cash outflow as negative, SEC as a positive payment
    #: magnitude). Compared on |magnitude| only. Applies to capex alone — it never
    #: loosens revenue / operating income / tax / NWC.
    MAGNITUDE = "magnitude"


#: Metric-specific sign semantics. Exhaustive over ``CanonicalMetric``; an
#: unmapped metric is refused rather than guessed (see ``sign_policy``).
_SIGN_POLICY: Mapping[CanonicalMetric, _SignPolicy] = {
    CanonicalMetric.REVENUE: _SignPolicy.NON_NEGATIVE,
    CanonicalMetric.OPERATING_INCOME: _SignPolicy.SIGNED,
    CanonicalMetric.PRETAX_INCOME: _SignPolicy.SIGNED,
    CanonicalMetric.NET_INCOME: _SignPolicy.SIGNED,
    CanonicalMetric.DEPRECIATION_AMORTIZATION: _SignPolicy.NON_NEGATIVE,
    CanonicalMetric.INCOME_TAX: _SignPolicy.SIGNED,
    CanonicalMetric.CAPEX: _SignPolicy.MAGNITUDE,
    CanonicalMetric.CHANGE_IN_NWC: _SignPolicy.SIGNED,
    CanonicalMetric.SHORT_TERM_BORROWINGS: _SignPolicy.NON_NEGATIVE,
    CanonicalMetric.CURRENT_PORTION_LONG_TERM_DEBT: _SignPolicy.NON_NEGATIVE,
    CanonicalMetric.LONG_TERM_DEBT: _SignPolicy.NON_NEGATIVE,
    CanonicalMetric.CURRENT_DEBT_TOTAL: _SignPolicy.NON_NEGATIVE,
    CanonicalMetric.LONG_TERM_DEBT_TOTAL: _SignPolicy.NON_NEGATIVE,
    CanonicalMetric.FINANCE_LEASE_LIABILITY: _SignPolicy.NON_NEGATIVE,
    CanonicalMetric.CASH_AND_EQUIVALENTS: _SignPolicy.NON_NEGATIVE,
    CanonicalMetric.SHORT_TERM_INVESTMENTS: _SignPolicy.NON_NEGATIVE,
    CanonicalMetric.TOTAL_DEBT: _SignPolicy.NON_NEGATIVE,
}


def sign_policy(metric: CanonicalMetric) -> Optional[_SignPolicy]:
    """The sign semantics for ``metric``; ``None`` for an unmapped metric.

    ``None`` means "ambiguous" and the caller must refuse rather than guess.
    """
    return _SIGN_POLICY.get(metric)


def reconcile_metric(
    provider: MetricObservation,
    sec: Optional[MetricObservation],
    *,
    tolerance: float = DEFAULT_RECONCILIATION_TOLERANCE,
    abs_floor: float = DEFAULT_RECONCILIATION_ABS_FLOOR,
    expected_accession: Optional[str] = None,
    expected_original_filing: bool = True,
    period_slack_days: int = 5,
) -> MetricReconciliation:
    """Decide whether ``provider`` is verified by ``sec`` as the same metric.

    All checks are fail-closed and ordered from identity to value. The first
    failing identity check is reported; only when every identity check passes is
    the value compared.
    """
    metric = provider.metric
    pv = provider.value

    def refuse(status: MetricReconciliationStatus, detail: str, sec_value=None):
        return MetricReconciliation(
            metric=metric,
            status=status,
            provider_value=(float(pv) if _finite(pv) else None),
            sec_value=(float(sec_value) if _finite(sec_value) else None),
            relative_divergence=None,
            detail=detail,
        )

    if sec is None or sec.value is None:
        return refuse(
            MetricReconciliationStatus.UNAVAILABLE,
            f"no SEC fact available to verify {metric.value}",
        )
    if pv is None or not _finite(pv):
        return refuse(
            MetricReconciliationStatus.UNAVAILABLE,
            f"provider {metric.value} value is missing/non-finite",
            sec.value,
        )

    # 1. The SEC fact must denote the same canonical metric, not a neighbour.
    sec_metric = concept_metric(sec.concept)
    if sec.metric != metric:
        return refuse(
            MetricReconciliationStatus.METRIC_MISMATCH,
            f"SEC fact is tagged {sec.metric.value}, expected {metric.value}",
            sec.value,
        )
    if sec_metric is None:
        return refuse(
            MetricReconciliationStatus.CONCEPT_UNRECOGNISED,
            f"SEC concept {sec.concept!r} is not a recognised {metric.value} concept",
            sec.value,
        )
    if sec_metric != metric:
        return refuse(
            MetricReconciliationStatus.CONCEPT_SUBSTITUTION,
            f"SEC concept {sec.concept!r} denotes {sec_metric.value}, "
            f"not {metric.value} — metric substitution is not verification",
            sec.value,
        )

    # 2. Issuer identity.
    if provider.cik and sec.cik and _norm_cik(provider.cik) != _norm_cik(sec.cik):
        return refuse(
            MetricReconciliationStatus.ISSUER_MISMATCH,
            f"provider cik {provider.cik} != SEC cik {sec.cik}",
            sec.value,
        )

    # 3. Accession identity (only when an expected accession is supplied).
    if expected_accession and sec.accession:
        if str(expected_accession).strip() != str(sec.accession).strip():
            return refuse(
                MetricReconciliationStatus.ACCESSION_MISMATCH,
                f"SEC accession {sec.accession} != expected {expected_accession}",
                sec.value,
            )

    # 4. Amendment role: an amended filing is a restatement, not the original.
    if expected_original_filing and sec.amended:
        return refuse(
            MetricReconciliationStatus.AMENDED_FILING_MISMATCH,
            "SEC fact is from an amended/restated filing but the original was expected",
            sec.value,
        )

    # 5. Currency and unit.
    if _norm_text(provider.currency) != _norm_text(sec.currency):
        return refuse(
            MetricReconciliationStatus.CURRENCY_MISMATCH,
            f"currency {provider.currency!r} != {sec.currency!r}",
            sec.value,
        )
    if _norm_text(provider.unit) != _norm_text(sec.unit):
        return refuse(
            MetricReconciliationStatus.UNIT_MISMATCH,
            f"unit {provider.unit!r} != {sec.unit!r}",
            sec.value,
        )

    # 6. Dimensional context: a segment fact is not the consolidated total.
    if sec.dimensional:
        return refuse(
            MetricReconciliationStatus.DIMENSIONAL_CONTEXT_INVALID,
            "SEC fact carries a segment/dimensional context; not a consolidated value",
            sec.value,
        )

    # 7. Period identity. Never compare annual against quarterly/YTD. A TTM
    # window that ends on the same date as an annual fact *is* that annual
    # window, so ttm↔annual is compatible only when the period ends match.
    p_end = _as_date(provider.period_end)
    s_end = _as_date(sec.period_end)
    pt_p = _norm_text(provider.period_type)
    pt_s = _norm_text(sec.period_type)
    compatible = pt_p == pt_s
    if not compatible and {pt_p, pt_s} == {"TTM", "ANNUAL"}:
        compatible = bool(
            p_end and s_end and abs((p_end - s_end).days) <= period_slack_days
        )
    if not compatible:
        return refuse(
            MetricReconciliationStatus.PERIOD_MISMATCH,
            f"period type {provider.period_type!r} != {sec.period_type!r}",
            sec.value,
        )
    if p_end and s_end and abs((p_end - s_end).days) > period_slack_days:
        return refuse(
            MetricReconciliationStatus.PERIOD_MISMATCH,
            f"period_end {p_end} != {s_end} (slack {period_slack_days}d)",
            sec.value,
        )
    if provider.fiscal_year is not None and sec.fiscal_year is not None:
        if int(provider.fiscal_year) != int(sec.fiscal_year):
            return refuse(
                MetricReconciliationStatus.PERIOD_MISMATCH,
                f"fiscal_year {provider.fiscal_year} != {sec.fiscal_year}",
                sec.value,
            )

    # 8. Value reconciliation — metric-specific sign semantics (T49 RA-A).
    if not _finite(sec.value):
        return refuse(
            MetricReconciliationStatus.UNAVAILABLE,
            "SEC value is non-finite",
            sec.value,
        )
    policy = sign_policy(metric)
    if policy is None:
        # An unmapped metric has ambiguous sign semantics; refuse, never guess.
        return refuse(
            MetricReconciliationStatus.CONCEPT_UNRECOGNISED,
            f"no sign semantics defined for {metric.value}; refusing rather than guessing",
            sec.value,
        )
    pv_f = float(pv)
    sv_f = float(sec.value)
    if policy is _SignPolicy.SIGNED:
        # A profit-to-loss (or loss-to-profit) substitution is never verification,
        # even when |provider| == |SEC|.
        if pv_f != 0.0 and sv_f != 0.0 and (pv_f > 0.0) != (sv_f > 0.0):
            return refuse(
                MetricReconciliationStatus.SIGN_MISMATCH,
                f"sign disagreement: provider {metric.value} {pv_f:,.0f} vs "
                f"SEC {sv_f:,.0f} (profit/loss substitution is not verification)",
                sv_f,
            )
        denom = max(abs(pv_f), abs(sv_f), abs_floor)
        rel = abs(pv_f - sv_f) / denom
    elif policy is _SignPolicy.NON_NEGATIVE:
        if pv_f < 0.0 or sv_f < 0.0:
            return refuse(
                MetricReconciliationStatus.IMPLAUSIBLE_VALUE,
                f"{metric.value} is non-negative but provider={pv_f:,.0f} / "
                f"SEC={sv_f:,.0f}",
                sv_f,
            )
        denom = max(pv_f, sv_f, abs_floor)
        rel = abs(pv_f - sv_f) / denom
    else:  # _SignPolicy.MAGNITUDE — capex only (documented sign convention)
        p_abs = abs(pv_f)
        s_abs = abs(sv_f)
        denom = max(p_abs, s_abs, abs_floor)
        rel = abs(p_abs - s_abs) / denom
    if rel > tolerance:
        return MetricReconciliation(
            metric=metric,
            status=MetricReconciliationStatus.MATERIAL_DIVERGENCE,
            provider_value=pv_f,
            sec_value=sv_f,
            relative_divergence=rel,
            detail=(
                f"provider {metric.value} {pv_f:,.0f} vs SEC {sv_f:,.0f} "
                f"differ by {rel:.2%} (> {tolerance:.2%})"
            ),
        )
    return MetricReconciliation(
        metric=metric,
        status=MetricReconciliationStatus.RECONCILED,
        provider_value=pv_f,
        sec_value=sv_f,
        relative_divergence=rel,
        detail=f"provider {metric.value} reconciles to SEC {sec.concept} within {rel:.2%}",
    )


def detect_operating_income_substitution(
    *,
    provider_value: Optional[float],
    operating_income: Optional[MetricObservation],
    pretax_income: Optional[MetricObservation],
    net_income: Optional[MetricObservation] = None,
    tolerance: float = DEFAULT_RECONCILIATION_TOLERANCE,
    abs_floor: float = DEFAULT_RECONCILIATION_ABS_FLOOR,
) -> MetricReconciliation:
    """Diagnose "provider operating income is really pretax/net income".

    This is the NVDA pattern from T36: the provider's operating income matches
    the SEC *pretax* figure to within tolerance while differing materially from
    the SEC *operating income* figure. It returns ``CONCEPT_SUBSTITUTION`` when
    the provider matches a forbidden neighbour and not the true metric.
    """
    metric = CanonicalMetric.OPERATING_INCOME

    def _matches(obs: Optional[MetricObservation]) -> bool:
        if obs is None or obs.value is None or not _finite(provider_value):
            return False
        if concept_metric(obs.concept) is None:
            return False
        denom = max(abs(float(provider_value)), abs(float(obs.value)), abs_floor)
        return abs(abs(float(provider_value)) - abs(float(obs.value))) / denom <= tolerance

    if not _finite(provider_value):
        return MetricReconciliation(
            metric, MetricReconciliationStatus.UNAVAILABLE,
            provider_value=None, sec_value=None, relative_divergence=None,
            detail="provider operating_income missing/non-finite",
        )
    oi_ok = (
        operating_income is not None
        and concept_metric(operating_income.concept) is CanonicalMetric.OPERATING_INCOME
        and _matches(operating_income)
    )
    if oi_ok:
        return MetricReconciliation(
            metric, MetricReconciliationStatus.RECONCILED,
            provider_value=float(provider_value),
            sec_value=float(operating_income.value) if operating_income and operating_income.value is not None else None,
            relative_divergence=0.0,
            detail="provider operating_income matches SEC OperatingIncomeLoss",
        )
    for neighbour, obs in (
        (CanonicalMetric.PRETAX_INCOME, pretax_income),
        (CanonicalMetric.NET_INCOME, net_income),
    ):
        if _matches(obs) and obs is not None:
            return MetricReconciliation(
                metric, MetricReconciliationStatus.CONCEPT_SUBSTITUTION,
                provider_value=float(provider_value),
                sec_value=float(obs.value) if obs.value is not None else None,
                relative_divergence=None,
                detail=(
                    f"provider operating_income matches SEC {neighbour.value} "
                    f"({obs.concept}), not OperatingIncomeLoss — metric substitution"
                ),
            )
    return MetricReconciliation(
        metric, MetricReconciliationStatus.MATERIAL_DIVERGENCE,
        provider_value=float(provider_value),
        sec_value=float(operating_income.value) if operating_income and operating_income.value is not None else None,
        relative_divergence=None,
        detail="provider operating_income does not match any SEC operating/pretax/net figure",
    )


def _amendment_role_value(prov: Any) -> Optional[str]:
    """Canonical filing role from the SEC provenance (never inferred from a bool)."""
    if prov is None:
        return None
    role = getattr(prov, "amendment_role", None)
    if role is None:
        return None
    value = getattr(role, "value", role)
    text = str(value).strip().upper()
    return text or None


def observation_from_fact(fact: Any, metric: CanonicalMetric, *, period_type: str = "ttm") -> MetricObservation:
    """Adapt a :class:`data.filing_facts.FilingFactObservation` to a metric obs."""
    prov = getattr(fact, "provenance", None)
    return MetricObservation(
        metric=metric,
        value=getattr(fact, "value", None),
        concept=getattr(prov, "concept", "") if prov is not None else "",
        period_type=period_type,
        period_end=_as_date(getattr(prov, "period_end", None)),
        period_start=_as_date(getattr(prov, "period_start", None)),
        fiscal_year=getattr(prov, "fiscal_year", None),
        currency=str(getattr(prov, "unit", "USD") or "USD"),
        unit=str(getattr(prov, "unit", "USD") or "USD"),
        cik=str(getattr(prov, "cik", "") or ""),
        accession=str(getattr(prov, "accession_number", "") or ""),
        form=str(getattr(prov, "form", "") or ""),
        filed=_as_date(getattr(prov, "filed", None)),
        dimensional=bool(getattr(prov, "frame", None) and "Q" not in str(getattr(prov, "frame", ""))),
        amended=("amend" in str(getattr(prov, "form", "")).lower()),
        availability=getattr(fact, "availability", None),
        amendment_role=_amendment_role_value(prov),
    )


@dataclass(frozen=True)
class MaterialMetricReport:
    reconciliations: Tuple[MetricReconciliation, ...]

    @property
    def ok(self) -> bool:
        return all(r.verified for r in self.reconciliations)

    @property
    def failures(self) -> Tuple[MetricReconciliation, ...]:
        return tuple(r for r in self.reconciliations if not r.verified)

    def reason_codes(self) -> Tuple[str, ...]:
        return tuple(f"{r.metric.value.upper()}:{r.status.value}" for r in self.failures)

    def as_dict(self) -> dict:
        return {
            "ok": self.ok,
            "metrics": {r.metric.value: r.as_dict() for r in self.reconciliations},
            "failures": list(self.reason_codes()),
        }


def reconcile_material_metrics(
    rows: Iterable[MetricReconciliation],
) -> MaterialMetricReport:
    return MaterialMetricReport(tuple(rows))


#: Material metrics reconciled against SEC observations in the production
#: validation step (the projection's core drivers).
PRODUCTION_MATERIAL_METRICS: Tuple[CanonicalMetric, ...] = (
    CanonicalMetric.OPERATING_INCOME,
    CanonicalMetric.DEPRECIATION_AMORTIZATION,
    CanonicalMetric.INCOME_TAX,
    CanonicalMetric.CAPEX,
)

#: Material *annual* historical drivers the Reverse DCF forecast consumes
#: (``ForecastEngine._extract_history``: revenue CAGR, operating margin, D&A
#: ratio, capex ratio, marginal NWC ratio, tax rate). Each must be reconciled
#: against the matching annual SEC 10-K fact before it can influence a SOLVED
#: result. (T39 A-1)
ANNUAL_MATERIAL_METRICS: Tuple[CanonicalMetric, ...] = (
    CanonicalMetric.REVENUE,
    CanonicalMetric.OPERATING_INCOME,
    CanonicalMetric.DEPRECIATION_AMORTIZATION,
    CanonicalMetric.INCOME_TAX,
    CanonicalMetric.CAPEX,
    CanonicalMetric.CHANGE_IN_NWC,
)

@dataclass(frozen=True)
class DebtSelection:
    """Result of mutually-exclusive debt component selection (T43 RA-1a)."""

    ok: bool
    representation: Optional[str]
    #: One observation per required family, re-tagged with its family metric.
    selected: Tuple[MetricObservation, ...]
    #: Overlap / duplicate / ambiguity / missing-family refusals.
    rows: Tuple[MetricReconciliation, ...]


def _debt_refusal(metric: CanonicalMetric, status: MetricReconciliationStatus, detail: str):
    return MetricReconciliation(
        metric=metric,
        status=status,
        provider_value=None,
        sec_value=None,
        relative_divergence=None,
        detail=detail,
    )


def select_mutually_exclusive_debt(
    observations: Sequence[MetricObservation],
    *,
    period_end: Optional[date],
    slack_days: int = 5,
) -> DebtSelection:
    """Select a provably non-overlapping SEC debt representation (T43 RA-1a).

    Same-period debt facts are grouped into semantic families
    (:class:`DebtConceptFamily`). The selection refuses:

    * a family with more than one distinct concept (possible double count),
    * a family with duplicate facts (ambiguous value),
    * a total long-term concept (it may already include the current portion),
    * any family set that is not *exactly* one of
      :data:`DEBT_REPRESENTATIONS` (a total plus its own components, or two
      alternative representations).

    Only when exactly one mutually-exclusive representation is present does it
    return ``ok=True`` with one observation per family. A total concept is never
    added to a component of itself, and numerical agreement with the provider is
    never treated as proof that two concepts are independent.
    """
    rows: list[MetricReconciliation] = []
    grouped: dict[DebtConceptFamily, list[MetricObservation]] = {}
    for obs in observations:
        family = debt_concept_family(obs.concept)
        if family is None:
            continue
        end = _as_date(obs.period_end)
        if period_end is not None and (
            end is None or abs((end - period_end).days) > slack_days
        ):
            continue
        grouped.setdefault(family, []).append(obs)

    family_obs: dict[DebtConceptFamily, MetricObservation] = {}
    conflict = False
    for family, obs_list in grouped.items():
        metric = DEBT_FAMILY_METRIC[family]
        concepts = sorted({_local_name(o.concept) for o in obs_list})
        if len(concepts) > 1:
            rows.append(_debt_refusal(
                metric, MetricReconciliationStatus.CONCEPT_OVERLAP,
                f"multiple distinct {family.value} concepts selected together: {concepts}",
            ))
            conflict = True
            continue
        if len(obs_list) > 1:
            rows.append(_debt_refusal(
                metric, MetricReconciliationStatus.AMBIGUOUS_SELECTION,
                f"duplicate {family.value} fact ({concepts[0]}) — cannot pick a unique value",
            ))
            conflict = True
            continue
        family_obs[family] = obs_list[0]

    if DebtConceptFamily.LT_TOTAL in family_obs:
        rows.append(_debt_refusal(
            DEBT_FAMILY_METRIC[DebtConceptFamily.LT_TOTAL],
            MetricReconciliationStatus.AMBIGUOUS_SELECTION,
            "total long-term debt concept (may include current maturities) is "
            "ambiguous; a noncurrent long-term fact is required",
        ))
        conflict = True

    present = set(family_obs)
    if not conflict:
        exact = [
            name for name, required in DEBT_REPRESENTATIONS.items()
            if set(required) == present
        ]
        if len(exact) == 1:
            name = exact[0]
            selected = tuple(
                replace(family_obs[f], metric=DEBT_FAMILY_METRIC[f])
                for f in DEBT_REPRESENTATIONS[name]
            )
            return DebtSelection(True, name, selected, tuple(rows))
        if len(exact) > 1:  # unreachable with the current representations
            rows.append(_debt_refusal(
                CanonicalMetric.TOTAL_DEBT,
                MetricReconciliationStatus.AMBIGUOUS_SELECTION,
                f"multiple debt representations match present families: {sorted(exact)}",
            ))
            return DebtSelection(False, None, (), tuple(rows))
        if not present:
            rows.append(_debt_refusal(
                CanonicalMetric.TOTAL_DEBT, MetricReconciliationStatus.UNAVAILABLE,
                "no SEC debt facts on the balance-sheet period end",
            ))
            return DebtSelection(False, None, (), tuple(rows))
        fully_present = [
            name for name, required in DEBT_REPRESENTATIONS.items()
            if set(required) <= present
        ]
        if fully_present:
            extra = present - set(DEBT_REPRESENTATIONS[fully_present[0]])
            rows.append(_debt_refusal(
                CanonicalMetric.TOTAL_DEBT, MetricReconciliationStatus.CONCEPT_OVERLAP,
                f"debt families {sorted(f.value for f in extra)} overlap representation "
                f"{fully_present[0]} — a total and its own components cannot be summed",
            ))
            return DebtSelection(False, None, (), tuple(rows))

    # No valid representation (a conflict, or a family is missing): report the
    # missing families of the closest representation so the refusal is
    # inspectable. A conflict already forces the refusal.
    best = max(
        DEBT_REPRESENTATIONS,
        key=lambda n: len(set(DEBT_REPRESENTATIONS[n]) & present),
    )
    required = set(DEBT_REPRESENTATIONS[best])
    for family in sorted(required - present, key=lambda f: f.value):
        rows.append(_debt_refusal(
            DEBT_FAMILY_METRIC[family], MetricReconciliationStatus.UNAVAILABLE,
            f"no reconciled SEC fact for {family.value}",
        ))
    if not conflict:
        extra = present - required
        if extra:
            rows.append(_debt_refusal(
                CanonicalMetric.TOTAL_DEBT, MetricReconciliationStatus.CONCEPT_OVERLAP,
                f"debt families {sorted(f.value for f in extra)} are not part of "
                f"representation {best}",
            ))
    return DebtSelection(False, None, (), tuple(rows))

#: Cash-like SEC concepts that are NOT the model's cash definition. The combined
#: restricted+unrestricted concept and cash-plus-short-term-investments must be
#: refused even though they are "cash-like", because the bridge deducts only
#: unrestricted cash & equivalents. (T41 RA-1)
CASH_CONCEPTS_UNSUPPORTED: frozenset = frozenset({
    "CashCashEquivalentsAndShortTermInvestments",
    "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",
})


def _select_observation(
    observations: Sequence[MetricObservation],
    metric: CanonicalMetric,
    *,
    period_end: Optional[date],
    slack_days: int = 5,
) -> Optional[MetricObservation]:
    """Pick the observation that best matches ``metric`` at ``period_end``.

    Prefers the exact-period annual/TTM fact. Falls back to any fact for the
    metric only when no period is supplied (so the caller can still see a
    divergence), never silently substituting a different period's number.
    """
    candidates = [
        o for o in observations
        if o.metric == metric and concept_metric(o.concept) == metric
    ]
    if not candidates:
        return None
    if period_end is not None:
        matching = [
            o for o in candidates
            if o.period_end is not None
            and abs((o.period_end - period_end).days) <= slack_days
        ]
        if matching:
            candidates = matching
        else:
            # No same-period fact: do not compare mismatched periods as if equal.
            return None
    return max(candidates, key=lambda o: (o.period_end or date.min))


def select_annual_observation(
    observations: Sequence[MetricObservation],
    metric: CanonicalMetric,
    *,
    period_end: Optional[date],
    fiscal_year: Optional[int] = None,
    slack_days: int = 5,
) -> Optional[MetricObservation]:
    """Pick the annual SEC fact matching ``metric`` at ``period_end``.

    Only ``annual`` observations whose concept genuinely denotes ``metric`` are
    candidates; a fact for a different period or fiscal year is never returned
    (a mismatch must be surfaced as ``UNAVAILABLE``/``PERIOD_MISMATCH`` by the
    caller, not silently paired with the wrong period). Fiscal years that do not
    match calendar years are handled by matching the period end, not the year.
    """
    candidates = [
        o for o in observations
        if o.metric == metric
        and concept_metric(o.concept) == metric
        and _norm_text(o.period_type) == "ANNUAL"
    ]
    if not candidates:
        return None
    if period_end is not None:
        matching = [
            o for o in candidates
            if o.period_end is not None
            and abs((o.period_end - period_end).days) <= slack_days
        ]
        if not matching:
            return None
        candidates = matching
    if fiscal_year is not None:
        fy_matching = [
            o for o in candidates
            if o.fiscal_year is None or int(o.fiscal_year) == int(fiscal_year)
        ]
        if fy_matching:
            candidates = fy_matching
    return max(candidates, key=lambda o: (o.period_end or date.min))


def select_balance_sheet_observations(
    observations: Sequence[MetricObservation],
    metric: CanonicalMetric,
    *,
    period_end: Optional[date],
    slack_days: int = 5,
) -> Tuple[MetricObservation, ...]:
    """All same-period SEC balance-sheet observations that genuinely denote ``metric``.

    Balance-sheet components can be tagged on more than one line (e.g. two
    short-term borrowing facts); the caller sums them. A fact for a different
    period is never returned. Returns an empty tuple when none match, so the
    caller reports ``UNAVAILABLE`` rather than pairing a wrong period.
    """
    candidates = [
        o for o in observations
        if o.metric == metric
        and concept_metric(o.concept) == metric
        and _norm_text(o.period_type) == "BALANCE_SHEET"
    ]
    if period_end is not None:
        candidates = [
            o for o in candidates
            if o.period_end is not None
            and abs((o.period_end - period_end).days) <= slack_days
        ]
    return tuple(candidates)


@dataclass(frozen=True)
class BalanceSheetSnapshot:
    """T183 strict single-accession balance-sheet snapshot outcome.

    ``status is None`` and ``accession`` set ⇒ exactly one eligible accession;
    ``observations`` is the target-period subset from that accession.
    ``status`` set ⇒ refused; ``candidates`` carries every observation considered
    (nothing is silently dropped) and ``detail`` is a deterministic diagnostic.
    """

    observations: Tuple[MetricObservation, ...] = ()
    accession: Optional[str] = None
    status: Optional[MetricReconciliationStatus] = None
    detail: str = ""
    candidates: Tuple[MetricObservation, ...] = ()

    @property
    def ok(self) -> bool:
        return self.status is None and self.accession is not None and bool(self.observations)


def _norm_snapshot_cik(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    return text.lstrip("0") or "0"


#: T191: filings that report a periodic balance sheet. Only these may supply
#: balance-sheet snapshot observations. 8-K/6-K (event-driven current reports),
#: S-1/S-3/S-4/S-11 (registration), DEF 14A (proxy) and 424B* (prospectus) are
#: ineligible pending resolution; unknown/blank/malformed forms are ineligible.
BALANCE_SHEET_FINANCIAL_STATEMENT_FORMS = frozenset({
    "10-K", "10-Q", "10-KT", "10-QT", "20-F", "40-F",
})


def _financial_statement_eligible(form: Any) -> bool:
    """T191: True only for a periodic financial-statement filing form."""
    if not isinstance(form, str):
        return False
    return form.strip().upper() in BALANCE_SHEET_FINANCIAL_STATEMENT_FORMS


def _original_filing_role(o: MetricObservation) -> Tuple[bool, str]:
    """T188: require a positively-established ORIGINAL filing role.

    Reuses the canonical ``classify_form``; refuses AMENDMENT/UNKNOWN/missing and
    contradictory form-vs-role metadata. Never infers ORIGINAL from a default
    boolean, a missing field, or accession chronology.
    """
    from data.filing_facts import classify_form  # lazy import: no cycle

    canonical = classify_form(o.form).value.upper()  # ORIGINAL / AMENDMENT / UNKNOWN
    role = o.amendment_role
    if role is not None and str(role).strip():
        role_norm = str(role).strip().upper()
        if role_norm != canonical:
            return (
                False,
                "FILING_ROLE_NOT_ORIGINAL: contradictory "
                f"form={o.form!r} role={role_norm} canonical={canonical}",
            )
        effective = role_norm
    else:
        effective = canonical
    if effective != "ORIGINAL":
        return (False, f"FILING_ROLE_NOT_ORIGINAL: role={effective} form={o.form!r}")
    return (True, "")


def select_balance_sheet_snapshot(
    observations: Sequence[MetricObservation],
    *,
    target_period: Optional[date],
    expected_cik: Optional[str] = None,
    cutoff: Optional[datetime] = None,
    slack_days: int = 5,
) -> BalanceSheetSnapshot:
    """Strict, fail-closed single-accession balance-sheet snapshot selector.

    Retains only the target-period observations from **exactly one** accession.
    It refuses (never mixes, never backfills, never picks the newest, never
    orders by accession string) when the accession is missing, when more than one
    accession is eligible, when the issuer is missing/mismatched, when the target
    period is absent, or when a fact is unavailable at the valuation cutoff.
    """
    obs = tuple(observations)
    if target_period is None:
        return BalanceSheetSnapshot(
            status=MetricReconciliationStatus.PERIOD_MISMATCH,
            detail="TARGET_PERIOD_REQUIRED: a balance-sheet target period is mandatory",
            candidates=obs,
        )
    # 0. Missing period identity fails closed (never silently excluded).
    missing_period = tuple(o for o in obs if o.period_end is None)
    if missing_period:
        return BalanceSheetSnapshot(
            status=MetricReconciliationStatus.PERIOD_MISMATCH,
            detail=(
                f"PERIOD_IDENTITY_MISSING: {len(missing_period)} balance-sheet "
                "observation(s) have no period_end; the snapshot fails closed "
                "rather than excluding them"
            ),
            candidates=obs,
        )
    # 1. Target-period filter (5-day slack); never infer/substitute a period.
    period_matched = tuple(
        o for o in obs
        if o.period_end is not None
        and abs((o.period_end - target_period).days) <= slack_days
    )
    if not period_matched:
        return BalanceSheetSnapshot(
            status=MetricReconciliationStatus.UNAVAILABLE,
            detail=(
                "NO_ELIGIBLE_OBSERVATIONS: no balance-sheet fact at target "
                f"period {target_period.isoformat()}"
            ),
            candidates=obs,
        )
    # 2. Issuer consistency (expected identity when provided; never combine issuers).
    expected = _norm_snapshot_cik(expected_cik)
    seen_ciks: set = set()
    for o in period_matched:
        cik = _norm_snapshot_cik(o.cik)
        if not cik:
            return BalanceSheetSnapshot(
                status=MetricReconciliationStatus.ISSUER_MISMATCH,
                detail="ISSUER_MISSING: a balance-sheet fact has no CIK",
                candidates=period_matched,
            )
        if expected and cik != expected:
            return BalanceSheetSnapshot(
                status=MetricReconciliationStatus.ISSUER_MISMATCH,
                detail=f"ISSUER_MISMATCH: fact CIK {cik} != expected {expected}",
                candidates=period_matched,
            )
        seen_ciks.add(cik)
    if len(seen_ciks) > 1:
        return BalanceSheetSnapshot(
            status=MetricReconciliationStatus.ISSUER_MISMATCH,
            detail=f"ISSUER_MISMATCH: observations span issuers {sorted(seen_ciks)}",
            candidates=period_matched,
        )
    issuer_matched = period_matched
    # 3. Filing availability at the valuation cutoff (never period_end as availability).
    if cutoff is not None:
        if not isinstance(cutoff, datetime) or cutoff.tzinfo is None:
            return BalanceSheetSnapshot(
                status=MetricReconciliationStatus.UNAVAILABLE,
                detail="CUTOFF_INVALID: a tz-aware cutoff is required for the snapshot",
                candidates=issuer_matched,
            )
        cutoff_utc = cutoff.astimezone(timezone.utc)
        available = []
        for o in issuer_matched:
            avail = getattr(o, "availability", None)
            if not isinstance(avail, datetime) or avail.tzinfo is None:
                return BalanceSheetSnapshot(
                    status=MetricReconciliationStatus.UNAVAILABLE,
                    detail=(
                        "AVAILABILITY_MISSING: a balance-sheet fact has no "
                        "timezone-aware availability at the valuation cutoff"
                    ),
                    candidates=issuer_matched,
                )
            if avail.astimezone(timezone.utc) > cutoff_utc:
                return BalanceSheetSnapshot(
                    status=MetricReconciliationStatus.UNAVAILABLE,
                    detail=(
                        "NOT_AVAILABLE_AT_CUTOFF: a balance-sheet fact becomes "
                        f"available {avail.astimezone(timezone.utc).isoformat()} "
                        f"after cutoff {cutoff_utc.isoformat()}"
                    ),
                    candidates=issuer_matched,
                )
            available.append(o)
        issuer_matched = tuple(available)
    # 4. Strict accession consistency.
    for o in issuer_matched:
        if not str(o.accession or "").strip():
            return BalanceSheetSnapshot(
                status=MetricReconciliationStatus.ACCESSION_MISMATCH,
                detail="ACCESSION_MISSING: a balance-sheet fact has no accession identity",
                candidates=issuer_matched,
            )
    accessions = sorted({str(o.accession).strip() for o in issuer_matched})
    if len(accessions) > 1:
        return BalanceSheetSnapshot(
            status=MetricReconciliationStatus.CROSS_ACCESSION_AMBIGUOUS,
            detail=(
                "CROSS_ACCESSION_AMBIGUOUS: multiple eligible accessions at the "
                f"target period {sorted(accessions)}; a single-accession snapshot "
                "is required (no supersession/newest heuristic)"
            ),
            candidates=issuer_matched,
        )
    accession = accessions[0]
    retained = tuple(o for o in issuer_matched if str(o.accession).strip() == accession)
    # 5. Exact period identity: the retained accession must carry exactly one
    # actual period_end. Multiple distinct periods (T184) refuse — never pick the
    # nearest period and never drop facts from the other period.
    periods = sorted({o.period_end for o in retained})
    if len(periods) != 1:
        return BalanceSheetSnapshot(
            status=MetricReconciliationStatus.MIXED_PERIOD,
            detail=(
                "MIXED_PERIOD: a single accession carries "
                f"{len(periods)} distinct balance-sheet period_end values "
                f"{[p.isoformat() for p in periods]}; exactly one exact period is "
                "required (no nearest-period selection, no fact dropping)"
            ),
            candidates=issuer_matched,
        )
    # 6. Original-filing-only: every retained observation must be positively
    # ORIGINAL. Amendment supersession is not implemented; an amendment, unknown
    # form, missing role or contradictory metadata refuses the snapshot.
    for o in retained:
        _role_ok, _role_detail = _original_filing_role(o)
        if not _role_ok:
            return BalanceSheetSnapshot(
                status=MetricReconciliationStatus.FILING_ROLE_NOT_ORIGINAL,
                detail=_role_detail,
                candidates=issuer_matched,
            )
    # 7. Financial-statement filing eligibility: only a periodic balance-sheet
    # filing may supply snapshot observations, even if ORIGINAL. One ineligible
    # or unknown form refuses the whole snapshot (no per-metric fallback).
    for o in retained:
        if not _financial_statement_eligible(o.form):
            return BalanceSheetSnapshot(
                status=MetricReconciliationStatus.FILING_NOT_FINANCIAL_STATEMENT,
                detail=(
                    "FILING_NOT_FINANCIAL_STATEMENT: "
                    f"form={o.form!r} is not an eligible balance-sheet "
                    "financial-statement filing"
                ),
                candidates=issuer_matched,
            )
    # 8. Same-accession form consistency: one accession is one filing identity
    # and must carry exactly one normalized form. Multiple distinct eligible
    # forms (e.g. 10-K + 10-Q under one accession) refuse the whole snapshot;
    # case/whitespace-equivalent forms are the same form. No preferred-form pick.
    _forms = {str(o.form).strip().upper() for o in retained}
    if len(_forms) != 1:
        return BalanceSheetSnapshot(
            status=MetricReconciliationStatus.FILING_FORM_INCONSISTENT,
            detail=(
                "FILING_FORM_INCONSISTENT: one accession carries "
                f"{len(_forms)} distinct forms {sorted(_forms)}; a single filing "
                "identity must have one form"
            ),
            candidates=issuer_matched,
        )
    selected = tuple(
        sorted(
            retained,
            key=lambda o: (
                o.metric.value,
                o.concept,
                o.period_end or date.min,
                o.value if o.value is not None else 0.0,
            ),
        )
    )
    return BalanceSheetSnapshot(
        observations=selected,
        accession=accession,
        candidates=issuer_matched,
    )


def reconcile_provider_against_observations(
    data: Any,
    observations: Sequence[MetricObservation],
    *,
    tolerance: float = DEFAULT_RECONCILIATION_TOLERANCE,
) -> MaterialMetricReport:
    """Reconcile a provider snapshot's material metrics against SEC observations.

    This is the production *validation* step: given facts already extracted from
    a SEC filing (``data.filing_facts.extract_facts`` → ``FilingFactObservation``,
    adapted with :func:`observation_from_fact`), decide whether each material
    provider value is independently verified. It performs no I/O and never
    fabricates an attestation — binding the result into a trusted qualification
    context is a separate step (see the T37 report: production ingestion remains
    BLOCKED on the fetch orchestration and a production attestation signer).
    """
    ttm = getattr(data, "ttm", None)
    currency = str(getattr(ttm, "currency", "USD") or "USD") if ttm is not None else "USD"
    raw_period = getattr(ttm, "period_end", None) if ttm is not None else None
    period_end = _as_date(raw_period)
    cik = str(getattr(data, "cik", "") or "")
    rows = []
    for metric in PRODUCTION_MATERIAL_METRICS:
        provider_value = None
        if ttm is not None:
            field = {
                CanonicalMetric.OPERATING_INCOME: "operating_income",
                CanonicalMetric.DEPRECIATION_AMORTIZATION: "depreciation_amortization",
                CanonicalMetric.INCOME_TAX: "income_tax",
                CanonicalMetric.CAPEX: "capex",
            }[metric]
            raw = getattr(ttm, field, None)
            if isinstance(raw, (int, float)):
                provider_value = float(raw)
        if provider_value is None:
            continue
        provider = MetricObservation(
            metric=metric,
            value=provider_value,
            concept="",
            period_type="ttm",
            period_end=period_end,
            currency=currency,
            unit="USD",
            cik=cik,
        )
        sec = _select_observation(observations, metric, period_end=period_end)
        rows.append(reconcile_metric(provider, sec, tolerance=tolerance))
    return reconcile_material_metrics(rows)


__all__ = [
    "ALLOWED_SEC_CONCEPTS",
    "ANNUAL_MATERIAL_METRICS",
    "CASH_CONCEPTS_UNSUPPORTED",
    "DebtConceptFamily",
    "DebtSelection",
    "CanonicalMetric",
    "DEFAULT_RECONCILIATION_ABS_FLOOR",
    "DEFAULT_RECONCILIATION_TOLERANCE",
    "MaterialMetricReport",
    "MetricObservation",
    "MetricReconciliation",
    "MetricReconciliationStatus",
    "PRODUCTION_MATERIAL_METRICS",
    "concept_metric",
    "debt_concept_family",
    "detect_operating_income_substitution",
    "observation_from_fact",
    "reconcile_material_metrics",
    "reconcile_metric",
    "reconcile_provider_against_observations",
    "select_annual_observation",
    "select_balance_sheet_observations",
    "select_balance_sheet_snapshot",
    "BalanceSheetSnapshot",
    "BALANCE_SHEET_FINANCIAL_STATEMENT_FORMS",
    "select_mutually_exclusive_debt",
]
