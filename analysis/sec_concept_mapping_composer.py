"""M3 SEC concept-to-metric mapping composer (T55).

For each real SEC fact this composes an authoritative M3 ``MappingDecision`` by
resolving the fact's concept through
:func:`data.sec_concept_resolver.resolve_concept` (a static us-gaap concept
catalog + identity/priority rules), then maps the accepted concept to its
canonical metric and records full provenance.

Design contract
---------------
* This is a *mapping* component, never a qualification authority. Its output is
  a set of canonical metric observations that feed the **existing** annual
  reconciliation unchanged. It never changes
  ``SecIngestionResult.qualified`` (structurally ``False``) and never turns a
  mapping into ``QUALIFIED``/``SOLVED``.
* It reuses the existing canonical tables (``ALLOWED_SEC_CONCEPTS``,
  ``concept_metric``, the T43/T45 debt families, ``CASH_CONCEPTS_UNSUPPORTED``)
  and the authoritative ``resolve_concept`` resolver. It does **not** introduce a
  second concept-mapping authority and never guesses a mapping from a name.
* It fails closed: an unknown / ambiguous / conflicting / wrongly-typed /
  dimensional / unsupported concept yields an explicit refusal, never a silent
  skip and never a zero.
* Provider values are never used as SEC evidence.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from datetime import date, datetime
from enum import Enum
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple, Union

from analysis.metric_reconciliation import (
    ALLOWED_SEC_CONCEPTS,
    CASH_CONCEPTS_UNSUPPORTED,
    CanonicalMetric,
    DEBT_FAMILY_METRIC,
    MetricReconciliationStatus,
    concept_metric,
    observation_from_fact,
    select_mutually_exclusive_debt,
)
from data import sec_concept_resolver as _m3
from data.filing_facts import FilingFactObservation

#: Taxonomy the composer resolves against. The namespace identifies us-gaap to
#: the resolver (``http://fasb.org/us-gaap/<year>``).
USGAAP_NAMESPACE = "http://fasb.org/us-gaap/2023"
USGAAP_TAXONOMY = "us-gaap"
USGAAP_TAXONOMY_VERSION = "2023"
_MONETARY = "monetaryItemType"
_DEFAULT_UNIT = "USD"

#: A consolidated period ``frame`` from SEC companyfacts looks like ``CY2023``,
#: ``CY2023Q1``, ``CY2023Q1I`` or ``CY2023Q1Q4``. Anything else on a fact that
#: carries a frame indicates a dimensional/non-consolidated context we refuse.
_PERIOD_FRAME_RE = re.compile(r"^CY\d{4}(Q[1-4])?(I|Q[1-4])?$")


def _local_name(concept: Any) -> str:
    return str(concept or "").strip().split(":")[-1]


# ---------------------------------------------------------------------------
# Static us-gaap concept catalog (declared structural meaning)
# ---------------------------------------------------------------------------
# local concept name -> (period_type, balance). period_type is ``duration`` for
# income-statement / cash-flow concepts and ``instant`` for balance-sheet
# concepts. ``balance`` is the XBRL balance (debit/credit).
_CONCEPT_SPECS: Mapping[str, Tuple[str, str]] = {
    # --- income statement / cash flow (duration) ---
    "Revenues": ("duration", "credit"),
    "RevenueFromContractWithCustomerExcludingAssessedTax": ("duration", "credit"),
    "RevenueFromContractWithCustomerIncludingAssessedTax": ("duration", "credit"),
    "SalesRevenueNet": ("duration", "credit"),
    "SalesRevenueGoodsNet": ("duration", "credit"),
    "SalesRevenueServicesNet": ("duration", "credit"),
    "OperatingIncomeLoss": ("duration", "credit"),
    "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest": ("duration", "credit"),
    "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments": ("duration", "credit"),
    "IncomeLossFromContinuingOperationsBeforeIncomeTaxesDomestic": ("duration", "credit"),
    "IncomeLossFromContinuingOperationsBeforeIncomeTaxesForeign": ("duration", "credit"),
    "NetIncomeLoss": ("duration", "credit"),
    "ProfitLoss": ("duration", "credit"),
    "NetIncomeLossAvailableToCommonStockholdersBasic": ("duration", "credit"),
    "DepreciationDepletionAndAmortization": ("duration", "debit"),
    "DepreciationAmortizationAndAccretionNet": ("duration", "debit"),
    "DepreciationAndAmortization": ("duration", "debit"),
    "Depreciation": ("duration", "debit"),
    "DepreciationNonproduction": ("duration", "debit"),
    "IncomeTaxExpenseBenefit": ("duration", "debit"),
    "IncomeTaxExpenseBenefitContinuingOperations": ("duration", "debit"),
    "PaymentsToAcquirePropertyPlantAndEquipment": ("duration", "debit"),
    "PaymentsToAcquireProductiveAssets": ("duration", "debit"),
    "PaymentsForCapitalImprovements": ("duration", "debit"),
    "PaymentsToAcquireOtherPropertyPlantAndEquipment": ("duration", "debit"),
    "IncreaseDecreaseInOperatingCapital": ("duration", "debit"),
    "IncreaseDecreaseInWorkingCapital": ("duration", "debit"),
    # --- balance sheet (instant) ---
    "FinanceLeaseLiability": ("instant", "credit"),
    "FinanceLeaseLiabilityNoncurrent": ("instant", "credit"),
    "FinanceLeaseLiabilityCurrent": ("instant", "credit"),
    "CashAndCashEquivalentsAtCarryingValue": ("instant", "debit"),
    "CashCashEquivalentsAndShortTermInvestments": ("instant", "debit"),
    "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents": ("instant", "debit"),
    "ShortTermInvestments": ("instant", "debit"),
    "MarketableSecuritiesCurrent": ("instant", "debit"),
    "AvailableForSaleSecuritiesCurrent": ("instant", "debit"),
    # --- debt families (instant) ---
    "DebtCurrent": ("instant", "credit"),
    "ShortTermBorrowings": ("instant", "credit"),
    "ShortTermDebt": ("instant", "credit"),
    "CommercialPaper": ("instant", "credit"),
    "OtherShortTermBorrowings": ("instant", "credit"),
    "ShortTermBankLoansAndNotesPayable": ("instant", "credit"),
    "LongTermDebtCurrent": ("instant", "credit"),
    "CurrentPortionOfLongTermDebt": ("instant", "credit"),
    "LongTermDebtAndCapitalLeaseObligationsCurrent": ("instant", "credit"),
    "LongTermDebt": ("instant", "credit"),
    "LongTermDebtAndCapitalLeaseObligations": ("instant", "credit"),
    "LongTermDebtAndCapitalLeaseObligationsIncludingCurrentMaturities": ("instant", "credit"),
    "DebtInstrumentCarryingAmount": ("instant", "credit"),
    "DebtLongtermAndShorttermCombinedAmount": ("instant", "credit"),
    "DebtAndCapitalLeaseObligations": ("instant", "credit"),
    "LongTermDebtNoncurrent": ("instant", "credit"),
}


def _build_catalog() -> Dict[str, "_m3.ConceptDefinition"]:
    catalog: Dict[str, "_m3.ConceptDefinition"] = {}
    for local, (period_type, balance) in _CONCEPT_SPECS.items():
        catalog[local] = _m3.ConceptDefinition(
            qname=f"{USGAAP_TAXONOMY}:{local}",
            namespace=USGAAP_NAMESPACE,
            taxonomy=USGAAP_TAXONOMY,
            taxonomy_version=USGAAP_TAXONOMY_VERSION,
            period_type=period_type,
            balance=balance,
            data_type=_MONETARY,
            unit=_DEFAULT_UNIT,
            dimensions=(),
        )
    return catalog


_CONCEPT_CATALOG: Mapping[str, "_m3.ConceptDefinition"] = _build_catalog()

#: Supported (catalogued) local concept names. Exposed for tests/traceability.
SUPPORTED_CONCEPTS: frozenset = frozenset(_CONCEPT_CATALOG)


# ---------------------------------------------------------------------------
# Explicit priority per metric (non-debt). Debt metrics use the T43/T45 family
# tables. Every priority list must be a subset of ALLOWED_SEC_CONCEPTS so the
# composer never invents a concept the canonical table does not already allow.
# ---------------------------------------------------------------------------
_METRIC_CONCEPT_PRIORITY: Mapping[CanonicalMetric, Tuple[str, ...]] = {
    CanonicalMetric.REVENUE: (
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "RevenueFromContractWithCustomerIncludingAssessedTax",
        "Revenues",
        "SalesRevenueNet",
        "SalesRevenueGoodsNet",
        "SalesRevenueServicesNet",
    ),
    CanonicalMetric.OPERATING_INCOME: ("OperatingIncomeLoss",),
    CanonicalMetric.PRETAX_INCOME: (
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments",
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesDomestic",
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesForeign",
    ),
    CanonicalMetric.NET_INCOME: (
        "NetIncomeLoss",
        "ProfitLoss",
        "NetIncomeLossAvailableToCommonStockholdersBasic",
    ),
    CanonicalMetric.DEPRECIATION_AMORTIZATION: (
        "DepreciationDepletionAndAmortization",
        "DepreciationAmortizationAndAccretionNet",
        "DepreciationAndAmortization",
        "Depreciation",
        "DepreciationNonproduction",
    ),
    CanonicalMetric.INCOME_TAX: (
        "IncomeTaxExpenseBenefit",
        "IncomeTaxExpenseBenefitContinuingOperations",
    ),
    CanonicalMetric.CAPEX: (
        "PaymentsToAcquirePropertyPlantAndEquipment",
        "PaymentsToAcquireProductiveAssets",
        "PaymentsForCapitalImprovements",
        "PaymentsToAcquireOtherPropertyPlantAndEquipment",
    ),
    CanonicalMetric.CHANGE_IN_NWC: (
        "IncreaseDecreaseInOperatingCapital",
        "IncreaseDecreaseInWorkingCapital",
    ),
    CanonicalMetric.FINANCE_LEASE_LIABILITY: (
        "FinanceLeaseLiability",
        "FinanceLeaseLiabilityNoncurrent",
        "FinanceLeaseLiabilityCurrent",
    ),
    # Only true cash is accepted; the combined/restricted concepts are refused
    # via CASH_CONCEPTS_UNSUPPORTED (T41 RA-1), so they are not prioritised.
    CanonicalMetric.CASH_AND_EQUIVALENTS: (
        "CashAndCashEquivalentsAtCarryingValue",
    ),
    CanonicalMetric.SHORT_TERM_INVESTMENTS: (
        "ShortTermInvestments",
        "MarketableSecuritiesCurrent",
        "AvailableForSaleSecuritiesCurrent",
    ),
}

# Fail loudly at import if a priority list ever drifts outside the canonical
# table (a competing authority would be a silent correctness regression).
for _m, _names in _METRIC_CONCEPT_PRIORITY.items():
    _allowed = set(ALLOWED_SEC_CONCEPTS.get(_m, frozenset()))
    if not set(_names) <= _allowed:
        raise RuntimeError(
            f"T55 priority for {_m.value} is not a subset of ALLOWED_SEC_CONCEPTS: "
            f"{sorted(set(_names) - _allowed)}"
        )

# local concept -> (metric, priority index)
_PRIORITY_INDEX: Dict[str, Tuple[CanonicalMetric, int]] = {}
for _m, _names in _METRIC_CONCEPT_PRIORITY.items():
    for _i, _n in enumerate(_names):
        _PRIORITY_INDEX[_n] = (_m, _i)

#: Metrics selected through the mutually-exclusive debt family logic.
_DEBT_METRICS = frozenset(DEBT_FAMILY_METRIC.values())

#: T174: D&A concept tiers. A combined depreciation+amortization(+depletion/
#: accretion) measure is the required FCF D&A add-back. The pure-depreciation
#: concepts are narrower *components* of that measure: they must never be treated
#: as an equal alternative to a combined concept, and never summed with it (the
#: component is a subset of the combined amount).
_DA_COMBINED_CONCEPTS = frozenset(
    {
        "DepreciationDepletionAndAmortization",
        "DepreciationAmortizationAndAccretionNet",
        "DepreciationAndAmortization",
    }
)
_DA_COMPONENT_CONCEPTS = frozenset({"Depreciation", "DepreciationNonproduction"})


class CompositionStatus(str, Enum):
    ACCEPTED = "accepted"
    UNKNOWN_CONCEPT = "unknown_concept"
    METRIC_UNRECOGNISED = "metric_unrecognised"
    AMBIGUOUS_CONCEPT = "ambiguous_concept"
    REFUSED_CONCEPT = "refused_concept"
    UNIT_INCOMPATIBLE = "unit_incompatible"
    DIMENSIONAL_CONTEXT_UNSUPPORTED = "dimensional_context_unsupported"
    MISSING_METADATA = "missing_metadata"
    NON_ANNUAL = "non_annual"
    AMBIGUOUS_SELECTION = "ambiguous_selection"
    DEBT_FAMILY_VIOLATION = "debt_family_violation"


@dataclass(frozen=True)
class ComposedObservation:
    """One SEC fact resolved to a canonical metric, with full provenance."""

    metric: CanonicalMetric
    fact: FilingFactObservation
    decision: "_m3.MappingDecision"
    concept: str
    namespace: str
    unit: str
    period_end: date
    accession_number: str
    cik: str
    form: str
    rule_id: str
    rule_rationale: str
    priority: int
    # Share-observation extensions (additive; default empty for financial metrics).
    period_start: Optional[date] = None
    availability: Optional[datetime] = None
    dimensions: Tuple[Tuple[str, str], ...] = ()
    caliber: Optional[str] = None
    scope: Optional[str] = None
    target_ticker: Optional[str] = None
    target_share_class: Optional[str] = None

    def as_dict(self) -> Dict[str, Any]:
        return {
            "metric": self.metric.value,
            "concept": self.concept,
            "namespace": self.namespace,
            "unit": self.unit,
            "period_end": self.period_end.isoformat(),
            "period_start": self.period_start.isoformat() if self.period_start else None,
            "availability": self.availability.isoformat() if self.availability else None,
            "dimensions": [list(pair) for pair in self.dimensions],
            "caliber": self.caliber,
            "scope": self.scope,
            "target_ticker": self.target_ticker,
            "target_share_class": self.target_share_class,
            "accession_number": self.accession_number,
            "cik": self.cik,
            "form": self.form,
            "rule_id": self.rule_id,
            "rule_rationale": self.rule_rationale,
            "priority": self.priority,
            "mapping_status": self.decision.status.value,
            "mapping_fingerprint": self.decision.fingerprint(),
        }


@dataclass(frozen=True)
class ComposedRefusal:
    """A controlled, explicit refusal — never a silent skip or a zero."""

    concept: str
    status: CompositionStatus
    reason_codes: Tuple[str, ...]
    detail: str
    metric: Optional[CanonicalMetric] = None
    decision: Optional["_m3.MappingDecision"] = None

    def as_dict(self) -> Dict[str, Any]:
        return {
            "concept": self.concept,
            "status": self.status.value,
            "reason_codes": list(self.reason_codes),
            "detail": self.detail,
            "metric": self.metric.value if self.metric is not None else None,
            "mapping_status": (
                self.decision.status.value if self.decision is not None else None
            ),
        }


@dataclass(frozen=True)
class CompositionResult:
    """Composer output: canonical observations + refusals + decisions."""

    annual: Mapping[str, Tuple[FilingFactObservation, ...]]
    accepted: Tuple[ComposedObservation, ...]
    refusals: Tuple[ComposedRefusal, ...]
    decisions: Tuple["_m3.MappingDecision", ...]
    debt_selection_ok: Optional[bool] = None

    def accepted_metrics(self) -> Tuple[CanonicalMetric, ...]:
        return tuple(sorted({o.metric for o in self.accepted}, key=lambda m: m.value))

    def refusal_codes(self) -> Tuple[str, ...]:
        return tuple(
            sorted(
                {f"{r.status.value}:{code}" for r in self.refusals for code in (r.reason_codes or (r.status.value,))}
            )
        )

    def as_dict(self) -> Dict[str, Any]:
        return {
            "annual": {
                metric: [fact.provenance.as_dict() for fact in facts]
                for metric, facts in self.annual.items()
            },
            "accepted": [o.as_dict() for o in self.accepted],
            "refusals": [r.as_dict() for r in self.refusals],
            "debt_selection_ok": self.debt_selection_ok,
        }


def _identity_rule(local: str, metric: CanonicalMetric) -> "_m3.MappingRule":
    qname = f"{USGAAP_TAXONOMY}:{local}"
    return _m3.MappingRule(
        rule_id=f"t55:{metric.value}:{local}",
        version="1.0.0",
        source_qname=qname,
        target_qname=qname,
        taxonomy=USGAAP_TAXONOMY,
        taxonomy_version=USGAAP_TAXONOMY_VERSION,
        rationale=f"{local} is the canonical us-gaap concept for {metric.value}",
    )


def compose_observation(
    fact: Any,
    *,
    taxonomy: str = USGAAP_TAXONOMY,
    namespace: str = USGAAP_NAMESPACE,
    taxonomy_version: str = USGAAP_TAXONOMY_VERSION,
) -> Union[ComposedObservation, ComposedRefusal]:
    """Resolve one SEC fact to a canonical metric (``ComposedObservation``) or
    refuse it explicitly (``ComposedRefusal``). Never guesses."""
    if not isinstance(fact, FilingFactObservation):
        return ComposedRefusal(
            concept="",
            status=CompositionStatus.MISSING_METADATA,
            reason_codes=("NOT_A_FILING_FACT",),
            detail="not a data.filing_facts.FilingFactObservation",
        )

    prov = fact.provenance
    local = _local_name(getattr(prov, "concept", ""))

    definition = _CONCEPT_CATALOG.get(local)
    if definition is None:
        return ComposedRefusal(
            concept=local,
            status=CompositionStatus.UNKNOWN_CONCEPT,
            reason_codes=("UNKNOWN_CONCEPT",),
            detail=f"{local!r} is not a recognised us-gaap concept in the catalog",
        )

    # Recognised but unsupported cash concepts (T41 RA-1) — refuse, never
    # relabel a combined/restricted cash concept as cash.
    if local in CASH_CONCEPTS_UNSUPPORTED:
        return ComposedRefusal(
            concept=local,
            status=CompositionStatus.REFUSED_CONCEPT,
            reason_codes=("CASH_CONCEPT_UNSUPPORTED",),
            detail=f"{local!r} is cash-like but not the model's cash definition",
            metric=CanonicalMetric.CASH_AND_EQUIVALENTS,
        )

    # Unit / currency compatibility.
    if str(getattr(prov, "unit", "")) != definition.unit:
        return ComposedRefusal(
            concept=local,
            status=CompositionStatus.UNIT_INCOMPATIBLE,
            reason_codes=("UNIT_MISMATCH",),
            detail=f"unit {getattr(prov, 'unit', None)!r} != {definition.unit!r}",
        )

    # Dimensional / non-consolidated context.
    frame = getattr(prov, "frame", None)
    if frame is not None and not _PERIOD_FRAME_RE.match(str(frame)):
        return ComposedRefusal(
            concept=local,
            status=CompositionStatus.DIMENSIONAL_CONTEXT_UNSUPPORTED,
            reason_codes=("DIMENSIONAL_CONTEXT",),
            detail=f"frame {frame!r} is not a consolidated period frame",
        )

    # Build the M3 identity from the fact (M2 gate stays authoritative).
    identity, codes = _m3.concept_identity_from_observation(
        fact,
        taxonomy=taxonomy,
        namespace=namespace,
        taxonomy_version=taxonomy_version,
    )
    if identity is None:
        return ComposedRefusal(
            concept=local,
            status=CompositionStatus.MISSING_METADATA,
            reason_codes=tuple(codes) or ("IDENTITY_UNBUILT",),
            detail="concept identity could not be built from the fact",
        )

    metric = concept_metric(getattr(prov, "concept", ""))
    if metric is None:
        return ComposedRefusal(
            concept=local,
            status=CompositionStatus.METRIC_UNRECOGNISED,
            reason_codes=("METRIC_UNRECOGNISED",),
            detail=f"{local!r} maps to no canonical metric",
        )

    rule = _identity_rule(local, metric)
    decision = _m3.resolve_concept(
        _m3.MappingEvidence(
            source_identity=identity,
            source_definition=definition,
            target_candidates=(definition,),
            rules=(rule,),
        )
    )
    if not decision.accepted:
        status = (
            CompositionStatus.AMBIGUOUS_CONCEPT
            if decision.status is _m3.MappingStatus.AMBIGUOUS
            else CompositionStatus.REFUSED_CONCEPT
        )
        return ComposedRefusal(
            concept=local,
            status=status,
            reason_codes=tuple(sorted({c.value for c in decision.reason_codes})),
            detail=decision.detail or "mapping not accepted",
            metric=metric,
            decision=decision,
        )

    priority = _PRIORITY_INDEX.get(local, (metric, 0))[1]
    return ComposedObservation(
        metric=metric,
        fact=fact,
        decision=decision,
        concept=identity.qname,
        namespace=identity.namespace,
        unit=str(getattr(prov, "unit", "")),
        period_end=prov.period_end,
        accession_number=str(getattr(prov, "accession_number", "") or ""),
        cik=str(getattr(prov, "cik", "") or ""),
        form=str(getattr(prov, "form", "") or ""),
        rule_id=rule.rule_id,
        rule_rationale=rule.rationale,
        priority=priority,
    )


def _select_non_debt(
    metric: CanonicalMetric, items: Sequence[ComposedObservation]
) -> Tuple[List[ComposedObservation], List[ComposedRefusal]]:
    """Per period: reject a metric carrying two distinct values, else pick the
    highest-priority concept."""
    by_period: Dict[date, List[ComposedObservation]] = {}
    for obs in items:
        by_period.setdefault(obs.period_end, []).append(obs)
    selected: List[ComposedObservation] = []
    refusals: List[ComposedRefusal] = []
    for period, same in by_period.items():
        distinct = {round(float(o.fact.value), 6) for o in same}
        if len(distinct) > 1:
            refusals.append(
                ComposedRefusal(
                    concept=",".join(sorted({o.concept for o in same})),
                    status=CompositionStatus.AMBIGUOUS_SELECTION,
                    reason_codes=("AMBIGUOUS_SELECTION",),
                    detail=f"{metric.value} @ {period.isoformat()}: {len(distinct)} distinct values",
                    metric=metric,
                )
            )
            continue
        selected.append(min(same, key=lambda o: o.priority))
    return selected, refusals


def _select_depreciation_amortization(
    items: Sequence[ComposedObservation],
) -> Tuple[List[ComposedObservation], List[ComposedRefusal]]:
    """T174: select the combined D&A measure; never a pure-depreciation component.

    A combined concept (``DepreciationDepletionAndAmortization`` /
    ``DepreciationAmortizationAndAccretionNet`` / ``DepreciationAndAmortization``)
    is the required measure. Pure ``Depreciation`` / ``DepreciationNonproduction``
    are narrower *components*: they are never selected as a substitute and never
    summed. Rules:

    * Combined concepts present -> apply the standard per-period distinct-value
      check *among combined concepts only* (two conflicting combined concepts at
      one period remain ``AMBIGUOUS_SELECTION`` — fail closed); component facts
      are ignored so they cannot create spurious ambiguity.
    * Only components present -> the required combined measure is missing; refuse
      (``COMBINED_DA_MISSING``) rather than substitute the narrower fact.
    """
    combined = [o for o in items if _local_name(o.concept) in _DA_COMBINED_CONCEPTS]
    components = [o for o in items if _local_name(o.concept) in _DA_COMPONENT_CONCEPTS]

    selected, refusals = _select_non_debt(
        CanonicalMetric.DEPRECIATION_AMORTIZATION, combined
    )
    if not combined and components:
        refusals.append(
            ComposedRefusal(
                concept=",".join(sorted({o.concept for o in components})),
                status=CompositionStatus.MISSING_METADATA,
                reason_codes=("COMBINED_DA_MISSING",),
                detail=(
                    "only a pure depreciation component is present; the combined "
                    "D&A measure is required (component not substituted or summed)"
                ),
                metric=CanonicalMetric.DEPRECIATION_AMORTIZATION,
            )
        )
    return selected, refusals


def _is_duration_concept(local: str) -> bool:
    spec = _CONCEPT_SPECS.get(local)
    return bool(spec) and spec[0] == "duration"


def _is_annual_fact(fact: FilingFactObservation) -> bool:
    """Mirror ``analysis.sec_evidence_ingestion._is_annual`` (10-K/20-F, 300-400d).

    Kept identical so the composer's ``annual`` output has the same admissibility
    the existing annual reconciliation expects. It is replicated (not imported)
    to keep ``composer -> sec_evidence_ingestion`` out of the import graph, so a
    future production wiring of the composer cannot create an import cycle.
    """
    prov = fact.provenance
    form = str(getattr(prov, "form", "") or "")
    if not form.startswith(("10-K", "20-F")):
        return False
    start = getattr(prov, "period_start", None)
    end = getattr(prov, "period_end", None)
    if not isinstance(start, date) or not isinstance(end, date):
        return False
    return 300 <= (end - start).days <= 400


def _debt_component_defect(obs: ComposedObservation) -> Optional[str]:
    """Return a refusal reason if a debt component value is unusable, else None.

    A debt (balance-sheet liability) component must be present, numeric, finite
    and non-negative; zero is valid. Missing / NaN / ±inf / negative / malformed
    values are refused — never coerced to zero and never offset by a positive
    sibling (T57 F2). This is the composer-boundary counterpart of the T45
    ``IMPLAUSIBLE_VALUE`` guard, which lives in ``reconcile_material_metrics`` and
    is not on this path.
    """
    value = getattr(obs.fact, "value", None)
    if value is None:
        return "missing debt component value"
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return f"non-numeric debt component value {value!r}"
    v = float(value)
    if not math.isfinite(v):
        return f"non-finite debt component value {v!r}"
    if v < 0.0:
        return f"negative debt component value {v!r}"
    return None


def _select_debt(
    debt_by_period: Mapping[date, Sequence[ComposedObservation]],
    refusals: List[ComposedRefusal],
) -> Optional[bool]:
    """Run the T43/T45 mutually-exclusive debt selection verbatim per period.

    Debt facts are balance-sheet (instant) observations, so they are validated
    here and never injected into the duration ``annual`` reconciliation.

    T57 F2: every debt component is first validated individually (present,
    numeric, finite, non-negative). A period carrying an invalid component is
    refused outright and is **not** passed to the selection — so a negative
    component can never be offset by a positive one into an apparently valid
    total. The existing family-overlap selection is otherwise unchanged.
    """
    if not debt_by_period:
        return None
    ok_all = True
    for period, items in debt_by_period.items():
        invalid = False
        for o in items:
            defect = _debt_component_defect(o)
            if defect is None:
                continue
            invalid = True
            ok_all = False
            refusals.append(
                ComposedRefusal(
                    concept=_local_name(o.concept),
                    status=CompositionStatus.DEBT_FAMILY_VIOLATION,
                    reason_codes=(MetricReconciliationStatus.IMPLAUSIBLE_VALUE.value,),
                    detail=f"{o.metric.value} @ {period.isoformat()}: {defect}",
                    metric=o.metric,
                )
            )
        if invalid:
            # Never aggregate a period that carries an invalid component.
            continue
        adapted = [
            observation_from_fact(o.fact, o.metric, period_type="annual")
            for o in items
        ]
        selection = select_mutually_exclusive_debt(adapted, period_end=period)
        if not selection.ok:
            ok_all = False
            for row in selection.rows:
                refusals.append(
                    ComposedRefusal(
                        concept=",".join(sorted({_local_name(o.concept) for o in items})),
                        status=CompositionStatus.DEBT_FAMILY_VIOLATION,
                        reason_codes=(row.status.value,),
                        detail=getattr(row, "detail", "") or "debt family overlap",
                        metric=getattr(row, "metric", None),
                    )
                )
    return ok_all


def compose_metric_observations(
    observations: Sequence[Any],
    *,
    taxonomy: str = USGAAP_TAXONOMY,
    namespace: str = USGAAP_NAMESPACE,
    taxonomy_version: str = USGAAP_TAXONOMY_VERSION,
) -> CompositionResult:
    """Compose canonical metric observations from SEC facts.

    ``annual`` has the same shape the existing ``_select_annual`` produces
    (``metric_value -> tuple of facts, newest first``) and contains only the
    annual *duration* facts the existing annual reconciliation consumes. Instant
    balance-sheet facts (cash, debt) are mapped and — for debt — validated
    against the T43/T45 mutually-exclusive families, but are never injected into
    the duration reconciliation.
    """
    accepted: List[ComposedObservation] = []
    refusals: List[ComposedRefusal] = []
    decisions: List["_m3.MappingDecision"] = []

    for fact in observations:
        result = compose_observation(
            fact,
            taxonomy=taxonomy,
            namespace=namespace,
            taxonomy_version=taxonomy_version,
        )
        if isinstance(result, ComposedObservation):
            accepted.append(result)
            decisions.append(result.decision)
        else:
            refusals.append(result)
            if result.decision is not None:
                decisions.append(result.decision)

    # Duration facts must be annual (10-K/20-F, 300-400 days); a non-annual
    # duration fact is refused explicitly, never silently skipped.
    annual_duration: List[ComposedObservation] = []
    for obs in accepted:
        if not _is_duration_concept(_local_name(obs.concept)):
            continue
        if _is_annual_fact(obs.fact):
            annual_duration.append(obs)
        else:
            refusals.append(
                ComposedRefusal(
                    concept=obs.concept,
                    status=CompositionStatus.NON_ANNUAL,
                    reason_codes=("NON_ANNUAL",),
                    detail="duration fact is not an annual 10-K/20-F 300-400d fact",
                    metric=obs.metric,
                )
            )

    by_metric: Dict[CanonicalMetric, List[ComposedObservation]] = {}
    for obs in annual_duration:
        if obs.metric in _DEBT_METRICS:
            continue
        by_metric.setdefault(obs.metric, []).append(obs)

    annual_lists: Dict[str, List[FilingFactObservation]] = {}
    for metric, items in by_metric.items():
        if metric is CanonicalMetric.DEPRECIATION_AMORTIZATION:
            selected, sel_refusals = _select_depreciation_amortization(items)
        else:
            selected, sel_refusals = _select_non_debt(metric, items)
        refusals.extend(sel_refusals)
        for obs in selected:
            annual_lists.setdefault(metric.value, []).append(obs.fact)

    debt_by_period: Dict[date, List[ComposedObservation]] = {}
    for obs in accepted:
        if obs.metric in _DEBT_METRICS:
            debt_by_period.setdefault(obs.period_end, []).append(obs)
    debt_ok = _select_debt(debt_by_period, refusals)

    annual: Dict[str, Tuple[FilingFactObservation, ...]] = {
        metric: tuple(
            sorted(facts, key=lambda f: f.provenance.period_end, reverse=True)
        )
        for metric, facts in annual_lists.items()
    }
    return CompositionResult(
        annual=annual,
        accepted=tuple(accepted),
        refusals=tuple(refusals),
        decisions=tuple(decisions),
        debt_selection_ok=debt_ok,
    )


__all__ = [
    "USGAAP_NAMESPACE",
    "USGAAP_TAXONOMY",
    "USGAAP_TAXONOMY_VERSION",
    "SUPPORTED_CONCEPTS",
    "CompositionStatus",
    "ComposedObservation",
    "ComposedRefusal",
    "CompositionResult",
    "compose_observation",
    "compose_metric_observations",
]
