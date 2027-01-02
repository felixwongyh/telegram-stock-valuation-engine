"""TTM integrity checks: is this four-quarter window actually usable?

A TTM figure can be numerically plausible and still wrong. The failure modes
below all produce a number in the right order of magnitude, which is why they
need explicit checks rather than eyeballing:

* **Duplicate period** -- one quarter appears twice (vendor restated under a new
  row, or the pagination overlapped). The sum double-counts that quarter.
* **Non-contiguous quarters** -- a gap. The "four quarters" then span more than
  twelve months while still looking like a total.
* **YTD rows summed as quarters** -- if the vendor returns year-to-date figures
  labelled quarterly, summing four of them adds H1 twice over. This is the most
  dangerous case because every row is individually a correct filing number.
* **Fiscal-year-end change** -- a company that moves its year end produces a
  short transitional period. Four periods still exist; one of them isn't a
  quarter.
* **52/53-week years** -- period ends drift by a few days each year. Not a
  defect, but must be recorded so a 4-day gap is not read as a missing quarter
  or as a data change.

Each check returns structured findings. Nothing raises on bad data: an audit
needs to report every problem in a window, not stop at the first.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Dict, List, Optional, Sequence, Tuple

#: A quarter is 91 days +/- this. 52/53-week fiscal calendars put period ends
#: 4-7 days off the nominal calendar dates; 84-99 covers both.
_QUARTER_DAYS_MIN = 84
_QUARTER_DAYS_MAX = 99
#: Four consecutive quarter *ends* are three quarter-intervals apart (~273
#: days), NOT a year. The twelve months of coverage run from the start of the
#: first quarter to the end of the fourth, and the start date is not in the data.
#: Checking 350-380 here reported every clean company as unusable.
_SPAN_DAYS_MIN = 3 * _QUARTER_DAYS_MIN   # 252
_SPAN_DAYS_MAX = 3 * _QUARTER_DAYS_MAX   # 297
#: Above this, two period ends are the same period recorded twice rather than a
#: vendor's rounding of the same quarter-end.
_DUPLICATE_TOLERANCE_DAYS = 5
#: A row whose value is ~2x or ~3x the median of its neighbours, in a strictly
#: increasing pattern, smells like cumulative YTD data.
_YTD_RATIO_MIN = 1.8


def _parse(d: Any) -> Optional[date]:
    if isinstance(d, date):
        return d
    if not d:
        return None
    try:
        return datetime.strptime(str(d)[:10], "%Y-%m-%d").date()
    except (ValueError, TypeError):
        return None


@dataclass
class Finding:
    """One integrity problem, with enough detail to act on."""

    code: str
    severity: str          # "error" | "warning" | "info"
    message: str
    detail: Dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> Dict[str, Any]:
        return {"code": self.code, "severity": self.severity,
                "message": self.message, "detail": self.detail}


@dataclass
class WindowReport:
    """Verdict for one field's four-quarter window."""

    field: str
    quarters: List[str]
    findings: List[Finding] = field(default_factory=list)
    span_days: Optional[int] = None
    usable: bool = True

    def add(self, code: str, severity: str, message: str, **detail: Any) -> None:
        self.findings.append(Finding(code, severity, message, detail))
        if severity == "error":
            self.usable = False

    @property
    def errors(self) -> List[Finding]:
        return [f for f in self.findings if f.severity == "error"]

    @property
    def warnings(self) -> List[Finding]:
        return [f for f in self.findings if f.severity == "warning"]

    def as_dict(self) -> Dict[str, Any]:
        return {
            "field": self.field,
            "quarters": self.quarters,
            "span_days": self.span_days,
            "usable": self.usable,
            "n_errors": len(self.errors),
            "n_warnings": len(self.warnings),
            "findings": [f.as_dict() for f in self.findings],
        }


