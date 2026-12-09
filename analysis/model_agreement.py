"""
analysis/model_agreement.py - Model Agreement & Valuation Spread

Coverage-aware model agreement
------------------------------
A small spread across a handful of *surviving* models is NOT evidence of
reliability — it can be pure survivorship bias. If 4 of 6 models are dropped
(not-applicable or failed) and the remaining 2 happen to sit close together,
reporting "Very Strong consistency" is misleading: it says "依据更少、结论更
自信" (less evidence, more confident), which is the opposite of honest.

This module therefore gates the agreement level on three independent factors:

    gated_cv = base_cv × coverage_factor ÷ quality_factor

  * coverage_factor — penalises low solved/applicable coverage:
        sqrt(applicable / solved), clamped to [1.0, 2.0]
  * quality_factor  — each SOLVED model counts 1.0, each APPROXIMATE model 0.5,
        and a DCF whose terminal value dominates EV (>80%) is halved again
        (terminal-value "rescue" is not a trustworthy signal)

On top of the continuous gated_cv, a hard coverage cap forbids strong
conclusions when few models survive:

    solved <= 1 → cap Very Weak | ==2 → Weak | ==3 → Moderate | >=4 → no cap

Models are also split into honest buckets so the denominator is no
longer inflated (applicable = solved + failed must hold exactly):
  * solved          — produced a value (SOLVED or APPROXIMATE)
  * not_applicable  — INSUFFICIENT_DATA (e.g. P/E with ~0 earnings, FCF Yield
                      with negative FCF) — must NOT count as "failed"
  * failed          — attempted but no solution (NO_SOLUTION_IN_RANGE / INFEASIBLE)
  * share_basis_blocked — the model ran, but its per-share figure was withheld
                      because the share count and the quoted price are not the
                      same unit/class. Not a maths failure, not "no data"
  * display_only    — solved but circular/derived (ReverseDCF = current price);
                      rendered for context, excluded from applicable/solved/failed
                      so it never masquerades as a failed model
"""
from __future__ import annotations

import math

from dataclasses import dataclass, field
from statistics import median, pstdev
from typing import Any, Dict, List, Optional, Tuple

from config import get_logger, SHARE_COUNT_COMPARABLE_TOL, SolverStatus
from models.base import ValuationResult, _status_label

log = get_logger("analysis.model_agreement")


# Severity ordering: index 0 = strongest agreement, 4 = weakest.
_AGREEMENT_ORDER: List[str] = ["Very Strong", "Strong", "Moderate", "Weak", "Very Weak"]
# Coverage cap: maximum agreement level allowed for a given number of solved models.
_COVERAGE_CAP: Dict[int, str] = {0: "Very Weak", 1: "Very Weak", 2: "Weak", 3: "Moderate"}
# A value below this many solved models can never be called strongly consistent.
_COVERAGE_STRONG_MIN_SOLVED = 4
# DCF terminal-value dominance thresholds (TV as a fraction of EV).
#   > 0.80 → downweighted (terminal-value "rescue" is not trustworthy)
#   > 1.50 → the explicit-period PV of FCF is deeply negative; the point value
#            is almost entirely a terminal assumption → heavy downweight
#   > 3.00 → terminal value swamps EV many times over (a data/assumption
#            artifact for pre-profit build-outs) → near-artifact weight
_TV_DOMINANCE_THRESHOLD = 0.80
_TV_EXTREME_THRESHOLD = 1.50
_TV_ARTIFACT_THRESHOLD = 3.00
# Classification confidence below this halves a multiple model's weight again.
_LOW_CONFIDENCE_THRESHOLD = 0.55
# Reverse DCF returns the current price (circular) — never a valuation.
_EXCLUDED_FROM_MEDIAN = {"ReverseDCF", "reverse_dcf", "Reverse DCF"}
# Models whose removal from the aggregation is a *material* event. A valuation
# built from forecast FCF (DCF) disagreeing with the peer-multiple cluster is
# precisely the "models strongly disagree" case that must NOT be masked by an
# IQR rule that quietly drops the dissenter and then reports a tight survivor
# cluster as "Very Strong" (survivorship bias). Excluding a core model therefore
# forces the disagreement to be surfaced explicitly, not hidden.
_CORE_MODELS: set = {"DCF", "dcf", "DCF "}
# Distinct (non-ordinal) level used when a core model was dropped: the report
# must say "unresolved disagreement", not silently downgrade to Moderate.
_MATERIAL_DISAGREEMENT = "Unresolved Disagreement (Review Required)"
# ---------------------------------------------------------------------------
# Duplicate-evidence de-duplication (Phase 3.3 / Session #21).
#
# Some registry entries are the *same* underlying evidence presented twice:
#   * "P/E" and "Historical Multiples" both run ``PEModel`` — one model rendered
#     under two names, so counting them as two solved models inflates both the
#     coverage cap and the apparent agreement.
#   * "EV/Sales" and "EV/Sales (Unit Econ)" both anchor on a sales multiple
#     drawn from the same peer table.
# When gating agreement each family collapses to ONE unit of *independent*
# evidence: fewer independent sources ⇒ weaker confidence cap, which is exactly
# the honesty the user demanded ("no false high consistency").
_MODEL_FAMILY: Dict[str, str] = {
    "P/E": "earnings_multiple",
    "Historical Multiples": "earnings_multiple",
    "EV/Sales": "sales_multiple",
    "EV/Sales (Unit Econ)": "sales_multiple",
    "DCF": "dcf_forecast",
    "dcf": "dcf_forecast",
    "ReverseDCF": "dcf_forecast",
    "reverse_dcf": "dcf_forecast",
    "Reverse DCF": "dcf_forecast",
}

# ---------------------------------------------------------------------------
# Valuation Comparability Gate (P1-8)
#
# Two models can each SOLVE yet still rest on *incompatible* calibers — one
# divides a forecast value by a terminal forecast share count, another divides a
# TTM earnings multiple by a market share count. That is not ordinary model
# disagreement; it is a units mismatch, and mixing them in one "consensus
# median" compares different things. Before any median is formed the gate checks
# each solving model's declared caliber (``ValuationResult.comparability``)
# against a reference derived from the market data:
#
#   1. Share Count Basis  — P0-3 (share_incomparable, SHARE_COUNT_COMPARABLE_TOL)
#   2. Currency
#   3. Valuation Date
#   4. Financial Period
#   5. EV / Equity Value Basis
#   6. Data Quality
#   7. Peer Validity
#
# A model whose DECLARED caliber conflicts with the reference is shown but kept
# OUT of the consensus median (and out of the applicable denominator). A model
# that declares nothing is NOT excluded: absence of evidence is not a conflict.
_COMPARABLE_VALUE_BASIS = "equity_per_share"
_COMPARABLE_FINANCIAL_PERIOD = "TTM"
# A valuation date this many days behind the market as-of date is treated as a
# different (stale) caliber rather than a rounding difference.
COMPARABILITY_DATE_TOL_DAYS: int = 45
# A model computed from inputs scoring below this is not a comparable member of
# the consensus (its own data quality makes it non-comparable, not just noisy).
COMPARABILITY_QUALITY_FLOOR: int = 50

