"""analysis/price_basis_qualification.py — Price-Basis Qualification (T18-A05).

A per-share valuation divides an equity value by a share count and compares the
quotient to a market price. That comparison is only meaningful when the price and
the share count describe the *same company at the same instant*. The share-class
gate (:mod:`data.share_class`) already refuses a per-share figure when the count
and the price are in different *classes* or units. This module closes the
*remaining* gap the share-class gate cannot see: **temporal** validity.

Governing principle: 宁可少一只 SOLVED，也不能多一只错误的 SOLVED. This gate
never upgrades a status and never assigns SOLVED. It can only **withhold** a
per-share figure whose market basis cannot be shown to be valid for the
valuation snapshot.

Scope, stated plainly
---------------------
This is NOT SEC filing evidence and must not be forced through the M1–M4 chain.
A market observation is a different kind of fact. The checks here are only the
ones a market snapshot can actually answer:

* **future price** — the quote is dated after the valuation cutoff (look-ahead);
* **stale price** — the quote is older than the documented freshness window;
* **future share count** — the share count's effective date is after the cutoff.

When the required timestamp is *absent* (the Yahoo client in this repo exposes no
reliable quote timestamp, and the market-implied share count carries no date),
the gate does not silently pass: it records ``UNVERIFIABLE`` so the omission is
explicit and auditable. Absence is *recorded*, not *blocking*: a live quote is
legitimately timestamp-less here, and blocking every live valuation would be a
regression, not a safeguard. The gate blocks only on a **definite** violation
(a dated future/stale quote, a dated future share count). A gate that fabricated
a timestamp would defeat its own purpose, so absence is surfaced, never invented.

The currency (price vs cash-flow) and mixed-currency checks already live in the
T16-03/T17 guard (``quality.mixed_currencies`` -> eligibility clause -> report),
so they are deliberately NOT re-implemented here. Market-cap ``= price x shares``
is *computed* internally in the provider and so is tautologically consistent;
re-checking it would only mis-fire on synthetic test fixtures, so it is out of
scope.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Any, Dict, List, Optional


class PriceBasisStatus(str, Enum):
    """Whether a market snapshot may support a per-share figure."""

    CONSISTENT = "consistent"           # basis verified (timestamps present & valid)
    UNVERIFIABLE = "unverifiable"       # a required timestamp is missing (recorded, not blocking)
    PRICE_FUTURE = "price_future"       # quote dated after the cutoff (look-ahead)
    PRICE_STALE = "price_stale"         # quote older than the freshness window
    SHARE_FUTURE = "share_future"       # share-count date after the cutoff
    EVIDENCE_UNTRUSTED = "evidence_untrusted"  # a supplied timestamp cannot be trusted


class PriceBasisReason(str, Enum):
    """Machine-readable reason code. Every blocking code is distinct."""

    CONSISTENT = "consistent"
    PRICE_TIMESTAMP_MISSING = "price_timestamp_missing"
    SHARE_DATE_MISSING = "share_count_date_missing"
    PRICE_AFTER_CUTOFF = "price_after_cutoff"
    PRICE_BEFORE_STALE_WINDOW = "price_before_stale_window"
    SHARE_AFTER_CUTOFF = "share_after_cutoff"
    PRICE_OR_SHARES_INVALID = "price_or_shares_invalid"
    PRICE_TIMESTAMP_UNTRUSTED = "price_timestamp_untrusted"
    SHARE_DATE_UNTRUSTED = "share_count_date_untrusted"
    AS_OF_UNTRUSTED = "market_as_of_untrusted"


#: Default freshness window. Generous on purpose: the gate must fire on a clearly
#: stale snapshot, never on a normal market holiday. Overridable per call.
DEFAULT_STALE_WINDOW = timedelta(days=7)

#: Tolerance for a future-dated quote: clock skew between the provider's stamp
#: and our cutoff is not look-ahead. Only a quote meaningfully past the cutoff is
#: treated as future information.
DEFAULT_FUTURE_TOLERANCE = timedelta(hours=1)


@dataclass
class PriceBasisAssessment:
    """Outcome of qualifying a market snapshot for a valuation."""

    status: PriceBasisStatus
    reason_code: PriceBasisReason = PriceBasisReason.CONSISTENT
    reasons: List[str] = field(default_factory=list)
    #: True when a per-share figure must be withheld for this snapshot.
    blocks_per_share: bool = False
    #: Timestamp the assessment was made against. None means "live" (no cutoff
    #: supplied); temporal checks then only fire on clearly future quotes.
    valuation_cutoff: Optional[datetime] = None
    price_timestamp: Optional[datetime] = None
    share_effective_date: Optional[datetime] = None
    stale_window: timedelta = DEFAULT_STALE_WINDOW

    def note(self) -> Optional[str]:
        if not self.blocks_per_share:
            return None
        return "price-basis gate: " + "；".join(self.reasons)

    def describe(self) -> Dict[str, Any]:
        """JSON-safe, machine-readable verdict for consumers and audit."""
        return {
            "gate_status": self.status.value,
            "reason_code": self.reason_code.value,
            "blocks_per_share": self.blocks_per_share,
            "reason": self.note(),
            "reasons": list(self.reasons),
            "valuation_cutoff": _iso(self.valuation_cutoff),
            "price_timestamp": _iso(self.price_timestamp),
            "share_effective_date": _iso(self.share_effective_date),
            "stale_window_days": self.stale_window.total_seconds() / 86400.0,
        }


def _iso(value: Optional[datetime]) -> Optional[str]:
    return value.isoformat() if isinstance(value, datetime) else None


def _as_utc(value: Any) -> Optional[datetime]:
    """Coerce a *trustworthy* timestamp to an aware UTC datetime, or None.

    Backwards-compatible thin wrapper over :func:`_coerce_ts` that discards the
    untrusted flag. Callers inside the gate use :func:`_coerce_ts` so a supplied
    but untrusted value blocks rather than being read.
    """
    return _coerce_ts(value)[0]


def _coerce_ts(value: Any) -> tuple[Optional[datetime], bool]:
    """Return ``(utc_datetime | None, untrusted)`` for an evidence timestamp.

    Only an *exact* ``datetime`` is trusted. Its ``replace``/``astimezone`` cannot
    be overridden, so the instant it reports is the instant it holds. A
    ``datetime`` subclass is refused (``untrusted=True``) without calling any of
    its methods: a subclass can lie in ``astimezone``/``replace`` or in the
    comparison operators the temporal checks rely on, which would let a future
    quote certify as in-window (T18-A09 F-01).

    An exact ``datetime`` may still carry an attacker-supplied ``tzinfo``; the
    ``astimezone`` normalisation below *does* invoke that ``tzinfo``, so its
    ``utcoffset``/``dst`` can raise any exception type (``RuntimeError``,
    ``TypeError``, …), not just the three the interpreter raises for an
    out-of-range offset. Any such exception is caught and mapped to
    ``untrusted=True`` (T18-A11): an ordinary failure to convert evidence must
    never escape the gate and let a consumer treat the price as unqualified-but-
    printable. ``BaseException`` (``KeyboardInterrupt``/``SystemExit``) is
    deliberately not caught.

    An ISO-8601 string is parsed to an exact ``datetime`` first. Only an *exact*
    ``str`` is accepted: a ``str`` subclass can override ``strip``/``replace``
    and raise, so it is refused as untrusted without invoking those methods.
    ``None`` / unparseable input is *absent* (``(None, False)``), which the gate
    records as UNVERIFIABLE — absence is not untrustworthiness.
    """
    if value is None:
        return None, False
    if isinstance(value, datetime):
        if type(value) is not datetime:
            return None, True
        dt = value
    elif isinstance(value, str):
        if type(value) is not str:
            return None, True
        try:
            text = value.strip()
        except Exception:
            return None, True
        if not text:
            return None, False
        try:
            dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return None, False
        except Exception:
            return None, True
    else:
        return None, False
    try:
        if dt.tzinfo is None:
            return dt.replace(tzinfo=timezone.utc), False
        return dt.astimezone(timezone.utc), False
    except Exception:
        return None, True


class CutoffError(ValueError):
    """Raised when a supplied valuation cutoff is not a canonical UTC instant.

    A cutoff is a *decision input*, not a display value: it decides whether a
    quote is future/stale. A naive, non-UTC-tz, string or ``datetime``-subclass
    cutoff can move that decision (a subclass ``astimezone`` can shift a future
    quote into the past). Such a value is refused outright rather than coerced —
    the same fail-closed stance the M4 resolver takes for SEC evidence. See
    T18-A08 design §1.
    """


def canonical_utc_cutoff(value: Any) -> datetime:
    """Return ``value`` as a canonical-UTC ``datetime``, or raise ``CutoffError``.

    Accepted: an *exact* ``datetime`` (never a subclass) whose ``tzinfo`` **is**
    the canonical ``datetime.timezone.utc`` singleton. It is already a UTC
    instant, so no conversion is applied — the value is rebuilt from integer
    components so no subclass survives.

    Rejected (distinct message each): ``None``, naive ``datetime``, a ``date``,
    a string, a non-UTC tz (``ZoneInfo`` or fixed offset), and a ``datetime``
    subclass. No method of the supplied tzinfo is ever called (identity check
    only), so a forged tz cannot influence the result.
    """
    if value is None:
        raise CutoffError("valuation cutoff is required but was None")
    if isinstance(value, datetime) and type(value) is not datetime:
        raise CutoffError(
            f"valuation cutoff is a datetime subclass ({type(value).__name__}); "
            "only an exact datetime is trusted"
        )
    if not isinstance(value, datetime):
        raise CutoffError(
            f"valuation cutoff must be a datetime, got {type(value).__name__}"
        )
    if value.tzinfo is None:
        raise CutoffError(
            "valuation cutoff is naive (no tzinfo); supply an aware UTC datetime"
        )
    if value.tzinfo is not timezone.utc:
        raise CutoffError(
            "valuation cutoff tzinfo is not the canonical datetime.timezone.utc "
            f"({value.tzinfo!r}); supply UTC — it is never converted"
        )
    return datetime(
        value.year, value.month, value.day,
        value.hour, value.minute, value.second, value.microsecond,
        tzinfo=timezone.utc,
    )


def live_valuation_cutoff() -> datetime:
    """The ONE sanctioned live clock read: ``datetime.now(UTC)`` as canonical UTC.

    Production orchestration (``ValuationPipeline.run``, benchmark ``collect``)
    calls this exactly once per valuation task and passes the result down. No
    downstream consumer may call it again (T18-A08 design §2).
    """
    return canonical_utc_cutoff(datetime.now(timezone.utc))


def resolve_valuation_cutoff(value: Any = None) -> datetime:
    """Return a canonical cutoff for a consumer boundary.

    * supplied — validated via :func:`canonical_utc_cutoff` (invalid ⇒ raises).
    * ``None`` — a direct/test caller made no task-cutoff claim: capture ONE
      live instant now. This preserves the pre-A08 fail-safe default (the gate
      must bite for a direct caller) while production threads one shared value
      and never reaches this branch. Passing ``None`` straight to
      ``assess_price_basis`` would instead *disable* the temporal check, which is
      exactly the silent bypass A08 closes.
    """
    if value is None:
        return live_valuation_cutoff()
    return canonical_utc_cutoff(value)


def _finite_positive(value: Any) -> bool:
    import math

    try:
        f = float(value)
    except (TypeError, ValueError):
        return False
    return math.isfinite(f) and f > 0.0


def assess_price_basis(
    data: Any,
    *,
    valuation_cutoff: Optional[datetime] = None,
    stale_window: timedelta = DEFAULT_STALE_WINDOW,
    future_tolerance: timedelta = DEFAULT_FUTURE_TOLERANCE,
) -> PriceBasisAssessment:
    """Qualify the market snapshot in ``data`` for a per-share valuation.

    Fail-closed on definite violations (a dated future/stale quote, a dated future
    share count, or a supplied timestamp that is not a trustworthy ``datetime``).
    Explicitly ``UNVERIFIABLE`` when a required timestamp is absent. Never
    fabricates a timestamp, never upgrades a status. A supplied ``valuation_cutoff``
    that is a ``datetime`` subclass or carries a hostile ``tzinfo`` is refused with
    ``CutoffError`` (an exact naive/aware datetime or ISO string is normalised).

    ``data`` is a :class:`data.models.FinancialData`. Only ``data.market`` is read.

    The gate blocks only on a *definite* temporal violation. A model that does not
    use a market price at all (``data`` has no market snapshot, or the snapshot
    lacks a usable price/shares) is **not** blocked here: that is a missing-input
    case the model's own applicability/eligibility check already owns, and this
    gate must never relabel a non-price model's result. Such a case is recorded as
    ``UNVERIFIABLE`` for audit but left non-blocking.
    """
    market = getattr(data, "market", None)
    if market is None:
        return PriceBasisAssessment(
            status=PriceBasisStatus.UNVERIFIABLE,
            reason_code=PriceBasisReason.PRICE_OR_SHARES_INVALID,
            reasons=["no market snapshot on data (price basis not applicable)"],
            blocks_per_share=False,
            valuation_cutoff=valuation_cutoff,
            stale_window=stale_window,
        )

    price = getattr(market, "current_price", None)
    shares = getattr(market, "shares_outstanding", None)

    reasons: List[str] = []
    reason_code = PriceBasisReason.CONSISTENT
    status = PriceBasisStatus.CONSISTENT
    blocks = False

    # --- 0. Basic validity: no usable price/shares => nothing to qualify. ----
    # Non-blocking: absence is the model's applicability concern, not a temporal
    # defect this gate may act on. (The reverse DCF already refuses on a
    # non-finite price/shares before this gate is ever reached.)
    if not _finite_positive(price) or not _finite_positive(shares):
        return PriceBasisAssessment(
            status=PriceBasisStatus.UNVERIFIABLE,
            reason_code=PriceBasisReason.PRICE_OR_SHARES_INVALID,
            reasons=["price or shares missing / non-finite / non-positive"],
            blocks_per_share=False,
            valuation_cutoff=valuation_cutoff,
            stale_window=stale_window,
        )

    # --- 1. Price timestamp: future / stale. ---------------------------------
    # The temporal checks apply ONLY to a genuine quote timestamp. ``market.as_of``
    # is fetch time (utcnow) in this repo, NOT the quote time; judging staleness on
    # it would be tautological (it is "now" at fetch). So when no genuine quote
    # timestamp exists, the price's as-of validity is *unverifiable* — recorded,
    # not silently trusted, and not blocked (a live quote is legitimately
    # timestamp-less here). A future-dated fetch proxy is still a real look-ahead
    # signal and is caught.
    # T18-A13 (B-01): read each evidence attribute exactly once. A duck-typed
    # ``market`` whose ``price_timestamp`` is a side-effecting property could
    # otherwise be read twice — a clean value on the None-check and a future
    # value on the coercion (TOCTOU → QUALIFIED), or a clean value then a raise
    # that escapes the gate. Capturing once makes the value validated identical
    # to the value used for the whole decision.
    _price_ts = getattr(market, "price_timestamp", None)
    _raw_quote_ts = _price_ts if _price_ts is not None else getattr(market, "quote_timestamp", None)
    genuine_ts, price_untrusted = _coerce_ts(_raw_quote_ts)
    proxy_ts, proxy_untrusted = _coerce_ts(getattr(market, "as_of", None))
    # T18-A11 (A10-F03): the fetch proxy must not silently lose its untrusted
    # flag. ``as_of`` is only a look-ahead signal, so a hostile proxy is not
    # itself a quote-timestamp defect — but a supplied-but-untrusted proxy must
    # not be read as ordinary absence. Treat it like an untrusted quote timestamp
    # (block) unless a stronger price defect is already recorded.
    if proxy_untrusted and not price_untrusted:
        blocks = True
        status = PriceBasisStatus.EVIDENCE_UNTRUSTED
        reason_code = PriceBasisReason.AS_OF_UNTRUSTED
        reasons.append(
            "market snapshot timestamp (as_of) is not a trustworthy datetime "
            "(subclass or hostile tzinfo); its instant cannot be verified"
        )

    # A cutoff is a decision input. A *lying* cutoff (a datetime subclass, or a
    # hostile tzinfo) is refused outright rather than coerced: it can move the
    # future/stale decision (T18-A09 F-01 A9). An exact datetime (naive ⇒ UTC per
    # the repo's utcnow convention) or an ISO string is normalised as before, so
    # direct callers keep their existing behaviour.
    cutoff: Optional[datetime] = None
    if valuation_cutoff is not None:
        cutoff, cutoff_untrusted = _coerce_ts(valuation_cutoff)
        if cutoff_untrusted:
            raise CutoffError(
                "valuation cutoff is not a trustworthy datetime (subclass or "
                "hostile tzinfo); supply an exact UTC datetime"
            )

    # A supplied-but-untrusted quote timestamp is a definite integrity defect: the
    # gate must not read it, and must not fall back to "no timestamp" (UNVERIFIABLE),
    # which would let a lying future quote certify as in-window.
    if price_untrusted:
        blocks = True
        status = PriceBasisStatus.EVIDENCE_UNTRUSTED
        reason_code = PriceBasisReason.PRICE_TIMESTAMP_UNTRUSTED
        reasons.append(
            "price timestamp is not a trustworthy datetime (subclass or hostile "
            "tzinfo); its instant cannot be verified"
        )

    if not blocks and genuine_ts is not None and cutoff is not None:
        if genuine_ts > cutoff + future_tolerance:
            blocks = True
            status = PriceBasisStatus.PRICE_FUTURE
            reason_code = PriceBasisReason.PRICE_AFTER_CUTOFF
            reasons.append(
                f"price timestamp {genuine_ts.isoformat()} is after valuation "
                f"cutoff {cutoff.isoformat()} (look-ahead)"
            )
        elif cutoff - genuine_ts > stale_window:
            blocks = True
            status = PriceBasisStatus.PRICE_STALE
            reason_code = PriceBasisReason.PRICE_BEFORE_STALE_WINDOW
            reasons.append(
                f"price timestamp {genuine_ts.isoformat()} is older than the "
                f"{stale_window.total_seconds() / 86400.0:.0f}-day freshness window"
            )

    # A future-dated fetch proxy is a definite look-ahead even though it is not a
    # verified quote time.
    if not blocks and proxy_ts is not None and cutoff is not None:
        if proxy_ts > cutoff + future_tolerance:
            blocks = True
            status = PriceBasisStatus.PRICE_FUTURE
            reason_code = PriceBasisReason.PRICE_AFTER_CUTOFF
            reasons.append(
                f"market snapshot timestamp {proxy_ts.isoformat()} is after "
                f"valuation cutoff {cutoff.isoformat()} (look-ahead)"
            )

    if not blocks:
        if genuine_ts is None:
            status = PriceBasisStatus.UNVERIFIABLE
            reason_code = PriceBasisReason.PRICE_TIMESTAMP_MISSING
            reasons.append(
                "price carries no quote timestamp (market.as_of is fetch time, "
                "not quote time); price as-of validity cannot be verified"
            )

    # --- 2. Share-count effective date: future. ------------------------------
    share_date, share_untrusted = _coerce_ts(
        getattr(market, "sec_shares_period_end", None)
    )
    if share_untrusted and not blocks:
        blocks = True
        status = PriceBasisStatus.EVIDENCE_UNTRUSTED
        reason_code = PriceBasisReason.SHARE_DATE_UNTRUSTED
        reasons.append(
            "share-count effective date is not a trustworthy datetime (subclass "
            "or hostile tzinfo); its instant cannot be verified"
        )
    if share_date is not None and cutoff is not None:
        if share_date > cutoff + future_tolerance:
            blocks = True
            status = PriceBasisStatus.SHARE_FUTURE
            reason_code = PriceBasisReason.SHARE_AFTER_CUTOFF
            reasons.append(
                f"share-count effective date {share_date.isoformat()} is after "
                f"valuation cutoff {cutoff.isoformat()} (future shares)"
            )

    return PriceBasisAssessment(
        status=status,
        reason_code=reason_code,
        reasons=reasons,
        blocks_per_share=blocks,
        valuation_cutoff=cutoff,
        price_timestamp=genuine_ts or proxy_ts,
        share_effective_date=share_date,
        stale_window=stale_window,
    )


class OutputQualification(str, Enum):
    """Four-state user-facing qualification shared across output surfaces.

    Distinct from the mathematical ``SolverStatus``: a valuation can be SOLVED
    (math) while its price basis is UNVERIFIABLE (data identity). Collapsing the
    two is forbidden — see T18-A06 design §3.
    """

    QUALIFIED = "qualified"            # basis verified (genuine timestamps present)
    UNVERIFIABLE = "unverifiable"      # a required timestamp is missing (shown, marked)
    BLOCKED = "blocked"                # definite violation (value withheld)
    NOT_APPLICABLE = "not_applicable"  # no market price to qualify


def output_qualification(
    data: Any,
    *,
    valuation_cutoff: Optional[datetime] = None,
    stale_window: timedelta = DEFAULT_STALE_WINDOW,
    future_tolerance: timedelta = DEFAULT_FUTURE_TOLERANCE,
) -> OutputQualification:
    """Map a market snapshot to the four-state output contract.

    Thin, single-source-of-truth projection over :func:`assess_price_basis` so the
    dashboard, benchmark and any future surface speak the same four words instead
    of re-deriving temporal rules. Never fabricates evidence; never upgrades.
    """
    assessment = assess_price_basis(
        data,
        valuation_cutoff=valuation_cutoff,
        stale_window=stale_window,
        future_tolerance=future_tolerance,
    )
    if assessment.blocks_per_share:
        return OutputQualification.BLOCKED
    if assessment.status == PriceBasisStatus.CONSISTENT:
        return OutputQualification.QUALIFIED
    # UNVERIFIABLE with no price at all => not applicable; otherwise UNVERIFIABLE.
    if assessment.reason_code == PriceBasisReason.PRICE_OR_SHARES_INVALID:
        return OutputQualification.NOT_APPLICABLE
    return OutputQualification.UNVERIFIABLE


def output_qualification_now(data: Any) -> "OutputQualification":
    """Four-state qualification with the cutoff defaulted to the real clock.

    A live output surface has no caller-supplied valuation cutoff. Calling
    :func:`output_qualification` with ``valuation_cutoff=None`` skips every
    temporal check (there is no "now" to compare against), so a future/stale
    quote would silently pass as QUALIFIED. This helper pins the cutoff to the
    real clock — the same default ``models.base.price_basis_gate`` uses — so the
    gate actually bites. Never fabricates evidence; never upgrades a status.
    """
    return output_qualification(data, valuation_cutoff=live_valuation_cutoff())


def qualification_marker(q: OutputQualification) -> str:
    """Short marker appended to a *price-relative comparison* label.

    Presentation only — carries no decision logic and never changes the four
    states. A QUALIFIED basis adds nothing; an UNVERIFIABLE one is flagged so a
    reader cannot read the comparison as verified; BLOCKED is handled by the
    caller *withholding* the comparison (a marker on a number we refused to
    compare would be misleading), so it adds nothing here. NOT_APPLICABLE (no
    price at all) also adds nothing — there is no comparison to qualify.
    """
    if q is OutputQualification.UNVERIFIABLE:
        return " ⚠️（价格基准未核实）"
    return ""


__all__ = [
    "PriceBasisStatus",
    "PriceBasisReason",
    "PriceBasisAssessment",
    "OutputQualification",
    "CutoffError",
    "canonical_utc_cutoff",
    "live_valuation_cutoff",
    "resolve_valuation_cutoff",
    "assess_price_basis",
    "output_qualification",
    "output_qualification_now",
    "qualification_marker",
    "DEFAULT_STALE_WINDOW",
    "DEFAULT_FUTURE_TOLERANCE",
]
