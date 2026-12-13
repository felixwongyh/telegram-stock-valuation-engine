"""Harvest structured, auditable facts for one ticker.

The collector deliberately records raw inputs *and* derived values side by side,
so an audit can recompute rather than trust. It never raises on a per-ticker
failure: a fetch problem is itself a result (DATA_ISSUE), not a crash.
"""

from __future__ import annotations

import logging
from dataclasses import asdict, dataclass, field
from typing import Any, Optional

log = logging.getLogger(__name__)


@dataclass
class TickerFacts:
    ticker: str
    fetch_ok: bool = False
    fetch_error: Optional[str] = None
    #: Why the fetch failed, kept apart from the message: "vendor_error",
    #: "missing", "provider_unavailable", "frozen_miss" or "unknown".
    failure_kind: Optional[str] = None

    # ---- raw inputs ----
    price: Optional[float] = None
    #: Genuine quote instant behind ``price`` (``market.price_timestamp``), ISO-8601
    #: or None. ``fetched_at`` elsewhere is fetch time, not the quote time; this is
    #: the only field that records WHEN the price was taken (T18-A07).
    price_timestamp: Optional[str] = None
    #: Price-basis qualification of ``price`` for this fact: one of
    #: qualified / unverifiable / blocked / not_applicable. A benchmark row must
    #: never imply a verified price without this (T18-A07).
    price_qualification: Optional[str] = None
    market_cap: Optional[float] = None
    total_debt: Optional[float] = None
    cash: Optional[float] = None
    shares_ttm: Optional[float] = None
    shares_market: Optional[float] = None
    revenue: Optional[float] = None
    operating_income: Optional[float] = None
    net_income: Optional[float] = None
    ocf: Optional[float] = None
    capex: Optional[float] = None
    fcf_reported: Optional[float] = None
    ebitda: Optional[float] = None
    sbc: Optional[float] = None
    interest_expense: Optional[float] = None
    equity: Optional[float] = None
    currency: Optional[str] = None
    sector: Optional[str] = None
    instrument_type: Optional[str] = None

    # ---- classification ----
    business_type: Optional[str] = None
    is_financial_institution: Optional[bool] = None
    is_reit: Optional[bool] = None
    classification_status: Optional[str] = None
    classification_confidence: Optional[float] = None
    applicable_models: list[str] = field(default_factory=list)
    not_applicable_models: list[str] = field(default_factory=list)
    #: What the financial business does (Bank / PaymentNetwork / FintechLender /
    #: AssetManager / BrokerDealer / Exchange / Insurance / OtherFinancial /
    #: NotFinancial) — the axis model routing keys on.
    financial_business_model: Optional[str] = None
    #: Why that business model was chosen, so routing stays auditable.
    financial_business_model_reason: Optional[str] = None
    #: high / medium / low. "low" means evidence was missing or contradictory.
    financial_business_model_confidence: Optional[str] = None
    #: Sub-businesses inside a conglomerate, each tri-state (None = undisclosed).
    financial_subsegments: Optional[dict] = None
    #: Routing output: ELIGIBLE / INELIGIBLE / PENDING_VALIDATION (None when the
    #: company is not a financial business, so the question does not arise).
    group_level_bank_rim_eligible: Optional[str] = None

    # ---- reverse DCF ----
    #: True when the router declined to run ReverseDCF at all (it appeared in
    #: ``not_applicable_models``). This is a *correct* decline, not a failure,
    #: and must never be conflated with "ran and produced no status".
    rd_routed_out: bool = False
    rd_routed_out_reason: Optional[str] = None
    #: Status from calling ReverseDCF directly even when the router skipped it,
    #: so a decline can be verified for the *right reason* (defence in depth).
    rd_direct_status: Optional[str] = None
    rd_direct_notes: list[str] = field(default_factory=list)
    rd_direct_value_per_share: Optional[float] = None
    rd_direct_implied_revenue_cagr: Optional[float] = None
    rd_direct_bound: Optional[dict] = None
    rd_direct_breakdown_keys: list[str] = field(default_factory=list)
    rd_status: Optional[str] = None
    rd_notes: list[str] = field(default_factory=list)
    rd_value_per_share: Optional[float] = None
    rd_enterprise_value: Optional[float] = None
    rd_implied_revenue_cagr: Optional[float] = None
    rd_implied_cagr_bound: Optional[dict] = None
    rd_terminal_growth: Optional[float] = None
    rd_wacc: Optional[float] = None
    rd_horizon: Optional[int] = None
    rd_tv_share: Optional[float] = None
    rd_breakdown_keys: list[str] = field(default_factory=list)

    # ---- reverse DCF audit trail (Stage 3) ----
    #: Verdict separating "solved" from "solved and we believe it".
    rd_growth_band_verdict: Optional[str] = None
    rd_growth_band: Optional[list] = None
    rd_search_band: Optional[list] = None
    rd_solver_meta: dict = field(default_factory=dict)
    rd_projection_vs_reported_fcf: dict = field(default_factory=dict)
    rd_base_fcf: Optional[float] = None
    rd_base_revenue: Optional[float] = None
    #: WACC clamp disclosure: True when the raw cost of capital sat outside the
    #: guard-rail band and the reported WACC is the clamp, not a model result.
    rd_wacc_clamped: bool = False
    rd_wacc_raw: Optional[float] = None
    rd_wacc_clamp_reason: Optional[str] = None
    #: Evidence behind a DATA_QUALITY_WARNING: why the cash-flow base is
    #: unreliable (negative FCF / heavy capex) plus the inputs that decided it.
    rd_fcf_base_quality: dict = field(default_factory=dict)
    #: Which FCF convention produced the base (reported / derived / +sbc).
    rd_fcf_source: Optional[str] = None

    # ---- T23 final qualification evidence ---------------------------------
    #: Version of the authoritative final qualification contract. Missing or
    #: stale means a legacy record; it cannot become final SOLVED without
    #: requalification.
    qualification_contract_version: Optional[str] = None
    #: Full serialized economic gate result (passed/failed/base/gap).
    rd_economic_validity: dict = field(default_factory=dict)
    #: Full serialized SOLVED eligibility result (ten clauses).
    rd_solved_eligibility: dict = field(default_factory=dict)
    #: M1–M5 evidence qualification payload. Missing is never success.
    rd_evidence_qualification: dict = field(default_factory=dict)
    #: Financial qualification payload (currency / FCF base quality).
    rd_financial_qualification: dict = field(default_factory=dict)
    #: T25 production evidence-builder outcome. ``UNAVAILABLE_NO_EVIDENCE`` is
    #: a refusal to qualify, never an implicit pass.
    rd_evidence_build_status: Optional[str] = None
    rd_evidence_build_reasons: list = field(default_factory=list)
    valuation_cutoff: Optional[str] = None
    model_version: Optional[str] = None
    config_version: Optional[str] = None
    evidence_fingerprint: Optional[str] = None
    #: Authoritative final decision, recomputed by the final engine.
    final_qualification: dict = field(default_factory=dict)
    final_status: Optional[str] = None
    final_status_reason: Optional[str] = None

    # ---- beta chain (Stage 3): raw -> adjusted -> used, never collapsed ----
    beta_raw: Optional[float] = None
    beta_adjusted: Optional[float] = None
    beta_used: Optional[float] = None
    beta_floor_applied: Optional[str] = None
    beta_source: Optional[str] = None
    beta_chain_explain: Optional[str] = None
    #: Beta *selection* inputs. ``beta_adjusted`` is the normalized *selected*
    #: beta, which may be a bottom-up peer beta rather than a shrunk regression
    #: beta -- so "adjusted vs raw" is only meaningful when selection used raw.
    beta_selected: Optional[float] = None
    beta_bottom_up: Optional[float] = None
    beta_shrinkage: Optional[float] = None
    #: Which estimator produced ``beta_selected``: bottom_up | regression | fallback.
    #: Recorded so a bottom-up *selection* is never mistaken for a Blume adjustment.
    beta_selection_method: Optional[str] = None
    #: Blume-only result (None when no shrinkage was applied).
    beta_blume_adjusted: Optional[float] = None
    beta_windows: dict = field(default_factory=dict)
    beta_dispersion: Optional[float] = None
    beta_uncertainty: Optional[str] = None
    #: Date alignment evidence for the regression windows.
    beta_window_spec: Optional[str] = None
    beta_as_of: Optional[str] = None
    beta_benchmark: Optional[str] = None
    beta_n_observations: Optional[int] = None
    beta_missing_periods: Optional[int] = None
    beta_verified: Optional[bool] = None
    risk_free_rate: Optional[float] = None
    equity_risk_premium: Optional[float] = None
    cost_of_equity: Optional[float] = None

    # ---- forward DCF (for round-trip) ----
    dcf_status: Optional[str] = None
    dcf_value_per_share: Optional[float] = None
    dcf_enterprise_value: Optional[float] = None
    dcf_wacc: Optional[float] = None

    # ---- data quality ----
    data_quality_score: Optional[int] = None
    #: Distinct currencies found across statements when they disagree. Non-empty
    #: means the price and the cash flows are in different units, so no per-share
    #: valuation is meaningful (T16-03).
    currency_mismatch: list[str] = field(default_factory=list)
    reconciliation_mismatches: list[str] = field(default_factory=list)
    validation_warnings: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _g(obj: Any, name: str, default: Any = None) -> Any:
    return getattr(obj, name, default)


