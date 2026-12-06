"""
data/normalizer.py - Financial Data Normalization
- TTM calculations
- Unit consistency tracking
- Missing value marking
- Fiscal period alignment
"""
from __future__ import annotations

from typing import Any, List, Optional

from config import get_logger
from data.bank_registry import BANK_HOLDING_COMPANIES
from data.models import FinancialData, FinancialStatement
from data.nwc_utils import infer_change_in_nwc
from data.provenance import DataOriginType, stamp

#: Default origin for normalizer arithmetic. Every branch below is deterministic
#: arithmetic over already-known fields, so DERIVED is the honest label -- except
#: where a *prior-period ratio* stands in for a missing current figure, which is
#: an ESTIMATED value and is stamped as such at the call site.
_DERIVED = DataOriginType.DERIVED
_ESTIMATED = DataOriginType.ESTIMATED
_IMPUTED = DataOriginType.IMPUTED


def _stamp_derived(stmt, field_name, method, *, source_fields, input_values,
                   origin: DataOriginType = _DERIVED) -> None:
    """Record that ``field_name`` was computed here, and from what.

    Called *after* the attribute is assigned so ``stamp`` can capture the
    produced value. Any inferred number that is not stamped here would be
    indistinguishable from a filed one -- the exact defect U-2 exists to close.
    """
    stamp(stmt, field_name, origin,
          derivation_method=method,
          source_fields=source_fields,
          input_fields=list(source_fields),
          input_values=input_values,
          source_provider="normalizer")


log = get_logger("data.normalizer")


def _ttm_eps(
    quarters: List[FinancialStatement],
    net_income: Optional[float],
    shares: Optional[float],
) -> Optional[float]:
    """TTM EPS = sum of four quarterly EPS, else NI / shares. Never average quarterly EPS."""
    q_eps = [s.eps for s in quarters if s.eps is not None]
    if len(q_eps) == 4:
        return float(sum(q_eps))
    if net_income is not None and shares and shares > 0:
        return float(net_income) / float(shares)
    return None


_QUARTER_DAYS_MIN = 84
_QUARTER_DAYS_MAX = 99


def _partial_ttm_fields(ttm: "FinancialStatement") -> List[str]:
    """TTM fields summed over fewer than four quarters.

    ``stamp`` stores only a hash of ``input_values``, not the dict itself, so
    ``missing_quarters`` cannot be read back. The surviving signal is
    ``origin_type=IMPUTED``, which ``_stamp_ttm_sums`` sets exactly when a sum
    skipped a missing quarter.
    """
    from data.provenance import DataOriginType

    out = []
    for name, prov in (getattr(ttm, "field_provenance", None) or {}).items():
        if getattr(prov, "origin_type", None) is DataOriginType.IMPUTED:
            out.append(name)
    return sorted(out)


def _dropped_quarters(q_stmts: List["FinancialStatement"],
                      built: "FinancialStatement") -> List[str]:
    """Quarter ends newer than the built window, i.e. ones the gap excluded.

    Named in the note so a reader can see *which* recent filings did not make it
    into the TTM, rather than only that the window was stepped back.
    """
    end = str(built.period_end)
    if end.startswith("TTM(") and end.endswith(")"):
        end = end[4:-1]
    newer = []
    for s in q_stmts:
        pe = str(s.period_end)[:10]
        if pe > end:
            newer.append(pe)
    return sorted(newer)


def _latest_contiguous_window(ordered_desc: List["FinancialStatement"]):
    """Return four consecutive quarters, newest-first, or ``None``.

    "Consecutive" means adjacent period ends are one quarter apart (84-99 days,
    which absorbs 52/53-week fiscal calendars). Scanning from the newest end and
    stepping forward until a run of four is found gives the most recent complete
    twelve months; a gap causes the window to start later rather than span it.
    """
    from datetime import datetime

    def _d(s):
        try:
            return datetime.strptime(str(s.period_end)[:10], "%Y-%m-%d").date()
        except (ValueError, TypeError):
            return None

    dated = [( _d(s), s) for s in ordered_desc]
    dated = [(d, s) for d, s in dated if d is not None]
    if len(dated) < 4:
        return None

    for start in range(len(dated) - 3):
        run = dated[start:start + 4]
        ok = True
        for i in range(1, 4):
            gap = (run[i - 1][0] - run[i][0]).days
            if not (_QUARTER_DAYS_MIN <= gap <= _QUARTER_DAYS_MAX):
                ok = False
                break
        if ok:
            return [s for _, s in run]
    return None


