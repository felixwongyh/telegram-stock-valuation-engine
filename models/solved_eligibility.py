"""SOLVED eligibility gate for the reverse DCF.

A `SOLVED` status is a promise: "this implied growth is a real number, obtained
from a converged root of the model the report describes, on valid inputs". Each
clause of that promise is a separate way to be wrong, and this module checks them
all in one place so the promise is enforced rather than assumed.

The gate is deliberately *additive*: it never upgrades a status, only demotes it.
Callers run the solver as before and then ask "is this really SOLVED?".

Conditions (all must hold):

 1. price and share count are finite and positive
 2. target EV, WACC and terminal growth are finite
 3. the projection inputs that actually drive the solve are usable
 4. the model is applicable to this business type
 5. no data-quality warning blocks the solve
 6. the solver reports convergence
 7. the root is independently recomputed and matches
 8. price residual <= price_residual_tol
 9. reported EV, CAGR and value per share are finite
10. the growth band and the chosen root are explicitly recorded
11. the financial statements are not stale relative to the valuation date
12. the share count used is consistent with the market capitalisation
13. the equity→EV bridge did not assume an unverified net debt
14. the TTM was summed from four quarterly statements (not an annual fallback,
    and no consumed field summed over fewer than four quarters)
15. the four-quarter window passes the TTM integrity checks (no duplicate,
    missing or short quarters; no cumulative-YTD rows passed off as quarters)

Clauses 11-15 are *data-authenticity* conditions. A converged root of the right
model on a three-year-old income statement, on a share count the market is not
pricing, on a bridge that assumed a zero net debt, or on an annual statement
relabelled "TTM", answers the wrong question: it produces a confident implied
growth for a company that no longer exists, or for a year that is not the last
twelve months. When the evidence a clause needs is absent (no quote instant, no
market cap, no quarterly rows) the clause is recorded as ``unverified`` instead
of being silently passed - absence is visible, never invented.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Callable, Optional

from config import GrowthBandVerdict
from data.ttm_integrity import (
    PRODUCTION_TTM_FIELDS,
    TTM_PROVENANCE_ANNUAL_FALLBACK,
    TTM_PROVENANCE_QUARTERLY_SUM,
)

#: Clauses that establish the *authenticity of the data* a solve rests on, as
#: opposed to the arithmetic of the solve. Serialized records must carry all of
#: them before a downstream gate may trust a SOLVED claim (T358 / B3, T360).
AUTHENTICITY_CLAUSES: tuple[str, ...] = (
    "financial_period_fresh",
    "share_caliber_consistent",
    "ev_bridge_verified",
    "trusted_acquisition",
    "ttm_construction_genuine",
    "ttm_window_integrity",
    "share_count_value_verified",
)


@dataclass
class EligibilityResult:
    """Outcome of the eligibility gate.

    ``ok`` is True only when every condition passed. ``failed`` lists the
    conditions that did not, so a demotion is never silent: the caller can put
    the reason in the report instead of degrading the status anonymously.
    """

    ok: bool
    failed: list[str] = field(default_factory=list)
    checks: dict[str, bool] = field(default_factory=dict)
    #: Clauses that could not be evaluated because the evidence they need is
    #: absent. They do not fail the gate, but they are never reported as passed.
    unverified: list[str] = field(default_factory=list)

    def note(self) -> Optional[str]:
        if self.ok:
            return None
        return "SOLVED 资格门禁未通过：" + "；".join(self.failed)


def _finite(x: Any) -> bool:
    return isinstance(x, (int, float)) and math.isfinite(x)


#: The growth-band verdicts that can only be produced when a root was actually
#: found and its growth graded. ``NO_ROOT_IN_EXPANDED_RANGE`` (no root at all)
#: and ``NEGATIVE_BASE_FCF_NO_VALID_ROOT`` (premise fails) are deliberately
#: excluded: they mean *no* root exists, so a record carrying them cannot be the
#: record of a solve.
_SOLVING_VERDICTS = frozenset({
    GrowthBandVerdict.WITHIN_BASE_BAND.value,
    GrowthBandVerdict.OUTSIDE_BASE_BAND.value,
    GrowthBandVerdict.EXTREME_GROWTH.value,
    GrowthBandVerdict.DATA_QUALITY_WARNING.value,
})


def _is_solving_verdict(verdict: Any) -> bool:
    """True only for a verdict that implies a root was found.

    Clause 10 previously accepted *any* non-None verdict (T16-05), so a record
    whose verdict said "no root in range" could still pass the "root recorded"
    clause. Membership in the solving set is the honest test.
    """
    return isinstance(verdict, str) and verdict in _SOLVING_VERDICTS



#: Hard upper bound on how old the newest financial period may be, in calendar
#: days, before a reverse-DCF SOLVED is withdrawn (T357). A US domestic filer
#: with a TTM built from quarterly reports is 0-120 days past its period end; a
#: 400-day-old period end means at least one full reporting cycle was missed
#: (delinquent filer, dead cache, or a fallback annual masquerading as TTM).
MAX_FINANCIAL_AGE_DAYS = 400

#: Tolerance for ``price × shares_used`` versus the market capitalisation the
#: quote represents. Mirrors the reconciliation share-count tolerance.
SHARE_CALIBER_TOL = 0.25

_ISO_DATE = re.compile(r"(\d{4}-\d{2}-\d{2})")


def _as_date(value: Any) -> Optional[date]:
    """Parse a period end / quote instant into a date, or ``None``.

    Accepts ``date``/``datetime`` and the string forms this repo produces:
    ISO dates, ``"TTM"`` (undated) and ``"TTM(approx from 2023-09-30)"`` (the
    provider's annual fallback, whose real period is the embedded date).
    """
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        match = _ISO_DATE.search(value)
        if match:
            try:
                return date.fromisoformat(match.group(1))
            except ValueError:
                return None
    return None


def latest_financial_period_end(data: Any) -> Optional[date]:
    """Newest dated financial period the model actually consumes.

    ``ttm.period_end`` is ``"TTM"`` when the provider summed quarters, so the
    dated evidence lives in the quarterly/annual statements. The fallback TTM
    (``"TTM(approx from <date>)"``) embeds its true period. Taking the maximum
    across all of them answers "how fresh is the newest number in this model".
    """
    candidates: list[Any] = []
    for holder, attr in (
        (getattr(data, "ttm", None), "period_end"),
        (getattr(data, "annual_income", None), "period_end"),
        (getattr(data, "quarterly_income", None), "period_end"),
    ):
        if holder is None:
            continue
        if isinstance(holder, (list, tuple)):
            candidates.extend(getattr(item, attr, None) for item in holder[:2])
        else:
            candidates.append(getattr(holder, attr, None))
    dates = [d for d in (_as_date(c) for c in candidates) if d is not None]
    return max(dates) if dates else None


def _financial_period_fresh(
    valuation_date: Any,
    latest_period_end: Any,
    *,
    max_age_days: int,
) -> tuple[bool, Optional[str], Optional[int]]:
    """Clause 11. Returns ``(ok, unverified_reason, age_days)``."""
    ref = _as_date(valuation_date)
    period = _as_date(latest_period_end)
    if ref is None:
        return True, "financial_period_fresh:no_valuation_date", None
    if period is None:
        return True, "financial_period_fresh:no_dated_period", None
    age = (ref - period).days
    if age < 0:
        # Financial statements dated after the quote are look-ahead, not
        # freshness: the model would be valuing a future period at today's price.
        return False, None, age
    return age <= max_age_days, None, age


def _ttm_construction_ok(
    provenance: Optional[dict],
) -> tuple[bool, Optional[str]]:
    """Clause 14. Returns ``(ok, unverified_reason)``.

    The construction is proven by *arithmetic*, not by a label (T360 / F-1):

    * annual evidence (an ``approx`` label, the annual derivation method, an
      ``ESTIMATED`` origin on a consumed field) is a refusal, whatever the
      ``period_end`` string now says;
    * four-quarter construction needs ``verified_against_quarters is True`` -
      the figure was recomputed from the quarterly source rows and matched.
      ``False``, ``None``, a missing key or a malformed value all refuse: the
      claim "this is a four-quarter sum" without the sum is just a claim;
    * an unknown construction is refused, full stop (T362 / F-4). There is no
      caller flag that can turn "nothing says how this figure was built" into
      evidence: a demo record is capped at APPROXIMATE by the model, and a
      production record must prove its arithmetic.
    """
    if not provenance:
        # T364 / D: "not evaluated" used to pass. Omitting the evidence then
        # produced a SOLVED with the clause merely *disclosed* - a fail-open
        # default in a public function. A production call site always supplies
        # the record, so an absent one means the check did not run, and an
        # unrun check is a refusal.
        return False, None
    kind = provenance.get("kind")
    if kind == TTM_PROVENANCE_ANNUAL_FALLBACK:
        return False, None
    if kind == TTM_PROVENANCE_QUARTERLY_SUM:
        if provenance.get("verified_against_quarters") is not True:
            # A serialized record can claim the kind without the arithmetic.
            return False, None
        imputed = [
            name for name in (provenance.get("imputed_fields") or [])
            if name in PRODUCTION_TTM_FIELDS
        ]
        if imputed:
            # A partial sum: the "year" covers fewer than twelve months.
            return False, None
        return True, None
    return False, None


def _ttm_window_ok(integrity: Optional[dict]) -> tuple[bool, Optional[str]]:
    """Clause 15. Returns ``(ok, unverified_reason)``.

    With no quarterly rows there is no window to audit; clause 14 then carries
    the decision. A window that omits a newer *usable* quarter is a refusal
    (T360 / F-3): the model would price a stale trailing year at today's quote.

    Two neighbouring cases must not be confused (T362 / F-3):

    * a newer row with **no consumed value at all** is unavailable data. It is
      disclosed (``unavailable_quarters``) and does not block, because there is
      no statement to sum;
    * a newer row that **carries consumed values** but whose period type cannot
      be read as a quarter is an ambiguous statement. Whether the window is
      current cannot be established, so it refuses
      (``ambiguous_period_rows``); it is not downgraded to a warning.
    """
    if not integrity:
        # T364 / D: an absent window audit is a refusal, not a disclosure.
        return False, None
    if not integrity.get("quarters_available"):
        # A TTM with no quarterly rows cannot be shown to be four quarters. The
        # construction clause would refuse it as well; failing here too keeps
        # each clause honest on its own (T364 / A + D).
        return False, None
    if not integrity.get("usable"):
        return False, None
    if integrity.get("ambiguous_period_rows"):
        # A newer row carries consumed values but its period type cannot be read
        # as a quarter, so "is this window current?" has no safe answer
        # (T362 / F-3). Fail closed; the alternative is pricing a stale year.
        return False, None
    if integrity.get("omitted_quarters"):
        return False, None
    if integrity.get("lags_latest_quarter"):
        return True, "ttm_window_integrity:newer_quarter_unusable"
    return True, None


def _share_count_value_ok(audit: Optional[dict]) -> tuple[bool, Optional[str]]:
    """Clause 16. Returns ``(ok, unverified_reason)``.

    The consumed share count must equal a source statement's count (T360 / F-2).
    ``None`` (nothing authoritative to compare with) and ``False`` both refuse:
    an unverifiable denominator is exactly what a substitution attack needs.

    An absent audit is a refusal (T364 / D). It used to be disclosed as
    ``not_evaluated`` and passed, so omitting the argument produced a solve with
    an unverified denominator - exactly the parameter a substitution attack
    needs.
    """
    if not audit:
        return False, None
    return (True, None) if audit.get("verified") is True else (False, None)


def _trusted_acquisition_ok(acquisition: Any) -> bool:
    """Clause 17. Production authority comes from acquisition, not a label.

    ``acquisition`` is the record the provider boundary registered for the
    object the model was handed (T364 / F-4). Only a ``provider`` record passes:
    synthetic fixtures, caller-built records, copies and relabelled data are all
    ``unknown`` to the registry and therefore cannot authorise a production
    solve. A missing argument is a refusal - there is no default that means
    "assume production".
    """
    from data.acquisition import is_production_acquisition

    return is_production_acquisition(acquisition)


def _share_caliber_consistent(
    price: Any,
    shares: Any,
    market_cap: Any,
    *,
    tol: float,
) -> tuple[bool, Optional[str], Optional[float]]:
    """Clause 12. Returns ``(ok, unverified_reason, relative_deviation)``."""
    if not (_finite(price) and price > 0 and _finite(shares) and shares > 0):
        return True, "share_caliber_consistent:price_or_shares_unusable", None
    if not (_finite(market_cap) and market_cap > 0):
        return True, "share_caliber_consistent:no_market_cap", None
    implied = price * shares
    if not _finite(implied):
        return False, None, None
    deviation = abs(implied - market_cap) / market_cap
    return _finite(deviation) and deviation <= tol, None, deviation


def check_solved_eligibility(
    *,
    price: Any,
    shares: Any,
    target_ev: Any,
    wacc: Any,
    terminal_growth: Any,
    solver_meta: dict,
    implied_revenue_cagr: Any,
    value_per_share: Any,
    growth_band_verdict: Any,
    projection_inputs_ok: bool = True,
    model_applicable: bool = True,
    data_quality_blocking: bool = False,
    price_residual_tol: float = 1e-4,
    recompute_ev: Optional[Callable[[float], float]] = None,
    valuation_date: Any = None,
    latest_period_end: Any = None,
    max_financial_age_days: int = MAX_FINANCIAL_AGE_DAYS,
    market_cap: Any = None,
    share_caliber_tol: float = SHARE_CALIBER_TOL,
    bridge_verified: bool = True,
    ttm_provenance: Optional[dict] = None,
    ttm_integrity: Optional[dict] = None,
    share_count_audit: Optional[dict] = None,
    acquisition: Any = None,
) -> EligibilityResult:
    """Evaluate the ten SOLVED conditions.

    ``recompute_ev`` is called with the solved growth to obtain an *independent*
    EV. Passing it makes condition 7 a real check; omitting it marks condition 7
    as unverified, which fails the gate - an unverified promise is not a kept one.
    """
    meta = solver_meta or {}
    checks: dict[str, bool] = {}
    failed: list[str] = []

    checks["finite_price_and_shares"] = (
        _finite(price) and price > 0 and _finite(shares) and shares > 0
    )
    checks["finite_target_wacc_tg"] = (
        _finite(target_ev) and _finite(wacc) and _finite(terminal_growth)
    )
    checks["projection_inputs_ok"] = bool(projection_inputs_ok)
    checks["model_applicable"] = bool(model_applicable)
    checks["no_blocking_data_quality"] = not bool(data_quality_blocking)
    # A recorded ``True`` only: ``bool("false")`` is True, so a string verdict
    # would otherwise satisfy a clause whose whole purpose is to prove it.
    checks["solver_converged"] = meta.get("converged") is True
    checks["residual_within_tolerance"] = (
        _finite(meta.get("relative_residual"))
        and meta["relative_residual"] <= price_residual_tol
    )
    checks["outputs_finite"] = (
        _finite(target_ev) and _finite(implied_revenue_cagr) and _finite(value_per_share)
    )
    checks["band_and_root_recorded"] = (
        _is_solving_verdict(growth_band_verdict)
        and bool(meta.get("search_bounds"))
        and meta.get("solver_method") is not None
    )

    # Condition 7: an independent recomputation of the root.
    if recompute_ev is None or not _finite(implied_revenue_cagr):
        checks["root_independently_recomputed"] = False
    else:
        try:
            recomputed = recompute_ev(float(implied_revenue_cagr))
            if not _finite(recomputed) or not _finite(target_ev) or target_ev == 0:
                checks["root_independently_recomputed"] = False
            else:
                rel = abs(recomputed - target_ev) / abs(target_ev)
                checks["root_independently_recomputed"] = (
                    _finite(rel) and rel <= price_residual_tol
                )
        except Exception:  # noqa: BLE001 - any failure to recompute is a failure to verify
            checks["root_independently_recomputed"] = False

    # Condition 11/12: data authenticity (T357).
    fresh_ok, fresh_unverified, age_days = _financial_period_fresh(
        valuation_date, latest_period_end, max_age_days=max_financial_age_days
    )
    caliber_ok, caliber_unverified, caliber_dev = _share_caliber_consistent(
        price, shares, market_cap, tol=share_caliber_tol
    )
    checks["financial_period_fresh"] = fresh_ok
    checks["share_caliber_consistent"] = caliber_ok
    # Condition 13: when debt/cash are absent the bridge silently uses a zero
    # net debt; the target EV is then an assumption, not an observation.
    checks["ev_bridge_verified"] = bool(bridge_verified)
    # Condition 14/15: what the TTM figure actually is, and whether its window
    # is a real four-quarter run (T358 / B1 + B2).
    ttm_ok, ttm_unverified = _ttm_construction_ok(ttm_provenance)
    window_ok, window_unverified = _ttm_window_ok(ttm_integrity)
    # Condition 16: the denominator the model divides by must be the count a
    # source statement reports, not merely one the market cap tolerates
    # (T360 / F-2).
    shares_ok, shares_unverified = _share_count_value_ok(share_count_audit)
    # Condition 17: the record was acquired through a production provider
    # (T364 / F-4). A label cannot answer this question, so it is not asked.
    checks["trusted_acquisition"] = _trusted_acquisition_ok(acquisition)
    checks["ttm_construction_genuine"] = ttm_ok
    checks["ttm_window_integrity"] = window_ok
    checks["share_count_value_verified"] = shares_ok
    unverified: list[str] = []
    if ttm_unverified:
        unverified.append(ttm_unverified)
    if window_unverified:
        unverified.append(window_unverified)
    if shares_unverified:
        unverified.append(shares_unverified)
    if fresh_unverified:
        unverified.append(fresh_unverified)
    if caliber_unverified:
        unverified.append(caliber_unverified)

    labels = {
        "financial_period_fresh": (
            "11 财务数据过旧或日期在未来（"
            f"期间末={latest_period_end}, 估值日={valuation_date}, 年龄={age_days}天, "
            f"上限={max_financial_age_days}天）"
        ),
        "share_caliber_consistent": (
            "12 所用股数与市值不一致（"
            f"价格×股数={None if not (_finite(price) and _finite(shares)) else price * shares}, "
            f"市值={market_cap}, 偏差={caliber_dev}）"
        ),
        "ev_bridge_verified": "13 企业价值桥接的净债务未验证（债务/现金缺失，按 0 处理）",
        "trusted_acquisition": (
            "17 数据来源未经可信获取边界登记（非生产数据源 / 副本 / 重标 / 调用方自建，"
            f"acquisition={None if acquisition is None else getattr(acquisition, 'kind', acquisition)}）"
        ),
        "ttm_construction_genuine": (
            "14 TTM 非四季度求和（年度回退或含缺失季度），不能作为十二个月口径"
            f"（provenance={None if not ttm_provenance else ttm_provenance.get('kind')}, "
            f"imputed={None if not ttm_provenance else ttm_provenance.get('imputed_fields')}）"
        ),
        "ttm_window_integrity": (
            "15 四季度窗口未通过完整性校验（"
            f"{None if not ttm_integrity else ttm_integrity.get('blocking_codes')}）"
        ),
        "share_count_value_verified": (
            "16 所用股数未与来源报表核对一致（"
            f"consumed={None if not share_count_audit else share_count_audit.get('consumed')}, "
            "偏差="
            f"{None if not share_count_audit else share_count_audit.get('max_relative_deviation')}, "
            "来源="
            f"{None if not share_count_audit else share_count_audit.get('authoritative_sources')}）"
        ),
        "finite_price_and_shares": "1 价格/股数非有限正数",
        "finite_target_wacc_tg": "2 目标EV/WACC/终值增长非有限",
        "projection_inputs_ok": "3 投影输入不可用",
        "model_applicable": "4 模型不适用于该业务类型",
        "no_blocking_data_quality": "5 存在阻断求解的数据质量告警",
        "solver_converged": "6 求解器未收敛",
        "root_independently_recomputed": "7 根未能独立复核",
        "residual_within_tolerance": "8 残差超出容差",
        "outputs_finite": "9 输出含非有限数值",
        "band_and_root_recorded": "10 增长区间/根未明确记录",
    }
    for key, ok in checks.items():
        if not ok:
            failed.append(labels.get(key, key))

    return EligibilityResult(
        ok=not failed, failed=failed, checks=checks, unverified=unverified
    )
