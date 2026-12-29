"""Tier-2 current-period selector and observation↔XBRL-fact matcher (isolated).

Given a :class:`~data.filing_facts.FilingFactObservation` and the parsed facts of a
retrieved original-filing XBRL instance, decide whether the observation corresponds
to *exactly one* parsed fact under exact identity rules.

This is a pure verification primitive. It does not fetch, persist, mint provenance,
sign, qualify, or alter valuation. A ``MATCHED`` result means "this parsed fact
corresponds to this observation under the supplied filing identity"; it is **not**
SEC-origin authentication and **not** Tier-2 production integration.

Primary rule: a fact is never accepted because its numeric value matches. Numeric
equality is only one of several required conditions; a false match is worse than a
rejected valid observation.
"""
from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from enum import Enum
from typing import Any, Optional, Tuple

from data.filing_artifact_bundle import ArtifactRole
from data.filing_facts import FilingFactObservation
from data.filing_instance_facts import (
    Context,
    Dimension,
    Fact,
    FilingInstanceResult,
    Period,
    Unit,
    parse_consolidated_facts,
)

__all__ = [
    "MatchStatus",
    "MatchResult",
    "SelectionStatus",
    "SelectionResult",
    "ArtifactBoundInstance",
    "BindResult",
    "bind_artifact_instance",
    "select_eligible_facts",
    "match_observation_to_fact",
    "verify_observation",
]

# ---------------------------------------------------------------------------
# Explicit taxonomy → namespace allow-list (only these are verifiable).
# A namespace not under a known taxonomy prefix is *unverifiable* (UNSUPPORTED),
# never silently accepted. Prefix→namespace year is not guessed.
# ---------------------------------------------------------------------------
_TAXONOMY_NAMESPACES: dict[str, Tuple[str, ...]] = {
    "us-gaap": (
        "http://fasb.org/us-gaap/",
        "https://fasb.org/us-gaap/",
        "http://xbrl.us/us-gaap/",
        "https://xbrl.us/us-gaap/",
    ),
    "ifrs-full": (
        "http://xbrl.ifrs.org/taxonomy/",
        "https://xbrl.ifrs.org/taxonomy/",
        "http://www.ifrs.org/ifrs-full/",
        "https://www.ifrs.org/ifrs-full/",
    ),
    "dei": (
        "http://xbrl.sec.gov/dei/",
        "https://xbrl.sec.gov/dei/",
        "http://fasb.org/dei/",
        "https://fasb.org/dei/",
    ),
    "srt": (
        "http://fasb.org/srt/",
        "https://fasb.org/srt/",
        "http://xbrl.us/srt/",
        "https://xbrl.us/srt/",
    ),
    "invest": ("http://xbrl.sec.gov/invest/", "https://xbrl.sec.gov/invest/"),
    "country": ("http://xbrl.sec.gov/country/", "https://xbrl.sec.gov/country/"),
    "currency": ("http://xbrl.sec.gov/currency/", "https://xbrl.sec.gov/currency/"),
    "stpr": ("http://xbrl.sec.gov/stpr/", "https://xbrl.sec.gov/stpr/"),
    "ecd": ("http://xbrl.sec.gov/ecd/", "https://xbrl.sec.gov/ecd/"),
}


class MatchStatus(str, Enum):
    MATCHED = "MATCHED"
    NO_MATCH = "NO_MATCH"
    AMBIGUOUS = "AMBIGUOUS"
    UNSUPPORTED = "UNSUPPORTED"
    INVALID_INPUT = "INVALID_INPUT"
    IDENTITY_MISMATCH = "IDENTITY_MISMATCH"


class SelectionStatus(str, Enum):
    ELIGIBLE_ONE = "ELIGIBLE_ONE"
    ELIGIBLE_MANY = "ELIGIBLE_MANY"
    NONE = "NONE"
    UNSUPPORTED = "UNSUPPORTED"
    INVALID_INPUT = "INVALID_INPUT"
    IDENTITY_MISMATCH = "IDENTITY_MISMATCH"


#: Opaque capability proving a ``MATCHED`` result was produced by this module.
class _MatchAuthority:
    __slots__ = ()


_MATCH_AUTHORITY = _MatchAuthority()


