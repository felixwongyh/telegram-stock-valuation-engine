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
from dataclasses import asdict, dataclass, field
from typing import Any, Optional

from analysis.final_qualification import (
    FinalStatus,
    evaluate_final_qualification,
)
from benchmark.registry import BY_TICKER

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
#: A mathematically solved result that failed a mandatory production gate
#: (M1–M5 evidence, verified price basis). It is not a solve.
UNQUALIFIED = FinalStatus.UNQUALIFIED.value
#: A pre-contract cached record that cannot be requalified. It is explicitly
#: legacy, never silently promoted.
LEGACY_UNQUALIFIED = FinalStatus.LEGACY_UNQUALIFIED.value

_STATUS_MAP = {
    "Solved": SOLVED,
    "No Solution In Range": NO_SOLUTION,
    "Insufficient Data": DATA_ERROR,
    "Infeasible Assumptions": NO_SOLUTION,
    # Finite inputs whose projection overflowed to inf/nan: no meaningful EV
    # exists to invert, so this is a data failure - not "no root" (Session #52).
    "Data Quality Error (Non-Finite Projection)": DATA_ERROR,
    # Finite inputs whose FCF definitions do not reconcile: no defensible SOLVED
    # result, but not a numerical-domain failure either.
    "Data Inconsistent (FCF Caliber)": DATA_ERROR,
    # T37 R-3: split refusal taxonomy. The final disposition is unchanged
    # (DATA_ERROR — none of these is a solve), but the solver-status label now
    # names the true cause instead of implying data corruption.
    "FCF Reconciliation Uncertainty (Projection vs Reported)": DATA_ERROR,
    "Negative Base FCF (CapEx/Investment Cycle)": DATA_ERROR,
    "Historical Input Unverified (Unreconciled or Missing)": DATA_ERROR,
    "Non-Finite Projection (Numerical Domain)": DATA_ERROR,
    # T39 A-2 / T41 RA-3: bound evidence no longer matches the data (digest /
    # attestation / source identity / bound input). Data failure, never a solve.
    "Evidence Mismatch (Digest/Attestation/Identity)": DATA_ERROR,
    # T41 RA-1: debt/cash not source-qualified against SEC balance-sheet facts.
    "Debt/Cash Source Unverified (No Reconciled SEC Balance Sheet)": DATA_ERROR,
    # T357: statements and quote describe different company instants (stale
    # financials, or a share caliber the market does not price). A data failure:
    # never a solve, and never "no root in range".
    "Data Authenticity Unverified (Financials, Share Caliber, Net Debt or TTM Construction)": DATA_ERROR,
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
    #: Full T23 final-qualification contract (gates, blockers, schema). The
    #: final_status above is derived from this object, never from rd_status.
    qualification: dict[str, Any] = field(default_factory=dict)
    #: T25: implied/solver outputs are diagnostic unless final_status == SOLVED.
    qualified_outputs: bool = False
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
    """Authoritative final status for one fact row.

    The solver status is an input, not a decision. This function delegates to
    the single final qualification engine, so a cached/serialized record cannot
    be promoted to SOLVED by a reporting-layer mapping. A pre-contract record
    is requalified from complete fields when possible; otherwise it is
    LEGACY_UNQUALIFIED.
    """
    status = facts.get("rd_status")
    if status is not None and status not in _STATUS_MAP:
        raise ValueError(f"unmapped rd_status: {status!r}")
    qualification = evaluate_final_qualification(facts)
    return qualification.final_status, qualification.reason_text()


def build_entry(ticker: str, facts: dict[str, Any]) -> TickerReport:
    entry = BY_TICKER.get(ticker)
    meta = facts.get("rd_solver_meta") or {}
    status, reason = _final_status(facts, entry)
    qualification = evaluate_final_qualification(facts)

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
        qualification=qualification.as_dict(),
        qualified_outputs=(status == SOLVED),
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
    "APPROXIMATE", "SHARE_BASIS_BLOCKED", "UNQUALIFIED", "LEGACY_UNQUALIFIED",
]
