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
* ``methodology_validated`` — that declared basis resolves to a method in a
  closed vocabulary. Recognising "EV/Revenue" says nothing about whether 180× is
  a real multiple; it only stops free text from passing as a methodology.
* ``reconciliation_validated`` — segment revenue does not exceed consolidated
  revenue.

Revenue evidence and multiple evidence are *different questions*
--------------------------------------------------------------
``value_bound`` and ``ev_bound`` together prove that the revenue being valued is
the filing's number and that the summed EV equals ``revenue × multiple``. They
prove nothing about the multiple itself: a caller who supplies 180× gets a
perfectly self-consistent EV. ``multiple_evidence_verified`` is therefore a
separate dimension, and **no source in this repository can set it** — there is
no peer-screening pipeline, ``LIVE_PEER_MEDIAN`` is never produced, and the
sector table is a static hand-authored anchor. An externally supplied set is
thus never :attr:`SegmentProvenance.formally_eligible`: it is a diagnostic
(APPROXIMATE, display-only) rather than formal evidence.

Nothing here grants a model or upgrades a status. It only ever *withholds*
confidence, and every failure is recorded with a reason so a report can say why.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import math
import re
import secrets
import weakref
from dataclasses import dataclass, field, replace
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional, Protocol, Sequence, Tuple, runtime_checkable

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
    #: The filing's own number(s), when the resolver read them. The provenance
    #: gate requires the *valued* revenue to equal this; a verifier that leaves
    #: it empty can confirm a filing exists but cannot authorise a value.
    verified_values: Dict[str, float] = field(default_factory=dict)
    #: The methodology a ``verified_values["multiple"]`` attestation is expressed
    #: in (e.g. ``"EV/Revenue"``). A multiple is a ratio, not a bare number: the
    #: same ``30.0`` means different things as EV/Revenue and as P/E. An
    #: attestation without a basis therefore authorises nothing, because the
    #: gate cannot tell which quantity it verified.
    verified_multiple_basis: Optional[str] = None
    #: The immutable fact this verification rests on (``VerifiedSegmentFact``).
    #: Carried for reporting; never trusted as authority on its own.
    verified_fact: Any = None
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
            "verified_values": dict(self.verified_values),
            "verified_multiple_basis": self.verified_multiple_basis,
            "verified_fact": (
                self.verified_fact.as_dict()
                if hasattr(self.verified_fact, "as_dict")
                else None
            ),
            "authority": self.authority,
            "reasons": list(self.reasons),
        }


def _attested_metrics_of(verifier: Any) -> frozenset:
    """The metric names ``verifier`` can attest, from its own declaration.

    A verifier that does not declare ``verifiable_metrics`` is treated as able
    to attest nothing: an undeclared capability is not a capability, and the
    conservative answer keeps the SOTP capability report honest for any resolver
    this module has never seen (including a test double).

    The declaration is a *reporting* input only. It never widens what the
    provenance gate accepts — the gate still reads ``verified_values`` from the
    verification itself. This function exists so the result can say, in
    structured form, *why* formal eligibility is out of reach.
    """
    declared = getattr(verifier, "verifiable_metrics", None)
    if declared is None:
        return frozenset()
    try:
        return frozenset(str(m).strip().lower() for m in declared)
    except TypeError:
        return frozenset()