def check_window(
    field_name: str,
    rows: Sequence[Dict[str, Any]],
    *,
    expected_quarters: int = 4,
) -> WindowReport:
    """Run every integrity check over one field's quarter rows.

    ``rows`` need ``period_end`` and ``value``; extra keys are ignored. Rows are
    sorted by period end, so a caller may pass them in vendor order.
    """
    dated: List[tuple] = []
    for r in rows:
        d = _parse(r.get("period_end"))
        if d is None:
            continue
        dated.append((d, r.get("value"), r.get("period_type")))
    dated.sort(key=lambda t: t[0])
    report = WindowReport(field=field_name,
                          quarters=[d.isoformat() for d, _, _ in dated])

    if len(dated) < expected_quarters:
        report.add("INSUFFICIENT_QUARTERS", "error",
                   f"only {len(dated)} periods for a {expected_quarters}-quarter window",
                   found=len(dated), required=expected_quarters)
        return report

    window = dated[-expected_quarters:]
    report.quarters = [d.isoformat() for d, _, _ in window]

    # ---- duplicate periods -------------------------------------------------
    for i in range(1, len(window)):
        gap = (window[i][0] - window[i - 1][0]).days
        if gap <= _DUPLICATE_TOLERANCE_DAYS:
            report.add("DUPLICATE_PERIOD", "error",
                       f"{window[i-1][0]} and {window[i][0]} are the same period "
                       f"({gap} days apart); the sum double-counts it",
                       first=window[i - 1][0].isoformat(),
                       second=window[i][0].isoformat(), gap_days=gap)

    # ---- contiguity --------------------------------------------------------
    gaps = [(window[i][0] - window[i - 1][0]).days
            for i in range(1, len(window))]
    for i, gap in enumerate(gaps, start=1):
        if _DUPLICATE_TOLERANCE_DAYS < gap < _QUARTER_DAYS_MIN:
            report.add("QUARTER_TOO_SHORT", "error",
                       f"{window[i-1][0]} -> {window[i][0]} is only {gap} days; "
                       "not a full quarter",
                       gap_days=gap)
        elif gap > _QUARTER_DAYS_MAX:
            report.add("MISSING_QUARTER", "error",
                       f"{window[i-1][0]} -> {window[i][0]} is {gap} days; a "
                       "quarter is missing between them",
                       gap_days=gap)

    # ---- whole-window span -------------------------------------------------
    span = (window[-1][0] - window[0][0]).days
    report.span_days = span
    if span < _SPAN_DAYS_MIN or span > _SPAN_DAYS_MAX:
        report.add("SPAN_NOT_THREE_QUARTERS", "error",
                   f"four consecutive quarter ends span {span} days, not ~273",
                   span_days=span)

    # ---- 52/53-week fiscal calendar ---------------------------------------
    off_calendar = [d for d, _, _ in window
                    if (d.month, d.day) not in ((3, 31), (6, 30), (9, 30),
                                                (12, 31))]
    if len(off_calendar) == len(window):
        report.add("OFF_CALENDAR_QUARTER_ENDS", "info",
                   "period ends follow a 52/53-week fiscal calendar, not calendar "
                   "quarter ends; a few days of drift per year is expected",
                   period_ends=[d.isoformat() for d in off_calendar])

    # ---- YTD rows passed off as quarters ----------------------------------
    values = [v for _, v, _ in window]
    if all(isinstance(v, (int, float)) for v in values) and len(values) == 4:
        monotonic_up = all(values[i] < values[i + 1] for i in range(3))
        if monotonic_up and values[0] > 0 and \
                values[-1] / max(values[0], 1e-9) >= _YTD_RATIO_MIN * 2:
            report.add("SUSPECT_CUMULATIVE_YTD", "warning",
                       "values increase monotonically to roughly 4x the first; "
                       "these look like year-to-date totals, not standalone quarters",
                       values=values)

    # ---- period_type sanity ------------------------------------------------
    types = {t for _, _, t in window if t}
    if types and len(types) > 1:
        report.add("MIXED_PERIOD_TYPES", "warning",
                   f"window mixes period types: {sorted(types)}", types=sorted(types))

    return report


def check_fiscal_year_end_change(
    annual_period_ends: Sequence[Any],
) -> List[Finding]:
    """Detect a company moving its fiscal year end across years.

    A change means at least one period in a naive "last four quarters" window is
    a short transitional period, so a TTM built from it is not comparable to the
    prior year's TTM. This is reported, never silently adjusted.
    """
    ends = sorted(d for d in (_parse(x) for x in annual_period_ends) if d)
    findings: List[Finding] = []
    for i in range(1, len(ends)):
        gap = (ends[i] - ends[i - 1]).days
        if not (_SPAN_DAYS_MIN + _QUARTER_DAYS_MIN
                <= gap <= _SPAN_DAYS_MAX + _QUARTER_DAYS_MAX):
            findings.append(Finding(
                "FISCAL_YEAR_END_CHANGE", "warning",
                f"{ends[i-1]} -> {ends[i]} spans {gap} days; the fiscal year end "
                "moved and one period is transitional",
                {"from": ends[i - 1].isoformat(),
                 "to": ends[i].isoformat(), "gap_days": gap},
            ))
    return findings


