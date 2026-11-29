"""data/share_class.py — share-class / unit consistency contract.

Why this module exists
----------------------
A quote is always for **one security** (e.g. a Class-B share), while a share
count may be expressed in a **different unit** (e.g. Class-A-equivalent shares,
or "thousands of shares"). Multiplying one by the other is dimensionally
invalid, yet every derived per-share figure still "converges" — the numbers are
merely wrong by a constant factor. Berkshire Hathaway is the canonical case: its
quote is a Class-B share (~$570) but the vendor share count is the Class-A
equivalent (1,459,733), so P/E and P/B print ~$590k per share against a $570
price and are reported as SOLVED.

This module answers two questions, and nothing else:

  1. **Is the share-count basis known to be consistent with the price basis?**
     (:func:`assess_share_basis`)
  2. **If not — or if it cannot be established — should a per-share result be
     blocked?** (:func:`blocking_reason`)

Design discipline
-----------------
* **No issuer-specific constants.** The Class-A→B ratio (1,500 for Berkshire) is
  *never* written here. A ratio may only enter through
  :attr:`ShareClassProfile.conversion_ratio` **with an explicit source**, and an
  absent ratio is treated as "unknown", never defaulted to 1:1.
* **Fail-closed.** An unrecognised class structure or a missing provenance
  yields ``UNVERIFIED``, which blocks per-share output. Silence is not consent.
* **Additive.** Callers run their model as before and ask this module whether
  the result may stand. It never upgrades a status, only demotes.
* **Two independent signals.** A structural class signal (dotted/dashed ticker,
  or SEC class-dimension facts) plus an economic plausibility anchor
  (implied P/E or P/B outside any going-concern band). Either alone is enough to
  demand verification; together they are conclusive.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Tuple

from config import get_logger

log = get_logger("data.share_class")


class ShareBasisStatus(str, Enum):
    """Whether the share-count basis is consistent with the quoted price."""

    CONSISTENT = "consistent"        # basis verified (single class, or explicit ratio)
    UNVERIFIED = "unverified"        # class structure unknown / provenance missing
    MISMATCH = "mismatch"            # count and price are known to be different units


class ShareBasisReason(str, Enum):
    """Machine-readable reason code for a gate decision.

    ``ShareBasisStatus`` answers "may this per-share number stand?"; this answers
    "*why*", at the granularity a report, an API or a monitoring job needs. The
    three blocking codes are deliberately distinct: a confirmed unit error, an
    unverifiable class structure, and a lone economic anomaly are different
    claims and must never be collapsed into one another.
    """

    CONSISTENT = "consistent"
    #: Class structure *and* corroborating unit evidence (or two independent
    #: anomalous ratios). A positive finding of a unit/class mismatch.
    CONFIRMED_MISMATCH = "confirmed_mismatch"
    #: The issuer has >1 share class but the price/count relationship cannot be
    #: established (no sourced conversion ratio). Fail-closed.
    MULTI_CLASS_UNVERIFIED = "multi_class_unverified"
    #: One economic ratio is outside any plausible band, with no independent
    #: structural or second-ratio corroboration. Blocks (fail-closed) but is NOT
    #: reported as a confirmed mismatch — it may be a real one-off event.
    UNIT_ANOMALY_UNCONFIRMED = "unit_anomaly_unconfirmed"


class ClassSignal(str, Enum):
    """Evidence that an issuer has more than one class of common equity."""

    NONE = "none"
    TICKER_SUFFIX = "ticker_suffix"          # BRK-B, BRK.B, FOX-A …
    SEC_CLASS_FACTS = "sec_class_facts"      # StatementClassOfStock dimension present
    ECONOMIC_ANOMALY = "economic_anomaly"    # implied multiple outside any real band


@dataclass
class ShareClassProfile:
    """Everything known about the issuer's share-class structure.

    Every field is optional and *None means unknown* — never a default. In
    particular ``conversion_ratio`` being None must not be read as 1.0.
    """

    ticker: str = ""
    #: class of the *quoted price* (e.g. "B"); empty when unknown
    price_class: str = ""
    #: class of the *share count* in use (e.g. "A-equivalent"); empty when unknown
    count_class: str = ""
    #: units of ``count_class`` per unit of ``price_class``; None = unknown
    conversion_ratio: Optional[float] = None
    #: where the ratio came from; empty = no provenance ⇒ ratio unusable
    ratio_source: str = ""
    #: issuer identity anchors (CIK / FIGI) when available
    cik: str = ""
    figi: str = ""
    signals: List[ClassSignal] = field(default_factory=list)

    def add(self, signal: ClassSignal) -> None:
        if signal not in self.signals:
            self.signals.append(signal)

    @property
    def has_class_structure(self) -> bool:
        """True when the issuer is known (or strongly indicated) to have >1 class.

        Signals are combined, not trusted individually: an explicit structural
        signal, a class-encoding ticker, or a recorded price-class ≠ count-class
        all mean the basis needs verification.
        """
        if any(
            s in (ClassSignal.TICKER_SUFFIX, ClassSignal.SEC_CLASS_FACTS)
            for s in self.signals
        ):
            return True
        if ticker_has_class_suffix(self.ticker):
            return True
        return bool(self.price_class) and bool(self.count_class) and (
            self.price_class != self.count_class
        )

    @property
    def ratio_usable(self) -> bool:
        """A ratio is only usable when it is positive *and* has a source."""
        return (
            self.conversion_ratio is not None
            and self.conversion_ratio > 0
            and bool(self.ratio_source)
        )


@dataclass
class BasisAssessment:
    """Outcome of comparing the price basis with the share-count basis."""

    status: ShareBasisStatus
    reasons: List[str] = field(default_factory=list)
    profile: ShareClassProfile = field(default_factory=ShareClassProfile)
    #: Machine-readable code (Phase 5). Always populated by ``assess_share_basis``.
    reason_code: ShareBasisReason = ShareBasisReason.CONSISTENT
    #: Where each piece of evidence came from, for auditability. Only sources
    #: that were actually consulted and yielded data are listed.
    evidence_sources: List[str] = field(default_factory=list)
    #: Economic ratios that fell outside their band, with the band that failed.
    anomalies: List[str] = field(default_factory=list)
    #: How strongly the decision is supported. ``"confirmed"`` = independent
    #: corroboration; ``"unverified"`` = fail-closed on absence of evidence.
    confidence: str = "none"

    @property
    def blocks_per_share(self) -> bool:
        return self.status is not ShareBasisStatus.CONSISTENT

    def note(self) -> Optional[str]:
        if not self.blocks_per_share:
            return None
        return "share-basis gate: " + "；".join(self.reasons)

    def describe(self) -> Dict[str, Any]:
        """Structured, machine-readable gate result (Phase 5).

        The single source every consumer (model result, scenario, Monte Carlo,
        benchmark, dashboard, Telegram) reads instead of re-deriving the state
        from prose. Every field is populated only from data actually observed —
        unknown stays ``None``/empty rather than being invented.
        """
        p = self.profile
        return {
            "gate_status": self.status.value,
            "reason_code": self.reason_code.value,
            "blocks_per_share": self.blocks_per_share,
            "reason": self.note(),
            "reasons": list(self.reasons),
            "price_share_class": p.price_class or None,
            "share_count_basis": p.count_class or None,
            "conversion_ratio": p.conversion_ratio,
            "ratio_source": p.ratio_source or None,
            "ratio_usable": p.ratio_usable,
            "signals": [s.value for s in p.signals],
            "evidence_sources": list(self.evidence_sources),
            "anomalies": list(self.anomalies),
            "confidence": self.confidence,
            "ticker": p.ticker,
        }


# ---------------------------------------------------------------------------
# Economic plausibility anchors. Wide on purpose: they must fire only on an
# order-of-magnitude unit error, never on a genuine outlier.
# ---------------------------------------------------------------------------
#: A going concern trades somewhere in this implied P/E band. Values outside it
#: (e.g. 0.01x — equity worth 1% of one year's earnings) are unit errors.
_PE_BAND = (1.0, 1000.0)
#: Implied P/B band. Negative book value yields no anchor (excluded upstream).
_PB_BAND = (0.05, 100.0)


def _finite_pos(x: Any) -> bool:
    return isinstance(x, (int, float)) and x == x and x > 0 and x != float("inf")


def ticker_has_class_suffix(ticker: str) -> bool:
    """True for a symbol that encodes a share class: ``BRK-B``, ``BRK.B``.

    Dashes/dots are only treated as class markers for plain equity symbols —
    an index (``^TNX``) or a symbol with no body is not a class signal.
    """
    if not ticker or ticker.startswith("^"):
        return False
    body = ticker
    for sep in ("-", "."):
        if sep in body:
            head, _, tail = body.rpartition(sep)
            return bool(head) and bool(tail) and tail.isalnum() and len(tail) <= 2
    return False


def build_profile(data: Any) -> ShareClassProfile:
    """Collect the class signals observable from ``data`` (no fabrication)."""
    market = getattr(data, "market", None)
    ticker = getattr(data, "ticker", "") or ""
    profile = ShareClassProfile(ticker=ticker)

    if ticker_has_class_suffix(ticker):
        profile.add(ClassSignal.TICKER_SUFFIX)

    sec = getattr(market, "sec_share_count", None) if market is not None else None
    if sec is not None and (
        getattr(sec, "class_a_shares", None) is not None
        or getattr(sec, "class_b_shares", None) is not None
    ):
        profile.add(ClassSignal.SEC_CLASS_FACTS)

    return profile


def _anomaly(
    name: str, formula: str, value: float, lo: float, hi: float
) -> Tuple[str, str, str]:
    """Describe an out-of-band implied multiple, tagged by which side it misses.

    The direction carries the diagnosis. A ratio far *below* the band means the
    market cap is too small for the fundamentals — the signature of a share
    count taken from a different class or unit. A ratio far *above* the band is
    ordinary valuation reality (a 1200x P/E on a near-zero-earnings growth name,
    a 150x P/B on an asset-light compounder) and says nothing about share
    identity. Both still block — an absurd multiple is never publishable — but
    only the low side may be called a confirmed unit/class mismatch.
    """
    side = "low" if value < lo else "high"
    if side == "low":
        detail = (
            "market cap is too small for these fundamentals — the signature of a "
            "share count drawn from a different class or unit"
        )
    else:
        detail = (
            "a genuine valuation extreme (near-zero earnings, asset-light book) "
            "looks the same as a unit error, so this is not evidence about the "
            "share basis"
        )
    return (
        name,
        f"implied {name} = {formula} = {value:.4g} is outside any plausible band "
        f"({lo:g}x–{hi:g}x): {detail}",
        side,
    )


def _economic_anomalies(data: Any) -> List[Tuple[str, str, str]]:
    """Return ``(ratio_name, reason, side)`` for every implied multiple out of band.

    ``side`` is ``"low"`` when the market cap is too small for the fundamentals
    and ``"high"`` when it overshoots — only the low side is evidence of a share
    identity error, so the caller needs the distinction, not just the name.

    Two *independent* denominators (earnings, book value) are checked. They are
    only independent evidence when they come from different financial
    statements; both are derived here from ``mcap`` so they share the market-cap
    side, but a *simultaneous* failure of both cannot be explained by a one-off
    earnings event or a buyback-depleted book alone. That is why the caller
    treats "two ratios out of band" as corroboration and "one" as a suspicion.
    """
    market = getattr(data, "market", None)
    if market is None:
        return []
    mcap = getattr(market, "market_cap", None)
    if not _finite_pos(mcap):
        return []

    out: List[Tuple[str, str, str]] = []
    ttm = getattr(data, "ttm", None)
    net_income = getattr(ttm, "net_income", None) if ttm is not None else None
    if _finite_pos(net_income):
        implied_pe = mcap / net_income
        lo, hi = _PE_BAND
        if not (lo <= implied_pe <= hi):
            out.append(_anomaly("P/E", "market_cap/net_income", implied_pe, lo, hi))

    book_value = getattr(market, "book_value", None)
    if _finite_pos(book_value):
        implied_pb = mcap / book_value
        lo, hi = _PB_BAND
        if not (lo <= implied_pb <= hi):
            out.append(_anomaly("P/B", "market_cap/book_value", implied_pb, lo, hi))
    return out


def economic_anomaly(data: Any) -> Optional[str]:
    """Return a reason string when an implied multiple is dimensionally absurd.

    Uses only quantities that are internally recorded (market cap, earnings,
    book value), so it needs no external price anchor. Kept as the single-anchor
    convenience accessor; :func:`assess_share_basis` uses the full list.
    """
    anomalies = _economic_anomalies(data)
    return anomalies[0][1] if anomalies else None


def assess_share_basis(data: Any, *, profile: Optional[ShareClassProfile] = None) -> BasisAssessment:
    """Decide whether per-share output may be trusted for this ``data``.

    Three things are decided here, and they are different claims:

    * **May a per-share number stand?** ``status`` — any out-of-band ratio, a
      multi-class structure without a sourced ratio, all block (fail-closed).
    * **Why, at machine granularity?** ``reason_code`` — separates a confirmed
      unit/class mismatch (structural or multi-ratio corroboration) from a lone
      anomaly and from an unverifiable class structure. A consumer that needs to
      distinguish "we know these are different units" from "we cannot tell"
      reads this, not the prose.
    * **How strong is the evidence?** ``confidence`` — ``confirmed`` when two
      independent lines agree, ``unverified`` when the decision rests on one
      signal or on the absence of a ratio.

    A lone out-of-band ratio still blocks (a $500k share price is never
    publishable) but is reported as ``UNIT_ANOMALY_UNCONFIRMED``: a one-off gain,
    a cyclical peak or a buyback-depleted book produce the same single signal.
    """
    prof = profile if profile is not None else build_profile(data)

    anomalies = _economic_anomalies(data)
    evidence: List[str] = []
    if ClassSignal.TICKER_SUFFIX in prof.signals or ticker_has_class_suffix(prof.ticker):
        evidence.append("ticker_class_suffix")
    if ClassSignal.SEC_CLASS_FACTS in prof.signals:
        evidence.append("sec_class_facts")
    if prof.price_class and prof.count_class and prof.price_class != prof.count_class:
        evidence.append("price_count_class_disagreement")
    evidence.extend(f"implied_multiple:{name}" for name, _, _ in anomalies)

    structural = prof.has_class_structure
    anomaly_names = [name for name, _, _ in anomalies]
    # Only a market cap that is too *small* for the fundamentals points at a
    # share-identity error. Ratios that overshoot on the high side are ordinary
    # valuation extremes and must not be corroborated into a class verdict.
    low_side = [a for a in anomalies if a[2] == "low"]

    if anomalies:
        prof.add(ClassSignal.ECONOMIC_ANOMALY)
        confirmed = structural or len(low_side) >= 2
        if confirmed:
            corroboration = (
                "class structure is present" if structural
                else f"{len(low_side)} independent ratios are below band"
            )
            # Only the primary anomaly goes in the human note; the full list
            # lives in the structured anomalies field so the prose stays
            # short while nothing is lost to a machine consumer.
            reasons = [anomalies[0][1], f"corroborated: {corroboration}"]
            code = ShareBasisReason.CONFIRMED_MISMATCH
            confidence = "confirmed"
        else:
            reasons = [
                anomalies[0][1],
                "a single out-of-band ratio is not proof of a unit error: a one-off "
                "gain, a cyclical earnings peak or a buyback-depleted book produce "
                "the same signal — withheld pending corroboration (fail-closed)",
            ]
            code = ShareBasisReason.UNIT_ANOMALY_UNCONFIRMED
            confidence = "unverified"
        return BasisAssessment(
            status=ShareBasisStatus.MISMATCH,
            reasons=reasons,
            profile=prof,
            reason_code=code,
            evidence_sources=evidence,
            anomalies=anomaly_names,
            confidence=confidence,
        )

    # ---- B: multi-class with no usable ratio -----------------------------
    if structural:
        if prof.ratio_usable:
            return BasisAssessment(
                status=ShareBasisStatus.CONSISTENT,
                reasons=[
                    f"multi-class issuer with a sourced conversion ratio "
                    f"({prof.conversion_ratio:g} {prof.count_class}/{prof.price_class} "
                    f"from {prof.ratio_source})"
                ],
                profile=prof,
                reason_code=ShareBasisReason.CONSISTENT,
                evidence_sources=evidence + ["conversion_ratio_source"],
                confidence="confirmed",
            )
        return BasisAssessment(
            status=ShareBasisStatus.UNVERIFIED,
            reasons=[
                "multi-class issuer: the quoted price class and the share-count "
                "class cannot be shown to match, and no sourced conversion ratio "
                "is available — per-share valuation withheld (fail-closed)"
            ],
            profile=prof,
            reason_code=ShareBasisReason.MULTI_CLASS_UNVERIFIED,
            evidence_sources=evidence,
            confidence="unverified",
        )

    return BasisAssessment(
        status=ShareBasisStatus.CONSISTENT,
        reasons=[],
        profile=prof,
        reason_code=ShareBasisReason.CONSISTENT,
        evidence_sources=evidence,
        confidence="confirmed",
    )


def blocking_reason(data: Any, *, profile: Optional[ShareClassProfile] = None) -> Optional[str]:
    """Convenience: the demotion reason, or None when the basis is sound."""
    return assess_share_basis(data, profile=profile).note()


def describe(data: Any, *, profile: Optional[ShareClassProfile] = None) -> Dict[str, Any]:
    """Machine-readable summary for reports / acceptance artefacts.

    Delegates to :meth:`BasisAssessment.describe` so there is exactly one
    structured shape, whether a caller reaches it through this function or
    through the assessment object attached to a model/scenario result.
    """
    return assess_share_basis(data, profile=profile).describe()


__all__ = [
    "ShareBasisStatus",
    "ShareBasisReason",
    "ClassSignal",
    "ShareClassProfile",
    "BasisAssessment",
    "ticker_has_class_suffix",
    "build_profile",
    "economic_anomaly",
    "assess_share_basis",
    "blocking_reason",
    "describe",
]
