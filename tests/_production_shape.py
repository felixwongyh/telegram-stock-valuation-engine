"""Production-shaped test records (T362).

``SyntheticDataProvider`` returns *demo* input: an annual clone with no quarterly
rows and ``source=SYNTHETIC``. Since T362 / F-4 such a record is capped at
``APPROXIMATE`` and refused by the final qualification gate, so a test whose
control case must legitimately reach ``SOLVED`` has to build a record the
production path can actually accept:

* a declared production source;
* the four quarterly rows the TTM is summed from (so the construction clause can
  recompute and match);
* a quote timestamp, so the freshness clause has a valuation date.

This is a fixture upgrade, not a relaxation: the record still has to satisfy
every production clause, it merely stops claiming to be a demo.
"""

from __future__ import annotations

import copy
from datetime import datetime
from typing import Iterable, Sequence

from config import DataSource
from data.models import FinancialStatement

QUOTE_INSTANT = datetime(2027, 1, 1)
QUARTER_ENDS: Sequence[str] = ("2025-12-31", "2026-03-31", "2026-06-30", "2026-09-30")

#: Fields a quarterly row must carry for the TTM to be a real four-quarter sum.
SUMMED_FIELDS: Sequence[str] = (
    "revenue", "gross_profit", "operating_income", "ebit", "ebitda", "net_income",
    "depreciation_amortization", "capex", "operating_cash_flow", "free_cash_flow",
    "interest_expense", "income_tax", "stock_based_compensation",
)


def quarter_row(
    end: str,
    ttm,
    *,
    scale: float = 0.25,
    period_type: str = "quarterly",
) -> FinancialStatement:
    """One quarterly statement carrying ``scale`` of the TTM's values."""
    stmt = FinancialStatement(
        period_end=end,
        period_type=period_type,
        currency=getattr(ttm, "currency", "USD"),
        shares_outstanding=getattr(ttm, "shares_outstanding", None),
    )
    for name in SUMMED_FIELDS:
        value = getattr(ttm, name, None)
        setattr(stmt, name, None if value is None else float(value) * scale)
    return stmt


def production_shaped(
    data,
    *,
    ends: Iterable[str] = QUARTER_ENDS,
    quote: datetime = QUOTE_INSTANT,
):
    """Return a copy of ``data`` that the production SOLVED path can accept."""
    from data.normalizer import FinancialNormalizer

    ends = tuple(ends)
    d = copy.deepcopy(data)
    d.source = DataSource.YAHOO_FINANCE
    d.market.price_timestamp = quote
    for stmt in d.annual_income:
        stmt.period_end = ends[-1]
    quarters = [quarter_row(end, d.ttm) for end in ends]
    d.quarterly_income = quarters
    rebuilt = FinancialNormalizer.compute_ttm_from_quarters(quarters)
    assert rebuilt is not None
    d.ttm = rebuilt
    return d


def rebuild_after(data, mutate):
    """Apply ``mutate`` to every quarterly row, then re-derive the TTM.

    A test that wants to change a consumed figure must change it *at the source*
    as well: the construction clause recomputes the TTM from the quarterly rows,
    so a mutation applied only to the TTM is (correctly) read as an unproven
    figure rather than as a changed input.
    """
    from data.normalizer import FinancialNormalizer

    for stmt in data.quarterly_income:
        mutate(stmt)
    rebuilt = FinancialNormalizer.compute_ttm_from_quarters(list(data.quarterly_income))
    assert rebuilt is not None
    data.ttm = rebuilt
    return data
