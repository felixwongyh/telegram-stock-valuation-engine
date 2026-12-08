"""Master Validation §14 report: one explicit final status per ticker.

The benchmark stores 86 raw fields per ticker; §14 asks for a different, fixed
set of *reported* fields under a fixed vocabulary. This module is the single
translation layer, so the report never has to guess what a ``None`` meant.

Two invariants it enforces:

* **§1.1** every ticker has an explicit final status. A ticker the router
  declined is ``MODEL_NOT_APPLICABLE`` - not blank. Blank is reserved for a
  genuine data failure, and even then the reason is stated.
* **§9** the report separates *code* changes from *market-data* changes. Each
  entry records the snapshot id and the risk-free rate it used, so two runs can
  be compared without re-reading the market.

Statuses are derived from the recorded facts, never invented: an unmapped
combination raises rather than defaulting to a comfortable label.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import asdict, dataclass, field
from typing import Any, Optional

from benchmark.registry import BY_TICKER
from config import GrowthBandVerdict

# ---- final status vocabulary (§1.1) --------------------------------------
SOLVED = "SOLVED"
NO_SOLUTION = "NO_SOLUTION_MATHEMATICAL"      # math says no root in range
DATA_ERROR = "DATA_ERROR"                    # inputs unusable / fetch failed
MODEL_NOT_APPLICABLE = "MODEL_NOT_APPLICABLE"  # correct decline, wrong model
NON_CONVERGENT = "NON_CONVERGENT"            # root exists but bar not met
MULTIPLE_ROOTS = "MULTIPLE_ROOTS"            # ambiguous, not a unique answer
OUT_OF_BAND = "SOLVED_OUTSIDE_ECONOMIC_BAND"  # solved but economically absurd
# The share-count basis cannot be shown to match the quoted price, so per-share
# output is withheld. This is a *data-identity* block, not a math outcome: the
# solver may have converged. It must never be folded into NO_SOLUTION (which
# claims "no root in range") or DATA_ERROR (which claims the fetch failed).
SHARE_BASIS_BLOCKED = "SHARE_BASIS_BLOCKED"
#: A solve that converged but rests on a cash-flow base the solver itself
#: flagged unreliable. Distinct from OUT_OF_BAND (economics implausible) and
#: from DATA_ERROR (inputs unusable): the number exists but must not be read as
#: a normal valuation conclusion.
DATA_QUALITY_WARNING = "DATA_QUALITY_WARNING"
#: A produced number the model declined to stand behind: either a converged
#: solve that failed the SOLVED eligibility gate, or a diagnostic/approximate
#: figure (e.g. peer multiple, unit economics). Distinct from SOLVED (not a
#: promise), NO_SOLUTION (a root *was* found) and DATA_ERROR (the inputs were
#: usable enough to produce a figure). Fail-closed default for "a number exists
#: but it is not a solve".
APPROXIMATE = "APPROXIMATE"

_STATUS_MAP = {
    "Solved": SOLVED,
    "No Solution In Range": NO_SOLUTION,
    "Insufficient Data": DATA_ERROR,
    "Infeasible Assumptions": NO_SOLUTION,
    # Finite inputs whose projection overflowed to inf/nan: no meaningful EV
    # exists to invert, so this is a data failure - not "no root" (Session #52).
    "Data Quality Error (Non-Finite Projection)": DATA_ERROR,
    "Multiple Roots In Range": MULTIPLE_ROOTS,
    "Non-Monotonic Objective": NON_CONVERGENT,
    "Flat Objective (No Sensitivity)": NON_CONVERGENT,
    "Share Basis Unverified": SHARE_BASIS_BLOCKED,
    # A market snapshot dated after the cutoff, stale, or with a future share
    # count: a data-identity block on the price basis (T18-A05), same class as a
    # share-basis block — never SOLVED, never "no root".
    "Price Basis Unverified": SHARE_BASIS_BLOCKED,
    # A converged solve that failed the SOLVED eligibility gate, or a diagnostic
    # figure the model itself declined to stand behind. It must never be reported
    # as SOLVED, but it is also not a fetch failure or a "no root" verdict, so it
    # gets its own non-solving status. Previously unmapped, so any Approximate
    # result made the report *raise* (T16-03 exposed this: the currency guard
    # demotes to Approximate, and the report crashed on it).
    "Approximate": APPROXIMATE,
    # The solver declined because the model does not apply to this business
    # (eligibility clause 4). A correct decline, not a data error.
    "Model Not Applicable (Eligibility)": MODEL_NOT_APPLICABLE,
}


@dataclass
class TickerReport:
    """The §14 field set for one ticker."""

    ticker: str
    company_name: Optional[str]
    business_identity: Optional[str]
    model_route: Optional[str]
    data_snapshot_id: str
    data_quality_status: str
    wacc: Optional[float]
    normalized_fcf: Optional[float]
    beta_used: Optional[float]
    beta_source: Optional[str]
    risk_free_rate: Optional[float]
    implied_revenue_cagr: Optional[float]
    terminal_growth: Optional[float]
    solver_status: Optional[str]
    root_count: int
    relative_residual: Optional[float]
    final_status: str
    final_status_reason: str
    nwc_estimator_method: Optional[str] = None
    nwc_confidence: Optional[str] = None
    growth_band: Optional[str] = None
    #: T18-A07: the price-basis qualification of the ticker's quote
    #: (qualified / unverifiable / blocked / not_applicable) and the genuine
    #: quote instant, so a §14 row states whether its price basis was verified
    #: instead of implying a verified price that was never checked.
    price_qualification: Optional[str] = None
    price_timestamp: Optional[str] = None
    #: True when the reported WACC is a guard-rail clamp, not a model output.
    #: A clamp means the cost of capital was forced into [min_wacc, max_wacc];
    #: the valuation is then driven by the band edge, which the reader must know.
    wacc_clamped: bool = False
    wacc_raw: Optional[float] = None
    wacc_clamp_reason: Optional[str] = None
    #: Evidence for a DATA_QUALITY_WARNING (reason + the inputs that decided it)
    #: and the FCF convention used. A warning without its evidence is an
    #: unfalsifiable claim, so these travel with the status.
    fcf_base_quality: dict[str, Any] = field(default_factory=dict)
    fcf_source: Optional[str] = None
    extras: dict[str, Any] = field(default_factory=dict)


def snapshot_id(facts: dict[str, Any]) -> str:
    """Stable id of the *market snapshot* a run consumed.

    Hashes only market-wide inputs that moved between runs - the risk-free rate
    and the run's as-of date - so every ticker in one run shares an id, and two
    runs differing only by market data are distinguishable from code drift (§9).
    Per-ticker values (price, beta) are deliberately excluded: they belong to the
    ticker, not to the snapshot.
    """
    basis = {
        "as_of": facts.get("data_as_of") or facts.get("beta_as_of"),
        "rfr": facts.get("risk_free_rate"),
    }
    blob = json.dumps(basis, sort_keys=True, default=str)
    return "snap-" + hashlib.sha256(blob.encode()).hexdigest()[:12]


def _run_snapshot_id(raw: dict[str, dict[str, Any]]) -> str:
    """One snapshot id for the whole run.

    A ticker the router declined never read the risk-free rate, so its own
    ``risk_free_rate`` is ``None``. Hashing per ticker would then split a single
    run into two ids and defeat the purpose. The run-level value is the rate the
    tickers that *did* price actually used, so it is taken from the non-null
    majority.
    """
    rates = [v.get("risk_free_rate") for v in raw.values()
             if v.get("risk_free_rate") is not None]
    as_of = next(
        (v.get("data_as_of") or v.get("beta_as_of") for v in raw.values()
         if (v.get("data_as_of") or v.get("beta_as_of"))),
        None,
    )
    return snapshot_id({"risk_free_rate": max(set(rates), key=rates.count) if rates else None,
                        "data_as_of": as_of})


def _final_status(facts: dict[str, Any], entry: Any) -> tuple[str, str]:
    """Derive the explicit final status plus a human reason. Never blank."""
    raw = facts.get("rd_status")

    # T17: a routed-out name must never carry a solver status. If both are set
    # the record is internally contradictory; the routing decision is the
    # conservative reading, so honour it rather than reporting a solve for a
    # business the classifier already declined.
    if facts.get("rd_routed_out") and raw is not None:
        reason = facts.get("rd_routed_out_reason") or "routed out by classifier"
        bt = facts.get("business_type") or "unknown business type"
        return (
            MODEL_NOT_APPLICABLE,
            f"reverse DCF not applicable ({bt}); {reason}",
        )

    if facts.get("fetch_error"):
        kind = facts.get("failure_kind")
        label = f"[{kind}] " if kind else ""
        return DATA_ERROR, f"fetch failed: {label}{facts['fetch_error']}"

    if raw is None:
        # Router declined. This is the §1.1 hole: None must not be reported as
        # "nothing to say".
        if facts.get("rd_routed_out"):
            reason = facts.get("rd_routed_out_reason") or "routed out by classifier"
            bt = facts.get("business_type") or "unknown business type"
            return (
                MODEL_NOT_APPLICABLE,
                f"reverse DCF not applicable ({bt}); {reason}",
            )
        if entry is not None and not entry.expect_applicable:
            bt = facts.get("business_type") or "unknown business type"
            return MODEL_NOT_APPLICABLE, f"not applicable by registry ({bt})"
        return DATA_ERROR, "no reverse-DCF status and no recorded routing reason"

    mapped = _STATUS_MAP.get(raw)
    if mapped is None:
        raise ValueError(f"{facts.get('ticker')}: unmapped rd_status {raw!r}")

    meta = facts.get("rd_solver_meta") or {}
    rr = meta.get("relative_residual")

    # T16-03: a dataset mixing currencies cannot yield a meaningful per-share
    # valuation - the price and the cash flows are in different units. The
    # solver already demotes this, but the report is the last line of defence:
    # never report SOLVED when the currencies disagree, whatever the upstream
    # status says.
    currency_mismatch = facts.get("currency_mismatch") or []
    if currency_mismatch:
        return DATA_ERROR, (
            f"mixed currencies {sorted(currency_mismatch)}; price and financial "
            "statements are not in the same unit, so no per-share valuation is valid"
        )

    # T18-A07: a reverse DCF solves for the growth that justifies the price, so a
    # provably future/stale quote (price_qualification == "blocked") makes the
    # implied growth — and any SOLVED built on it — invalid. The solver already
    # demotes this, but the report is the last line of defence: never report
    # SOLVED for a price basis we refused to trust, whatever the upstream status
    # says. (UNVERIFIABLE is not a proven violation, so it is carried on the row
    # for transparency but does not by itself demote a solve.)
    if facts.get("price_qualification") == "blocked":
        return DATA_ERROR, (
            "price basis is a definite violation (future/stale quote); "
            "a reverse-DCF solve against it is not a valid valuation"
        )

    if mapped == SOLVED:
        if meta.get("multiple_roots"):
            return MULTIPLE_ROOTS, "multiple roots detected in range"
        # T17: convergence must be a recorded ``True``, not merely "not False".
        # ``converged is False`` let ``0``, ``""`` and the string ``"false"``
        # through - every one of them a fail-open path to SOLVED.
        if meta.get("converged") is not True:
            return NON_CONVERGENT, "solver did not record convergence"
        # T17: a missing residual is not a passing residual. The old ``rr is not
        # None`` guard skipped the finiteness test when the residual was absent,
        # so an unrecorded residual was reported SOLVED.
        if not isinstance(rr, (int, float)) or isinstance(rr, bool) or not math.isfinite(rr):
            return DATA_ERROR, f"relative residual {rr!r} is not a finite number"
        verdict = facts.get("rd_growth_band_verdict")
        # Compare against the *enum values the solver actually stores*
        # (``SOLVED_OUTSIDE_BASE_BAND`` ...), not the short suffixes. The two
        # vocabularies drifted once already: a short-string compare here left
        # every out-of-band solve reported as plain SOLVED.
        if verdict in (
            GrowthBandVerdict.OUTSIDE_BASE_BAND.value,
            GrowthBandVerdict.EXTREME_GROWTH.value,
        ):
            return OUT_OF_BAND, "solved, but implied growth is economically implausible"
        if verdict == GrowthBandVerdict.DATA_QUALITY_WARNING.value:
            return DATA_QUALITY_WARNING, "solved, but the cash-flow base is unreliable"
        # T16-01: fail closed. Only the single verdict that *affirmatively*
        # states "unique root inside the plausible band" may be reported SOLVED.
        # Everything else - the two no-root verdicts, an unknown string, a
        # missing verdict - must not inherit SOLVED by falling off the end of
        # this function. The old ``return SOLVED`` default made every future
        # verdict a silent false solve.
        if verdict != GrowthBandVerdict.WITHIN_BASE_BAND.value:
            return DATA_ERROR, (
                f"solver reported Solved but growth-band verdict {verdict!r} is "
                "not an affirmative in-band solve; refusing to report SOLVED"
            )
        # An implied growth rate is the whole output of a reverse DCF. If it is
        # missing or non-finite there is no valuation to report, in-band verdict
        # or not (T16-01: NaN/Inf/missing CAGR must never be SOLVED).
        cagr = facts.get("rd_implied_revenue_cagr")
        # Reject non-numeric types outright: a numeric *string* is invalid
        # report-layer state, not a number, and must not be coerced into one.
        cagr_finite = (
            isinstance(cagr, (int, float))
            and not isinstance(cagr, bool)
            and math.isfinite(cagr)
        )
        if not cagr_finite:
            return DATA_ERROR, f"implied revenue CAGR {cagr!r} is not a finite number"
        return SOLVED, "unique root inside the price residual bar"

    return mapped, f"solver reported {raw!r}"


def build_entry(ticker: str, facts: dict[str, Any]) -> TickerReport:
    entry = BY_TICKER.get(ticker)
    meta = facts.get("rd_solver_meta") or {}
    status, reason = _final_status(facts, entry)

    nwc = facts.get("nwc_shadow") or {}

    return TickerReport(
        ticker=ticker,
        company_name=facts.get("company_name") or (entry.company if entry else None),
        business_identity=facts.get("business_type"),
        model_route=facts.get("expected_route") or (entry.expected_route if entry else None),
        data_snapshot_id=snapshot_id(facts),
        data_quality_status=(
            "DATA_ERROR" if facts.get("fetch_error")
            else ("WARN" if facts.get("validation_warnings") else "OK")
        ),
        wacc=facts.get("rd_wacc") or facts.get("dcf_wacc"),
        wacc_clamped=bool(facts.get("rd_wacc_clamped")),
        wacc_raw=facts.get("rd_wacc_raw"),
        wacc_clamp_reason=facts.get("rd_wacc_clamp_reason"),
        fcf_base_quality=facts.get("rd_fcf_base_quality") or {},
        fcf_source=facts.get("rd_fcf_source"),
        normalized_fcf=facts.get("rd_base_fcf"),
        beta_used=facts.get("beta_used"),
        beta_source=facts.get("beta_source"),
        risk_free_rate=facts.get("risk_free_rate"),
        implied_revenue_cagr=facts.get("rd_implied_revenue_cagr"),
        terminal_growth=facts.get("rd_terminal_growth"),
        solver_status=(
            facts.get("rd_status")
            or ("MODEL_NOT_APPLICABLE" if status == MODEL_NOT_APPLICABLE else None)
        ),
        root_count=meta.get("n_roots_detected", 0),
        relative_residual=meta.get("relative_residual"),
        final_status=status,
        final_status_reason=reason,
        nwc_estimator_method=nwc.get("method") or facts.get("nwc_estimator_method"),
        nwc_confidence=nwc.get("confidence") or facts.get("nwc_confidence"),
        growth_band=facts.get("rd_growth_band_verdict"),
        price_qualification=facts.get("price_qualification"),
        price_timestamp=facts.get("price_timestamp"),
    )


def build_report(raw: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Full report plus a status tally that must sum to the ticker count."""
    run_id = _run_snapshot_id(raw)
    entries = [build_entry(t, raw[t]) for t in sorted(raw)]
    for e in entries:
        e.data_snapshot_id = run_id
    tally: dict[str, int] = {}
    for e in entries:
        tally[e.final_status] = tally.get(e.final_status, 0) + 1

    total = sum(tally.values())
    if total != len(raw):
        raise AssertionError(
            f"status tally {total} != ticker count {len(raw)}: {tally}"
        )
    blank = [e.ticker for e in entries if not e.final_status]
    if blank:
        raise AssertionError(f"tickers without a final status: {blank}")

    return {
        "ticker_count": len(raw),
        "status_tally": tally,
        "snapshot_id": run_id,
        "entries": [asdict(e) for e in entries],
    }


__all__ = [
    "TickerReport", "build_report", "build_entry", "snapshot_id",
    "SOLVED", "NO_SOLUTION", "DATA_ERROR", "MODEL_NOT_APPLICABLE",
    "NON_CONVERGENT", "MULTIPLE_ROOTS", "OUT_OF_BAND", "DATA_QUALITY_WARNING",
    "APPROXIMATE", "SHARE_BASIS_BLOCKED",
]