def _num(x: Any) -> Optional[float]:
    if x is None:
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v


def _finalize_facts(facts: TickerFacts, *, trusted: Any = None) -> TickerFacts:
    """Attach the authoritative final qualification to every collected fact.

    This runs on every return path, including fetch failures and routed-out
    names, so no caller can see a facts row without a final decision.
    """
    try:
        from analysis.final_qualification import (
            FINAL_QUALIFICATION_SCHEMA,
            evaluate_final_qualification,
        )

        facts.qualification_contract_version = FINAL_QUALIFICATION_SCHEMA
        qualification = evaluate_final_qualification(facts.to_dict(), trusted=trusted)
        facts.final_qualification = qualification.as_dict()
        facts.final_status = qualification.final_status
        facts.final_status_reason = qualification.reason_text()
    except Exception as exc:  # noqa: BLE001 - final gate fails closed
        facts.final_status = "DATA_ERROR"
        facts.final_status_reason = (
            f"final qualification failed: {type(exc).__name__}: {exc}"
        )
        facts.final_qualification = {
            "schema_version": "t23-final-qualification-v1",
            "final_status": "DATA_ERROR",
            "reason": facts.final_status_reason,
        }
    return facts


def _serialize_price_timestamp(value: Any) -> tuple[Optional[str], bool]:
    """Serialize a quote instant to ISO-8601, fail-closed (T18-A13-FIX1 / F-R1-2).

    Returns ``(iso_string | None, untrustworthy)``. ``untrustworthy`` is True only
    when a *present* value could not be serialized — a hostile ``tzinfo`` whose
    ``utcoffset`` raises inside ``isoformat()``, or a ``datetime``/``str`` subclass
    whose ``isoformat`` raises. Such a value is an integrity defect, never ordinary
    absence. ``None`` or an unsupported type is ``(None, False)`` (absence, which
    the price-basis gate records as UNVERIFIABLE).

    Only ``hasattr``/``isoformat`` are invoked here; the caller passes the value it
    read once, so the value serialized is the value captured (no second read).
    """
    if value is None:
        return None, False
    try:
        if hasattr(value, "isoformat"):
            return value.isoformat(), False
        if isinstance(value, str):
            return value, False
    except Exception:  # noqa: BLE001 - a hostile timestamp must not abort collection
        return None, True
    return None, False


