"""
analysis/expectation.py - Market-Implied Expectations & Gap Analysis
"""
from __future__ import annotations

from dataclasses import dataclass, field
from collections.abc import Mapping
from typing import Any, Dict, List, Optional, Tuple

from config import ScenarioType, get_logger, resolve_forecast_horizon
from data.models import FinancialData
from models.reverse_dcf import ReverseDCFModel

log = get_logger("analysis.expectation")


@dataclass
class ImpliedExpectations:
    implied_fcf_cagr: Optional[float] = None
    # Same rate as ``implied_fcf_cagr`` (year 1 → year N), named explicitly so a
    # reader cannot mistake its anchor. Kept separate rather than renaming the
    # legacy field, which existing consumers read.
    implied_fcf_cagr_y1_to_yn: Optional[float] = None
    # TTM → year N. This is the rate comparable with ``historical_fcf_cagr`` and
    # ``base_forecast_fcf_cagr`` (both TTM-anchored), so the report leads with it.
    implied_fcf_cagr_ttm_to_yn: Optional[float] = None
    # ``{"y1_to_yn": {...}, "ttm_to_yn": {...}}`` — start/end labels, values and
    # the actual year span, so the report can print what each rate measures.
    implied_fcf_cagr_anchors: Optional[Dict[str, Any]] = None
    implied_revenue_cagr: Optional[float] = None
    implied_revenue_cagr_source: Optional[str] = None
    # Structured bound (Session #31): when the market price sits outside what the
    # business type's sanctioned growth band can justify, ``implied_revenue_cagr``
    # stays None but this carries ``{"kind": "above_band_ceiling"|"below_band_floor",
    # "value": <band edge>, "ev_at_bound": <EV>}`` — an honest bound, not a point
    # estimate. ``implied_base_cagr_is_bound`` marks that the one-at-a-time implied
    # drivers below were solved with growth pinned at that bound edge.
    implied_revenue_cagr_bound: Optional[Dict[str, Any]] = None
    implied_base_cagr_is_bound: Optional[bool] = None
    # ---- Two-layer growth band (Session #48) --------------------------------
    # ``growth_band_verdict`` says whether the solved growth is *economically
    # credible* for the business type, which is a different question from
    # whether the solver found a root. A root outside the plausibility band is
    # a finding ("the market prices growth we would not defend"), not a failure
    # — the old binary solved/no-solution reporting conflated the two.
    growth_band_verdict: Optional[str] = None
    economic_plausibility_band: Optional[List[float]] = None
    solver_search_band: Optional[List[float]] = None
    fcf_base_quality: Optional[Dict[str, Any]] = None
    solver_meta: Optional[Dict[str, Any]] = None
    current_price: Optional[float] = None
    reverse_dcf_status: Optional[str] = None
    # ---- Phase 2 (Session #17): one-at-a-time implied drivers --------------
    # Each is the market-implied value of that single assumption *with every
    # other input held at its base case*. ``*_status`` is the ``SolverStatus``
    # value; ``None`` value + a status of NO_SOLUTION_IN_RANGE means the target
    # price is unreachable inside the constraint bounds.
    implied_operating_margin: Optional[float] = None
    implied_operating_margin_status: Optional[str] = None
    implied_fcf_margin: Optional[float] = None
    implied_fcf_margin_status: Optional[str] = None
    implied_wacc: Optional[float] = None
    implied_wacc_status: Optional[str] = None
    implied_terminal_growth: Optional[float] = None
    implied_terminal_growth_status: Optional[str] = None
    # T277: direct/non-production calls may omit sec_evidence. The result must
    # say so rather than silently presenting legacy numbers as enforced.
    sec_evidence_enforced: Optional[bool] = None
    sec_evidence_status: Optional[str] = None
    # T284: the status above is derived from an INDEPENDENT re-evaluation of the
    # SEC requirement (never from model-reported breakdown flags).
    sec_evidence_verified: Optional[bool] = None
    # Advisory identity/diagnostic metadata only. Deterministic and useful to
    # distinguish requirement states or detect reuse/context mismatch *when
    # explicitly compared*. It is NOT enforced by any report/dashboard consumer
    # and is NOT a tamper-evident security boundary or authenticity proof. The
    # authoritative production controls remain the independent SEC qualification
    # gate and the Pipeline requirement-state / snapshot guards (T281).
    sec_evidence_requirement_fingerprint: Optional[str] = None
    # True when a solve returned its own base input, because the growth anchor
    # already reproduces the target EV. The value is real but tautological, so
    # the report must not present it as an independent market expectation.
    implied_operating_margin_degenerate: Optional[bool] = None
    implied_wacc_degenerate: Optional[bool] = None
    implied_terminal_growth_degenerate: Optional[bool] = None
    # Terminal-value suppression (Session #18): True when the terminal FCF ≤ 0 and
    # the terminal value was suppressed, so every implied value is only supported
    # by explicit-period cash flows (needs a turnaround assumption).
    terminal_fcf_negative: Optional[bool] = None
    # Terminal-value overstatement: ``WACC <= g`` floored the Gordon denominator,
    # so the TV is optimistic. Separate from suppression — the value exists.
    terminal_value_inflated: Optional[bool] = None
    implied_constraint_notes: List[str] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)
    # T25: qualified outputs vs diagnostic-only solver outputs.
    final_status: Optional[str] = None
    qualified: bool = False
    diagnostic_only: bool = False


