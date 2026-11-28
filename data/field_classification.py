"""Field classification for TTM construction.

Why this module exists in its own right
---------------------------------------
A trailing-twelve-month statement can only be built if each line has a known
*temporal type*. Adding four quarters of revenue is correct; adding four
quarters of a share count is not -- it yields four times the real figure.

Two defects made that concrete, and both were found by reconciling a shadow
snapshot against real filings rather than by reading the code:

* share count 7.43B became 29.7B, and equity became ~1.7T, because
  balance-sheet stocks were summed like flows;
* TTM free cash flow collapsed from 59.96B to a single quarter (18.63B) because
  a substring test saw "cash" in ``FreeCashFlow`` and called it a balance.

The fix for the second defect is not a longer word list. Substring matching of
financial semantics is unfalsifiable: every new vendor label is one guess away
from a silent, plausible-looking error. So classification is now **explicit and
closed-world**:

* every field that may participate in TTM is listed below with its type;
* anything absent is ``UNCLASSIFIED`` and is **refused** -- not summed, not
  carried forward, not silently dropped-with-a-zero. It is reported.

Refusing to classify is cheap. Publishing a quadrupled share count is not.

Importing:
    from data.field_classification import classify, TemporalType, may_participate

``classify`` never raises: an unknown name returns ``UNCLASSIFIED`` so a caller
can report it. ``may_participate`` is the gate TTM builders must consult.
"""

from __future__ import annotations

from enum import Enum
from typing import Dict, List, Optional, Tuple


class TemporalType(str, Enum):
    """How a field behaves across time. The TTM rule follows from the type."""

    FLOW = "FLOW"
    """An amount accrued over a period. Four quarters may be summed."""

    STOCK = "STOCK"
    """A balance at an instant. The latest quarter's value *is* the figure;
    summing would invent a number four times too large."""

    RATIO = "RATIO"
    """A ratio or margin. Must be recomputed from its inputs, never summed and
    never averaged across quarters without weighting."""

    PER_SHARE = "PER_SHARE"
    """A per-share amount. Summed only when the denominator is stable across the
    four quarters; otherwise dividing a summed numerator by one quarter's share
    count is wrong. Treated conservatively (see :data:`_PER_SHARE_SUMMABLE`)."""

    POINT_IN_TIME = "POINT_IN_TIME"
    """A market or point observation (price, beta). Meaningless as a TTM sum."""

    UNCLASSIFIED = "UNCLASSIFIED"
    """Not described by this module. **Must not participate in TTM.**"""


#: The closed-world registry. Adding a field here is a deliberate act with a
#: stated temporal type; that act is what makes it eligible for TTM.
_FIELD_TYPES: Dict[str, TemporalType] = {
    # ---- income statement: flows accrued over the period ------------------
    "revenue": TemporalType.FLOW,
    "cost_of_revenue": TemporalType.FLOW,
    "gross_profit": TemporalType.FLOW,
    "operating_income": TemporalType.FLOW,
    "ebit": TemporalType.FLOW,
    "ebitda": TemporalType.FLOW,
    "net_income": TemporalType.FLOW,
    "depreciation_amortization": TemporalType.FLOW,
    "interest_expense": TemporalType.FLOW,
    "income_tax": TemporalType.FLOW,
    "stock_based_compensation": TemporalType.FLOW,
    # ---- cash flow statement: flows --------------------------------------
    "capex": TemporalType.FLOW,
    "operating_cash_flow": TemporalType.FLOW,
    "free_cash_flow": TemporalType.FLOW,
    "change_in_nwc": TemporalType.FLOW,
    # ---- balance sheet: stocks -------------------------------------------
    "cash": TemporalType.STOCK,
    "total_debt": TemporalType.STOCK,
    "stockholders_equity": TemporalType.STOCK,
    "total_assets": TemporalType.STOCK,
    "total_liabilities": TemporalType.STOCK,
    "shares_outstanding": TemporalType.STOCK,
    # ---- per-share ---------------------------------------------------------
    "eps": TemporalType.PER_SHARE,
}

#: Per-share fields whose four-quarter sum is a legitimate TTM figure. EPS sums
#: when the share count is roughly stable, which is the usual case. A field not
#: listed here is NOT summed even though it is PER_SHARE.
_PER_SHARE_SUMMABLE: frozenset = frozenset({"eps"})

#: Fields explicitly known to be ratios, listed so a reader can see they were
#: considered and deliberately excluded rather than forgotten.
_RATIO_FIELDS: frozenset = frozenset({
    "gross_margin", "operating_margin", "net_margin", "effective_tax_rate",
    "payout_ratio", "current_ratio", "debt_to_equity", "roe", "roic",
})

#: Point-in-time observations.
_POINT_IN_TIME_FIELDS: frozenset = frozenset({
    "price", "current_price", "beta", "market_cap", "enterprise_value",
    "weighted_avg_basic_shares", "weighted_avg_diluted_shares",
})


def classify(field_name: Optional[str]) -> TemporalType:
    """Return the temporal type of ``field_name``.

    Closed-world: anything not registered is ``UNCLASSIFIED``. No guessing from
    the spelling, because that is exactly how ``FreeCashFlow`` was mistaken for
    a balance and a share count was quadrupled.
    """
    if not field_name:
        return TemporalType.UNCLASSIFIED
    key = field_name.strip()
    if key in _FIELD_TYPES:
        return _FIELD_TYPES[key]
    if key in _RATIO_FIELDS:
        return TemporalType.RATIO
    if key in _POINT_IN_TIME_FIELDS:
        return TemporalType.POINT_IN_TIME
    return TemporalType.UNCLASSIFIED


def ttm_method(field_name: str) -> Optional[str]:
    """The TTM construction method for a field, or ``None`` if refused.

    ``None`` is a refusal, not a failure: the caller must surface it rather than
    substituting a sum.
    """
    t = classify(field_name)
    if t is TemporalType.FLOW:
        return "SUM_4Q"
    if t is TemporalType.STOCK:
        return "LATEST_QUARTER_BALANCE"
    if t is TemporalType.PER_SHARE:
        return "SUM_4Q_EPS" if field_name in _PER_SHARE_SUMMABLE else None
    return None  # RATIO, POINT_IN_TIME, UNCLASSIFIED are all refused


def may_participate(field_name: str) -> bool:
    """Whether a field may be written into a TTM statement at all."""
    return ttm_method(field_name) is not None


def assert_classification_coverage(field_names) -> List[str]:
    """Return the fields that are ``UNCLASSIFIED``.

    Not an exception: an audit wants the full list, not the first offender. An
    empty list means every name has a stated temporal type.
    """
    return sorted({f for f in field_names if classify(f) is TemporalType.UNCLASSIFIED})


def classification_table() -> Dict[str, str]:
    """Whole registry, for the audit report."""
    table = {k: v.value for k, v in _FIELD_TYPES.items()}
    table.update({k: TemporalType.RATIO.value for k in _RATIO_FIELDS})
    table.update({k: TemporalType.POINT_IN_TIME.value for k in _POINT_IN_TIME_FIELDS})
    return dict(sorted(table.items()))


def summarise(field_names) -> Dict[str, Tuple[int, List[str]]]:
    """Group ``field_names`` by temporal type: type -> (count, members)."""
    grouped: Dict[str, List[str]] = {}
    for f in field_names:
        grouped.setdefault(classify(f).value, []).append(f)
    return {t: (len(v), sorted(v)) for t, v in sorted(grouped.items())}