def _reapply_bank_suppression(data) -> bool:
    """Re-apply bank field suppression after a TTM rebuild.

    The rebuild starts from raw quarterly rows, so a bank's ``operating_income``
    / ``ebit`` / ``ebitda`` come back. The provider suppressed only the *carried*
    TTM, which was just replaced, so the rule has to run again here.
    """
    from data.bank_suppression import apply_to_financial_data
    return apply_to_financial_data(data)


def _stamp_ttm_sums(ttm, quarters, partial_fields) -> None:
    """Stamp every summed TTM field with how it was built.

    A field summed from four complete quarters is ``DERIVED``; a field summed
    while skipping a missing quarter is ``IMPUTED`` and names the gap, because
    the resulting number is understated by construction and must not be read as
    a clean total (design §7.2).
    """
    summed = (
        "revenue", "gross_profit", "operating_income", "ebit", "ebitda",
        "net_income", "depreciation_amortization", "capex",
        "operating_cash_flow", "free_cash_flow", "change_in_nwc",
        "interest_expense", "income_tax", "stock_based_compensation",
    )
    periods = [s.period_end for s in quarters]
    for name in summed:
        if getattr(ttm, name, None) is None:
            continue
        partial = name in partial_fields
        inputs = {name: getattr(ttm, name), "periods": periods}
        if partial:
            inputs["missing_quarters"] = True
        stamp(
            ttm, name,
            _IMPUTED if partial else _DERIVED,
            derivation_method="TTM_SUM_4Q",
            source_fields=[f"quarterly_income[].{name}"],
            input_fields=[f"quarterly_income[].{name}"],
            input_values=inputs,
            source_provider="normalizer",
        )
    if any(getattr(ttm, n, None) is not None for n in summed):
        stamp(ttm, "eps", _DERIVED, derivation_method="TTM_EPS_SUM_4Q",
              source_fields=["quarterly_income[].eps", "net_income"],
              input_fields=["eps", "net_income"],
              input_values={"eps": ttm.eps, "periods": periods},
              source_provider="normalizer")