@dataclass
class ExpectationGap:
    historical_revenue_cagr: Optional[float] = None
    historical_fcf_cagr: Optional[float] = None
    base_forecast_revenue_cagr: Optional[float] = None
    base_forecast_fcf_cagr: Optional[float] = None
    implied_revenue_cagr: Optional[float] = None
    implied_revenue_cagr_source: Optional[str] = None
    # Structured-bound pass-through (Session #32): when the price sits outside the
    # sanctioned growth band, ``implied_revenue_cagr`` is None but the honest
    # "≥ ceiling / ≤ floor" bound lives on ``ImpliedExpectations``. Mirror it here
    # so the gap section cannot print "N/A" for a quantity the implied section
    # already states (the two sections must agree).
    implied_revenue_cagr_bound: Optional[Dict[str, Any]] = None
    implied_revenue_cagr_is_bound: Optional[bool] = None
    # Credibility of the implied growth, carried through so the gap section and
    # the implied section tell the same story about the same number.
    growth_band_verdict: Optional[str] = None
    implied_fcf_cagr: Optional[float] = None
    # TTM-anchored counterpart, so the gap section can compare like with like
    # against ``historical_fcf_cagr`` / ``base_forecast_fcf_cagr``.
    implied_fcf_cagr_ttm_to_yn: Optional[float] = None
    implied_fcf_cagr_anchors: Optional[Dict[str, Any]] = None
    revenue_gap_vs_history: Optional[float] = None
    fcf_gap_vs_history: Optional[float] = None
    notes: List[str] = field(default_factory=list)


_GVA_EXACT_ALIASES = frozenset({
    "gva", "gvaattribution", "growthvalueattr", "gvatotal",
})
_GVA_PREFIX_SUFFIXES = (
    "attribution", "total", "block", "lines", "payload", "summary",
    "detail", "breakdown", "values", "data", "alias", "aliases",
)
_MAX_SANITIZE_DEPTH = 256
_UNSUPPORTED = "<unsupported>"


def _is_gva_key(key: Any) -> bool:
    """True only for confirmed growth-value-attribution keys.

    A key qualifies when it contains ``growthvalueattribution``, equals a
    confirmed alias, or is ``gva`` followed by an explicit GVA suffix. The
    earlier broad ``startswith("gva")`` rule wrongly deleted unrelated keys
    such as ``gva_notes`` and ``gvariance``.
    """
    n = "".join(ch for ch in str(key).casefold() if ch.isalnum())
    if "growthvalueattribution" in n:
        return True
    if n in _GVA_EXACT_ALIASES:
        return True
    return n.startswith("gva") and n[3:] in _GVA_PREFIX_SUFFIXES