# P0-3: the denominator basis each model family is *expected* to divide equity by.
# A model whose declared basis differs from its expectation is flagged
# (``basis_expected=False`` in the audit row) even when its number happens to sit
# close to the reference — a methodologically different denominator is a
# comparability concern, not just a magnitude one. ``unknown`` declares nothing
# and is never flagged (absence of evidence is not a conflict).
_EXPECTED_SHARE_BASIS: Dict[str, str] = {
    "P/E": "ttm",
    "Historical Multiples": "ttm",
    "DCF": "ttm",
    "ReverseDCF": "ttm",
    "P/B": "market",
    "EV/EBITDA": "market",
    "EV/Sales": "market",
    "FCF Yield": "market",
    "SOTP": "market",
    "REIT NAV": "market",
    "Replacement NAV": "market",
}


def _as_iso_date(v) -> Optional[str]:
    """ISO date (YYYY-MM-DD) from an approved value, else ``None``.

    Accepted: ``None``, exact ``str``, exact ``date``/``datetime``. Those are
    the only types the two producers emit (``market.as_of`` is a ``datetime``;
    ``comparability['valuation_date']`` is always an exact ``str``).

    Anything else — including a date-like duck type with its own ``isoformat`` —
    yields ``None`` without touching an attribute on it. Calling
    ``getattr(v, "isoformat")()`` executed caller code through the unprotected
    ``data.market.as_of``. ``None`` renders as unavailable and is skipped by the
    date-gap check, so a rejected date is never treated as current.
    """
    import datetime as _dt

    if v is None:
        return None
    if type(v) is str:
        return v[:10]
    if type(v) is _dt.datetime:
        return _dt.date.isoformat(_dt.date(v.year, v.month, v.day))
    if type(v) is _dt.date:
        return _dt.date.isoformat(v)
    return None


def _days_between(a: str, b: str) -> Optional[int]:
    """Absolute day gap between two ISO dates, or None if either is unparseable."""
    from datetime import date

    def _parse(s: str) -> Optional[date]:
        try:
            y, m, d = str(s)[:10].split("-")
            return date(int(y), int(m), int(d))
        except (ValueError, TypeError):
            return None

    da, db = _parse(a), _parse(b)
    if da is None or db is None:
        return None
    return abs((da - db).days)


def _independent_evidence(
    solved: Dict[str, float]
) -> Tuple[int, Dict[str, List[str]]]:
    """Return (independent-evidence count, {family: members} for duplicated families).

    Models absent from ``_MODEL_FAMILY`` are treated as their own unique family,
    so an unmapped model never silently loses evidence.
    """
    groups: Dict[str, List[str]] = {}
    for name in solved:
        groups.setdefault(_MODEL_FAMILY.get(name, f"__unique__:{name}"), []).append(name)
    duplicated = {fam: members for fam, members in groups.items() if len(members) > 1}
    return len(groups), duplicated


def _weaker_level(a: str, b: str) -> str:
    """Return the less confident (weaker) of two agreement levels."""
    ia = _AGREEMENT_ORDER.index(a) if a in _AGREEMENT_ORDER else len(_AGREEMENT_ORDER)
    ib = _AGREEMENT_ORDER.index(b) if b in _AGREEMENT_ORDER else len(_AGREEMENT_ORDER)
    return a if ia >= ib else b


def _level_from_cv(cv: float) -> str:
    if cv < 0.10:
        return "Very Strong"
    if cv < 0.20:
        return "Strong"
    if cv < 0.35:
        return "Moderate"
    if cv < 0.55:
        return "Weak"
    return "Very Weak"


#: Basis value used when a declared basis is absent or cannot be trusted.
UNKNOWN_SHARE_BASIS = "unknown"


def trusted_share_basis(value: Any) -> Optional[str]:
    """The basis as a trusted primitive, or ``None`` when it cannot be trusted.

    ``basis`` lives on a ``ValuationResult.share_count``, which crosses the
    consumer boundary, so it may be any object at all. Only an exact built-in
    ``str`` is accepted; everything else (a ``str`` subclass, an object with a
    lying ``__eq__``/``__str__``/``__format__``) is rejected.

    ``type(value) is str`` rather than ``isinstance``: a ``str`` subclass can
    override ``__eq__``/``__ne__``/``__hash__``/``__str__``/``__format__``, and
    every consumer compares the result and interpolates it into a report line.
    No method on ``value`` is ever called here.

    This is the only place the basis trust boundary is crossed, so the audit
    row, the ``share_count_bases`` field and the human-readable note cannot
    disagree about what a basis is.
    """
    return value if type(value) is str else None


def normalize_share_basis(value: Any) -> str:
    """``trusted_share_basis()`` as a printable primitive (unknown when absent)."""
    text = trusted_share_basis(value)
    return UNKNOWN_SHARE_BASIS if text is None else text


def _exact_str(value: Any) -> str:
    """``value`` when it is exactly ``str``, else ``""``.

    Used for the caller-supplied ``share_count`` provenance fields, which are
    interpolated into the report's source/period block. A ``str`` subclass can
    override ``__format__``/``__str__``, so the exact type is required before
    the value is rendered. No method on ``value`` is called here.
    """
    return value if type(value) is str else ""


@dataclass
class ShareCountAuditRow:
    """One row of the Share Count Audit Table (Phase F / P2).

    A per-share consensus compares different *denominators*. When two models
    report different values-per-share, the reader cannot tell whether that comes
    from genuinely different valuation math or simply from a stale annual-filing
    share count vs a market-implied one. This row records, per model, the exact
    denominator used, its declared basis + source + reporting period, the
    model-specific basis expectation (P0-3), and its signed deviation from the
    market-implied reference — so the denominator is fully traceable.
    """

    model: str
    share_count: Optional[float]
    basis: str
    deviation_vs_market: Optional[float]  # signed: (used - reference) / reference
    comparable: bool
    source: str = ""                      # P0-3: exact provenance of the denominator
    as_of: Optional[str] = None           # P0-3: reporting period / label
    basis_expected: bool = True           # P0-3: matches the model's expected basis

    def as_dict(self) -> Dict[str, Any]:
        return {
            "model": self.model,
            "share_count": self.share_count,
            "basis": self.basis,
            "deviation_vs_market": self.deviation_vs_market,
            "comparable": self.comparable,
            "share_source": self.source,
            "share_as_of": self.as_of,
            "basis_expected": self.basis_expected,
        }


