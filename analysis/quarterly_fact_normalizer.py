"""T139 — pure, fail-closed quarterly / YTD financial fact normalizer.

Converts a homogeneous set of **duration** ``FilingFactObservation`` facts (one CIK, concept,
unit, taxonomy, dimensions) into **standalone quarterly** facts using the standard YTD
transformations:

* Q1 = the 3-month standalone YTD fact (directly reported),
* Q2 = 6-month YTD − 3-month YTD,
* Q3 = 9-month YTD − 6-month YTD,
* Q4 = annual − 9-month YTD.

Derived quarters are **marked derived** and never presented as directly reported by SEC. The
normalizer mints no provenance and no ``ProvenanceAttestation``; it only re-labels existing
facts. It does not handle **instant** facts (balance-sheet ΔNWC) — those are refused as
``UNSUPPORTED_PERIOD_TYPE`` and must be derived separately from balance-sheet observations.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Optional, Sequence, Tuple

_METHOD_Q1 = "reported_standalone"
_METHOD_DIFF = "ytd_difference"
_METHOD_ANNUAL = "annual_minus_ytd"
#: A period this long is treated as the fiscal-year (annual) fact; exactly one is required.
_ANNUAL_MIN_DAYS = 300


@dataclass(frozen=True)
class NormalizedQuarter:
    cik: str
    fiscal_year: int
    fiscal_quarter: int
    period_start: date
    period_end: date
    value: float
    concept: str
    unit: str
    calculation_method: str
    source_accessions: Tuple[str, ...]
    availability: datetime
    derived: bool
    reasons: Tuple[str, ...] = ()


@dataclass(frozen=True)
class NormalizationResult:
    quarters: Tuple[NormalizedQuarter, ...] = ()
    refusals: Tuple[str, ...] = ()


def _cik(v: Any) -> str:
    return str(v or "").strip().lstrip("0") or "0"


def _start(o: Any) -> Optional[date]:
    return getattr(o.provenance, "period_start", None)


def _end(o: Any) -> date:
    return o.provenance.period_end


def _is_amendment(o: Any) -> bool:
    return str(getattr(o.provenance, "form", "") or "").endswith("/A")


def _span_days(o: Any) -> int:
    return (_end(o) - _start(o)).days


def normalize_quarters(
    observations: Sequence[Any], *, now: Optional[datetime] = None
) -> NormalizationResult:
    """Normalize duration facts into standalone quarters (fail-closed)."""
    obs = tuple(observations or ())
    if not obs:
        return NormalizationResult(refusals=("NO_OBSERVATIONS",))

    head = obs[0].provenance
    cik, concept, unit = _cik(head.cik), head.concept, head.unit
    taxonomy = getattr(head, "taxonomy", None)
    dims = tuple(getattr(head, "dimensions", ()) or ())

    for o in obs:
        p = o.provenance
        if _start(o) is None or _end(o) is None:
            return NormalizationResult(refusals=(f"UNSUPPORTED_PERIOD_TYPE:{p.accession_number}",))
        if _cik(p.cik) != cik:
            return NormalizationResult(refusals=("CIK_MISMATCH",))
        if p.concept != concept:
            return NormalizationResult(refusals=("CONCEPT_MISMATCH",))
        if p.unit != unit:
            return NormalizationResult(refusals=("UNIT_MISMATCH",))
        if getattr(p, "taxonomy", None) != taxonomy:
            return NormalizationResult(refusals=("TAXONOMY_MISMATCH",))
        if tuple(getattr(p, "dimensions", ()) or ()) != dims:
            return NormalizationResult(refusals=("DIMENSION_MISMATCH",))
        if o.availability is None:
            return NormalizationResult(refusals=(f"AVAILABILITY_MISSING:{p.accession_number}",))
        if now is not None and o.availability > now:
            return NormalizationResult(refusals=(f"FUTURE_FILING:{p.accession_number}",))

    # Dedupe / amendment safety: one fact per (start, end); never sum original + amendment.
    by_period: dict = {}
    for o in obs:
        key = (_start(o), _end(o))
        prev = by_period.get(key)
        if prev is None:
            by_period[key] = o
            continue
        if round(float(prev.value), 6) == round(float(o.value), 6):
            # Identical repeat: keep the amendment if it is the later/amended one.
            if _is_amendment(o) and not _is_amendment(prev):
                by_period[key] = o
            continue
        # Conflicting values for the same period: prefer a strictly-later amendment.
        if _is_amendment(o) and o.availability > prev.availability:
            by_period[key] = o
        elif _is_amendment(prev) and prev.availability > o.availability:
            continue
        else:
            return NormalizationResult(
                refusals=(f"AMBIGUOUS_PERIOD:{key[0]}..{key[1]}",)
            )

    facts = sorted(by_period.values(), key=lambda o: _end(o))
    # Exactly one annual-length fact; two ~annual periods (e.g. a YTD end past the fiscal-year
    # end) is an ambiguous/invalid chain, not a choice the engine may make silently.
    annual_like = [o for o in facts if _span_days(o) >= _ANNUAL_MIN_DAYS]
    if len(annual_like) != 1:
        return NormalizationResult(refusals=("PERIOD_BOUNDARY_MISMATCH:ANNUAL_AMBIGUOUS",))
    annual = annual_like[0]
    fy_start = _start(annual)
    fy_end = _end(annual)
    fiscal_year = fy_end.year
    ytd = sorted(
        (o for o in facts if _start(o) == fy_start and o is not annual),
        key=lambda o: _end(o),
    )
    # Require exactly three progressive YTD facts (3m, 6m, 9m) plus the annual.
    if len(ytd) < 3:
        return NormalizationResult(refusals=(f"INSUFFICIENT_YTD:{fiscal_year}",))
    y0, y1, y2 = ytd[0], ytd[1], ytd[2]
    ends = [_end(y0), _end(y1), _end(y2), fy_end]
    if not all(ends[i] < ends[i + 1] for i in range(3)):
        return NormalizationResult(refusals=(f"PERIOD_BOUNDARY_MISMATCH:{fiscal_year}",))

    def _mk(q, ps, pe, val, method, srcs, derived):
        return NormalizedQuarter(
            cik=cik, fiscal_year=fiscal_year, fiscal_quarter=q, period_start=ps, period_end=pe,
            value=val, concept=concept, unit=unit, calculation_method=method,
            source_accessions=tuple(sorted({s.provenance.accession_number for s in srcs})),
            availability=max(s.availability for s in srcs), derived=derived,
            reasons=(method,),
        )

    q1 = _mk(1, fy_start, _end(y0), float(y0.value), _METHOD_Q1, (y0,), False)
    q2 = _mk(2, _end(y0) + timedelta(days=1), _end(y1),
             float(y1.value) - float(y0.value), _METHOD_DIFF, (y1, y0), True)
    q3 = _mk(3, _end(y1) + timedelta(days=1), _end(y2),
             float(y2.value) - float(y1.value), _METHOD_DIFF, (y2, y1), True)
    q4 = _mk(4, _end(y2) + timedelta(days=1), fy_end,
             float(annual.value) - float(y2.value), _METHOD_ANNUAL, (annual, y2), True)
    return NormalizationResult(quarters=(q1, q2, q3, q4), refusals=())


__all__ = ["NormalizedQuarter", "NormalizationResult", "normalize_quarters"]