# ---------------------------------------------------------------------------
# Production TTM provenance and window integrity (T358 / B1 + B2)
# ---------------------------------------------------------------------------
#: The TTM was summed from four contiguous *quarterly* statements.
TTM_PROVENANCE_QUARTERLY_SUM = "quarterly_sum"
#: The TTM is an annual statement relabelled as trailing twelve months.
TTM_PROVENANCE_ANNUAL_FALLBACK = "annual_fallback"
#: Nothing in the record says how the TTM was built.
TTM_PROVENANCE_UNKNOWN = "unknown"

#: Fields the reverse DCF actually consumes from the TTM window.
PRODUCTION_TTM_FIELDS = (
    "revenue",
    "operating_cash_flow",
    "capex",
    "free_cash_flow",
    "shares_outstanding",
)

#: The only ``period_end`` shape ``compute_ttm_from_quarters`` produces.
_QUARTERLY_TTM_PERIOD = re.compile(r"^TTM\(\d{4}-\d{2}-\d{2}\)$")
_ANY_DATE = re.compile(r"(\d{4}-\d{2}-\d{2})")

#: Derivation method stamped by ``FinancialNormalizer.compute_ttm_from_quarters``.
TTM_QUARTER_SUM_METHOD = "TTM_SUM_4Q"
#: Derivation method stamped when the TTM is a copy of the latest annual report.
TTM_ANNUAL_METHODS = frozenset({"TTM_FROM_LATEST_ANNUAL"})

#: ``period_type`` values that positively identify a standalone quarterly
#: period. Production inputs (Yahoo timeseries, the frozen 20261123 snapshot)
#: stamp ``"quarterly"`` on every quarterly row; the rest are vendor spellings
#: of the same fact. Anything outside this set is *not* coerced into a quarter
#: (T362 / F-3): a label the code cannot read is not evidence of anything.
QUARTERLY_PERIOD_TYPES = frozenset({"quarterly", "quarter", "q", "qtr", "3m"})
#: ``period_type`` values that positively identify a full-year period.
ANNUAL_PERIOD_TYPES = frozenset(
    {"annual", "annually", "year", "yearly", "fy", "12m"}
)


def classify_period_type(value: Any) -> str:
    """Classify a ``period_type`` label: ``quarterly`` / ``annual`` / ``unknown``.

    Never guesses. A missing, empty, misspelled or unrecognised label is
    ``unknown``, which callers must treat as "the temporal meaning of this row
    cannot be established" - a fail-closed answer, not a quiet promotion to
    quarterly.
    """
    text = str(value or "").strip().lower()
    if text in QUARTERLY_PERIOD_TYPES:
        return "quarterly"
    if text in ANNUAL_PERIOD_TYPES:
        return "annual"
    return "unknown"


#: Tight tolerance for "the consumed share count is the one the source states".
#: Wide enough for rounding between a filing's rounded share count and the
#: vendor's copy, far too narrow for a different denominator (a 10% substitution
#: is 0.0909 relative, nine times this bound).
SHARE_VALUE_TOL = 0.01