@dataclass(frozen=True)
class MatchResult:
    """Immutable, explicit outcome of matching one observation to one fact.

    A ``MATCHED`` result may only be produced by this module (a private capability
    is required); a caller cannot fabricate a trusted ``MATCHED`` by supplying
    metadata. ``matched_artifact`` is the exact filing-artifact identity the fact
    was read from — a correspondence anchor, **not** proof of SEC authenticity.
    """

    status: MatchStatus
    reason: str
    detail: str = ""
    observation_concept: Optional[str] = None
    observation_accession: Optional[str] = None
    observation_period_end: Optional[date] = None
    matched_fact: Optional[Fact] = None
    matched_artifact: Optional[Any] = None
    candidate_count: int = 0
    diagnostics: Tuple[str, ...] = ()
    # T228: ``init=False`` — never a caller-supplied constructor argument and never
    # carried by ``dataclasses.replace()`` (which only passes ``init=True`` fields).
    # A reconstructed result therefore has ``_authority=None`` and fails closed.
    _authority: Any = field(default=None, init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        if type(self) is not MatchResult:
            raise ValueError("MatchResult must not be subclassed")
        if self.status is MatchStatus.MATCHED:
            if self._authority is not _MATCH_AUTHORITY:
                raise ValueError("MATCHED results may only be constructed by the matcher")
            if self.matched_fact is None or self.matched_artifact is None:
                raise ValueError("MATCHED requires both matched_fact and matched_artifact")
        else:
            if self.matched_fact is not None or self.matched_artifact is not None:
                raise ValueError("only MATCHED results may carry a matched fact/artifact")
            if self._authority is not None:
                raise ValueError("non-MATCHED results must not carry authority")

    @property
    def ok(self) -> bool:
        return (
            type(self) is MatchResult
            and self.status is MatchStatus.MATCHED
            and self._authority is _MATCH_AUTHORITY
        )


@dataclass(frozen=True)
class SelectionResult:
    """Immutable outcome of current-period selection (a pre-filter for matching)."""

    status: SelectionStatus
    eligible: Tuple[Fact, ...] = ()
    reason: str = ""
    detail: str = ""
    diagnostics: Tuple[str, ...] = ()


#: Opaque capability proving an ``ArtifactBoundInstance`` came from the binder.
#: This is a structural guard against accidental misuse, **not** a cryptographic
#: boundary against code executing in the same Python process.
class _BindAuthority:
    __slots__ = ()


_BIND_AUTHORITY = _BindAuthority()


@dataclass(frozen=True)
class ArtifactBoundInstance:
    """Parsed XBRL facts bound to the exact bytes and identity of one artifact.

    Only :func:`bind_artifact_instance` may construct this: the parsed
    ``instance_result`` was produced from the artifact's exact ``body`` bytes, the
    digest was recomputed from those bytes and checked against ``identity.sha256``,
    and the role/CIK/accession were checked against the identity. A caller cannot
    pair an arbitrary parsed result with an unrelated artifact.
    """

    identity: Any                       # FilingArtifactIdentity of the XBRL instance
    instance_result: FilingInstanceResult
    cik: str
    accession: str
    form: str
    sha256: str
    byte_length: int
    # T228: ``init=False`` — not a caller-supplied constructor argument and never
    # carried by ``dataclasses.replace()``. Only the module-private factory
    # (:func:`_construct_bound`) sets it, after bind verification.
    _authority: Any = field(default=None, init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        if type(self) is not ArtifactBoundInstance:
            raise ValueError("ArtifactBoundInstance must not be subclassed")
        if self._authority is not _BIND_AUTHORITY:
            raise ValueError(
                "ArtifactBoundInstance may only be produced by bind_artifact_instance()"
            )
        if not isinstance(self.instance_result, FilingInstanceResult):
            raise ValueError("instance_result must be a FilingInstanceResult")

    @property
    def facts(self) -> Tuple[Fact, ...]:
        return self.instance_result.facts


@dataclass(frozen=True)
class BindResult:
    """Outcome of binding a bundle's exact bytes to parsed facts."""

    bound: Optional[ArtifactBoundInstance] = None
    refusal_code: str = ""
    refusal_detail: str = ""

    @property
    def ok(self) -> bool:
        return self.bound is not None and not self.refusal_code


# ---------------------------------------------------------------------------
# Private construction factories (T228)
# ---------------------------------------------------------------------------
# These build the exact runtime type via ``object.__new__`` + ``object.__setattr__``
# and set the private capability. They are module-private (leading underscore), take
# no caller-supplied ``_authority`` parameter, and are invoked only on the verified
# paths (``bind_artifact_instance`` / ``match_observation_to_fact`` / the
# duplicate-equivalent branch of ``verify_observation``). Under the stated
# same-process threat model (ordinary public Python constructs — ``dataclasses``,
# subclassing — not arbitrary ``object.__new__``/``__setattr__`` misuse) this is the
# only way an authoritative instance/result is produced.
def _construct_bound(
    *, identity: Any, instance_result: FilingInstanceResult, cik: str,
    accession: str, form: str, sha256: str, byte_length: int,
) -> ArtifactBoundInstance:
    obj = object.__new__(ArtifactBoundInstance)
    object.__setattr__(obj, "identity", identity)
    object.__setattr__(obj, "instance_result", instance_result)
    object.__setattr__(obj, "cik", cik)
    object.__setattr__(obj, "accession", accession)
    object.__setattr__(obj, "form", form)
    object.__setattr__(obj, "sha256", sha256)
    object.__setattr__(obj, "byte_length", byte_length)
    object.__setattr__(obj, "_authority", _BIND_AUTHORITY)
    return obj


def _construct_match(
    *, status: MatchStatus, reason: str, detail: str = "",
    observation_concept: Optional[str] = None,
    observation_accession: Optional[str] = None,
    observation_period_end: Optional[date] = None,
    matched_fact: Optional[Fact] = None, matched_artifact: Optional[Any] = None,
    candidate_count: int = 0, diagnostics: Tuple[str, ...] = (),
) -> MatchResult:
    if status is MatchStatus.MATCHED and (matched_fact is None or matched_artifact is None):
        raise ValueError("MATCHED requires both matched_fact and matched_artifact")
    obj = object.__new__(MatchResult)
    object.__setattr__(obj, "status", status)
    object.__setattr__(obj, "reason", reason)
    object.__setattr__(obj, "detail", detail)
    object.__setattr__(obj, "observation_concept", observation_concept)
    object.__setattr__(obj, "observation_accession", observation_accession)
    object.__setattr__(obj, "observation_period_end", observation_period_end)
    object.__setattr__(obj, "matched_fact", matched_fact)
    object.__setattr__(obj, "matched_artifact", matched_artifact)
    object.__setattr__(obj, "candidate_count", candidate_count)
    object.__setattr__(obj, "diagnostics", diagnostics)
    object.__setattr__(obj, "_authority", _MATCH_AUTHORITY)
    return obj


# ---------------------------------------------------------------------------
# Normalisation helpers (pure; never fabricate a missing identity)
# ---------------------------------------------------------------------------
def _blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _norm_cik(value: Any) -> Optional[str]:
    s = str(value or "").strip()
    if not s or not s.isdigit():
        return None
    return s.lstrip("0") or "0"


def _norm_accession(value: Any) -> Optional[str]:
    s = str(value or "").strip()
    if not s:
        return None
    if "-" in s:
        return s
    if len(s) == 18 and s.isdigit():
        return f"{s[:10]}-{s[10:12]}-{s[12:]}"
    return s


def _concept_taxonomy_local(prov: Any) -> Tuple[Optional[str], str]:
    """Return (taxonomy, local_name). Taxonomy from the field and/or concept prefix."""
    concept = str(getattr(prov, "concept", "") or "").strip()
    field_tax = getattr(prov, "taxonomy", None)
    field_tax = str(field_tax).strip().lower() if not _blank(field_tax) else None
    prefix = None
    local = concept
    if ":" in concept:
        prefix, local = concept.split(":", 1)
        prefix = prefix.strip().lower() or None
        local = local.strip()
    if field_tax and prefix and field_tax != prefix:
        # Contradictory identity — caller must not "pick one".
        return (None, local)
    return (field_tax or prefix, local)


def _namespace_matches(taxonomy: Optional[str], namespace: Optional[str]) -> Optional[bool]:
    """True/False if the taxonomy is known; None if unverifiable (unknown taxonomy)."""
    if not taxonomy:
        return None
    prefixes = _TAXONOMY_NAMESPACES.get(taxonomy)
    if not prefixes:
        return None
    ns = namespace or ""
    return any(ns.startswith(p) for p in prefixes)


def _unit_local(unit: Optional[Unit]) -> Optional[str]:
    """Local-name unit string (no namespace), e.g. ``USD`` or ``USD/shares``."""
    if unit is None:
        return None
    num = "*".join(q.local_name for q in unit.numerator) or "1"
    if not unit.denominator:
        return num
    den = "*".join(q.local_name for q in unit.denominator)
    return f"{num}/{den}"


def _split_qname(text: Any) -> Tuple[Optional[str], str]:
    """Split an axis/member string into (namespace_or_None, local).

    Only Clark notation ``{namespace}local`` yields a verifiable namespace. A bare
    local name or ``prefix:local`` yields ``None`` (namespace unverifiable) — it is
    never guessed from a prefix.
    """
    s = str(text or "").strip()
    if not s:
        return (None, "")
    if s.startswith("{") and "}" in s:
        ns, local = s[1:].split("}", 1)
        return (ns, local)
    if ":" in s:
        _prefix, local = s.split(":", 1)
        return (None, local)
    return (None, s)


def _fact_dims_key(fact: Fact) -> Tuple[Tuple[Any, ...], ...]:
    return tuple(
        sorted(
            (
                d.kind,
                d.axis.namespace,
                d.axis.local_name,
                d.member.namespace if d.member is not None else None,
                d.member.local_name if d.member is not None else None,
                d.typed_content,
            )
            for d in fact.context.dimensions
        )
    )


def _values_equal(obs_value: Any, fact_value: Optional[Decimal]) -> bool:
    """Exact numeric identity between a Company Facts value and an XBRL fact.

    This is deliberately exact ``Decimal(str(observation)) == fact_value``.
    ``Fact.decimals`` is retained as metadata but is **not** used to establish
    equivalence: a valid fact reported at coarser precision can therefore be
    refused when the observation carries a different rounded value. That is a
    fail-closed false refusal, never a false acceptance. A decimals-aware
    equivalence policy would require a separate accounting-policy decision.
    """
    if fact_value is None:
        return False
    if isinstance(obs_value, bool) or not isinstance(obs_value, (int, float)):
        return False
    try:
        if not math.isfinite(float(obs_value)):
            return False
        return Decimal(str(obs_value)) == fact_value
    except Exception:  # noqa: BLE001 - any conversion failure is a non-match
        return False


# ---------------------------------------------------------------------------
# Checks — each returns (status, reason, detail) or None when satisfied
# ---------------------------------------------------------------------------
def _entity_check(prov_cik: Any, context: Context) -> Optional[Tuple[MatchStatus, str, str]]:
    ident = context.entity_identifier
    if _blank(ident):
        return (MatchStatus.IDENTITY_MISMATCH, "entity_identifier_missing",
                "context has no entity identifier")
    if _norm_cik(ident) is None:
        return (MatchStatus.IDENTITY_MISMATCH, "entity_identifier_invalid",
                f"entity_identifier={ident!r} is not a CIK")
    if _norm_cik(ident) != _norm_cik(prov_cik):
        return (MatchStatus.IDENTITY_MISMATCH, "entity_identifier_mismatch",
                f"observation cik={prov_cik!r} fact entity={ident!r}")
    scheme = str(context.entity_scheme or "").strip().lower()
    if scheme and "cik" not in scheme:
        return (MatchStatus.IDENTITY_MISMATCH, "entity_scheme_not_cik",
                f"entity_scheme={context.entity_scheme!r} is not a CIK scheme")
    return None


def _period_check(prov: Any, period: Period) -> Optional[Tuple[MatchStatus, str, str]]:
    period_start = getattr(prov, "period_start", None)
    period_end = getattr(prov, "period_end", None)
    if period_start is None:
        # Instant observation — the fact must be an exact instant.
        if period.period_type != "instant":
            return (MatchStatus.NO_MATCH, "period_type_mismatch",
                    f"observation is instant, fact is {period.period_type!r}")
        if period.instant != period_end:
            return (MatchStatus.NO_MATCH, "instant_date_mismatch",
                    f"observation instant={period_end!r} fact instant={period.instant!r}")
        return None
    # Duration observation — exact start AND end; no overlap, no inference.
    if period.period_type != "duration":
        return (MatchStatus.NO_MATCH, "period_type_mismatch",
                f"observation is duration, fact is {period.period_type!r}")
    if period.start != period_start:
        return (MatchStatus.NO_MATCH, "duration_start_mismatch",
                f"observation start={period_start!r} fact start={period.start!r}")
    if period.end != period_end:
        return (MatchStatus.NO_MATCH, "duration_end_mismatch",
                f"observation end={period_end!r} fact end={period.end!r}")
    return None


def _dimensions_check(
    obs_dims: Tuple[Tuple[str, str], ...], fact_dims: Tuple[Dimension, ...]
) -> Optional[Tuple[MatchStatus, str, str]]:
    fact_pairs = []
    for d in fact_dims:
        if d.kind == "typed" or d.typed_content is not None:
            return (MatchStatus.UNSUPPORTED, "typed_dimension_unsupported",
                    "typed dimensions are not supported")
        if d.kind != "explicit" or d.member is None:
            return (MatchStatus.UNSUPPORTED, "dimension_shape_unsupported",
                    f"dimension kind={d.kind!r} (only explicit axis+member supported)")
        fact_pairs.append(
            (d.axis.namespace, d.axis.local_name, d.member.namespace, d.member.local_name)
        )

    if not obs_dims:
        if fact_pairs:
            return (MatchStatus.NO_MATCH, "observation_undimensioned_fact_dimensioned",
                    "observation is issuer-wide but the fact carries dimensions")
        return None

    if not fact_pairs:
        return (MatchStatus.NO_MATCH, "observation_dimensioned_fact_undimensioned",
                "observation is dimensioned but the fact is issuer-wide")

    obs_parsed = [_split_qname(a) + _split_qname(m) for (a, m) in obs_dims]
    fact_locals = sorted((ap, mp) for (_an, ap, _mn, mp) in fact_pairs)
    obs_locals = sorted((ap, mp) for (_an, ap, _mn, mp) in obs_parsed)
    if fact_locals != obs_locals:
        return (MatchStatus.NO_MATCH, "dimension_members_mismatch",
                f"observation dims={obs_locals!r} fact dims={fact_locals!r}")

    # Namespace identity for the observation side is only verifiable in Clark form.
    if any(an is None or mn is None for (an, _al, mn, _ml) in obs_parsed):
        return (MatchStatus.UNSUPPORTED, "dimension_namespace_unverified",
                "observation dimension pairs do not carry QName namespace identity")

    # Unique locals required to map observation pairs onto fact pairs.
    if len(set(fact_locals)) != len(fact_locals):
        return (MatchStatus.UNSUPPORTED, "dimension_locals_ambiguous",
                "duplicate dimension local names cannot be disambiguated")
    by_local = {(ap, mp): (an, mn) for (an, ap, mn, mp) in fact_pairs}
    for (an, al, mn, ml) in obs_parsed:
        fan, fmn = by_local[(al, ml)]
        if an != fan or mn != fmn:
            return (MatchStatus.NO_MATCH, "dimension_namespace_mismatch",
                    f"observation axis/member namespace differs from fact for {al!r}/{ml!r}")
    return None


# ---------------------------------------------------------------------------
# Context validation shared by selector and matcher
# ---------------------------------------------------------------------------
def _refusal(
    status: MatchStatus,
    reason: str,
    detail: str,
    observation: Any,
    *,
    candidate_count: int = 0,
    diagnostics: Tuple[str, ...] = (),
) -> MatchResult:
    prov = getattr(observation, "provenance", None)
    return MatchResult(
        status=status,
        reason=reason,
        detail=detail,
        observation_concept=getattr(prov, "concept", None),
        observation_accession=getattr(prov, "accession_number", None),
        observation_period_end=getattr(prov, "period_end", None),
        candidate_count=candidate_count,
        diagnostics=diagnostics,
    )


@dataclass(frozen=True)
class _FilingRef:
    cik: Optional[str]
    accession: Optional[str]
    form: str
    identity: Any


def _filing_ref(source: Any) -> Optional[_FilingRef]:
    """Extract (cik, accession, form, instance identity) from a bundle or bound instance.

    Callers must pass an already-validated source: an ``ArtifactBoundInstance`` or a
    filing bundle. An invalid ``bound=`` argument is rejected at the public matcher
    boundaries (``bound_instance_type_invalid``) before reaching here, so a
    duck-typed object is never treated as an ordinary filing bundle.
    """
    if source is None:
        return None
    if isinstance(source, ArtifactBoundInstance):
        return _FilingRef(source.cik, source.accession, source.form, source.identity)
    instance = getattr(source, "xbrl_instance", None)
    return _FilingRef(
        getattr(source, "cik", None),
        getattr(source, "accession", None),
        str(getattr(source, "form", "") or ""),
        getattr(instance, "identity", None),
    )


def _validate_context(observation: Any, source: Any) -> Optional[MatchResult]:
    if not isinstance(observation, FilingFactObservation):
        return MatchResult(status=MatchStatus.INVALID_INPUT,
                           reason="observation_type_invalid",
                           detail=f"got {type(observation).__name__}")
    issues = observation.issues()
    if issues:
        detail = "; ".join(f"{i.code.value}:{i.detail}" for i in issues[:6])
        return _refusal(MatchStatus.INVALID_INPUT, "observation_invalid", detail, observation)

    prov = observation.provenance
    taxonomy, local = _concept_taxonomy_local(prov)
    if not local:
        return _refusal(MatchStatus.INVALID_INPUT, "concept_missing", "", observation)
    if taxonomy is None:
        return _refusal(MatchStatus.UNSUPPORTED, "taxonomy_missing",
                        "concept namespace cannot be verified without a taxonomy", observation)
    if taxonomy not in _TAXONOMY_NAMESPACES:
        return _refusal(MatchStatus.UNSUPPORTED, "taxonomy_unsupported",
                        f"taxonomy={taxonomy!r}", observation)

    ref = _filing_ref(source)
    if ref is None:
        return _refusal(MatchStatus.UNSUPPORTED, "filing_identity_missing",
                        "no filing bundle supplied", observation)
    b_cik = _norm_cik(ref.cik)
    b_acc = _norm_accession(ref.accession)
    b_form = ref.form.strip()
    if b_cik is None or b_acc is None or not b_form:
        return _refusal(MatchStatus.UNSUPPORTED, "filing_identity_incomplete",
                        "bundle is missing cik/accession/form", observation)
    if b_form.upper().endswith("/A"):
        return _refusal(MatchStatus.IDENTITY_MISMATCH, "amendment_not_allowed",
                        f"bundle form={b_form!r} is an amendment", observation)
    if str(prov.form or "").strip().upper().endswith("/A"):
        return _refusal(MatchStatus.IDENTITY_MISMATCH, "amendment_not_allowed",
                        f"observation form={prov.form!r} is an amendment", observation)
    if _norm_cik(prov.cik) != b_cik:
        return _refusal(MatchStatus.IDENTITY_MISMATCH, "cik_mismatch",
                        f"observation cik={prov.cik!r} bundle cik={b_cik!r}", observation)
    if _norm_accession(prov.accession_number) != b_acc:
        return _refusal(MatchStatus.IDENTITY_MISMATCH, "accession_mismatch",
                        f"observation accession={prov.accession_number!r} bundle={b_acc!r}",
                        observation)
    if str(prov.form or "").strip().upper() != b_form.upper():
        return _refusal(MatchStatus.IDENTITY_MISMATCH, "form_mismatch",
                        f"observation form={prov.form!r} bundle form={b_form!r}", observation)

    if ref.identity is None:
        return _refusal(MatchStatus.UNSUPPORTED, "instance_identity_missing",
                        "bundle carries no xbrl_instance identity", observation)
    return None


# ---------------------------------------------------------------------------
# Artifact binding — parse the bundle's exact bytes and bind the parse to identity
# ---------------------------------------------------------------------------
def _is_hex_sha256(value: str) -> bool:
    return len(value) == 64 and all(c in "0123456789abcdef" for c in value)


def bind_artifact_instance(filing_bundle: Any) -> BindResult:
    """Parse a bundle's exact ``xbrl_instance.body`` and bind the result to identity.

    Fail-closed steps: bundle/xbrl_instance/identity/body present; role is
    ``XBRL_INSTANCE``; identity CIK/accession are present and equal the bundle's;
    ``identity.sha256`` is a well-formed digest equal to the digest **recomputed
    from the exact bytes**; ``identity.byte_length`` (when an int) equals the body
    length. Only then are the bytes parsed. The returned ``ArtifactBoundInstance``
    retains the exact identity; it cannot be constructed outside this function.
    """
    if filing_bundle is None:
        return BindResult(refusal_code="filing_bundle_missing", refusal_detail="no bundle")
    instance = getattr(filing_bundle, "xbrl_instance", None)
    if instance is None:
        return BindResult(refusal_code="xbrl_instance_missing",
                          refusal_detail="bundle has no xbrl_instance artifact")
    identity = getattr(instance, "identity", None)
    body = getattr(instance, "body", None)
    if identity is None:
        return BindResult(refusal_code="instance_identity_missing",
                          refusal_detail="xbrl_instance has no identity")
    if not isinstance(body, (bytes, bytearray)) or not body:
        return BindResult(refusal_code="instance_body_missing",
                          refusal_detail="xbrl_instance has no body bytes")

    role = getattr(identity, "role", None)
    role_value = getattr(role, "value", role)
    if role_value != ArtifactRole.XBRL_INSTANCE.value:
        return BindResult(refusal_code="wrong_artifact_role",
                          refusal_detail=f"identity role={role_value!r} is not XBRL_INSTANCE")

    b_cik = _norm_cik(getattr(filing_bundle, "cik", None))
    b_acc = _norm_accession(getattr(filing_bundle, "accession", None))
    i_cik = _norm_cik(getattr(identity, "cik", None))
    i_acc = _norm_accession(getattr(identity, "accession", None))
    if not b_cik or not b_acc or not i_cik or not i_acc:
        return BindResult(refusal_code="identity_incomplete",
                          refusal_detail="cik/accession missing on bundle or identity")
    if b_cik != i_cik:
        return BindResult(refusal_code="cik_mismatch",
                          refusal_detail=f"bundle cik={b_cik!r} identity cik={i_cik!r}")
    if b_acc != i_acc:
        return BindResult(refusal_code="accession_mismatch",
                          refusal_detail=f"bundle accession={b_acc!r} identity accession={i_acc!r}")

    declared = str(getattr(identity, "sha256", "") or "").strip().lower()
    if not _is_hex_sha256(declared):
        return BindResult(refusal_code="identity_digest_missing_or_malformed",
                          refusal_detail="identity.sha256 is not 64 lowercase hex chars")
    actual = hashlib.sha256(bytes(body)).hexdigest()
    if actual != declared:
        return BindResult(refusal_code="digest_mismatch",
                          refusal_detail="recomputed sha256 does not match identity.sha256")

    declared_len = getattr(identity, "byte_length", None)
    if isinstance(declared_len, int) and not isinstance(declared_len, bool):
        if declared_len != len(body):
            return BindResult(refusal_code="byte_length_mismatch",
                              refusal_detail=f"identity byte_length={declared_len} body={len(body)}")

    parsed = parse_consolidated_facts(bytes(body))
    form = str(getattr(filing_bundle, "form", "") or "").strip()
    bound = _construct_bound(
        identity=identity,
        instance_result=parsed,
        cik=b_cik,
        accession=b_acc,
        form=form,
        sha256=actual,
        byte_length=len(body),
    )
    return BindResult(bound=bound)


# ---------------------------------------------------------------------------
# Selector — current-period eligibility (pre-filter)
# ---------------------------------------------------------------------------
def select_eligible_facts(
    observation: Any, instance_result: Any, *, filing_bundle: Any,
    strict_dimensions: bool = False,
) -> SelectionResult:
    ctx = _validate_context(observation, filing_bundle)
    if ctx is not None:
        status = {
            MatchStatus.UNSUPPORTED: SelectionStatus.UNSUPPORTED,
            MatchStatus.INVALID_INPUT: SelectionStatus.INVALID_INPUT,
            MatchStatus.IDENTITY_MISMATCH: SelectionStatus.IDENTITY_MISMATCH,
        }.get(ctx.status, SelectionStatus.INVALID_INPUT)
        return SelectionResult(status=status, reason=ctx.reason, detail=ctx.detail)

    if not isinstance(instance_result, FilingInstanceResult):
        return SelectionResult(status=SelectionStatus.INVALID_INPUT,
                               reason="instance_result_type_invalid",
                               detail=f"got {type(instance_result).__name__}")

    prov = observation.provenance
    taxonomy, local = _concept_taxonomy_local(prov)
    diags = []
    if instance_result.issues:
        diags.append(f"parse_issues={len(instance_result.issues)}")

    eligible = []
    for fact in instance_result.facts:
        if fact.concept.local_name != local:
            continue
        if _namespace_matches(taxonomy, fact.concept.namespace) is not True:
            continue
        if _norm_cik(fact.context.entity_identifier) != _norm_cik(prov.cik):
            continue
        if _period_check(prov, fact.context.period) is not None:
            continue
        # Candidates that the full correspondence check would reject must not
        # create ambiguity. In particular, a consolidated observation must not be
        # made "ambiguous" by product/segment facts carrying dimensions.
        if _unit_local(fact.unit) != str(prov.unit or "").strip():
            continue
        if _dimensions_check(getattr(prov, "dimensions", ()) or (),
                             fact.context.dimensions) is not None:
            # T304 requires exact dimensionality; the legacy matcher keeps its
            # historical ambiguity semantics and rejects in the full check below.
            if strict_dimensions:
                continue
        if fact.is_nil or not fact.numeric or fact.value is None:
            continue
        eligible.append(fact)

    if not eligible:
        return SelectionResult(status=SelectionStatus.NONE, reason="no_eligible_fact",
                               diagnostics=tuple(diags))
    status = SelectionStatus.ELIGIBLE_ONE if len(eligible) == 1 else SelectionStatus.ELIGIBLE_MANY
    return SelectionResult(status=status, eligible=tuple(eligible), reason="eligible",
                           diagnostics=tuple(diags))


# ---------------------------------------------------------------------------
# Matcher — full correspondence of one observation to one parsed fact
# ---------------------------------------------------------------------------
def match_observation_to_fact(
    observation: Any, fact: Any, *, filing_bundle: Any = None, bound: Any = None
) -> MatchResult:
    if bound is not None and type(bound) is not ArtifactBoundInstance:
        return _refusal(MatchStatus.UNSUPPORTED, "bound_instance_type_invalid",
                        f"bound must be an ArtifactBoundInstance, got {type(bound).__name__}",
                        observation)
    source = bound if bound is not None else filing_bundle
    ctx = _validate_context(observation, source)
    if ctx is not None:
        return ctx
    if not isinstance(fact, Fact):
        return _refusal(MatchStatus.INVALID_INPUT, "fact_type_invalid",
                        f"got {type(fact).__name__}", observation)

    prov = observation.provenance
    taxonomy, local = _concept_taxonomy_local(prov)

    if fact.concept.local_name != local:
        return _refusal(MatchStatus.NO_MATCH, "concept_local_mismatch",
                        f"observation concept={local!r} fact concept={fact.concept.local_name!r}",
                        observation)
    ns_ok = _namespace_matches(taxonomy, fact.concept.namespace)
    if ns_ok is None:
        return _refusal(MatchStatus.UNSUPPORTED, "concept_namespace_unverifiable",
                        f"taxonomy={taxonomy!r} namespace={fact.concept.namespace!r}",
                        observation)
    if not ns_ok:
        return _refusal(MatchStatus.NO_MATCH, "concept_namespace_mismatch",
                        f"namespace={fact.concept.namespace!r} not under taxonomy {taxonomy!r}",
                        observation)

    fact_unit = _unit_local(fact.unit)
    if fact_unit is None:
        return _refusal(MatchStatus.NO_MATCH, "fact_unit_missing",
                        "fact carries no unit", observation)
    if str(prov.unit or "").strip() != fact_unit:
        return _refusal(MatchStatus.NO_MATCH, "unit_mismatch",
                        f"observation unit={prov.unit!r} fact unit={fact_unit!r}", observation)

    check = _entity_check(prov.cik, fact.context)
    if check is not None:
        return _refusal(check[0], check[1], check[2], observation)

    check = _period_check(prov, fact.context.period)
    if check is not None:
        return _refusal(check[0], check[1], check[2], observation)

    check = _dimensions_check(getattr(prov, "dimensions", ()) or (), fact.context.dimensions)
    if check is not None:
        return _refusal(check[0], check[1], check[2], observation)

    if fact.is_nil or not fact.numeric or fact.value is None:
        return _refusal(MatchStatus.NO_MATCH, "fact_non_numeric",
                        f"is_nil={fact.is_nil} numeric={fact.numeric}", observation)
    if not _values_equal(observation.value, fact.value):
        return _refusal(MatchStatus.NO_MATCH, "value_mismatch",
                        f"observation value={observation.value!r} fact value={fact.value!r}",
                        observation)

    # All correspondence checks passed. A MATCHED result additionally requires the
    # fact to be an element of a verified artifact-bound parse — an unbound fact
    # (or a fact parsed from a different artifact) is refused.
    if bound is None:
        return _refusal(MatchStatus.UNSUPPORTED, "unbound_fact",
                        "fact is not bound to a verified artifact parse", observation)
    if not any(fact is bf for bf in bound.instance_result.facts):
        return _refusal(MatchStatus.UNSUPPORTED, "fact_not_from_artifact",
                        "supplied fact is not an element of the bound parse", observation)
    diagnostics = (
        f"decimals={fact.decimals!r}",
        f"context_id={fact.context_id!r}",
        f"artifact_sha256={bound.sha256}",
    )
    return _construct_match(
        status=MatchStatus.MATCHED,
        reason="exact_correspondence",
        detail="observation corresponds to a fact parsed from the verified artifact",
        observation_concept=prov.concept,
        observation_accession=prov.accession_number,
        observation_period_end=prov.period_end,
        matched_fact=fact,
        matched_artifact=bound.identity,
        candidate_count=1,
        diagnostics=diagnostics,
    )


def _facts_equivalent(a: Fact, b: Fact) -> bool:
    if a.concept != b.concept:
        return False
    if _unit_local(a.unit) != _unit_local(b.unit):
        return False
    if _norm_cik(a.context.entity_identifier) != _norm_cik(b.context.entity_identifier):
        return False
    pa, pb = a.context.period, b.context.period
    if (pa.period_type, pa.instant, pa.start, pa.end) != (
        pb.period_type, pb.instant, pb.start, pb.end
    ):
        return False
    if _fact_dims_key(a) != _fact_dims_key(b):
        return False
    if a.value != b.value or a.decimals != b.decimals or a.is_nil != b.is_nil:
        return False
    return True


def _sort_key(fact: Fact) -> Tuple[Any, ...]:
    return (
        fact.concept.namespace,
        fact.concept.local_name,
        fact.context.context_id,
        fact.lexical_value,
        fact.unit_ref or "",
    )


def verify_observation(
    observation: Any, instance_result: Any, *, filing_bundle: Any = None, bound: Any = None,
    strict_dimensions: bool = False,
) -> MatchResult:
    """Select current-period facts, then require exactly one exact correspondence.

    ``MATCHED`` requires a verified artifact-bound parse: pass an
    ``ArtifactBoundInstance`` as ``instance_result`` (or via ``bound=``). A raw
    ``FilingInstanceResult`` is never accepted as artifact-bound evidence and
    cannot yield ``MATCHED``. A ``bound`` argument must be an
    ``ArtifactBoundInstance``; any other object is refused.
    """
    if bound is not None and type(bound) is not ArtifactBoundInstance:
        return _refusal(MatchStatus.UNSUPPORTED, "bound_instance_type_invalid",
                        f"bound must be an ArtifactBoundInstance, got {type(bound).__name__}",
                        observation)
    if type(instance_result) is ArtifactBoundInstance:
        bound = instance_result
        instance_result = bound.instance_result
    if bound is not None and instance_result is not bound.instance_result:
        return _refusal(MatchStatus.UNSUPPORTED, "instance_result_not_from_artifact",
                        "supplied instance_result is not the bound parse", observation)
    source = bound if bound is not None else filing_bundle

    selection = select_eligible_facts(
        observation, instance_result, filing_bundle=source,
        strict_dimensions=strict_dimensions,
    )
    if selection.status in (
        SelectionStatus.UNSUPPORTED,
        SelectionStatus.INVALID_INPUT,
        SelectionStatus.IDENTITY_MISMATCH,
    ):
        status = {
            SelectionStatus.UNSUPPORTED: MatchStatus.UNSUPPORTED,
            SelectionStatus.INVALID_INPUT: MatchStatus.INVALID_INPUT,
            SelectionStatus.IDENTITY_MISMATCH: MatchStatus.IDENTITY_MISMATCH,
        }[selection.status]
        return _refusal(status, selection.reason, selection.detail, observation,
                        diagnostics=selection.diagnostics)
    if selection.status is SelectionStatus.NONE:
        return _refusal(MatchStatus.NO_MATCH, selection.reason, selection.detail, observation,
                        diagnostics=selection.diagnostics)

    facts = selection.eligible
    if len(facts) == 1:
        return match_observation_to_fact(observation, facts[0], filing_bundle=source, bound=bound)

    # More than one eligible candidate: accept only if they are all equivalent
    # (genuine duplicates); otherwise the correspondence is ambiguous.
    representatives = []
    for fact in facts:
        if not any(_facts_equivalent(fact, r) for r in representatives):
            representatives.append(fact)
    if len(representatives) > 1:
        return _refusal(MatchStatus.AMBIGUOUS, "multiple_conflicting_candidates",
                        f"{len(representatives)} distinct eligible facts",
                        observation, candidate_count=len(facts),
                        diagnostics=selection.diagnostics)

    representative = sorted(facts, key=_sort_key)[0]
    result = match_observation_to_fact(observation, representative,
                                       filing_bundle=source, bound=bound)
    if result.status is MatchStatus.MATCHED:
        # The matcher has already established a legitimate MATCHED result and the
        # candidates are all equivalent; re-issue it with the duplicate diagnostics
        # via the private factory (the only way to produce an authoritative result
        # with added fields). ``dataclasses.replace`` is deliberately not used: it
        # cannot carry ``_authority`` (``init=False``) and would fail closed.
        return _construct_match(
            status=result.status,
            reason=result.reason,
            detail=result.detail,
            observation_concept=result.observation_concept,
            observation_accession=result.observation_accession,
            observation_period_end=result.observation_period_end,
            matched_fact=result.matched_fact,
            matched_artifact=result.matched_artifact,
            candidate_count=len(facts),
            diagnostics=result.diagnostics + ("duplicate_equivalent_facts",),
        )
    return result