@dataclass
class ModelAgreement:
    n_applicable: int
    n_solved: int
    values: Dict[str, Optional[float]]
    median_value: Optional[float] = None
    mean_value: Optional[float] = None
    low_value: Optional[float] = None
    high_value: Optional[float] = None
    std_dev: Optional[float] = None
    cv: Optional[float] = None
    spread_pct: Optional[float] = None
    agreement_level: str = "Unknown"
    notes: List[str] = field(default_factory=list)
    n_approximate: int = 0
    n_high_confidence: int = 0
    median_value_high_conf: Optional[float] = None
    median_value_robust: Optional[float] = None
    outliers_removed: List[str] = field(default_factory=list)

    # ---- Coverage / quality gating (Session #07) -------------------------
    n_total: int = 0
    n_not_applicable: int = 0
    n_failed: int = 0
    n_share_basis_blocked: int = 0
    n_display_only: int = 0
    not_applicable_models: List[Tuple[str, str]] = field(default_factory=list)
    failed_models: List[Tuple[str, str]] = field(default_factory=list)
    #: Models whose per-share output was withheld because the share basis is
    #: unsound. Neither "not applicable" nor "failed": the model ran and its
    #: maths is fine — the *denominator* is untrustworthy. Kept out of the
    #: applicable denominator and out of ``failed`` so the bucket accounting
    #: does not report a data-identity block as a mathematical failure.
    share_basis_blocked_models: List[Tuple[str, str]] = field(default_factory=list)
    display_only_models: List[str] = field(default_factory=list)
    coverage_ratio: float = 1.0
    quality_factor: float = 1.0
    coverage_factor: float = 1.0
    gated_cv: Optional[float] = None
    agreement_level_raw: str = "Unknown"
    coverage_sufficient: bool = True
    median_value_weighted: Optional[float] = None
    model_weights: Dict[str, float] = field(default_factory=dict)
    downweighted_models: List[str] = field(default_factory=list)
    low_conf_downgraded_models: List[str] = field(default_factory=list)
    # ---- Duplicate-evidence de-dup (Phase 3.3) ---------------------------
    # n_independent_evidence = distinct model families among solved models; the
    # coverage cap is gated on this, not the raw solved count, so a duplicated
    # family cannot buy a strong-agreement conclusion.
    n_independent_evidence: int = 0
    duplicate_evidence_groups: Dict[str, List[str]] = field(default_factory=dict)

    # ---- Phase 1 (Valuation Integrity): raw vs survivor statistics --------
    # raw_solved_count counts every model that produced a value *before* the IQR
    # filter; effective_aggregation_count counts those that actually entered the
    # median. Reporting both (plus outlier_count) prevents "less evidence, more
    # confident". all_model_* describe the FULL solved set; survivor_* describe
    # the post-IQR subset that the median is computed from.
    raw_solved_count: int = 0
    outlier_count: int = 0
    effective_aggregation_count: int = 0
    all_model_mean: Optional[float] = None
    all_model_median: Optional[float] = None
    all_model_cv: Optional[float] = None
    all_model_dispersion_level: str = "Unknown"
    survivor_mean: Optional[float] = None
    survivor_median: Optional[float] = None
    survivor_cv: Optional[float] = None
    survivor_spread_pct: Optional[float] = None
    survivor_agreement_level: str = "Unknown"
    core_model_excluded: bool = False
    core_model_excluded_names: List[str] = field(default_factory=list)
    material_disagreement: bool = False
    # Raw (pre-IQR) DCF value and the peer-multiple cluster range, so the report
    # can show "DCF vs multiples 各自区间" even when IQR excluded the DCF.
    dcf_value: Optional[float] = None
    multiples_low: Optional[float] = None
    multiples_high: Optional[float] = None
    # Phase 1.2: structured, auditable DCF-vs-multiple divergence diagnostic
    # (built only when a FinancialData is supplied to analyze()).
    divergence: Optional[object] = None

    # ---- Per-share denominator reconciliation (P0-3) ----------------------
    # The reference denominator (market_cap ÷ price, or the declared-share
    # median) and which models were dropped from the consensus because their
    # per-share denominator was NOT comparable with it.
    share_count_reference: Optional[float] = None
    share_count_reference_source: str = ""
    share_count_bases: Dict[str, str] = field(default_factory=dict)
    share_incomparable_models: List[Tuple[str, str]] = field(default_factory=list)
    share_count_excluded_models: List[str] = field(default_factory=list)
    # P0-3: whether the *independent* share-count evidence (market-implied vs
    # filing period-end vs diluted weighted-average) agrees within tolerance. When
    # False, a per-share conclusion must be downgraded to directional-only — but
    # the EV-level results stay valid and are preserved.
    share_count_reliable: bool = True
    # Phase F (P2): per-model denominator audit — Model | Share Count | Basis |
    # Deviation vs Market, so a value-per-share gap can be traced to either a
    # stale denominator or genuinely different valuation math.
    share_count_audit: List[ShareCountAuditRow] = field(default_factory=list)

    # ---- Valuation Comparability Gate (P1-8) ------------------------------
    # The reference caliber (currency / valuation date / financial period /
    # value basis) every model's per-share value is compared against, plus the
    # models whose DECLARED caliber conflicted with it (kept out of the median).
    comparability_reference: Dict[str, Any] = field(default_factory=dict)
    comparability_conflicts: List[Tuple[str, str]] = field(default_factory=list)
    comparability_excluded_models: List[str] = field(default_factory=list)

    def share_count_audit_table(self) -> str:
        """Render the Share Count Audit Table (Phase F / P2).

        Columns: Model | Share Count | Basis | Deviation vs Market. A model whose
        deviation exceeds the comparability tolerance is marked ``⚠️ 不可比`` so
        the reader can tell a stale annual-filing denominator apart from a model
        that simply used different valuation math. P0-3 appends the exact source /
        reporting period per model and the independent-evidence reliability flag.
        """
        if not self.share_count_audit:
            return ""
        header = "| Model | Share Count | Basis | Deviation vs Market |"
        sep = "|---|---|---|---|"
        rows = []
        for r in self.share_count_audit:
            # ``float('nan')`` is truthy, so the ``if r.share_count`` test alone
            # would let it through and print "nan" (Session #52).
            shares = (
                f"{r.share_count:,.0f}"
                if r.share_count is not None and math.isfinite(r.share_count)
                else "N/A"
            )
            if r.deviation_vs_market is None or not math.isfinite(
                r.deviation_vs_market
            ):
                dev = "N/A"
            else:
                dev = f"{r.deviation_vs_market:+.1%}"
                if not r.comparable:
                    dev += " ⚠️ 不可比"
            if not r.basis_expected:
                dev += " ⚠️ 口径异常"
            rows.append(f"| {r.model} | {shares} | {r.basis} | {dev} |")
        ref = ""
        if self.share_count_reference is not None:
            ref = (
                f"\n_参考口径（Market）: {self.share_count_reference_source} = "
                f"{self.share_count_reference:,.0f} 股（市场隐含口径；"
                "market_cap÷price 仅为同口径复算，非财报股数证明）_"
            )
        # P0-3: show the exact source + reporting period of every denominator so
        # a value-per-share gap is traceable to a specific filing/period.
        prov_lines = [
            f"  • {r.model}：{r.source or 'N/A'}"
            + (f"（报告期 {r.as_of}）" if r.as_of else "")
            for r in self.share_count_audit
        ]
        prov = ""
        if prov_lines:
            prov = "\n_股数来源 / 报告期：_\n" + "\n".join(prov_lines)
        rel = ""
        if not self.share_count_reliable:
            rel = (
                "\n⚠️ _股数证据不一致（市场隐含 vs 财报期末偏差超容差）→ "
                "每股结论降级为方向性参考；EV 口径结果仍有效。_"
            )
        return (
            "**🧾 股数对账（Share Count Audit）:**\n"
            + "\n".join([header, sep, *rows]) + ref + prov + rel
        )


