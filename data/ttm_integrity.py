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

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Dict, List, Optional, Sequence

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
                    if not (d.month, d.day) in ((3, 31), (6, 30), (9, 30),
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