def ttm_construction_provenance(
    ttm: Any,
    *,
    verified_against_quarters: Any = None,
) -> Dict[str, Any]:
    """Say *how* a TTM figure was built, from evidence rather than from a label.

    ``period_end`` is a string a record can be relabelled with, so it is never
    allowed to *establish* anything. Three kinds of evidence are distinguished:

    * **annual evidence** - the provider's fallback marker in the label
      (``TTM(approx from ...)``), the ``TTM_FROM_LATEST_ANNUAL`` derivation
      method, or an ``ESTIMATED`` origin on a consumed field. Any one of them
      makes the figure an annual statement in disguise, and it dominates: a
      relabelled ``TTM(2026-09-30)`` that still carries the annual stamps is
      refused (T360 / F-1).
    * **arithmetic** - ``verified_against_quarters`` is ``True`` only when the
      caller recomputed the figure from the quarterly source rows and it matched
      (``verify_ttm_against_quarters``). This is the authority: it is derived
      from the source statements, not from metadata the caller can write.
    * **the label and the ``TTM_SUM_4Q`` stamp** - disclosure only. Both are
      caller-writable, so neither can mint construction authority on its own.

    ``verified_against_quarters`` must be exactly ``True`` to qualify; ``None``
    (nothing to compare with), ``False`` (the arithmetic disagrees) and any
    malformed value all leave the construction unproven.
    """
    from data.provenance import DataOriginType

    end = str(getattr(ttm, "period_end", "") or "")
    provenance = getattr(ttm, "field_provenance", None) or {}
    methods = set()
    imputed: List[str] = []
    estimated: List[str] = []
    for name, prov in provenance.items():
        method = getattr(prov, "derivation_method", None)
        if method:
            methods.add(str(method))
        origin = getattr(prov, "origin_type", None)
        if origin is DataOriginType.IMPUTED:
            imputed.append(str(name))
        elif origin is DataOriginType.ESTIMATED and name in PRODUCTION_TTM_FIELDS:
            # The annual fallback stamps every copied field ESTIMATED; the
            # quarter sum stamps DERIVED (complete) or IMPUTED (partial).
            estimated.append(str(name))

    lowered = end.lower()
    label_is_quarterly = bool(_QUARTERLY_TTM_PERIOD.match(end))
    stamped_sum = TTM_QUARTER_SUM_METHOD in methods
    verified = (
        True if verified_against_quarters is True
        else False if verified_against_quarters is False
        else None
    )

    annual_evidence: List[str] = []
    if "approx" in lowered:
        annual_evidence.append("period_label")
    if methods & TTM_ANNUAL_METHODS:
        annual_evidence.append("derivation_method")
    if estimated:
        annual_evidence.append("estimated_origin")

    if annual_evidence:
        kind = TTM_PROVENANCE_ANNUAL_FALLBACK
        evidence = "annual:" + "+".join(sorted(annual_evidence))
    elif verified is True:
        kind = TTM_PROVENANCE_QUARTERLY_SUM
        evidence = "derivation_method+recompute" if stamped_sum else "recompute"
    else:
        kind = TTM_PROVENANCE_UNKNOWN
        if stamped_sum:
            # A derivation stamp is caller-writable metadata; without the
            # arithmetic it proves nothing, so it is recorded as such.
            evidence = "stamp_only"
        elif label_is_quarterly:
            evidence = "label_only"
        else:
            evidence = "none"

    match = _ANY_DATE.search(end)
    return {
        "kind": kind,
        "period_end": end,
        "window_end": match.group(1) if match else None,
        "derivation_methods": sorted(methods),
        "imputed_fields": sorted(imputed),
        "estimated_fields": sorted(estimated),
        "verified_against_quarters": verified,
        "annual_evidence": sorted(annual_evidence),
        "construction_evidence": evidence,
        "label_is_quarterly": label_is_quarterly,
        # A label claiming four-quarter construction with no arithmetic behind
        # it. Recorded so a reader can see the claim was made and rejected.
        "label_only": label_is_quarterly and not stamped_sum,
    }


#: The statement fields ``FinancialNormalizer.compute_ttm_from_quarters`` sums.
#: Kept here (next to the recomputation) so the integrity check and the
#: acquisition facts projection cannot disagree about what a TTM is made of.
TTM_SUMMED_FIELDS: Tuple[str, ...] = (
    "revenue",
    "gross_profit",
    "operating_income",
    "ebit",
    "ebitda",
    "net_income",
    "depreciation_amortization",
    "capex",
    "operating_cash_flow",
    "free_cash_flow",
    "change_in_nwc",
    "interest_expense",
    "income_tax",
    "stock_based_compensation",
)


