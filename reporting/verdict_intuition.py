"""
reporting/verdict_intuition.py — Plain-language intuitive labels for the
valuation report.

Turns raw percentages (CAGR, spreads vs price, scenario ranges, DCF success
rate) into concise Chinese qualitative labels (高速增长 / 明显高估 / 增长放缓
/ 低估但模型矛盾等) so Telegram readers don't need to scan the numbers.

Pure functions; all verdict objects live in data/models.py (GrowthVerdictCard,
ValuationVerdictCard) and are attached to CompanyProfile in the pipeline.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from config import get_logger
from data.models import GrowthVerdictCard, ValuationVerdictCard
from reporting.math_audit import (
    audit_report_math,
    pct_vs,
    phrase_vs,
    valuation_band,
    valuation_emoji,
)

log = get_logger("reporting.verdict_intuition")


# ---------- Growth: revenue / FCF CAGR buckets ----------

def _rev_cagr_label(cagr: Optional[float]) -> str:
    if cagr is None:
        return "数据缺失"
    r = float(cagr)
    if r >= 0.40:
        return "爆发式增长 (>40%)"
    if r >= 0.25:
        return "高速增长 (25%~40%)"
    if r >= 0.15:
        return "稳健增长 (15%~25%)"
    if r >= 0.05:
        return "温和增长 (5%~15%)"
    if r >= 0.00:
        return "低速增长 (0%~5%)"
    if r >= -0.10:
        return "轻微负增长 (-10%~0%)"
    return "明显负增长 (<-10%)"


def _fcf_cagr_label(cagr: Optional[float]) -> str:
    if cagr is None:
        return "数据缺失"
    r = float(cagr)
    if r >= 0.30:
        return "现金流高速增长 (>30%)"
    if r >= 0.10:
        return "现金流稳健增长 (10%~30%)"
    if r >= 0.00:
        return "现金流温和改善 (0%~10%)"
    if r >= -0.15:
        return "现金流小幅恶化 (-15%~0%)"
    return "现金流明显恶化 (<-15%)"


def _change_label(delta_pp: Optional[float]) -> str:
    """delta_pp = forecast - historical or implied - base, in proportion units (not pp)."""
    if delta_pp is None:
        return "数据不足"
    d = float(delta_pp)
    # Treat as "pp" for CAGR values, 1 unit = 100pp
    d_pp = d * 100.0
    if d_pp >= 10:
        return f"明显提升 (+{d_pp:+.1f}pp)"
    if d_pp >= 3:
        return f"小幅提升 (+{d_pp:+.1f}pp)"
    if d_pp > -3:
        return f"基本持平 ({d_pp:+.1f}pp)"
    if d_pp > -10:
        return f"小幅下滑 ({d_pp:+.1f}pp)"
    return f"明显放缓 ({d_pp:+.1f}pp)"


def build_growth_verdict(gap: Any) -> GrowthVerdictCard:
    """Build GrowthVerdictCard from ExpectationGap output."""
    v = GrowthVerdictCard()
    if gap is None:
        v.overall_growth_summary = "增长数据缺失，无法判断"
        return v

    hist_rev = getattr(gap, "historical_revenue_cagr", None)
    base_rev = getattr(gap, "base_forecast_revenue_cagr", None)
    impl_rev = getattr(gap, "implied_revenue_cagr", None)
    hist_fcf = getattr(gap, "historical_fcf_cagr", None)

    v.historical_revenue_label = _rev_cagr_label(hist_rev)
    if hist_rev is not None:
        v.historical_revenue_detail = (
            f"{v.historical_revenue_label}（{hist_rev*100:.1f}% 历史营收 CAGR）"
        )
    v.forecast_revenue_label = _rev_cagr_label(base_rev)
    v.implied_revenue_label = _rev_cagr_label(impl_rev)
    v.historical_fcf_label = _fcf_cagr_label(hist_fcf)

    # Forecast vs History (the user's "增长/高速增长/明显放缓/放缓/负增长" requirement)
    if base_rev is not None and hist_rev is not None:
        delta = base_rev - hist_rev
        v.forecast_vs_history_label = _change_label(delta)
        if delta is not None:
            d_pp = float(delta) * 100.0
            # Build intuitive summary sentence (key requirement!)
            if base_rev >= 0.25 and d_pp < -5:
                detail = (
                    f"仍属「高速增长」，但预测 CAGR {base_rev*100:.1f}% "
                    f"较历史 {hist_rev*100:.1f}% 有**明显放缓**（{d_pp:+.1f}pp）"
                )
            elif base_rev >= 0.15 and d_pp < -5:
                detail = (
                    f"「稳健增长」区间，预测 CAGR {base_rev*100:.1f}% "
                    f"较历史 {hist_rev*100:.1f}% **有所放缓**（{d_pp:+.1f}pp）"
                )
            elif base_rev >= 0 and d_pp <= -10:
                detail = (
                    f"增长**明显放缓**：历史 {hist_rev*100:.1f}% → "
                    f"预测 {base_rev*100:.1f}%（{d_pp:+.1f}pp）"
                )
            elif base_rev < 0 and hist_rev >= 0:
                detail = (
                    f"「负增长」：历史正增长 {hist_rev*100:.1f}% → "
                    f"预测转负 {base_rev*100:.1f}%"
                )
            elif base_rev < 0 and hist_rev < 0:
                detail = (
                    f"「持续负增长」：历史 {hist_rev*100:.1f}% → "
                    f"预测 {base_rev*100:.1f}%"
                )
            else:
                detail = (
                    f"{v.forecast_revenue_label}（{base_rev*100:.1f}%），"
                    f"vs 历史 {hist_rev*100:.1f}%（{d_pp:+.1f}pp）"
                )
            v.forecast_vs_history_detail = detail

    if impl_rev is not None and hist_rev is not None:
        v.implied_vs_history_label = _change_label(impl_rev - hist_rev)
    if impl_rev is not None and base_rev is not None:
        v.implied_vs_forecast_label = _change_label(impl_rev - base_rev)

    # Overall headline
    overall_parts = []
    if hist_rev is not None:
        # Keep the headline bucket identical to the bullet's `_rev_cagr_label`
        # band, otherwise the header ("高速增长") contradicts the bullet
        # ("爆发式增长 (>40%)") for the same historical CAGR.
        if hist_rev >= 0.40:
            overall_parts.append("历史表现属于**爆发式增长**")
            v.overall_growth_emoji = "🚀"
        elif hist_rev >= 0.25:
            overall_parts.append("历史表现属于**高速增长**")
            v.overall_growth_emoji = "🚀"
        elif hist_rev >= 0.15:
            overall_parts.append("历史表现**稳健增长**")
            v.overall_growth_emoji = "📈"
        elif hist_rev >= 0.05:
            overall_parts.append("历史表现**温和增长**")
            v.overall_growth_emoji = "📊"
        elif hist_rev >= 0:
            overall_parts.append("历史表现**低速增长**")
            v.overall_growth_emoji = "📊"
        else:
            overall_parts.append("历史增长承压")
            v.overall_growth_emoji = "📉"
    if base_rev is not None and hist_rev is not None:
        d_pp = (base_rev - hist_rev) * 100.0
        if d_pp <= -10:
            overall_parts.append("预测增速**明显放缓**")
            v.overall_growth_emoji = "🟡"
        elif d_pp <= -3:
            overall_parts.append("预测增速**小幅放缓**")
        elif d_pp >= 10:
            overall_parts.append("预测增速提升明显")
            v.overall_growth_emoji = "🟢"
    if overall_parts:
        v.overall_growth_summary = "；".join(overall_parts)
    else:
        v.overall_growth_summary = "增长数据不足，无法判断"
    return v


# ---------- Valuation labels ----------

def _vs_median_label(price: Optional[float], median: Optional[float]) -> tuple[str, str, str, str]:
    """Return (short_label, median_vs_price_sentence, headline_label_candidate, spread_only).

    - short_label: e.g. "**高估**" (for bullet list)
    - median_vs_price_sentence: self-contained Chinese sentence used as bullet detail
      e.g. "当前价 $15.58 比中位估值高 +41.6%" (主语清晰，不重复)
    - headline_label_candidate: for main emoji headline, e.g. "偏高"
    - spread_only: pure percentage line for reasoning
    """
    if price is None or median is None or median <= 0:
        return ("数据不足", "", "数据不足", "")
    pct = pct_vs(price, median)
    if pct is None:
        return ("数据不足", "", "数据不足", "")
    spread_txt = f"{pct*100:+.1f}%"
    # Base-anchored sentence (base = 中位估值): a positive gap is always worded
    # "当前价 较 中位估值 高出 X%", never "…低于 X%" — the Phase 1.5 base-inversion
    # guard. The magnitude and its base come from the same pct_vs() call.
    sent = phrase_vs(price, median, subject="当前价", ref_name="中位估值")
    # Canonical ladder (shared with dashboard per-model labels) — one wording
    # for "高估/低估" across every section.
    label, _band_emoji = valuation_band(pct)
    return (f"**{label}**", sent, label, spread_txt)


def _scenario_summary(scenarios: Dict[str, Any], price: Optional[float]) -> tuple[str, str]:
    """Return (short_scenario_label, one_sentence_summary)."""
    if not scenarios:
        return ("情景数据不足", "")
    bear = scenarios.get("Bear")
    base = scenarios.get("Base")
    bull = scenarios.get("Bull")
    bv = getattr(bear, "value_per_share", None) if bear else None
    sv = getattr(base, "value_per_share", None) if base else None
    uv = getattr(bull, "value_per_share", None) if bull else None
    if bv is None or sv is None or uv is None:
        # Distinguish "withheld because the share basis is unsound" from "the
        # solver produced nothing". Otherwise a gated BRK-B reads as a data gap
        # while the real cause is a known unit/class mismatch.
        blocked = [s for s in scenarios.values() if getattr(s, "blocked", False)]
        if blocked:
            basis = getattr(blocked[0], "share_basis", None) or {}
            code = basis.get("reason_code")
            why = {
                "confirmed_mismatch": "股数与报价不属于同一类别/单位，已确认不一致",
                "multi_class_unverified": "多类别股份，股数口径无法核实",
                "unit_anomaly_unconfirmed": "隐含倍数异常，股数口径无法核实",
            }.get(code, "股数口径无法核实")
            return ("情景估值已撤下（股数口径不可用）", f"情景每股估值已撤下：{why}。")
        return ("情景数据不足", "")
    bits = []
    if price and price > 0:
        bear_diff = (bv - price) / price * 100.0
        bull_diff = (uv - price) / price * 100.0
        # Where does the current price actually sit relative to ALL scenarios?
        lo, hi = min(bv, sv, uv), max(bv, sv, uv)
        if price > hi:
            # Current price is above even the most optimistic scenario. The
            # percentage is anchored on the scenario base; when that base is
            # non-positive no meaningful relative gap exists — say so instead of
            # printing a misleading "高出 0.0%".
            if uv > 0:
                bits.append(
                    f"当前价高于**全部**情景（"
                    f"{phrase_vs(price, uv, subject='当前价', ref_name='乐观情景')}）"
                )
            else:
                bits.append("当前价高于**全部**情景（乐观情景估值 ≤ 0，无法计算相对幅度）")
        elif price < lo:
            if bv > 0:
                bits.append(
                    f"当前价低于**全部**情景（"
                    f"{phrase_vs(price, bv, subject='当前价', ref_name='悲观情景')}）"
                )
            else:
                bits.append("当前价低于**全部**情景（悲观情景估值 ≤ 0，无法计算相对幅度）")
        else:
            bits.append(
                f"当前价落在 熊市({bear_diff:+.1f}%) ~ 牛市({bull_diff:+.1f}%) 区间"
            )
    bits.append(
        f"三档跨度 {bv:.2f} → {sv:.2f} → {uv:.2f}"
    )
    # How wide is the spread? Base = 基准情景 Base 值（不再使用含糊的 "% SV" 缩写）
    if sv and uv and bv:
        span = (uv - bv) / sv * 100.0
        span_txt = f"（三档跨度 {span:.0f}%，基准 = 基准情景 Base ${sv:.2f}）"
        if span > 120:
            return ("估值区间极宽（结果高度分歧）", "；".join(bits) + span_txt)
        if span > 60:
            return ("估值区间较宽（存在一定分歧）", "；".join(bits) + span_txt)
        if span > 25:
            return ("估值区间适中", "；".join(bits) + span_txt)
        return ("估值区间窄（模型较一致）", "；".join(bits) + span_txt)
    return ("情景数据不足", "；".join(bits))


def _drop_price_clauses(text: str) -> str:
    """Remove clauses that assert a current-price comparison.

    Used only when the price basis is BLOCKED: a price-relative conclusion must
    not survive in a free-text field even after the price is refused. Every
    price-comparison clause produced by this module references ``当前价``;
    model-only clauses (coverage, share-basis, scenario span) do not, so they are
    preserved. ``｜`` separates the verdict from its caveats; ``；`` separates the
    caveats themselves — both boundaries are honoured.
    """
    if not text:
        return ""
    kept: List[str] = []
    for part in text.split("｜"):
        for frag in part.split("；"):
            frag = frag.strip()
            if frag and "当前价" not in frag:
                kept.append(frag)
    return "；".join(kept)


def build_valuation_verdict(
    *,
    agreement: Any,
    scenarios: Dict[str, Any],
    model_results: Dict[str, Any],
    data: Any,
    profile: Any,
    implied: Any,
    valuation_cutoff: Any = None,
) -> ValuationVerdictCard:
    """Build ValuationVerdictCard from multiple upstream analysis outputs."""
    v = ValuationVerdictCard()
    price = getattr(getattr(data, "market", None), "current_price", None)
    # ---- T18-A07: price-basis qualification of the comparison anchor --------
    # Every "当前价 vs …" statement on this card is measured against
    # data.market.current_price. Resolve its temporal qualification once and
    # apply it to the card before it is returned, so an unqualified price can
    # never drive a verified-looking 高估/低估 headline (the first thing a user
    # reads). Never upgrades a verdict; only annotates or withholds a comparison.
    from analysis.price_basis_qualification import (
        CutoffError, OutputQualification, output_qualification,
        qualification_marker, resolve_valuation_cutoff,
    )
    try:
        # T18-A08: judged against the task cutoff, not a fresh clock read.
        # T18-A11: fail closed. ``data is None`` means there is no market
        # snapshot to qualify, but a price *was* supplied and is about to anchor
        # a 高估/低估 headline — so the basis is UNVERIFIABLE and the headline is
        # flagged, never rendered unmarked. A qualification that *fails to
        # compute* on hostile evidence is BLOCKED, so the card withholds the
        # comparison instead of rendering 高估/低估 as if verified (the previous
        # ``except: _pq = None`` returned early and printed the headline unmarked).
        if data is None:
            _pq = OutputQualification.UNVERIFIABLE
        else:
            _pq = output_qualification(
                data, valuation_cutoff=resolve_valuation_cutoff(valuation_cutoff)
            )
    except CutoffError:
        raise
    except Exception:
        _pq = OutputQualification.BLOCKED

    def _apply_price_qualification() -> None:
        # Single authoritative decision: the price-relative evidence state for
        # the whole card is _pq (resolved once above). Every price-relative field
        # is scrubbed/marked from this state — never inferred from a headline
        # string, the median's presence, or SOLVED status (T18-A13, M11/M13).
        if _pq is None or _pq is OutputQualification.NOT_APPLICABLE:
            return
        if _pq is OutputQualification.QUALIFIED:
            return
        marker = qualification_marker(_pq)
        if _pq is OutputQualification.BLOCKED:
            # A comparison against a price we already refused to trust must not be
            # printed as a verdict, in ANY field. Withhold every price-relative
            # conclusion; keep only model-derived facts (coverage, scenario span).
            v.median_vs_price_label = "价格基准异常"
            v.median_vs_price_detail = (
                "当前价基准不可信（未来/过期报价），未与中位估值对比"
            )
            # Rebuild the scenario line as a span-only statement (no 当前价 …).
            _bear = scenarios.get("Bear") if scenarios else None
            _base = scenarios.get("Base") if scenarios else None
            _bull = scenarios.get("Bull") if scenarios else None
            _bv = getattr(_bear, "value_per_share", None) if _bear else None
            _sv = getattr(_base, "value_per_share", None) if _base else None
            _uv = getattr(_bull, "value_per_share", None) if _bull else None
            if _bv is not None and _sv is not None and _uv is not None:
                v.scenario_summary = (
                    f"三档跨度 {_bv:.2f} → {_sv:.2f} → {_uv:.2f}"
                    "（当前价基准异常，未与市价对比）"
                )
            elif v.scenario_summary:
                v.scenario_summary = _drop_price_clauses(v.scenario_summary)
            if v.fair_value_estimate_label:
                v.fair_value_estimate_label = "当前价基准异常，未与市价对比"
            # A headline of 高估/低估 is a price comparison; cap it.
            if v.headline_label not in ("数据不足", ""):
                v.headline_label = "价格基准异常"
                v.headline_emoji = "🟠"
            if v.headline_summary:
                v.headline_summary = (
                    "⚠️ 当前价基准不可信（未来/过期报价），未与市价对比；"
                    "以下仅为模型自身估值｜" + _drop_price_clauses(v.headline_summary)
                )
            else:
                v.headline_summary = "⚠️ 当前价基准不可信（未来/过期报价），未与市价对比。"
            # The reasoning line is rendered as 判断依据; drop any comparison.
            if v.reasoning:
                v.reasoning = _drop_price_clauses(v.reasoning)
            return
        # UNVERIFIABLE: keep the numbers (model output) but flag every
        # price-relative comparison so none reads as verified. ``reasoning`` is
        # assembled from median_vs_price_detail *after* this call, so it inherits
        # the marker; every other field is marked here (T18-A13, M11/M13).
        if v.median_vs_price_detail:
            v.median_vs_price_detail += marker
        if v.scenario_summary:
            v.scenario_summary += marker
        if v.fair_value_estimate_label:
            v.fair_value_estimate_label += marker
        if v.headline_summary:
            v.headline_summary = (
                "⚠️ 价格基准未核实（估值结论仅供参考）｜" + v.headline_summary
            )
        if v.reasoning and marker.strip() not in v.reasoning:
            v.reasoning += marker

    median = getattr(agreement, "median_value", None)
    n_applicable = getattr(agreement, "n_applicable", 0)
    n_solved = getattr(agreement, "n_solved", 0)
    n_approximate = getattr(agreement, "n_approximate", 0)
    median_high_conf = getattr(agreement, "median_value_high_conf", None)
    low = getattr(agreement, "low_value", None)
    high = getattr(agreement, "high_value", None)

    # When all solved models are APPROXIMATE, prefer high-confidence median (SOLVED only)
    # or scenario-based valuation as the primary reference.
    all_approximate = n_solved > 0 and n_approximate == n_solved
    median_weighted = getattr(agreement, "median_value_weighted", None)
    coverage_sufficient = getattr(agreement, "coverage_sufficient", True)
    quality_factor = getattr(agreement, "quality_factor", 1.0)
    n_not_applicable = getattr(agreement, "n_not_applicable", 0)
    agreement_level_raw = getattr(agreement, "agreement_level_raw", None)

    # Reference value = quality-weighted median (SOLVED=1.0, APPROXIMATE=0.5,
    # terminal-value-dominated DCF halved again). This prevents a single
    # low-confidence model from pulling the headline fair value.
    effective_median = median_weighted
    if effective_median is None:
        effective_median = median_high_conf if all_approximate else median
    median_is_weighted = median_weighted is not None and median is not None and abs(
        median_weighted - median
    ) > 1e-9

    # Shares basis reliability: if the provider share count / EPS basis is off
    # the internally derived value, any per-share figure is distorted.
    shares_unreliable = False
    shares_cause = ""  # which evidence actually failed, for an honest label
    rec = getattr(data, "reconciliation", None)
    if rec is not None and hasattr(rec, "has_mismatch"):
        try:
            tripped = [k for k in ("流通股数", "市值", "TTM EPS") if rec.has_mismatch(k)]
            shares_unreliable = bool(tripped)
            if tripped:
                shares_cause = "对账不一致（" + "、".join(tripped) + "）"
        except Exception:
            shares_unreliable = False
    # P0-3: also gate on the independent share-count evidence — when the
    # market-implied and filing-period-end counts disagree beyond tolerance, the
    # per-share conclusion is unreliable even if no single reconciliation check
    # tripped (the agreement layer computes this from the evidence sources).
    if getattr(agreement, "share_count_reliable", True) is False:
        shares_unreliable = True
        shares_cause = (
            "股数证据不一致（市场隐含 vs 财报期末偏差超容差）"
            if not shares_cause else shares_cause
        )

    # Model coverage label
    if n_applicable <= 0:
        v.model_coverage_label = "无适用模型"
    elif n_solved >= n_applicable and n_solved >= 4:
        v.model_coverage_label = f"模型覆盖充分（{n_solved}/{n_applicable} 已解算）"
    elif n_solved >= max(1, n_applicable - 1) and n_solved >= 4:
        v.model_coverage_label = f"模型基本可用（{n_solved}/{n_applicable} 已解算）"
    elif n_solved == n_applicable:
        v.model_coverage_label = f"已解算但样本过少（{n_solved}/{n_applicable}，不足以给强结论）"
    else:
        v.model_coverage_label = f"模型覆盖不足（{n_solved}/{n_applicable} 已解算，方向性参考）"

    # Median vs Price headline
    med_short, med_sentence, med_headline, _spread = _vs_median_label(price, effective_median)
    v.median_vs_price_label = med_short
    v.median_vs_price_detail = med_sentence  # self-contained Chinese sentence (主语清晰)

    # Fair value range & label (honest: n + coverage, per-share basis caveat)
    if low is not None and high is not None:
        v.fair_value_estimate_range = (
            f"${low:.2f} ~ ${high:.2f}（样本 n={n_solved}，覆盖 {n_solved}/{n_applicable}）"
        )
        if shares_unreliable:
            # The re-check caliber must follow the engine's caliber contract: for
            # financials EV is declared NOT_MEANINGFUL, so advising "re-check via
            # EV" would contradict the same report's market section (it prints
            # "EV: N/M, 金融机构不适用"). UPST round3 caliber leak.
            from valuation.caliber import MetricMeaning, build_caliber_contract
            _cal = build_caliber_contract(profile)
            if _cal.meaning("EV") is MetricMeaning.NOT_MEANINGFUL:
                _recheck = "建议以 P/B、P/E、RIM（残差收益）口径复核"
            else:
                _recheck = "建议以 EV 口径复核"
            v.fair_value_estimate_label = (
                f"⚠️ 每股估值基数不可靠（{shares_cause or '股数/盈利口径不一致'}）→ 仅方向性参考，"
                + _recheck
            )
        elif price is not None and price > 0:
            # A min-max span this wide is the dispersion of models that disagree,
            # not a valuation corridor. Saying "当前价落在区间内" then reads as
            # validation ("fairly valued") while the headline can say 显著高估 —
            # KR spanned $1.62~$283.00 against a $68.33 median. Require the range
            # to be narrower than the median before treating containment as
            # evidence at all.
            _spread = getattr(agreement, "spread_pct", None)
            _too_wide = _spread is not None and _spread > 1.0
            if _too_wide:
                v.fair_value_estimate_label = (
                    "区间过宽（宽度超中位数），模型分歧极大，不足以判定当前价是否合理"
                )
            elif price > high:
                v.fair_value_estimate_label = "当前价已高于公允区间上限，偏贵"
            elif price < low:
                v.fair_value_estimate_label = "当前价低于公允区间下限，便宜"
            else:
                v.fair_value_estimate_label = "当前价落在公允估值区间内"
        else:
            v.fair_value_estimate_label = "公允区间"
        if not coverage_sufficient and not shares_unreliable:
            v.fair_value_estimate_label += "｜⚠️ 低覆盖：仅为低置信模型集成区间，非统计置信区间"

    # Scenario
    v.scenario_label, v.scenario_summary = _scenario_summary(scenarios, price)

    # Agreement-level qualifier
    agreement_level = getattr(agreement, "agreement_level", "Unknown")
    coverage_ok = coverage_sufficient
    agreement_txt = agreement_level
    if agreement_level_raw and agreement_level_raw != agreement_level:
        agreement_txt = f"{agreement_level}（原始 {agreement_level_raw}，已按覆盖率/质量降级）"
    reasoning_bits = []
    if coverage_ok:
        reasoning_bits.append(f"{v.model_coverage_label}，一致性 {agreement_txt}")
    else:
        reasoning_bits.append(
            f"{v.model_coverage_label}，一致性 {agreement_txt}"
            f"｜⚠️ 低覆盖（质量因子 {quality_factor:.2f}）：结论仅为方向性参考"
        )
    if median_is_weighted:
        reasoning_bits.append("参考值已按模型质量加权（APPROXIMATE / 终值主导模型降权）")
    if low is not None and high is not None and median is not None and median > 0:
        spread = (high - low) / median * 100.0
        reasoning_bits.append(f"估值离散度 {spread:.1f}%（{agreement_level}）")
    # ``median_vs_price_detail`` is appended after _apply_price_qualification so
    # the reasoning line inherits its marker/withholding (T18-A13, M13).

    # Final headline (combine all signals). Hard floor: <2 solved models → no call.
    if median is None or n_solved < 2:
        v.headline_label = "数据不足"
        v.headline_emoji = "⚪"
        v.headline_summary = "可用估值模型 < 2 个，不给出明确高估/低估结论（以上中位对比仅作参考）"
        _apply_price_qualification()
        if v.median_vs_price_detail:
            reasoning_bits.insert(1, v.median_vs_price_detail)
        v.reasoning = "；".join(reasoning_bits)
        _attach_math_audit(v, price, effective_median, scenarios, agreement)
        return v

    # Start with median-based label
    headline = med_headline
    emoji = valuation_emoji(med_headline)

    # Downgrade confidence if agreement level is Weak/Very Weak OR spread too large
    weak_agree = agreement_level in ("Weak", "Very Weak")
    very_weak_agree = agreement_level == "Very Weak"
    caveats: List[str] = []
    if very_weak_agree:
        caveats.append("模型分歧极大，需结合业务判断")
        emoji = "🟠"
    elif weak_agree:
        caveats.append("模型间存在一定分歧")

    # Material disagreement (core DCF removed by IQR, or DCF vs multiples point
    # in opposite directions) must be NAMED with the same wording the agreement
    # section uses — not softened into "一定分歧".
    if bool(getattr(agreement, "material_disagreement", False)):
        caveats.append(
            "⚠️ 模型分歧未解决（Material Disagreement）：核心 DCF 与倍数法方向不一致，"
            "中位估值不代表全体模型共识，需人工复核"
        )

    # Low-coverage gate: fewer than 4 solved models cannot support a strong call.
    # Distinguish "only some applicable models solved" (a true coverage gap) from
    # "every applicable model solved but there are few of them" — calling 2/2
    # "低覆盖" reads as self-contradictory (VST: 2/2 solved, ratio 100%).
    if not coverage_sufficient:
        _cov_ratio = getattr(agreement, "coverage_ratio", None)
        if _cov_ratio is not None and _cov_ratio >= 0.99 and n_solved < 4:
            _cov_txt = f"样本过少（{n_solved}/{n_applicable} 模型解算，覆盖率 {_cov_ratio:.0%}）"
        else:
            _cov_txt = f"低覆盖（{n_solved}/{n_applicable} 模型解算，质量因子 {quality_factor:.2f}，{n_not_applicable} 个不适用）"
        caveats.append(
            f"⚠️ {_cov_txt}→ 估值结论为**方向性参考**，非精确公允价"
        )

    # Shares-basis gate: per-share figures are distorted when the share-count or
    # per-share earnings basis disagrees with the internally derived value. Name
    # the actual cause so this line cannot contradict the range label above.
    if shares_unreliable:
        caveats.append(
            f"⚠️ 每股估值基数不可靠（{shares_cause or '股数/盈利口径不一致'}）→ 每股数值仅供参考"
        )

    # Scenario cross-check: even bull < price → strong overvaluation
    scenario_overrides_headline = False
    base_sv = None
    try:
        bsv = getattr(scenarios.get("Bull", None), "value_per_share", None) if scenarios else None
        brv = getattr(scenarios.get("Bear", None), "value_per_share", None) if scenarios else None
        base_sv = getattr(scenarios.get("Base", None), "value_per_share", None) if scenarios else None
        if price is not None and bsv is not None and brv is not None:
            if price > bsv and price > brv:
                # Even the bull case is below current price → strong overvaluation.
                # The gap is measured against the BULL SCENARIO value (base), and
                # the sentence must quote that same base — never re-anchor the
                # percentage on the current price ("乐观情景低于当前价 X%").
                bull_gap = pct_vs(price, bsv)
                if bull_gap is not None and bull_gap >= 0.50:
                    caveats.append(
                        "即使乐观情景也低于当前价："
                        f"{phrase_vs(price, bsv, subject='当前价', ref_name='乐观情景')}"
                        "（显著高估信号）"
                    )
                    # Force headline to reflect strong overvaluation
                    headline = "显著高估"
                    emoji = "🔴"
                    scenario_overrides_headline = True
                else:
                    caveats.append("即使乐观情景也达不到当前价（高估信号强）")
                    emoji = "🔴"
                    # Raise to at least "明显高估" if currently less severe
                    if headline in ("小幅高估", "估值合理"):
                        headline = "明显高估"
            elif price < bsv and price < brv:
                caveats.append("即使悲观情景也高于当前价（低估信号强）")
                emoji = "🟩"
    except Exception:
        pass

    # When scenario analysis strongly contradicts the median-based headline
    # (e.g. all scenarios >50% below price but median says "fair"),
    # add an explicit warning about the discrepancy.
    if not scenario_overrides_headline and base_sv is not None and price is not None:
        try:
            base_gap = pct_vs(price, base_sv)
            if base_gap is not None and base_gap >= 0.50 and headline in ("小幅高估", "估值合理"):
                caveats.append(
                    f"{phrase_vs(price, base_sv, subject='当前价', ref_name='DCF 基准情景')}，"
                    "与中位数结论存在显著分歧（中位数可能被极端值拉高）"
                )
        except Exception:
            pass

    # Median-vs-scenario SIGN conflict: the multi-model median and the DCF
    # scenario band can point in OPPOSITE directions. That is a genuine internal
    # contradiction — the same report calling the stock both heavily overvalued
    # (median) and undervalued (DCF base) — and it must be NAMED, not averaged
    # away. The systematic driver is DCF terminal-value domination (TV/EV far
    # above 100%), which the agreement layer already de-weights / IQR-removes;
    # the headline should say so instead of silently presenting both lenses.
    if price is not None and price > 0 and base_sv is not None and base_sv > 0:
        try:
            # Keep BOTH bases explicit: gap_vs_base anchors on the DCF base value,
            # gap_vs_price anchors on the market price. Each sentence quotes the
            # base it actually measured against (no base inversion).
            gap_vs_base = pct_vs(price, base_sv)
            median_overvalued = headline in ("显著高估", "明显高估", "小幅高估")
            median_cheap = headline in ("小幅低估", "明显低估", "显著低估")
            if median_overvalued and gap_vs_base is not None and gap_vs_base <= -0.25:
                caveats.append(
                    f"⚠️ 口径冲突：中位口径判「{med_headline.replace('**', '')}」，但 "
                    f"{phrase_vs(base_sv, price, subject='DCF 基准情景', ref_name='当前价')}"
                    "（DCF 反判低估）→ 两口径方向相反；系统性分歧多源于 DCF 终值主导"
                    "（TV/EV 过高）已被降权/剔除，此处不做平均"
                )
            elif median_cheap and gap_vs_base is not None and gap_vs_base >= 0.25:
                caveats.append(
                    f"⚠️ 口径冲突：中位口径判「{med_headline.replace('**', '')}」，但 "
                    f"{phrase_vs(base_sv, price, subject='DCF 基准情景', ref_name='当前价')}"
                    "（DCF 反判高估）→ 两口径方向相反；系统性分歧多源于 DCF 终值主导"
                    "已被降权/剔除，此处不做平均"
                )
        except Exception:
            pass

    # If reverse DCF is "Not Applicable" for non-financial → add note
    rev_status = getattr(implied, "reverse_dcf_status", None) if implied is not None else None
    is_fin = bool(getattr(profile, "is_financial_institution", False))
    if rev_status == "Not Applicable" and not is_fin:
        caveats.append("Reverse DCF 不可用（缺 operating_income）")

    # When all models are APPROXIMATE, add caveat and prefer scenario-based reference
    if all_approximate:
        caveats.append("全部已解算模型为 APPROXIMATE（peer 乘数未经行业验证），中位估值仅供参考")
        # If scenario base is available, mention it as the primary reference
        try:
            base_sv = getattr(scenarios.get("Base", None), "value_per_share", None) if scenarios else None
            if base_sv is not None:
                caveats.append(f"建议参考 DCF 情景基准 ${base_sv:.2f}")
        except Exception:
            pass

    # P0-3 gate: a per-share fair value resting on an unreliable share-count
    # basis must NOT yield an unqualified strong over/under-valuation verdict.
    # Cap the headline to a directional label (applied last so it also overrides
    # a scenario-driven "显著高估/显著低估"); the EV-level result stays valid.
    if shares_unreliable and headline not in ("数据不足",):
        headline = "每股口径不可靠"
        emoji = "🟠"

    v.headline_label = headline
    v.headline_emoji = emoji

    # Build headline_summary: one clean sentence + caveats (if any) joined with "｜"
    price_s = f"${price:.2f}" if price is not None else "N/A"
    med_s = f"${effective_median:.2f}" if effective_median is not None else "N/A"
    # Use the FINAL headline label, not the median-only one: a scenario override
    # can raise the verdict to "显著高估" while `med_short` still says "估值合理",
    # which printed "当前价 $67.94 估值合理…（显著高估信号）" in one sentence.
    _med_label = med_short.replace("**", "")
    if headline != med_headline and headline != "数据不足":
        _verdict = f"{headline}（中位口径 {_med_label}，中位估值 {med_s}）"
    else:
        _verdict = f"{_med_label}（中位估值 {med_s}）"
    first = f"{emoji} 当前价 {price_s} {_verdict}"
    if caveats:
        first += "｜" + "；".join(caveats)
    v.headline_summary = first
    # If we're clearly under-covered (2/4 models), append a caution even when not weak agreement
    if n_solved < n_applicable - 1 and not caveats:
        v.headline_summary += f"｜⚠️ {n_applicable - n_solved} 个模型失败未参与（需注意数据质量）"
    _apply_price_qualification()
    if v.median_vs_price_detail:
        reasoning_bits.insert(1, v.median_vs_price_detail)
    v.reasoning = "；".join(reasoning_bits)
    _attach_math_audit(v, price, effective_median, scenarios, agreement)
    return v


def _attach_math_audit(
    v: ValuationVerdictCard,
    price: Optional[float],
    median: Optional[float],
    scenarios: Dict[str, Any],
    agreement: Any,
) -> None:
    """Attach the Phase 1.5 report-math self-audit to the verdict card.

    Built from the exact facts rendered above, so a direction/base mismatch, a
    broken sample-count identity, or an illegal "strong agreement beside an
    IQR-excluded core model" surfaces as a flag in the report instead of
    silently reaching the reader. Never raises.
    """
    try:
        v.math_audit = audit_report_math(
            price=price,
            median=median,
            dcf_value=getattr(agreement, "dcf_value", None),
            scenarios=scenarios,
            agreement=agreement,
            card=v,
        )
    except Exception as e:  # pragma: no cover - audit must never break valuation
        log.debug(f"math audit failed: {e}")


__all__ = ["build_growth_verdict", "build_valuation_verdict",
           "_rev_cagr_label", "_fcf_cagr_label", "_change_label",
           "_vs_median_label", "_scenario_summary"]
