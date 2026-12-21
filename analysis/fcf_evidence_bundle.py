"""T149 — immutable FCF evidence bundle (additive; no numerical change, no trust minting).

Preserves the genuine raw ``FilingFactObservation`` objects and the derivation relationships
(quarter←YTD, four-quarter TTM, two NWC snapshots) that underlie a T144 FCF result, so a future
qualification layer can inspect the actual source observations. The bundle holds **references** to
the caller-supplied originals (never copies/mutates them) and mints no attestation, signature or trust.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Mapping, Optional, Sequence, Tuple

_COMPONENTS = ("EBIT", "D_AND_A", "CAPEX", "INCOME_TAX", "PRETAX")
#: A full-year period is at least this many days (fail-closed annual detection).
_ANNUAL_DAYS = 350
#: Expected FCFResult attribute holding each component's TTM value (for cross-check).
_FCF_ATTR = {
    "EBIT": "ebit",
    "D_AND_A": "depreciation_amortization",
    "CAPEX": "capital_expenditure",
    "INCOME_TAX": "tax_expense",
    "PRETAX": "pretax_income",
}


@dataclass(frozen=True)
class ComponentInput:
    ttm: Any
    quarters: Tuple[Any, ...]
    raw_observations: Tuple[Any, ...]


@dataclass(frozen=True)
class NWCInput:
    result: Any
    current_observations: Tuple[Any, ...]
    previous_observations: Tuple[Any, ...]


@dataclass(frozen=True)
class ComponentEvidence:
    name: str
    concept: str
    ttm: Any
    quarters: Tuple[Any, ...]
    raw_observations: Tuple[Any, ...]
    derivation: Tuple[str, ...]


@dataclass(frozen=True)
class SnapshotEvidence:
    period_end: date
    observations: Tuple[Any, ...]


@dataclass(frozen=True)
class NWCEvidence:
    result: Any
    current: SnapshotEvidence
    previous: SnapshotEvidence


@dataclass(frozen=True)
class FCFEvidenceBundle:
    fcf: Any
    cik: str
    period_start: date
    period_end: date
    currency: str
    unit: str
    components: Tuple[ComponentEvidence, ...]
    nwc: NWCEvidence
    availability: datetime
    as_of: datetime


@dataclass(frozen=True)
class EvidenceBundleResult:
    ok: bool
    bundle: Optional[FCFEvidenceBundle] = None
    reasons: Tuple[str, ...] = ()


def _refuse(code: str) -> EvidenceBundleResult:
    return EvidenceBundleResult(ok=False, reasons=(code,))


def _cik(v: Any) -> str:
    return str(v or "").strip().lstrip("0") or "0"


def _validate_component(name: str, ci: Any, *, fcf: Any, as_of: datetime):
    if ci is None or getattr(ci, "ttm", None) is None:
        return f"MISSING_{name}"
    ttm = ci.ttm
    if _cik(ttm.cik) != _cik(fcf.cik):
        return f"{name}_CIK_MISMATCH"
    if ttm.unit != fcf.unit:
        return f"{name}_UNIT_MISMATCH"
    if ttm.period_start != fcf.period_start or ttm.period_end != fcf.period_end:
        return f"{name}_PERIOD_MISMATCH"
    if len(ci.quarters) != 4:
        return f"{name}_QUARTER_COUNT"
    q_ids = tuple((q.fiscal_year, q.fiscal_quarter) for q in ci.quarters)
    if q_ids != tuple(ttm.fiscal_quarters):
        return f"{name}_QUARTER_IDENTITY_MISMATCH"
    if abs(float(getattr(fcf, _FCF_ATTR[name])) - float(ttm.value)) > 1e-6:
        return f"{name}_FCF_VALUE_MISMATCH"
    accessions = set(ttm.source_accessions)
    if not ci.raw_observations:
        return f"MISSING_{name}_RAW"
    for o in ci.raw_observations:
        p = o.provenance
        if p.concept != ttm.concept:
            return f"{name}_RAW_CONCEPT_MISMATCH"
        if _cik(p.cik) != _cik(fcf.cik):
            return f"{name}_RAW_CIK_MISMATCH"
        if p.unit != fcf.unit:
            return f"{name}_RAW_UNIT_MISMATCH"
        if o.availability is None or o.availability > as_of:
            return f"{name}_RAW_AVAILABILITY"
        if p.accession_number not in accessions:
            return f"{name}_ACCESSION_NOT_LINKED"
    # T150C: explicit fiscal-period source pairing (no closest-earlier selection).
    by_end = {}
    for o in ci.raw_observations:
        pe = o.provenance.period_end
        if pe in by_end:
            return f"{name}_DUPLICATE_SOURCE_PERIOD"
        by_end[pe] = o
    expected_method = {1: "reported_standalone", 2: "ytd_difference", 3: "ytd_difference", 4: "annual_minus_ytd"}
    required_ends = set()
    for q in ci.quarters:
        required_ends.add(q.period_end)
        if q.fiscal_quarter != 1:
            required_ends.add(q.period_start - timedelta(days=1))
    for pe in by_end:
        if pe not in required_ends:
            return f"{name}_UNRELATED_SOURCE"
    for q in sorted(ci.quarters, key=lambda x: (x.fiscal_year, x.fiscal_quarter)):
        fq = q.fiscal_quarter
        cur = by_end.get(q.period_end)
        if cur is None:
            return f"{name}_Q{fq}_MISSING_SOURCE"
        if q.calculation_method != expected_method.get(fq):
            return f"{name}_Q{fq}_METHOD_MISMATCH"
        cps = cur.provenance.period_start
        dur = (cur.provenance.period_end - cps).days if cps is not None else None
        if fq == 1:
            if cps != q.period_start:
                return f"{name}_Q1_PERIOD_START_MISMATCH"
            if dur is None or not (0 < dur < _ANNUAL_DAYS):
                return f"{name}_Q1_DURATION_MISMATCH"
            if abs(float(q.value) - float(cur.value)) > 1e-6:
                return f"{name}_Q1_ARITHMETIC_MISMATCH"
        else:
            prior = by_end.get(q.period_start - timedelta(days=1))
            if prior is None:
                return f"{name}_Q{fq}_MISSING_PRIOR_SOURCE"
            if cps != prior.provenance.period_start:
                return f"{name}_Q{fq}_PERIOD_START_MISMATCH"
            if fq == 4:
                if dur is None or dur < _ANNUAL_DAYS:
                    return f"{name}_Q4_DURATION_MISMATCH"
            elif dur is None or not (0 < dur < _ANNUAL_DAYS):
                return f"{name}_Q{fq}_DURATION_MISMATCH"
            if abs(float(q.value) - (float(cur.value) - float(prior.value))) > 1e-6:
                return f"{name}_Q{fq}_ARITHMETIC_MISMATCH"
    return None


def _validate_snapshot(label: str, obs: Sequence[Any], expected_end: date, *, fcf: Any, as_of: datetime):
    if not obs:
        return f"MISSING_{label}_EVIDENCE"
    for o in obs:
        p = o.provenance
        if getattr(p, "period_start", None) is not None:
            return f"{label}_NOT_INSTANT"
        if p.period_end != expected_end:
            return f"{label}_PERIOD_END_MISMATCH"
        if _cik(p.cik) != _cik(fcf.cik):
            return f"{label}_CIK_MISMATCH"
        if p.unit != fcf.unit:
            return f"{label}_UNIT_MISMATCH"
        if o.availability is None or o.availability > as_of:
            return f"{label}_AVAILABILITY"
    return None


def build_fcf_evidence_bundle(
    *,
    fcf: Any,
    components: Mapping[str, Any],
    nwc: Any,
    as_of: datetime,
) -> EvidenceBundleResult:
    if not isinstance(as_of, datetime):
        return _refuse("AS_OF_INVALID")
    if fcf is None or not getattr(fcf, "ok", False):
        return _refuse("FCF_NOT_OK")

    for name in _COMPONENTS:
        err = _validate_component(name, components.get(name), fcf=fcf, as_of=as_of)
        if err:
            return _refuse(err)

    result = getattr(nwc, "result", None) if nwc is not None else None
    if result is None or not getattr(result, "ok", False):
        return _refuse("NWC_NOT_OK")
    if getattr(result, "currency", None) != fcf.unit:
        return _refuse("NWC_CURRENCY_MISMATCH")
    if getattr(result, "current_period_end", None) != fcf.period_end:
        return _refuse("NWC_CURRENT_PERIOD_MISMATCH")
    if result.previous_period_end != fcf.period_start - timedelta(days=1):
        return _refuse("NWC_PREVIOUS_PERIOD_MISMATCH")
    if abs(float(fcf.delta_nwc) - float(result.delta_nwc)) > 1e-6:
        return _refuse("NWC_DELTA_MISMATCH")
    for label, obs, end in (
        ("NWC_CURRENT", nwc.current_observations, result.current_period_end),
        ("NWC_PREVIOUS", nwc.previous_observations, result.previous_period_end),
    ):
        err = _validate_snapshot(label, obs, end, fcf=fcf, as_of=as_of)
        if err:
            return _refuse(err)

    comp_evidence = tuple(
        ComponentEvidence(
            name=name,
            concept=components[name].ttm.concept,
            ttm=components[name].ttm,
            quarters=tuple(components[name].quarters),
            raw_observations=tuple(components[name].raw_observations),
            derivation=tuple(q.calculation_method for q in components[name].quarters),
        )
        for name in _COMPONENTS
    )
    avail = max(
        [c.ttm.availability for c in comp_evidence]
        + [o.availability for o in nwc.current_observations]
        + [o.availability for o in nwc.previous_observations]
    )
    bundle = FCFEvidenceBundle(
        fcf=fcf,
        cik=fcf.cik,
        period_start=fcf.period_start,
        period_end=fcf.period_end,
        currency=fcf.currency,
        unit=fcf.unit,
        components=comp_evidence,
        nwc=NWCEvidence(
            result=result,
            current=SnapshotEvidence(result.current_period_end, tuple(nwc.current_observations)),
            previous=SnapshotEvidence(result.previous_period_end, tuple(nwc.previous_observations)),
        ),
        availability=avail,
        as_of=as_of,
    )
    return EvidenceBundleResult(ok=True, bundle=bundle)


__all__ = [
    "ComponentInput",
    "NWCInput",
    "ComponentEvidence",
    "SnapshotEvidence",
    "NWCEvidence",
    "FCFEvidenceBundle",
    "EvidenceBundleResult",
    "build_fcf_evidence_bundle",
]
