"""Segment-level provenance contract for sum-of-parts valuation.

Why this module exists
----------------------
``SOTPModel`` accepts caller-supplied segments through ``segments=``. Until this
module existed the only thing distinguishing an independently valued business
line from a relabelled duplicate was a caller-set ``independent=True`` flag plus
a default ``confidence=1.0`` — neither of which is evidence. A caller could pass
``{"A": 1e11, "B": 2e11}`` with no source, no period and no financial detail and
receive ``APPROXIMATE``; two rows carrying *identical* revenue/EBIT/EBITDA but
different multiples were accepted as a genuine multi-multiple sum-of-parts.

The rule enforced here:

    A segment is not independently valuable merely because it has a separate
    label or a different multiple.

Syntactic form is not authority
-------------------------------
A well-formed citation is *not* a verified filing. ``"10-K FY2025 Note 4"`` and
``"0000320193-25-000123"`` both parse, and either can be fabricated. The
contract therefore separates three questions that a single boolean used to
collapse:

``source_reference_well_formed``
    The string has the shape of a real citation (SEC accession, filing
    reference, or a named first-party provider). Purely lexical.

``source_authoritatively_verified``
    An authoritative resolver — or an explicitly trusted evidence record —
    confirmed the reference exists. Decided by :class:`SourceVerifier`, never by
    the caller and never by string parsing.

``segment_associated``
    The verified record actually establishes *this segment's* financial data. A
    filing can exist, be cited correctly, cover the right period, and still say
    nothing about the segment claimed. No infrastructure in this repository can
    establish this for an external segment, so the production default is always
    ``False`` (see :class:`LocalFilingRegistryVerifier`).

The other dimensions are tracked separately for the same reason:

* ``period_validated`` — a parseable reporting period exists *and* matches the
  verified filing's period.
* ``economic_activity_validated`` — the segment declares what it actually does,
  and no two segments are the same activity or the same financials.
* ``valuation_basis_validated`` — a segment-specific multiple with a declared
  numerator/denominator basis.
* ``reconciliation_validated`` — segment revenue does not exceed consolidated
  revenue.

Nothing here grants a model or upgrades a status. It only ever *withholds*
confidence, and every failure is recorded with a reason so a report can say why.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Protocol, Sequence, runtime_checkable

from data.provenance import DataAvailability, ProvenanceTier

# ---------------------------------------------------------------------------
# Source reference: lexical well-formedness
# ---------------------------------------------------------------------------

#: SEC accession numbers: ``0000320193-25-000123`` (dashed) or the 18-digit
#: undashed form.
_SEC_ACCESSION_RE = re.compile(r"^\d{10}-\d{2}-\d{6}$|^\d{18}$")

#: Explicit filing / report references, e.g. ``10-K FY2025 Note 4``,
#: ``20-F 2024 Item 4``, ``10-Q Q3 2026``. Requires a form number *and* a period
#: token so that the bare word "10-K" with no period does not pass.
_FILING_REF_RE = re.compile(
    r"\b(?:10-K|10-Q|20-F|40-F|8-K|6-K|S-1|DEF 14A)\b.{0,40}?"
    r"\b(?:FY\s?\d{4}|\d{4}|Q[1-4]\s?\d{4}|H[12]\s?\d{4})\b",
    re.IGNORECASE,
)

#: First-party providers this repository actually reads from.
_KNOWN_PROVIDERS = frozenset({
    "sec", "sec_edgar", "edgar", "fmp", "financialmodelingprep", "yahoo",
    "yahoo_finance", "akshare",
})


def classify_source_reference(reference: Optional[str]) -> Dict[str, Any]:
    """Classify a free-text source string for *lexical* form only.

    Returns ``{"present": bool, "kind": str, "well_formed": bool}``.

    ``well_formed`` says nothing about whether the cited filing exists. A
    fabricated but correctly-shaped accession is ``well_formed=True`` and
    ``verified=False`` (verification is :class:`SourceVerifier`'s job). Keeping
    these apart is the whole point of this revision.
    """
    text = (reference or "").strip()
    if not text:
        return {"present": False, "kind": "absent", "well_formed": False}

    body = text
    if ":" in body:
        _prefix, _rest = body.split(":", 1)
        body = _rest.strip() or body

    for token in re.split(r"[\s,;|/]+", body):
        if _SEC_ACCESSION_RE.match(token):
            return {"present": True, "kind": "sec_accession", "well_formed": True}

    if _FILING_REF_RE.search(text):
        return {"present": True, "kind": "filing_reference", "well_formed": True}

    lowered = text.lower()
    for provider in _KNOWN_PROVIDERS:
        if re.search(rf"(?<![a-z0-9_]){re.escape(provider)}(?![a-z0-9_])", lowered):
            return {"present": True, "kind": "known_provider", "well_formed": True}

    return {"present": True, "kind": "unverifiable", "well_formed": False}


def extract_accession(reference: Optional[str]) -> Optional[str]:
    """Pull an SEC accession number out of a reference, if one is present."""
    text = (reference or "").strip()
    if ":" in text:
        _prefix, _rest = text.split(":", 1)
        text = _rest.strip() or text
    for token in re.split(r"[\s,;|/]+", text):
        if _SEC_ACCESSION_RE.match(token):
            return token
    return None


# ---------------------------------------------------------------------------
# Period validation
# ---------------------------------------------------------------------------

_PERIOD_RE = re.compile(
    r"^(?:"
    r"\d{4}-\d{2}-\d{2}"                 # ISO date
    r"|\d{4}-\d{2}"                      # ISO month
    r"|\d{4}"                            # fiscal year
    r"|\d{4}\s?Q[1-4]"                   # 2025 Q3
    r"|Q[1-4]\s?\d{4}"                   # Q3 2025
    r"|FY\s?\d{4}"                       # FY2025
    r"|\d{4}\s?H[12]"                    # 2025 H1
    r")$",
    re.IGNORECASE,
)


def normalize_period(period: Optional[str]) -> Optional[str]:
    """Return a canonical, comparable period key, or ``None`` if unusable."""
    text = (period or "").strip()
    if not text:
        return None
    compact = re.sub(r"\s+", "", text).upper()
    if not _PERIOD_RE.match(compact):
        return None
    return compact


def _period_tokens(period: Optional[str]) -> Optional[tuple]:
    """Extract ``(year, month_or_None)`` from a period key for comparison."""
    if not period:
        return None
    m = re.search(r"(\d{4})-(\d{2})", period)
    if m:
        return (int(m.group(1)), int(m.group(2)))
    m = re.search(r"(\d{4})", period)
    if m:
        return (int(m.group(1)), None)
    return None


def periods_match(claimed: Optional[str], resolved: Optional[str]) -> bool:
    """Compare a claimed period against a filing's resolved period.

    Month-level comparison: a segment note may cite a period-end while the
    filing records a slightly different date, so exact-day equality would
    reject genuine matches. A different year or month is a real mismatch.
    """
    a = _period_tokens(normalize_period(claimed) or claimed)
    b = _period_tokens(normalize_period(resolved) or resolved)
    if a is None or b is None:
        return False
    if a[0] != b[0]:
        return False
    if a[1] is not None and b[1] is not None:
        return a[1] == b[1]
    return True


# ---------------------------------------------------------------------------
# Authoritative verification
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SourceVerification:
    """The answer an authoritative resolver gives about one cited reference."""

    verified: bool = False
    reference_kind: str = "absent"
    resolved_accession: Optional[str] = None
    resolved_period: Optional[str] = None
    resolved_form: Optional[str] = None
    #: Whether the verified record establishes *this segment's* data. A filing
    #: can be real and still say nothing about the claimed segment.
    segment_associated: bool = False
    authority: str = "none"
    reasons: List[str] = field(default_factory=list)

    def as_dict(self) -> Dict[str, Any]:
        return {
            "verified": self.verified,
            "reference_kind": self.reference_kind,
            "resolved_accession": self.resolved_accession,
            "resolved_period": self.resolved_period,
            "resolved_form": self.resolved_form,
            "segment_associated": self.segment_associated,
            "authority": self.authority,
            "reasons": list(self.reasons),
        }


@runtime_checkable
class SourceVerifier(Protocol):
    """Anything that can answer "does this cited filing exist?".

    Implementations must be authoritative: an answer of ``verified=True`` has to
    come from a record the caller cannot fabricate. A caller-supplied boolean is
    not a verifier.
    """

    def verify(
        self,
        *,
        reference: Optional[str],
        ticker: Optional[str],
        claimed_period: Optional[str],
        label: Optional[str] = None,
    ) -> SourceVerification:  # pragma: no cover - protocol
        ...


class LocalFilingRegistryVerifier:
    """Verify accessions against the repository's local SEC filing registry.

    ``.cache/share_count_engine.json`` is written by the share-count engine from
    real SEC XBRL facts and carries, per ticker, the accession number, form type
    and period end of the filings it read. That makes it a genuine local
    authority for *filing existence* — it is not caller-supplied and cannot be
    forged by a ``segments=`` payload.

    What it **cannot** do, and does not pretend to:

    * it records share-count facts, not segment disclosures, so
      ``segment_associated`` is always ``False``;
    * it only covers tickers the engine has processed.

    Consequence: under this default verifier no external segment can reach
    ``validated``. That is the honest outcome — the repository has no
    infrastructure that ties an external segment's numbers to a filing. A test
    or a future segment-fact resolver can inject its own :class:`SourceVerifier`.
    """

    _DEFAULT_CACHE = Path(__file__).resolve().parent.parent / ".cache" / "share_count_engine.json"

    def __init__(self, cache_path: Optional[Path] = None) -> None:
        self._cache_path = Path(cache_path) if cache_path else self._DEFAULT_CACHE
        self._disk: Optional[Dict[str, Any]] = None

    def _load(self) -> Dict[str, Any]:
        if self._disk is not None:
            return self._disk
        disk: Dict[str, Any] = {}
        try:
            if self._cache_path.exists():
                loaded = json.loads(self._cache_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    disk = loaded
        except Exception:
            disk = {}
        self._disk = disk
        return disk

    @staticmethod
    def _iter_records(node: Any):
        if isinstance(node, dict):
            if "accession_number" in node:
                yield node
            for value in node.values():
                yield from LocalFilingRegistryVerifier._iter_records(value)
        elif isinstance(node, list):
            for value in node:
                yield from LocalFilingRegistryVerifier._iter_records(value)

    def verify(
        self,
        *,
        reference: Optional[str],
        ticker: Optional[str],
        claimed_period: Optional[str],
        label: Optional[str] = None,
    ) -> SourceVerification:
        info = classify_source_reference(reference)
        if not info["present"]:
            return SourceVerification(
                reference_kind="absent",
                reasons=["no source reference"],
            )

        accession = extract_accession(reference)
        if accession is None:
            return SourceVerification(
                reference_kind=info["kind"],
                reasons=[
                    "reference is not an SEC accession number; the local registry "
                    "cannot resolve it"
                ],
            )

        key = (ticker or "").upper().strip()
        if not key:
            return SourceVerification(
                reference_kind="sec_accession",
                reasons=["no ticker supplied, so the accession cannot be scoped"],
            )

        for record in self._iter_records(self._load().get(key)):
            if str(record.get("accession_number", "")).strip() != accession:
                continue
            resolved_period = record.get("period_end")
            reasons = ["accession found in the local filing registry"]
            if claimed_period and resolved_period and not periods_match(
                claimed_period, resolved_period
            ):
                reasons.append(
                    f"claimed period {claimed_period} does not match the filing's "
                    f"period end {resolved_period}"
                )
            reasons.append(
                "the registry records share-count facts only; it cannot establish "
                "that this filing discloses the claimed segment"
            )
            return SourceVerification(
                verified=True,
                reference_kind="sec_accession",
                resolved_accession=accession,
                resolved_period=resolved_period,
                resolved_form=record.get("form_type"),
                segment_associated=False,
                authority="local_filing_registry",
                reasons=reasons,
            )

        return SourceVerification(
            reference_kind="sec_accession",
            reasons=[f"accession {accession} is not present in the local registry for {key}"],
        )


# ---------------------------------------------------------------------------
# Per-segment evidence
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SegmentProvenance:
    """The decomposed evidence record for one segment.

    Every field answers exactly one question. ``validated`` is the conjunction,
    and is the only field a caller may branch on to treat a segment as evidence.
    """

    label: str
    source_present: bool = False
    #: Lexical only: the string looks like a real citation.
    source_reference_well_formed: bool = False
    #: An authoritative resolver confirmed the reference exists.
    source_authoritatively_verified: bool = False
    #: The verified record establishes this segment's data.
    segment_associated: bool = False
    source_kind: str = "absent"
    period_validated: bool = False
    normalized_period: Optional[str] = None
    economic_activity_validated: bool = False
    valuation_basis_validated: bool = False
    reconciliation_validated: bool = False
    verification_authority: str = "none"
    tier: ProvenanceTier = ProvenanceTier.UNKNOWN_LEGACY
    availability: DataAvailability = DataAvailability.MISSING
    reasons: List[str] = field(default_factory=list)

    @property
    def pending_validation(self) -> bool:
        """True when the reference is well formed but cannot be verified.

        This is the state a citation lands in when the repository has no
        resolver that can confirm it. It is explicitly *not* evidence.
        """
        return (
            self.source_present
            and self.source_reference_well_formed
            and not self.source_authoritatively_verified
        )

    @property
    def validated(self) -> bool:
        """True only when every required dimension passed.

        ``source_present`` and ``source_reference_well_formed`` are deliberately
        excluded: a well-formed citation is a claim, not a fact.
        """
        return (
            self.source_authoritatively_verified
            and self.segment_associated
            and self.period_validated
            and self.economic_activity_validated
            and self.valuation_basis_validated
            and self.reconciliation_validated
        )

    def as_dict(self) -> Dict[str, Any]:
        return {
            "label": self.label,
            "source_present": self.source_present,
            "source_reference_well_formed": self.source_reference_well_formed,
            "source_authoritatively_verified": self.source_authoritatively_verified,
            "segment_associated": self.segment_associated,
            "source_kind": self.source_kind,
            "period_validated": self.period_validated,
            "normalized_period": self.normalized_period,
            "economic_activity_validated": self.economic_activity_validated,
            "valuation_basis_validated": self.valuation_basis_validated,
            "reconciliation_validated": self.reconciliation_validated,
            "pending_validation": self.pending_validation,
            "validated": self.validated,
            "verification_authority": self.verification_authority,
            "tier": self.tier.name,
            "availability": self.availability.value,
            "reasons": list(self.reasons),
        }


@dataclass(frozen=True)
class SegmentProvenanceAssessment:
    """Assessment of the whole segment set, not just each segment alone."""

    segments: List[SegmentProvenance] = field(default_factory=list)
    #: True only when at least two segments exist and every one is validated.
    all_validated: bool = False
    #: True when at least one segment is well formed but unverifiable.
    any_pending_validation: bool = False
    #: True when the set is internally inconsistent.
    set_invalid: bool = False
    reasons: List[str] = field(default_factory=list)

    @property
    def n_validated(self) -> int:
        return sum(1 for s in self.segments if s.validated)

    def as_dict(self) -> Dict[str, Any]:
        return {
            "all_validated": self.all_validated,
            "any_pending_validation": self.any_pending_validation,
            "set_invalid": self.set_invalid,
            "n_segments": len(self.segments),
            "n_validated": self.n_validated,
            "reasons": list(self.reasons),
            "segments": [s.as_dict() for s in self.segments],
        }


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _coerce_float(value: Any) -> Optional[float]:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _financial_signature(segment: Any) -> Optional[tuple]:
    """A rounded fingerprint of the segment's underlying financial data."""
    revenue = _coerce_float(getattr(segment, "revenue", None))
    ebit = _coerce_float(getattr(segment, "ebit", None))
    ebitda = _coerce_float(getattr(segment, "ebitda", None))
    if revenue is None and ebit is None and ebitda is None:
        return None
    return (
        round(revenue / 1e6, 2) if revenue is not None else None,
        round(ebit / 1e6, 2) if ebit is not None else None,
        round(ebitda / 1e6, 2) if ebitda is not None else None,
    )


def _normalize_activity(text: Optional[str]) -> Optional[str]:
    body = re.sub(r"[^a-z0-9\s]", " ", (text or "").lower())
    tokens = sorted({t for t in body.split() if len(t) > 2})
    return " ".join(tokens) if tokens else None


def _activity_similarity(a: Optional[str], b: Optional[str]) -> float:
    if not a or not b:
        return 0.0
    sa, sb = set(a.split()), set(b.split())
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


# ---------------------------------------------------------------------------
# Assessment
# ---------------------------------------------------------------------------

#: Two activities at or above this Jaccard overlap are treated as the same
#: business described twice.
_ACTIVITY_DUPLICATE_THRESHOLD = 0.75

#: The production verifier. A module constant, not a mutable global: there is no
#: setter and no lazy initialisation that rebinds it. It is cheap to construct
#: (the registry is read lazily on first ``verify``).
#:
#: ``_resolve_verifier`` binds it as a *default argument*, so the reference is
#: captured at import time and stored in ``__defaults__``. Rebinding this module
#: attribute afterwards therefore cannot redirect the default path. (Arbitrary
#: in-process monkeypatching of private names is outside the trust boundary —
#: it is equivalent to executing code — but the default is no longer *reachable*
#: through a name lookup, so a stray rebind has no effect.)
_DEFAULT_VERIFIER: SourceVerifier = LocalFilingRegistryVerifier()


def _resolve_verifier(
    verifier: Optional[SourceVerifier],
    _trusted_default: SourceVerifier = _DEFAULT_VERIFIER,
) -> SourceVerifier:
    """Return the caller's verifier, or the import-time trusted default."""
    return verifier if verifier is not None else _trusted_default


def assess_segment_set(
    segments: Sequence[Any],
    *,
    consolidated_revenue: Optional[float] = None,
    require_activity: bool = True,
    ticker: Optional[str] = None,
    verifier: Optional[SourceVerifier] = None,
) -> SegmentProvenanceAssessment:
    """Validate a set of ``SOTPSegment``-like objects against the contract.

    ``segments`` is duck-typed so this can run on caller dicts or internal
    segments. ``verifier`` defaults to :class:`LocalFilingRegistryVerifier`;
    inject an authoritative resolver to make external segments verifiable.
    """
    active_verifier: SourceVerifier = _resolve_verifier(verifier)
    business = [s for s in segments if not getattr(s, "is_adjustment", False)]
    set_reasons: List[str] = []
    set_invalid = False

    per: List[SegmentProvenance] = []
    for seg in business:
        reasons: List[str] = []
        label = str(getattr(seg, "label", "") or "<unnamed>")
        raw_source = getattr(seg, "source", None)
        claimed_period = getattr(seg, "as_of", None)

        info = classify_source_reference(raw_source)
        if not info["present"]:
            reasons.append("no source reference")
        elif not info["well_formed"]:
            reasons.append(
                f"source {raw_source!r} is not a well-formed citation (SEC accession, "
                "filing reference, or named first-party provider)"
            )

        try:
            verification = active_verifier.verify(
                reference=raw_source,
                ticker=ticker,
                claimed_period=claimed_period,
                label=label,
            )
        except Exception as exc:  # a resolver failure must never grant evidence
            verification = SourceVerification(
                reasons=[f"source verifier raised {type(exc).__name__}: {exc}"]
            )
        reasons.extend(verification.reasons)

        period = normalize_period(claimed_period)
        period_ok = period is not None
        if period is None:
            reasons.append("no usable reporting period")
        elif verification.verified and verification.resolved_period:
            if not periods_match(period, verification.resolved_period):
                period_ok = False
                reasons.append(
                    f"claimed period {period} conflicts with the verified filing period "
                    f"{verification.resolved_period}"
                )

        activity = _normalize_activity(getattr(seg, "activity", None))
        if require_activity and not activity:
            reasons.append("no economic activity description")

        multiple = _coerce_float(getattr(seg, "applied_multiple", None))
        basis = str(getattr(seg, "multiple_basis", "") or "").strip()
        valuation_ok = multiple is not None and bool(basis)
        if multiple is None:
            reasons.append("no applied multiple")
        elif not basis:
            reasons.append(
                "multiple has no declared numerator/denominator basis "
                "(a bare number is not a valuation methodology)"
            )

        if verification.verified and not verification.segment_associated:
            reasons.append(
                "verified filing does not establish the claimed segment data"
            )

        tier = ProvenanceTier.UNKNOWN_LEGACY
        if verification.verified and verification.reference_kind == "sec_accession":
            tier = ProvenanceTier.COMPANY_REPORTED
        elif verification.verified:
            tier = ProvenanceTier.VENDOR_REPORTED
        elif info["well_formed"]:
            tier = ProvenanceTier.UNKNOWN_LEGACY

        per.append(SegmentProvenance(
            label=label,
            source_present=info["present"],
            source_reference_well_formed=info["well_formed"],
            source_authoritatively_verified=verification.verified,
            segment_associated=verification.segment_associated,
            source_kind=info["kind"],
            period_validated=period_ok,
            normalized_period=period,
            economic_activity_validated=bool(activity),
            valuation_basis_validated=valuation_ok,
            reconciliation_validated=False,
            verification_authority=verification.authority,
            tier=tier,
            availability=(
                DataAvailability.AVAILABLE if info["present"]
                else DataAvailability.MISSING
            ),
            reasons=reasons,
        ))

    # ---- set-level checks ------------------------------------------------
    signatures: Dict[tuple, List[str]] = {}
    for seg, prov in zip(business, per):
        sig = _financial_signature(seg)
        if sig is not None:
            signatures.setdefault(sig, []).append(prov.label)
    duplicated = {sig: labels for sig, labels in signatures.items() if len(labels) > 1}
    if duplicated:
        set_invalid = True
        for labels in duplicated.values():
            set_reasons.append(
                "segments carry identical underlying financial data and cannot be "
                f"independent parts: {', '.join(labels)}"
            )

    activities = [
        (_normalize_activity(getattr(seg, "activity", None)), prov.label)
        for seg, prov in zip(business, per)
    ]
    for i in range(len(activities)):
        for j in range(i + 1, len(activities)):
            sim = _activity_similarity(activities[i][0], activities[j][0])
            if sim >= _ACTIVITY_DUPLICATE_THRESHOLD:
                set_invalid = True
                set_reasons.append(
                    f"segments {activities[i][1]!r} and {activities[j][1]!r} describe "
                    f"the same economic activity (similarity {sim:.2f})"
                )

    periods = {p.normalized_period for p in per if p.normalized_period}
    if len(periods) > 1:
        set_invalid = True
        set_reasons.append(
            "segments report different periods without a reconciliation: "
            + ", ".join(sorted(periods))
        )

    reconciliation_ok = True
    if consolidated_revenue is not None and consolidated_revenue > 0:
        seg_revenue = [_coerce_float(getattr(seg, "revenue", None)) for seg in business]
        if all(v is not None for v in seg_revenue) and seg_revenue:
            total = sum(v for v in seg_revenue if v is not None)
            if total > consolidated_revenue * 1.01:
                reconciliation_ok = False
                set_invalid = True
                set_reasons.append(
                    f"segment revenue {total:,.0f} exceeds consolidated revenue "
                    f"{consolidated_revenue:,.0f} — segments double-count the group"
                )

    finalized: List[SegmentProvenance] = []
    for prov in per:
        ok = reconciliation_ok
        extra = [] if ok else ["group-level reconciliation failed"]
        finalized.append(SegmentProvenance(
            label=prov.label,
            source_present=prov.source_present,
            source_reference_well_formed=prov.source_reference_well_formed,
            source_authoritatively_verified=prov.source_authoritatively_verified,
            segment_associated=prov.segment_associated,
            source_kind=prov.source_kind,
            period_validated=prov.period_validated,
            normalized_period=prov.normalized_period,
            economic_activity_validated=prov.economic_activity_validated,
            valuation_basis_validated=prov.valuation_basis_validated,
            reconciliation_validated=ok,
            verification_authority=prov.verification_authority,
            tier=prov.tier,
            availability=prov.availability,
            reasons=list(prov.reasons) + extra,
        ))

    all_validated = (
        len(finalized) >= 2
        and all(p.validated for p in finalized)
        and not set_invalid
    )
    if len(finalized) < 2:
        set_reasons.append(
            f"only {len(finalized)} business segment(s); a sum-of-parts needs at least two"
        )

    return SegmentProvenanceAssessment(
        segments=finalized,
        all_validated=all_validated,
        any_pending_validation=any(p.pending_validation for p in finalized),
        set_invalid=set_invalid,
        reasons=set_reasons,
    )


__all__ = [
    "LocalFilingRegistryVerifier",
    "SegmentProvenance",
    "SegmentProvenanceAssessment",
    "SourceVerification",
    "SourceVerifier",
    "assess_segment_set",
    "classify_source_reference",
    "extract_accession",
    "normalize_period",
    "periods_match",
]