def _capture_price_timestamp(mkt: Any) -> tuple[Optional[str], bool]:
    """Read ``market.price_timestamp`` exactly once and serialize it fail-closed.

    Returns ``(iso_string | None, untrustworthy)``. A property that raises on
    access or on ``isoformat`` is untrustworthy (the row must not publish a
    price-relative result); a missing value is ordinary absence. The single read
    is what makes the captured value identical to the value serialized (TOCTOU).
    """
    try:
        value = _g(mkt, "price_timestamp")
    except Exception:  # noqa: BLE001 - a hostile accessor must not abort collection
        return None, True
    return _serialize_price_timestamp(value)


async def collect(
    ticker: str,
    *,
    fetch: bool = True,
    valuation_cutoff: Any = None,
    qualification_context: Any = None,
    qualified_snapshot: Any = None,
) -> TickerFacts:
    """Run the real pipeline for ``ticker`` and capture facts.

    Mirrors ``ValuationPipeline.run`` up to model execution, but keeps the
    objects instead of rendering text, so every number can be audited.
    """
    from classification.ml_classifier import MLHybridClassifier
    from data import DataValidator, FinancialNormalizer, YahooFinanceProvider
    from models.router import ModelRouter

    facts = TickerFacts(ticker=ticker)

    # T18-A08: one valuation cutoff per collection task. A caller (e.g. a
    # benchmark run over many tickers) passes the run's cutoff; standalone use
    # captures it once here. Either way every downstream consumer (router +
    # price qualification) uses this single instant — never a per-model clock.
    if valuation_cutoff is None:
        from analysis.price_basis_qualification import live_valuation_cutoff
        valuation_cutoff = live_valuation_cutoff()
    facts.valuation_cutoff = str(valuation_cutoff)

    if not fetch:
        facts.fetch_error = "fetch disabled"
        return _finalize_facts(facts)

    try:
        data = await YahooFinanceProvider().get_financial_data(ticker)
    except Exception as e:  # noqa: BLE001 - a fetch failure is a result
        from data.providers import classify_failure

        facts.fetch_error = f"{type(e).__name__}: {e}"
        facts.failure_kind = getattr(e, "kind", None) or classify_failure(e)
        return _finalize_facts(facts)

    facts.fetch_ok = True
    try:
        data = FinancialNormalizer.normalize_all(data)
        data = DataValidator.validate(data)
    except Exception as e:  # noqa: BLE001
        facts.fetch_error = f"normalize/validate failed: {type(e).__name__}: {e}"
        return _finalize_facts(facts)

    ttm = _g(data, "ttm")
    mkt = _g(data, "market")

    # T25 P0-3: one authoritative builder validates any supplied M1–M5
    # context against the actual statement values before the model sees it.
    try:
        from analysis.evidence_context_builder import build_qualification_context

        _built = build_qualification_context(
            data,
            ticker=ticker,
            cutoff=valuation_cutoff,
            qualification_context=qualification_context,
            qualified_snapshot=qualified_snapshot,
        )
        facts.rd_evidence_build_status = _built.status
        facts.rd_evidence_build_reasons = list(_built.reasons)
        qualification_context = _built.context
        qualified_snapshot = _built.snapshot
    except Exception as exc:  # noqa: BLE001 - builder failure is a refusal
        facts.rd_evidence_build_status = "REJECTED"
        facts.rd_evidence_build_reasons = [f"BUILDER_ERROR:{type(exc).__name__}"]
        qualification_context = None
        qualified_snapshot = None

    facts.price = _num(_g(mkt, "current_price"))
    # T18-A07: capture the genuine quote instant and the price-basis
    # qualification of this fact, so a benchmark row can state whether its price
    # is verified instead of implying it always is. ``fetched_at`` is fetch time,
    # never the quote time.
    # T18-A13-FIX1 (F-R1-2): the quote instant is read exactly once and serialized
    # inside a fail-closed boundary. A hostile ``tzinfo`` (or subclass) that raises
    # during ``isoformat`` must not escape ``collect()``'s contract; it yields
    # ``(None, True)`` and the row is refused below, never published unqualified.
    facts.price_timestamp, _pts_untrusted = _capture_price_timestamp(mkt)
    try:
        from analysis.price_basis_qualification import (
            CutoffError, OutputQualification, output_qualification,
            resolve_valuation_cutoff,
        )

        if _pts_untrusted:
            # The captured quote instant could not be serialized: its value cannot
            # be verified. Refuse the row rather than let the gate's own re-read
            # decide — a second read could differ (TOCTOU) or a clean re-read could
            # downgrade this definite defect to UNVERIFIABLE/QUALIFIED. Force
            # BLOCKED (fail closed; never downgrade), exactly as B-03 does for a
            # qualification that fails to compute.
            facts.price_qualification = OutputQualification.BLOCKED.value
        else:
            _q = output_qualification(
                data, valuation_cutoff=resolve_valuation_cutoff(valuation_cutoff)
            )
            facts.price_qualification = getattr(_q, "value", None)
    except CutoffError:
        # An invalid cutoff is a caller error, not a data defect: surface it
        # rather than degrading to "no claim" (which would publish the row).
        raise
    except Exception:  # noqa: BLE001 - a qualification failure must not abort collection
        # T18-A13 (B-03): a qualification that *fails to compute* is a definite
        # violation, not ordinary absence. Mapping it to ``None`` let the report
        # publish a row (and possibly SOLVED) as if the basis were fine. Record
        # BLOCKED so the report demotes to DATA_ERROR. This is a price-qualification
        # failure only; an unrelated model/solver failure is classified separately
        # by the solver status, not conflated here.
        facts.price_qualification = OutputQualification.BLOCKED.value
    facts.market_cap = _num(_g(mkt, "market_cap"))
    facts.total_debt = _num(_g(mkt, "total_debt"))
    facts.cash = _num(_g(mkt, "cash_and_equivalents", _g(mkt, "cash")))
    facts.currency = _g(mkt, "currency")
    facts.sector = _g(mkt, "sector")
    facts.instrument_type = _g(mkt, "instrument_type")

    if ttm is not None:
        facts.shares_ttm = _num(_g(ttm, "shares_outstanding"))
        facts.revenue = _num(_g(ttm, "revenue"))
        facts.operating_income = _num(_g(ttm, "operating_income"))
        facts.net_income = _num(_g(ttm, "net_income"))
        facts.ocf = _num(_g(ttm, "operating_cash_flow"))
        facts.capex = _num(_g(ttm, "capital_expenditure"))
        facts.fcf_reported = _num(_g(ttm, "free_cash_flow"))
        facts.ebitda = _num(_g(ttm, "ebitda"))
        facts.sbc = _num(_g(ttm, "stock_based_compensation"))
        facts.interest_expense = _num(_g(ttm, "interest_expense"))
        facts.equity = _num(_g(ttm, "total_equity"))

    if facts.market_cap and facts.price:
        facts.shares_market = facts.market_cap / facts.price

    # ---- classification ----
    try:
        profile = MLHybridClassifier().classify(data)
        facts.business_type = _g(profile, "business_type")
        facts.is_financial_institution = _g(profile, "is_financial_institution")
        facts.is_reit = _g(profile, "is_reit")
        facts.classification_status = _g(profile, "classification_status")
        facts.classification_confidence = _num(_g(profile, "classification_confidence"))
        facts.applicable_models = list(_g(profile, "applicable_models") or [])
        facts.not_applicable_models = list(_g(profile, "not_applicable_models") or [])
        # Classification and routing are recorded as separate axes so a routing
        # change can be told apart from a label change.
        facts.financial_business_model = _g(profile, "financial_business_model")
        facts.financial_business_model_reason = _g(
            profile, "financial_business_model_reason"
        )
        facts.financial_business_model_confidence = _g(
            profile, "financial_business_model_confidence"
        )
        _subs = _g(profile, "financial_subsegments")
        facts.financial_subsegments = (
            {k: (v.as_dict() if hasattr(v, "as_dict") else v) for k, v in _subs.items()}
            if _subs else None
        )
        facts.group_level_bank_rim_eligible = _g(
            profile, "group_level_bank_rim_eligible"
        )
    except Exception as e:  # noqa: BLE001
        facts.notes.append(f"classification failed: {type(e).__name__}: {e}")
        return _finalize_facts(facts)

    # ---- models ----
    try:
        results = ModelRouter().run_all(
            data,
            profile,
            valuation_cutoff=valuation_cutoff,
            qualification_context=qualification_context,
            qualified_snapshot=qualified_snapshot,
        )
    except Exception as e:  # noqa: BLE001
        facts.notes.append(f"router failed: {type(e).__name__}: {e}")
        return _finalize_facts(facts)

    rd = results.get("ReverseDCF")
    if rd is None:
        # The router declined. Record *why*, and probe the model directly so the
        # decline can be verified as "refused for the right reason" rather than
        # merely "never asked".
        facts.rd_routed_out = "ReverseDCF" in facts.not_applicable_models
        if facts.rd_routed_out:
            reasons = _g(profile, "not_applicable_reasons") or {}
            if isinstance(reasons, dict):
                facts.rd_routed_out_reason = str(reasons.get("ReverseDCF") or "")
            else:
                facts.rd_routed_out_reason = str(reasons)
        try:
            from models.reverse_dcf import ReverseDCFModel

            probe = ReverseDCFModel().run(data, profile)
            facts.rd_direct_status = _g(_g(probe, "status"), "value")
            facts.rd_direct_notes = list(_g(probe, "notes") or [])
            # Capture what the direct probe actually computed, so a routed-out
            # ticker that *would* have solved is visible rather than opaque.
            facts.rd_direct_value_per_share = _num(_g(probe, "value_per_share"))
            pbd = _g(probe, "breakdown") or {}
            facts.rd_direct_implied_revenue_cagr = _num(pbd.get("implied_revenue_cagr"))
            facts.rd_direct_bound = pbd.get("implied_revenue_cagr_bound")
            facts.rd_direct_breakdown_keys = sorted(pbd.keys())
        except Exception as e:  # noqa: BLE001
            facts.rd_direct_notes = [f"direct probe raised: {type(e).__name__}: {e}"]
    else:
        facts.rd_status = _g(_g(rd, "status"), "value")
        facts.rd_notes = list(_g(rd, "notes") or [])
        facts.rd_value_per_share = _num(_g(rd, "value_per_share"))
        facts.rd_enterprise_value = _num(_g(rd, "enterprise_value"))
        facts.data_quality_score = _g(rd, "data_quality_score")
        bd = _g(rd, "breakdown") or {}
        facts.rd_breakdown_keys = sorted(bd.keys())
        facts.rd_implied_revenue_cagr = _num(bd.get("implied_revenue_cagr"))
        facts.rd_implied_cagr_bound = bd.get("implied_revenue_cagr_bound")
        facts.rd_terminal_growth = _num(bd.get("terminal_growth"))
        facts.rd_wacc = _num(bd.get("wacc"))
        facts.rd_horizon = bd.get("horizon")
        facts.rd_tv_share = _num(bd.get("tv_share") or bd.get("terminal_value_share"))
        facts.rd_growth_band_verdict = bd.get("growth_band_verdict")
        facts.rd_growth_band = bd.get("economic_plausibility_band") or bd.get("growth_band")
        facts.rd_search_band = bd.get("solver_search_band")
        facts.rd_solver_meta = bd.get("solver_meta") or {}
        facts.rd_projection_vs_reported_fcf = bd.get("projection_vs_reported_fcf") or {}
        facts.rd_base_fcf = _num(bd.get("base_fcf"))
        facts.rd_base_revenue = _num(bd.get("base_revenue"))
        facts.rd_wacc_clamped = bool(bd.get("wacc_clamped"))
        facts.rd_wacc_raw = _num(bd.get("wacc_raw"))
        facts.rd_wacc_clamp_reason = bd.get("wacc_clamp_reason")
        facts.rd_fcf_base_quality = bd.get("fcf_base_quality") or {}
        facts.rd_fcf_source = bd.get("fcf_source")
        facts.currency_mismatch = list(bd.get("currency_mismatch") or [])
        # T23: the economic gate, eligibility gate and evidence gate are
        # serialized, not inferred from the solver status.
        facts.rd_economic_validity = dict(bd.get("economic_validity") or {})
        facts.rd_solved_eligibility = dict(bd.get("solved_eligibility") or {})
        facts.rd_evidence_qualification = dict(
            bd.get("evidence_qualification") or {}
        )
        facts.rd_financial_qualification = dict(
            bd.get("financial_qualification") or {}
        )
        facts.model_version = _g(rd, "model_name")
        facts.config_version = _g(mkt, "currency")
        _ev = bd.get("evidence_qualification") or {}
        facts.evidence_fingerprint = (
            _ev.get("fingerprint") if isinstance(_ev, dict) else None
        )

    dcf = results.get("DCF")
    if dcf is not None:
        facts.dcf_status = _g(_g(dcf, "status"), "value")
        facts.dcf_value_per_share = _num(_g(dcf, "value_per_share"))
        facts.dcf_enterprise_value = _num(_g(dcf, "enterprise_value"))
        bd = _g(dcf, "breakdown") or {}
        facts.dcf_wacc = _num(bd.get("wacc"))

    # ---- beta chain: raw -> adjusted -> used, recorded separately ----
    try:
        from valuation.wacc import resolve_effective_beta

        eb = resolve_effective_beta(data, _g(dcf, "breakdown") if dcf else None)
        facts.beta_raw = _num(eb.beta_raw)
        facts.beta_adjusted = _num(eb.beta_adjusted)
        facts.beta_used = _num(eb.beta)
        facts.beta_floor_applied = eb.floor_applied
        facts.beta_source = eb.source
        facts.beta_chain_explain = eb.explain()
    except Exception as e:  # noqa: BLE001
        facts.notes.append(f"beta resolution failed: {type(e).__name__}: {e}")

    mkt = _g(data, "market")
    windows = _g(mkt, "beta_windows") or {}
    if isinstance(windows, dict):
        facts.beta_windows = {str(k): _num(v) for k, v in windows.items() if v is not None}
    vals = [v for v in facts.beta_windows.values() if v is not None]
    facts.beta_dispersion = (max(vals) - min(vals)) if len(vals) >= 2 else None
    try:
        from valuation.wacc import _beta_uncertainty_label

        facts.beta_uncertainty = _beta_uncertainty_label(facts.beta_dispersion)
    except Exception:  # noqa: BLE001
        facts.beta_uncertainty = None
    prov = _g(mkt, "beta_provenance") or {}
    if isinstance(prov, dict):
        # Date alignment is proven by the window bounds + benchmark + sample
        # size, not by a single "as_of" field.
        _spec_bits = [
            str(prov.get("window_label") or ""),
            f"{prov.get('window_start')}..{prov.get('window_end')}"
            if prov.get("window_start") or prov.get("window_end") else "",
            f"vs {prov.get('benchmark')}" if prov.get("benchmark") else "",
            f"n={prov.get('n_observations')}" if prov.get("n_observations") is not None else "",
            str(prov.get("price_basis") or ""),
        ]
        _spec = ", ".join(b for b in _spec_bits if b)
        facts.beta_window_spec = _spec or None
        facts.beta_as_of = str(prov.get("window_end") or "") or None
        facts.beta_benchmark = str(prov.get("benchmark") or "") or None
        facts.beta_n_observations = prov.get("n_observations")
        facts.beta_missing_periods = prov.get("missing_periods")
        facts.beta_verified = prov.get("verified")
    facts.risk_free_rate = _num(_g(mkt, "risk_free_rate"))
    facts.equity_risk_premium = _num(_g(mkt, "equity_risk_premium"))
    _dcf_bd = _g(dcf, "breakdown") if dcf is not None else None
    # ``breakdown`` is a plain dict; ``wacc_breakdown`` inside it is a dataclass.
    _wb = _dcf_bd.get("wacc_breakdown") if isinstance(_dcf_bd, dict) else None
    if _wb is not None:
        facts.risk_free_rate = facts.risk_free_rate or _num(_g(_wb, "risk_free_rate"))
        facts.equity_risk_premium = facts.equity_risk_premium or _num(
            _g(_wb, "equity_risk_premium"))
        facts.cost_of_equity = _num(_g(_wb, "cost_of_equity"))
        # The WACC breakdown carries the *authoritative* beta chain; prefer it
        # over the standalone resolver so the audit sees what actually priced.
        facts.beta_raw = _num(_g(_wb, "beta_raw")) or facts.beta_raw
        facts.beta_adjusted = _num(_g(_wb, "beta_adjusted")) or facts.beta_adjusted
        facts.beta_used = _num(_g(_wb, "beta")) or facts.beta_used
        facts.beta_selected = _num(_g(_wb, "beta_selected"))
        facts.beta_bottom_up = _num(_g(_wb, "beta_bottom_up"))
        facts.beta_shrinkage = _num(_g(_wb, "beta_shrinkage"))
        facts.beta_selection_method = _g(_wb, "beta_selection_method")
        facts.beta_blume_adjusted = _num(_g(_wb, "beta_blume_adjusted"))

    recon = _g(data, "reconciliation")
    if recon is not None:
        mism = _g(recon, "mismatches") or []
        facts.reconciliation_mismatches = [
            str(_g(m, "name") or m) for m in mism
        ]

    return _finalize_facts(
        facts,
        trusted=getattr(rd, "_qualification_authority", None),
    )


__all__ = ["TickerFacts", "collect"]