def _strip_gva(value: Any, depth: int = 0, seen: Optional[set] = None) -> Any:
    """Recursively remove GVA keys from JSON-like diagnostics.

    Supported containers: any ``collections.abc.Mapping`` (returned as a plain
    dict), ``list`` and ``tuple``. Cycles are cut; values deeper than
    ``_MAX_SANITIZE_DEPTH`` or of unsupported type become a deterministic
    ``"<unsupported>"`` marker (never a numeric payload). Caller-owned objects
    are never mutated.
    """
    if seen is None:
        seen = set()
    if depth > _MAX_SANITIZE_DEPTH:
        return _UNSUPPORTED
    if isinstance(value, Mapping):
        if id(value) in seen:
            return _UNSUPPORTED
        seen = seen | {id(value)}
        out = {}
        for key, item in value.items():
            if _is_gva_key(key):
                continue
            out[key] = _strip_gva(item, depth + 1, seen)
        return out
    if isinstance(value, (list, tuple)):
        if id(value) in seen:
            return _UNSUPPORTED
        seen = seen | {id(value)}
        items = [_strip_gva(item, depth + 1, seen) for item in value]
        return tuple(items) if isinstance(value, tuple) else items
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return _UNSUPPORTED


def _suppress_refused_solver_meta(value: Any) -> Optional[Dict[str, Any]]:
    """Drop all GVA structures from refused-requirement diagnostics.

    Malformed/non-mapping metadata is discarded rather than rendered: the
    caller cannot prove that it contains no numeric GVA payload.
    """
    if value is None:
        return None
    if not isinstance(value, Mapping):
        return None
    try:
        stripped = _strip_gva(value)
    except Exception:  # noqa: BLE001 - malformed diagnostics are dropped
        return None
    return stripped if isinstance(stripped, dict) else None


SEC_REFUSED_STATUS = "SEC_EVIDENCE_NOT_QUALIFIED"
# The fingerprint is advisory/diagnostic only; no report/dashboard consumer
# compares it, so it is not a tamper-evident boundary. The authoritative
# controls are the independent SEC gate and the Pipeline state/snapshot guards.
SEC_FINGERPRINT_ENFORCED_DOWNSTREAM = False