class FinancialNormalizer:
    """Normalizes raw financial data for valuation models."""

    @staticmethod
    def compute_ttm_from_quarters(q_stmts: List[FinancialStatement]) -> Optional[FinancialStatement]:
        """Compute Trailing-Twelve-Month from 4 *contiguous* quarterly statements.

        Taking the first four rows blindly is wrong when the vendor's series has a
        hole. AMZN, BA and BAC all arrive with 2026-06-30 absent, so the naive
        first-four sum silently mixes four rows spanning fifteen months, so
        every flow field is wrong - over- or understated depending on which
        quarters are in the window. The figure looks ordinary, which is what
        makes it dangerous.

        So the window is now the most recent run of four *consecutive* quarters.
        If the newest quarter is isolated by a gap, the window steps back to the
        last complete twelve months rather than averaging over a hole, and the
        result says which period it actually covers. If no contiguous run of four
        exists, this returns ``None``: a missing TTM is recoverable, a quietly
        understated one is not.
        """
        if not q_stmts:
            return None
        ordered = sorted(q_stmts, key=lambda s: str(s.period_end), reverse=True)
        last4 = _latest_contiguous_window(ordered)
        if last4 is None:
            return None
        # Design §7.2: a quarter with a missing value is *skipped* by the sum,
        # which silently understates the TTM (4 quarters, one op_inc=None ->
        # 75% of the true figure, looking like an ordinary number). Track which
        # fields were partial so the TTM can be stamped IMPUTED and name them.
        partial_fields: List[str] = []

        def _sum(attr: str) -> Optional[float]:
            vals = [getattr(s, attr) for s in last4]
            if all(v is None for v in vals):
                return None
            try:
                total = sum(float(v) for v in vals if v is not None)
            except (ValueError, TypeError):
                return None
            if any(v is None for v in vals) and attr not in partial_fields:
                partial_fields.append(attr)
            return total

        ttm = FinancialStatement(
            period_end=f"TTM({last4[0].period_end})",
            period_type="ttm",
            currency=last4[0].currency,
            revenue=_sum("revenue"),
            gross_profit=_sum("gross_profit"),
            operating_income=_sum("operating_income"),
            ebit=_sum("ebit"),
            ebitda=_sum("ebitda"),
            net_income=_sum("net_income"),
            depreciation_amortization=_sum("depreciation_amortization"),
            capex=_sum("capex"),
            operating_cash_flow=_sum("operating_cash_flow"),
            free_cash_flow=_sum("free_cash_flow"),
            change_in_nwc=_sum("change_in_nwc"),
            interest_expense=_sum("interest_expense"),
            income_tax=_sum("income_tax"),
            stock_based_compensation=_sum("stock_based_compensation"),
            shares_outstanding=last4[0].shares_outstanding,
            eps=_ttm_eps(last4, _sum("net_income"), last4[0].shares_outstanding),
        )
        _stamp_ttm_sums(ttm, last4, partial_fields)
        return ttm

    @staticmethod
    def ensure_ttm(data: FinancialData) -> FinancialData:
        """Ensure TTM is populated, and that a carried TTM is internally valid.

        A cached ``FinancialData`` arrives with a TTM already computed by an
        older build. That TTM is not automatically trusted: AMZN, BA and BAC were
        frozen with a 2026-06-30 hole in their quarterly series, so the sum spans
        fifteen months and understates revenue. Recomputing from the quarterly
        rows is cheap and turns a silently wrong figure into a correct one, so a
        carried TTM is *verified* against the quarters and rebuilt when its
        window is not contiguous.
        """
        if data.ttm is not None and data.quarterly_income:
            rebuilt = FinancialNormalizer.compute_ttm_from_quarters(
                data.quarterly_income)
            old_end = str(getattr(data.ttm, "period_end", ""))
            if rebuilt is None:
                # No four consecutive quarters exist. The carried TTM cannot be
                # verified, so it is kept but flagged: silently trusting it is
                # how a fifteen-month sum passes as a year.
                data.notes.append(
                    f"TTM NOT VERIFIED: carried TTM {old_end} could not be "
                    "checked against a contiguous four-quarter window.")
                return data
            new_end = str(rebuilt.period_end)
            if old_end != new_end:
                # The carried window does not match the latest contiguous
                # twelve months, so it spans a gap. Rebuild.
                note = (f"TTM recomputed: carried TTM ended {old_end} but the "
                        f"latest contiguous four-quarter window ends {new_end}.")
                dropped = _dropped_quarters(data.quarterly_income, rebuilt)
                if dropped:
                    note += (f" Newer quarters {', '.join(dropped)} were not "
                             "used: they are separated from that window by a "
                             "gap.")
                data.notes.append(note)
                data.ttm = rebuilt
                partial = _partial_ttm_fields(rebuilt)
                if partial:
                    data.notes.append(
                        "TTM understated for "
                        f"{', '.join(partial)}: one or more of the four quarters "
                        "had no value for that line, so it was summed over fewer "
                        "periods than a full year.")
                if _reapply_bank_suppression(data):
                    data.notes.append(
                        "bank fields suppressed again after TTM recomputation")
            return data

        if data.ttm is not None:
            # A carried TTM with no quarterly rows to check against. It is not
            # rebuilt, but an unverifiable TTM must say so rather than pass as
            # measured -- the same reasoning as the gapped-carried case above.
            data.notes.append(
                f"TTM NOT VERIFIED: carried TTM "
                f"{getattr(data.ttm, 'period_end', '')} has no quarterly rows "
                "to check it against.")
            return data

        n_q = len(data.quarterly_income or [])
        built = None
        if n_q >= 4:
            built = FinancialNormalizer.compute_ttm_from_quarters(
                data.quarterly_income)
            if built is not None:
                data.ttm = built
                note = "TTM computed from the latest contiguous four quarters."
                dropped = _dropped_quarters(data.quarterly_income, built)
                if dropped:
                    note += (
                        f" Newer quarters {', '.join(dropped)} were not used: "
                        "the newest quarter is separated from them by a gap, so "
                        "a window including them would span more than twelve "
                        "months.")
                data.notes.append(note)
                partial = _partial_ttm_fields(built)
                if partial:
                    # A field present in only some of the four quarters is summed
                    # over fewer periods, so it is understated by construction.
                    # The provenance layer stamps it IMPUTED, but that is invisible
                    # in notes -- and the number still looks ordinary.
                    data.notes.append(
                        "TTM understated for "
                        f"{', '.join(partial)}: one or more of the four quarters "
                        "had no value for that line, so it was summed over fewer "
                        "periods than a full year.")
            else:
                # Four or more rows exist but none of them form four
                # consecutive quarters, so no TTM can be measured. Saying
                # "TTM computed" here would be a false provenance claim.
                data.notes.append(
                    "TTM not computed: the quarterly series has no contiguous "
                    "four-quarter window; falling back to the latest annual "
                    "statement if one is available.")
        elif n_q:
            data.notes.append(
                f"TTM not computed: only {n_q} quarterly period(s) available, "
                "four consecutive quarters are required; falling back to the "
                "latest annual statement if one is available.")

        if built is None and data.annual_income:
            latest = data.annual_income[0]
            data.ttm = FinancialStatement(
                period_end=f"TTM(approx from {latest.period_end})",
                period_type="ttm",
                currency=latest.currency,
                revenue=latest.revenue,
                gross_profit=latest.gross_profit,
                operating_income=latest.operating_income,
                ebit=latest.ebit,
                ebitda=latest.ebitda,
                net_income=latest.net_income,
                depreciation_amortization=latest.depreciation_amortization,
                capex=latest.capex,
                operating_cash_flow=latest.operating_cash_flow,
                free_cash_flow=latest.free_cash_flow,
                change_in_nwc=latest.change_in_nwc,
                interest_expense=latest.interest_expense,
                income_tax=latest.income_tax,
                stock_based_compensation=latest.stock_based_compensation,
                shares_outstanding=latest.shares_outstanding,
                eps=latest.eps,
            )
            data.notes.append("TTM approximated from latest annual report (not true TTM).")
            # A TTM copied from an annual report is not a TTM: it is a
            # stand-in whose figures belong to a different period. Marking
            # it ESTIMATED keeps "we approximated" from reading as "we
            # measured" downstream.
            _fields = (
                "revenue", "gross_profit", "operating_income", "ebit",
                "ebitda", "net_income", "depreciation_amortization",
                "capex", "operating_cash_flow", "free_cash_flow",
                "change_in_nwc", "interest_expense", "income_tax",
                "stock_based_compensation", "shares_outstanding", "eps",
            )
            for _name in _fields:
                if getattr(data.ttm, _name, None) is None:
                    continue
                stamp(data.ttm, _name, _ESTIMATED,
                      derivation_method="TTM_FROM_LATEST_ANNUAL",
                      source_fields=[f"annual_income[0].{_name}"],
                      input_fields=[f"annual_income[0].{_name}"],
                      input_values={_name: getattr(data.ttm, _name),
                                    "source_period": latest.period_end},
                      source_provider="normalizer")
        elif n_q == 0:
            data.notes.append(
                "TTM absent: no quarterly and no annual statement was available, "
                "so no trailing-twelve-month figure could be built or approximated.")
        return data

    @staticmethod
    def fill_derived_fields(data: FinancialData) -> FinancialData:
        """Fill derived fields (gross profit from re-cogs, EBIT from OpInc, FCF from OCF-CapEx)."""
        # A bank's "operating income" is not a figure it reports; deriving
        # EBIT = NI + interest + tax here would put back exactly the value the
        # provider just refused to supply.
        is_bank = data.ticker.upper() in BANK_HOLDING_COMPANIES
        # Pre-compute latest-annual ratios for TTM interest/tax estimation
        # (quarterly data often lacks InterestExpense / TaxProvision).
        _int_ratio = None  # interest_expense / revenue
        _tax_ratio = None  # income_tax / revenue
        if data.annual_income:
            a0 = data.annual_income[0]
            if a0.revenue and a0.revenue > 0:
                if a0.interest_expense is not None:
                    _int_ratio = abs(float(a0.interest_expense)) / float(a0.revenue)
                if a0.income_tax is not None:
                    _tax_ratio = abs(float(a0.income_tax)) / float(a0.revenue)

        all_stmts: List[FinancialStatement] = list(data.annual_income) + list(data.quarterly_income)
        if data.ttm is not None:
            all_stmts.append(data.ttm)
        for s in all_stmts:
            if s.revenue is not None and s.cost_of_revenue is not None and s.gross_profit is None:
                s.gross_profit = s.revenue - s.cost_of_revenue
                _stamp_derived(s, "gross_profit", "GROSS_PROFIT_FROM_REVENUE_MINUS_COGS",
                               source_fields=["revenue", "cost_of_revenue"],
                               input_values={"revenue": s.revenue,
                                             "cost_of_revenue": s.cost_of_revenue})
            if s.revenue is not None and s.gross_profit is not None and s.cost_of_revenue is None:
                s.cost_of_revenue = s.revenue - s.gross_profit
                _stamp_derived(s, "cost_of_revenue", "COGS_FROM_REVENUE_MINUS_GROSS_PROFIT",
                               source_fields=["revenue", "gross_profit"],
                               input_values={"revenue": s.revenue,
                                             "gross_profit": s.gross_profit})
            if s.operating_income is not None and s.ebit is None and not is_bank:
                s.ebit = s.operating_income
                _stamp_derived(s, "ebit", "EBIT_FROM_OPERATING_INCOME",
                               source_fields=["operating_income"],
                               input_values={"operating_income": s.operating_income})
            # Estimate interest_expense / income_tax for TTM from annual ratios
            # when quarterly data omits these fields.
            if s.period_type == "ttm" and s.revenue and s.revenue > 0:
                if s.interest_expense is None and _int_ratio is not None:
                    s.interest_expense = float(s.revenue) * _int_ratio
                    _stamp_derived(s, "interest_expense",
                                   "REVENUE_X_PRIOR_INTEREST_RATIO",
                                   source_fields=["revenue", "annual_income[0].interest_expense"],
                                   input_values={"revenue": s.revenue,
                                                 "ratio": _int_ratio},
                                   origin=DataOriginType.ESTIMATED)
                if s.income_tax is None and _tax_ratio is not None:
                    s.income_tax = float(s.revenue) * _tax_ratio
                    _stamp_derived(s, "income_tax", "REVENUE_X_PRIOR_TAX_RATIO",
                                   source_fields=["revenue", "annual_income[0].income_tax"],
                                   input_values={"revenue": s.revenue,
                                                 "ratio": _tax_ratio},
                                   origin=DataOriginType.ESTIMATED)
            # Infer EBIT from Net Income + Interest Expense + Income Tax
            # when Yahoo omits EBIT (common for credit-services / FinTech tickers).
            if s.ebit is None and s.net_income is not None and not is_bank:
                _addbacks = 0.0
                _has_addback = False
                if s.interest_expense is not None:
                    _addbacks += abs(float(s.interest_expense))
                    _has_addback = True
                if s.income_tax is not None:
                    _addbacks += abs(float(s.income_tax))
                    _has_addback = True
                if _has_addback:
                    _inputs = {"net_income": s.net_income}
                    if s.interest_expense is not None:
                        _inputs["interest_expense"] = s.interest_expense
                    if s.income_tax is not None:
                        _inputs["income_tax"] = s.income_tax
                    s.ebit = float(s.net_income) + _addbacks
                    s.operating_income = s.ebit
                    for _name in ("ebit", "operating_income"):
                        _stamp_derived(s, _name, "NI_PLUS_INTEREST_PLUS_TAX",
                                       source_fields=list(_inputs),
                                       input_values=_inputs)
            # Not for banks: `ebit` was suppressed deliberately (U-1), so
            # rebuilding ebitda here would resurrect a DERIVED value whose only
            # input is the very number the provider refused to supply (U-8).
            if (not is_bank and s.ebit is not None
                    and s.depreciation_amortization is not None
                    and s.ebitda is None):
                s.ebitda = s.ebit + s.depreciation_amortization
                _stamp_derived(s, "ebitda", "EBIT_PLUS_DA",
                               source_fields=["ebit", "depreciation_amortization"],
                               input_values={"ebit": s.ebit,
                                             "da": s.depreciation_amortization})
            if (s.operating_cash_flow is not None and s.capex is not None and s.free_cash_flow is None):
                s.free_cash_flow = s.operating_cash_flow + s.capex
                _stamp_derived(s, "free_cash_flow", "FCF_FROM_OCF_PLUS_CAPEX",
                               source_fields=["operating_cash_flow", "capex"],
                               input_values={"operating_cash_flow": s.operating_cash_flow,
                                             "capex": s.capex})
            if s.change_in_nwc is None:
                inferred = infer_change_in_nwc(s)
                if inferred is not None:
                    s.change_in_nwc = inferred
                    _stamp_derived(s, "change_in_nwc", "NWC_FROM_NOPAT_DA_CAPEX_FCF",
                                   source_fields=["operating_income",
                                                  "depreciation_amortization",
                                                  "capex", "free_cash_flow"],
                                   input_values={"operating_income": s.operating_income,
                                                 "da": s.depreciation_amortization,
                                                 "capex": s.capex,
                                                 "free_cash_flow": s.free_cash_flow})
            if s.net_income is not None and s.shares_outstanding and s.shares_outstanding > 0:
                derived = s.net_income / s.shares_outstanding
                # TTM EPS must be annualized (NI / shares). Never keep a quarterly average.
                if s.period_type == "ttm" or s.eps is None:
                    s.eps = derived
                    _stamp_derived(s, "eps", "EPS_FROM_NI_OVER_SHARES",
                                   source_fields=["net_income", "shares_outstanding"],
                                   input_values={"net_income": s.net_income,
                                                 "shares": s.shares_outstanding})
        return data

    @staticmethod
    def normalize_all(data: FinancialData) -> FinancialData:
        """Full normalization pipeline."""
        data = FinancialNormalizer.ensure_ttm(data)
        data = FinancialNormalizer.fill_derived_fields(data)
        data = FinancialNormalizer._mark_missing(data)
        data = FinancialNormalizer._validate_currency_consistency(data)
        return data

    @staticmethod
    def _mark_missing(data: FinancialData) -> FinancialData:
        ttm = data.ttm
        if ttm is None:
            return data
        required = ["revenue", "operating_income", "ebit", "net_income",
                    "depreciation_amortization", "capex", "operating_cash_flow",
                    "free_cash_flow", "shares_outstanding"]
        for f in required:
            if getattr(ttm, f) is None:
                data.quality.missing_fields.append(f"ttm.{f}")
        n_years = len(data.annual_income)
        if n_years < 3:
            data.quality.data_quality_score -= 20
            data.quality.missing_fields.append(f"annual_income only {n_years}y (want ≥3y)")
        if data.market.current_price is None:
            data.quality.data_quality_score -= 20
        data.quality.data_quality_score = max(0, min(100, data.quality.data_quality_score))
        return data

    @staticmethod
    def _validate_currency_consistency(data: FinancialData) -> FinancialData:
        """Record every currency the dataset mixes, across all statement types.

        A reverse DCF divides a market price by a projected cash flow. If the
        price is quoted in one currency and the financial statements in another,
        the implied growth it reports is a ratio of two different units - it is
        meaningless, not merely imprecise. The currency of *every* statement that
        feeds the model must therefore be compared, not just the income
        statements (T16-03): a balance-sheet or cash-flow statement in another
        currency corrupts net debt / FCF just as surely.

        The verdict is recorded in two places so neither the solver nor the report
        layer can lose it: ``quality.mixed_currencies`` (bool, existing) and
        ``quality.currency_mismatch`` (the set of currencies, for the reason).
        """
        currencies: set[str] = set()

        def _add(value: Any) -> None:
            if isinstance(value, str) and value.strip():
                currencies.add(value.strip().upper())

        for s in (*data.annual_income, *data.quarterly_income):
            _add(getattr(s, "currency", None))
        if data.ttm:
            _add(getattr(data.ttm, "currency", None))
        for rows in (
            data.annual_balance_sheet,
            data.quarterly_balance_sheet,
            data.annual_cashflow,
            data.quarterly_cashflow,
        ):
            for row in rows or []:
                if isinstance(row, dict):
                    _add(row.get("currency"))
        _add(getattr(data.market, "currency", None))

        if len(currencies) > 1:
            data.quality.mixed_currencies = True
            data.quality.currency_mismatch = sorted(currencies)
            data.quality.data_quality_score = max(0, data.quality.data_quality_score - 30)
            data.notes.append(f"WARNING: Mixed currencies detected: {sorted(currencies)}")
        return data


__all__ = ["FinancialNormalizer"]
