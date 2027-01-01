"""
reporting/dashboard.py - Auditable Valuation Dashboard Report Generator
Produces structured Markdown reports for Telegram.
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional

from config import (
    REPORT_SECTION_TITLES,
    TELEGRAM_MAX_MESSAGE_LENGTH,
    DataSource,
    SolverStatus,
    get_logger,
)
from data.models import CompanyProfile, FinancialData

from analysis.model_agreement import _EXCLUDED_FROM_MEDIAN
from models.base import _status_label
from models.multiples import PEER_SOURCE_LABELS
from reporting.math_audit import valuation_band_from_model_gap
from valuation.caliber import DiscountCaliber, MetricMeaning, build_caliber_contract
from valuation.wacc import BETA_WINSOR_HI, BETA_WINSOR_LO, resolve_effective_beta

log = get_logger("reporting.dashboard")

# Reader-facing labels for solver statuses that are *not* a solved valuation.
# Kept next to the render layer (not derived from the enum name) so a status can
# never be shown as a math failure it is not. ``SHARE_BASIS_UNVERIFIED`` is a
# data-identity block: the solver may have converged fine, but the share count
# and the quoted price are not the same unit/class, so no per-share figure is
# publishable. It must never be rendered as "no solution" / "empty interval".
_MODEL_STATUS_LABELS: Dict[str, str] = {
    SolverStatus.INSUFFICIENT_DATA.value: "不适用（数据不足）",
    SolverStatus.NO_SOLUTION_IN_RANGE.value: "不可解（超出约束区间）",
    SolverStatus.NON_MONOTONIC.value: "不可解（目标非单调）",
    SolverStatus.MULTIPLE_ROOTS.value: "不可解（区间内多解）",
    SolverStatus.FLAT_OBJECTIVE.value: "不可解（对该假设无敏感度）",
    SolverStatus.INFEASIBLE.value: "不可解（约束假设互相冲突）",
    SolverStatus.SHARE_BASIS_UNVERIFIED.value: "不适用（股数口径无法核实）",
    SolverStatus.PRICE_BASIS_UNVERIFIED.value: "不适用（价格基准无法核实）",
    SolverStatus.MODEL_INELIGIBLE.value: "不适用（模型资格未通过）",
    SolverStatus.CLASSIFICATION_UNVERIFIED.value: "不适用（业务身份证据不足）",
    SolverStatus.DATA_INCONSISTENT.value: "数据不一致（FCF 口径未调和）",
    # T37 R-3: distinct, honest labels — a legitimate capex/investment cycle is
    # not "corrupted data".
    SolverStatus.FCF_RECONCILIATION_UNCERTAINTY.value: "口径不确定（投影 FCF 与报表 FCF 未调和）",
    SolverStatus.NEGATIVE_BASE_FCF_CAPEX_CYCLE.value: "不可解（基准 FCF 为负，资本开支/投资周期）",
    SolverStatus.HISTORICAL_INPUT_UNVERIFIED.value: "数据不足（历史输入缺失或未与 SEC 对账，如折旧摊销、年度驱动）",
    SolverStatus.NON_FINITE_PROJECTION.value: "数据异常（投影非有限数值）",
    SolverStatus.EVIDENCE_MISMATCH.value: "证据不一致（摘要/证明/来源身份/绑定输入不一致）",
    SolverStatus.DEBT_CASH_SOURCE_UNVERIFIED.value: "债务/现金来源未核实（无已对账的 SEC 资产负债表）",
    # T357: data authenticity — the statements and the quote describe different
    # company instants (stale financials, or a share caliber the market does not
    # price). A refusal, not an approximate solve.
    SolverStatus.DATA_AUTHENTICITY_UNVERIFIED.value: (
        "不适用（财务数据过旧 / 股数口径或净债务不一致）"
    ),
}

#: Neutral label for a driver whose status could not be classified safely.
#: Deliberately NOT one of the ``不可解（…）`` verdicts: an unreadable status is
#: an absence of information, not a solve failure, and must never be shown as
#: "the constraint interval is empty".
_UNKNOWN_STATUS_LABEL = "状态不可用"

#: Approved solver-status label strings, built once from the enum. Lookups are
#: plain-string ``dict`` hits against an internal constant, so a caller-supplied
#: object never becomes a dict key and never supplies a hash.
_APPROVED_STATUS_TEXTS: Dict[str, str] = {
    s.value: s.value for s in SolverStatus
}

#: Bound on how deep a nested mapping is normalized before it is refused.
_MAX_NORMALIZE_DEPTH = 4

# The only ``breakdown`` members the report reads. Everything else in a
# breakdown is audit data for other consumers and is deliberately not copied
# into the render snapshot.
_BREAKDOWN_RENDER_KEYS = (
    "peer_source_kind",
    "peer_sample_size",
    "wacc_breakdown",
    "industry_range",
    "tvg_range",
    "value_per_share_low_g",
    "value_per_share_high_g",
    "terminal_growth_low",
    "terminal_growth_high",
    "value_per_share_wacc_lo",
    "value_per_share_wacc_hi",
    "wacc_lo_industry",
    "wacc_hi_industry",
    "final_qualification",
    "final_status",
    "qualification_input_identity",
    "qualification_input_fingerprint",
)


def _exact_str_or_none(value: Any) -> Optional[str]:
    """``value`` when it is *exactly* ``str``, else ``None``.

    ``type(x) is str`` rather than ``isinstance``: a ``str`` subclass can
    override ``__eq__``/``__hash__``/``__str__``, and every consumer below uses
    the result as a dict key or compares it to a constant. Subclasses are
    therefore treated as unapproved input, not silently accepted.
    """
    return value if type(value) is str else None


def _exact_float_or_none(value: Any) -> Optional[float]:
    """``value`` as a finite ``float`` when it is exactly ``int``/``float``.

    Only the two exact built-in numeric types are accepted. ``bool`` is
    excluded explicitly (``True`` is an ``int`` subclass and would otherwise
    render as a bogus 100% figure). Anything with a custom ``__float__`` is
    refused rather than invoked.
    """
    if type(value) is bool:
        return None
    if type(value) not in (int, float):
        return None
    try:
        f = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return f if math.isfinite(f) else None


def _exact_number_or_none(value: Any) -> Any:
    """``value`` when it is exactly ``int``/``float``, preserving the exact type.

    Unlike ``_exact_float_or_none`` this does not coerce to ``float``: a count
    such as ``n_simulations=2000`` must render as ``2000``, not ``2000.0``.
    ``bool`` is excluded (``True`` is an ``int`` subclass and would otherwise
    pass as a count), and a non-finite ``float`` is rejected.
    """
    if type(value) is bool:
        return None
    if type(value) is int:
        return value
    if type(value) is float:
        return value if math.isfinite(value) else None
    return None


def _exact_bool_or_none(value: Any) -> Optional[bool]:
    """``value`` when it is *exactly* ``bool``, else ``None``."""
    return value if type(value) is bool else None


def _safe_breakdown(value: Any) -> Optional[Dict[str, Any]]:
    """Snapshot the *render-relevant* members of a model result's ``breakdown``.

    This is the single read boundary for ``breakdown``. Everything downstream
    reads the returned plain ``dict`` (and the two cloned audit dataclasses), so
    the caller's object is never touched again — in particular its ``__bool__``
    is never called, which was the aborting path (`if getattr(r, "breakdown",
    None)` ran caller code three times, and ``r.breakdown.get(...)`` was reached
    unguarded).

    Only whitelisted keys are copied, and only when their value is an approved
    exact type. An unsupported value becomes ``None`` (rendered as unavailable)
    instead of being coerced, so a malformed optional member cannot fabricate a
    figure. Returns ``None`` when the input is not an exact ``dict`` — the same
    "no breakdown" state the render path already handles.
    """
    if type(value) is not dict:
        return None
    out: Dict[str, Any] = {}
    for key in _BREAKDOWN_RENDER_KEYS:
        if key not in value:
            continue
        item = value[key]
        if key == "wacc_breakdown":
            out[key] = _safe_wacc_breakdown(item)
        elif key == "tvg_range":
            out[key] = _safe_tvg_range(item)
        elif key == "industry_range":
            out[key] = _safe_industry_range(item)
        else:
            out[key] = _breakdown_scalar(item)
    return out


def _sanitize_member(item: Any) -> Any:
    """Value for a cloned audit dataclass field: approved scalar/container, else None.

    Exact types are preserved (an ``int`` stays an ``int``) so a cloned audit
    object formats identically to the original.
    """
    if item is None or type(item) is bool or type(item) is str:
        return item
    if type(item) is int:
        return item
    if type(item) is float:
        return item if math.isfinite(item) else None
    if type(item) is dict:
        return _safe_mapping(item)
    if type(item) in (list, tuple):
        if all(type(x) is str for x in list(item)):
            return _safe_notes(item)
        return [_sanitize_member(x) for x in list(item) if type(x) in (int, float, str, bool)]
    return None


def _breakdown_scalar(item: Any) -> Any:
    """Approved exact scalar, else ``None``. Never calls a method on ``item``.

    The exact type is preserved: ``peer_sample_size`` is an ``int`` and renders
    as ``n=5``, so coercing it to ``float`` would print ``n=5.0``.
    """
    value = _sanitize_member(item)
    return None if type(value) in (dict, list) else value


def _safe_industry_range(value: Any) -> Optional[tuple]:
    """``(lo, hi, label)`` with numeric ends and an exact-str label, else None."""
    if type(value) is not tuple or len(value) != 3:
        return None
    lo, hi, label = value
    lo_f, hi_f = _exact_float_or_none(lo), _exact_float_or_none(hi)
    if lo_f is None or hi_f is None or type(label) is not str:
        return None
    return (lo_f, hi_f, label)


def _clone_audit(obj: Any, cls: Any, sanitize: Any = None) -> Any:
    """Clone a trusted audit dataclass, sanitising every field.

    ``type(obj) is cls`` is required: a subclass may override attribute access,
    and ``vars()`` on it would run caller code. For the exact class the copy is
    plain ``__dict__`` movement — no method executes.

    ``sanitize(key, value)`` overrides the default per-field policy when a class
    has a field whose declared shape differs from the generic one (for example
    a ``Dict[int, float]``).
    """
    if type(obj) is not cls:
        return None
    clone = object.__new__(cls)
    source = object.__getattribute__(obj, "__dict__")
    target = object.__getattribute__(clone, "__dict__")
    for key, item in source.items():
        target[key] = sanitize(key, item) if sanitize is not None else _sanitize_member(item)
    return clone


def _safe_wacc_breakdown(value: Any) -> Any:
    from valuation.wacc import WaccBreakdown

    return _clone_audit(value, WaccBreakdown)


def _safe_tvg_range(value: Any) -> Any:
    from valuation.terminal_growth import TerminalGrowthRange

    return _clone_audit(value, TerminalGrowthRange)


def _safe_monte_carlo(value: Any) -> Any:
    """Clone a ``MonteCarloResult``, sanitising every field.

    ``monte_carlo`` was reachable with the same defect class as ``breakdown``:
    ``n_simulations > 0`` ran a caller ``__gt__`` and ``percentiles.items()``
    ran a caller ``.items()``. The clone keeps the real class so
    ``distribution_transparency_note`` (a class method, not caller-supplied)
    still works, but it only ever reads sanitised fields.

    Returns ``None`` for anything that is not the exact dataclass; the data
    section then renders without a Monte Carlo block, which is the same state
    as ``monte_carlo=None``.
    """
    from simulation.monte_carlo import MonteCarloResult

    return _clone_audit(value, MonteCarloResult, _sanitize_mc_member)


def _sanitize_mc_member(key: str, item: Any) -> Any:
    """Sanitise one ``MonteCarloResult`` field, preserving its declared shape."""
    if key == "percentiles":
        # Dict[int, float]: a str-key-only mapping would silently drop every
        # percentile, so int keys are preserved here.
        if type(item) is not dict:
            return {}
        return {
            k: f for k, f in (
                (k, _exact_float_or_none(v)) for k, v in dict.items(item) if type(k) is int
            ) if f is not None
        }
    if key == "values":
        if type(item) not in (list, tuple):
            return []
        return [f for f in (_exact_float_or_none(x) for x in list(item)) if f is not None]
    if key == "notes":
        return _safe_notes(item)
    if key in ("param_distributions", "sample_driver_mean", "sample_driver_std",
               "lower_bound_hit_rate", "upper_bound_hit_rate", "assumptions",
               "correlation"):
        return _safe_mapping(item)
    return _sanitize_member(item)


def _safe_scenario_map(value: Any) -> Optional[Dict[str, Any]]:
    """Snapshot one optional Bear/Base/Bull scenario mapping.

    Returns ``None`` when the input is not an exact ``dict`` of approved
    ``ScenarioValuation`` entries; the caller then omits that optional section,
    exactly as it did for ``None``. Entries whose type is not the trusted
    dataclass are dropped rather than inspected, so a hostile ``__bool__`` /
    ``__float__`` / ``__iter__`` is never reached.
    """
    from analysis.scenario import ScenarioValuation

    if type(value) is not dict:
        return None
    out: Dict[str, Any] = {}
    for key, sv in dict.items(value):
        if type(key) is not str:
            continue
        clone = _clone_audit(sv, ScenarioValuation)
        if clone is not None:
            out[key] = clone
    return out or None


def _safe_result_view(result: Any) -> Any:
    """Return a read-only *view* of one model result for the render layer.

    The report already reaches several fields on a caller-supplied result
    (``value_per_share``, ``breakdown``). Rather than defend each site
    separately, the whole result is presented through a small object that reads
    each render-relevant field **once**, through the exact-type gates, and
    exposes only the normalised value thereafter.

    ``is_success`` / ``is_formal_evidence`` are delegated unchanged: they are the
    T12.1.4R authorization boundary, not a formatting concern, and they already
    fail closed on a tampered payload.

    Reading a field that is *absent* raises ``AttributeError`` exactly as the
    original object would, so ``getattr(view, name, default)`` keeps working.
    """
    return _ResultView(result)


class _ResultView:
    __slots__ = ("_r", "_cache")

    def __init__(self, result: Any):
        object.__setattr__(self, "_r", result)
        object.__setattr__(self, "_cache", {})

    def _get(self, name: str) -> Any:
        cache = object.__getattribute__(self, "_cache")
        if name in cache:
            return cache[name]
        raw = getattr(object.__getattribute__(self, "_r"), name)
        if name == "value_per_share":
            value = _exact_float_or_none(raw)
        elif name == "breakdown":
            value = _safe_breakdown(raw)
        elif name == "notes":
            value = _safe_notes(raw)
        elif name in ("is_success", "is_formal_evidence"):
            value = raw
        else:
            value = raw
        cache[name] = value
        return value

    def __getattr__(self, name: str) -> Any:
        return self._get(name)

    def __bool__(self) -> bool:
        # A result object is always "present" for the render layer; truthiness
        # must not depend on the wrapped object.
        return True


def _safe_notes(value: Any) -> List[str]:
    """Copy the string members of ``value`` out of an untrusted sequence.

    Iteration itself is allowed (a plain container), but each element must be an
    exact ``str`` — a note object with a hostile ``__str__`` is dropped instead
    of formatted into the report.
    """
    if type(value) not in (list, tuple):
        return []
    return [item for item in list(value) if type(item) is str]


def _safe_mapping(value: Any, _depth: int = 0) -> Dict[str, Any]:
    """Copy a nested mapping into plain ``dict``/``list``/scalar values.

    Keys must be exact ``str`` (so no caller object is hashed) and values are
    restricted to exact scalars, exact containers of those, or ``None``. An
    unsupported value is dropped rather than coerced — this is a *copy*, so the
    caller's object is never read again after normalization.
    """
    if type(value) is not dict or _depth >= _MAX_NORMALIZE_DEPTH:
        return {}
    out: Dict[str, Any] = {}
    for key, item in dict.items(value):
        if type(key) is not str:
            continue
        if item is None or type(item) in (bool, int, float, str):
            out[key] = item
        elif type(item) in (dict, list, tuple):
            if type(item) is dict:
                out[key] = _safe_mapping(item, _depth + 1)
            else:
                out[key] = [
                    v for v in list(item)
                    if v is None or type(v) in (bool, int, float, str)
                ]
    return out


def _normalize_driver_status(value: Any) -> Optional[str]:
    """Reduce a driver status to an approved label string.

    Returns ``None`` only when the status is *absent* (``None`` input), which is
    the legitimate "not computed" case. A status that is present but not
    approved — a ``str`` subclass, a same-named clone, an object with hostile
    ``__hash__``/``__eq__`` — maps to :data:`_UNKNOWN_STATUS_LABEL` so the reader
    sees "unavailable" rather than an invented verdict. No method on such an
    object is ever called.

    Accepts only:

    * an exact ``SolverStatus`` member (identity-checked, so a foreign enum with
      a lying ``__eq__`` cannot pass), mapped through the approved table rather
      than by reading ``.value`` off the object; or
    * an exact built-in ``str`` that is already one of the approved labels.
    """
    if value is None:
        return None
    if type(value) is str:
        return value if value in _APPROVED_STATUS_TEXTS else _UNKNOWN_STATUS_LABEL
    if type(value) is SolverStatus:
        # Identity lookup against the enum itself: no attacker code runs.
        for member in SolverStatus:
            if value is member:
                return member.value
        return _UNKNOWN_STATUS_LABEL
    return _UNKNOWN_STATUS_LABEL


def _normalize_gap(gap: Any) -> Optional[Dict[str, Any]]:
    """Read a caller-supplied expectation gap into a trusted primitive dict.

    ``gap`` is a public ``build_report`` argument, so the same boundary rule as
    :func:`_normalize_implied` applies: exact-type filters only, and the caller's
    object is read exactly once. A verdict that is not an exact ``str`` becomes
    ``None`` — an unapproved verdict must not be looked up in a dict (that would
    hash and compare a caller object) nor rendered.
    """
    if gap is None:
        return None

    def field(name: str) -> Any:
        # A plain ``getattr`` on a hostile ``__getattribute__`` raises; that is
        # caught here and treated as "absent", which is the fail-closed answer.
        try:
            return getattr(gap, name, None)
        except Exception:  # noqa: BLE001 - an unreadable field is simply absent
            return None

    def notes_field(name: str) -> List[str]:
        try:
            return _safe_notes(getattr(gap, name, None))
        except Exception:  # noqa: BLE001
            return []

    def mapping_field(name: str) -> Dict[str, Any]:
        try:
            return _safe_mapping(getattr(gap, name, None))
        except Exception:  # noqa: BLE001
            return {}

    return {
        "historical_revenue_cagr": _exact_float_or_none(field("historical_revenue_cagr")),
        "historical_fcf_cagr": _exact_float_or_none(field("historical_fcf_cagr")),
        "base_forecast_revenue_cagr": _exact_float_or_none(field("base_forecast_revenue_cagr")),
        "base_forecast_fcf_cagr": _exact_float_or_none(field("base_forecast_fcf_cagr")),
        "implied_revenue_cagr": _exact_float_or_none(field("implied_revenue_cagr")),
        "implied_revenue_cagr_source": _exact_str_or_none(field("implied_revenue_cagr_source")),
        "implied_revenue_cagr_bound": mapping_field("implied_revenue_cagr_bound"),
        "growth_band_verdict": _exact_str_or_none(field("growth_band_verdict")),
        "implied_fcf_cagr": _exact_float_or_none(field("implied_fcf_cagr")),
        "implied_fcf_cagr_ttm_to_yn": _exact_float_or_none(field("implied_fcf_cagr_ttm_to_yn")),
        "revenue_gap_vs_history": _exact_float_or_none(field("revenue_gap_vs_history")),
        "notes": notes_field("notes"),
    }


def _normalize_implied(implied: Any) -> Optional[Dict[str, Any]]:
    """Read a caller-supplied implied result into a trusted primitive dict.

    ``build_report(implied=...)`` is a public input. Every field is copied out
    through an exact-type filter so that no later stage — label classification,
    dict lookup, ``.format``, note rendering — touches the caller's object. A
    hostile attribute (raising ``.value``, reentrant property, custom
    ``__hash__``) is therefore never invoked, and one unreadable field degrades
    to a neutral placeholder instead of aborting the report.

    Returns ``None`` only when ``implied`` itself is absent.
    """
    if implied is None:
        return None

    def field(name: str) -> Any:
        # A plain ``getattr`` on a hostile ``__getattribute__`` raises; that is
        # caught here and treated as "absent", which is the fail-closed answer.
        try:
            return getattr(implied, name, None)
        except Exception:  # noqa: BLE001 - an unreadable field is simply absent
            return None

    def notes_field(name: str) -> List[str]:
        try:
            return _safe_notes(getattr(implied, name, None))
        except Exception:  # noqa: BLE001
            return []

    def mapping_field(name: str) -> Dict[str, Any]:
        try:
            return _safe_mapping(getattr(implied, name, None))
        except Exception:  # noqa: BLE001
            return {}

    out: Dict[str, Any] = {
        "implied_fcf_cagr": _exact_float_or_none(field("implied_fcf_cagr")),
        "implied_fcf_cagr_y1_to_yn": _exact_float_or_none(field("implied_fcf_cagr_y1_to_yn")),
        "implied_fcf_cagr_ttm_to_yn": _exact_float_or_none(field("implied_fcf_cagr_ttm_to_yn")),
        "implied_fcf_cagr_anchors": mapping_field("implied_fcf_cagr_anchors"),
        "implied_revenue_cagr": _exact_float_or_none(field("implied_revenue_cagr")),
        "implied_revenue_cagr_source": _exact_str_or_none(field("implied_revenue_cagr_source")),
        "implied_revenue_cagr_bound": mapping_field("implied_revenue_cagr_bound"),
        "implied_base_cagr_is_bound": _exact_bool_or_none(field("implied_base_cagr_is_bound")),
        "growth_band_verdict": _exact_str_or_none(field("growth_band_verdict")),
        "solver_meta": mapping_field("solver_meta"),
        "current_price": _exact_float_or_none(field("current_price")),
        "reverse_dcf_status": _exact_str_or_none(field("reverse_dcf_status")),
        "terminal_fcf_negative": _exact_bool_or_none(field("terminal_fcf_negative")),
        "terminal_value_inflated": _exact_bool_or_none(field("terminal_value_inflated")),
        "final_status": _exact_str_or_none(field("final_status")),
        "qualified": _exact_bool_or_none(field("qualified")),
        "diagnostic_only": _exact_bool_or_none(field("diagnostic_only")),
        "sec_evidence_enforced": _exact_bool_or_none(field("sec_evidence_enforced")),
        "sec_evidence_status": _exact_str_or_none(field("sec_evidence_status")),
        "notes": notes_field("notes"),
        "implied_constraint_notes": notes_field("implied_constraint_notes"),
    }
    for attr in (
        "implied_operating_margin", "implied_fcf_margin",
        "implied_wacc", "implied_terminal_growth",
    ):
        out[attr] = _exact_float_or_none(field(attr))
        out[f"{attr}_status"] = _normalize_driver_status(field(f"{attr}_status"))
        out[f"{attr}_degenerate"] = _exact_bool_or_none(field(f"{attr}_degenerate"))
    return out


# Reader-facing labels for the Reverse-DCF growth-band verdict. The verdict is
# a *credibility* judgement layered on top of the solve, so each label states
# both what happened and how much weight the number deserves.
_GROWTH_BAND_VERDICT_LABELS: Dict[str, tuple] = {
    "SOLVED_WITHIN_BASE_BAND": ("落在合理区间内", ""),
    "SOLVED_OUTSIDE_BASE_BAND": (
        "已解出，但超出该商业模式合理区间",
        "数学有解 ≠ 经济可信，不宜直接作为正常估值结论",
    ),
    "SOLVED_EXTREME_GROWTH": (
        "已解出，但属极端增长假设",
        "更可能是现金流基数或再投资假设存在问题",
    ),
    "NO_ROOT_IN_EXPANDED_RANGE": (
        "扩展区间内无解",
        "当前价无法由本模型的现金流路径解释（非带宽伪影）",
    ),
    "DATA_QUALITY_WARNING": (
        "数据质量存疑",
        "现金流基数不支持增长解读，隐含增长仅供参照",
    ),
    "NEGATIVE_BASE_FCF_NO_VALID_ROOT": (
        "基准 FCF 为负，无有效解",
        "反向 DCF 的前提不成立：无法对负现金流求永续价值，"
        "「增长超上限」是错误归因",
    ),
}


def _fmt_money(v: Optional[float], decimals: int = 0) -> str:
    v_f = _exact_float_or_none(v)
    if v_f is None:
        return "N/A"
    # ``float('nan')`` formats as "nan", so a non-finite value would reach the
    # reader as "$nan" / "$infT" - a number that is not a number, presented as
    # money. Treat it as missing instead (Session #52).
    if not math.isfinite(v_f):
        return "N/A"
    if abs(v_f) >= 1e12:
        return f"${v_f/1e12:,.{decimals}f}T"
    if abs(v_f) >= 1e9:
        return f"${v_f/1e9:,.{decimals}f}B"
    if abs(v_f) >= 1e6:
        return f"${v_f/1e6:,.{decimals}f}M"
    return f"${v_f:,.{decimals}f}"


def _fmt_share(v: Optional[float]) -> str:
    f = _exact_float_or_none(v)
    if f is None:
        return "N/A"
    return f"${f:,.2f}"


def _fmt_pct(v: Optional[float], decimals: int = 1) -> str:
    f = _exact_float_or_none(v)
    if f is None:
        return "N/A"
    return f"{f*100:,.{decimals}f}%"


def _fmt_pct_or_reason(v: Optional[float], reason: str, decimals: int = 1) -> str:
    """Like ``_fmt_pct`` but explains *why* a metric is unavailable.

    A bare ``N/A`` reads as a data gap; here it is a deliberate refusal to print
    a CAGR whose endpoints straddle a sign change (the rate is undefined).
    """
    if v is None:
        return f"N/A（{reason}）"
    return _fmt_pct(v, decimals)


def _fcf_cagr_line(implied: Dict[str, Any]) -> str:
    """Render the implied FCF CAGR with its anchor and real year span.

    ``implied`` is the normalized mapping from :func:`_normalize_implied`, never
    the caller's object, so every read here is a plain ``dict`` lookup.

    Two rates exist and they are not interchangeable: year 1 → year N starts one
    growth step beyond TTM, so it sits below the TTM-anchored rate on any rising
    path. The TTM figure leads because it is the only one comparable with the
    historical and forecast CAGRs printed next to it; the year-1 figure follows
    as a secondary line rather than being dropped, since it is the legacy number
    existing readers may already quote.
    """
    anchors = implied.get("implied_fcf_cagr_anchors") or {}
    ttm = implied.get("implied_fcf_cagr_ttm_to_yn")
    y1 = implied.get("implied_fcf_cagr_y1_to_yn")
    if y1 is None and ttm is None:
        y1 = implied.get("implied_fcf_cagr")

    def _span(key: str) -> str:
        a = anchors.get(key) or {}
        start, end = a.get("start_label"), a.get("end_label")
        years = a.get("years")
        if start and end and years:
            return f"（{start} → {end}，{years} 年）"
        return ""

    if ttm is not None:
        return (
            f"**市场隐含 FCF CAGR（TTM → Year N）:** {_fmt_pct(ttm)}"
            f"{_span('ttm_to_yn')}"
            + (
                f"　_辅助：Year 1 → Year N {_fmt_pct(y1)}{_span('y1_to_yn')}_"
                if y1 is not None
                else ""
            )
        )
    return f"**市场隐含 FCF CAGR（Year 1 → Year N）:** {_fmt_pct(y1)}{_span('y1_to_yn')}"


# Notes are truncated to three, so ordering decides what a reader is allowed to
# see. Caliber and anchor disclosures come first: they qualify the number printed
# directly above, and dropping them presents a distorted CAGR as a clean one
# (ORCL's 61.9% is 4.04x of it a first-year caliber jump).
_NOTE_PRIORITY_MARKERS = (
    "口径跳变",
    "不可直接比较",
    "不应解读为增长预期",
    "无法由负现金流解释",
)


def _prioritise_notes(notes: List[str]) -> List[str]:
    """Reorder notes so disclosures that qualify a headline number survive truncation."""
    def rank(i_n):
        i, n = i_n
        critical = any(m in n for m in _NOTE_PRIORITY_MARKERS)
        return (0 if critical else 1, i)

    return [n for _, n in sorted(enumerate(notes), key=rank)]


def _fmt_num(v: Optional[float], decimals: int = 2) -> str:
    f = _exact_float_or_none(v)
    if f is None:
        return "N/A"
    return f"{f:,.{decimals}f}"


def _fmt_recon(v: Optional[float], unit: str = "") -> str:
    """Format a reconciliation value according to its unit (see data/reconciliation.py)."""
    v = _exact_float_or_none(v)
    if v is None:
        return "N/A"
    if unit == "USD":
        return _fmt_money(v)
    if unit == "股":
        if abs(v) >= 1e9:
            return f"{v/1e9:,.2f}B 股"
        if abs(v) >= 1e6:
            return f"{v/1e6:,.1f}M 股"
        return f"{v:,.0f} 股"
    if unit == "USD/股":
        return f"${v:,.2f}"
    return _fmt_num(v)


def _etr_basis_suffix(basis: str) -> str:
    """Human gloss for the ETR period caliber recorded by WACC (P0-2 / P1-7).

    ``ttm`` → TTM；``fyN`` → N 个完整财年；``default`` → 法定默认。
    """
    b = (basis or "").strip().lower()
    if not b:
        return ""
    if b == "ttm":
        return "，TTM 口径"
    if b == "default":
        return "，法定默认"
    if b.startswith("fy") and b[2:].isdigit():
        return f"，{b[2:]} 个完整财年"
    return f"，{basis}"


def bank_ke_note_lines(monte_carlo: Any) -> List[str]:
    """Render the bank raw-vs-adjusted CAPM Ke audit lines for the report.

    Kept as a module-level helper so the rendering can be verified without
    building a full ``FinancialData`` object.
    """
    out: List[str] = []
    for note in getattr(monte_carlo, "notes", None) or []:
        if isinstance(note, str) and note.startswith("CAPM Ke 溯源"):
            out.append(f"  • {note}")
    return out


class DashboardReport:
    """Generates the full valuation dashboard as Markdown text."""

    SECTION_TITLES = REPORT_SECTION_TITLES

    def __init__(self) -> None:
        self._sections: List[tuple[str, str]] = []

    def add_section(self, key: str, content: str) -> None:
        title = self.SECTION_TITLES.get(key, key.upper())
        self._sections.append((title, content))

    def build(self) -> str:
        lines: List[str] = []
        for title, content in self._sections:
            lines.append(f"**{title}**")
            lines.append(content)
            lines.append("")
        return "\n".join(lines).rstrip()

    @staticmethod
    def split_for_telegram(report: str, max_len: int = TELEGRAM_MAX_MESSAGE_LENGTH) -> List[str]:
        chunks: List[str] = []
        paragraphs = report.split("\n\n")
        current = ""
        for para in paragraphs:
            candidate = (current + "\n\n" + para).lstrip()
            if len(candidate) > max_len and current:
                chunks.append(current)
                current = para
            else:
                current = candidate
        if current:
            chunks.append(current)
        return chunks if chunks else [report[:max_len]]


class ValuationReportBuilder:
    """Orchestrates building a full report from analysis outputs."""

    @staticmethod
    def build_report(
        data: FinancialData,
        profile: CompanyProfile,
        model_results: Dict[str, Any],
        scenarios: Dict[str, Any],
        implied: Any,
        gap: Any,
        sensitivity_wacc_tg: Any,
        agreement: Any,
        risk: Any,
        monte_carlo: Any = None,
        operating_scenarios: Optional[Dict[str, Any]] = None,
        coe_sensitivity: Optional[Dict[str, Any]] = None,
        op_sensitivity: Optional[Dict[str, Any]] = None,
        combined_scenario: Optional[Dict[str, Any]] = None,
        *,
        valuation_cutoff: Any = None,
    ) -> str:
        dash = DashboardReport()
        # Boundary: every model result and every optional scenario mapping is
        # snapshotted before any section reads it. Downstream code only ever
        # sees plain dicts / cloned audit dataclasses / normalised floats, so a
        # hostile ``__bool__`` / ``__float__`` / ``get`` on a caller object is
        # never reached and one malformed optional member cannot abort the
        # report or suppress unrelated sections.
        model_results = {
            name: _safe_result_view(result)
            for name, result in (model_results or {}).items()
        }
        scenarios = _safe_scenario_map(scenarios) or {}
        monte_carlo = _safe_monte_carlo(monte_carlo)
        operating_scenarios = _safe_scenario_map(operating_scenarios)
        coe_sensitivity = _safe_scenario_map(coe_sensitivity)
        op_sensitivity = _safe_scenario_map(op_sensitivity)
        combined_scenario = _safe_scenario_map(combined_scenario)
        prov = ValuationReportBuilder._provenance_banner(data)
        if prov:
            dash.add_section("provenance", prov)
        # ---- T18-A07: price-basis qualification, computed once ------------
        # Every price-relative comparison below (±% vs current price, "当前价 vs
        # 中位估值", implied gap) is measured against data.market.current_price.
        # Resolve its temporal qualification ONCE here and thread it down, so no
        # surface re-derives the rule and none can present an unqualified price
        # comparison as verified.
        from analysis.price_basis_qualification import (
            CutoffError, OutputQualification, output_qualification,
            resolve_valuation_cutoff,
        )
        # T18-A08: the report uses the ONE task cutoff (threaded in), not a
        # fresh render-time clock read, so the solve layer and the render layer
        # judge the quote against the same instant. ``None`` (a direct caller)
        # resolves to a single live instant so the gate still bites.
        _cutoff = resolve_valuation_cutoff(valuation_cutoff)
        try:
            _pq = output_qualification(data, valuation_cutoff=_cutoff)
        except CutoffError:
            raise
        except Exception:
            # T18-A13 (B-04): a qualification that *fails to compute* on hostile
            # evidence must fail closed. Letting it raise aborts the whole report;
            # mapping it to ``None`` (the pre-A11 shape) made every price-relative
            # section render its comparison unmarked, i.e. as if verified. BLOCKED
            # withholds those comparisons and states the refusal.
            _pq = OutputQualification.BLOCKED
        # === 🔥 用户要求的直观判断总览：放在最前面，用户第一眼就能看到结论 ===
        overview = ValuationReportBuilder._intuitive_overview_section(profile)
        if overview:
            dash.add_section("overview", overview)
        dash.add_section("business", ValuationReportBuilder._business_section(data, profile))
        dash.add_section("ml_prob", ValuationReportBuilder._ml_probability_section(profile))
        dcf_breakdown = ValuationReportBuilder._extract_dcf_breakdown(model_results)
        dash.add_section("market", ValuationReportBuilder._market_section(
            data, profile, dcf_breakdown, valuation_cutoff=_cutoff))
        basis_section = ValuationReportBuilder._share_basis_section(model_results, scenarios)
        if basis_section:
            dash.add_section("share_basis", basis_section)
        dash.add_section("valuation", ValuationReportBuilder._valuation_section(model_results, data, _pq))
        dash.add_section("scenarios", ValuationReportBuilder._scenario_section(scenarios, data, _pq))
        if operating_scenarios:
            dash.add_section(
                "operating_scenarios",
                ValuationReportBuilder._operating_scenario_section(operating_scenarios, data, _pq),
            )
        # ---- P0-3: Scenario description must match the actual variable ----
        if coe_sensitivity:
            dash.add_section(
                "coe_sensitivity",
                ValuationReportBuilder._coe_sensitivity_section(coe_sensitivity, data, _pq),
            )
        if op_sensitivity:
            dash.add_section(
                "op_sensitivity",
                ValuationReportBuilder._op_sensitivity_section(op_sensitivity, data, _pq),
            )
        if combined_scenario:
            dash.add_section(
                "combined_scenario",
                ValuationReportBuilder._combined_scenario_section(combined_scenario, data, _pq),
            )
        dash.add_section("implied", ValuationReportBuilder._implied_section(implied, _pq))
        dash.add_section("gap", ValuationReportBuilder._gap_section(gap, profile, _pq))
        dash.add_section("sensitivity", ValuationReportBuilder._sensitivity_section(sensitivity_wacc_tg, profile))
        dash.add_section("models", ValuationReportBuilder._agreement_section(agreement, profile))
        dash.add_section("risk", ValuationReportBuilder._risk_section(risk, profile))
        if monte_carlo is not None:
            dash.add_section("data", ValuationReportBuilder._data_section(data, monte_carlo))
        else:
            dash.add_section("data", ValuationReportBuilder._data_section(data))
        return dash.build()

    @staticmethod
    def _extract_dcf_breakdown(model_results: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Pull the DCF breakdown (which carries the WACC/β of record) from results."""
        r = model_results.get("DCF") if model_results else None
        if r is not None and getattr(r, "is_success", lambda: False)() and getattr(r, "breakdown", None):
            return r.breakdown
        return None

    @staticmethod
    def _intuitive_overview_section(profile: CompanyProfile) -> Optional[str]:
        """🔥 Top-of-report intuitive verdict summary (user's core ask).

        Returns None if verdict data not yet attached (legacy paths).
        """
        v = getattr(profile, "valuation_verdict", None)
        g = getattr(profile, "growth_verdict", None)
        if v is None and g is None:
            return None
        lines: List[str] = []
        if v is not None:
            head = v.header_lines()
            if head:
                lines.extend(head)
        if g is not None:
            growth = g.bullet_lines()
            if growth:
                if lines:
                    lines.append("")
                lines.extend(growth)
        if not lines:
            return None
        lines.append("")
        lines.append("_（以上结论基于多模型中位数 + 情景分析 + 增长三档对比，仅作快速参考）_")
        return "\n".join(lines)

    @staticmethod
    def _business_section(data: FinancialData, profile: CompanyProfile) -> str:
        m = data.market
        lines = [
            f"**代码:** {data.ticker}",
            f"**公司:** {m.company_name or 'N/A'}",
            f"**行业 / 细分行业:** {m.sector or 'N/A'} / {m.industry or 'N/A'}",
        ]

        # ---- Issue #1 + #2: Hybrid classification label
        if profile.is_hybrid_classification and profile.hybrid_classification_label:
            bt_line = (
                f"**Primary Business Model:** {profile.primary_business_type or profile.business_type} "
                f"/ {profile.secondary_business_type or 'N/A'}"
            )
            # Same asset-light prototype conflict guard as the non-hybrid branch:
            # the hybrid headline must not claim a label the engine rejected.
            _eff_h = getattr(profile, "effective_business_type", None)
            if _eff_h and _eff_h != profile.business_type:
                bt_line += f" → **估值原型重路由: {_eff_h}**"
            lines.append(bt_line)
            lines.append(f"**分类:** {profile.hybrid_classification_label}")
            if profile.classification_confidence_level:
                lines.append(f"**置信度等级:** {profile.classification_confidence_level}")
        else:
            bt_line = (
                f"**业务类型:** {profile.business_type}"
                f"（置信度 {profile.classification_confidence:.0%}）"
            )
            # Asset-light prototype conflict: the engine itself rejected this
            # label and re-routed the valuation archetype. Show it in the
            # headline so it does not contradict the confidence audit trail.
            _eff = getattr(profile, "effective_business_type", None)
            if _eff and _eff != profile.business_type:
                bt_line += f" → **估值原型重路由: {_eff}**"
            lines.append(bt_line)

        # ---- Phase 1.3: classification status (identity vs economics) ----
        # When the top-1 label is statistically ambiguous AND disagrees with the
        # provider's identity, the engine refuses to silently use it as the
        # valuation prototype. Surface that state loudly.
        if getattr(profile, "classification_status", "confident") != "confident":
            lines.append(f"**⚠️ 分类状态:** {profile.classification_status}")
            _id_bt = getattr(profile, "identity_business_type", None)
            if _id_bt:
                lines.append(f"  • 行业身份（卖什么）: {_id_bt}")
            _note = getattr(profile, "classification_conflict_note", None)
            if _note:
                lines.append(f"  • 冲突说明: {_note}")

        # ---- Issue #1: Confidence audit trail (ML raw → adjustments → final)
        if profile.ml_raw_confidence is not None and (profile.ml_raw_confidence - profile.classification_confidence) > 1e-6:
            lines.append("")
            lines.append("**置信度拆解:**")
            lines.append(f"  ML Top-1 probability       {profile.ml_raw_confidence * 100:.1f}%")
            running = profile.ml_raw_confidence
            for adj in profile.confidence_adjustments:
                delta_pct = adj.delta * 100
                sign = "+" if delta_pct >= 0 else ""
                lines.append(f"  {adj.step_name:<26s} {sign}{delta_pct:.1f}%")
                lines.append(f"    _理由: {adj.reason}_")
                running += adj.delta
            lines.append(f"  **Final confidence         {profile.classification_confidence * 100:.1f}%**")

        # ---- Issue #2: Business exposures (FinTech / hybrid etc)
        if profile.business_exposures and any(e.weight >= 0.05 for e in profile.business_exposures):
            lines.append("")
            lines.append("**业务模式暴露度（ML 聚合）:**")
            for e in profile.business_exposures:
                if e.weight < 0.02:
                    continue
                bar_len = int(round(e.weight * 24))
                bar = "█" * bar_len + "░" * (24 - bar_len)
                lines.append(f"  {e.label:<34s} │{bar}│ {e.weight * 100:5.1f}%")

        lines.extend([
            f"**收入规模:** {profile.revenue_characteristic}",
            f"**增长特征:** {profile.growth_profile}",
            f"**盈利能力:** {profile.profitability_profile}",
            f"**现金流:** {profile.cash_flow_profile}",
            f"**杠杆情况:** {profile.leverage_profile}",
            f"**资本密集度:** {profile.capital_intensity}",
        ])
        if profile.classification_reasons:
            lines.append("**分类理由:**")
            for r in profile.classification_reasons[:4]:
                lines.append(f"  • {r}")
        return "\n".join(lines)

    @staticmethod
    def _ml_probability_section(profile: CompanyProfile) -> str:
        lines: List[str] = []
        if profile.ml_model_used:
            lines.append(f"**分类引擎:** 🧠 LightGBM ML (v{profile.ml_model_version or '?'})")
        elif profile.rule_fallback_triggered:
            lines.append("**分类引擎:** 📜 规则回退（ML 置信度不足或不可用）")
        else:
            lines.append("**分类引擎:** 📜 确定性规则分类器")

        if profile.ml_probabilities:
            sorted_probs = sorted(profile.ml_probabilities.items(), key=lambda kv: -kv[1])
            top5 = sorted_probs[:5]
            lines.append("**概率分布（Top 5）:**")
            for label, prob in top5:
                bar_len = int(round(prob * 24))
                bar = "█" * bar_len + "░" * (24 - bar_len)
                pct = prob * 100
                lines.append(f"  `{label:20s}` │{bar}│ {pct:5.1f}%")

        if profile.top_2_candidates and len(profile.top_2_candidates) >= 2:
            c1, c2 = profile.top_2_candidates[0], profile.top_2_candidates[1]
            lines.append("")
            lines.append(f"**Top-1 候选:** {c1[0]}（{c1[1]*100:.1f}%）")
            lines.append(f"**Top-2 候选:** {c2[0]}（{c2[1]*100:.1f}%）")
            if c1[1] > 0 and c2[1] > 0:
                ratio = c1[1] / c2[1] if c2[1] > 1e-9 else float("inf")
                if ratio >= 5:
                    clarity = "✅ 高置信（Top1 / Top2 ≥ 5x）"
                elif ratio >= 2:
                    clarity = "🟡 中等区分（Top1 / Top2 2~5x）"
                else:
                    clarity = "⚠️ 边界模糊（Top1 / Top2 < 2x，建议人工复核）"
                lines.append(f"**候选区分度:** {clarity}（ratio = {ratio:.1f}x）")
        return "\n".join(lines)

    @staticmethod
    def _market_section(data: FinancialData, profile: Optional[CompanyProfile] = None,
                        dcf_breakdown: Optional[Dict[str, Any]] = None,
                        *, valuation_cutoff: Any = None) -> str:
        m = data.market
        ttm = data.ttm
        # Caliber is an ENGINE output, not a render-time guess: the contract
        # declares which metrics are meaningful and which discount caliber
        # applies. Render sites branch on it (ADR-024).
        contract = build_caliber_contract(profile)
        fin_caveat = contract.note("overview") or None

        trailing_pe = None
        if ttm and ttm.eps and ttm.eps > 0 and m.current_price:
            trailing_pe = m.current_price / ttm.eps

        # Fail-closed: if the share count and the quoted price are not the same
        # unit/class, every figure derived from price × shares (market cap, EV,
        # BVPS, P/E, P/B) is wrong by a constant factor. Withhold those rather
        # than print a confident wrong number — but keep the figures that do NOT
        # depend on the share basis (net debt, β, dividend yield), since hiding
        # correct data is its own kind of error.
        from data.share_class import blocking_reason

        _basis = blocking_reason(data)
        if _basis is not None:
            withheld = "⚠️ 不予展示（股本口径与报价口径不一致）"
            _eb = resolve_effective_beta(data, dcf_breakdown)
            return "\n".join([
                f"**当前价格:** {_fmt_share(m.current_price)}",
                f"**市值:** {withheld}",
                f"**企业价值:** {withheld}",
                f"**总债务:** {_fmt_money(m.total_debt)} | **现金:** {_fmt_money(m.cash_and_equivalents)} "
                f"| **净债务:** {_fmt_money(m.net_debt)}{contract.metric_note('NetDebt')}",
                f"**每股账面价值:** {withheld}",
                f"**贝塔系数:** {_fmt_num(_eb.beta, 2)}",
                f"**滚动市盈率:** {withheld}",
                f"**市净率 (P/B):** {withheld}",
                f"**股息收益率:** {_fmt_pct(m.dividend_yield)}",
                f"_依据：{_basis}_",
            ])

        # ---- T18-A06: price-basis (temporal) gate -----------------------------
        # The share-basis gate above covers unit/class mismatch. It says nothing
        # about WHEN the quote was taken. Every figure below is price-derived
        # (market cap = price×shares, P/E = price/EPS, P/B = price/BVPS, EV built
        # from market cap), so a quote that is provably future-dated or stale
        # makes all of them wrong. Use the single shared gate — never re-derive
        # temporal rules here — and branch on its verdict:
        #   BLOCKED      -> withhold the price-derived lines (do NOT print the
        #                   suspect price as "current"), keep basis-independent ones.
        #   UNVERIFIABLE -> show the values but mark the price basis unverified
        #                   (quote instant unknown). Never render as verified.
        #   QUALIFIED    -> unchanged; a genuine quote timestamp was verified.
        from analysis.price_basis_qualification import (
            PriceBasisAssessment, PriceBasisReason, PriceBasisStatus,
            assess_price_basis, resolve_valuation_cutoff,
        )
        # T18-A08: same task cutoff as the solve layer (threaded in), not a
        # second render-time clock read. (Because ``assess_price_basis`` blocks
        # only on a *genuine* timestamp, passing a cutoff does NOT block an
        # ordinary timestamp-less live quote — that stays UNVERIFIABLE.)
        try:
            _pb = assess_price_basis(
                data, valuation_cutoff=resolve_valuation_cutoff(valuation_cutoff)
            )
        except Exception:
            # T18-A13 (B-04): a hostile accessor that makes the temporal gate
            # raise must not abort the section. Fail closed to a blocking verdict
            # so every price-derived line is withheld rather than printed from a
            # price we could not qualify.
            _pb = PriceBasisAssessment(
                status=PriceBasisStatus.EVIDENCE_UNTRUSTED,
                reason_code=PriceBasisReason.PRICE_TIMESTAMP_UNTRUSTED,
                reasons=["price basis could not be qualified (hostile evidence)"],
                blocks_per_share=True,
            )

        if _pb.blocks_per_share:
            _pb_withheld = "⚠️ 不予展示（报价时间基准不可信）"
            _eb_pb = resolve_effective_beta(data, dcf_breakdown)
            return "\n".join([
                "**当前价格:** ⚠️ 不予采用（报价时间基准异常，价格不可信）",
                f"**市值:** {_pb_withheld}",
                f"**企业价值:** {_pb_withheld}",
                f"**总债务:** {_fmt_money(m.total_debt)} | **现金:** {_fmt_money(m.cash_and_equivalents)} "
                f"| **净债务:** {_fmt_money(m.net_debt)}{contract.metric_note('NetDebt')}",
                f"**每股账面价值:** {_pb_withheld}",
                f"**贝塔系数:** {_fmt_num(_eb_pb.beta, 2)}",
                f"**滚动市盈率:** {_pb_withheld}",
                f"**市净率 (P/B):** {_pb_withheld}",
                f"**股息收益率:** {_fmt_pct(m.dividend_yield)}",
                f"_依据：{_pb.note()}_",
            ])

        # UNVERIFIABLE: the quote exists but its instant is unknown. Show the
        # values (withholding every live metric would be its own regression) but
        # state plainly that the price basis is unverified, so a verified-looking
        # market cap / P/E / P/B is impossible. QUALIFIED adds no marker.
        _unverified = _pb.status is PriceBasisStatus.UNVERIFIABLE
        _price_note = " ⚠️（报价时间基准未核实）" if _unverified else ""
        _derived_note = " ⚠️（基于未核实报价时间）" if _unverified else ""

        ev_line = f"**企业价值:** {_fmt_money(m.enterprise_value)}{_derived_note}{contract.metric_note('EV')}"
        net_debt_line = (
            f"**总债务:** {_fmt_money(m.total_debt)} | **现金:** {_fmt_money(m.cash_and_equivalents)} "
            f"| **净债务:** {_fmt_money(m.net_debt)}{contract.metric_note('NetDebt')}"
        )
        if contract.meaning("EV_EBITDA") is MetricMeaning.NOT_MEANINGFUL:
            ev_ebitda_line = f"**EV/EBITDA:** N/M{contract.metric_note('EV_EBITDA')}"
        else:
            ev_ebitda_line = f"**EV/EBITDA:** {_fmt_num(m.ev_to_ebitda, 1)}{_derived_note}{contract.metric_note('EV_EBITDA')}"

        # Beta: single source of truth (resolve_effective_beta). The displayed β is
        # the exact CAPM β used by WACC and by the risk flags; when the raw
        # regression β sat outside the CAPM band we annotate the raw value so the
        # market section and the WACC section cannot contradict each other.
        eb = resolve_effective_beta(data, dcf_breakdown)
        beta_line = f"**贝塔系数:** {_fmt_num(eb.beta, 2)}"
        if eb.clamped and eb.beta_raw is not None:
            beta_line += (
                f" _(原始回归 β = {eb.beta_raw:.2f} 超出 CAPM 可用区间 "
                f"[{BETA_WINSOR_LO:.2f}, {BETA_WINSOR_HI:.2f}]，市场区 / 风险旗标 / 折现率 "
                f"统一采用 β = {eb.beta:.2f})_"
            )

        lines = [
            f"**当前价格:** {_fmt_share(m.current_price)}{_price_note}",
            f"**市值:** {_fmt_money(m.market_cap)}{_derived_note}",
            ev_line,
            net_debt_line,
            f"**每股账面价值:** {_fmt_share(m.book_value_per_share)}{_derived_note}",
            beta_line,
            f"**滚动市盈率:** {_fmt_num(m.trailing_pe or trailing_pe, 1)}{_derived_note}",
            ev_ebitda_line,
            f"**市净率 (P/B):** {_fmt_num(m.price_to_book, 1)}{_derived_note}",
            f"**股息收益率:** {_fmt_pct(m.dividend_yield)}",
        ]
        if fin_caveat:
            lines.append(fin_caveat)
        # Macro / derived snapshot (P1-7). The ETR shown as primary is the one
        # the WACC ACTUALLY used (from the WaccBreakdown, after the P0-2
        # non-overlapping-period policy); the provider figure is an INPUT and may
        # legitimately differ, so it is labelled separately instead of being
        # presented as if it drove the after-tax cost of debt.
        wb_macro = (dcf_breakdown or {}).get("wacc_breakdown") if dcf_breakdown else None
        macro_parts = []
        if getattr(m, "risk_free_rate", None):
            macro_parts.append(f"Rf(10Y) {_fmt_pct(m.risk_free_rate,2)}")
        etr_wacc = getattr(wb_macro, "effective_tax_rate", None) if wb_macro is not None else None
        if etr_wacc is not None:
            macro_parts.append(
                f"ETR {_fmt_pct(etr_wacc,1)}（WACC 实际使用{_etr_basis_suffix(getattr(wb_macro, 'tax_period_basis', ''))}）"
            )
        provider_etr = getattr(m, "effective_tax_rate", None)
        if provider_etr is not None:
            if etr_wacc is None:
                macro_parts.append(f"ETR {_fmt_pct(provider_etr,1)}（供应商，用于 WACC）")
            elif abs(float(provider_etr) - float(etr_wacc)) > 0.001:
                macro_parts.append(
                    f"供应商 ETR {_fmt_pct(provider_etr,1)}（仅输入数据，未用于 WACC 计算）"
                )
        if getattr(m, "implied_cost_of_debt", None):
            macro_parts.append(f"Kd(implied) {_fmt_pct(m.implied_cost_of_debt,1)}")
        if macro_parts:
            lines.append("**宏观快照 (用于 WACC):** " + " | ".join(macro_parts))
        if ttm:
            if contract.meaning("FCF") is MetricMeaning.NOT_MEANINGFUL:
                fcf_part = f"FCF N/M{contract.metric_note('FCF')}"
            else:
                fcf_part = f"FCF {_fmt_money(ttm.free_cash_flow)}{contract.metric_note('FCF')}"
            lines.append(
                f"**TTM 总览:** 营收 {_fmt_money(ttm.revenue)} | EBITDA {_fmt_money(ttm.ebitda)} "
                f"| 净利润 {_fmt_money(ttm.net_income)} | {fcf_part}"
            )
        return "\n".join(lines)

    @staticmethod
    def _valuation_label_for_diff(diff: Optional[float]) -> str:
        """Qualitative label for one model's spread vs current price.

        Uses the shared canonical ladder (reporting.math_audit) so the same
        economic statement is worded identically here and in the verdict card.
        ``diff = (model - price) / price``; positive ⇒ model above price ⇒ 低估.
        """
        if diff is None:
            return ""
        label, _emoji = valuation_band_from_model_gap(float(diff))
        if not label:
            return ""
        return f"  [**{label}**]"

    @staticmethod
    def _valuation_section(model_results: Dict[str, Any], data: FinancialData,
                           pq: Any = None) -> str:
        from analysis.price_basis_qualification import OutputQualification, qualification_marker
        _pq = pq if isinstance(pq, OutputQualification) else None
        _marker = qualification_marker(_pq) if _pq is not None else ""
        _price_blocked = _pq is OutputQualification.BLOCKED
        lines = []
        price = data.market.current_price
        dcf_breakdown: Optional[Dict[str, Any]] = None
        for name, r in model_results.items():
            if r.is_success() and r.value_per_share is not None:
                pps = r.value_per_share
                _display_only = not r.is_formal_evidence()
                _bd = getattr(r, "breakdown", None)
                _fq = _bd.get("final_qualification") if type(_bd) is dict else None
                _reverse_unqualified = False
                _current_q = None
                if name == "ReverseDCF":
                    try:
                        from analysis.final_qualification import (
                            validate_current_result_qualification,
                        )

                        _raw_result = r
                        try:
                            _raw_result = object.__getattribute__(r, "_r")
                        except Exception:  # noqa: BLE001 - raw result or view
                            pass
                        _current_q = validate_current_result_qualification(_raw_result, data)
                        _fq = _current_q.as_dict()
                        _reverse_unqualified = (
                            _current_q.final_status != "SOLVED"
                        )
                    except Exception:  # noqa: BLE001 - unverified means unqualified
                        _reverse_unqualified = True
                        _fq = None
                if name == "ReverseDCF" and _reverse_unqualified:
                    lines.append(
                        f"• **{name}:** {_fmt_share(pps)}  "
                        "（未资格化诊断值，非估值结论）"
                    )
                elif name in _EXCLUDED_FROM_MEDIAN:
                    # ReverseDCF solves for the growth that justifies the CURRENT
                    # price, so its "value" is the current price by construction —
                    # labeling it 估值合理/高估 is a tautology. Show it as a
                    # diagnostic, not a valuation.
                    lines.append(
                        f"• **{name}:** {_fmt_share(pps)}  "
                        "（反向求解＝当前价，非独立估值）"
                    )
                elif _display_only:
                    # T12: a solved-but-display-only result (e.g. an external SOTP
                    # whose multiples have no independent evidence) must not be
                    # presented as a valuation against the current price. Showing
                    # a ±% gap would invite reading it as a target, so the figure
                    # is labelled diagnostic and no comparison is drawn.
                    lines.append(
                        f"• **{name}:** {_fmt_share(pps)}  "
                        "（诊断值，非正式估值：证据未达正式标准）"
                    )
                elif _price_blocked:
                    # The current price's basis is provably bad (future/stale):
                    # printing a ±% against it would present a comparison against
                    # a price we already refused to trust. Show the model's own
                    # value, withhold the comparison.
                    lines.append(f"• **{name}:** {_fmt_share(pps)}")
                elif price and price > 0:
                    diff = (pps - price) / price
                    label = ValuationReportBuilder._valuation_label_for_diff(diff)
                    lines.append(f"• **{name}:** {_fmt_share(pps)}  （较当前价格 {diff:+.1%}）{label}{_marker}")
                else:
                    lines.append(f"• **{name}:** {_fmt_share(pps)}")
                if name == "ReverseDCF" and type(_bd) is dict:
                    if isinstance(_fq, dict):
                        _fs = str(_fq.get("final_status") or "UNQUALIFIED")
                        _fr = str(_fq.get("reason") or "")
                        _sealed = bool(
                            _fs == "SOLVED"
                            and _current_q is not None
                            and _current_q.final_status == "SOLVED"
                        )
                        _suffix = "" if _sealed else "（未通过当前输入复核）"
                        lines.append(
                            f"    ‣ 最终资格: **{_fs}**{_suffix}"
                            + (f" — {_fr}" if _fr else "")
                        )
                if name.startswith("DCF") and type(_bd) is dict:
                    v_low = _bd.get("value_per_share_low_g")
                    v_high = _bd.get("value_per_share_high_g")
                    if v_low is not None and v_high is not None:
                        lines.append(
                            f"    _TVG区间估值:_ Low(g={_fmt_pct(_bd.get('terminal_growth_low',0))}) → {_fmt_share(v_low)}  "
                            f"| High(g={_fmt_pct(_bd.get('terminal_growth_high',0))}) → {_fmt_share(v_high)}"
                        )
                    # WACC-range valuation (Session #07): show how much of the
                    # conclusion is driven by the (possibly out-of-range) WACC.
                    w_lo = _bd.get("value_per_share_wacc_lo")
                    w_hi = _bd.get("value_per_share_wacc_hi")
                    if w_lo is not None and w_hi is not None:
                        lines.append(
                            f"    _WACC区间估值:_ 行业下沿 "
                            f"(WACC={_fmt_pct(_bd.get('wacc_lo_industry',0))}) → {_fmt_share(w_lo)}  "
                            f"| 行业上沿 (WACC={_fmt_pct(_bd.get('wacc_hi_industry',0))}) → {_fmt_share(w_hi)}"
                        )
                # R3.5.3: notes are caller-supplied result state. Only exact
                # str members are rendered, so a hostile ``__str__`` cannot
                # abort the report for every other model.
                for n in _safe_notes(getattr(r, "notes", None)):
                    lines.append(f"    ‣ {n}")
                if name.startswith("DCF") and type(_bd) is dict:
                    dcf_breakdown = _bd
            else:
                # A model whose share basis is unsound must not be labelled with
                # a maths verdict: Reverse DCF says "No Solution In Range" only
                # because the share count is wrong, and printing that would tell
                # the reader the solve failed when the inputs did.
                _verdict = getattr(r, "share_basis", None) or {}
                if _verdict.get("blocks_per_share"):
                    _label = _MODEL_STATUS_LABELS[SolverStatus.SHARE_BASIS_UNVERIFIED.value]
                else:
                    # T12.1.4R3.5.1 — a caller-supplied status may be any object,
                    # so it is read as a string defensively rather than via
                    # ``.value``; one malformed result must not abort the report.
                    _status_text = _status_label(r.status)
                    _label = _MODEL_STATUS_LABELS.get(_status_text)
                    if _label is None:
                        # This branch is reached only when ``is_success()`` is
                        # False, so no status here may be presented as a solve.
                        # ``_status_text`` is an exact ``str``, so this is a
                        # plain str-vs-str test against an internal constant.
                        if _status_text in (
                            SolverStatus.SOLVED.value,
                            SolverStatus.APPROXIMATE.value,
                        ):
                            _label = _UNKNOWN_STATUS_LABEL
                        else:
                            _label = _status_text
                lines.append(f"• **{name}:** {_label}")
                for n in _safe_notes(getattr(r, "notes", None))[:2]:
                    lines.append(f"    ‣ {n}")

        # ---- Peer-multiple provenance (Phase 3.2) ---------------------------
        # The report must state HOW each relative multiple's peer anchor was
        # obtained (exact industry match vs classification/exposure fallback)
        # and how many comparables backed it. A fallback anchor is weaker
        # evidence, so it must be visible, not silently equal to an exact match.
        peer_lines = []
        for name, r in model_results.items():
            bd = getattr(r, "breakdown", None) or {}
            kind = bd.get("peer_source_kind")
            if not kind:
                continue
            n = bd.get("peer_sample_size")
            gloss = PEER_SOURCE_LABELS.get(kind, "")
            n_txt = f"可比样本 n={n}" if n is not None else "静态行业锚点（n 不可得）"
            peer_lines.append(f"• {name}: `{kind}`（{gloss}；{n_txt}）")
        if peer_lines:
            lines.append("")
            lines.append("**🔎 同行倍数来源 (可审计):**")
            lines.extend(f"  {p}" for p in peer_lines)

        # WACC breakdown (if DCF ran)
        if dcf_breakdown is not None:
            lines.append("")
            lines.append("**💡 WACC 计算明细 (可审计):**")
            wb = dcf_breakdown.get("wacc_breakdown")
            if wb is not None:
                ir = dcf_breakdown.get("industry_range")
                lines.append(f"  **Final WACC = {_fmt_pct(wb.wacc, 2)}**")
                if hasattr(wb, "beta_transparency_note"):
                    lines.append(f"  Beta 透明度: {wb.beta_transparency_note()}")
                if hasattr(wb, "beta_window_note"):
                    _wn = wb.beta_window_note()
                    if _wn:
                        lines.append(f"  {_wn}")
                if hasattr(wb, "beta_uncertainty_note"):
                    _un = wb.beta_uncertainty_note()  # P1-6: β 不确定性 → WACC 区间
                    if _un:
                        lines.append(f"  {_un}")
                lines.append(f"  Cost of Equity (CAPM) = Rf + β×ERP = {_fmt_pct(wb.risk_free_rate,2)} + {_fmt_num(wb.beta,2)}×{_fmt_pct(wb.equity_risk_premium,2)} = **{_fmt_pct(wb.cost_of_equity,2)}**")
                raw_kd = getattr(wb, "cost_of_debt_implied_raw", None)
                if raw_kd is not None and abs(raw_kd - wb.cost_of_debt) > 1e-5:
                    lines.append(
                        f"  Cost of Debt (pre-tax, **用于 WACC**) = {_fmt_pct(wb.cost_of_debt,2)} "
                        f"(隐含 Interest/Debt = {_fmt_pct(raw_kd,2)}，已应用 Rf+0.5% 下限或上限)"
                    )
                else:
                    lines.append(
                        f"  Cost of Debt (pre-tax) = {_fmt_pct(wb.cost_of_debt,2)}"
                    )
                lines.append(
                    f"  after-tax (1−ETR)×Kd = {_fmt_pct(wb.after_tax_cost_of_debt,2)}  "
                    f"(ETR = {_fmt_pct(wb.effective_tax_rate,1)})"
                )
                lines.append(f"  Capital Structure: E/(D+E)={_fmt_pct(wb.weight_equity,0)}  D/(D+E)={_fmt_pct(wb.weight_debt,0)}")
                if ir:
                    lo, hi, lbl = ir
                    lines.append(f"  Industry sanity:  **[{_fmt_pct(lo,1)} ~ {_fmt_pct(hi,1)}]**（{lbl}）→  Status = `{wb.sanity_status}`")
                if hasattr(wb, "wacc_range_note"):
                    _rn = wb.wacc_range_note()
                    if _rn:
                        lines.append(f"  ⚠ {_rn}")
                src = wb.sources or {}
                if src:
                    lines.append("  _来源明细:_")
                    priority = (
                        "Rf", "β", "ERP", "ke",
                        "kd (implied raw)", "kd (pre-tax)", "kd (after-tax)",
                        "ETR", "Weights", "WACC (final)",
                    )
                    shown = set()
                    for k in priority:
                        if k in src:
                            lines.append(f"    • {k}: {src[k]}")
                            shown.add(k)
                    for k, v in src.items():
                        if k not in shown:
                            lines.append(f"    • {k}: {v}")
            tg = dcf_breakdown.get("tvg_range")
            if tg is not None:
                lines.append("")
                lines.append("**🎯 Terminal Growth (三档假设):**")
                lines.append(f"  Low = **{_fmt_pct(tg.low,2)}**  |  Base = **{_fmt_pct(tg.base,2)}**  |  High = **{_fmt_pct(tg.high,2)}**")
                lines.append(
                    f"  规则: Base = min(normalized_growth={_fmt_pct(tg.normalized_growth,2)}, "
                    f"LT_nominal_GDP={_fmt_pct(tg.long_term_nominal_gdp,2)}, WACC−0.5%={_fmt_pct(tg.wacc_minus_half_pct,2)}) "
                    f"为长期稳定终值增长率（受 GDP 与 Gordon 上限约束）；"
                    f"Low 为保守情景、High 为乐观情景（= Base±0.5%，仅受 Gordon 上限 WACC−0.5% 约束）"
                )
                if getattr(tg, "high_exceeds_gdp", False):
                    lines.append(
                        f"  ⚠ High {_fmt_pct(tg.high,2)} 高于长期名义 GDP {_fmt_pct(tg.long_term_nominal_gdp,2)}："
                        f"High 仅作乐观情景参考，非长期稳定终值增长率"
                    )
                lines.append(f"  Source: {tg.source}")
                if tg.notes:
                    for n in tg.notes[:3]:
                        lines.append(f"    ‣ {n}")
        return "\n".join(lines)

    @staticmethod
    def _share_basis_section(
        model_results: Dict[str, Any], scenarios: Dict[str, Any]
    ) -> Optional[str]:
        """Share-basis gate verdict, human-readable plus a machine-readable block.

        Returns None when no consumer ran the gate, so a report for a
        single-class issuer is not padded with an empty section. When the gate
        *did* run, the verdict is emitted as JSON so an API/export/monitoring
        job reads a stable schema instead of parsing Chinese prose.
        """
        import json

        verdicts: Dict[str, Any] = {}
        for name, r in (model_results or {}).items():
            basis = getattr(r, "share_basis", None)
            if basis:
                verdicts[name] = basis
        for sname, sv in (scenarios or {}).items():
            basis = getattr(sv, "share_basis", None)
            if basis and f"scenario:{sname}" not in verdicts:
                verdicts[f"scenario:{sname}"] = basis
        if not verdicts:
            return None

        blocking = {k: v for k, v in verdicts.items() if v.get("blocks_per_share")}
        lines: List[str] = []
        if blocking:
            sample = next(iter(blocking.values()))
            lines.append(
                f"⚠️ **每股估值已撤下** — {sample.get('reason') or '股数口径无法核实'}"
            )
            lines.append(
                f"   _原因代码：`{sample.get('reason_code')}`"
                f"（置信度：{sample.get('confidence')}）_"
            )
            lines.append("")
        else:
            sample = next(iter(verdicts.values()))
            lines.append(
                f"✅ 股数口径与报价一致（`{sample.get('reason_code')}`）"
            )
        lines.append("")
        lines.append("```json")
        lines.append(json.dumps(
            {
                "share_basis_gate": {
                    "blocks_per_share": bool(blocking),
                    "reason_code": sample.get("reason_code"),
                    "confidence": sample.get("confidence"),
                    "price_share_class": sample.get("price_share_class"),
                    "share_count_basis": sample.get("share_count_basis"),
                    "conversion_ratio": sample.get("conversion_ratio"),
                    "ratio_source": sample.get("ratio_source"),
                    "signals": sample.get("signals"),
                    "anomalies": sample.get("anomalies"),
                    "evidence_sources": sample.get("evidence_sources"),
                    "affected": sorted(blocking) if blocking else [],
                }
            },
            ensure_ascii=False, indent=2,
        ))
        lines.append("```")
        return "\n".join(lines)

    @staticmethod
    def _scenario_blocked_notice(scenarios: Dict[str, Any]) -> Optional[str]:
        """One line explaining that scenario per-share values were withheld.

        Without this the reader sees three bare ``N/A`` rows and cannot tell a
        data-identity block (share count vs quoted price in different units)
        from a solver that simply found no value.
        """
        for sv in scenarios.values():
            basis = getattr(sv, "share_basis", None)
            if getattr(sv, "blocked", False) and basis:
                return (
                    f"_⚠️ 情景每股估值已撤下：{basis.get('reason') or '股数口径无法核实'}_"
                )
        return None

    @staticmethod
    def _scenario_section(scenarios: Dict[str, Any], data: FinancialData,
                          pq: Any = None) -> str:
        from analysis.price_basis_qualification import OutputQualification, qualification_marker
        _pq = pq if isinstance(pq, OutputQualification) else None
        _marker = qualification_marker(_pq) if _pq is not None else ""
        _price_blocked = _pq is OutputQualification.BLOCKED
        lines = []
        price = data.market.current_price
        order = ["Bear", "Base", "Bull"]
        translations = {"Bear": "熊市", "Base": "基本面", "Bull": "乐观情景"}
        notice = ValuationReportBuilder._scenario_blocked_notice(scenarios)
        if notice:
            lines.append(notice)
        # Detect whether this is a financial-institution band (Ke label) —
        # in that case the original ``_run_financial_scenarios`` varies BOTH
        # Ke and ROE simultaneously, so the description must NOT say "仅变动
        # 折现率". Instead, point to the P0-3 single-variable sections below.
        first_sv = next(iter(scenarios.values()), None)
        is_fin_band = (
            (getattr(first_sv, "assumptions", {}) or {}).get("discount_label") == "ke"
            or getattr(first_sv, "scenario_kind", "") == "financial"
        )
        if is_fin_band:
            lines.append(
                "_本组为银行联合情景（同时变动 Ke 与 ROE）；"
                "单变量敏感性见下方 Cost of Equity Sensitivity 与 "
                "Operating Performance Sensitivity。_"
            )
        else:
            lines.append(
                "_本组情景仅变动折现率（WACC / 终值增长率 g）；经营驱动情景见下文。_"
            )
        for s in order:
            sv = scenarios.get(s)
            if sv is None:
                continue
            vps = _exact_float_or_none(getattr(sv, "value_per_share", None))
            label = (getattr(sv, "assumptions", {}) or {}).get("discount_label", "WACC")
            if label == "ke":
                suffix = f"— ke {_fmt_pct(getattr(sv, 'wacc', 0))} (Bank RIM)"
            else:
                suffix = (
                    f"— WACC {_fmt_pct(getattr(sv, 'wacc', 0))} / "
                    f"g {_fmt_pct(getattr(sv, 'terminal_growth', 0))}"
                )
            if vps is not None:
                if _price_blocked:
                    lines.append(f"• **{translations.get(s, s)}:** {_fmt_share(vps)} {suffix}")
                elif price and price > 0:
                    diff = (vps - price) / price
                    lines.append(f"• **{translations.get(s, s)}:** {_fmt_share(vps)}  （较当前价格 {diff:+.1%}） {suffix}{_marker}")
                else:
                    lines.append(f"• **{translations.get(s, s)}:** {_fmt_share(vps)} {suffix}")
                for n in getattr(sv, "notes", [])[:2]:
                    lines.append(f"    ‣ {n}")
            else:
                lines.append(f"• **{translations.get(s, s)}:** N/A")
                for n in getattr(sv, "notes", [])[:1]:
                    lines.append(f"    ‣ {n}")
        return "\n".join(lines)

    @staticmethod
    def _operating_scenario_section(scenarios: Dict[str, Any], data: FinancialData,
                                    pq: Any = None) -> str:
        """Bear/Base/Bull driven by OPERATING inputs (revenue, margin, CapEx, FCF).

        Distinct from the discount-rate band above: here the discount rate is
        held at the deterministic base case and the revenue / operating-margin
        multipliers move instead, flowing through CapEx / D&A / NWC into FCF.
        Financials return no operating band (DCF is a forbidden caliber there).
        """
        from analysis.price_basis_qualification import OutputQualification, qualification_marker
        _pq = pq if isinstance(pq, OutputQualification) else None
        _marker = qualification_marker(_pq) if _pq is not None else ""
        _price_blocked = _pq is OutputQualification.BLOCKED
        lines = [
            "_经营驱动：营收增长 / 营业利润率（经 CapEx / D&A / NWC 传导至 FCF）；"
            "折现率固定在基准 WACC。_"
        ]
        price = data.market.current_price
        order = ["Bear", "Base", "Bull"]
        translations = {"Bear": "熊市", "Base": "基本面", "Bull": "乐观情景"}
        for s in order:
            sv = scenarios.get(s)
            if sv is None:
                continue
            vps = _exact_float_or_none(getattr(sv, "value_per_share", None))
            drivers = getattr(sv, "drivers", {}) or {}
            rev_d = drivers.get("revenue_growth_delta")
            om_d = drivers.get("operating_margin_delta")
            d_txt = ""
            if rev_d is not None and om_d is not None:
                d_txt = f"（营收 {rev_d:+.0%} / 营业利润 {om_d:+.0%}）"
            if vps is not None:
                if _price_blocked:
                    lines.append(f"• **{translations.get(s, s)}:** {_fmt_share(vps)} {d_txt}")
                elif price and price > 0:
                    diff = (vps - price) / price
                    lines.append(f"• **{translations.get(s, s)}:** {_fmt_share(vps)}  （较当前价格 {diff:+.1%}） {d_txt}{_marker}")
                else:
                    lines.append(f"• **{translations.get(s, s)}:** {_fmt_share(vps)} {d_txt}")
            else:
                lines.append(f"• **{translations.get(s, s)}:** N/A {d_txt}")
            for n in getattr(sv, "notes", [])[:2]:
                lines.append(f"    ‣ {n}")
        return "\n".join(lines)

    # ------------------------------------------------------------------
    # P0-3: Single-variable and combined scenario sections.
    # Each description must match the actual variable being perturbed.
    # ------------------------------------------------------------------
    @staticmethod
    def _coe_sensitivity_section(
        scenarios: Dict[str, Any], data: FinancialData, pq: Any = None
    ) -> str:
        """Cost of Equity Sensitivity.

        Financials get a true single-variable band (β → Ke, ROE held). For
        non-financials the discount-rate band moves WACC **and** terminal growth
        together, so the heading must say so instead of promising an isolated Ke
        effect.
        """
        from analysis.price_basis_qualification import OutputQualification, qualification_marker
        _pq = pq if isinstance(pq, OutputQualification) else None
        _marker = qualification_marker(_pq) if _pq is not None else ""
        _price_blocked = _pq is OutputQualification.BLOCKED
        _is_ke_only = any(
            (getattr(sv, "drivers", {}) or {}).get("cost_of_equity") is not None
            and (getattr(sv, "drivers", {}) or {}).get("wacc") is None
            for sv in scenarios.values()
        )
        if _is_ke_only:
            lines: List[str] = [
                "_仅变动权益成本 Ke（β 偏移 → CAPM Ke），经营性变量固定在基准；"
                "用于隔离折现率对估值的边际影响。_",
            ]
        else:
            lines = [
                "_普通企业无独立 Ke 通道：折现率档位同时变动 WACC 与终值增长率 g，"
                "经营性变量固定在基准；用于隔离折现率假设对估值的边际影响。_",
            ]
        price = data.market.current_price
        order = ["Bear", "Base", "Bull"]
        translations = {"Bear": "熊市（折现率↑）", "Base": "基本面", "Bull": "乐观（折现率↓）"}
        for s in order:
            sv = scenarios.get(s)
            if sv is None:
                continue
            vps = _exact_float_or_none(getattr(sv, "value_per_share", None))
            drv = getattr(sv, "drivers", {}) or {}
            ke = drv.get("cost_of_equity")
            beta = drv.get("beta")
            if ke is not None:
                rate_txt = f"Ke {_fmt_pct(ke)}"
            else:
                _w = getattr(sv, "wacc", None)
                _g = getattr(sv, "terminal_growth", None)
                rate_txt = ""
                if _w:
                    rate_txt = f"WACC {_fmt_pct(_w)}"
                if _g:
                    rate_txt += f" / g {_fmt_pct(_g)}"
            beta_txt = f"（β={_fmt_num(beta)}）" if beta else ""
            if vps is not None:
                if _price_blocked:
                    lines.append(
                        f"• **{translations.get(s, s)}:** {_fmt_share(vps)} {rate_txt}{beta_txt}"
                    )
                elif price and price > 0:
                    diff = (vps - price) / price
                    lines.append(
                        f"• **{translations.get(s, s)}:** {_fmt_share(vps)}"
                        f"  （较当前价格 {diff:+.1%}） {rate_txt}{beta_txt}{_marker}"
                    )
                else:
                    lines.append(
                        f"• **{translations.get(s, s)}:** {_fmt_share(vps)} {rate_txt}{beta_txt}"
                    )
            else:
                lines.append(f"• **{translations.get(s, s)}:** N/A {rate_txt}{beta_txt}")
            for n in getattr(sv, "notes", [])[:2]:
                lines.append(f"    ‣ {n}")
        return "\n".join(lines)

    @staticmethod
    def _op_sensitivity_section(
        scenarios: Dict[str, Any], data: FinancialData, pq: Any = None
    ) -> str:
        """Operating Performance Sensitivity — only ROE / operating driver moves."""
        from analysis.price_basis_qualification import OutputQualification, qualification_marker
        _pq = pq if isinstance(pq, OutputQualification) else None
        _marker = qualification_marker(_pq) if _pq is not None else ""
        _price_blocked = _pq is OutputQualification.BLOCKED
        lines: List[str] = [
            "_仅变动经营性变量（银行：ROE；普通企业：营收/利润率 → FCF），"
            "折现率固定在基准；用于隔离经营绩效对估值的边际影响。_",
        ]
        price = data.market.current_price
        order = ["Bear", "Base", "Bull"]
        translations = {"Bear": "熊市（经营↓）", "Base": "基本面", "Bull": "乐观（经营↑）"}
        for s in order:
            sv = scenarios.get(s)
            if sv is None:
                continue
            vps = _exact_float_or_none(getattr(sv, "value_per_share", None))
            drivers = getattr(sv, "drivers", {}) or {}
            # Bank: roe_override / roe; Non-financial: revenue/margin delta
            roe = drivers.get("roe")
            roe_override = drivers.get("roe_override")
            rev_d = drivers.get("revenue_growth_delta")
            om_d = drivers.get("operating_margin_delta")
            d_txt = ""
            if roe is not None:
                d_txt = f"ROE {_fmt_pct(roe)}"
            elif roe_override is not None:
                d_txt = f"ROE → {_fmt_pct(roe_override)}"
            elif rev_d is not None and om_d is not None:
                d_txt = f"（营收 {rev_d:+.0%} / 营业利润 {om_d:+.0%}）"
            if vps is not None:
                if _price_blocked:
                    lines.append(
                        f"• **{translations.get(s, s)}:** {_fmt_share(vps)} {d_txt}"
                    )
                elif price and price > 0:
                    diff = (vps - price) / price
                    lines.append(
                        f"• **{translations.get(s, s)}:** {_fmt_share(vps)}"
                        f"  （较当前价格 {diff:+.1%}） {d_txt}{_marker}"
                    )
                else:
                    lines.append(
                        f"• **{translations.get(s, s)}:** {_fmt_share(vps)} {d_txt}"
                    )
            else:
                lines.append(f"• **{translations.get(s, s)}:** N/A {d_txt}")
            for n in getattr(sv, "notes", [])[:2]:
                lines.append(f"    ‣ {n}")
        return "\n".join(lines)

    @staticmethod
    def _combined_scenario_section(
        scenarios: Dict[str, Any], data: FinancialData, pq: Any = None
    ) -> str:
        """Combined Scenario — both Ke and operating driver move simultaneously."""
        from analysis.price_basis_qualification import OutputQualification, qualification_marker
        _pq = pq if isinstance(pq, OutputQualification) else None
        _marker = qualification_marker(_pq) if _pq is not None else ""
        _price_blocked = _pq is OutputQualification.BLOCKED
        if not scenarios:
            return (
                "_联合情景：同时变动折现率与经营性变量。"
                "普通企业的 DCF 折现率情景与经营情景为不同预测路径族，"
                "不宜合成联合情景（避免混合不可比路径）→ N/A_"
            )
        lines: List[str] = [
            "_同时变动权益成本 Ke（β 偏移）与经营性 ROE；"
            "为两者的联合压力测试，而非单变量敏感性。_",
        ]
        price = data.market.current_price
        order = ["Bear", "Base", "Bull"]
        translations = {"Bear": "熊市（Ke↑ + ROE↓）", "Base": "基本面", "Bull": "乐观（Ke↓ + ROE↑）"}
        for s in order:
            sv = scenarios.get(s)
            if sv is None:
                continue
            vps = _exact_float_or_none(getattr(sv, "value_per_share", None))
            ke = getattr(sv, "wacc", None)
            roe = (getattr(sv, "drivers", {}) or {}).get("roe_override")
            base_roe = (getattr(sv, "assumptions", {}) or {}).get("roe")
            ke_txt = f"Ke {_fmt_pct(ke)}" if ke else ""
            roe_txt = ""
            if roe is not None and base_roe is not None:
                roe_txt = f" / ROE {_fmt_pct(base_roe)}→{_fmt_pct(roe)}"
            elif base_roe is not None:
                roe_txt = f" / ROE {_fmt_pct(base_roe)}"
            if vps is not None:
                if _price_blocked:
                    lines.append(
                        f"• **{translations.get(s, s)}:** {_fmt_share(vps)} {ke_txt}{roe_txt}"
                    )
                elif price and price > 0:
                    diff = (vps - price) / price
                    lines.append(
                        f"• **{translations.get(s, s)}:** {_fmt_share(vps)}"
                        f"  （较当前价格 {diff:+.1%}） {ke_txt}{roe_txt}{_marker}"
                    )
                else:
                    lines.append(
                        f"• **{translations.get(s, s)}:** {_fmt_share(vps)} {ke_txt}{roe_txt}"
                    )
            else:
                lines.append(f"• **{translations.get(s, s)}:** N/A {ke_txt}{roe_txt}")
            for n in getattr(sv, "notes", [])[:2]:
                lines.append(f"    ‣ {n}")
        return "\n".join(lines)

    @staticmethod
    def _growth_value_attribution_block(attr: dict) -> str:
        """Exact additive split of EV(g_hi) − EV(g_lo) by cash-flow component.

        States *which* component drives the curve's slope, and — when the
        components nearly cancel — that the sign of the total is fragile. This
        is what turns "EV falls as growth rises" into an auditable statement
        rather than a bare conclusion.
        """
        total = attr.get("total") or 0.0
        direction = "上升" if total >= 0 else "下降"
        parts = [
            ("NOPAT（税后经营利润）", attr.get("nopat")),
            ("D&A（折旧摊销回加）", attr.get("da")),
            ("CapEx（资本开支）", attr.get("capex")),
            ("ΔNWC（营运资本变动）", attr.get("nwc")),
            ("终值（TV）", attr.get("terminal")),
        ]
        rows = [
            f"    ‣ {label}: {value:+,.0f}"
            for label, value in parts
            if value is not None
        ]
        cancel = attr.get("cancellation_ratio")
        head = (
            f"**增长价值归因（EV 对增长的加性分解，"
            f"g {attr.get('g_lo', 0):.0%}→{attr.get('g_hi', 0):.0%}）:** "
            f"合计 {total:+,.0f}（{direction}）"
        )
        lines = [head, *rows]
        if cancel is not None and cancel >= 3.0:
            lines.append(
                f"  ⚠️ 各分项相互抵消程度 {cancel:.1f}×（分项绝对值之和 / 合计）："
                f"净额是方向相反的大额分项相减的结果，其正负号对输入假设敏感"
            )
        return "\n".join(lines)

    @staticmethod
    def _implied_section(implied: Any, pq: Any = None) -> str:
        """Render the implied-expectations block from trusted primitives.

        ``implied`` is a public ``build_report`` argument, so it is normalized
        by :func:`_normalize_implied` before anything reads it. No attribute of
        the caller's object is touched here: status classification compares
        approved label *strings* against an internal constant, so a hostile
        ``__hash__``/``__eq__`` can neither abort the report nor forge a verdict
        label.

        ``pq`` is the price-basis qualification of ``data.market.current_price``.
        The implied block inverts the *current price* into a growth/margin
        expectation, so it is only as trustworthy as that price: an UNVERIFIABLE
        basis is flagged, a BLOCKED basis means the implied numbers were already
        withheld upstream (the expectation layer refuses) and the reader is told
        why rather than shown a number derived from a price we do not trust.
        """
        from analysis.price_basis_qualification import OutputQualification, qualification_marker
        _pq = pq if isinstance(pq, OutputQualification) else None
        _marker = qualification_marker(_pq) if _pq is not None else ""
        norm = _normalize_implied(implied)
        if norm is None:
            return "N/A"
        _lead: List[str] = []
        if norm.get("diagnostic_only") is True or norm.get("qualified") is False:
            _lead.append(
                "**⚠️ 未资格化诊断值：** 最终资格未通过 → 以下隐含增长/利润率/WACC "
                "仅用于诊断，不得作为估值结论或交易依据。"
            )
        if norm.get("sec_evidence_enforced") is False:
            _lead.append(
                "**⚠️ SEC 证据未强制：** 本隐含值来自 legacy/非生产路径"
                f"（{norm.get('sec_evidence_status') or 'SEC_NOT_ENFORCED'}），"
                "不得作为生产估值结论或交易依据。"
            )
        if _pq is OutputQualification.BLOCKED:
            _lead.append(
                "**⚠️ 价格基准异常（未来/过期报价）：** 隐含解以当前价为反解目标，"
                "当前价基准不可信 → 隐含值已撤下，不作展示。"
            )
        elif _pq is OutputQualification.UNVERIFIABLE:
            _lead.append(
                "**⚠️ 价格基准未核实：** 隐含解以当前价为反解目标，当前价缺少可核实的"
                "报价时点 → 隐含值仅供参考。"
            )

        rev_line = f"**隐含营收 CAGR:** {_fmt_pct(norm['implied_revenue_cagr'])}"
        if (norm["implied_revenue_cagr_source"] == "normalized_growth_solve"
                and norm["implied_revenue_cagr"] is not None):
            rev_line += "  _(成熟稳态经济推导，APPROXIMATE — 非直接求解)_"
        elif norm["implied_revenue_cagr"] is None:
            # Structured bound (Session #31): the price sits outside what the
            # sanctioned growth band can justify. State the bound honestly,
            # never a fabricated point estimate.
            _bound = norm["implied_revenue_cagr_bound"] or {}
            _bkind = _bound.get("kind")
            # ``:.0%`` needs a real number; a string that survived the mapping
            # copy must not reach the format spec.
            _bval = _exact_float_or_none(_bound.get("value"))
            if _bkind == "above_band_ceiling" and _bval is not None:
                rev_line = (
                    f"**隐含营收 CAGR:** ≥ {_bval:.0%}（区间上限，非点估）"
                    "  _(在所辖增长区间内增速无法解释当前股价 → 价格隐含更乐观的利润率/"
                    "折现率/终值假设，见下方单变量隐含解)_"
                )
            elif _bkind == "below_band_floor" and _bval is not None:
                rev_line = (
                    f"**隐含营收 CAGR:** ≤ {_bval:.0%}（区间下限，非点估）"
                    "  _(即使在区间下限模型估值已高于当前价 → 市场隐含增速低于合理下限)_"
                )
            elif _bkind == "ev_decreasing_in_growth":
                rev_line = (
                    "**隐含营收 CAGR:** 不适用（模型 EV 随增速上升而下降）"
                    "  _(增长并非能逼近当前价的杠杆：终值/再投资使更高增速反而压低"
                    "估值 → 该模型无法解释此定价，而非「增速超出上限」)_"
                )
            elif _bkind == "ev_direction_undetermined":
                rev_line = (
                    "**隐含营收 CAGR:** 不可判定（EV 随增速的方向对营运资本假设敏感）"
                    "  _(在合理参数范围内方向并不稳定 → 不据此推断市场隐含增长，"
                    "亦不断言「增长创造/毁灭价值」)_"
                )
        lines = [
            f"**反向 DCF 状态:** {norm['reverse_dcf_status'] or 'N/A'}",
            _fcf_cagr_line(norm),
            rev_line,
        ]
        if _lead:
            lines = _lead + lines
        if _pq is OutputQualification.BLOCKED:
            # Do not print implied numbers derived from a price we refused to
            # trust: the lead note already explains the withholding.
            return "\n".join(lines)

        verdict = norm["growth_band_verdict"]
        if verdict:
            label, caution = _GROWTH_BAND_VERDICT_LABELS.get(
                verdict, (_UNKNOWN_STATUS_LABEL, "")
            )
            lines.append(f"**隐含增长可信度:** {label}" + (f"  _({caution})_" if caution else ""))

        # ---- Phase 2 (Session #17): one-at-a-time implied drivers ----
        drivers = [
            ("隐含营业利润率", "implied_operating_margin"),
            ("隐含 FCF 利润率", "implied_fcf_margin"),
            ("隐含折现率 (WACC)", "implied_wacc"),
            ("隐含终值增长率", "implied_terminal_growth"),
        ]
        # Non-solved outcomes are rendered from the engine's own SolverStatus
        # labels. ``st`` is already an approved plain string (or None), so both
        # comparisons below are str-vs-str against an internal constant.
        unsolved_labels = {
            SolverStatus.NO_SOLUTION_IN_RANGE.value: "不可解（超出约束区间）",
            SolverStatus.NON_MONOTONIC.value: "不可解（目标非单调）",
            SolverStatus.MULTIPLE_ROOTS.value: "不可解（区间内多解）",
            SolverStatus.FLAT_OBJECTIVE.value: "不可解（对该假设无敏感度）",
            SolverStatus.INFEASIBLE.value: "不可解（约束区间为空）",
        }
        driver_lines: List[str] = []
        for label, attr in drivers:
            val = norm[attr]
            _st_text = norm[f"{attr}_status"]
            if val is not None:
                suffix = "  _(近似)_" if _st_text == SolverStatus.APPROXIMATE.value else ""
                if norm[f"{attr}_degenerate"]:
                    # The solve returned its own base input: the anchored growth
                    # path already justifies the price, so this number carries no
                    # incremental information. Say that instead of implying the
                    # market independently demands this discount rate.
                    suffix += (
                        "  _(与基准一致：当前增速已足以解释股价，该项不构成额外证据)_"
                    )
                driver_lines.append(f"**{label}:** {_fmt_pct(val)}{suffix}")
            elif _st_text is not None and _st_text in unsolved_labels:
                driver_lines.append(f"**{label}:** {unsolved_labels[_st_text]}")
            elif _st_text is not None:
                # An approved status we have no verdict text for. Say so plainly
                # rather than inventing an unsolved verdict.
                driver_lines.append(f"**{label}:** {_UNKNOWN_STATUS_LABEL}")
        if driver_lines:
            lines.append("")
            if norm["implied_base_cagr_is_bound"]:
                lines.append(
                    "_单变量隐含解（增速锚定于区间边界；回答「其它假设需如何变化才能支撑当前价」）:_"
                )
            else:
                lines.append("_单变量隐含解（其余假设固定为基准）:_")
            lines.extend(driver_lines)

        # Terminal-value suppression (Session #18).
        if norm["terminal_fcf_negative"]:
            lines.append(
                "**⚠️ Terminal Value Suppressed** — 终期 FCF ≤ 0，终值已抑制；"
                "隐含值仅由显式期现金流支撑，需转型（Turnaround）假设"
            )
        # Terminal-value overstatement: only shown when the flag is actually set,
        # so a healthy solve gains no text (the projection guards this separately
        # from suppression — an inflated TV still has a number).
        if norm["terminal_value_inflated"]:
            lines.append(
                "**⚠️ Terminal Value Inflated** — WACC ≤ 终值增长率，Gordon 分母已"
                "采用一致下限；终值及估值偏乐观，须谨慎解读"
            )

        # T288: GVA is numeric valuation commentary, not a refusal diagnostic.
        # Render it only when the independent SEC gate was enforced AND the
        # result is qualified. Missing/None flags are treated as not qualified
        # (fail closed), so forged/populated caller metadata cannot bypass this.
        _gva = (norm["solver_meta"] or {}).get("growth_value_attribution")
        _gva_allowed = (
            norm.get("sec_evidence_enforced") is True
            and norm.get("qualified") is True
        )
        if _gva_allowed and type(_gva) is dict and _gva.get("total") is not None:
            lines.append(ValuationReportBuilder._growth_value_attribution_block(_gva))

        lines.append(f"**当前价格（目标价）:** {_fmt_share(norm['current_price'])}")
        if norm["notes"]:
            lines.append("**备注:**")
            for n in _prioritise_notes(norm["notes"])[:3]:
                lines.append(f"  • {n}")
        if norm["implied_constraint_notes"]:
            lines.append("**约束说明:**")
            for n in norm["implied_constraint_notes"][:3]:
                lines.append(f"  • {n}")
        return "\n".join(lines)

    @staticmethod
    def _gap_section(gap: Any, profile: Optional[CompanyProfile] = None,
                     pq: Any = None) -> str:
        # ``gap`` is a public ``build_report`` argument, so it is normalized to
        # plain primitives before anything is classified or formatted. A verdict
        # that is not an approved ``str`` is dropped rather than used as a dict
        # key, which would hash and compare the caller's object.
        from analysis.price_basis_qualification import OutputQualification
        _pq = pq if isinstance(pq, OutputQualification) else None
        norm = _normalize_gap(gap)
        if norm is None:
            return "N/A"
        if _pq is OutputQualification.BLOCKED:
            return (
                "**⚠️ 价格基准异常（未来/过期报价）：** 增长缺口以当前价为反解目标，"
                "当前价基准不可信 → 市场隐含增长缺口已撤下，不作展示。"
            )
        _gap_marker = (
            "  ⚠️（价格基准未核实）"
            if _pq is OutputQualification.UNVERIFIABLE else ""
        )
        implied_rev_line = f"**市场隐含营收 CAGR:** {_fmt_pct(norm['implied_revenue_cagr'])}"
        if (norm["implied_revenue_cagr_source"] == "normalized_growth_solve"
                and norm["implied_revenue_cagr"] is not None):
            implied_rev_line += "  _(成熟稳态经济推导，APPROXIMATE)_"
        elif norm["implied_revenue_cagr"] is None:
            # Mirror the implied section's honest bound so the two sections agree
            # (Session #32): a price outside the sanctioned growth band must not
            # read "N/A" here while the implied block states "≥ ceiling".
            _bound = norm["implied_revenue_cagr_bound"] or {}
            _bkind = _bound.get("kind")
            # ``:.0%`` needs a real number; a string that survived the mapping
            # copy must not reach the format spec.
            _bval = _exact_float_or_none(_bound.get("value"))
            if _bkind == "above_band_ceiling" and _bval is not None:
                implied_rev_line = f"**市场隐含营收 CAGR:** ≥ {_bval:.0%}（区间上限，非点估）"
            elif _bkind == "below_band_floor" and _bval is not None:
                implied_rev_line = f"**市场隐含营收 CAGR:** ≤ {_bval:.0%}（区间下限，非点估）"
            elif _bkind == "ev_decreasing_in_growth":
                implied_rev_line = (
                    "**市场隐含营收 CAGR:** 不适用（模型 EV 随增速上升而下降）"
                )
            elif _bkind == "ev_direction_undetermined":
                implied_rev_line = (
                    "**市场隐含营收 CAGR:** 不可判定（方向对营运资本假设敏感）"
                )
        lines = [
            f"**历史营收 CAGR:** {_fmt_pct(norm['historical_revenue_cagr'])}",
            f"**基础预测营收 CAGR:** {_fmt_pct(norm['base_forecast_revenue_cagr'])}",
            implied_rev_line + _gap_marker,
        ]
        _gap_verdict = norm["growth_band_verdict"]
        if _gap_verdict:
            _label, _caution = _GROWTH_BAND_VERDICT_LABELS.get(_gap_verdict, (_gap_verdict, ""))
            lines.append(
                f"**隐含增长可信度:** {_label}" + (f"  _({_caution})_" if _caution else "")
            )
        if norm["revenue_gap_vs_history"] is not None:
            direction = "高" if norm["revenue_gap_vs_history"] >= 0 else "低"
            lines.append(f"  → 隐含营收 CAGR 比历史水平{direction} {abs(norm['revenue_gap_vs_history'])*100:.1f} 个百分点")
        lines.extend([
            f"**历史 FCF CAGR:** {_fmt_pct_or_reason(norm['historical_fcf_cagr'], 'FCF 跨度为负值（无法计算 CAGR）')}",
            f"**基础预测 FCF CAGR:** {_fmt_pct(norm['base_forecast_fcf_cagr'])}",
            # TTM-anchored, so it is commensurable with the two lines above. The
            # year-1-anchored legacy rate is shown parenthetically because it is
            # a different measurement, not a different estimate of the same one.
            (
                f"**市场隐含 FCF CAGR:** "
                f"{_fmt_pct(norm['implied_fcf_cagr_ttm_to_yn'])}"
                f"　_(TTM 锚定)_"
                if norm["implied_fcf_cagr_ttm_to_yn"] is not None
                else f"**市场隐含 FCF CAGR:** {_fmt_pct(norm['implied_fcf_cagr'])}"
            ),
        ])
        if norm["notes"]:
            lines.append("**解读:**")
            for n in norm["notes"][:3]:
                lines.append(f"  • {n}")
        # ---- Plain-language growth verdict (attached to profile from pipeline) ----
        g = getattr(profile, "growth_verdict", None) if profile is not None else None
        if g is not None:
            bullets = g.bullet_lines()
            if bullets:
                lines.append("")
                lines.append("**📈 增长直观解读:**")
                lines.extend(bullets)
        return "\n".join(lines)

    @staticmethod
    def _sensitivity_section(sm: Any, profile: Optional[CompanyProfile] = None) -> str:
        if profile is not None:
            contract = build_caliber_contract(profile)
            if not contract.sensitivity_applicable:
                return contract.note("sensitivity")
        if sm is None:
            return "N/A"
        if getattr(sm, "blocked_reason", None):
            return (
                f"**敏感性矩阵: {sm.title}**\n\n"
                f"_已撤下：{sm.blocked_reason}_\n"
                "（矩阵每格都以股数除权益价值；股数口径未核实时不展示任何每股数字。）"
            )
        lines = [f"**敏感性矩阵:** {sm.title}"]
        try:
            base_row = sm.base_row_idx
            base_col = sm.base_col_idx
            base_val = sm.values[base_row][base_col]
            wacc_pct = sm.rows[base_row] * 100
            tg_pct = sm.cols[base_col] * 100
            lines.append(
                f"**基础情景（{sm.row_label}={wacc_pct:.1f}%, "
                f"{sm.col_label}={tg_pct:.2f}%）：** {_fmt_share(base_val)}"
            )
        except Exception:
            pass
        lines.append("")
        lines.append("_矩阵为等宽代码块，便于手机阅读；* 为基准格。_")
        lines.append("")
        if hasattr(sm, "formatted_code_table"):
            lines.append(
                sm.formatted_code_table(
                    row_title=sm.row_label.split()[0] if sm.row_label else "WACC",
                    col_title="g",
                    row_decimals=1,
                    col_decimals=2,
                    value_decimals=1,
                )
            )
        else:
            lines.append(sm.formatted_markdown_table())
        return "\n".join(lines)

    @staticmethod
    def _agreement_section(ag: Any, profile: Optional[CompanyProfile] = None) -> str:
        if ag is None:
            return "N/A"
        lines = []
        # ---- First line: intuitive valuation details (overview 已放过 headline，这里只展开细节) ----
        v = getattr(profile, "valuation_verdict", None) if profile is not None else None
        if v is not None:
            details = v.header_lines(include_headline=False)
            if details:
                lines.append("**🤝 估值细节拆解:**")
                lines.extend(details)
                lines.append("")
        lines.extend([
            f"**适用模型:** {ag.n_applicable}",
            f"**已解算模型:** {ag.n_solved}",
            f"**一致性水平:** {ag.agreement_level}",
            f"**中位估值:** {_fmt_share(ag.median_value)}",
            f"**平均估值:** {_fmt_share(ag.mean_value)}",
            f"**区间 [{_fmt_share(ag.low_value)} – {_fmt_share(ag.high_value)}]**",
        ])
        # ---- Phase 1: raw vs filtered sample transparency -------------------
        raw_n = getattr(ag, "raw_solved_count", ag.n_solved)
        out_n = getattr(ag, "outlier_count", 0)
        eff_n = getattr(ag, "effective_aggregation_count", ag.n_solved)
        share_n = len(getattr(ag, "share_count_excluded_models", None) or [])
        comp_n = len(getattr(ag, "comparability_excluded_models", None) or [])
        extra = ""
        if share_n or comp_n:
            extra = f" · 股数不可比 {share_n} 个 · 口径不可比 {comp_n} 个"
        lines.append(
            f"**样本口径:** 原始成功模型 {raw_n} 个 · IQR 排除 {out_n} 个{extra} · "
            f"最终参与中位数 {eff_n} 个"
        )
        if (out_n or share_n or comp_n) and raw_n:
            lines.append(
                f"  _原始成功模型 {raw_n} 个，其中 IQR 排除 {out_n} 个、股数不可比 "
                f"{share_n} 个、口径不可比 {comp_n} 个，最终参与中位数 {eff_n} 个；"
                f"中位估值**不代表 {raw_n} 个模型的共识**。_"
            )
        # ---- All-model vs survivor dispersion ------------------------------
        a_cv = getattr(ag, "all_model_cv", None)
        s_cv = getattr(ag, "survivor_cv", None)
        if a_cv is not None:
            lines.append(
                f"**全模型离散度（含被剔除极值）:** CV {a_cv*100:.1f}% → "
                f"{getattr(ag, 'all_model_dispersion_level', 'N/A')}"
            )
        if s_cv is not None:
            lines.append(
                f"**幸存模型一致性（IQR 后）:** CV {s_cv*100:.1f}% → "
                f"{getattr(ag, 'survivor_agreement_level', 'N/A')}"
            )
        if a_cv is not None and s_cv is not None and (a_cv - s_cv) > 0.15:
            lines.append(
                "  _⚠️ 幸存模型一致性明显优于全模型离散度：该「一致性」来自剔除分歧者，"
                "而非真实的跨模型共识。_"
            )
        # ---- Material disagreement banner + DCF vs multiples ranges --------
        if getattr(ag, "material_disagreement", False):
            lines.append("")
            lines.append("**🚨 模型分歧未解决（Material Disagreement / Review Required）**")
            dcf_v = getattr(ag, "dcf_value", None)
            m_lo = getattr(ag, "multiples_low", None)
            m_hi = getattr(ag, "multiples_high", None)
            if dcf_v is not None:
                lines.append(f"  • DCF 点值: {_fmt_share(dcf_v)}")
            if m_lo is not None and m_hi is not None:
                lines.append(f"  • 倍数法区间: {_fmt_share(m_lo)} – {_fmt_share(m_hi)}")
            lines.append(
                "  _核心 DCF 与倍数法方向不一致，须由使用者判断哪一方的假设更可信；"
                "本报告不将该中位估值表述为「高一致性」结论。_"
            )
        # ---- Phase 1.2: forced DCF-vs-multiple structured diagnostics -------
        div = getattr(ag, "divergence", None)
        if div is not None and getattr(div, "triggered", False):
            lines.append("")
            lines.append("**🔍 DCF vs 倍数法分歧诊断（结构化，可审计）**")
            if getattr(div, "summary", ""):
                lines.append(f"  {div.summary}")
            lines.append(
                f"  • 原始 DCF: {_fmt_share(getattr(div, 'dcf_value', None))} · "
                f"倍数法区间: {_fmt_share(getattr(div, 'peer_low', None))} – "
                f"{_fmt_share(getattr(div, 'peer_high', None))} · "
                f"peer 中位: {_fmt_share(getattr(div, 'peer_median', None))}"
            )
            _pm = getattr(div, "peer_models", None)
            if _pm:
                lines.append(f"  • 参与对比的倍数模型: {', '.join(_pm)}")
            for c in getattr(div, "checks", []):
                _icon = {
                    "flag": "🟠", "info": "ℹ️", "aligned": "🟢", "moderate": "🟡",
                }.get(getattr(c, "status", ""), "•")
                lines.append(f"  {_icon} **{c.label}:** {c.detail}")
            if getattr(div, "verdict", ""):
                lines.append(f"  _{div.verdict}_")
        # ---- Coverage / quality breakdown (Session #07) --------------------
        n_total = getattr(ag, "n_total", 0)
        n_na = getattr(ag, "n_not_applicable", 0)
        n_failed = getattr(ag, "n_failed", 0)
        n_disp = getattr(ag, "n_display_only", 0)
        if n_total:
            disp_txt = f"（含 {n_disp} 个仅展示，不计入统计）" if n_disp else ""
            # n_applicable excludes models dropped for a non-comparable share
            # denominator or a conflicting data caliber, so those buckets must
            # be named here or the row does not add up to n_total.
            share_n = len(getattr(ag, "share_count_excluded_models", None) or [])
            comp_n = len(getattr(ag, "comparability_excluded_models", None) or [])
            excl_bits = ""
            if share_n:
                excl_bits += f" · 股数不可比 {share_n}"
            if comp_n:
                excl_bits += f" · 口径不可比 {comp_n}"
            # A basis block is its own bucket: counting it as 失败 would report a
            # data-identity problem as a maths failure.
            basis_n = getattr(ag, "n_share_basis_blocked", 0) or 0
            if basis_n:
                excl_bits += f" · 股数口径不可用 {basis_n}"
            lines.append(
                f"**模型分桶:** 适用 {ag.n_applicable}（不适用 {n_na}）· "
                f"解算 {ag.n_solved} · 失败 {n_failed}{excl_bits} · 合计 {n_total}{disp_txt}"
            )
        qf = getattr(ag, "quality_factor", None)
        cf = getattr(ag, "coverage_factor", None)
        gcv = getattr(ag, "gated_cv", None)
        raw_lvl = getattr(ag, "agreement_level_raw", None)
        if qf is not None and cf is not None:
            gate_bits = [f"质量因子 {qf:.2f}", f"覆盖因子 {cf:.2f}"]
            if gcv is not None:
                gate_bits.append(f"门控 CV {gcv*100:.1f}%")
            if raw_lvl and raw_lvl != ag.agreement_level:
                gate_bits.append(f"原始一致性 {raw_lvl}")
            lines.append("**一致性门控:** " + " · ".join(gate_bits))
        mw = getattr(ag, "median_value_weighted", None)
        if mw is not None:
            lines.append(f"**质量加权中位估值:** {_fmt_share(mw)}")
        weights = getattr(ag, "model_weights", None)
        if weights:
            wtxt = ", ".join(f"{k}={v:g}" for k, v in weights.items())
            lines.append(f"**模型权重:** {wtxt}")
        na_models = getattr(ag, "not_applicable_models", None)
        if na_models:
            lines.append("**不适用模型（非失败）:**")
            for name, reason in na_models[:4]:
                lines.append(f"  • {name}: {reason}")
        failed_models = getattr(ag, "failed_models", None)
        if failed_models:
            lines.append("**失败模型:**")
            for name, reason in failed_models[:4]:
                lines.append(f"  • {name}: {reason}")
        if ag.spread_pct is not None:
            lines.append(f"**估值离散度（区间/中位数）:** {_fmt_pct(ag.spread_pct)}")
        if ag.cv is not None:
            lines.append(f"**变异系数:** {ag.cv*100:.1f}%")
        # ---- Phase F: Share Count Audit Table (P2) --------------------------
        audit_tbl = getattr(ag, "share_count_audit_table", None)
        if callable(audit_tbl):
            tbl = audit_tbl()
            if tbl:
                lines.append("")
                lines.append(tbl)
        if ag.notes:
            lines.append("**备注:**")
            for n in ag.notes[:5]:
                lines.append(f"  • {n}")
        # ---- Phase 1.5: report math & wording self-audit -------------------
        audit = getattr(v, "math_audit", None) if v is not None else None
        if audit is not None and getattr(audit, "checks", None):
            n_flag = getattr(audit, "n_flag", 0)
            if getattr(audit, "ok", True):
                lines.append(
                    f"**🧮 数学一致性校验:** ✅ 通过（{getattr(audit, 'n_ok', 0)} 项）"
                    "（百分比方向/基准、样本口径恒等式、核心模型排除状态）"
                )
            else:
                lines.append(f"**🧮 数学一致性校验:** ⚠️ 发现 {n_flag} 项不一致")
                for c in audit.checks:
                    if getattr(c, "status", "") != "ok":
                        lines.append(f"  • [{c.status}] {c.label}: {c.detail}")
        return "\n".join(lines)

    @staticmethod
    def _risk_section(rr: Any, profile: Optional[CompanyProfile] = None) -> str:
        if rr is None:
            return "N/A"
        # The discount-rate risk flag is named "WACC Risk" at the model layer.
        # For a cost-of-equity caliber (banks/insurers/FinTech) there is no WACC,
        # so rendering "WACC Risk" next to a ke-valued report is a caliber leak.
        # Re-label at the display layer from the engine's caliber contract.
        contract = build_caliber_contract(profile)
        cost_of_equity = contract.discount is DiscountCaliber.COST_OF_EQUITY
        lines = [
            f"**总体风险等级:** {rr.overall_severity}",
            f"**总体评分（100 = 最安全）：** {rr.overall_score}/100",
        ]
        # ---- Severity floor transparency (Phase 1.4) -----------------------
        floor = getattr(rr, "severity_floor", "None")
        by_score = getattr(rr, "overall_severity_by_score", "")
        if floor and floor != "None" and by_score and by_score != rr.overall_severity:
            lines.append(
                f"  _⚠️ 风险下限：存在「{floor}」级信号 → 总体等级不低于 {floor}"
                f"（仅按总分本应为 {by_score}）。总分不得掩盖单项风险。_"
            )
        counts = rr.summary_counts()
        lines.append("**计数:** " + " | ".join(f"{k}={v}" for k, v in counts.items() if v))
        # ---- P0-2: Split Fundamental Risk Score vs Data Confidence Score ----
        fr_score = getattr(rr, "fundamental_risk_score", None)
        dc_score = getattr(rr, "data_confidence_score", None)
        fr_assess = getattr(rr, "fundamental_assessment", "")
        dc_assess = getattr(rr, "data_confidence_assessment", "")
        if fr_score is not None and dc_score is not None:
            _assess_icon = {
                "PASS": "✅", "WARNING": "🟡", "FAIL": "🔴",
                "N/A": "⚪", "UNKNOWN": "❓",
            }
            lines.append("")
            lines.append("**📊 风险引擎拆分评分：**")
            lines.append(
                f"  • **基本面风险评分 (Fundamental Risk):** {fr_score}/100"
                f"  {_assess_icon.get(fr_assess, '•')} `{fr_assess}`"
            )
            lines.append(
                f"  • **数据置信度评分 (Data Confidence):** {dc_score}/100"
                f"  {_assess_icon.get(dc_assess, '•')} `{dc_assess}`"
            )
            lines.append(
                "  _基本面风险＝业务/财务/估值风险；数据置信度＝数据来源/溯源/完整性。"
                "N/A 与 UNKNOWN 不得转换为 PASS 或满分。_"
            )
        # ---- Per-dimension assessment table (PASS/WARNING/FAIL/N/A/UNKNOWN) ----
        dim_assess = getattr(rr, "dimension_assessments", None)
        if dim_assess:
            lines.append("")
            lines.append("**🔍 维度评估明细：**")
            _assess_icon_dim = {
                "PASS": "✅", "WARNING": "🟡", "FAIL": "🔴",
                "N/A": "⚪", "UNKNOWN": "❓",
            }
            for dim_name, assess in dim_assess.items():
                label = dim_name
                if cost_of_equity and label == "WACC Risk":
                    label = "Cost of Equity Risk"
                icon = _assess_icon_dim.get(assess, "•")
                lines.append(f"  {icon} `{assess}` **{label}**")
        # ---- Category split: business/financial vs valuation uncertainty ----
        if hasattr(rr, "counts_by_category"):
            cats = rr.counts_by_category()
            for cat_name in ("Business/Financial Risk", "Valuation Uncertainty"):
                bucket = cats.get(cat_name) or {}
                if not any(bucket.values()):
                    continue
                detail = " · ".join(f"{k}={v}" for k, v in bucket.items() if v)
                label = "🏭 业务/财务风险" if cat_name == "Business/Financial Risk" else "📐 估值不确定性"
                lines.append(f"**{label}:** {detail}")
        if rr.flags:
            lines.append("")
            lines.append("**关键风险信号:**")
            for f in rr.flags[:8]:
                sev = f.severity
                icon = {
                    "Critical": "🔴", "High": "🟠", "Medium": "🟡", "Low": "🟢", "None": "✅"
                }.get(sev, "•")
                label = f.risk_type
                if cost_of_equity and label == "WACC Risk":
                    label = "Cost of Equity Risk（权益成本/β）"
                lines.append(f"{icon} **[{sev}] {label}:** {f.evidence}")
                if f.rule:
                    lines.append(f"    _规则: {f.rule}_")
        return "\n".join(lines)

    @staticmethod
    def _provenance_banner(data: FinancialData) -> str:
        if data.source == DataSource.YAHOO_FINANCE and not any(
            n.startswith("yahoo_fallback_synthetic:") for n in data.quality.restatement_notes
        ):
            return ""
        lines = ["🚨 **数据溯源警告（请优先阅读）**"]
        if data.source == DataSource.SYNTHETIC:
            lines.append(
                "- 当前为 **SYNTHETIC 演示数据**，财报/价格/FCF 均非 live 市场数据。"
            )
        if any(n.startswith("yahoo_fallback_synthetic:") for n in data.quality.restatement_notes):
            lines.append(
                "- Yahoo Finance 拉取失败后启用了 **演示回退**（仅当环境变量允许时）。"
            )
        for n in data.notes[:4]:
            if "SYNTHETIC" in n or "Yahoo" in n or "演示" in n:
                lines.append(f"- {n}")
        lines.append("_以下估值数字可能不能代表该证券的真实市场状态。_")
        return "\n".join(lines)

    @staticmethod
    def _data_section(data: FinancialData, monte_carlo: Any = None) -> str:
        q = data.quality
        src = data.source.value if hasattr(data.source, "value") else str(data.source)
        rec = getattr(data, "reconciliation", None)
        _n_mm = int(getattr(q, "reconciliation_mismatches", 0) or 0)
        _usability = getattr(q, "valuation_usability_score", q.data_quality_score)
        _usable_lbl = q.usability_label() if hasattr(q, "usability_label") else "N/A"
        # The annotation explains *why* usability can sit below source quality.
        # Printing it unconditionally asserted a mismatch that may not exist.
        if _n_mm:
            _usability_note = f"  _（受对账不一致影响：{_n_mm} 项；与源数据质量分开）_"
        elif _usability < q.data_quality_score:
            _usability_note = "  _（受每股口径/EBITDA 等校验影响；与源数据质量分开）_"
        else:
            _usability_note = "  _（无对账不一致，与源数据质量一致）_"
        lines = [
            f"**数据来源:** {src}",
            f"**源数据质量评分:** {q.data_quality_score}/100  **({q.score_label()})**",
            f"**估值可用性评分:** {_usability}/100  **({_usable_lbl})**" + _usability_note,
            f"**抓取时间:** {data.fetched_at.strftime('%Y-%m-%d %H:%M UTC')}",
            f"**年度周期:** {len(data.annual_income)}年",
            f"**TTM 可用:** {'是' if data.ttm else '否'}",
        ]
        if q.missing_fields:
            lines.append(f"**缺失字段:** {', '.join(q.missing_fields)}")
        if q.restatement_notes:
            lines.append(f"**重述问题:** {len(q.restatement_notes)} 项")
        if rec is not None and getattr(rec, "checks", None):
            lines.append("")
            lines.append("**🔗 数据对账（市值/股数/EPS/PE/EV 交叉校验）:**")
            mismatches = rec.mismatches
            lines.append(
                f"  已校验 {len(rec.checks)} 项 · 一致 {rec.n_ok} · "
                f"不一致 {len(mismatches)} · 数据不足 {rec.n_na}"
            )
            for c in mismatches:
                lines.append("  " + c.render(_fmt_recon))
            if mismatches:
                lines.append(
                    "  _存在不一致项：相关倍数可能因供应商口径（年度 vs TTM、稀释股数、"
                    "重资产折旧）失真；估值以内部推算为准，或已标记为不可比。_"
                )
            # Reverse validation: fields actually corrected (deviation > 25%)
            override_log = getattr(data, "reconciliation_overrides", None)
            if override_log is not None and getattr(override_log, "records", None):
                lines.extend(override_log.to_lines(_fmt_recon))
        if data.notes:
            for n in data.notes[:3]:
                lines.append(f"  • {n}")
        _n_sims = _exact_number_or_none(getattr(monte_carlo, "n_simulations", None)) if monte_carlo is not None else None
        if _n_sims is not None and _n_sims > 0:
            lines.append("")
            mode_val = getattr(monte_carlo, "mode", "base_case")
            is_bank_mc = getattr(monte_carlo, "is_bank", False)
            if is_bank_mc:
                mode_txt = "银行 RIM（Ke 与 ROE 联合扰动）"
            else:
                mode_txt = (
                    "基期假设扰动（中心 = 确定性 DCF 基准假设）"
                    if mode_val == "base_case" else "历史分布（中心 = 历史统计）"
                )
            lines.append(
                f"**蒙特卡洛模拟（N={_n_sims}，模式 = {mode_txt}）：**"
            )
            if is_bank_mc:
                lines.append(
                    "_银行不使用普通企业 DCF 假设的 Monte Carlo（revenue CAGR / operating "
                    "margin / WACC / terminal growth 对借贷型业务无经济含义）；"
                    "改为扰动权益成本 Ke 与 ROE，通过 Bank RIM 模拟内在价值分布。_"
                )
            else:
                lines.append(
                    "_这是 DCF 假设的扰动分布，不是独立估值证据；只是把同一套 DCF 假设的"
                    "不确定性可视化。_"
                )
            seed = getattr(monte_carlo, "random_seed", None)
            n_req = getattr(monte_carlo, "n_requested", None)
            if n_req is None:
                n_req = _n_sims
            n_inv = getattr(monte_carlo, "n_invalid", None)
            n_trunc = getattr(monte_carlo, "n_truncated", None)
            meta = [f"随机种子={seed}"]
            meta.append(f"请求={n_req}")
            meta.append(f"有效={getattr(monte_carlo, 'n_valid', None)}")
            if n_inv is not None:
                meta.append(f"无效={n_inv}")
            if n_trunc is not None and n_trunc > 0:
                meta.append(f"截断(负值 floor)={n_trunc}")
            lines.append("  " + " · ".join(str(m) for m in meta))
            lines.append(f"  均值: {_fmt_share(monte_carlo.mean_value)} | 中位数: {_fmt_share(monte_carlo.median_value)} | σ: {_fmt_share(monte_carlo.std_dev)}")
            pct_line = []
            for p, v in monte_carlo.percentiles.items():
                pct_line.append(f"P{p}={_fmt_share(v)}")
            lines.append("  " + " | ".join(pct_line))
            # Parameter distributions (mean / std / business bounds).
            pdists = getattr(monte_carlo, "param_distributions", None)
            if pdists:
                lines.append("  **参数分布（均值 ± σ，可行域）：**")
                for name, d in pdists.items():
                    try:
                        lines.append(
                            f"    ‣ {name}: {float(d['mean']):.2%} ± {float(d['std']):.2%}"
                            f"  [{float(d['lower']):.2%}, {float(d['upper']):.2%}]"
                        )
                    except (TypeError, ValueError, KeyError):
                        continue
            # Bank MC sample stats for Ke/ROE audit
            if is_bank_mc:
                roe_m = getattr(monte_carlo, "bank_roe_mean", None)
                ke_m = getattr(monte_carlo, "bank_ke_mean", None)
                if roe_m is not None and ke_m is not None:
                    lines.append(
                        f"  **样本统计：** Ke μ={ke_m:.2%} / ROE μ={roe_m:.2%}"
                    )
            corr = getattr(monte_carlo, "correlation", None)
            if corr:
                lines.append(
                    f"  **驱动相关性已建模：** 因子 {', '.join(corr.get('drivers', []))}"
                )
            # Truncated-distribution transparency: requested vs realised sample.
            _transp = getattr(monte_carlo, "distribution_transparency_note", None)
            if callable(_transp):
                _t = _transp()
                if _t:
                    lines.append(f"  {_t}")
            # Deterministic reconciliation (base-case mode only: historical mode
            # is not anchored on a deterministic path, so there is nothing to
            # reconcile against).
            anchor = getattr(monte_carlo, "anchor_value", None)
            gap = getattr(monte_carlo, "reconcile_gap", None)
            if anchor is not None and mode_val == "base_case":
                if gap is not None:
                    lines.append(
                        f"  **对账：** 零扰动锚点 {_fmt_share(anchor)} vs 确定性 DCF "
                        f"{_fmt_share(getattr(monte_carlo, 'dcf_anchor', None))}（差 {gap:+.1%}）"
                    )
                else:
                    lines.append(f"  **对账：** 零扰动锚点 {_fmt_share(anchor)}（未提供 DCF 基准）")
            # T18-A07: the probability statements below are measured against
            # ``current_price``. If its basis is not QUALIFIED, say so on the
            # block so a reader cannot take the probability as verified.
            _mc_qual = getattr(monte_carlo, "qualification", None)
            _mc_qmark = ""
            if _mc_qual == "unverifiable":
                _mc_qmark = "  ⚠️（价格基准未核实：概率仅供参考）"
            elif _mc_qual == "blocked":
                _mc_qmark = "  ⚠️（价格基准异常：概率不可用）"
            # ---- P0-1: Bank-specific probability statements ----
            if is_bank_mc:
                p_above = getattr(monte_carlo, "prob_above_price", None)
                p_over_20 = getattr(monte_carlo, "prob_overvalued_20", None)
                p_under_20 = getattr(monte_carlo, "prob_undervalued_20", None)
                p_below_book = getattr(monte_carlo, "prob_below_book", None)
                p_roe_below_ke = getattr(monte_carlo, "prob_roe_below_ke", None)
                bvps_mc = getattr(monte_carlo, "book_value_per_share", None)
                if p_above is not None:
                    lines.append("")
                    lines.append("**🎲 银行概率结论（Bank RIM 模拟分布）：**")
                    price_mc = getattr(monte_carlo, "current_price", None)
                    price_txt = f"${price_mc:.2f}" if price_mc else "当前价"
                    lines.append(
                        f"  • P(内在价值 > 市场价 {price_txt}) = **{p_above:.1%}**{_mc_qmark}"
                    )
                    if p_over_20 is not None:
                        lines.append(f"  • P(高估 > 20%) = **{p_over_20:.1%}**{_mc_qmark}")
                    if p_under_20 is not None:
                        lines.append(f"  • P(低估 > 20%) = **{p_under_20:.1%}**{_mc_qmark}")
                    if p_below_book is not None and bvps_mc is not None:
                        lines.append(
                            f"  • P(内在价值 < 每股账面价值 {_fmt_share(bvps_mc)}) = **{p_below_book:.1%}**"
                        )
                    if p_roe_below_ke is not None:
                        lines.append(
                            f"  • P(ROE < Ke) = **{p_roe_below_ke:.1%}**"
                        )
                    # Raw-vs-adjusted CAPM Ke audit line (bank only).
                    lines.extend(bank_ke_note_lines(monte_carlo))
            else:
                p_above = getattr(monte_carlo, "prob_above_price", None)
                p_over = getattr(monte_carlo, "prob_overvalued_30", None)
                p_zero = getattr(monte_carlo, "prob_equity_zero", None)
                if p_above is not None:
                    lines.append("")
                    lines.append("**🎲 概率结论（模拟分布）：**")
                    price_mc = getattr(monte_carlo, "current_price", None)
                    price_txt = f"${price_mc:.2f}" if price_mc else "当前价"
                    verdict_txt = "高估概率高" if p_above < 0.05 else ("偏贵" if p_above < 0.25 else "接近均衡")
                    lines.append(
                        f"  • P(内在价值 > {price_txt}) = **{p_above:.1%}** → {verdict_txt}{_mc_qmark}"
                    )
                    if p_over is not None:
                        lines.append(f"  • P(高估 > 30%) = **{p_over:.1%}**{_mc_qmark}")
                    if p_zero is not None and p_zero > 0:
                        lines.append(
                            f"  • 模拟下的 Equity Value Wipeout Probability = **{p_zero:.1%}**"
                            f"（负股权价值已 floor 到 0；非实际破产概率）"
                        )
        elif monte_carlo is not None and _n_sims == 0 and getattr(monte_carlo, "is_bank", False):
            # P0-1: Bank MC not implementable → explicit N/A message
            lines.append("")
            lines.append("**蒙特卡洛模拟：** Monte Carlo: Not Applicable — Financial Institution")
            for n in monte_carlo.notes[:3]:
                lines.append(f"  • {n}")
        elif monte_carlo is not None and _n_sims == 0:
            # T18-A07/T18-A08: a refused simulation must state why it is absent,
            # not fall silent — silence reads as "no simulation needed" when the
            # truth is "simulation withheld". Keyed on the structured
            # ``refusal_reason`` (machine-readable) OR the presence of notes, so
            # a future refusal with an empty note list still cannot fall silent.
            _notes = getattr(monte_carlo, "notes", None) or []
            _reason = getattr(monte_carlo, "refusal_reason", None)
            if _reason is not None or _notes:
                lines.append("")
                lines.append("**蒙特卡洛模拟：** 已撤下")
                if _reason is not None:
                    lines.append(f"  • 撤下原因代码：`{_reason}`")
                for n in _notes[:3]:
                    lines.append(f"  • {n}")
        lines.append("")
        lines.append("_免责声明：本报告仅用于信息与教育目的，不构成投资建议。请自行进行尽职调查。历史表现并不代表未来结果。_")
        return "\n".join(lines)


__all__ = ["DashboardReport", "ValuationReportBuilder"]