def verify_ttm_against_quarters(data: Any, ttm: Any) -> Dict[str, Any]:
    """Derive - rather than trust - whether a TTM equals its four quarters.

    ``period_end`` is a label a record can lose or mis-state. When the quarterly
    rows are present, the TTM can be *recomputed* from them: if the reported
    figure matches the contiguous four-quarter sum, the construction is verified
    from source data; if it does not, the figure is not that sum whatever the
    label says. Returns ``matches=None`` when there is nothing to compare with.
    """
    # A dated row that carries none of the summed fields is a placeholder, not a
    # statement: including it would make the window unverifiable for a reason
    # that has nothing to do with the figure (T360 / F-3).
    rows = [
        stmt for stmt in _dated_rows(data)
        if any(
            getattr(stmt, name, None) is not None
            for name in ("revenue", "operating_cash_flow", "capex", "free_cash_flow")
        )
    ]
    window = rows[-4:]
    # Arithmetic verdict: the four fields whose TTM is a plain sum and whose
    # disagreement with the window is a construction defect.
    recalculation_fields = ("revenue", "operating_cash_flow", "capex", "free_cash_flow")
    # Values carried for downstream binding (T370): every field the TTM builder
    # sums, plus the derived EPS. These are *carried*, not re-verified here - the
    # acquisition facts projection binds them, and the final gate re-derives it.
    carried_fields = TTM_SUMMED_FIELDS
    result: Dict[str, Any] = {
        "available": len(window) == 4,
        "matches": None,
        "window_end": (
            _parse(getattr(window[-1], "period_end", None)).isoformat()
            if window else None
        ),
        "field_gaps": {},
        # T364 / C: the inputs of the recomputation travel with its verdict. A
        # downstream gate can then recompute the sum itself instead of trusting
        # ``matches is True``, which is a serialized boolean a record can write.
        "fields": list(recalculation_fields),
        "values_fields": list(carried_fields),
        "rows": [
            {
                "period_end": str(getattr(stmt, "period_end", "") or ""),
                "period_type": (
                    None if getattr(stmt, "period_type", None) is None
                    else str(getattr(stmt, "period_type"))
                ),
                "values": {
                    name: getattr(stmt, name, None) for name in carried_fields
                },
            }
            for stmt in window
        ],
        "reported": {
            **{name: getattr(ttm, name, None) for name in carried_fields},
            "eps": getattr(ttm, "eps", None),
        },
        "totals": {},
    }
    if len(window) != 4:
        return result
    gaps: Dict[str, float] = {}
    totals: Dict[str, float] = {}
    for name in recalculation_fields:
        values = [getattr(stmt, name, None) for stmt in window]
        reported = getattr(ttm, name, None)
        if reported is None or any(v is None for v in values):
            continue
        try:
            total = float(sum(float(v) for v in values))
            reported_f = float(reported)
        except (TypeError, ValueError):
            continue
        scale = max(abs(reported_f), abs(total), 1e-9)
        gaps[name] = abs(reported_f - total) / scale
        totals[name] = total
    result["field_gaps"] = gaps
    result["totals"] = totals
    if gaps:
        result["matches"] = max(gaps.values()) <= 1e-3
    return result


def _dated_rows(data: Any) -> List[Any]:
    """Quarterly statements with a parseable period end, oldest first."""
    rows = [
        stmt for stmt in (getattr(data, "quarterly_income", None) or [])
        if _parse(getattr(stmt, "period_end", None)) is not None
    ]
    rows.sort(key=lambda stmt: _parse(getattr(stmt, "period_end", None)))
    return rows


