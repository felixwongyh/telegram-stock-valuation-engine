"""Immutable verified-fact contract binding a filing's number to a valuation.

The defect this module closes
-----------------------------
``SOTPModel`` values a segment from ``SOTPSegment.revenue``. Before this module
existed, provenance verification read a *different* value: the caller passed
``claimed_values`` to the verifier separately from the segment it was valuing.
Nothing compared the two, so a segment could be stamped ``segment_associated``
while a different number was being multiplied. Demonstrated on real BRK-B facts:
$80.40B valued, $78.39B verified, ``all_validated=True``.

The rule enforced here:

    The number SOTP multiplies must be the number the filing states.

Two properties make that true rather than merely intended:

1. **The value travels with the fact.** :class:`VerifiedSegmentFact` is frozen
   and carries the filing's own number. Segment construction reads its revenue
   from the fact (``SOTPSegment.from_verified_fact``).
2. **The gate re-derives truth from the filing.** Verification never trusts a
   carried boolean or a carried number. ``assess_segment_set`` asks the trusted
   verifier for the filing's value *at gate time* and requires the live segment
   revenue to match it. A mutated segment, a replaced segment, or a fabricated
   fact object all fail because the SEC value did not move with them.

Why re-derivation instead of a signature
----------------------------------------
An HMAC over the fact would prove the object came from this process; it would
not prove the object still agrees with the filing. Re-reading the filing proves
both, and it costs nothing extra because the resolver caches artifacts. The
carried fact is therefore a *claim to be checked*, never an authority. Its
``fingerprint`` exists only so a mismatch can be reported precisely.

Trust boundary
--------------
Facts are produced by :class:`SecVerifiedFactSource`, which owns the SEC
resolver. It is not reachable from any valuation input: ``SOTPModel`` neither
accepts a verifier nor a fact from a caller. The production composition root
:func:`build_production_verifier` returns either the trusted source-backed
verifier or a fail-closed stub — never ``None``, because ``None`` silently
falls back to a weaker default elsewhere.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any, Dict, Optional, Tuple

#: Bumped when the semantic payload changes, so a stale fingerprint cannot be
#: mistaken for a current one.
FACT_SCHEMA_VERSION = "1.0"

#: The only status a fact may carry into valuation. Anything else is a refusal.
VERIFIED = "VERIFIED"

PERIOD_TYPE_DURATION = "duration"


def _canonical_payload(fact: "VerifiedSegmentFact") -> Dict[str, Any]:
    """The semantic fields a fact asserts, in a stable order.

    Deliberately excludes ``fingerprint`` (it is derived from this) and any
    free-text reason (which may legitimately vary between reads of the same
    filing without changing what the fact says).
    """
    return {
        "schema": FACT_SCHEMA_VERSION,
        "issuer_cik": fact.issuer_cik,
        "ticker": fact.ticker,
        "accession_number": fact.accession_number,
        "artifact_sha256": fact.artifact_sha256,
        "fiscal_period": fact.fiscal_period,
        "period_type": fact.period_type,
        "segment_axis": fact.segment_axis,
        "segment_member": fact.segment_member,
        "segment_label": fact.segment_label,
        "metric": fact.metric,
        "concept": fact.concept,
        "value": round(float(fact.value), 6),
        "unit": fact.unit,
        "currency": fact.currency,
        "context_id": fact.context_id,
    }


def fingerprint_of(fact: "VerifiedSegmentFact") -> str:
    """SHA-256 over the semantic payload — stable identity for a fact."""
    blob = json.dumps(_canonical_payload(fact), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class FactRefusal:
    """Why a fact could not be read. Never carries a value."""

    reason_codes: Tuple[str, ...] = ()
    reasons: Tuple[str, ...] = ()

    def as_dict(self) -> Dict[str, Any]:
        return {
            "reason_codes": list(self.reason_codes),
            "reasons": list(self.reasons),
        }


@dataclass(frozen=True)
class VerifiedSegmentFact:
    """One number a filing states about one segment, with its full provenance.

    Frozen: every field that identifies *what* is being asserted is read-only.
    Mutating a segment's revenue, period, identity, currency or unit therefore
    cannot carry verification with it — the gate compares the live segment to a
    freshly read fact and rejects any divergence.
    """

    issuer_cik: str
    ticker: str
    accession_number: str
    source_url: str
    artifact_sha256: str
    fiscal_period: str
    period_type: str
    segment_axis: str
    segment_member: str
    segment_label: str
    metric: str
    concept: str
    value: float
    unit: str
    currency: str
    context_id: str
    decimals: Optional[int] = None
    verification_status: str = VERIFIED
    authority: str = "sec_xbrl_segment"
    fingerprint: str = ""
    reasons: Tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.fingerprint:
            # frozen dataclass: set through object.__setattr__ during init only
            object.__setattr__(self, "fingerprint", fingerprint_of(self))

    @property
    def is_verified(self) -> bool:
        return self.verification_status == VERIFIED and bool(self.context_id)

    def as_dict(self) -> Dict[str, Any]:
        return {
            "issuer_cik": self.issuer_cik,
            "ticker": self.ticker,
            "accession_number": self.accession_number,
            "source_url": self.source_url,
            "artifact_sha256": self.artifact_sha256,
            "fiscal_period": self.fiscal_period,
            "period_type": self.period_type,
            "segment_axis": self.segment_axis,
            "segment_member": self.segment_member,
            "segment_label": self.segment_label,
            "metric": self.metric,
            "concept": self.concept,
            "value": self.value,
            "unit": self.unit,
            "currency": self.currency,
            "context_id": self.context_id,
            "decimals": self.decimals,
            "verification_status": self.verification_status,
            "authority": self.authority,
            "fingerprint": self.fingerprint,
            "reasons": list(self.reasons),
        }


class SecVerifiedFactSource:
    """The only producer of :class:`VerifiedSegmentFact` objects.

    Owns an :class:`~data.sec_segment_xbrl.SecSegmentXbrlResolver` and reads the
    filing's own facts. It never accepts a caller-supplied number: read mode on
    the resolver ignores asserted values entirely, so this class cannot be used
    to launder a claim into a fact.
    """

    authority = "sec_xbrl_segment"

    #: Metrics this source can attest from a filing: the concepts
    #: ``data.sec_segment_xbrl.METRIC_CONCEPTS`` maps are revenue and EBIT.
    #: Neither is a comparable-company multiple, which is why formal SOTP
    #: eligibility is unreachable through production initialisation — see
    #: :meth:`models.sotp.SOTPModel._capability_report`.
    verifiable_metrics = frozenset({"revenue", "ebit"})

    def __init__(
        self,
        *,
        resolver: Any = None,
        identity_resolver: Any = None,
        cache_root: Any = None,
        offline: bool = False,
        client: Any = None,
    ) -> None:
        if resolver is None:
            from data.sec_segment_xbrl import SecSegmentXbrlResolver

            resolver = SecSegmentXbrlResolver(
                cache_root=cache_root, offline=offline, client=client
            )
        self._resolver = resolver
        self._identity = identity_resolver

    # -- identity ---------------------------------------------------------
    def _cik_for(self, ticker: Optional[str]) -> Optional[str]:
        if not ticker:
            return None
        if self._identity is not None:
            try:
                return getattr(self._identity.resolve(ticker), "cik", None)
            except Exception:
                return None
        try:
            from data.identity_resolver import IdentityResolver

            return getattr(IdentityResolver().resolve(ticker), "cik", None)
        except Exception:
            return None

    # -- reading ----------------------------------------------------------
    def load(self, *, ticker: Optional[str], accession: Optional[str]):
        """Resolve the cited filing, checking issuer attribution.

        Returns ``(filing, None)`` or ``(None, FactRefusal)``.

        Deliberately does **not** take a period. Passing one here would make
        ``load_filing`` fail a period mismatch as if the filing did not exist,
        collapsing two different facts: "this accession is not this issuer's
        filing" versus "this filing is real but for another period". Period
        agreement is a separate dimension, checked by the caller.
        """
        if not accession:
            return None, FactRefusal(
                ("NO_ACCESSION",), ("reference carries no SEC accession number",)
            )
        cik = self._cik_for(ticker)
        if not cik:
            return None, FactRefusal(
                ("CIK_UNRESOLVED",),
                (
                    f"CIK for {ticker!r} could not be resolved, so accession "
                    f"{accession} cannot be attributed to an issuer",
                ),
            )
        filing, load_ev = self._resolver.load_filing(cik, accession)
        if filing is None:
            return None, FactRefusal(
                tuple(getattr(load_ev, "reason_codes", ()) or ("FILING_UNUSABLE",)),
                tuple(getattr(load_ev, "reasons", ()) or (f"filing {accession} not usable",)),
            )
        return filing, None

    def read_from_filing(
        self,
        filing: Any,
        *,
        ticker: Optional[str],
        label: str,
        metric: str = "revenue",
        period: Optional[str] = None,
    ):
        """Read ``metric`` for ``label`` from an already-loaded filing."""
        ev = self._resolver.resolve_segment(
            filing,
            label=str(label or ""),
            claimed={metric: 0.0},  # value is ignored in read mode
            claimed_period=period,
            authoritative_read=True,
        )
        if ev.validation_status != VERIFIED or not ev.segment_associated:
            return FactRefusal(
                tuple(ev.reason_codes or ("FACT_UNVERIFIED",)),
                tuple(ev.reasons or ("the filing did not establish this fact",)),
            )

        values = ev.matched_fact_values or {}
        if metric not in values:
            return FactRefusal(
                ("VALUE_MISSING",),
                (f"resolver reported no {metric} value for {label!r}",),
            )

        return VerifiedSegmentFact(
            issuer_cik=str(filing.cik),
            ticker=str(ticker or ""),
            accession_number=str(filing.accession),
            source_url=str(getattr(filing.instance, "url", "") or ""),
            artifact_sha256=str(getattr(filing.instance, "sha256", "") or ""),
            fiscal_period=str(filing.reporting_period),
            period_type=PERIOD_TYPE_DURATION,
            segment_axis=str(ev.axis_qname or ""),
            segment_member=str(ev.member_qname or ""),
            segment_label=str(label or ""),
            metric=metric,
            concept=",".join(ev.matched_concepts),
            value=float(values[metric]),
            unit=str((ev.matched_units or {}).get(metric, "")),
            currency=str((ev.matched_units or {}).get(metric, "")),
            context_id=",".join(ev.context_ids),
            decimals=(ev.fact_decimals or {}).get(metric),
            authority=self.authority,
            reasons=tuple(ev.reasons),
        )

    def read(
        self,
        *,
        ticker: Optional[str],
        accession: Optional[str],
        label: str,
        metric: str = "revenue",
        period: Optional[str] = None,
    ):
        """Read ``metric`` for ``label`` from the cited filing.

        Returns a :class:`VerifiedSegmentFact` or a :class:`FactRefusal`.
        Every failure mode — unresolvable issuer, unusable filing, missing
        member, missing concept, ambiguity, non-currency unit — is a refusal.
        """
        filing, refusal = self.load(ticker=ticker, accession=accession, period=period)
        if refusal is not None:
            return refusal
        return self.read_from_filing(
            filing, ticker=ticker, label=label, metric=metric, period=period
        )

    # -- attestation ------------------------------------------------------
    def attest(self, fact: Any) -> bool:
        """True when ``fact`` is a well-formed, self-consistent verified fact.

        Cheap structural check used by the gate before the (stronger) value
        comparison. A fabricated object that merely *looks* like a fact cannot
        pass the value comparison anyway, because that compares against a fresh
        SEC read.
        """
        if not isinstance(fact, VerifiedSegmentFact):
            return False
        if not fact.is_verified:
            return False
        return fact.fingerprint == fingerprint_of(fact)


class SecVerifiedFactVerifier:
    """Adapt :class:`SecVerifiedFactSource` to the ``SourceVerifier`` protocol.

    ``verify()`` answers the filing-level question and, critically, attaches the
    filing's own value so the provenance gate can require that the *valued*
    number equals the *verified* number.
    """

    authority = "sec_xbrl_segment"

    #: Capability passthrough. ``verify`` asks the source for revenue only, so a
    #: multiple can never be attested through this adapter. Declared at class
    #: level so :func:`analysis.segment_provenance._attested_metrics_of` can read
    #: it without constructing the source.
    verifiable_metrics = frozenset({"revenue"})

    def __init__(self, source: Optional[SecVerifiedFactSource] = None) -> None:
        self._source = source or SecVerifiedFactSource()

    @property
    def source(self) -> SecVerifiedFactSource:
        return self._source

    def read(self, **kwargs: Any):
        return self._source.read(**kwargs)

    def attest(self, fact: Any) -> bool:
        return self._source.attest(fact)

    def verify(
        self,
        *,
        reference: Optional[str],
        ticker: Optional[str],
        claimed_period: Optional[str],
        label: Optional[str] = None,
    ):
        """Two-level answer: does the filing exist, and does it state this segment?

        ``verified`` answers the first question and ``segment_associated`` the
        second, exactly as :class:`SourceVerifier` defines them. A filing that
        loads but does not disclose the segment is ``verified=True,
        segment_associated=False`` — the honest "citation real, segment not
        established" state, not a blanket refusal.

        ``verified_values`` is populated only when both are true, so the
        provenance gate can require the valued amount to equal the filing's own.
        """
        from analysis.segment_provenance import SourceVerification, extract_accession, periods_match

        accession = extract_accession(reference)
        if not accession:
            return SourceVerification(
                reference_kind="absent",
                authority=self.authority,
                reasons=["reference carries no SEC accession number"],
            )

        filing, refusal = self._source.load(ticker=ticker, accession=accession)
        if refusal is not None:
            return SourceVerification(
                reference_kind="sec_accession",
                resolved_accession=accession,
                authority=self.authority,
                reasons=list(refusal.reasons),
            )

        # The filing exists and belongs to this issuer. Period agreement is a
        # separate dimension (``period_validated``), reported not folded in.
        period_ok = (
            periods_match(claimed_period, filing.reporting_period)
            if claimed_period
            else True
        )

        fact = self._source.read_from_filing(
            filing, ticker=ticker, label=str(label or ""), metric="revenue",
            period=claimed_period,
        )
        if isinstance(fact, FactRefusal):
            return SourceVerification(
                verified=True,
                reference_kind="sec_accession",
                resolved_accession=filing.accession,
                resolved_period=filing.reporting_period,
                resolved_form=filing.form,
                segment_associated=False,
                authority=self.authority,
                reasons=list(fact.reasons),
            )

        if not period_ok:
            return SourceVerification(
                verified=True,
                reference_kind="sec_accession",
                resolved_accession=filing.accession,
                resolved_period=filing.reporting_period,
                resolved_form=filing.form,
                segment_associated=False,
                authority=self.authority,
                reasons=[
                    f"claimed period {claimed_period} does not match the filing's "
                    f"period {filing.reporting_period}"
                ],
            )

        return SourceVerification(
            verified=True,
            reference_kind="sec_accession",
            resolved_accession=fact.accession_number,
            resolved_period=fact.fiscal_period,
            resolved_form=filing.form,
            segment_associated=True,
            authority=self.authority,
            verified_fact=fact,
            verified_values={fact.metric: fact.value},
            reasons=list(fact.reasons),
        )


class FailClosedVerifier:
    """Stands in when the trusted source cannot be built.

    Never verifies anything, so the only outcome it permits is a refusal. Used
    instead of ``None`` because a ``None`` verifier silently degrades to a
    weaker default in
    :func:`analysis.segment_provenance._assess_with_verifier`.
    """

    authority = "unavailable"

    #: A fail-closed stub attests nothing, so it declares no metrics. Declaring
    #: an empty set (rather than omitting the attribute) keeps the capability
    #: report explicit: "cannot verify anything" is a known state, not an
    #: unknown one.
    verifiable_metrics = frozenset()

    def __init__(self, reason: str = "trusted SEC verifier unavailable") -> None:
        self._reason = reason

    def attest(self, fact: Any) -> bool:
        return False

    def verify(self, *, reference=None, ticker=None, claimed_period=None, label=None):
        from analysis.segment_provenance import SourceVerification

        return SourceVerification(
            authority=self.authority,
            reasons=[self._reason],
        )


def _network_permitted() -> bool:
    """Whether the SEC source may reach the network in this process.

    Mirrors the repository's archival convention (:func:`data.providers.
    is_archival_cache`): when a snapshot is pinned or the cache is frozen, the
    run is a replay and its inputs must already be on disk. Fetching during a
    replay would make the result a function of the network, which is precisely
    what pinning exists to prevent — and it would let a test suite hit SEC.

    Explicit opt-in via ``UVE_SEC_ALLOW_NETWORK`` overrides, for a deliberate
    online refresh.
    """
    import os

    flag = os.environ.get("UVE_SEC_ALLOW_NETWORK", "").strip().lower()
    if flag in ("1", "true", "yes", "on"):
        return True
    try:
        from data.providers import is_archival_cache

        return not is_archival_cache()
    except Exception:
        return False


def build_production_verifier() -> Any:
    """Production composition root: the trusted SEC-backed verifier.

    Returns a :class:`SecVerifiedFactVerifier` or a :class:`FailClosedVerifier`.
    Never returns ``None`` and never raises: an import or construction failure
    must leave valuation refused, not unguarded.

    Offline when the process is replaying (pinned snapshot / frozen cache), so a
    replay reads only artifacts already on disk and cannot acquire new ones.
    """
    try:
        return SecVerifiedFactVerifier(
            SecVerifiedFactSource(offline=not _network_permitted())
        )
    except Exception as exc:  # pragma: no cover - defensive
        return FailClosedVerifier(
            f"trusted SEC verifier could not be initialised: {type(exc).__name__}: {exc}"
        )


__all__ = [
    "FACT_SCHEMA_VERSION",
    "FactRefusal",
    "FailClosedVerifier",
    "SecVerifiedFactSource",
    "SecVerifiedFactVerifier",
    "VerifiedSegmentFact",
    "build_production_verifier",
    "fingerprint_of",
]