#: The metric whose independent attestation is required for a segment multiple
#: to be evidence. No production verifier declares it (see
#: ``analysis.verified_fact``); the name is defined here so the capability
#: report and the provenance gate agree on what "attested" means.
MULTIPLE_EVIDENCE_METRIC = "multiple"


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

    Consequence: under *this* verifier no external segment can reach
    ``validated``. It is no longer the production default — that is now the
    SEC-XBRL fact source in :mod:`analysis.verified_fact`, which does bind a
    segment's revenue to the filing that states it. This registry remains the
    weaker fallback and the reference point for "filing exists, segment not
    established".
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
    #: The revenue SOTP actually values equals the revenue the filing states.
    #: Distinct from ``segment_associated``: a filing can disclose a segment
    #: while a *different* number is being multiplied.
    value_bound: bool = False
    verified_value: Optional[float] = None
    valued_value: Optional[float] = None
    #: The enterprise value SOTP *sums* equals the verified revenue times the
    #: declared multiple. Distinct from ``value_bound``: revenue can be the
    #: filing's number while a different EV is added to the total. Without this
    #: dimension a caller pairs a verified $1e10 revenue with a forged $1e14 EV
    #: and the set still reads as solved evidence.
    ev_bound: bool = False
    expected_ev: Optional[float] = None
    valued_ev: Optional[float] = None
    #: The multiple's *methodology* resolved to a recognised, internally
    #: consistent value (declared basis parses, denominator identity matches the
    #: quantity the segment supplies, and the set does not silently mix
    #: incompatible bases). This is semantic validity, NOT provenance.
    methodology_validated: bool = False
    methodology: str = "UNKNOWN"
    #: Independent evidence for the multiple itself. **No source in this
    #: repository can supply it** (T11 audit): there is no peer-screening
    #: pipeline, no live peer median, and the sector table is static. It stays
    #: ``False`` for every externally supplied segment, which is why such a set
    #: can never be formally SOLVED. A future verified-multiple pipeline would be
    #: the only thing entitled to set it True — never a caller flag.
    multiple_evidence_verified: bool = False
    #: The evidence fingerprint captured when the segment was validated. Compared
    #: against a fresh fingerprint before aggregation so a mutated segment cannot
    #: retain eligibility.
    evidence_fingerprint: str = ""
    economic_activity_validated: bool = False
    valuation_basis_validated: bool = False
    reconciliation_validated: bool = False
    verification_authority: str = "none"
    tier: ProvenanceTier = ProvenanceTier.UNKNOWN_LEGACY
    availability: DataAvailability = DataAvailability.MISSING
    #: A tuple, not a list: ``frozen=True`` blocks attribute rebinding but not
    #: ``reasons.append``, which would let a caller edit an assessment after the
    #: verdict was formed.
    reasons: Tuple[str, ...] = ()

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
    def revenue_evidence_valid(self) -> bool:
        """The four-way split (T12), part 1: is the *revenue* real?

        A verified filing that discloses this segment and states the very
        revenue being valued. Says nothing about the multiple or the EV.
        """
        return (
            self.source_authoritatively_verified
            and self.segment_associated
            and self.value_bound
            and self.period_validated
        )

    @property
    def ev_math_valid(self) -> bool:
        """Part 2: is the EV arithmetic internally consistent?

        ``segment_ev == verified_revenue × multiple``. This is arithmetic, not
        evidence — a fabricated multiple yields a perfectly consistent EV.
        """
        return self.ev_bound

    @property
    def multiple_evidence_valid(self) -> bool:
        """Part 3: is the *multiple* independently attested?

        Always ``False`` for external segments today. Recognising the
        methodology (``methodology_validated``) is not the same as verifying the
        multiple: a caller can name "EV/Revenue" and still supply 180×.
        """
        return self.methodology_validated and self.multiple_evidence_verified

    @property
    def evidence_complete_except_multiple(self) -> bool:
        """Every dimension passes *except* independent multiple evidence.

        This is the precise fail-closed condition: the revenue is the filing's,
        the EV reconciles to revenue × multiple, the period/activity/currency
        check out, and the methodology is recognised — but the multiple itself is
        unattested. Such a set is a plausible *diagnostic* valuation, not formal
        evidence, and must be excluded from every formal output.
        """
        return (
            self.source_authoritatively_verified
            and self.segment_associated
            and self.value_bound
            and self.ev_bound
            and self.period_validated
            and self.economic_activity_validated
            and self.valuation_basis_validated
            and self.methodology_validated
            and self.reconciliation_validated
            and not self.multiple_evidence_verified
        )

    @property
    def formally_eligible(self) -> bool:
        """Part 4: may this segment contribute to a formal SOLVED SOTP?

        Requires all three independent dimensions. Because
        ``multiple_evidence_verified`` cannot be set by any existing evidence
        source, an external segment is never formally eligible — which is the
        fail-closed policy this phase implements.
        """
        return (
            self.revenue_evidence_valid
            and self.ev_math_valid
            and self.multiple_evidence_valid
            and self.economic_activity_validated
            and self.reconciliation_validated
        )

    @property
    def validated(self) -> bool:
        """True only when every required dimension passed.

        ``source_present`` and ``source_reference_well_formed`` are deliberately
        excluded: a well-formed citation is a claim, not a fact.

        **T12 note.** This keeps its original T5–T10 meaning: revenue verified,
        EV bound, period/activity/basis valid, reconciled. It deliberately does
        *not* include ``multiple_evidence_verified``, because that dimension has
        no producer in this repository and folding it in would silently redefine
        what "validated" has meant since T5. Formal eligibility is a separate,
        stricter question answered by :attr:`formally_eligible`.
        """
        return (
            self.source_authoritatively_verified
            and self.segment_associated
            and self.value_bound
            and self.ev_bound
            and self.period_validated
            and self.economic_activity_validated
            and self.valuation_basis_validated
            and self.methodology_validated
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
            "value_bound": self.value_bound,
            "verified_value": self.verified_value,
            "valued_value": self.valued_value,
            "ev_bound": self.ev_bound,
            "expected_ev": self.expected_ev,
            "valued_ev": self.valued_ev,
            "methodology_validated": self.methodology_validated,
            "methodology": self.methodology,
            "multiple_evidence_verified": self.multiple_evidence_verified,
            "evidence_fingerprint": self.evidence_fingerprint,
            "revenue_evidence_valid": self.revenue_evidence_valid,
            "ev_math_valid": self.ev_math_valid,
            "multiple_evidence_valid": self.multiple_evidence_valid,
            "formally_eligible": self.formally_eligible,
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
    """Assessment of the whole segment set, not just each segment alone.

    **Trust boundary (T12.1.1).** This object is immutable in depth: every
    collection is a tuple, so ``frozen=True`` covers the contents and not just
    attribute rebinding. Even so, the *verdict* is not read from a stored field
    — :meth:`formal_eligibility` recomputes it from the segment primitives every
    time it is asked. ``all_formally_eligible`` is retained for reporting, and
    rewriting it changes nothing a caller can act on.
    """

    #: Tuple, not list: a frozen dataclass still allows ``segments.append(...)``.
    segments: Tuple[SegmentProvenance, ...] = ()
    #: True only when at least two segments exist and every one is validated.
    all_validated: bool = False
    #: True only when every segment is *formally eligible* — validated AND its
    #: multiple independently evidenced. Strictly stronger than
    #: ``all_validated``; the only condition that may authorise formal SOLVED
    #: for an externally supplied set. Always False today (no multiple source).
    #:
    #: **Reporting only.** This is a cached restatement of
    #: :meth:`formal_eligibility`, which recomputes from the segment records.
    #: Never branch on this field — it is a plain boolean a caller can rewrite.
    all_formally_eligible: bool = False
    #: True when at least one segment is well formed but unverifiable.
    any_pending_validation: bool = False
    #: True when the set is internally inconsistent.
    set_invalid: bool = False
    #: True when every segment's revenue and EV arithmetic hold, but at least
    #: one segment lacks independent multiple evidence. This is the exact
    #: condition the fail-closed policy maps to diagnostic-only: the numbers
    #: reconcile, but the multiples themselves are unattested.
    any_multiple_unverified: bool = False
    #: True when segments mix incompatible multiple methodologies (e.g.
    #: EV/Revenue alongside EV/EBITDA) *and* at least one basis is unrecognised.
    methodology_conflict: bool = False
    #: True when the *only* missing dimension is independent multiple evidence:
    #: every segment otherwise reconciles. This is the coherent diagnostic case
    #: the fail-closed policy maps to APPROXIMATE / display-only.
    only_multiple_unverified: bool = False
    reasons: Tuple[str, ...] = ()
    #: Digest of the verdict-bearing fields, set once by the assessment path
    #: (:func:`assess_segment_set` / :func:`_assess_with_verifier`) after the
    #: verdict is computed. Compared by
    #: :meth:`is_intact` at decision time; an empty seal means "never sealed" and
    #: fails closed.
    content_seal: str = ""
    #: Issuance receipt (T12.1.2). An HMAC under a process-private key, over
    #: this object's identity, its ``content_seal`` and the identity of each
    #: segment. Minted only where a verifier was consulted — the private
    #: :func:`_assess_with_verifier` body behind :func:`assess_segment_set`.
    #: A caller can compute
    #: ``content_seal`` but not this, so a hand-built assessment cannot pass
    #: :meth:`formal_eligibility`. Deliberately absent from :meth:`as_dict`.
    _issuance: str = field(default="", repr=False, compare=False)

    @property
    def n_validated(self) -> int:
        return sum(1 for s in self.segments if s.validated)

    @property
    def n_formally_eligible(self) -> int:
        return sum(1 for s in self.segments if s.formally_eligible)

    def formal_eligibility(self) -> bool:
        """Recompute the formal verdict from the segment records.

        This is the **only** value the eligibility decision may consult. It is
        derived on every call from :attr:`segments` — each of which recomputes
        its own ``formally_eligible`` from its primitives — so rewriting the
        cached ``all_formally_eligible`` field, or any other stored boolean,
        cannot change the answer.

        The rule is the same one the assessment path applies when it builds
        the cached field: at least two business segments, the set not
        internally invalid, and every segment formally eligible.

        **T12.1.2 — authenticity.** A structurally perfect, correctly sealed
        assessment is still not evidence unless an authorized verifier issued
        it. The receipt minted by :func:`_assess_with_verifier` is therefore
        checked first. Public construction plus ``seal()`` produces an
        assessment that satisfies every content check but carries no receipt,
        so it cannot grant formal standing.
        """
        segments = self.segments
        if not isinstance(segments, tuple) or len(segments) < 2:
            return False
        if not all(isinstance(s, SegmentProvenance) for s in segments):
            return False
        if self.set_invalid:
            return False
        # Every numeric primitive must be a real, finite number. NaN would make
        # all comparisons false and Infinity would poison any arithmetic
        # derived from it; neither can describe a filing.
        if not all(
            _is_finite_number(v)
            for s in segments
            for v in (s.valued_value, s.verified_value, s.valued_ev, s.expected_ev)
            if v is not None
        ):
            return False
        if not _is_issued(self):
            return False
        return all(s.formally_eligible for s in segments)

    def seal(self) -> str:
        """Digest of every field the formal verdict is derived from.

        Recorded once by the assessment path, immediately after the verdict is
        computed. Recomputing it later and comparing detects any
        edit made in between — including ``object.__setattr__`` on a nested
        segment, which ``frozen=True`` does not prevent.
        """
        payload = {
            "set_invalid": self.set_invalid,
            "segments": [
                {
                    "label": s.label,
                    "source_authoritatively_verified": s.source_authoritatively_verified,
                    "segment_associated": s.segment_associated,
                    "value_bound": s.value_bound,
                    "ev_bound": s.ev_bound,
                    "period_validated": s.period_validated,
                    "methodology_validated": s.methodology_validated,
                    "multiple_evidence_verified": s.multiple_evidence_verified,
                    "economic_activity_validated": s.economic_activity_validated,
                    "valuation_basis_validated": s.valuation_basis_validated,
                    "reconciliation_validated": s.reconciliation_validated,
                    "evidence_fingerprint": s.evidence_fingerprint,
                    # The live evidence identity, recomputed from the segment's
                    # *current* values. Covering the stored fingerprint alone
                    # would miss an edit to ``segment_ev``/revenue/multiple/
                    # currency/basis/identity, because the stored copy is what
                    # the edit leaves behind.
                    "live_fingerprint": segment_evidence_fingerprint(s),
                    # The derived amounts the report shows. Not consulted by
                    # ``formal_eligibility`` (which reads the booleans above),
                    # but a change here would make the report disagree with the
                    # evidence, so it must break the seal too.
                    "verified_value": _canonical_number(s.verified_value),
                    "valued_value": _canonical_number(s.valued_value),
                    "expected_ev": _canonical_number(s.expected_ev),
                    "valued_ev": _canonical_number(s.valued_ev),
                }
                for s in self.segments
            ],
        }
        blob = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
        return hashlib.sha256(blob.encode("utf-8")).hexdigest()

    def is_intact(self) -> bool:
        """True when no verdict-bearing field changed after the seal was set."""
        if not isinstance(self.content_seal, str) or not self.content_seal:
            return False
        return self.content_seal == self.seal()

    def matches_segment_payload(self, segments_detail: Any) -> bool:
        """True when this assessment describes exactly the recorded segments.

        The assessment is bound to the segment payload it was computed from, by
        re-deriving each segment's evidence fingerprint from
        ``breakdown["segments_detail"]`` and comparing it with the fingerprint
        captured during validation. This is what makes an assessment
        non-transferable: one lifted from a different result, or one left over
        after the segment was edited, no longer matches and is refused.

        A missing payload fails closed — an assessment with nothing to check
        against cannot be trusted.
        """
        if not isinstance(segments_detail, list):
            return False
        if len(segments_detail) != len(self.segments):
            return False
        for recorded, prov in zip(segments_detail, self.segments):
            if not isinstance(recorded, dict):
                return False
            if segment_evidence_fingerprint(_PayloadView(recorded)) != prov.evidence_fingerprint:
                return False
        return True

    def __getitem__(self, key: str) -> Any:
        """Read-only mapping access, for report consumers written against the
        former ``as_dict()`` payload. Kept so the stored value can be the
        immutable object itself without breaking reporting code."""
        return self.as_dict()[key]

    def get(self, key: str, default: Any = None) -> Any:
        return self.as_dict().get(key, default)

    def __contains__(self, key: object) -> bool:
        return key in self.as_dict()

    def as_dict(self) -> Dict[str, Any]:
        return {
            "all_validated": self.all_validated,
            # Report the recomputed verdict, not the stored boolean, so a caller
            # that rewrote the field cannot make the report disagree with the
            # decision that was actually taken.
            "all_formally_eligible": self.formal_eligibility(),
            "any_pending_validation": self.any_pending_validation,
            "set_invalid": self.set_invalid,
            "any_multiple_unverified": self.any_multiple_unverified,
            "only_multiple_unverified": self.only_multiple_unverified,
            "methodology_conflict": self.methodology_conflict,
            "n_segments": len(self.segments),
            "n_validated": self.n_validated,
            "n_formally_eligible": self.n_formally_eligible,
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


#: Significant digits retained by the canonical numeric form.
#:
#: Chosen to survive a JSON round-trip: CPython's ``repr`` (and therefore
#: ``json.dumps``) emits the shortest decimal that round-trips a double, which
#: needs at most 17 significant digits. 15 leaves headroom while still
#: collapsing binary-representation noise, so ``0.1 + 0.2`` and ``0.3``
#: canonicalise to the same string.
_CANONICAL_SIGNIFICANT_DIGITS = 15



def _canonical_number(value: Any) -> Optional[str]:
    """One canonical decimal string for a numeric fingerprint input.

    Every fingerprint — issuance, payload serialization and revalidation — must
    derive its representation through *this* function, so a value cannot
    fingerprint one way when recorded and another when checked.

    ``None`` is a distinct state and is preserved as ``None``; it is never
    collapsed into ``0``.

    The double is rendered at :data:`_CANONICAL_SIGNIFICANT_DIGITS` significant
    digits, which is what makes ``0.1 + 0.2`` and ``0.3`` agree: they differ
    only at the 17th significant digit, which is binary-representation noise,
    not economics.

    Non-finite values (NaN, ±Infinity) return a stable sentinel instead of a
    platform-dependent literal. They are rejected by the authorization gate (see
    :meth:`SegmentProvenanceAssessment.formal_eligibility`), so the sentinel can
    only ever appear in a diagnostic assessment.
    """
    if value is None:
        return None
    if isinstance(value, bool):
        # ``bool`` is an ``int`` subclass; a fingerprint must not confuse the
        # number 1 with the flag True.
        raise TypeError("boolean is not a numeric fingerprint input")
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise TypeError(f"not a numeric fingerprint input: {value!r}") from exc
    if not math.isfinite(number):
        return "<non-finite>"
    if number == 0.0:
        # Collapse -0.0 into 0; they are economically identical and would
        # otherwise fingerprint differently.
        return "0"
    return format(number, f".{_CANONICAL_SIGNIFICANT_DIGITS}g")


def _is_finite_number(value: Any) -> bool:
    """True when ``value`` is a real, finite number (not bool/None/NaN/inf)."""
    if value is None or isinstance(value, bool):
        return False
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError):
        return False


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


def _values_within_binding_tolerance(valued: float, verified: float) -> bool:
    """True when a valued amount equals a verified amount exactly enough.

    Deliberately tight: this compares two representations of the *same* number,
    not two independently estimated figures. The only legitimate difference is
    float representation, so the tolerance is relative 1e-9. The filing's own
    ``decimals`` rounding was already applied when the fact was read; widening
    this would let a genuinely different amount pass as "close enough", which is
    exactly the $80.40B-vs-$78.39B defect.
    """
    return abs(float(valued) - float(verified)) <= abs(float(verified)) * 1e-9 + 1e-6


class _PayloadView:
    """Attribute view over a recorded segment dict.

    ``segment_evidence_fingerprint`` reads the same fields from either an
    ``SOTPSegment`` or a plain dict. This adapter lets the fingerprint be
    re-derived from the serialized payload without reconstructing the model
    object.
    """

    __slots__ = ("_d",)

    def __init__(self, data: Dict[str, Any]) -> None:
        object.__setattr__(self, "_d", data)

    def __getattr__(self, name: str) -> Any:
        return self._d.get(name)


#: Sanity ceiling for a segment multiple expressed as EV / revenue. A going
#: concern does not trade at more than a few hundred times sales; the widest
#: real-world EV/Sales readings (hyper-growth software at peak) stay under
#: ~100×. A caller-supplied multiple of 1e9 is not a valuation assumption, it is
#: a multiplier for manufacturing an arbitrary enterprise value from a *verified*
#: revenue — which is exactly the bypass the EV-binding check would otherwise
#: miss. The ceiling is deliberately far above any defensible figure so it never
#: rejects a real valuation; it only refuses the arithmetic of forgery.
_MAX_PLAUSIBLE_EV_REVENUE_MULTIPLE = 1000.0


# ---------------------------------------------------------------------------
# Multiple methodology (T12)
# ---------------------------------------------------------------------------
class MultipleMethodology(str, Enum):
    """The valuation method a segment's ``applied_multiple`` claims to be.

    ``multiple_basis`` used to be free text that nothing parsed, so a caller
    could label anything "EV/Revenue" and mix EV/Revenue with EV/EBITDA in one
    set. Parsing it into a closed vocabulary makes the claim explicit and lets
    the gate check that each segment is internally consistent.

    This is a *semantic* classification only. Recognising the method does not
    verify the multiple: no source in this repository can independently attest
    a comparable-company multiple (see T11 audit). Recognition only prevents a
    set from silently mixing incompatible bases or naming a method that does
    not exist.
    """

    EV_REVENUE = "EV/Revenue"
    EV_EBITDA = "EV/EBITDA"
    EV_EBIT = "EV/EBIT"
    EV_SALES = "EV/Sales"
    PE = "P/E"
    PB = "P/B"
    FCF_YIELD = "FCF Yield"
    UNKNOWN = "UNKNOWN"

    @property
    def recognised(self) -> bool:
        return self is not MultipleMethodology.UNKNOWN


#: Accepted spellings → canonical methodology. Matching is case-insensitive and
#: whitespace-normalised. Deliberately strict: an unrecognised string is UNKNOWN
#: rather than being guessed, because a guessed methodology is exactly the
#: "arbitrary free text treated as trusted" failure this closes.
_METHODOLOGY_ALIASES: Dict[str, MultipleMethodology] = {
    "ev/revenue": MultipleMethodology.EV_REVENUE,
    "ev/rev": MultipleMethodology.EV_REVENUE,
    "ev/sales": MultipleMethodology.EV_SALES,
    "ev/ebitda": MultipleMethodology.EV_EBITDA,
    "ev/ebit": MultipleMethodology.EV_EBIT,
    "p/e": MultipleMethodology.PE,
    "pe": MultipleMethodology.PE,
    "p/b": MultipleMethodology.PB,
    "pb": MultipleMethodology.PB,
    "fcf yield": MultipleMethodology.FCF_YIELD,
}


def parse_multiple_methodology(basis: Optional[str]) -> MultipleMethodology:
    """Map a ``multiple_basis`` string to a :class:`MultipleMethodology`.

    Returns ``UNKNOWN`` for anything not in the closed vocabulary. The parenthetical
    qualifiers the derived path appends (e.g. ``"EV/Revenue（公司自身）"``) are
    stripped before matching so an internal segment still resolves; a segment
    claiming an unsupported method resolves to ``UNKNOWN`` and is refused.
    """
    text = str(basis or "").strip().lower()
    if not text:
        return MultipleMethodology.UNKNOWN
    # Drop parenthetical/bracketed qualifiers in both ASCII and full-width forms.
    text = re.split(r"[（(\[]", text, maxsplit=1)[0].strip()
    text = re.sub(r"\s+", " ", text)
    return _METHODOLOGY_ALIASES.get(text, MultipleMethodology.UNKNOWN)


def segment_evidence_fingerprint(segment: Any) -> str:
    """A tamper-evident fingerprint of everything that makes a segment evidence.

    Covers revenue, currency/unit, multiple, basis, EV, identity and the
    provenance evidence identity. Recomputed immediately before aggregation,
    status determination and per-share calculation, so a segment mutated after
    it was validated no longer matches its own record and loses eligibility.

    Every numeric input goes through :func:`_canonical_number`, so the digest of
    a live segment equals the digest of its serialized payload. Without that,
    ``as_dict()`` rounding made the two disagree and a valid result was refused
    (T12.1.1R Finding 1).
    """
    payload = {
        "label": str(getattr(segment, "label", "") or ""),
        "activity": str(getattr(segment, "activity", "") or ""),
        "segment_ev": _canonical_number(getattr(segment, "segment_ev", None)),
        "revenue": _canonical_number(getattr(segment, "revenue", None)),
        "ebit": _canonical_number(getattr(segment, "ebit", None)),
        "ebitda": _canonical_number(getattr(segment, "ebitda", None)),
        "applied_multiple": _canonical_number(getattr(segment, "applied_multiple", None)),
        "multiple_basis": str(getattr(segment, "multiple_basis", "") or ""),
        "source": str(getattr(segment, "source", "") or ""),
        "as_of": str(getattr(segment, "as_of", "") or ""),
        "currency": str(getattr(segment, "currency", "") or ""),
        "is_adjustment": bool(getattr(segment, "is_adjustment", False)),
    }
    blob = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# Evidence issuance (T12.1.2)
# ---------------------------------------------------------------------------
#
# T12.1.1 proved that a *sealed* assessment cannot be edited. It did not prove
# that a sealed assessment was ever *issued*: any caller could construct
# ``SegmentProvenance`` records with every flag set, wrap them in an
# ``SegmentProvenanceAssessment`` and call the public ``seal()``. Integrity is
# not authenticity.
#
# A receipt is minted only where a :class:`SourceVerifier` is consulted — the
# :func:`_assess_with_verifier` body shared by :func:`assess_segment_set` and the
# SOTP composition root — and is an HMAC under a process-private
# key over the assessment's identity, its seal and the identity of every
# segment object. It is therefore:
#
#   * unforgeable without the key (a caller cannot compute one);
#   * non-transferable (it names the exact objects it was minted for);
#   * non-reproducible after a copy (``deepcopy`` makes new segment objects);
#   * not serializable (``as_dict()`` omits it, so a reload cannot restore it).
#
# This closes forgery by an ordinary caller using public constructors. It does
# not, and cannot, defend against a caller who executes arbitrary code in this
# process: such a caller can read the key, mint receipts, or patch this module.
# That boundary is documented, not papered over.

_ISSUANCE_KEY: bytes = secrets.token_bytes(32)


def _issuance_receipt(
    assessment: "SegmentProvenanceAssessment",
) -> str:
    """HMAC binding ``assessment`` to its identity, seal and segment objects."""
    payload = {
        "assessment_id": id(assessment),
        "content_seal": assessment.content_seal,
        "segments": [id(s) for s in assessment.segments],
    }
    blob = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hmac.new(_ISSUANCE_KEY, blob.encode("utf-8"), hashlib.sha256).hexdigest()


#: Live assessments that carry authorization, keyed by ``id`` and holding a
#: weak reference so the entry dies with the object. Identity alone is not
#: enough: ``id`` is only unique among *live* objects, so a freed address can be
#: reused. Requiring the registry entry to resolve to this exact object closes
#: that window, and a copy (which has a different ``id``) never gets an entry.
_ISSUED: "Dict[int, Tuple[Any, str]]" = {}


def _issue(assessment: "SegmentProvenanceAssessment") -> "SegmentProvenanceAssessment":
    """Attach a valid receipt. Only :func:`_assess_with_verifier` calls this."""
    receipt = _issuance_receipt(assessment)
    object.__setattr__(assessment, "_issuance", receipt)
    key = id(assessment)
    _ISSUED[key] = (weakref.ref(assessment), receipt)
    # Drop the entry when the assessment dies, so a long-running process does
    # not accumulate one record per assessment ever created.
    weakref.finalize(assessment, _ISSUED.pop, key, None)
    return assessment


def _is_issued(assessment: "SegmentProvenanceAssessment") -> bool:
    """True only for an assessment issued here that is still the same object."""
    entry = _ISSUED.get(id(assessment))
    if entry is None:
        return False
    ref, recorded = entry
    # A stale entry means the address was reused: the weak reference is dead or
    # now points at a different object.
    if ref() is not assessment:
        return False
    receipt = getattr(assessment, "_issuance", "")
    if not isinstance(receipt, str) or not receipt:
        return False
    if not hmac.compare_digest(receipt, recorded):
        return False
    return hmac.compare_digest(recorded, _issuance_receipt(assessment))


def assess_segment_set(
    segments: Sequence[Any],
    *,
    consolidated_revenue: Optional[float] = None,
    require_activity: bool = True,
    ticker: Optional[str] = None,
    reporting_currency: Optional[str] = None,
) -> SegmentProvenanceAssessment:
    """Validate a set of ``SOTPSegment``-like objects against the contract.

    ``segments`` is duck-typed so this can run on caller dicts or internal
    segments.

    **T12.1.3 — no verifier parameter.** This function is the public entry point
    and it consults only the trusted default verifier
    (:class:`LocalFilingRegistryVerifier`). It deliberately takes *no*
    ``verifier`` argument: a verifier decides whether evidence is real, so a
    caller able to supply one could verify its own claim and obtain a
    legitimate-looking issuance receipt for a fabricated set. Removing the
    parameter (rather than validating it) is what closes the hole — there is no
    value of ``verifier`` that makes this function safe, because the danger is
    the *presence* of caller control, not a particular verifier.

    Production code that owns a trusted verifier (the SOTP model) calls the
    private :func:`_assess_with_verifier` directly. That is not a supported
    interface: like any in-process name, it is reachable by a caller who can
    execute code here, and such a caller is already outside every trust
    boundary in this module.

    ``reporting_currency`` is the currency the valuation is expressed in. When
    the verifier reports the filing's currency, the two must agree: a segment
    valued in one currency against a filing stated in another is not evidence,
    and no implicit conversion is performed.
    """
    return _assess_with_verifier(
        segments,
        verifier=None,
        consolidated_revenue=consolidated_revenue,
        require_activity=require_activity,
        ticker=ticker,
        reporting_currency=reporting_currency,
    )


def _assess_with_verifier(
    segments: Sequence[Any],
    *,
    verifier: Optional[SourceVerifier],
    consolidated_revenue: Optional[float] = None,
    require_activity: bool = True,
    ticker: Optional[str] = None,
    reporting_currency: Optional[str] = None,
) -> SegmentProvenanceAssessment:
    """Assessment body that consults an explicit verifier.

    Private on purpose. ``verifier`` is a trusted dependency supplied by the
    composition root (:class:`models.sotp.SOTPModel`), never valuation input.
    ``None`` selects the import-time trusted default, so a caller cannot
    degrade the check by passing nothing.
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

        # ---- Value binding ------------------------------------------------
        # The number SOTP multiplies must be the number the filing states.
        # A verifier that confirms the filing but reports no value cannot
        # authorise any amount, because there would be nothing to compare.
        valued = _coerce_float(getattr(seg, "revenue", None))
        verified_values = getattr(verification, "verified_values", None) or {}
        verified_revenue = _coerce_float(verified_values.get("revenue"))
        # A comparator multiple (e.g. the peer median EV/Revenue) is the one
        # quantity beyond revenue a resolver could attest. Only an explicit,
        # finite, positive figure from the verifier itself counts — the caller's
        # own ``applied_multiple`` is never consulted for this. No production
        # resolver supplies it yet, so this stays False in production and the
        # fail-closed policy holds.
        attested_multiple = _coerce_float(verified_values.get("multiple"))
        multiple_attested = (
            attested_multiple is not None
            and math.isfinite(attested_multiple)
            and attested_multiple > 0
        )
        value_bound = False
        if not verification.verified or not verification.segment_associated:
            pass  # already recorded above; no value can be bound
        elif verified_revenue is None:
            reasons.append(
                "verified filing did not establish a revenue value for this "
                "segment, so the valued amount cannot be bound to it"
            )
        elif valued is None:
            reasons.append(
                f"segment has no revenue to bind (filing states "
                f"{verified_revenue:,.0f})"
            )
        elif not _values_within_binding_tolerance(valued, verified_revenue):
            reasons.append(
                f"valued revenue {valued:,.0f} does not equal the verified "
                f"filing value {verified_revenue:,.0f}; the amount being "
                "multiplied is not the amount the filing states"
            )
        else:
            value_bound = True

        # Currency must agree; no implicit conversion.
        if verification.verified and verified_revenue is not None and reporting_currency:
            fact = getattr(verification, "verified_fact", None)
            fact_currency = str(getattr(fact, "currency", "") or "").upper()
            if fact_currency and fact_currency != str(reporting_currency).upper():
                value_bound = False
                reasons.append(
                    f"filing states this segment in {fact_currency} but the "
                    f"valuation is in {str(reporting_currency).upper()}; no "
                    "currency conversion is performed"
                )

        multiple = _coerce_float(getattr(seg, "applied_multiple", None))
        basis = str(getattr(seg, "multiple_basis", "") or "").strip()
        multiple_plausible = False
        valuation_ok = multiple is not None and bool(basis)
        if multiple is None:
            reasons.append("no applied multiple")
        elif not basis:
            reasons.append(
                "multiple has no declared numerator/denominator basis "
                "(a bare number is not a valuation methodology)"
            )
        elif multiple <= 0:
            reasons.append(f"applied multiple {multiple:g} is not positive")
            valuation_ok = False
        elif multiple > _MAX_PLAUSIBLE_EV_REVENUE_MULTIPLE:
            # A self-consistent EV can still be forged by inflating the multiple:
            # segment_ev = revenue × 1e9 passes any EV-vs-revenue check because
            # the caller controls both sides. The magnitude itself is the tell.
            reasons.append(
                f"applied multiple {multiple:g}× exceeds the plausible ceiling "
                f"{_MAX_PLAUSIBLE_EV_REVENUE_MULTIPLE:g}× — not a valuation "
                "assumption but a multiplier for manufacturing an enterprise value"
            )
            valuation_ok = False
        else:
            multiple_plausible = True

        # ---- Methodology semantics (T12) -----------------------------------
        # ``multiple_basis`` is no longer trusted as arbitrary free text: it must
        # resolve to a method in a closed vocabulary. This does NOT verify the
        # multiple — a caller can name "EV/Revenue" and still supply 180× — and it
        # deliberately does not require the denominator field to be present: T10
        # binds the EV identity to *verified revenue* regardless of the declared
        # basis, because revenue is the only quantity the resolver attests. What
        # recognition buys is that an unrecognised label can no longer pass as a
        # methodology, and that mixing can be reasoned about at set level.
        # Provenance is a separate dimension (``multiple_evidence_verified``)
        # that no source here can supply.
        methodology = parse_multiple_methodology(basis)
        methodology_ok = False
        if multiple is not None and basis:
            if not methodology.recognised:
                reasons.append(
                    f"multiple basis {basis!r} is not a recognised valuation "
                    "methodology; the method cannot be inferred from a free-text "
                    "label"
                )
                valuation_ok = False
            else:
                methodology_ok = True

        # ---- Enterprise-value binding -------------------------------------
        # ``value_bound`` only ties the *revenue* to the filing. The number SOTP
        # actually sums is ``segment_ev``, so a verified $1e10 revenue can sit
        # next to a forged $1e14 EV and the set would still read as evidence.
        # The segment's own arithmetic is EV = revenue × multiple; require the
        # summed EV to equal that identity.
        #
        # The denominator is deliberately the *verified* revenue even when the
        # declared basis names EBIT/EBITDA: revenue is the only quantity the
        # resolver attests. Binding against ebit/ebitda would let a caller set
        # both the numerator and the (unverified) denominator and forge a
        # self-consistent EV — reintroducing the exact hole this closes.
        valued_ev = _coerce_float(getattr(seg, "segment_ev", None))
        expected_ev: Optional[float] = None
        ev_bound = False
        if multiple is not None and multiple_plausible and verified_revenue is not None:
            expected_ev = float(verified_revenue) * float(multiple)
            if valued_ev is None:
                reasons.append(
                    "segment declares no enterprise value, so the summed amount "
                    "cannot be bound to revenue × multiple"
                )
            elif not _values_within_binding_tolerance(valued_ev, expected_ev):
                reasons.append(
                    f"segment EV {valued_ev:,.0f} does not equal verified revenue "
                    f"{verified_revenue:,.0f} × multiple {multiple:g} = "
                    f"{expected_ev:,.0f}; the amount added to the total is not the "
                    "amount the declared valuation produces"
                )
            else:
                ev_bound = True

        if verification.verified and not verification.segment_associated:
            reasons.append(
                "verified filing does not establish the claimed segment data"
            )

        # An attested multiple authorizes *only* its own value, *in its own
        # methodology*. A multiple is a ratio, so the bare number is not the
        # evidence: an attested 30× EV/Revenue says nothing about a 30× P/E.
        # Requiring the verifier to name the basis it attested closes that gap;
        # an attestation with no basis authorises nothing.
        multiple_verified = False
        if multiple_attested:
            attested_basis = parse_multiple_methodology(
                getattr(verification, "verified_multiple_basis", None)
            )
            if multiple is None or not math.isclose(
                float(multiple), float(attested_multiple), rel_tol=1e-9, abs_tol=1e-9
            ):
                reasons.append(
                    f"applied multiple {multiple!r} does not match the "
                    f"verifier-attested multiple {attested_multiple:g}; an "
                    "attestation authorizes only the value it attests"
                )
            elif attested_basis is MultipleMethodology.UNKNOWN:
                reasons.append(
                    "verifier attested a multiple without naming the "
                    "methodology it is expressed in; a bare ratio cannot "
                    "authorize an applied multiple whose basis is "
                    f"{basis!r}"
                )
            elif attested_basis is not methodology:
                reasons.append(
                    f"verifier attested {attested_multiple:g}x as "
                    f"{attested_basis.value!r} but the segment applies it as "
                    f"{methodology.value!r}; an attestation is bound to its "
                    "own methodology"
                )
            else:
                multiple_verified = True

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
            value_bound=value_bound,
            verified_value=verified_revenue,
            valued_value=valued,
            ev_bound=ev_bound,
            expected_ev=expected_ev,
            valued_ev=valued_ev,
            methodology_validated=methodology_ok,
            methodology=methodology.value,
            # No production resolver attests a comparator multiple (T11), so
            # this is False unless the verifier explicitly reported one under
            # ``verified_values["multiple"]``. The caller's own
            # ``applied_multiple`` never reaches this line.
            multiple_evidence_verified=multiple_verified,
            evidence_fingerprint=segment_evidence_fingerprint(seg),
            economic_activity_validated=bool(activity),
            valuation_basis_validated=valuation_ok,
            reconciliation_validated=False,
            verification_authority=verification.authority,
            tier=tier,
            availability=(
                DataAvailability.AVAILABLE if info["present"]
                else DataAvailability.MISSING
            ),
            reasons=tuple(reasons),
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
            value_bound=prov.value_bound,
            verified_value=prov.verified_value,
            valued_value=prov.valued_value,
            ev_bound=prov.ev_bound,
            expected_ev=prov.expected_ev,
            valued_ev=prov.valued_ev,
            methodology_validated=prov.methodology_validated,
            methodology=prov.methodology,
            multiple_evidence_verified=prov.multiple_evidence_verified,
            evidence_fingerprint=prov.evidence_fingerprint,
            economic_activity_validated=prov.economic_activity_validated,
            valuation_basis_validated=prov.valuation_basis_validated,
            reconciliation_validated=ok,
            verification_authority=prov.verification_authority,
            tier=prov.tier,
            availability=prov.availability,
            reasons=tuple(prov.reasons) + tuple(extra),
        ))

    all_validated = (
        len(finalized) >= 2
        and all(p.validated for p in finalized)
        and not set_invalid
    )
    # Formal eligibility is stricter than ``all_validated``: it additionally
    # requires independent multiple evidence on every segment. Since no source in
    # this repository can supply that, an external set is never formally
    # eligible today, and SOLVED is therefore unreachable for external input.
    all_formally_eligible = (
        all_validated and all(p.formally_eligible for p in finalized)
    )
    if len(finalized) < 2:
        set_reasons.append(
            f"only {len(finalized)} business segment(s); a sum-of-parts needs at least two"
        )

    # ---- multiple-evidence set verdict (T12) ----------------------------
    # ``any_multiple_unverified`` is the fail-closed trigger: every segment's
    # revenue and EV arithmetic reconcile, but at least one multiple has no
    # independent evidence. That is the normal state of every external segment
    # today, so this is what maps a plausible fabricated multiple (180×, 999×)
    # to diagnostic-only rather than SOLVED.
    any_multiple_unverified = any(
        p.revenue_evidence_valid
        and p.ev_math_valid
        and not p.multiple_evidence_verified
        for p in finalized
    )
    if any_multiple_unverified:
        set_reasons.append(
            "at least one segment's applied multiple has no independent evidence; "
            "a verified revenue and a consistent EV do not establish multiple "
            "provenance, so the set cannot be formally SOLVED"
        )

    # The narrower condition: *only* multiple evidence is missing. When this
    # holds the set is a coherent diagnostic valuation — the fail-closed policy
    # maps it to APPROXIMATE / display-only rather than refusing it outright, so
    # a caller keeps a reference number while losing formal standing.
    only_multiple_unverified = (
        len(finalized) >= 2
        and not set_invalid
        and all(p.evidence_complete_except_multiple for p in finalized)
    )

    # Mixed methodologies are legitimate in a real sum-of-parts, but an
    # *unrecognised* basis alongside recognised ones means the caller is relying
    # on free text the gate cannot reason about.
    recognised = {p.methodology for p in finalized if p.methodology != "UNKNOWN"}
    methodology_conflict = (
        len(recognised) > 1 and any(p.methodology == "UNKNOWN" for p in finalized)
    )
    if methodology_conflict:
        set_reasons.append(
            "segments mix recognised and unrecognised multiple methodologies; the "
            "unrecognised basis cannot be reasoned about"
        )

    assessment = SegmentProvenanceAssessment(
        segments=tuple(finalized),
        all_validated=all_validated,
        all_formally_eligible=all_formally_eligible,
        any_pending_validation=any(p.pending_validation for p in finalized),
        set_invalid=set_invalid,
        any_multiple_unverified=any_multiple_unverified,
        only_multiple_unverified=only_multiple_unverified,
        methodology_conflict=methodology_conflict,
        reasons=tuple(set_reasons),
    )
    # Seal last, over the finished object: this is the value the decision
    # compares against, so any later edit to a verdict-bearing field shows up.
    sealed = replace(assessment, content_seal=assessment.seal())
    # ...then mint the issuance receipt. Only this function knows a verifier was
    # consulted, so only this function may authorize formal standing.
    return _issue(sealed)


__all__ = [
    "LocalFilingRegistryVerifier",
    "MultipleMethodology",
    "SegmentProvenance",
    "SegmentProvenanceAssessment",
    "SourceVerification",
    "SourceVerifier",
    "assess_segment_set",
    "classify_source_reference",
    "extract_accession",
    "normalize_period",
    "parse_multiple_methodology",
    "periods_match",
    "segment_evidence_fingerprint",
]