def _positive(value: Any) -> Optional[float]:
    """A finite, strictly positive float, or ``None``."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number) or number <= 0:
        return None
    return number


def verify_share_count_value(
    data: Any,
    ttm: Any = None,
    *,
    shares: Any = None,
    tol: float = SHARE_VALUE_TOL,
) -> Dict[str, Any]:
    """Check the consumed share count against the source statements (T360 / F-2).

    Shares outstanding is a *stock*, not a flow: a TTM share count is the latest
    period's count, never the sum of four quarters. Summing them would multiply
    the denominator by four, and substituting a different count would reprice
    every per-share figure. Neither is caught by the market-cap check
    (``price x shares`` vs ``market_cap``), because the provider often derives
    that market cap from the same share count it publishes - the comparison is
    circular, and its 25% band is wide enough to hide a 10% substitution.

    So the consumed value is compared with the *source statements*:

    * the newest quarterly statement's ``shares_outstanding`` (period-end
      caliber - the value the TTM should carry);
    * the newest annual statement's count, when no quarter carries one;
    * ``market.sec_period_end_shares`` when the SEC share engine populated it.

    Weighted-average counts (basic/diluted) are recorded as *non-comparable*:
    they are a different caliber and a legitimate difference of several percent
    from a period-end count is normal. They are never used to fail the check,
    and never to pass it either.

    ``verified`` is ``True`` only when at least one authoritative candidate
    matches within ``tol``; ``False`` when candidates exist and none matches;
    ``None`` when there is nothing authoritative to compare with. Only ``True``
    may support a SOLVED claim.
    """
    market = getattr(data, "market", None)
    if ttm is None:
        ttm = getattr(data, "ttm", None)
    consumed_raw = shares if shares is not None else getattr(ttm, "shares_outstanding", None)
    consumed = _positive(consumed_raw)

    candidates: List[Dict[str, Any]] = []

    def _record(
        source: str,
        caliber: str,
        value: Any,
        period_end: Any = None,
        *,
        authoritative: bool,
    ) -> None:
        number = _positive(value)
        if number is None:
            return
        deviation = None
        if consumed is not None:
            deviation = abs(consumed - number) / number
        candidates.append({
            "source": source,
            "caliber": caliber,
            "value": number,
            "period_end": str(period_end or ""),
            "authoritative": authoritative,
            "relative_deviation": deviation,
        })

    # Period-end counts from the statements the TTM was built from.
    for stmt in reversed(_dated_rows(data)):
        if _positive(getattr(stmt, "shares_outstanding", None)) is not None:
            _record(
                "quarterly_income[newest]",
                "period_end_statement",
                getattr(stmt, "shares_outstanding"),
                getattr(stmt, "period_end", None),
                authoritative=True,
            )
            break
    for stmt in list(getattr(data, "annual_income", None) or [])[:1]:
        _record(
            "annual_income[newest]",
            "period_end_annual",
            getattr(stmt, "shares_outstanding", None),
            getattr(stmt, "period_end", None),
            authoritative=True,
        )
    _record(
        "market.sec_period_end_shares",
        "period_end_sec",
        getattr(market, "sec_period_end_shares", None),
        getattr(market, "sec_shares_period_end", None),
        authoritative=True,
    )
    # Different calibers: recorded, never used to decide.
    _record(
        "market.sec_weighted_avg_diluted",
        "weighted_avg_diluted",
        getattr(market, "sec_weighted_avg_diluted", None),
        getattr(market, "sec_shares_period_end", None),
        authoritative=False,
    )
    _record(
        "market.shares_outstanding",
        "market_implied",
        getattr(market, "shares_outstanding", None),
        None,
        authoritative=False,
    )

    authoritative = [c for c in candidates if c["authoritative"]]
    matched = [
        c for c in authoritative
        if c["relative_deviation"] is not None and c["relative_deviation"] <= tol
    ]
    if consumed is None:
        verified: Optional[bool] = False
    elif matched:
        verified = True
    elif authoritative:
        verified = False
    else:
        verified = None
    deviations = [
        c["relative_deviation"] for c in authoritative
        if c["relative_deviation"] is not None
    ]
    return {
        "consumed": consumed,
        "verified": verified,
        "tolerance": tol,
        "matched_source": matched[0]["source"] if matched else None,
        "max_relative_deviation": max(deviations) if deviations else None,
        "authoritative_sources": [c["source"] for c in authoritative],
        "non_comparable": [
            {"source": c["source"], "caliber": c["caliber"], "value": c["value"],
             "relative_deviation": c["relative_deviation"]}
            for c in candidates if not c["authoritative"]
        ],
        "candidates": candidates,
    }


def check_production_ttm(
    data: Any,
    ttm: Any = None,
    *,
    fields: Sequence[str] = PRODUCTION_TTM_FIELDS,
) -> Dict[str, Any]:
    """Run the window checks over the fields the reverse DCF consumes.

    Returns a structured verdict; it never raises on bad data. ``blocking`` lists
    the findings that make a SOLVED claim unsupportable: window errors, a
    cumulative-YTD shape, any field whose four quarters include a missing value
    (the sum then covers fewer than twelve months while looking ordinary), and a
    window that ends before a newer eligible quarter the dataset already carries
    (``TTM_STALE_WINDOW`` - pricing a stale year at today's quote is the defect),
    a newer row whose period type cannot be read as a quarter
    (``TTM_PERIOD_METADATA_AMBIGUOUS``), a window mixing period types
    (``MIXED_PERIOD_TYPES``), a consumed row whose label does not positively
    identify a quarter (``WINDOW_PERIOD_TYPE_NOT_QUARTERLY`` - four rows sharing
    an "annual" label is not evidence), and a ``period_end`` label claiming a
    period the source rows do not contain
    (``TTM_PERIOD_LABEL_CONTRADICTS_WINDOW``).
    """
    rows = list(getattr(data, "quarterly_income", None) or [])
    # A dated row with no value in any consumed field is not a statement: it
    # cannot be summed into a TTM, so it is *unavailable* data rather than an
    # omitted quarter (T360 / F-3). Such rows are disclosed and excluded from the
    # audit; a row that carries some fields but not others is a real defect and
    # stays in, where ``PARTIAL_SOURCE_FIELD`` catches it.
    auditable: List[Any] = []
    unavailable: List[str] = []
    for stmt in rows:
        parsed = _parse(getattr(stmt, "period_end", None))
        if parsed is None:
            continue
        if any(getattr(stmt, name, None) is not None for name in fields):
            auditable.append(stmt)
        else:
            unavailable.append(parsed.isoformat())

    reports: Dict[str, WindowReport] = {}
    blocking: List[Dict[str, Any]] = []
    for name in fields:
        field_rows = [
            {
                "period_end": getattr(stmt, "period_end", None),
                "value": getattr(stmt, name, None),
                "period_type": getattr(stmt, "period_type", None),
            }
            for stmt in auditable
        ]
        report = check_window(name, field_rows)
        reports[name] = report
        for finding in report.errors:
            blocking.append({"field": name, **finding.as_dict()})
        for finding in report.warnings:
            if finding.code in ("SUSPECT_CUMULATIVE_YTD", "MIXED_PERIOD_TYPES"):
                # Both are refusals, not advice: a window that may be summing
                # year-to-date rows, or that mixes period types, cannot support
                # a SOLVED claim (T362 / F-3).
                blocking.append({"field": name, **finding.as_dict()})
        # A quarter with no value for a summed field silently shortens the year.
        if name != "shares_outstanding":
            usable = [
                r for r in field_rows
                if _parse(r.get("period_end")) is not None
            ]
            usable.sort(key=lambda r: _parse(r.get("period_end")))
            window = usable[-4:]
            if len(window) == 4 and any(r.get("value") is None for r in window):
                blocking.append({
                    "field": name,
                    "code": "PARTIAL_SOURCE_FIELD",
                    "severity": "error",
                    "message": "one of the four quarters has no value for this "
                               "field; the sum covers fewer than twelve months",
                    "detail": {"quarters": [r["period_end"] for r in window]},
                })

    # ---- positive quarterly requirement (T364 / F-3) ----------------------
    # Clause 15 used to check only *mixed* labels, so four rows all stamped
    # "annual" - quarter-spaced, arithmetically self-consistent - passed. A
    # production TTM is a sum of four quarters, so every row it consumes must
    # carry a label that positively identifies a quarter. Sharing one wrong label
    # is not evidence; it is four contradictions of the same kind.
    window_rows = sorted(
        (
            {
                "period_end": getattr(stmt, "period_end", None),
                "period_type": getattr(stmt, "period_type", None),
            }
            for stmt in auditable
        ),
        key=lambda r: _parse(r["period_end"]),
    )
    consumed_window = window_rows[-4:] if len(window_rows) >= 4 else window_rows
    not_quarterly = [
        {
            "period_end": row["period_end"],
            "period_type": row["period_type"],
            "classification": classify_period_type(row["period_type"]),
        }
        for row in consumed_window
        if classify_period_type(row["period_type"]) != "quarterly"
    ]
    if len(consumed_window) == 4 and not_quarterly:
        blocking.append({
            "field": "*",
            "code": "WINDOW_PERIOD_TYPE_NOT_QUARTERLY",
            "severity": "error",
            "message": "a row consumed as one of the four quarters does not "
                       "carry a recognisable quarterly period type; the window "
                       "cannot be shown to be four quarters",
            "detail": {"rows": not_quarterly},
        })

    window_ends = {r.quarters[-1] for r in reports.values() if r.quarters}
    newest_quarter = None
    for stmt in auditable:
        parsed = _parse(getattr(stmt, "period_end", None))
        if parsed and (newest_quarter is None or parsed > newest_quarter):
            newest_quarter = parsed
    # The window end the *source rows* support. The TTM's own ``period_end``
    # label is never allowed to move this forward (T362 / F-3): a label is a
    # string a record can be given, so it may add refusals but never remove one.
    audited_window_end = None
    if window_ends:
        parsed_ends = sorted(d for d in (_parse(x) for x in window_ends) if d)
        audited_window_end = parsed_ends[-1] if parsed_ends else None
    ttm_end = None
    if ttm is not None:
        # ``period_end`` may be "TTM(2026-09-30)" - take the date inside it.
        match = _ANY_DATE.search(str(getattr(ttm, "period_end", "") or ""))
        ttm_end = _parse(match.group(1)) if match else None

    label_contradicts_window = bool(
        ttm_end is not None
        and audited_window_end is not None
        and ttm_end > audited_window_end
    )
    if label_contradicts_window:
        blocking.append({
            "field": "*",
            "code": "TTM_PERIOD_LABEL_CONTRADICTS_WINDOW",
            "severity": "error",
            "message": "the TTM claims a period end later than the newest "
                       "quarter the source rows support",
            "detail": {
                "ttm_period_end": ttm_end.isoformat() if ttm_end else None,
                "audited_window_end": (
                    audited_window_end.isoformat() if audited_window_end else None
                ),
            },
        })

    # The window the TTM claims, bounded by what the rows can prove. A label
    # older than the audited window is honoured as the *stale* claim it makes
    # (the skipped quarters then show up below); a label newer than it is
    # ignored, because the rows do not contain that period.
    window_end = audited_window_end
    if ttm_end is not None and (
        audited_window_end is None or ttm_end <= audited_window_end
    ):
        window_end = ttm_end

    # Which newer rows the window skipped? Every row carrying a consumed field
    # counts: a quarterly row is a skipped quarter, and a row whose period type
    # is annual, missing or unrecognised cannot prove the window is current
    # either - it fails closed instead of being waved through by a label the
    # code cannot read (T362 / F-3). Only rows with no consumed value at all are
    # "unavailable" (disclosed separately, never counted as skipped statements).
    omitted: List[str] = []
    ambiguous: List[Dict[str, Any]] = []
    if window_end is not None:
        for stmt in auditable:
            parsed = _parse(getattr(stmt, "period_end", None))
            if parsed is None or parsed <= window_end:
                continue
            raw_type = getattr(stmt, "period_type", None)
            classification = classify_period_type(raw_type)
            if classification == "quarterly":
                omitted.append(parsed.isoformat())
            else:
                ambiguous.append({
                    "period_end": parsed.isoformat(),
                    "period_type": raw_type,
                    "classification": classification,
                })
    lags_latest = bool(omitted or ambiguous)
    if omitted:
        blocking.append({
            "field": "*",
            "code": "TTM_STALE_WINDOW",
            "severity": "error",
            "message": "the TTM window ends before a newer eligible quarter "
                       "that the same dataset already carries",
            "detail": {
                "ttm_window_end": window_end.isoformat() if window_end else None,
                "omitted_quarters": sorted(omitted),
            },
        })
    if ambiguous:
        blocking.append({
            "field": "*",
            "code": "TTM_PERIOD_METADATA_AMBIGUOUS",
            "severity": "error",
            "message": "a newer row carries consumed values but its period type "
                       "is not a recognisable quarter, so whether the TTM window "
                       "is current cannot be established",
            "detail": {
                "ttm_window_end": window_end.isoformat() if window_end else None,
                "ambiguous_rows": sorted(
                    ambiguous, key=lambda r: r["period_end"]
                ),
            },
        })
    return {
        "fields": list(fields),
        "quarters_available": len(rows),
        "window_end": window_end.isoformat() if window_end else None,
        "audited_window_end": (
            audited_window_end.isoformat() if audited_window_end else None
        ),
        "ttm_period_end": ttm_end.isoformat() if ttm_end else None,
        "label_contradicts_window": label_contradicts_window,
        "latest_quarter_end": newest_quarter.isoformat() if newest_quarter else None,
        "lags_latest_quarter": lags_latest,
        "omitted_quarters": sorted(omitted),
        "ambiguous_period_rows": sorted(ambiguous, key=lambda r: r["period_end"]),
        # The rows the window consumes, with their labels, so a downstream gate
        # can re-derive the requirement instead of trusting ``blocking_codes``
        # (T364 / C).
        "window_rows": consumed_window,
        "non_quarterly_window_rows": not_quarterly,
        "unavailable_quarters": sorted(unavailable),
        "usable": not blocking,
        "blocking": blocking,
        "blocking_codes": sorted({b["code"] for b in blocking}),
        "reports": {name: report.as_dict() for name, report in reports.items()},
    }


def summarise(reports: Sequence[WindowReport]) -> Dict[str, Any]:
    """Aggregate verdict across fields, for a report header."""
    total = len(reports)
    usable = sum(1 for r in reports if r.usable)
    codes: Dict[str, int] = {}
    for r in reports:
        for f in r.findings:
            codes[f.code] = codes.get(f.code, 0) + 1
    return {
        "fields_checked": total,
        "fields_usable": usable,
        "fields_blocked": total - usable,
        "findings_by_code": dict(sorted(codes.items())),
    }