class ExpectationAnalyzer:
    """Compares historical actuals, base forecast, and market-implied expectations."""

    def implied_expectations(
        self, data: FinancialData, profile: Any, *, valuation_cutoff: Any = None,
        sec_evidence: Any = None,
        expected_ttm_value: Optional[float] = None,
        sec_request_context: Any = None,
        allow_test_capability: bool = False,
    ) -> ImpliedExpectations:
        r = ReverseDCFModel()
        ok, reasons = r.applicability_check(data, profile)
        if not ok:
            return ImpliedExpectations(
                current_price=data.market.current_price,
                reverse_dcf_status="Not Applicable",
                notes=reasons,
                sec_evidence_enforced=False,
                sec_evidence_status="NOT_APPLICABLE",
                sec_evidence_verified=False,
            )
        # ``run`` is the gated entry point: it applies the share-basis gate to
        # the per-share output. Calling ``calculate`` directly (as this method
        # used to) skipped that gate, so a dual-class unit error still produced
        # a confident "Solved" implied margin / WACC.
        # T18-A08: the implied solve is judged against the parent task cutoff,
        # so the reverse-DCF gate cannot read a different clock than the models.
        result = r.run(data, profile, valuation_cutoff=valuation_cutoff,
                       sec_evidence=sec_evidence,
                       sec_request_context=sec_request_context,
                       allow_test_capability=allow_test_capability)
        # T284: the model-reported breakdown is deliberately NOT consulted for
        # qualification. Model flags are untrusted; the authoritative decision is
        # an independent re-evaluation of the requirement (same gate the
        # production Pipeline uses), bound to the pre-model expected TTM.
        _sec_enforced = False
        _sec_verified = False
        _sec_refused = False
        _sec_fingerprint = None
        if sec_evidence is None:
            _sec_status = "LEGACY_NOT_ENFORCED_DIRECT_CALL"
            _sec_note = "SEC 证据未强制：直接调用 ExpectationAnalyzer（legacy / 非生产）"
        elif getattr(getattr(sec_evidence, "policy", None), "value", None) == "DISABLED":
            _sec_status = "LEGACY_SEC_NOT_ENFORCED"
            _sec_note = "SEC 证据未强制：显式 legacy 模式"
        else:
            from analysis.sec_evidence_gate import enforce_production_sec_evidence

            try:
                _sec_expected = (
                    expected_ttm_value if expected_ttm_value is not None
                    else getattr(getattr(data, "ttm", None), "revenue", None)
                )
                _sec_decision = enforce_production_sec_evidence(
                    sec_evidence, expected_ttm_value=_sec_expected,
                    expected_request_identity=getattr(
                        sec_request_context, "request_identity", sec_request_context
                    ),
                    request_context=sec_request_context,
                    allow_test_capability=allow_test_capability,
                )
            except Exception:  # noqa: BLE001 - cannot verify -> not qualified
                _sec_decision = None
            if (
                _sec_decision is not None
                and _sec_decision.enforced
                and _sec_decision.qualified
            ):
                _sec_enforced = True
                _sec_verified = True
                _sec_status = _sec_decision.status
                _sec_note = ""
            else:
                _sec_enforced = False
                _sec_refused = True
                _sec_status = (
                    getattr(_sec_decision, "status", None)
                    or "SEC_EVIDENCE_NOT_QUALIFIED"
                )
                _sec_note = "SEC 证据未取得独立资格：隐含值不得作为生产估值结论"
            try:
                from telegram_bot.telegram_bot import ValuationPipeline as _VP

                _sec_fingerprint = repr(_VP._requirement_state(sec_evidence))
            except Exception:  # noqa: BLE001 - uncomputable state -> fail closed
                _sec_fingerprint = None
                if _sec_enforced:
                    _sec_enforced = False
                    _sec_verified = False
                    _sec_refused = True
                    _sec_status = "SEC_EVIDENCE_REQUIREMENT_STATE_ERROR"
                    _sec_note = "SEC 证据要求状态无法规范化：拒绝作为已核实"
        # The main solve can decline while the implied sub-solves still
        # "converge" — they share the same corrupted target EV (price × shares).
        # So consult the verdict itself, not just the demoted result status.
        if result.is_share_basis_blocked or (
            result.share_basis or {}
        ).get("blocks_per_share"):
            return ImpliedExpectations(
                current_price=data.market.current_price,
                reverse_dcf_status=result.status.value,
                notes=list(result.notes) + [
                    "股数口径不可用：每股估值与隐含解已撤下（share-basis gate）"
                ],
                sec_evidence_enforced=_sec_enforced,
                sec_evidence_status=_sec_status,
                sec_evidence_verified=_sec_verified,
                sec_evidence_requirement_fingerprint=_sec_fingerprint,
            )
        # T18-A07: mirror the share-basis refusal for the price basis. The
        # reverse DCF inverts price × shares into an implied growth/margin/WACC;
        # a future/stale quote corrupts that target exactly as a wrong share
        # count does. ``run`` already demotes such a result to
        # PRICE_BASIS_UNVERIFIED, so consult the verdict and withhold the implied
        # numbers rather than publish expectations derived from a bad price.
        if getattr(result, "is_price_basis_blocked", False) or (
            result.price_basis or {}
        ).get("blocks_per_share"):
            return ImpliedExpectations(
                current_price=data.market.current_price,
                reverse_dcf_status=result.status.value,
                notes=list(result.notes) + [
                    "价格基准不可用：每股估值与隐含解已撤下（price-basis gate）"
                ],
                sec_evidence_enforced=_sec_enforced,
                sec_evidence_status=_sec_status,
                sec_evidence_verified=_sec_verified,
                sec_evidence_requirement_fingerprint=_sec_fingerprint,
            )
        # T25 P1: an unqualified result may retain solver diagnostics internally,
        # but they are labelled diagnostic and never presented as a qualified
        # market expectation. The dashboard renders the label.
        from analysis.final_qualification import validate_current_result_qualification

        final_q = validate_current_result_qualification(
            result, data, valuation_cutoff=valuation_cutoff
        )
        unqualified = final_q.final_status != "SOLVED"
        unqualified_note = (
            "最终资格未通过：隐含增长/利润率/WACC 仅为未资格化诊断值，不作为估值结论发布"
            if unqualified else ""
        )
        ie = result.breakdown.get("implied_expectations") or {}

        def _val(key: str) -> Optional[float]:
            s = ie.get(key)
            return getattr(s, "value", None) if s is not None else None

        def _status(key: str) -> Optional[str]:
            s = ie.get(key)
            return getattr(s, "status", None) if s is not None else None

        constraint_notes: List[str] = []
        for key in (
            "implied_operating_margin",
            "implied_fcf_margin",
            "implied_wacc",
            "implied_terminal_growth",
        ):
            s = ie.get(key)
            note = getattr(s, "note", None) if s is not None else None
            if note:
                constraint_notes.append(note)

        # Terminal-value suppression (Session #18): prefer the reverse-DCF solve
        # flag, else fall back to the implied-expectations block's base projection.
        tv_suppressed = result.breakdown.get("terminal_fcf_negative")
        if tv_suppressed is None:
            tv_suppressed = ie.get("terminal_fcf_negative")
        tv_inflated = result.breakdown.get("terminal_value_inflated")
        if tv_inflated:
            constraint_notes.append(
                "⚠️ 终值被高估（WACC ≤ 终值增长率）：Gordon 分母已采用一致下限，"
                "终值及由此得到的估值偏乐观，须谨慎解读"
            )
        if tv_suppressed:
            constraint_notes.append(
                "⚠️ 终期 FCF ≤ 0，终值已抑制（Terminal Value Suppressed — Turnaround "
                "Assumption Required）：隐含值仅由显式期现金流支撑，非正常永续经营价值"
            )

        imp = ImpliedExpectations(
            implied_fcf_cagr=result.breakdown.get("implied_fcf_cagr"),
            implied_fcf_cagr_y1_to_yn=result.breakdown.get(
                "implied_fcf_cagr_y1_to_yn"
            ),
            implied_fcf_cagr_ttm_to_yn=result.breakdown.get(
                "implied_fcf_cagr_ttm_to_yn"
            ),
            implied_fcf_cagr_anchors=result.breakdown.get("implied_fcf_cagr_anchors"),
            implied_revenue_cagr=result.breakdown.get("implied_revenue_cagr"),
            implied_revenue_cagr_source=result.breakdown.get("implied_revenue_cagr_source"),
            implied_revenue_cagr_bound=result.breakdown.get("implied_revenue_cagr_bound"),
            implied_base_cagr_is_bound=result.breakdown.get("implied_base_cagr_is_bound"),
            growth_band_verdict=result.breakdown.get("growth_band_verdict"),
            economic_plausibility_band=result.breakdown.get("economic_plausibility_band"),
            solver_search_band=result.breakdown.get("solver_search_band"),
            fcf_base_quality=result.breakdown.get("fcf_base_quality"),
            solver_meta=result.breakdown.get("solver_meta"),
            current_price=data.market.current_price,
            reverse_dcf_status=result.status.value,
            final_status=final_q.final_status,
            qualified=not unqualified,
            diagnostic_only=unqualified,
            implied_operating_margin=_val("implied_operating_margin"),
            implied_operating_margin_status=_status("implied_operating_margin"),
            implied_fcf_margin=_val("implied_fcf_margin"),
            implied_fcf_margin_status=_status("implied_fcf_margin"),
            implied_wacc=_val("implied_wacc"),
            implied_wacc_status=_status("implied_wacc"),
            implied_terminal_growth=_val("implied_terminal_growth"),
            implied_terminal_growth_status=_status("implied_terminal_growth"),
            implied_operating_margin_degenerate=bool(
                ie.get("implied_operating_margin_degenerate")
            ),
            implied_wacc_degenerate=bool(ie.get("implied_wacc_degenerate")),
            implied_terminal_growth_degenerate=bool(
                ie.get("implied_terminal_growth_degenerate")
            ),
            terminal_fcf_negative=bool(tv_suppressed) if tv_suppressed is not None else None,
            terminal_value_inflated=bool(tv_inflated) if tv_inflated is not None else None,
            sec_evidence_enforced=_sec_enforced,
            sec_evidence_status=_sec_status,
            sec_evidence_verified=_sec_verified,
            sec_evidence_requirement_fingerprint=_sec_fingerprint,
            implied_constraint_notes=(
                list(constraint_notes) + ([unqualified_note] if unqualified_note else [])
                + ([_sec_note] if _sec_note else [])
            ),
            notes=list(result.notes) + ([unqualified_note] if unqualified_note else [])
            + ([_sec_note] if _sec_note else []),
        )
        if _sec_refused:
            # T286: an enabled-but-refused requirement must not leave ANY numeric
            # implied output — flat fields, nested containers (anchors, bound,
            # plausibility bands) — nor any success-like status that a consumer
            # could read as qualified. Diagnostics (notes, solver_meta,
            # fcf_base_quality) are kept so the refusal stays explainable.
            for _field in (
                "implied_fcf_cagr", "implied_fcf_cagr_y1_to_yn",
                "implied_fcf_cagr_ttm_to_yn", "implied_fcf_cagr_anchors",
                "implied_revenue_cagr", "implied_revenue_cagr_bound",
                "implied_operating_margin", "implied_fcf_margin",
                "implied_wacc", "implied_terminal_growth",
                "economic_plausibility_band", "solver_search_band",
            ):
                setattr(imp, _field, None)
            setattr(imp, "implied_base_cagr_is_bound", None)
            for _status_field in (
                "implied_operating_margin_status", "implied_fcf_margin_status",
                "implied_wacc_status", "implied_terminal_growth_status",
                "reverse_dcf_status", "final_status",
            ):
                setattr(imp, _status_field, SEC_REFUSED_STATUS)
            setattr(imp, "growth_band_verdict", None)
            # T288: solver_meta is retained as diagnostic context, but its
            # numeric growth-value-attribution payload is not a diagnostic that
            # may survive an enabled SEC refusal. Preserve unrelated solver
            # metadata, and also sanitize the model breakdown so the same
            # mutable object cannot be reached through an alias.
            _sanitized_solver_meta = _suppress_refused_solver_meta(
                getattr(imp, "solver_meta", None)
            )
            setattr(imp, "solver_meta", _sanitized_solver_meta)
            if isinstance(getattr(result, "breakdown", None), dict):
                result.breakdown["solver_meta"] = _sanitized_solver_meta
        return imp

    def historical_cagr(self, data: FinancialData, attr: str = "revenue") -> Optional[float]:
        """CAGR across the full annual window, or None when it is undefined.

        Filtering out non-positive values before the ratio is computed silently
        shortens the span and can invert the sign of the answer: VST's FCF runs
        -816M (2022) -> 1318M (2025), an improvement, yet a ``> 0`` filter drops
        the loss year, relabels the window as 2 years and reports -40.9%. A CAGR
        that crosses a sign change is undefined, so return None and let the
        caller state "not computable" rather than print a fabricated rate.
        """
        series = [
            getattr(s, attr)
            for s in data.annual_income
            if getattr(s, attr, None) is not None
        ]
        if len(series) < 2:
            return None
        oldest, latest = series[-1], series[0]
        if oldest <= 0 or latest <= 0:
            return None
        n = len(series) - 1
        return (latest / oldest) ** (1 / n) - 1

    def forecast_cagr(
        self,
        data: FinancialData,
        attr: str = "revenue",
        profile: Any = None,
    ) -> Optional[float]:
        ttm = data.ttm
        if ttm is None:
            return None
        start = getattr(ttm, attr)
        if start is None or start <= 0:
            return None
        from forecasts.forecast import ForecastEngine
        from forecasts.nwc_utils import business_type_from_profile

        # Same horizon as DCF / Reverse DCF for this business type (Session #16).
        horizon = resolve_forecast_horizon(business_type_from_profile(profile))
        eng = ForecastEngine(
            horizon_years=horizon,
            business_type=business_type_from_profile(profile),
        )
        if attr == "free_cash_flow":
            # Projected FCF is bridge-caliber (NOPAT+D&A−capex−ΔNWC). Reported
            # TTM FCF is OCF−capex and adds SBC back, so mixing the two calibers
            # made a rising forecast read as negative growth.
            start = eng.bridge_fcf_anchor(data) or start
        fc = eng.build_all(data).get(ScenarioType.BASE, [])
        if not fc:
            return None
        end = getattr(fc[-1], attr)
        if end is None or end <= 0:
            return None
        n = len(fc)
        return (end / start) ** (1 / n) - 1

    def gap_analysis(
        self, data: FinancialData, profile: Any, *, valuation_cutoff: Any = None,
        sec_evidence: Any = None,
        expected_ttm_value: Optional[float] = None,
        sec_request_context: Any = None,
        allow_test_capability: bool = False,
    ) -> Tuple[ImpliedExpectations, ExpectationGap]:
        implied = self.implied_expectations(
            data, profile, valuation_cutoff=valuation_cutoff,
            sec_evidence=sec_evidence, expected_ttm_value=expected_ttm_value,
            sec_request_context=sec_request_context,
            allow_test_capability=allow_test_capability,
        )
        hist_rev = self.historical_cagr(data, "revenue")
        hist_fcf = self.historical_cagr(data, "free_cash_flow")
        base_rev = self.forecast_cagr(data, "revenue", profile)
        base_fcf = self.forecast_cagr(data, "free_cash_flow", profile)

        gap = ExpectationGap(
            historical_revenue_cagr=hist_rev,
            historical_fcf_cagr=hist_fcf,
            base_forecast_revenue_cagr=base_rev,
            base_forecast_fcf_cagr=base_fcf,
            implied_revenue_cagr=implied.implied_revenue_cagr,
            implied_revenue_cagr_source=implied.implied_revenue_cagr_source,
            implied_revenue_cagr_bound=implied.implied_revenue_cagr_bound,
            implied_revenue_cagr_is_bound=implied.implied_base_cagr_is_bound,
            growth_band_verdict=implied.growth_band_verdict,
            implied_fcf_cagr=implied.implied_fcf_cagr,
            implied_fcf_cagr_ttm_to_yn=implied.implied_fcf_cagr_ttm_to_yn,
            implied_fcf_cagr_anchors=implied.implied_fcf_cagr_anchors,
        )
        if implied.implied_revenue_cagr is not None and hist_rev is not None:
            gap.revenue_gap_vs_history = implied.implied_revenue_cagr - hist_rev
        # Compare TTM-anchored with TTM-anchored. ``hist_fcf`` starts at the
        # oldest annual report and runs to the latest, so subtracting a
        # year-1-anchored rate would charge the difference in anchors to "the
        # market expects more growth". Falls back to the legacy figure only when
        # the TTM anchor is unavailable, so the gap is never silently dropped.
        _cmp_fcf = (
            implied.implied_fcf_cagr_ttm_to_yn
            if implied.implied_fcf_cagr_ttm_to_yn is not None
            else implied.implied_fcf_cagr
        )
        if _cmp_fcf is not None and hist_fcf is not None:
            gap.fcf_gap_vs_history = _cmp_fcf - hist_fcf

        notes: List[str] = []
        # Judge the same rate the section prints as primary, otherwise the ">25%"
        # warning can contradict the number directly above it.
        _note_fcf = (
            implied.implied_fcf_cagr_ttm_to_yn
            if implied.implied_fcf_cagr_ttm_to_yn is not None
            else implied.implied_fcf_cagr
        )
        if _note_fcf is not None:
            if _note_fcf > 0.25:
                notes.append("Market pricing in very high FCF CAGR (>25%); may be hard to achieve")
            elif _note_fcf < 0:
                notes.append("Market pricing in declining FCF; distressed scenario implied")
        gap.notes = notes
        return implied, gap


__all__ = ["ExpectationAnalyzer", "ImpliedExpectations", "ExpectationGap"]