class ModelAgreementAnalyzer:
    """Summarizes the agreement across multiple valuation models."""

    @staticmethod
    def _iqr_filter(
        solved: Dict[str, float]
    ) -> Tuple[Dict[str, float], List[str]]:
        """Remove outliers using the IQR method.

        Returns (filtered_dict, list_of_removed_model_names).
        Only applies when there are >= 4 models; otherwise returns all.
        Uses a generous 2.5×IQR multiplier to avoid removing legitimate values.
        """
        if len(solved) < 4:
            return solved, []

        vals = sorted(solved.values())
        n = len(vals)
        # Q1 and Q3 using linear interpolation
        q1_idx = (n - 1) * 0.25
        q3_idx = (n - 1) * 0.75
        q1 = vals[int(q1_idx)] + (q1_idx - int(q1_idx)) * (
            vals[min(int(q1_idx) + 1, n - 1)] - vals[int(q1_idx)]
        ) if int(q1_idx) + 1 < n else vals[int(q1_idx)]
        q3 = vals[int(q3_idx)] + (q3_idx - int(q3_idx)) * (
            vals[min(int(q3_idx) + 1, n - 1)] - vals[int(q3_idx)]
        ) if int(q3_idx) + 1 < n else vals[int(q3_idx)]

        iqr = q3 - q1
        lower_bound = q1 - 2.5 * iqr
        upper_bound = q3 + 2.5 * iqr

        removed = []
        filtered = {}
        for name, v in solved.items():
            if v < lower_bound or v > upper_bound:
                removed.append(name)
            else:
                filtered[name] = v

        # Safety: never remove more than 1 value (keep at least n-1)
        if len(removed) > 1:
            # Only remove the single most extreme outlier
            all_items = list(solved.items())
            median_val = median(vals)
            most_extreme = max(all_items, key=lambda kv: abs(kv[1] - median_val))
            removed = [most_extreme[0]]
            filtered = {k: v for k, v in solved.items() if k != most_extreme[0]}

        return filtered, removed

    @staticmethod
    def _weighted_median(values: Dict[str, float], weights: Dict[str, float]) -> Optional[float]:
        """Weighted median over (model → value) with per-model quality weights.

        Uses the standard *midpoint* definition: the average of the **lower** and
        **upper** weighted medians. This guarantees that when every weight is
        equal (the common case, e.g. six SOLVED models each at 1.0) the result
        collapses **exactly** to the ordinary median.

        The previous implementation returned the first value whose cumulative
        weight reached half the total — for equal weights that is the (n/2)-th
        value rather than ``mean(values[n/2-1], values[n/2])``, so the "weighted"
        median silently drifted from the ordinary median (observed on AAPL:
        176.12 vs 165.24 with identical weights).
        """
        if not values:
            return None
        items = sorted(values.items(), key=lambda kv: kv[1])
        wts = [max(0.0, weights.get(k, 1.0)) for k, _ in items]
        total = sum(wts)
        if total <= 0.0:
            return None
        half = total / 2.0

        # Lower weighted median: first ascending value whose running weight
        # reaches half of the total.
        cum = 0.0
        lower = items[-1][1]
        for (_, v), w in zip(items, wts):
            cum += w
            if cum >= half:
                lower = v
                break

        # Upper weighted median: symmetric scan from the largest value down.
        cum = 0.0
        upper = items[0][1]
        for (_, v), w in zip(reversed(items), reversed(wts)):
            cum += w
            if cum >= half:
                upper = v
                break

        return (lower + upper) / 2.0

    @staticmethod
    def _resolve_share_reference(
        data: Optional[object], solved: Dict[str, float], results: Dict[str, ValuationResult],
    ) -> Tuple[Optional[float], str]:
        """Pick the denominator every per-share value is compared against (P0-3).

        Preference order: the market-implied count (``market_cap ÷ price``), then
        the market object's share count, then the median of the denominators the
        models themselves declared. Returns ``(shares, source_label)`` or
        ``(None, "")`` when nothing is available (validation is then skipped —
        we do not invent a denominator).

        ``market_cap ÷ price`` reproduces the *market-implied* count and is used
        here only as a comparability reference — it is NEVER treated as proof of
        the filing share count (see ``data.reconciliation.share_count_evidence``).
        """
        mkt = getattr(data, "market", None) if data is not None else None
        price = getattr(mkt, "current_price", None) if mkt is not None else None
        mcap = getattr(mkt, "market_cap", None) if mkt is not None else None
        if price and mcap and price > 0:
            return float(mcap) / float(price), "market_cap ÷ current_price"
        if mkt is not None and getattr(mkt, "shares_outstanding", None):
            return float(mkt.shares_outstanding), "MarketData 流通股数"
        ttm = getattr(data, "ttm", None) if data is not None else None
        if ttm is not None and getattr(ttm, "shares_outstanding", None):
            return float(ttm.shares_outstanding), "TTM 财务报表股数"
        declared: List[float] = []
        for n in solved:
            res = results.get(n)
            sc = getattr(res, "share_count", None) if res is not None else None
            shares = getattr(sc, "shares_used", None) if sc is not None else None
            if shares:
                declared.append(float(shares))
        if declared:
            return median(declared), "models 声明股数中位数"
        return None, ""

    @staticmethod
    def _comparability_gate(
        results: Dict[str, ValuationResult],
        included: Dict[str, float],
        data: Optional[object],
    ) -> Tuple[Dict[str, Any], List[Tuple[str, str]]]:
        """Valuation Comparability Gate (P1-8).

        Returns ``(reference, conflicts)`` where ``reference`` is the caliber
        every per-share value is compared against and ``conflicts`` is a list of
        ``(model, reason)`` for solving models whose DECLARED caliber conflicts
        with it. Only *declared* dimensions are checked — a model that declares
        nothing is never excluded (absence of evidence is not a conflict).

        Dimensions checked here: currency, valuation date, financial period,
        EV/equity value basis, data quality, peer validity. (Share-count basis
        is dimension 1 and is handled by the P0-3 reconciliation above.)
        """
        mkt = getattr(data, "market", None) if data is not None else None
        # T18-A07: the comparability reference date must be the genuine quote
        # instant when known, never the fetch time. ``market.as_of`` is
        # ``utcnow()`` at fetch, so using it as the valuation date let a stale
        # quote masquerade as "today" and slip past the date-gap check.
        _quote_ts = getattr(mkt, "price_timestamp", None) if mkt is not None else None
        _fetch_ts = getattr(mkt, "as_of", None) if mkt is not None else None
        ref: Dict[str, Any] = {
            "currency": (getattr(mkt, "currency", None) or None) if mkt is not None else None,
            "valuation_date": (
                _as_iso_date(_quote_ts if _quote_ts is not None else _fetch_ts)
                if mkt is not None else None
            ),
            "financial_period": _COMPARABLE_FINANCIAL_PERIOD,
            "value_basis": _COMPARABLE_VALUE_BASIS,
        }
        conflicts: List[Tuple[str, str]] = []
        for name in sorted(included):
            r = results.get(name)
            if r is None:
                continue
            comp = getattr(r, "comparability", None) or {}
            reasons: List[str] = []

            cur = comp.get("currency")
            if cur and ref["currency"] and str(cur).upper() != str(ref["currency"]).upper():
                reasons.append(f"币种 {cur} ≠ 参考 {ref['currency']}")

            vb = comp.get("value_basis")
            if vb and str(vb) != _COMPARABLE_VALUE_BASIS:
                reasons.append(f"估值口径 {vb} ≠ {_COMPARABLE_VALUE_BASIS}（非每股股权价值）")

            fp = comp.get("financial_period")
            if fp and str(fp) != _COMPARABLE_FINANCIAL_PERIOD:
                reasons.append(f"财务期间 {fp} ≠ 参考 {_COMPARABLE_FINANCIAL_PERIOD}")

            vd = _as_iso_date(comp.get("valuation_date"))
            if vd and ref["valuation_date"]:
                gap = _days_between(vd, ref["valuation_date"])
                if gap is not None and gap > COMPARABILITY_DATE_TOL_DAYS:
                    reasons.append(
                        f"估值日期 {vd} 与参考 {ref['valuation_date']} 相差 {gap} 天"
                    )

            if comp.get("peer_valid") is False:
                reasons.append("同行可比样本自声明无效（peer_valid=False）")

            dq = getattr(r, "data_quality_score", None)
            if dq is not None:
                try:
                    if float(dq) < COMPARABILITY_QUALITY_FLOOR:
                        reasons.append(
                            f"数据质量 {float(dq):.0f} < 下限 {COMPARABILITY_QUALITY_FLOOR}"
                        )
                except (TypeError, ValueError):
                    pass

            if reasons:
                conflicts.append((name, "；".join(reasons)))
        return ref, conflicts

    def analyze(self, results: Dict[str, ValuationResult], current_price: Optional[float] = None,
                data: Optional[object] = None, profile: Optional[object] = None,
                *, valuation_cutoff: Optional[object] = None) -> ModelAgreement:
        n_total = len(results)
        solved: Dict[str, float] = {}
        values_all: Dict[str, Optional[float]] = {}
        high_conf_vals: List[float] = []
        approx_names: List[str] = []
        not_applicable: List[Tuple[str, str]] = []
        failed: List[Tuple[str, str]] = []
        share_basis_blocked: List[Tuple[str, str]] = []
        display_only: List[str] = []
        #: Per-model quality weight, computed when a result is accepted as
        #: *formal* evidence. Published as ``weights`` only for the models that
        #: survive the share-basis gate, the comparability gate and the IQR
        #: filter, so an excluded model can never leave a stale entry behind.
        candidate_weights: Dict[str, float] = {}
        weights: Dict[str, float] = {}
        downweighted: List[str] = []
        low_conf_downgraded: List[str] = []
        extreme_tv: List[Tuple[str, float]] = []

        for name, r in results.items():
            value_per_share = r.value_per_share
            # A blocked share basis is a data-identity verdict, not a math
            # outcome. Check it before the status: a model can fail its own
            # solve *because* the share count is wrong (Reverse DCF reports
            # "No Solution In Range" here), and filing that under "failed"
            # would tell the reader the maths broke when the inputs did.
            _basis_verdict = getattr(r, "share_basis", None) or {}
            _basis_blocked = bool(_basis_verdict.get("blocks_per_share")) or (
                r.status is SolverStatus.SHARE_BASIS_UNVERIFIED
            )
            # A price-basis block is the same class of verdict (a data-identity
            # defect withholding the per-share number), so it is bucketed with
            # the share-basis block rather than as a math failure.
            if r.is_price_basis_blocked:
                _basis_blocked = True
            if r.is_success() and value_per_share is not None:
                values_all[name] = value_per_share
                if name in _EXCLUDED_FROM_MEDIAN:
                    # ReverseDCF returns the current price (circular) — display
                    # only, never part of the valuation statistics or coverage.
                    # Track it explicitly so the bucket accounting stays honest
                    # (otherwise total = solved + failed + not_applicable breaks).
                    display_only.append(name)
                    continue
                # A model may succeed arithmetically yet lack formal standing.
                # T12: an external SOTP whose multiples have no independent
                # evidence is APPROXIMATE (so ``is_success()`` is True) but
                # ``display_only=True``. The canonical test is
                # ``is_formal_evidence()`` — status alone would admit a
                # plausible fabricated multiple at weight 0.5, and checking one
                # flag here rather than in each consumer is what keeps the two
                # questions (calculated? / formal?) from collapsing again.
                if not r.is_formal_evidence():
                    display_only.append(name)
                    continue
                solved[name] = value_per_share
                # ---- per-model quality weight -------------------------------
                # Computed here (it depends only on this result) but *published*
                # only for models that survive the share-basis and comparability
                # gates below — see ``candidate_weights`` → ``weights``.
                w = 1.0
                if r.status is SolverStatus.APPROXIMATE:
                    approx_names.append(name)
                    w = 0.5
                    # A multiple whose peer bucket came from a low-confidence
                    # classification (e.g. 50%) must not carry the same weight
                    # as a well-classified one.
                    conf = None
                    try:
                        raw_conf = (r.breakdown or {}).get("classification_confidence")
                        if raw_conf is not None:
                            conf = float(raw_conf)
                    except (TypeError, ValueError):
                        conf = None
                    if conf is not None and conf < _LOW_CONFIDENCE_THRESHOLD:
                        w *= 0.5
                        low_conf_downgraded.append(name)
                else:
                    high_conf_vals.append(value_per_share)
                tv_pct = (r.breakdown or {}).get("tv_percent_of_ev")
                if name in ("DCF", "dcf") and tv_pct is not None and tv_pct > _TV_DOMINANCE_THRESHOLD:
                    if tv_pct > _TV_ARTIFACT_THRESHOLD:
                        w *= 0.10
                    elif tv_pct > _TV_EXTREME_THRESHOLD:
                        w *= 0.25
                    else:
                        w *= 0.5
                    downweighted.append(name)
                    if tv_pct > _TV_EXTREME_THRESHOLD:
                        extreme_tv.append((name, tv_pct))
                # Not published yet: a share-basis or comparability exclusion
                # below must not leave a stale weight for a model that does not
                # enter the median. ``weights`` is derived from the survivors.
                candidate_weights[name] = w
            else:
                # T12.1.4R3.5.1 (finding R-2) — ``status`` is caller-supplied
                # and may be any object at all, so it is read defensively here.
                # An unapproved status yields ``is_success() is False`` (R-1) and
                # lands in this bucket; raising on ``.value`` would let one
                # malformed result abort the whole agreement computation.
                # R3.5.3 — ``notes`` is caller-supplied too. Only exact ``str``
                # members are joined; a hostile ``__str__`` would otherwise
                # abort ``analyze()``, which production calls unguarded.
                _note_text = "; ".join(
                    n for n in (getattr(r, "notes", None) or [])
                    if type(n) is str)
                reason = _note_text or _status_label(r.status)
                if (r.breakdown or {}).get("display_only") and value_per_share is not None:
                    # A model may self-declare display-only (P1-SOTP: an SOTP
                    # whose parts are just ML exposures split by the company's
                    # own EV/Revenue is circular). Like ReverseDCF it is shown
                    # for context but is NOT evidence — excluded from the
                    # consensus and from the applicable denominator so the
                    # bucket accounting stays honest.
                    values_all[name] = value_per_share
                    display_only.append(name)
                elif r.status is SolverStatus.INSUFFICIENT_DATA:
                    values_all[name] = None
                    not_applicable.append((name, reason))
                elif _basis_blocked:
                    values_all[name] = None
                    share_basis_blocked.append((name, reason))
                else:
                    values_all[name] = None
                    failed.append((name, reason))

        n_not_applicable = len(not_applicable)
        n_share_basis_blocked = len(share_basis_blocked)
        n_display_only = len(display_only)

        # ---- P0-3: per-share denominator reconciliation ---------------------
        # Models divide equity value by *different* share counts. A consensus
        # median over mixed denominators compares different units, so resolve a
        # reference denominator and keep models whose denominator deviates beyond
        # tolerance OUT of the per-share consensus. Their EV / Equity Value stay
        # available as a denominator-independent cross-check — we do NOT rewrite
        # their share counts just to make the median look tidy.
        share_bases: Dict[str, str] = {}
        for _name, _r in results.items():
            _sc = getattr(_r, "share_count", None)
            if _sc is not None:
                # Normalized at the boundary: ``share_bases`` is rendered in a
                # note and exposed on ``share_count_bases``, so it must never
                # hold the caller's object.
                share_bases[_name] = normalize_share_basis(
                    getattr(_sc, "basis", UNKNOWN_SHARE_BASIS))
        share_ref, share_ref_src = self._resolve_share_reference(data, solved, results)
        # P0-3: gate the per-share conclusion on the *independent* share-count
        # evidence (market-implied vs filing period-end vs diluted weighted
        # average). A single market-implied number is NOT proof of the filing
        # count, so agreement among independent sources is what makes a per-share
        # figure trustworthy. ``None`` data ⇒ nothing to check ⇒ not a conflict.
        try:
            from data.reconciliation import share_count_evidence as _sce
            _sce_obj = _sce(data) if data is not None else None
        except Exception:  # evidence must never break the analysis
            _sce_obj = None
        share_count_reliable = (
            _sce_obj.consistent if _sce_obj is not None else True
        )
        share_incomparable: List[Tuple[str, str]] = []
        # Phase F (P2): build the per-model denominator audit table for every
        # model that DECLARED a share count, so the reader can trace a
        # value-per-share gap to a stale denominator (not to valuation math).
        share_audit: List[ShareCountAuditRow] = []
        for _name in sorted(results.keys()):
            _sc = getattr(results[_name], "share_count", None)
            if _sc is None:
                continue
            _used = getattr(_sc, "shares_used", None)
            _basis = getattr(_sc, "basis", "unknown")
            _dev: Optional[float] = None
            _comparable = True
            if share_ref and share_ref > 0 and _used and _used > 0:
                _dev = (float(_used) - share_ref) / share_ref
                _comparable = abs(_dev) <= SHARE_COUNT_COMPARABLE_TOL
            # P0-3: explicit per-model basis expectation (flags a
            # methodologically different denominator even when the magnitude
            # happens to sit close to the reference).
            _exp = _EXPECTED_SHARE_BASIS.get(_name)
            _basis_ok = True
            # ``_basis`` is caller-supplied result state, so it is classified by
            # exact type before it is compared. A ``str`` subclass or an object
            # with a lying ``__eq__``/``__ne__`` must not be able to make a
            # mismatched denominator read as expected: unapproved values are
            # reported as unknown rather than silently equivalent.
            _basis_text = trusted_share_basis(_basis)
            # One classification drives both the audit row and the note below,
            # so the two can never disagree.
            _basis_label = UNKNOWN_SHARE_BASIS if _basis_text is None else _basis_text
            if _exp is not None and _basis_text is not None and _basis_text != UNKNOWN_SHARE_BASIS:
                _basis_ok = (_basis_text == _exp)
            elif _exp is not None and _basis_text is None and _basis is not None:
                _basis_ok = False
            share_audit.append(ShareCountAuditRow(
                _name, _used, _basis_label,
                _dev, _comparable,
                # ``source``/``as_of`` are caller-supplied too, and both are
                # rendered in the provenance block below. Only exact ``str`` is
                # kept, so a hostile ``__format__`` cannot abort the report.
                source=_exact_str(getattr(_sc, "source", None)),
                as_of=_exact_str(getattr(_sc, "as_of", None)) or None,
                basis_expected=_basis_ok,
            ))
            if not _comparable and _name in solved:
                share_incomparable.append((
                    _name,
                    f"股数 {float(_used):,.0f}（{_basis_label}）vs 参考 {share_ref:,.0f}"
                    f"（偏差 {abs(_dev):.0%}）",
                ))
        _incomp_names = {n for n, _ in share_incomparable}
        # The aggregation pool: solved values whose denominator is comparable.
        solved_agg: Dict[str, float] = {
            k: v for k, v in solved.items() if k not in _incomp_names
        }

        # ---- P1-8: Valuation Comparability Gate ------------------------------
        # Before the median is formed, drop models whose DECLARED data caliber
        # (currency / valuation date / financial period / EV-equity basis /
        # data quality / peer validity) conflicts with the reference. Such a
        # model is still displayed, but a units mismatch must not silently enter
        # the consensus median.
        comp_ref, comparability_conflicts = self._comparability_gate(
            results, solved_agg, data
        )
        _comp_names = {n for n, _ in comparability_conflicts}
        if _comp_names:
            solved_agg = {
                k: v for k, v in solved_agg.items() if k not in _comp_names
            }

        # Display-only models (e.g. ReverseDCF, which returns the current price by
        # construction), share-denominator-incomparable models and
        # caliber-incomparable models are neither usable for the consensus nor
        # "failed" — all are removed from the applicable denominator so that
        # applicable = solved + failed holds.
        n_applicable = max(
            0,
            n_total - n_not_applicable - n_display_only - n_share_basis_blocked
            - len(_incomp_names) - len(_comp_names),
        )

        # Duplicate-evidence de-dup (Phase 3.3): models sharing one underlying
        # source (e.g. P/E ↔ Historical Multiples, both PEModel) count as a
        # single unit of independent evidence when gating agreement.
        n_independent, dup_groups = _independent_evidence(solved_agg)

        # IQR-based outlier removal (only when >= 4 models)
        solved_filtered, removed_outliers = self._iqr_filter(solved_agg)
        if removed_outliers:
            # Recompute high_conf_vals from filtered set
            high_conf_vals = [
                v for name, v in solved_filtered.items()
                if name not in approx_names
            ]

        vals = list(solved_filtered.values())
        n_solved = len(vals) + len(removed_outliers)  # report original count
        n_stats = len(vals)  # actual count used for stats

        # ---- Published weights = the statistics pool -------------------------
        # ``candidate_weights`` is filled as each result is accepted, but the
        # share-basis gate, the comparability gate and the IQR filter can each
        # still remove it. Deriving the map here — from ``solved_filtered``, the
        # exact pool the median and weighted median are computed from — makes a
        # stale entry structurally impossible: a model absent from the pool has
        # no weight by construction, not by a later deletion. A weight the reader
        # can see therefore always belongs to a model that entered the estimate.
        weights = {
            k: candidate_weights[k] for k in solved_filtered if k in candidate_weights
        }

        # ---- All-model vs survivor-only dispersion (Phase 1, honesty) --------
        # raw_solved_count = every model that produced a value (IQR outliers
        # included); effective_aggregation_count = those actually entering the
        # median. Reporting both stops "fewer survivors, higher confidence".
        raw_solved_count = len(solved)
        all_vals = list(solved_agg.values())
        all_model_mean = sum(all_vals) / len(all_vals) if all_vals else None
        all_model_median = median(all_vals) if all_vals else None
        all_model_cv = None
        if len(all_vals) >= 2 and all_model_mean and all_model_mean > 0:
            all_model_cv = pstdev(all_vals) / all_model_mean
        all_model_dispersion_level = (
            _level_from_cv(all_model_cv) if all_model_cv is not None else "Unknown"
        )

        survivor_mean = sum(vals) / len(vals) if vals else None
        survivor_median = median(vals) if vals else None
        survivor_cv = None
        if len(vals) >= 2 and survivor_mean and survivor_mean > 0:
            survivor_cv = pstdev(vals) / survivor_mean
        survivor_spread_pct = None
        if vals and survivor_median and survivor_median > 0:
            survivor_spread_pct = (max(vals) - min(vals)) / survivor_median
        survivor_agreement_level = (
            _level_from_cv(survivor_cv) if survivor_cv is not None else "Unknown"
        )
        core_excluded = [n for n in removed_outliers if n in _CORE_MODELS]
        # Raw (pre-IQR) DCF value and peer-multiple cluster range for the
        # "disagreement is not hidden" diagnostic in the report.
        dcf_value = next((v for k, v in solved.items() if k in _CORE_MODELS), None)
        _mult_vals = [v for k, v in solved.items() if k not in _CORE_MODELS]
        multiples_low = min(_mult_vals) if _mult_vals else None
        multiples_high = max(_mult_vals) if _mult_vals else None
        n_approximate = len([n for n in approx_names if n in solved_filtered])
        n_high_confidence = n_stats - n_approximate

        ma = ModelAgreement(
            n_applicable=n_applicable,
            n_solved=n_solved,
            values=values_all,
            n_approximate=n_approximate,
            n_high_confidence=n_high_confidence,
            outliers_removed=removed_outliers,
            n_total=n_total,
            n_not_applicable=n_not_applicable,
            n_failed=len(failed),
            n_share_basis_blocked=n_share_basis_blocked,
            n_display_only=n_display_only,
            not_applicable_models=not_applicable,
            failed_models=failed,
            share_basis_blocked_models=share_basis_blocked,
            display_only_models=display_only,
            model_weights=dict(weights),
            downweighted_models=downweighted,
            low_conf_downgraded_models=low_conf_downgraded,
            raw_solved_count=raw_solved_count,
            outlier_count=len(removed_outliers),
            effective_aggregation_count=n_stats,
            all_model_mean=all_model_mean,
            all_model_median=all_model_median,
            all_model_cv=all_model_cv,
            all_model_dispersion_level=all_model_dispersion_level,
            survivor_mean=survivor_mean,
            survivor_median=survivor_median,
            survivor_cv=survivor_cv,
            survivor_spread_pct=survivor_spread_pct,
            survivor_agreement_level=survivor_agreement_level,
            core_model_excluded=bool(core_excluded),
            core_model_excluded_names=list(core_excluded),
            n_independent_evidence=n_independent,
            duplicate_evidence_groups=dup_groups,
            dcf_value=dcf_value,
            multiples_low=multiples_low,
            multiples_high=multiples_high,
            share_count_reference=share_ref,
            share_count_reference_source=share_ref_src,
            share_count_bases=share_bases,
            share_incomparable_models=share_incomparable,
            share_count_excluded_models=sorted(_incomp_names),
            share_count_reliable=share_count_reliable,
            share_count_audit=share_audit,
            comparability_reference=comp_ref,
            comparability_conflicts=comparability_conflicts,
            comparability_excluded_models=sorted(_comp_names),
        )

        if vals:
            mv = sorted(vals)
            ma.low_value = mv[0]
            ma.high_value = mv[-1]
            ma.mean_value = sum(vals) / len(vals)
            ma.median_value = median(vals)

            # Robust median (same as regular median when outliers already filtered,
            # but stored separately for clarity in reporting)
            ma.median_value_robust = ma.median_value

            # High-confidence median (SOLVED models only, excluding APPROXIMATE)
            if high_conf_vals:
                ma.median_value_high_conf = median(high_conf_vals)

            # Quality-weighted median (SOLVED=1.0, APPROXIMATE=0.5,
            # TV-dominated DCF halved again)
            ma.median_value_weighted = self._weighted_median(
                {k: v for k, v in solved_filtered.items()}, weights
            )

            if len(vals) >= 2:
                ma.std_dev = pstdev(vals)
                if ma.mean_value and ma.mean_value > 0:
                    ma.cv = ma.std_dev / ma.mean_value
            if ma.low_value is not None and ma.high_value is not None and ma.median_value and ma.median_value > 0:
                ma.spread_pct = (ma.high_value - ma.low_value) / ma.median_value

            # Note if outliers were removed
            if removed_outliers:
                outlier_vals = [f"{name} (${values_all[name]:.2f})" for name in removed_outliers]
                ma.notes.append(
                    f"⚠️ IQR outlier filter removed: {', '.join(outlier_vals)} "
                    "(extreme value(s) excluded from median/spread)"
                )

            # When all solved models are APPROXIMATE, flag the median as unreliable
            if n_approximate == n_stats and n_stats > 0:
                ma.notes.append(
                    f"⚠️ All {n_stats} solved models are APPROXIMATE — "
                    "median valuation is directional only (low confidence)"
                )
                if ma.median_value and current_price:
                    ma.notes.append(
                        "Consider scenario analysis (DCF-based) as the primary valuation reference "
                        "instead of the multiples-based median."
                    )
            elif n_approximate > 0 and n_approximate < n_stats:
                ma.notes.append(
                    f"{n_approximate} of {n_stats} models are APPROXIMATE — "
                    "median includes low-confidence estimates"
                )

            # ---- Continuous gated CV + hard coverage cap -------------------
            quality_factor = (
                sum(max(0.0, weights.get(k, 1.0)) for k in solved_filtered) / n_stats
                if n_stats > 0 else 0.0
            )
            coverage_ratio = (n_solved / n_applicable) if n_applicable > 0 else 0.0
            coverage_factor = (
                min(2.0, max(1.0, (n_applicable / n_solved) ** 0.5)) if n_solved > 0 else 2.0
            )
            ma.quality_factor = round(quality_factor, 4)
            ma.coverage_ratio = round(coverage_ratio, 4)
            ma.coverage_factor = round(coverage_factor, 4)
            ma.coverage_sufficient = (
                n_solved >= _COVERAGE_STRONG_MIN_SOLVED and coverage_ratio >= 0.6
            )

            if ma.cv is not None:
                gated_cv = ma.cv * coverage_factor / max(quality_factor, 0.25)
                ma.gated_cv = gated_cv
                raw_level = _level_from_cv(gated_cv)
                ma.agreement_level_raw = raw_level
                # Phase 3.3: the cap is gated on *independent* evidence (distinct
                # model families), not the raw solved count — a duplicated family
                # must not buy a stronger conclusion.
                cap = _COVERAGE_CAP.get(n_independent)  # None when >= 4
                level = _weaker_level(raw_level, cap) if cap else raw_level
                if cap and level != raw_level:
                    ma.notes.append(
                        f"一致性降级：仅 {n_solved} 个模型解算（覆盖 {n_solved}/{n_applicable}）→ "
                        f"由「{raw_level}」封顶为「{level}」（低覆盖不得给出强结论）"
                    )
                if not ma.coverage_sufficient:
                    ma.notes.append(
                        f"⚠️ 模型覆盖不足（{n_solved}/{n_applicable} 解算，"
                        f"质量因子 {quality_factor:.2f}）→ 结论只能作为方向性参考"
                    )
                if quality_factor < 0.50:
                    level = _weaker_level(level, "Moderate")
                    ma.notes.append(
                        f"质量因子过低（{quality_factor:.2f}）→ 一致性再下调至「{level}」"
                    )
                ma.agreement_level = level
                # ---- Core-model exclusion ⇒ unresolved disagreement --------
                # If IQR dropped a CORE model (DCF), the survivor cluster CANNOT
                # certify agreement: the dissenter was removed by a statistical
                # rule, not shown to be wrong. Surface the disagreement (do not
                # silently cap to Moderate), and keep both the all-model and the
                # survivor ranges visible for the reader.
                if core_excluded:
                    ma.material_disagreement = True
                    ma.agreement_level = _MATERIAL_DISAGREEMENT
                    ma.notes.insert(0,
                        f"⚠️ 核心模型 {', '.join(core_excluded)} 被 IQR 排除 → "
                        f"模型分歧未解决（Material Disagreement / Review Required）："
                        f"中位估值仅代表 {n_stats} 个幸存模型，"
                        f"非 {raw_solved_count} 个模型的共识；须展示 DCF 与倍数法各自区间"
                    )
            else:
                ma.agreement_level = "N/A (single model)"
                ma.agreement_level_raw = "N/A (single model)"
        else:
            ma.agreement_level = "N/A (no solved models)"
            ma.agreement_level_raw = "N/A (no solved models)"
            ma.coverage_ratio = 0.0
            ma.coverage_sufficient = False
            ma.notes.append("No models produced a valid value")

        # ---- Honest bucket reporting -------------------------------------
        if not_applicable:
            items = ", ".join(f"{name}（{reason}）" for name, reason in not_applicable)
            ma.notes.append(
                f"不适用模型 {n_not_applicable} 个（数据不足，不计入分母）: {items}"
            )
        if failed:
            items = ", ".join(f"{name}（{reason}）" for name, reason in failed)
            ma.notes.append(f"失败模型 {len(failed)} 个: {items}")
        if share_basis_blocked:
            items = ", ".join(f"{name}" for name, _ in share_basis_blocked)
            ma.notes.append(
                f"股数口径不可用、已撤下每股结果 {n_share_basis_blocked} 个"
                f"（不计入失败，也不计入分母）: {items}"
            )
        if n_display_only:
            ma.notes.append(
                f"仅展示模型 {n_display_only} 个（不计入适用/解算统计）: "
                f"{', '.join(display_only)}"
            )
        if len(failed) > 0 and n_solved < n_applicable:
            ma.notes.append(
                f"{len(failed)} of {n_applicable} applicable models failed"
            )
        if downweighted:
            ma.notes.append(
                f"以下模型因终值占比过高（TV/EV>{_TV_DOMINANCE_THRESHOLD:.0%}）被降权: "
                f"{', '.join(downweighted)}"
            )
        if extreme_tv:
            items = ", ".join(f"{name}（TV/EV={pct:.0%}）" for name, pct in extreme_tv)
            # Highest-priority caveat: place first so it survives the report's
            # note-truncation and is not buried under routine bookkeeping notes.
            ma.notes.insert(0,
                f"⚠️ 极端终值占比重估: {items} — 显式期自由现金流现值深度为负，点估值几乎完全由终值假设决定，"
                "不构成可靠公允价值，已大幅降权"
            )
        if low_conf_downgraded:
            ma.notes.append(
                f"以下倍数模型因分类置信度 <{_LOW_CONFIDENCE_THRESHOLD:.0%} 再次降权（权重 ×0.25）: "
                f"{', '.join(low_conf_downgraded)}"
            )
        if dup_groups:
            items = "；".join(
                f"{', '.join(members)}"
                for members in dup_groups.values()
            )
            ma.notes.append(
                f"去重：{len(dup_groups)} 组模型共享同一证据来源（{items}）→ "
                f"一致性门控按 {n_independent} 个独立证据计数（而非 {n_solved} 个解算模型）"
            )

        # ---- P0-3: per-share denominator exclusions --------------------------
        if share_incomparable:
            items = "；".join(f"{name}（{reason}）" for name, reason in share_incomparable)
            ma.notes.append(
                f"⚠️ 每股估值股数口径不可比，已剔除出共识中位数 {len(share_incomparable)} 个: {items}"
                f" — 参考口径 = {share_ref_src}（{share_ref:,.0f} 股）。"
                "相关 EV / 股权价值保留为独立参考（不重写其股数以凑齐中位数）。"
            )
        if ma.share_count_reference is not None:
            basis_txt = "、".join(
                f"{k}={v}" for k, v in sorted(share_bases.items())
            ) if share_bases else "未声明"
            ma.notes.append(
                f"股数口径：参考 {ma.share_count_reference_source} = "
                f"{ma.share_count_reference:,.0f} 股；各模型 basis：{basis_txt}"
            )

        # ---- P1-8: Valuation Comparability Gate exclusions -------------------
        if comparability_conflicts:
            items = "；".join(f"{name}（{reason}）" for name, reason in comparability_conflicts)
            ma.notes.append(
                f"⚠️ 估值可比性门控（Valuation Comparability Gate）剔除出共识中位数 "
                f"{len(comparability_conflicts)} 个模型: {items}"
                f" — 其数据口径与参考不一致（{comp_ref.get('currency') or 'N/A'} / "
                f"{comp_ref.get('financial_period') or 'N/A'} / "
                f"{comp_ref.get('value_basis') or 'N/A'}），仍展示但不无条件进入中位数。"
            )

        if current_price and ma.median_value is not None and ma.median_value > 0:
            # T18-A07: this is a price-relative statement. Flag it when the
            # price basis cannot be verified, and omit it entirely when the price
            # basis is a definite violation (the price must not be compared).
            from analysis.price_basis_qualification import (
                CutoffError, OutputQualification, output_qualification,
                qualification_marker, resolve_valuation_cutoff,
            )
            try:
                # T18-A08: use the task cutoff, not a fresh clock read.
                # T18-A11: a qualification that cannot be *computed* must fail
                # closed. The previous ``except: _pq = None`` then rendered the
                # comparison with no marker, i.e. as if verified. ``data is None``
                # means there is no market snapshot to qualify, so the price basis
                # is UNVERIFIABLE (not NOT_APPLICABLE: a price *was* supplied via
                # ``current_price`` and is about to be compared) — render it with
                # the unverified marker rather than unmarked. A computation
                # failure on hostile evidence is BLOCKED (withhold entirely).
                if data is None:
                    _pq = OutputQualification.UNVERIFIABLE
                else:
                    _pq = output_qualification(
                        data,
                        valuation_cutoff=resolve_valuation_cutoff(valuation_cutoff),
                    )
            except CutoffError:
                raise
            except Exception:
                _pq = OutputQualification.BLOCKED
            if _pq is not OutputQualification.BLOCKED:
                pct = (current_price - ma.median_value) / ma.median_value
                _mk = qualification_marker(_pq) if _pq is not None else ""
                ma.notes.append(
                    f"当前价格 ${current_price:.2f} vs 中位估值 ${ma.median_value:.2f} ({pct:+.1%}){_mk}"
                )

        # ---- Phase 1.2: forced DCF-vs-multiple divergence diagnostic --------
        # Built whenever we have the underlying data, so a material disagreement
        # can never be hidden behind an IQR-excluded core model: the report must
        # show the diagnostic reasoning, not just a tighter survivor cluster.
        try:
            from analysis.divergence import diagnose_dcf_vs_multiples

            ma.divergence = diagnose_dcf_vs_multiples(
                results, data=data, agreement=ma, profile=profile,
            )
        except Exception as e:  # pragma: no cover - diagnostics must never break valuation
            log.debug(f"divergence diagnostic failed: {e}")

        return ma


__all__ = ["ModelAgreementAnalyzer", "ModelAgreement", "ShareCountAuditRow"]
