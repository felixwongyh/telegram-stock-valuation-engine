"""T140 — pure, fail-closed TTM composer over accepted T139 ``NormalizedQuarter`` outputs.

Aggregates **exactly four consecutive fiscal quarters** ending at an explicitly requested
``target_period_end`` into a traceable trailing-twelve-month sum. It is a component only: it does
not derive ΔNWC, compute FCF, combine concepts/currencies, ingest SEC, integrate the qualification
builder, sign, mint provenance/attestations/trust, or claim SOLVED readiness.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Optional, Sequence, Tuple

_AGG = "sum_four_consecutive_quarters"


@dataclass(frozen=True)
class TTMAggregate:
    cik: str
    concept: str
    unit: str
    period_start: date
    period_end: date
    value: float
    fiscal_quarters: Tuple[Tuple[int, int], ...]
    source_accessions: Tuple[str, ...]
    availability: datetime
    aggregation_method: str
    derived: bool
    derived_quarters: Tuple[Tuple[int, int], ...]


@dataclass(frozen=True)
class TTMCompositionResult:
    ok: bool
    ttm: Optional[TTMAggregate] = None
    reasons: Tuple[str, ...] = ()


def _refuse(code: str) -> TTMCompositionResult:
    return TTMCompositionResult(ok=False, reasons=(code,))


def _precedes(prev: Any, cur: Any) -> bool:
    """True iff ``prev`` is the fiscal quarter immediately before ``cur`` (with rollover)."""
    pf, pq = prev.fiscal_year, prev.fiscal_quarter
    cf, cq = cur.fiscal_year, cur.fiscal_quarter
    if cf == pf and cq == pq + 1:
        return True
    return pq == 4 and cq == 1 and cf == pf + 1


def compose_ttm(
    quarters: Sequence[Any], *, target_period_end: date, as_of: datetime
) -> TTMCompositionResult:
    obs = tuple(quarters or ())
    if not obs:
        return _refuse("NO_QUARTERS")
    if not isinstance(target_period_end, date):
        return _refuse("TARGET_PERIOD_END_INVALID")
    if not isinstance(as_of, datetime):
        return _refuse("AS_OF_INVALID")

    head = obs[0]
    cik, concept, unit = head.cik, head.concept, head.unit
    for q in obs:
        if q.cik != cik:
            return _refuse("CIK_MISMATCH")
        if q.concept != concept:
            return _refuse("CONCEPT_MISMATCH")
        if q.unit != unit:
            return _refuse("UNIT_MISMATCH")
        if isinstance(q.value, bool) or not isinstance(q.value, (int, float)):
            return _refuse(f"NON_NUMERIC_VALUE:{q.fiscal_year}Q{q.fiscal_quarter}")
        if q.availability > as_of:
            return _refuse(f"FUTURE_AVAILABILITY:{q.fiscal_year}Q{q.fiscal_quarter}")

    by_fq: dict = {}
    by_end: dict = {}
    for q in obs:
        fq = (q.fiscal_year, q.fiscal_quarter)
        if fq in by_fq:
            return _refuse(f"DUPLICATE_QUARTER:{q.fiscal_year}Q{q.fiscal_quarter}")
        by_fq[fq] = q
        if q.period_end in by_end:
            return _refuse(f"AMBIGUOUS_PERIOD_END:{q.period_end.isoformat()}")
        by_end[q.period_end] = q

    final = by_end.get(target_period_end)
    if final is None:
        return _refuse(f"TARGET_PERIOD_END_NOT_FOUND:{target_period_end.isoformat()}")

    chain = [final]
    cur = final
    for _ in range(3):
        prev_end = cur.period_start - timedelta(days=1)
        prev = by_end.get(prev_end)
        if prev is None:
            # Distinguish overlap from a plain gap.
            for other in obs:
                if other is not cur and other.period_start < cur.period_start and other.period_end >= cur.period_start:
                    return _refuse(f"OVERLAP:{other.fiscal_year}Q{other.fiscal_quarter}")
            return _refuse(f"MISSING_QUARTER_BEFORE:{cur.fiscal_year}Q{cur.fiscal_quarter}")
        if not _precedes(prev, cur):
            return _refuse(
                f"NON_CONSECUTIVE_QUARTERS:{prev.fiscal_year}Q{prev.fiscal_quarter}"
                f"->{cur.fiscal_year}Q{cur.fiscal_quarter}"
            )
        chain.append(prev)
        cur = prev
    chain.reverse()

    accessions = tuple(sorted({a for q in chain for a in q.source_accessions}))
    derived = tuple((q.fiscal_year, q.fiscal_quarter) for q in chain if q.derived)
    ttm = TTMAggregate(
        cik=cik,
        concept=concept,
        unit=unit,
        period_start=chain[0].period_start,
        period_end=final.period_end,
        value=float(sum(q.value for q in chain)),
        fiscal_quarters=tuple((q.fiscal_year, q.fiscal_quarter) for q in chain),
        source_accessions=accessions,
        availability=max(q.availability for q in chain),
        aggregation_method=_AGG,
        derived=bool(derived),
        derived_quarters=derived,
    )
    return TTMCompositionResult(ok=True, ttm=ttm)


__all__ = ["TTMAggregate", "TTMCompositionResult", "compose_ttm"]
